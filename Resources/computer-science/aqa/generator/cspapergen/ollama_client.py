# Author and review AQA Computer Science items through the shared model interface.

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from functools import partial

from Backend.Core.assessment_checkpoints import (
    AssessmentCheckpointStore,
    DeferredCheckpoints,
)
from Backend.Core.assessment_contracts import EvidenceRecord
from Backend.Core.assessment_objectives import objective_policy_for
from Backend.Core.assessment_quality import numeric_tokens
from Backend.Core.candidate_identity import DifficultyCandidateProjection
from Backend.Core.computer_science_authoring import (
    aqa_cs_difficulty_candidate,
    aqa_cs_solver_item,
    authoring_route,
    question_content_sha256,
    reviewed_question_metadata,
    validate_question_review,
)
from Backend.Core.credit_policy import CREDIT_POLICY_VERSION
from Backend.Core.events import GenerationUpdate
from Backend.Core.family_contracts import ProgressCallback
from Backend.Core.generation_diagnostics import GenerationEvidenceError
from Backend.Core.generation_requests import OutputContract, make_request, request_json
from Backend.Core.independent_solver import (
    CanonicalSolution,
    IndependentSolver,
    SQLProgramAttemptAudit,
    require_solution_matches_scheme,
)
from Backend.Core.item_stage_checkpoints import checkpoint_stage
from Backend.Core.json_client import JSONGenerationClient
from Backend.Core.json_io import decode_evidence, same_json
from Backend.Core.model_review import (
    ReviewResult,
    assert_materially_new,
    require_difficulty_review,
    require_independent_review,
    review_partial_application,
)
from Backend.Core.numeric_integrity import NUMERIC_INTEGRITY_VERSION
from Backend.Core.open_credit import review_open_credit
from Backend.Core.providers import OllamaClient
from Backend.Core.reference_demand import (
    assessment_objectives_for_item,
    build_item_demand_target,
    profile_for,
)
from Backend.Core.review_workers import (
    local_generation_workers,
    map_hosted_jobs,
    map_reviews,
)
from Backend.Core.subjects.aqa_cpu_derivation import (
    AQA_STORED_PROGRAM_SCOPE,
    stored_program_steps,
)
from Backend.Core.subjects.aqa_sql_derivation import (
    PAPER2_SELECT_CREDIT,
    derive_sql_statement,
)
from Backend.Core.subjects.computer_science_contracts import (
    AQA_ADJACENCY_MATRIX_CELLS_SCOPE,
    aqa_partial_application_points,
)
from Backend.Core.subjects.sql_contracts import (
    SQL_VALIDATION_VERSION,
    SQL_VERIFIED_SCOPE,
    SQLSelectIntent,
    SQLSourceContract,
    SQLValidationFinding,
    SQLValidationResult,
    render_sql_schema,
    selected_sql_answer_contract,
    sql_source_intent_sha256,
    validate_sql_response,
)
from Backend.Core.whole_paper_review import (
    PaperFinding,
    multipart_review_owner,
    repair_evidence,
)
from cspapergen.models import (
    PaperBlueprint,
    Question,
    QuestionPart,
    Syllabus,
    SyllabusTopic,
    candidate_stimulus_data,
)
from cspapergen.notes import note_context_for_topic


def _compact_editor_view(question: Question) -> dict:
    """Keep the printed task and marking, without empty internal credit data."""
    view = question.model_dump(mode="json")
    for field in (
        "provenance",
        "content_review",
        "reviewed_content_sha256",
        "reviewed_blueprint_sha256",
    ):
        view.pop(field, None)
    if question.stimulus is not None:
        view["stimulus"] = candidate_stimulus_data(question.stimulus)
    for part in view["parts"]:
        for field in ("difficulty_evidence", "open_credit_review"):
            part.pop(field, None)
        if not part["open_credit_contract"]:
            part.pop("open_credit_contract")
        marking = part["marking"]
        if not marking["credit_allocations"]:
            marking.pop("credit_allocations")
        part["answer_format"] = (
            "provided options"
            if part["options"]
            else "numbered blanks"
            if part["response_slots"]
            else "written response"
        )
    return view


_PART_REFERENCE = re.compile(
    r"\b(?:part|question|section)\s*\(?([1-9][0-9]*|[a-z])\)?(?=$|[^\w])",
    re.IGNORECASE,
)
_INDIRECT_REFERENCE = re.compile(
    r"\b(?:previous|earlier|preceding|following part|next part|"
    r"(?:use|using|from|refer to|based on|build on|compare (?:with|to))\s+your "
    r"(?:answer|result|working|solution|calculation|matrix)|"
    r"(?:answer|result|working|solution|calculation|matrix|values?)\s+"
    r"(?:(?:given|shown|calculated|obtained)\s+)?(?:above|below)|"
    r"(?:answer|result|working|solution|calculation)\s+(?:obtained\s+)?from\s+"
    r"(?:the|a|an|your|part|question|section))\b",
    re.IGNORECASE,
)


def _printed_review_part(part: QuestionPart) -> dict:
    if part.options:
        format_name = "provided options"
    elif part.answer_unit and re.search(
        r"\b(?:calculate|convert|show your working)\b", part.prompt, re.IGNORECASE
    ):
        format_name = "calculation"
    elif part.response_slots and all(slot.isdecimal() for slot in part.response_slots):
        format_name = "numbered blanks"
    elif len(part.response_slots) > 1:
        format_name = "named responses"
    else:
        format_name = "written response"
    wire = {
        "label": part.label,
        "prompt": part.prompt,
        "marks": part.marks,
        "answer_format": format_name,
    }
    if part.options:
        wire["options"] = [option.model_dump(mode="json") for option in part.options]
        wire["correct_option"] = part.correct_option
    if part.response_slots:
        wire["response_slots"] = part.response_slots
    if part.answer_unit:
        wire["printed_answer_unit"] = part.answer_unit
    return wire


def _fixed_review_packet(question: Question, index: int, view: dict) -> dict:
    part = question.parts[index]
    focused = _printed_review_part(part)
    focused["marking"] = {
        name: value for name, value in view["parts"][index]["marking"].items() if value
    }
    if part.open_credit_contract:
        focused["open_credit_contract"] = part.open_credit_contract
    packet: dict[str, object] = {"stem": question.stem, "parts": [focused]}
    if source := view.get("stimulus"):
        # Keep the entire figure/program/table if present. Empty wire fields
        # are not printed evidence. SQL candidate code already renders its
        # public schema, without the internal source-binding contract.
        packet["stimulus"] = {
            key: value
            for key, value in source.items()
            if value and key not in {"source_id", "sql_contract"}
        }
    # Include named parts. For an indirect reference, retain the surrounding
    # printed parts rather than guessing which text the candidate needs.
    references = {
        match.casefold()
        for match in _PART_REFERENCE.findall(f"{question.stem}\n{part.prompt}")
    }
    indirect = _INDIRECT_REFERENCE.search(f"{question.stem}\n{part.prompt}")
    known = references.intersection(peer.label.casefold() for peer in question.parts)
    if references or indirect:
        peers = [
            _printed_review_part(peer)
            for position, peer in enumerate(question.parts)
            if position != index
            and (peer.label.casefold() in references or indirect or not known)
        ]
        if peers:
            packet["other_printed_parts"] = peers
    return packet


def _review_fixed_parts(
    client: JSONGenerationClient,
    question: Question,
    view: dict,
    topic: SyllabusTopic,
    store: AssessmentCheckpointStore | None,
) -> ReviewResult:
    reviewed: list[ReviewResult] = []
    scope = (
        "classification"
        if question.stimulus is not None and question.stimulus.kind == "classification"
        else "part"
    )
    for index, part in enumerate(question.parts):
        packet = _fixed_review_packet(question, index, view)
        item_id = f"question-{question.number}-{part.label}"
        application = (
            aqa_partial_application_points(part.prompt)
            if question.style_id == "functional_extended"
            else None
        )
        if application is not None:
            if part.marking.points != application or part.marks != 2:
                raise ValueError(f"{item_id}: partial application credit changed")
            verdict = checkpoint_stage(
                store,
                f"aqa-cs-fixed-{scope}:{item_id}",
                "review",
                partial(
                    review_partial_application,
                    client,
                    prompt=part.prompt,
                ),
            )
            if not verdict.approved or verdict.issues:
                raise ValueError(
                    f"{item_id} failed second-pass assessment review: {verdict.issues}"
                )
            reviewed.append(verdict)
            continue
        reviewed.append(
            checkpoint_stage(
                store,
                f"aqa-cs-fixed-{scope}:{item_id}",
                "review",
                partial(
                    require_independent_review,
                    client,
                    item_id=item_id,
                    subject="AQA A-level Computer Science",
                    blueprint=packet,
                    candidate=packet,
                    specification={"topic": topic.title},
                    candidate_stem_only=True,
                    focused_part=True,
                ),
            )
        )
    # Every part must have an approval with no issues. A later refusal aborts
    # before the caller records the whole question as reviewed.
    if not reviewed:
        raise ValueError("A fixed question requires at least one reviewed part")
    return reviewed[-1]


def _reviewed_candidate(
    question: Question, candidate: Question, review: ReviewResult
) -> Question:
    original = question.model_dump(mode="json")
    candidate = candidate.model_copy(
        update=reviewed_question_metadata(
            original, candidate.model_dump(mode="json"), review
        )
    )
    validate_question_review(candidate.model_dump(mode="json"), original, required=True)
    return candidate


def _review_fixed_question(
    client: JSONGenerationClient,
    question: Question,
    topic: SyllabusTopic,
    serial_review_store: AssessmentCheckpointStore | None,
    *,
    compact_fixed_review: bool,
) -> Question:
    review_view = question.model_dump(mode="json")
    if question.stimulus is not None and question.stimulus.kind == "classification":
        # The editor needs the printed branches and numbered blanks, not
        # the renderer's compact string containing a missing label.
        review_view["stimulus"] = candidate_stimulus_data(question.stimulus)
    elif compact_fixed_review:
        review_view = _compact_editor_view(question)
    if compact_fixed_review:
        review = _review_fixed_parts(
            client,
            question,
            review_view,
            topic,
            serial_review_store,
        )
    else:
        review = require_independent_review(
            client,
            item_id=f"question-{question.number}",
            subject="AQA A-level Computer Science",
            blueprint=review_view,
            candidate=review_view,
            specification=topic,
            candidate_stem_only=True,
        )
    return _reviewed_candidate(question, question, review)


def _author_question(
    client: JSONGenerationClient,
    question: Question,
    topic: SyllabusTopic,
    blueprint: PaperBlueprint,
    *,
    compact_fixed_review: bool,
    compact_local_review: bool,
    repair_feedback: str,
) -> Question:
    scenario_only = _uses_scenario_only_generation(question)
    base_prompt = (
        _compact_authoring_prompt(question, topic.title)
        if compact_fixed_review
        else _prompt(
            question,
            topic.title,
            note_context_for_topic(topic.id, topic.title),
            blueprint,
        )
    )
    failure = repair_feedback
    for attempt in range(1, 4):
        retry_prompt = (
            base_prompt
            if not failure
            else f"{base_prompt}\nPrevious attempt rejected: {failure}\nCorrect every issue in the next response."
        )
        request = make_request(
            retry_prompt,
            OutputContract(
                "aqa_cs",
                immutable_marking=not scenario_only,
                scenario_only=scenario_only,
                part_count=0 if scenario_only else min(8, len(question.parts)),
            ),
        )
        payload = request_json(client, request)
        try:
            candidate = _merge_question(question, payload)
            _validate_ai_question(question, candidate)
            review = require_independent_review(
                client,
                item_id=f"question-{question.number}",
                subject="AQA A-level Computer Science",
                blueprint=_compact_editor_view(question)
                if compact_fixed_review
                else question,
                candidate=_compact_editor_view(candidate)
                if compact_fixed_review
                else candidate,
                specification=topic,
                candidate_stem_only=scenario_only and compact_local_review,
            )
            candidate = _reviewed_candidate(question, candidate, review)
            break
        except ValueError as error:
            if isinstance(error, GenerationEvidenceError) and error.details.get(
                "kind"
            ) in {"context_capacity", "provider_capability"}:
                raise
            failure = str(error)
            if attempt == 3:
                raise ValueError(
                    f"question-{question.number} failed after 3 reviewed attempts: {failure}"
                ) from error
    return candidate


def _supports_parallel_generation(client: JSONGenerationClient) -> bool:
    return bool(
        getattr(
            client, "supports_parallel_generation", not isinstance(client, OllamaClient)
        )
    )


def uses_compact_review(client: JSONGenerationClient) -> bool:
    return (
        getattr(client, "compact_local_ollama", False) is True
        and local_generation_workers(client) == 1
        and not _supports_parallel_generation(client)
    )


def improve_questions_with_ollama(
    client: JSONGenerationClient,
    blueprint: PaperBlueprint,
    syllabus: Syllabus,
    progress: ProgressCallback | None = None,
    checkpoint_store: AssessmentCheckpointStore | None = None,
    *,
    repair_feedback: str = "",
) -> PaperBlueprint:
    questions = _improved_questions(
        client,
        blueprint,
        syllabus,
        progress,
        checkpoint_store,
        repair_feedback=repair_feedback,
    )
    return blueprint.model_copy(update={"questions": list(questions)})


def _improved_questions(
    client: JSONGenerationClient,
    blueprint: PaperBlueprint,
    syllabus: Syllabus,
    progress: ProgressCallback | None = None,
    checkpoint_store: AssessmentCheckpointStore | None = None,
    *,
    repair_feedback: str = "",
) -> Iterator[Question]:
    emit = progress or (lambda _message: None)
    total = len(blueprint.questions)
    supports_parallel = _supports_parallel_generation(client)
    max_workers = max(1, min(total, 4)) if supports_parallel else 1
    local_workers = local_generation_workers(client)
    compact_local_review = getattr(client, "provider", None) == "ollama"
    compact_fixed_review = uses_compact_review(client)
    serial_review_store = checkpoint_store if compact_fixed_review else None

    def _improve(
        index: int, question: Question, deferred: DeferredCheckpoints | None
    ) -> tuple[Question, str]:
        topic = syllabus.get_topic(question.topic_id)
        display_index = index + 1
        checkpoint_key = f"question-{question.number}"
        if deferred is not None:
            stored = deferred.load_payload(checkpoint_key)
            if stored is not None:
                try:
                    candidate = Question.model_validate(stored)
                    validate_question_review(
                        candidate.model_dump(mode="json"),
                        question.model_dump(mode="json"),
                        required=True,
                    )
                    _validate_ai_question(question, candidate)
                except (ValueError, TypeError):
                    deferred.discard_item(checkpoint_key)
                else:
                    return (
                        candidate,
                        (
                            f"Resumed reviewed question {display_index}/{total}: "
                            f"{question.number:02d}"
                        ),
                    )
        if _uses_review_only_generation(question):
            emit(
                f"Reviewing fixed question {display_index}/{total}: {question.number:02d} ({topic.title})"
            )
            candidate = _review_fixed_question(
                client,
                question,
                topic,
                serial_review_store,
                compact_fixed_review=compact_fixed_review,
            )
            status = "Reviewed fixed question"
        else:
            if local_workers == 1:
                emit(
                    f"Generating question {display_index}/{total}: {question.number:02d} ({topic.title})"
                )
            candidate = _author_question(
                client,
                question,
                topic,
                blueprint,
                compact_fixed_review=compact_fixed_review,
                compact_local_review=compact_local_review,
                repair_feedback=repair_feedback,
            )
            status = "Generated and reviewed question"
        if deferred is not None:
            deferred.save_payload(checkpoint_key, candidate.model_dump(mode="json"))
        return candidate, f"{status} {display_index}/{total}: {question.number:02d}"

    completed_messages: dict[int, str] = {}
    next_message = 0
    admitted: dict[int, Question] = {}
    jobs = [
        (
            index,
            question,
            DeferredCheckpoints(checkpoint_store)
            if checkpoint_store is not None
            else None,
        )
        for index, question in enumerate(blueprint.questions)
    ]

    def accept(index, result):
        nonlocal next_message
        deferred = jobs[index][2]
        candidate = result[0]
        seen_prompts: set[str] = set()
        try:
            # Match validation.validate_blueprint's exact part-prompt rule,
            # without adding a similarity threshold or changing source scope.
            for question in (admitted | {index: candidate}).values():
                for part in question.parts:
                    prompt_key = " ".join(part.prompt.casefold().split())
                    if prompt_key in seen_prompts:
                        raise ValueError(
                            f"Question {question.number}.{part.label} duplicates another prompt"
                        )
                    seen_prompts.add(prompt_key)
        except ValueError:
            if checkpoint_store is not None and index not in admitted:
                key = f"question-{blueprint.questions[index].number}"
                checkpoint_store.discard_item(key)
                if deferred is not None:
                    deferred.changes.pop(key, None)
            raise
        if deferred is not None:
            deferred.commit()
        admitted[index] = candidate
        if local_workers == 1:
            completed_messages[index] = result[1]
            while next_message in completed_messages:
                emit(completed_messages.pop(next_message))
                next_message += 1

    if local_workers > 1 or max_workers > 1:

        def report(_index, completed):
            if local_workers == 1:
                return
            emit(
                GenerationUpdate(
                    stage="checkpoint",
                    message=f"Accepted {completed} of {total} AI questions",
                    completed_units=completed,
                    total_units=total,
                )
            )

        mapper = map_reviews if local_workers > 1 else map_hosted_jobs
        mapper(
            jobs,
            lambda job: _improve(*job),
            workers=local_workers if local_workers > 1 else max_workers,
            on_result=accept,
            progress=report,
        )
        for index in range(total):
            yield admitted[index]
        return
    for index, question, deferred in jobs:
        accept(index, _improve(index, question, deferred))
        yield admitted[index]


def _paper_review_question_index(paper: PaperBlueprint, item_id: str) -> int:
    match = re.fullmatch(r"questions\.(\d+)", multipart_review_owner(item_id))
    if match is None or int(match[1]) >= len(paper.questions):
        raise ValueError(
            f"whole-paper review could not locate the AQA question at {item_id}"
        )
    return int(match[1])


def check_aqa_cs_paper_finding(
    original: PaperBlueprint, paper: str, finding: PaperFinding
) -> None:
    if paper != "1":
        return
    index = _paper_review_question_index(original, finding.target_id)
    question = original.questions[index]
    if _uses_review_only_generation(question):
        raise GenerationEvidenceError(
            f"The final review flagged fixed AQA question {question.number:02d}. "
            "No paper was published. Check the review details or start a new run with another model.",
            details={
                "kind": "locked_paper_review_finding",
                "item_id": finding.target_id,
                "finding": finding.model_dump(mode="json"),
            },
        )


def repair_aqa_cs_question(
    original: PaperBlueprint,
    assessment: PaperBlueprint,
    syllabus: Syllabus,
    _paper: str,
    client: JSONGenerationClient,
    progress: ProgressCallback | None,
    item_id: str,
    findings: tuple[PaperFinding, ...],
) -> PaperBlueprint:
    index = _paper_review_question_index(original, item_id)
    question = original.questions[index]
    if _uses_review_only_generation(question):
        raise ValueError(
            f"whole-paper review cannot rewrite the fixed AQA question at {item_id}"
        )
    selected = original.model_copy(update={"questions": [question]})
    selected = improve_questions_with_ollama(
        client,
        selected,
        syllabus,
        progress=progress,
        repair_feedback=repair_evidence(findings),
    )
    checked = review_blueprint_difficulty(client, selected, syllabus, progress)
    questions = list(assessment.questions)
    questions[index] = checked.questions[0]
    return assessment.model_copy(update={"questions": questions})


def review_blueprint_difficulty(
    client: JSONGenerationClient,
    blueprint: PaperBlueprint,
    syllabus: Syllabus,
    progress: ProgressCallback | None = None,
    *,
    improve_inline: bool = False,
    checkpoint_store: AssessmentCheckpointStore | None = None,
) -> PaperBlueprint:
    emit = progress or (lambda _message: None)
    paper_id = (
        f"bank-{blueprint.focus_topic_id}"
        if blueprint.assessment_kind == "question-bank"
        else blueprint.paper_number
    )
    profile = profile_for("aqa/computer-science", paper_id)
    item_count = sum(len(question.parts) for question in blueprint.questions)
    item_index = 0
    reviewed_questions: list[Question] = []

    # Both stages count completed parts. A content approval alone must not
    # advance the bar while the corresponding demand review is outstanding.
    def report_content(message: str | GenerationUpdate) -> None:
        if isinstance(message, str):
            message = GenerationUpdate(
                "review", message, completed_units=item_index, total_units=item_count
            )
        emit(message)

    questions = (
        _improved_questions(
            client, blueprint, syllabus, report_content, checkpoint_store
        )
        if improve_inline
        else blueprint.questions
    )
    for question in questions:
        topic = syllabus.get_topic(question.topic_id)
        evidence_identity = (
            question_content_sha256(question.model_dump(mode="json"))
            if checkpoint_store is not None
            else ""
        )
        reviewed_parts: list[QuestionPart] = []
        for part in question.parts:
            item_index += 1
            item = _part_demand_item(question, part)
            message = (
                f"Checking reference demand {item_index}/{item_count}: "
                f"{question.number:02d}({part.label})"
            )
            emit(
                GenerationUpdate(
                    "difficulty",
                    message,
                    completed_units=item_index - 1,
                    total_units=item_count,
                )
                if improve_inline
                else message
            )
            projection = _part_solver_projection(question, part)
            stage = f"aqa-cs-reference-v1:question-{question.number}-{part.label}"
            # A replay may retry a corrupt cached response. Keep multi-call
            # decisions outside it so they cannot get extra correction or credit
            # votes on a resumed run.
            solver_store = (
                None
                if projection.sql_contract is not None or part.open_credit_contract
                else checkpoint_store
            )
            solution, credit_review = checkpoint_stage(
                solver_store,
                stage,
                "solver",
                partial(_solve_and_reconcile_part, client, part, projection),
                evidence_identity=evidence_identity,
            )
            evidence = checkpoint_stage(
                checkpoint_store,
                stage,
                "difficulty",
                partial(
                    require_difficulty_review,
                    client,
                    item_id=f"question-{question.number}-{part.label}",
                    subject="AQA A-level Computer Science",
                    target=build_item_demand_target(item, profile),
                    candidate=_difficulty_candidate(question, part),
                    specification=topic,
                    canonical_solution=_difficulty_solution(solution),
                ),
                evidence_identity=evidence_identity,
            )
            reviewed_parts.append(
                part.model_copy(
                    update={
                        "difficulty_evidence": evidence.model_dump(mode="json"),
                        "open_credit_review": credit_review,
                    }
                )
            )
        reviewed_questions.append(question.model_copy(update={"parts": reviewed_parts}))
    return blueprint.model_copy(update={"questions": reviewed_questions})


def _solve_and_reconcile_part(
    client: JSONGenerationClient, part: QuestionPart, projection: _SolverProjection
) -> tuple[CanonicalSolution, dict[str, object]]:
    solver_item = projection.item
    cpu_steps = (
        stored_program_steps(solver_item)
        if getattr(client, "compact_local_ollama", False) is True
        else None
    )
    if cpu_steps is not None:
        solution = CanonicalSolution(
            item_id=str(solver_item["id"]),
            answer=" ".join(cpu_steps),
            steps=cpu_steps,
            mark_points=cpu_steps,
            mark_points_exhaustive=False,
            integrity_version=NUMERIC_INTEGRITY_VERSION,
            credit_policy_version=CREDIT_POLICY_VERSION,
            open_credit_contract=part.open_credit_contract,
            solution_source="deterministic-candidate-inputs",
            verified_scope=AQA_STORED_PROGRAM_SCOPE,
        )
    else:
        solution = _solve_part_with_sql_validation(client, projection)
    contract = projection.sql_contract
    if contract is not None:
        intent = contract.intents[projection.sql_intent_id]
        if (
            isinstance(intent, SQLSelectIntent)
            and intent.require_analysis
            and (
                tuple(part.marking.points) != PAPER2_SELECT_CREDIT
                or part.assessment_objectives != {"AO2": 4, "AO3": 2}
            )
        ):
            raise ValueError(
                "Printed SQL analysis and implementation criteria do not match the task"
            )
    if (
        contract is not None
        and contract.source_id
        in {
            "aqa-7517-fitness-centre-paper2-source-v1",
            "aqa-7517-fitness-centre-bank-v1",
        }
        and solution.solution_source == "deterministic-candidate-inputs"
    ):
        _check_sql_marking(part, contract, projection.sql_intent_id)
    credit_review = (
        review_open_credit(client, solver_item, solution)
        if part.open_credit_contract
        else {}
    )
    require_solution_matches_scheme(
        solution,
        {
            "marks": part.marks,
            "mark_scheme": [*part.marking.points, *part.marking.levels],
            "assessment_objectives": part.marking.assessment_objectives,
            "alternatives": part.marking.accept,
            "closed_answers": part.marking.closed_answers,
            "credit_review_item": solver_item,
            "open_credit_review": credit_review,
        },
        expected_choice=(
            next(
                (
                    option.text
                    for option in part.options
                    if option.label == part.correct_option
                ),
                "",
            )
            if part.options
            else None
        ),
    )
    return solution, credit_review


def _check_sql_marking(
    part: QuestionPart, contract: SQLSourceContract, intent_id: str
) -> None:
    if intent_id == "2":
        if contract.source_id == "aqa-7517-fitness-centre-bank-v1":
            intent = contract.intents[intent_id]
            if not isinstance(intent, SQLSelectIntent):
                raise ValueError("printed SQL marking requires a SELECT intent")
            if (
                f"Use HAVING COUNT(*) >= {intent.minimum_count}."
                not in part.marking.points
            ):
                raise ValueError(
                    "printed SQL marking disagrees with the source threshold"
                )
        label = "Worked exemplar (non-additive): "
        statements = [
            guidance.removeprefix(label)
            for guidance in part.marking.accept
            if guidance.startswith(label)
        ]
        if len(statements) != 1:
            raise ValueError("printed SQL marking requires one worked SELECT exemplar")
        statement = statements[0]
    else:
        suffixes = (" used;", " used in matching order;")
        points = part.marking.points
        if len(points) != len(suffixes) or not all(
            point.endswith(suffix)
            for point, suffix in zip(points, suffixes, strict=True)
        ):
            raise ValueError("printed SQL marking must specify the INSERT and values")
        statement = " ".join(
            point.removesuffix(suffix)
            for point, suffix in zip(points, suffixes, strict=True)
        )
    result = validate_sql_response(statement, [], contract, intent_id)
    if not result.passed:
        raise ValueError(
            f"printed SQL marking disagrees with the source: {result.findings}"
        )


def _difficulty_candidate(
    question: Question, part: QuestionPart
) -> DifficultyCandidateProjection:
    return aqa_cs_difficulty_candidate(
        question.model_dump(mode="json"),
        part.model_dump(mode="json"),
    )


def _difficulty_solution(solution: CanonicalSolution) -> dict[str, object]:
    excluded = {"open_credit_contract", "program_first_failure"}
    if solution.verified_scope != AQA_ADJACENCY_MATRIX_CELLS_SCOPE:
        return solution.model_dump(mode="json", exclude=excluded)
    # For a full matrix, answer_slots already contains all responses in order.
    if solution.response_slots != list(
        solution.answer_slots
    ) or solution.answer != json.dumps(solution.answer_slots, ensure_ascii=False):
        raise ValueError("inconsistent matrix answer slots in difficulty evidence")
    return {
        **solution.model_dump(
            mode="json", exclude=excluded | {"answer", "response_slots"}
        ),
        "answer_slot_encoding": "complete-answer-slots-v1",
    }


def _compact_authoring_prompt(question: Question, topic_title: str) -> str:
    scenario_only = _uses_scenario_only_generation(question)
    if scenario_only:
        instructions = (
            'Return {"stem":"new scenario","parts":[]}. '
            "The original part prompts will be printed unchanged. Preserve every "
            "required stem term and stem number. Do not copy the draft stem."
        )
    else:
        instructions = (
            'Return {"stem":"new scenario","parts":[{"label":"part label","prompt":"new task"}]}. '
            "Return each part once with its original label. Preserve each command word, "
            "technical meaning, marks and required answer. Keep any required stem term "
            "in the new stem and in every part where it appears in the draft. "
            "Change the sentence structure and do not repeat any draft sentence."
        )
    draft = {
        "topic": topic_title,
        "focus": question.title,
        "draft_stem": question.stem,
        "required_stem_terms": _required_scenario_terms(question),
        "draft_parts": [
            {"label": part.label, "marks": part.marks, "task": part.prompt}
            for part in question.parts
        ],
    }
    return (
        "You are writing an unofficial A-level Computer Science item. "
        "Use a different fictional setting for the same technical problem. "
        "Do not introduce a new syllabus concept, numbers, answer or mark scheme. "
        "Only preserve the numeric tokens already printed. No exam-board branding. "
        + instructions
        + "\n"
        + json.dumps(draft, ensure_ascii=False, separators=(",", ":"))
    )


def _prompt(
    question: Question,
    topic_title: str,
    notes: str,
    blueprint: PaperBlueprint,
) -> str:
    parts = "\n".join(
        f"- Part {part.label}: {part.marks} marks, {part.prompt}"
        for part in question.parts
    )
    paper_id = (
        f"bank-{blueprint.focus_topic_id}"
        if blueprint.assessment_kind == "question-bank"
        else blueprint.paper_number
    )
    profile = profile_for("aqa/computer-science", paper_id)
    demand_targets = [
        build_item_demand_target(
            _part_demand_item(question, part),
            profile,
        ).model_dump(mode="json")
        for part in question.parts
    ]
    objective_guidance = (
        objective_policy_for("computer science").guidance()
        + " Computer Science has no AO4."
    )
    if _uses_scenario_only_generation(question):
        stem_numbers = ", ".join(numeric_tokens(question.stem)) or "none"
        scenario_terms = ", ".join(_required_scenario_terms(question)) or "none"
        return f"""You are writing an unofficial A-level Computer Science {blueprint.paper_code} Paper {blueprint.paper_number}.

Use only this syllabus topic: {question.topic_id} {topic_title}
Immutable assessment focus: {question.title} ({question.style_id}). Do not substitute another subtopic, process or technology.
Immutable reference-demand targets: {json.dumps(demand_targets, ensure_ascii=False)}
{objective_guidance}

Create a concise, materially new fictional scenario stem for the immutable multipart task below. The stem must establish the same technical setting without copying a complete sentence from the draft. Preserve these numeric tokens from the draft stem exactly: {stem_numbers}. Introduce no other numeric values. Do not repeat, rewrite or answer the parts. Do not add exam-board branding.
Preserve these marking-coupled scenario terms exactly: {scenario_terms}.

Draft stem: {question.stem}
Immutable parts for context only:
{parts}

Return JSON only:
{{
  "stem": "string",
  "parts": []
}}
"""
    return f"""You are writing an unofficial A-level Computer Science {blueprint.paper_code} Paper {blueprint.paper_number}.

Use only this syllabus topic: {question.topic_id} {topic_title}
Immutable assessment focus: {question.title} ({question.style_id}). Do not substitute another subtopic, process or technology.
Immutable reference-demand targets: {json.dumps(demand_targets, ensure_ascii=False)}
{objective_guidance}
Revision-note context:
{notes}

Create a genuinely new independent question in concise UK exam style. Do not copy, reconstruct or closely paraphrase a live, historic or draft paper question. Replace the stem and every complete part-prompt sentence with materially new wording and a new fictional scenario. The verified marking guidance, marks, part labels, answer units, stimulus data, numeric values and correct answers are immutable. Do not return or rewrite marking guidance. Do not add exam-board branding.

Question stem: {question.stem}
Parts:
{parts}

VERIFIED MARKING IS IMMUTABLE. Return JSON only:
{{
  "stem": "string",
  "parts": [
    {{
      "label": "1",
      "prompt": "string"
    }}
  ]
}}
"""


def _part_demand_item(
    question: Question,
    part: QuestionPart,
) -> dict[str, object]:
    objectives = assessment_objectives_for_item(part.model_dump(mode="json"))
    stimulus: list[str] = []
    if question.stimulus is not None:
        stimulus.extend(question.stimulus.lines)
        stimulus.extend(cell for row in question.stimulus.rows for cell in row)
        if question.stimulus.code:
            stimulus.append(question.stimulus.code)
    prompt = str(part.prompt)
    return {
        "id": f"question-{question.number}-{part.label}",
        "marks": int(part.marks),
        "kind": question.style_id,
        "command_word": prompt.split(maxsplit=1)[0].strip(".,:;!?()[]{}"),
        "prompt": prompt,
        "assessment_objectives": objectives,
        "expected_minutes": part.expected_minutes,
        "task_operation": part.task_operation,
        "context": [question.stem, *stimulus],
    }


def _part_solver_item(question: Question, part: QuestionPart) -> dict[str, object]:
    return _part_solver_projection(question, part).item


@dataclass(frozen=True)
class _SolverProjection:
    item: dict[str, object]
    evidence: tuple[EvidenceRecord, ...]
    sql_contract: SQLSourceContract | None = None
    sql_intent_id: str = ""


def _part_solver_projection(
    question: Question, part: QuestionPart
) -> _SolverProjection:
    stimulus = candidate_stimulus_data(question.stimulus)
    item = aqa_cs_solver_item(
        question.model_dump(mode="json"), part.model_dump(mode="json"), stimulus
    )
    if question.stimulus is None or question.stimulus.sql_contract is None:
        if part.sql_intent_id:
            raise ValueError("SQL part has no candidate-visible public SQL contract")
        return _SolverProjection(item=item, evidence=())
    contract = question.stimulus.sql_contract
    evidence = (
        EvidenceRecord(
            id=contract.source_id,
            text=json.dumps(stimulus, ensure_ascii=False, sort_keys=True),
        ),
    )
    if not part.sql_intent_id:
        if not same_json(stimulus, item.get("stimulus")):
            raise ValueError("public SQL evidence differs from the solver stimulus")
        return _SolverProjection(item=item, evidence=evidence)
    if question.style_id != "sql_normalisation":
        raise ValueError("SQL part has no candidate-visible public SQL contract")
    _validate_sql_solver_projection(item, evidence, contract, part.sql_intent_id)
    return _SolverProjection(
        item=item,
        evidence=evidence,
        sql_contract=contract,
        sql_intent_id=part.sql_intent_id,
    )


def _validate_sql_solver_projection(
    item: dict[str, object],
    evidence: tuple[EvidenceRecord, ...],
    contract: SQLSourceContract,
    intent_id: str,
) -> None:
    if len(evidence) != 1 or evidence[0].id != contract.source_id:
        raise ValueError("SQL solver requires one exact public SQL source")
    try:
        source = decode_evidence(evidence[0].text)
    except (ValueError, RecursionError) as error:
        raise ValueError("public SQL evidence is not valid JSON") from error
    if not isinstance(source, dict) or not same_json(source, item.get("stimulus")):
        raise ValueError("public SQL evidence differs from the solver stimulus")
    if source.get("source_id") != contract.source_id:
        raise ValueError("public SQL source identity differs from its contract")
    if not same_json(source.get("sql_contract"), contract.model_dump(mode="json")):
        raise ValueError("public SQL source differs from its typed contract")
    if source.get("code") != render_sql_schema(contract):
        raise ValueError("public SQL rendered schema differs from its typed contract")
    context = item.get("authoring_context")
    if not isinstance(context, dict):
        raise ValueError("SQL solver item has no authoring context")
    digest = sql_source_intent_sha256(contract, intent_id)
    if context.get("sql_source_intent_sha256") != digest:
        raise ValueError("public SQL source/intent digest is stale")
    public_contract = context.get("sql_answer_contract")
    forbidden = {"marking", "mark_scheme", "worked_query", "canonical_solution"}
    if isinstance(public_contract, dict) and forbidden.intersection(public_contract):
        raise ValueError("public SQL solver contract contains private answer material")
    if not same_json(
        public_contract, selected_sql_answer_contract(contract, intent_id)
    ):
        raise ValueError("SQL solver item has no selected public intent")


def _solve_part_with_sql_validation(
    client: JSONGenerationClient, projection: _SolverProjection
):
    if (
        projection.sql_contract is not None
        and getattr(client, "compact_local_ollama", False) is True
    ):
        _, statement, steps = derive_sql_statement(
            projection.sql_contract, projection.sql_intent_id
        )
        solution = CanonicalSolution(
            item_id=str(projection.item["id"]),
            answer=statement,
            steps=steps,
            mark_points=steps,
            mark_points_exhaustive=False,
            evidence_ids=[source.id for source in projection.evidence],
            integrity_version=NUMERIC_INTEGRITY_VERSION,
            solution_source="deterministic-candidate-inputs",
        )
        validation = _sql_solution_validation(solution, projection)
        if not validation.passed:
            raise ValueError(
                f"public SQL derivation failed verification: {validation.findings}"
            )
        return _verified_sql_solution(solution, projection, None)
    solver = IndependentSolver(
        client,
        compact_written=(
            projection.sql_contract is None
            and getattr(client, "compact_local_ollama", False) is True
        ),
    )
    first = solver.solve(projection.item, projection.evidence)
    if projection.sql_contract is None:
        return first
    first_validation = _sql_solution_validation(first, projection)
    if first_validation.passed:
        return _verified_sql_solution(first, projection, None)
    first_audit = _sql_attempt_audit(first, first_validation)
    structured = [
        finding.model_dump(mode="json") for finding in first_validation.findings
    ]
    replacement = solver.solve(
        projection.item,
        projection.evidence,
        correction_findings=structured,
    )
    replacement_validation = _sql_solution_validation(replacement, projection)
    if not replacement_validation.passed:
        raise SQLProgramValidationError(
            first_audit,
            _sql_attempt_audit(replacement, replacement_validation),
        )
    return _verified_sql_solution(replacement, projection, first_audit)


def _sql_solution_validation(
    solution, projection: _SolverProjection
) -> SQLValidationResult:
    assert projection.sql_contract is not None
    result = validate_sql_response(
        solution.answer,
        solution.mark_points,
        projection.sql_contract,
        projection.sql_intent_id,
    )
    findings = list(result.findings)
    if solution.evidence_ids != [projection.sql_contract.source_id]:
        findings.append(
            SQLValidationFinding(
                code="source-citation",
                message="The SQL response must cite the one supplied public schema source.",
                location="evidence_ids",
            )
        )
    return result.model_copy(update={"passed": not findings, "findings": findings})


def _sql_attempt_audit(
    solution, validation_result: SQLValidationResult
) -> SQLProgramAttemptAudit:
    return SQLProgramAttemptAudit(
        answer=solution.answer,
        mark_points=list(solution.mark_points),
        evidence_ids=list(solution.evidence_ids),
        validation_result=validation_result,
    )


# A bounded SQL correction failed, retaining both private attempts.
class SQLProgramValidationError(ValueError):
    def __init__(
        self,
        first_attempt: SQLProgramAttemptAudit,
        replacement_attempt: SQLProgramAttemptAudit,
    ) -> None:
        self.first_attempt = first_attempt
        self.replacement_attempt = replacement_attempt
        # Error messages can reach progress logs. Keep both responses private.
        codes = sorted(
            {
                finding.code
                for attempt in (first_attempt, replacement_attempt)
                for finding in attempt.validation_result.findings
            }
        )
        super().__init__(
            "failed bounded SQL verification after one correction: " + ", ".join(codes)
        )


def _verified_sql_solution(
    solution,
    projection: _SolverProjection,
    first_failure: SQLProgramAttemptAudit | None,
):
    assert projection.sql_contract is not None
    digest = sql_source_intent_sha256(projection.sql_contract, projection.sql_intent_id)
    return solution.model_copy(
        update={
            "verified_scope": SQL_VERIFIED_SCOPE,
            "program_validation_version": SQL_VALIDATION_VERSION,
            "program_validation_scope": SQL_VERIFIED_SCOPE,
            "source_intent_sha256": digest,
            "program_first_failure": first_failure,
        }
    )


def _uses_scenario_only_generation(question: Question) -> bool:
    return authoring_route(question.model_dump(mode="json")) == "scenario-only"


# Keep all source-coupled tasks immutable, without claiming authorship.
def _uses_review_only_generation(question: Question) -> bool:
    return authoring_route(question.model_dump(mode="json")) == "reviewed-fixed"


def _merge_question(question: Question, payload: dict[str, object]) -> Question:
    stem = _clean(str(payload.get("stem") or question.stem))
    if question.stimulus is not None:
        stem = question.stem
    if _uses_scenario_only_generation(question):
        return question.model_copy(deep=True, update={"stem": stem})
    if numeric_tokens(stem) != numeric_tokens(question.stem):
        stem = question.stem
    raw_parts = payload.get("parts")
    parts = question.parts
    if isinstance(raw_parts, list):
        by_label = {
            str(item.get("label")): item for item in raw_parts if isinstance(item, dict)
        }
        merged = []
        for part in question.parts:
            raw = by_label.get(part.label, {})
            prompt = _clean(str(raw.get("prompt") or part.prompt))
            if question.stimulus is not None:
                prompt = part.prompt
            if numeric_tokens(prompt) != numeric_tokens(part.prompt):
                prompt = part.prompt
            # Providers may return extra fields even under a constrained schema.
            # Only wording is editable. Never merge model-written marking data.
            merged.append(part.model_copy(deep=True, update={"prompt": prompt}))
        parts = merged
    return question.model_copy(update={"stem": stem, "parts": parts})


def _validate_ai_question(original: Question, candidate: Question) -> None:
    if _uses_review_only_generation(original):
        if question_content_sha256(
            original.model_dump(mode="json")
        ) != question_content_sha256(candidate.model_dump(mode="json")):
            raise ValueError("immutable source-coupled question was changed")
        return
    original_text = " ".join([original.stem, *(part.prompt for part in original.parts)])
    candidate_text = " ".join(
        [candidate.stem, *(part.prompt for part in candidate.parts)]
    )
    missing_scenario_terms = [
        term
        for term in _required_scenario_terms(original)
        if term.casefold() not in candidate.stem.casefold()
    ]
    if missing_scenario_terms:
        raise ValueError(
            "question changed a required scenario term: "
            + ", ".join(missing_scenario_terms)
        )
    constrained_multipart = len(original.parts) >= 3 and bool(
        numeric_tokens(original_text)
    )
    if constrained_multipart and original.stem.strip():
        assert_materially_new(
            original.stem,
            candidate.stem,
            item_id=f"question-{original.number}-scenario",
            similarity_limit=0.9,
            preserve_numbers=False,
        )
    assert_materially_new(
        original_text,
        candidate_text,
        item_id=f"question-{original.number}",
        similarity_limit=0.98 if constrained_multipart else 0.9,
    )
    if len(candidate.parts) != len(original.parts):
        raise ValueError(f"question-{original.number} changed its part count")
    # Admit only the wording changes allowed by the authoring route. Start
    # from the original so future source and credit fields are immutable by default.
    expected = original.model_dump(mode="json")
    expected["stem"] = candidate.stem
    if not constrained_multipart:
        for part, revised in zip(expected["parts"], candidate.parts, strict=True):
            if numeric_tokens(part["prompt"]) != numeric_tokens(revised.prompt):
                raise ValueError(
                    f"question-{original.number}-{revised.label} changed a numeric quantity"
                )
            part["prompt"] = revised.prompt
    if question_content_sha256(expected) != question_content_sha256(
        candidate.model_dump(mode="json")
    ):
        raise ValueError(
            f"question-{original.number} changed an immutable assessment field"
        )
    for candidate_part in candidate.parts:
        points = [
            point.strip() for point in candidate_part.marking.points if point.strip()
        ]
        if len(set(point.casefold() for point in points)) < min(
            candidate_part.marks, 3
        ):
            raise ValueError(
                f"question-{original.number}-{candidate_part.label} has "
                "insufficient distinct marking points"
            )


def _required_scenario_terms(question: Question) -> list[str]:
    if question.style_id == "database_extended":
        return [
            "CLIENT",
            "ClientID",
            "REGISTRATION",
            "RegistrationID",
            "BookingDate",
            "WORKSHOP",
            "WorkshopID",
            "Places",
        ]
    return []


def _clean(text: str) -> str:
    text = re.sub(r"\[\s*\d+\s*marks?\s*\]", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\(\s*\d+\s*marks?\s*\)", "", text, flags=re.IGNORECASE)
    text = text.replace("$", "")
    text = re.sub(r"\\(?:texttt|mathrm|mathbf)\{([^{}]+)\}", r"\1", text)
    text = text.replace(r"\(", "").replace(r"\)", "")
    return " ".join(text.split())
