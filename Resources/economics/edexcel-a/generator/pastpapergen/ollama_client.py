# Author and review Edexcel Economics items through the shared model interface.

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

from Backend.Core.assessment_checkpoints import (
    AssessmentCheckpointStore,
    DeferredCheckpoints,
)
from Backend.Core.assessment_contracts import EvidenceRecord
from Backend.Core.assessment_quality import (
    validate_economics_causal_direction,
)
from Backend.Core.candidate_identity import (
    DifficultyCandidateProjection,
    edexcel_difficulty_candidate_projection,
)
from Backend.Core.events import GenerationUpdate
from Backend.Core.family_contracts import ProgressCallback
from Backend.Core.generation_diagnostics import GenerationEvidenceError
from Backend.Core.generation_requests import (
    GenerationRequest,
    OutputContract,
    make_request,
    request_json,
)
from Backend.Core.independent_solver import (
    IndependentSolver,
    require_solution_matches_scheme,
)
from Backend.Core.json_client import JSONGenerationClient
from Backend.Core.json_io import decode_evidence, same_json
from Backend.Core.model_review import (
    ReviewResult,
    assert_materially_new,
    require_difficulty_review,
    require_independent_review,
    review_printed_choice,
)
from Backend.Core.providers import OllamaClient
from Backend.Core.reference_demand import build_item_demand_target, profile_for
from Backend.Core.review_workers import (
    local_generation_workers,
    map_hosted_jobs,
    map_reviews,
)
from Backend.Core.subjects.economics_contracts import (
    calculation_working,
    case_figure_title,
    paper_three_extracts,
)
from Backend.Core.subjects.edexcel_source_reasoning import specialist_labour_measures
from Backend.Core.whole_paper_review import (
    PaperFinding,
    multipart_review_owner,
    repair_evidence,
)
from pastpapergen.extended_scenarios import SCENARIOS, Scenario
from pastpapergen.models import (
    PaperBlueprint,
    QuestionBlueprint,
    QuestionPart,
    Syllabus,
    SyllabusTopic,
)
from pastpapergen.render_pdf import candidate_stimulus_data
from pastpapergen.validation import admit_parent_prompt


def _open_effect(question: QuestionBlueprint) -> Scenario | None:
    """Only the standard five-mark stem leaves the direction entirely open."""
    scenario = SCENARIOS.get(question.topic_id)
    if (
        not scenario
        or question.parts
        or question.marks != 5
        or not question.source_reference
    ):
        return None
    standard = (
        f"With reference to {question.source_reference}, explain one likely "
        f"effect of {scenario.event} on {scenario.outcome}."
    )
    return scenario if question.prompt == standard else None


def build_question_prompt(
    question: QuestionBlueprint,
    topic: SyllabusTopic,
    paper_id: str | None = None,
    *,
    compact: bool = False,
) -> str:
    if compact and (stem := _compact_stem(question)):
        return stem.instruction
    points = "\n".join(f"- {point}" for point in topic.points)
    demand_target = ""
    if paper_id is not None:
        profile = profile_for(
            "pearson-edexcel/economics-a-2015",
            _normalise_profile_paper_id(paper_id),
        )
        targets = [
            build_item_demand_target(item, profile).model_dump(mode="json")
            for item in _question_demand_items(question)
        ]
        demand_target = (
            "\nImmutable reference-demand targets (one per rendered item):\n"
            f"{json.dumps(targets, sort_keys=True)}\n"
            "Match each target's cognitive depth, reasoning chain, context use, "
            "and judgement requirement exactly; do not make it easier or harder.\n"
        )
    scenario = SCENARIOS.get(question.topic_id)
    if (
        scenario is not None
        and question.command_word.lower() == "explain"
        and question.marks == 5
        and question.source_reference
        and scenario.event in question.prompt
        and scenario.outcome in question.prompt
        and "one likely effect" in question.prompt
        and question.topic_id != "2.6"
    ):
        demand_target += (
            f"Begin with 'With reference to {question.source_reference}, explain'. "
            f"Put the outcome '{scenario.outcome}' before the cause '{scenario.event}'. "
            "Ask for one likely change in the outcome resulting from the cause. "
            "Leave its direction open."
        )
    if (
        scenario is not None
        and question.command_word.casefold() == "discuss"
        and question.marks == 12
        and question.source_reference
        and scenario.event in question.prompt
        and scenario.outcome in question.prompt
        and "mainly beneficial" in question.prompt
    ):
        demand_target += (
            f"Begin with 'With reference to {question.source_reference}, discuss whether'. "
            f"Place '{scenario.outcome}' before '{scenario.event}'. "
            "Ask whether the likely benefits outweigh the costs. Keep the balance "
            "open for debate and avoid repeating the draft's 'mainly beneficial' wording."
        )
    if "one chain of effects" in question.prompt:
        demand_target += (
            "Ask for one connected sequence covering firms, consumers and the wider economy, "
            "not three separate answers. Name the affected groups before the reduction "
            "in trade barriers. Ask how the groups are affected, not how an effect responds."
        )
    if _hospitality_labour_task(question):
        demand_target += (
            f"Begin with 'With reference to {question.source_reference}, examine two "
            "labour-market factors'. Ask about the effects of two labour-market "
            "factors on staffing and costs in tourism and hospitality. Reorder the sector "
            "and outcomes within the stem. Pay and non-wage factors must remain possible."
        )
    if "government intervention may change incentives in " in question.prompt:
        demand_target += (
            "Discuss whether intervention can alter incentives in the named sector. "
            "Keep all policy instruments open, including regulation. Place incentives "
            "in the named sector before government intervention. Ask about the sector "
            "as a whole, covering both producers and consumers. Do not limit the task "
            "to firms, prescribe particular measures or assume incentives improve."
        )
    return f"""You are writing an unofficial A-Level Economics paper.

Use only this syllabus topic:
Topic ID: {topic.id}
Theme: {topic.theme}
Title: {topic.title}
Syllabus points (you must align every mark scheme bullet to these):
{points}

Write one genuinely new, independent Edexcel A-style question. Do not copy, reconstruct, or closely paraphrase any live, historic, or draft paper question.
Question number: {question.number}
Section: {question.section}
Marks: {question.marks}
Command word: {question.command_word}
Parts: {_parts_for_prompt(question)}
Stimulus kind: {question.stimulus_kind or "none"}
Draft intent: {question.prompt}
Verified source context: {question.source_text[:1600] or "none"}
Authoring task: {"Return a new one- or two-sentence fictional scenario context in question_text; do not repeat the multipart wrapper or any part prompt." if question.parts else "Return a materially new question that preserves the command word and source-reference pattern."}
{demand_target}

Style rules:
- Match the command word exactly: {question.command_word}.
- Preserve the command word and source reference pattern from the draft intent.
- Keep question_text to at most {max(12, len(question.prompt.split()) + 2)} words so it fits the measured examiner-paper layout.
- Preserve these specification scope terms verbatim when present: {", ".join(_required_scope_terms(question)) or "none"}.
- Preserve the exact task framing. In particular, do not turn a question asking for one likely effect on an outcome into a question about how a policy tool is used.
- 12-mark questions usually use discuss whether, discuss the extent, or to what extent.
- 10-mark questions usually use assess whether, assess the, or to what extent.
- For Section A, match the stimulus kind: graph, table, pay-off matrix, line graph or short context.
- The verified source text, source reference, options, keyed answer, mark breakdown, mark scheme and indicative content are immutable. Do not return or rewrite them.
- Do not add instructions such as 'Consider both positive and negative arguments' or 'include relevant theories'.
- Do not include '(4 marks)' or similar mark text in any question or part text.
- If parts are supplied, rewrite each part separately rather than combining the parts into the main question text.
- Do not start part prompts with labels such as '(a)', 'a)' or 'Question 1(a)' because labels are rendered separately.
- Graph data is fixed. Return an empty graph_params object.
- Return every supplied part label exactly once. Return an empty parts array when Parts is none.

VERIFIED MARKING IS IMMUTABLE. Return only the compact authoring fields below.

Return JSON only with this schema:
{{
  "question_text": "string",
  "graph_params": {{}},
  "parts": {json.dumps([{"label": part.label, "prompt": "string"} for part in question.parts])}
}}
"""


def _parts_for_prompt(question: QuestionBlueprint) -> str:
    if not question.parts:
        return "none"
    return "; ".join(
        f"({part.label}) {part.marks} marks, {part.command_word}: {part.prompt}"
        for part in question.parts
    )


def _resume_question(
    question: QuestionBlueprint, stored: dict[str, object]
) -> QuestionBlueprint:
    """Check the exact saved JSON before model validation can coerce input."""
    immutable = _uses_review_only_generation(question)
    expected = question.model_dump(mode="json")
    if immutable:
        expected["provenance"] = "reviewed-deterministic-contract"
    else:
        expected["provenance"] = "ai-authored-stem-reviewed-contract"
        expected["prompt"] = stored.get("prompt")
    if not same_json(stored, expected):
        raise ValueError("stored question differs from its reviewed contract")
    candidate = QuestionBlueprint.model_validate(stored)
    if not immutable:
        _validate_ai_question(
            question, candidate.model_copy(update={"provenance": question.provenance})
        )
    return candidate


def _independent_working(question: QuestionBlueprint) -> dict[str, str]:
    """Attach public calculations to the editor request only after reconciling credit."""
    working = {}
    for part in question.parts:
        if part.command_word not in {"mcq", "calculate"}:
            continue
        projection = _question_solver_projection(question, part)
        solution = IndependentSolver().solve_if_deterministic(
            projection.item, projection.evidence
        )
        if solution is None or question.source_instance is None:
            raise ValueError(
                f"Part {part.label} cannot be solved from the printed data"
            )
        require_solution_matches_scheme(
            solution, projection.item, expected_choice=projection.expected_choice
        )
        if part.command_word == "calculate":
            calculation = calculation_working(question.source_instance, part.marks)
            (answer,) = solution.answer_slots.values()
            working[part.label] = f"{calculation} = {answer}"
        else:
            working[part.label] = " ".join(solution.steps)
    return working


def _review_immutable_question(
    client: JSONGenerationClient,
    blueprint: PaperBlueprint,
    question: QuestionBlueprint,
    topic: SyllabusTopic,
) -> QuestionBlueprint:
    compact = getattr(client, "compact_local_ollama", False) is True
    if compact and (
        question.stimulus_kind
        in {
            "ped_data_table",
            "financial_market_context",
            "shutdown_cost_table",
            "labour_inactivity_context",
            "imperfect_information_context",
        }
        or (
            question.stimulus_kind == "ad_as_diagram"
            and any(
                "conflicts between inflation" in part.prompt for part in question.parts
            )
        )
        or (
            question.stimulus_kind == "context_extract"
            and any(
                part.prompt.startswith("Draw a negative production externality")
                for part in question.parts
            )
        )
    ):
        _review_printed_source_parts(client, question)
    else:
        specification = _review_specification(topic, question, blueprint)
        if compact and question.stimulus_kind in {
            "elasticity_data_table",
            "current_account_line_chart",
        }:
            specification["independent_working_by_part"] = _independent_working(
                question
            )
        require_independent_review(
            client,
            item_id=f"question-{question.number}",
            subject="Edexcel A-level Economics A",
            blueprint=_multipart_review_view(question),
            candidate=_multipart_review_view(question),
            specification=specification,
        )
    reviewed = question.model_copy(
        update={"provenance": "reviewed-deterministic-contract"}
    )
    return reviewed


def _compact_stem(question: QuestionBlueprint) -> _BoundSourceStem | None:
    if (
        (question.topic_id, question.marks) == ("1.3", 5)
        and (question.section, question.source_reference)
        in {
            ("A", "Figure 1 and Extract A"),
            ("B", "Figure 3 and Extract D"),
        }
        and not question.parts
        and "negative production externality" in question.prompt
        and "untreated chemical waste" in question.source_text.casefold()
    ):
        return _BoundSourceStem(
            "Choose a verb to describe the producers' action in this extract. "
            "Return verb as discharging or releasing.\n"
            + next(
                line
                for line in re.split(r"(?<=[.!?])\s+", question.source_text)
                if "untreated chemical waste" in line.casefold()
            ),
            ("discharging", "releasing"),
            "explain how a negative production externality from {focus} untreated chemical waste affects market output and economic welfare.",
            _review_printed_externality,
            field="verb",
            output_budget=96,
            feedback="Choose discharging or releasing from the supplied extract.",
        )
    if (
        (question.topic_id, question.marks) == ("3.5", 8)
        and (question.section, question.source_reference)
        in {
            ("A", "Figure 2 and Extract A"),
            ("B", "Extract E"),
        }
        and not question.parts
        and "unfilled specialist vacancies in healthcare and pharmaceuticals"
        in question.source_text.casefold()
    ):
        return _BoundSourceStem(
            "Choose a concise focus for a two-factor question about specialist vacancies. "
            "Return focus as 'staffing and operating costs' or 'capacity and costs'.",
            ("staffing and operating costs", "capacity and costs"),
            "examine two labour-market factors that could affect {focus} in healthcare and pharmaceuticals.",
            _review_printed_labour_case,
            feedback="Choose one of the supplied labour-market focuses.",
        )
    bound = _bound_source_stem(question)
    if bound is not None or question.topic_id == "2.6":
        return bound
    if scenario := _open_effect(question):
        links = ("impact on", "consequence for")
        frame = f"explain one likely {{focus}} {scenario.outcome} arising from {scenario.event}."
        return _BoundSourceStem(
            f"With reference to {question.source_reference}, {frame.format(focus='___')}\n"
            f"Leave its direction open. Return focus as '{links[0]}' or '{links[1]}'.",
            links,
            frame,
            review=None,  # Use the full independent review.
        )
    return None


def _author_question(
    client: JSONGenerationClient,
    blueprint: PaperBlueprint,
    question: QuestionBlueprint,
    topic: SyllabusTopic,
    repair_feedback: str,
) -> QuestionBlueprint:
    compact = getattr(client, "compact_local_ollama", False) is True
    bound_stem = _compact_stem(question) if compact else None
    base_prompt = (
        bound_stem.instruction
        if bound_stem is not None
        else build_question_prompt(question, topic, blueprint.paper_id)
    )
    failure = repair_feedback
    rejected: dict[tuple[str, str], str] = {}
    for attempt in range(1, 4):
        retry_prompt = (
            base_prompt
            if not failure
            else f"{base_prompt}\nPrevious attempt rejected: {failure}\nCorrect every issue in the next response."
        )
        request = (
            bound_stem.request(retry_prompt, seed=blueprint.seed, attempt=attempt)
            if bound_stem is not None
            else make_request(
                retry_prompt,
                OutputContract(
                    "edexcel",
                    immutable_marking=True,
                    part_count=min(6, len(question.parts)),
                ),
                generation_seed=blueprint.seed,
                attempt=attempt,
            )
        )
        payload = request_json(client, request)
        if bound_stem is not None:
            focus = payload.get(bound_stem.field)
            if focus not in bound_stem.choices:
                failure = bound_stem.feedback
                if attempt == 3:
                    raise ValueError(f"question-{question.number}: {failure}")
                continue
            wording = bound_stem.frame.format(focus=focus)
            question_text = (
                f"With reference to {question.source_reference}, {wording}"
                if question.source_reference
                else wording[0].upper() + wording[1:]
            )
        else:
            question_text = _merge_question_text(
                question, str(payload.get("question_text") or ""), for_review=True
            )
        source_text = (
            question.source_text
            if repair_feedback
            else _merge_source_text(
                str(payload.get("source_text") or ""),
                question.source_text,
                question,
            )
        )
        # A repeated stem and source must keep the editor's original veto.
        key = (question_text, source_text)
        if key in rejected:
            failure = rejected[key]
            continue
        # Never copy generated graph geometry, credit or allocation data.
        candidate = question.model_copy(
            update={"prompt": question_text, "source_text": source_text}
        )
        try:
            _validate_ai_question(question, candidate)
            if bound_stem is not None and bound_stem.review is not None:
                bound_stem.review(client, candidate)
            else:
                require_independent_review(
                    client,
                    item_id=f"question-{question.number}",
                    subject="Edexcel A-level Economics A",
                    blueprint=_multipart_review_view(question),
                    candidate=_multipart_review_view(candidate),
                    specification=_review_specification(topic, candidate, blueprint),
                )
            return candidate.model_copy(
                update={"provenance": "ai-authored-stem-reviewed-contract"}
            )
        except GenerationEvidenceError as error:
            kind = error.details.get("kind")
            if kind in {"context_capacity", "provider_capability"}:
                raise
            failure = str(error)
            if bound_stem is not None and kind == "independent_editor_rejection":
                failure += " Choose a different focus."
                rejected[key] = failure
        except ValueError as error:
            failure = str(error)
            if bound_stem is not None:
                rejected[key] = failure
    raise ValueError(
        f"question-{question.number} failed after 3 authoring attempts: {failure}"
    )


def generate_questions_with_ollama(
    client: JSONGenerationClient,
    blueprint: PaperBlueprint,
    syllabus: Syllabus,
    progress: ProgressCallback | None = None,
    checkpoint_store: AssessmentCheckpointStore | None = None,
    *,
    repair_feedback: str = "",
    source_blueprint: PaperBlueprint | None = None,
) -> PaperBlueprint:
    emit = progress or (lambda _message: None)
    total = len(blueprint.questions)
    results: dict[int, QuestionBlueprint] = {}
    # Local concurrency is opt-in and independent of hosted batching/fallback policy.
    local_workers = local_generation_workers(client)
    supports_parallel = getattr(
        client,
        "supports_parallel_generation",
        not isinstance(client, OllamaClient),
    )
    max_workers = max(1, min(total, 4)) if supports_parallel else 1

    def _build_task(
        question_index: int,
        question: QuestionBlueprint,
        checkpoint_store=checkpoint_store,
    ) -> tuple[QuestionBlueprint, str]:
        index = question_index + 1
        checkpoint_key = f"question-{question.number}"
        if checkpoint_store is not None:
            stored = checkpoint_store.load_payload(checkpoint_key)
            if stored is not None:
                try:
                    candidate = _resume_question(question, stored)
                except (ValueError, TypeError):
                    checkpoint_store.discard_item(checkpoint_key)
                else:
                    return (
                        candidate,
                        f"Resumed reviewed question {index}/{total}: {question.number}",
                    )
        try:
            topic = syllabus.get_topic(question.topic_id)
        except KeyError as error:
            raise ValueError(
                f"unknown topic {question.topic_id!r} for question {question.number}"
            ) from error
        if local_workers == 1:
            emit(
                f"Generating question {index}/{total}: {question.number} "
                f"(Section {question.section}, {question.marks} marks, {topic.title})"
            )
        if _uses_review_only_generation(question):
            reviewed = _review_immutable_question(client, blueprint, question, topic)
            if checkpoint_store is not None:
                checkpoint_store.save_payload(
                    checkpoint_key,
                    reviewed.model_dump(mode="json"),
                )
            return (
                reviewed,
                f"Reviewed immutable question {index}/{total}: "
                f"{question.number} ({topic.title})",
            )
        candidate = _author_question(
            client, source_blueprint or blueprint, question, topic, repair_feedback
        )
        if checkpoint_store is not None:
            checkpoint_store.save_payload(
                checkpoint_key,
                candidate.model_dump(mode="json"),
            )
        return (
            candidate,
            f"Generated and reviewed question {index}/{total}: "
            f"{question.number} ({topic.title})",
        )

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

    def admit(index, result, deferred):
        candidate = result[0]
        checkpoint_key = f"question-{candidate.number}"
        seen_prompts: set[str] = set()
        try:
            for question in [*results.values(), candidate]:
                admit_parent_prompt(question, seen_prompts)
        except ValueError:
            # Older releases may have cached both conflicting questions. Keep
            # admitted work and unrelated keys; evict only this refused item.
            if checkpoint_store is not None:
                checkpoint_store.discard_item(checkpoint_key)
                if deferred is not None:
                    deferred.changes.pop(checkpoint_key, None)
            raise
        if deferred is not None:
            deferred.commit_item(checkpoint_key)
        results[index] = candidate

    if local_workers > 1 or max_workers > 1:
        completed_messages: dict[int, str] = {}
        next_message = 0

        def accept(index, result):
            nonlocal next_message
            admit(index, result, jobs[index][2])
            if local_workers == 1:
                completed_messages[index] = result[1]
                while next_message in completed_messages:
                    emit(completed_messages.pop(next_message))
                    next_message += 1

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
            lambda job: _build_task(*job),
            workers=local_workers if local_workers > 1 else max_workers,
            on_result=accept,
            progress=report,
        )
    elif max_workers == 1:
        for job in jobs:
            result = _build_task(*job)
            admit(job[0], result, job[2])
            emit(result[1])
    questions = [results[i] for i in range(total)]
    return blueprint.model_copy(update={"questions": questions})


# Run an independent demand-only gate over every rendered question item.
def repair_edexcel_question(
    original: PaperBlueprint,
    assessment: PaperBlueprint,
    syllabus: Syllabus,
    _config: object,
    client: JSONGenerationClient,
    progress: ProgressCallback | None,
    item_id: str,
    findings: tuple[PaperFinding, ...],
) -> PaperBlueprint:
    match = re.fullmatch(r"questions\.(\d+)", multipart_review_owner(item_id))
    if match is None or int(match[1]) >= len(original.questions):
        raise ValueError(
            f"whole-paper review could not locate the Edexcel question at {item_id}"
        )
    index = int(match[1])
    question = original.questions[index]
    if _uses_review_only_generation(question):
        raise ValueError(
            f"whole-paper review cannot rewrite the fixed Edexcel question at {item_id}"
        )
    # Restrict the work to the rejected question, but retain the complete
    # section for both reviewers to reconstruct any shared printed extract.
    selected = original.model_copy(update={"questions": [question]})
    selected = generate_questions_with_ollama(
        client,
        selected,
        syllabus,
        progress=progress,
        repair_feedback=repair_evidence(findings),
        source_blueprint=original,
    )
    checked = review_blueprint_difficulty(
        client, selected, syllabus, progress, source_blueprint=original
    )
    questions = list(assessment.questions)
    questions[index] = checked.questions[0]
    return assessment.model_copy(update={"questions": questions})


def review_blueprint_difficulty(
    client: JSONGenerationClient,
    blueprint: PaperBlueprint,
    syllabus: Syllabus,
    progress: ProgressCallback | None = None,
    *,
    source_blueprint: PaperBlueprint | None = None,
) -> PaperBlueprint:

    emit = progress or (lambda _message: None)
    profile = profile_for(
        "pearson-edexcel/economics-a-2015",
        _normalise_profile_paper_id(blueprint.paper_id),
    )
    item_count = sum(
        len(_question_demand_items(question)) for question in blueprint.questions
    )
    jobs = []
    for question in blueprint.questions:
        items = _question_demand_items(question)
        for item, part in zip(items, question.parts or (question,), strict=True):
            label = str(item.get("label") or question.number)
            jobs.append((question, part, item, label))

    def review(job):
        question, part, item, label = job
        topic = syllabus.get_topic(question.topic_id)
        projection = _question_solver_projection(question, part)
        solver_item = projection.item
        solution = IndependentSolver(client).solve(solver_item, projection.evidence)
        require_solution_matches_scheme(
            solution, solver_item, expected_choice=projection.expected_choice
        )
        return require_difficulty_review(
            client,
            item_id=f"question-{question.number}-{label}",
            subject="Edexcel A-level Economics A",
            candidate=_difficulty_candidate(question, part, solver_item=solver_item),
            target=build_item_demand_target(item, profile),
            specification=_review_specification(
                topic, question, source_blueprint or blueprint
            ),
            canonical_solution=solution,
        ).model_dump(mode="json")

    def report(index, completed):
        question, _, _, label = jobs[index]
        display = f"{question.number}{label}" if question.parts else question.number
        emit(f"Calibrating difficulty {completed}/{item_count}: {display}")

    workers = getattr(client, "parallel_review_workers", 1)
    if workers == 1:
        evidence_rows = []
        for index, job in enumerate(jobs):
            report(index, index + 1)
            evidence_rows.append(review(job))
    else:
        evidence_rows = map_reviews(jobs, review, workers=workers, progress=report)

    reviewed_questions: list[QuestionBlueprint] = []
    position = 0
    for question in blueprint.questions:
        count = len(question.parts) if question.parts else 1
        evidences = evidence_rows[position : position + count]
        position += count
        if question.parts:
            parts = [
                part.model_copy(update={"difficulty_evidence": evidence})
                for part, evidence in zip(question.parts, evidences, strict=True)
            ]
            reviewed_questions.append(question.model_copy(update={"parts": parts}))
        else:
            reviewed_questions.append(
                question.model_copy(update={"difficulty_evidence": evidences[0]})
            )
    return blueprint.model_copy(update={"questions": reviewed_questions})


def _normalise_profile_paper_id(paper_id: str) -> str:
    return str(paper_id).removeprefix("paper_").removeprefix("paper-")


def _question_solver_item(
    question: QuestionBlueprint, part: QuestionPart | QuestionBlueprint
) -> dict[str, object]:
    return _question_solver_projection(question, part).item


def _difficulty_candidate(
    question: QuestionBlueprint,
    part: QuestionPart | QuestionBlueprint,
    *,
    solver_item: dict[str, object] | None = None,
) -> DifficultyCandidateProjection:
    return edexcel_difficulty_candidate_projection(
        question=question,
        part=part,
        review_content=(
            solver_item
            if solver_item is not None
            else _question_solver_projection(question, part).item
        ),
    )


@dataclass(frozen=True)
class _SolverProjection:
    item: dict[str, object]
    evidence: tuple[EvidenceRecord, ...]
    expected_choice: str | None


_PRIVATE_STIMULUS_KEYS = {
    "assessment_contract",
    "correct_choice",
    "correct_option",
    "difficulty_evidence",
    "indicative_content",
    "mark_breakdown",
    "mark_scheme",
    "structured_mark_scheme",
}


def _assert_public_stimulus(value: object) -> None:
    if isinstance(value, dict):
        private = _PRIVATE_STIMULUS_KEYS.intersection(value)
        if private:
            raise ValueError(
                f"solver evidence contains private assessment fields: {sorted(private)}"
            )
        for child in value.values():
            _assert_public_stimulus(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            _assert_public_stimulus(child)


def _validate_solver_projection(
    item: dict[str, object],
    evidence: list[EvidenceRecord] | tuple[EvidenceRecord, ...],
) -> None:
    stimulus = item.get("stimulus")
    if not isinstance(stimulus, dict):
        raise ValueError("Edexcel solver stimulus must be a public mapping")
    _assert_public_stimulus(stimulus)
    source_id = stimulus.get("source_id")
    if source_id is None:
        if evidence:
            raise ValueError("source-free Edexcel item cannot register evidence")
        return
    if not isinstance(source_id, str) or not source_id.strip():
        raise ValueError("Edexcel source identity must be non-empty")
    identities = [record.id for record in evidence]
    if len(evidence) != 1 or len(set(identities)) != len(identities):
        raise ValueError("Edexcel item requires one unique selected source")
    if identities != [source_id]:
        raise ValueError("Edexcel evidence identity differs from selected source")
    try:
        public_source = decode_evidence(evidence[0].text)
        matches = same_json(public_source, stimulus)
    except (ValueError, TypeError, RecursionError) as error:
        raise ValueError(
            "Edexcel evidence must contain the public source JSON"
        ) from error
    _assert_public_stimulus(public_source)
    if not matches or public_source != stimulus:
        raise ValueError("Edexcel evidence differs from selected public source")


def _question_solver_projection(
    question: QuestionBlueprint, part: QuestionPart | QuestionBlueprint
) -> _SolverProjection:
    options = getattr(part, "options", [])
    expected_choice = None
    correct_choice = None
    if options:
        labels = [option.label.strip().casefold() for option in options]
        if any(not label for label in labels) or len(set(labels)) != len(labels):
            raise ValueError("Edexcel choice labels must be non-empty and unique")
        key = str(getattr(part, "correct_option", "")).strip().casefold()
        matches = [index for index, label in enumerate(labels) if label == key]
        if len(matches) != 1:
            raise ValueError("Edexcel correct option must select one labelled choice")
        correct_choice = matches[0]
        expected_choice = options[correct_choice].text
    stimulus = candidate_stimulus_data(question)
    item = {
        **part.model_dump(mode="json"),
        "id": f"question-{question.number}-{getattr(part, 'label', question.number)}",
        "context": [question.prompt, question.source_text]
        if question.parts
        else question.source_text,
        "stimulus": stimulus,
        "kind": "multiple_choice" if options else question.stimulus_kind,
        "choices": [option.text for option in options],
        "authoring_context": {
            "expected_answer_form": (
                "numeric"
                if part.command_word.casefold() in {"calculate", "determine"}
                else "constructed_response"
            ),
            **(
                {
                    "economics_input_contract": {
                        "source": question.source_instance.model_dump(mode="json"),
                        "source_fingerprint": question.source_instance.fingerprint(),
                        "requested_prompt": part.prompt,
                        "marks": part.marks,
                    }
                }
                if question.source_instance
                and (
                    part.command_word == "calculate"
                    or (
                        part.command_word == "mcq"
                        and question.stimulus_kind == "terms_of_trade_index_chart"
                    )
                )
                else {}
            ),
        },
    }
    if correct_choice is not None:
        item["correct_choice"] = correct_choice
    evidence = (
        (
            EvidenceRecord(
                id=str(stimulus.get("source_id", "")),
                text=json.dumps(stimulus, ensure_ascii=False, sort_keys=True),
            ),
        )
        if question.source_instance is not None
        else ()
    )
    _validate_solver_projection(item, evidence)
    return _SolverProjection(
        item=item,
        evidence=evidence,
        expected_choice=expected_choice,
    )


def _question_demand_items(question: QuestionBlueprint) -> list[dict[str, object]]:
    shared = {
        "kind": question.stimulus_kind or "written",
        "context": question.source_text,
        "source_reference": question.source_reference,
    }
    if question.parts:
        return [
            {
                **shared,
                "label": part.label,
                "marks": part.marks,
                "command_word": part.command_word,
                "prompt": part.prompt,
                "assessment_objectives": part.assessment_objectives,
            }
            for part in question.parts
        ]
    return [
        {
            **shared,
            "label": question.number,
            "marks": question.marks,
            "command_word": question.command_word,
            "prompt": question.prompt,
            "assessment_objectives": question.assessment_objectives,
        }
    ]


# Keep a multipart review focused on the rendered part-level guidance.
def _multipart_review_view(question: QuestionBlueprint) -> QuestionBlueprint:

    if not question.parts:
        return question
    return question.model_copy(
        update={
            "mark_breakdown": "",
            "mark_scheme": [],
            "indicative_content": [],
        }
    )


def _has_printed_quantity(credit: str, quantity: str) -> bool:
    """Match a whole printed amount, so £4,000 cannot stand in for £4."""
    return (
        re.search(
            rf"(?<![\w£+−-])(?<!\d[.,]){re.escape(quantity)}(?![\w%]|[.,]\d)",
            credit,
        )
        is not None
    )


def _valid_choice(part: QuestionPart) -> bool:
    labels = [option.label for option in part.options]
    answers = {" ".join(option.text.casefold().split()) for option in part.options}
    return (
        labels == list("ABCD")
        and part.correct_option in labels
        and len(answers) == 4
        and "" not in answers
    )


def _review_contrasts(
    client: JSONGenerationClient, *, stem: str, choices: list[str]
) -> ReviewResult:
    """Require the same economic interpretation in two different positions.

    These private alternatives put the supported interpretation first in source.
    A student-facing question must instead retain its printed order and key.
    """
    # Stable across checkpoint resumes and parallel workers. Neither request
    # discloses the expected letter or the other presentation's verdict.
    offset = hashlib.sha256(stem.encode("utf-8")).digest()[0] % 4
    ordered = choices[offset:] + choices[:offset]
    key = (-offset) % 4
    first = review_printed_choice(
        client, stem=stem, choices=ordered, credited_index=key
    )
    if not first.approved:
        return first
    return review_printed_choice(
        client, stem=stem, choices=ordered[::-1], credited_index=3 - key
    )


def _review_printed_source_parts(
    client: JSONGenerationClient, question: QuestionBlueprint
) -> None:
    written_parts = [part for part in question.parts if not part.options]
    choices_with_options = [part for part in question.parts if part.options]
    if len(written_parts) != 1 or len(choices_with_options) != 1:
        raise ValueError("Printed source review needs one written part and one choice")
    written = written_parts[0]
    choice = choices_with_options[0]
    if not _valid_choice(choice):
        raise ValueError("Printed source review requires a keyed set of A-D options")
    source = candidate_stimulus_data(question)
    if question.stimulus_kind == "ped_data_table":
        rows = source["rows"]
        if [row[0] for row in rows] != ["Age group", "16-18", "Adult"]:
            raise ValueError("the elasticity question needs its two age groups")
        young, adult = (Decimal(row[1]) for row in rows[1:])
        if not (young < adult < 0):
            raise ValueError(
                "the printed coefficients do not support the stated comparison"
            )
        credit = " ".join(written.mark_scheme)
        if not all(_has_printed_quantity(credit, row[1]) for row in rows[1:]):
            raise ValueError(
                "the application credit does not match the printed coefficients"
            )
        printed = "\n".join(" | ".join(row) for row in rows)
        choice_context = (
            "Price responsiveness is compared by absolute PED. "
            f"The printed coefficients have magnitudes {abs(young)} (16–18) and {abs(adult)} (adult).\n"
            + printed
        )
        check = "What does this marking credit link to greater price responsiveness?"
        choices = [
            "A relevant determinant of demand elasticity applied to the younger group",
            "The age of the consumers alone, with no economic explanation",
            "The algebraic order of the two negative coefficients alone",
            "A change in quantity supplied",
        ]
    elif question.stimulus_kind == "shutdown_cost_table":
        rows = source["rows"]
        if len(rows) != 2 or rows[0] != ["Output", "Price", "AVC", "AC"]:
            raise ValueError(
                "the shutdown comparison needs the printed output, price, AVC and AC"
            )
        output, price, avc, ac = (Decimal(cell.removeprefix("£")) for cell in rows[1])
        contribution = price - avc
        operating_loss = (ac - price) * output
        shutdown_loss = (ac - avc) * output
        if not (output > 0 and 0 < operating_loss < shutdown_loss and contribution > 0):
            raise ValueError(
                "the printed values do not support continuing production at a loss"
            )
        credit = " ".join(written.mark_scheme)
        if not all(
            _has_printed_quantity(credit, f"£{value:,}")
            for value in (contribution, operating_loss, shutdown_loss)
        ):
            raise ValueError("the shutdown credit must use the printed amounts")
        printed = "\n".join(" | ".join(row) for row in rows)
        check = "Which short-run decision follows from the marking and its comparison?"
        choices = [
            "Continue producing, because the loss is smaller than the shutdown loss",
            "Shut down, because the shutdown loss is smaller",
            "Continue producing, because the firm makes a profit",
            "Either decision gives the same loss",
        ]
    elif question.stimulus_kind == "financial_market_context":
        printed = source["source_text"]
        choice_context = printed
        if not printed or not any(
            printed in line for line in written.mark_scheme if line.startswith("AO2")
        ):
            raise ValueError("market rigging credit must use the printed bank example")
        check = "What behaviour does this credit identify as rigging the market?"
        choices = [
            "Deliberately sharing information to distort market prices",
            "Providing ordinary credit to customers",
            "Buying currency at the quoted rate",
            "Providing a forward contract to manage risk",
        ]
    elif question.stimulus_kind == "imperfect_information_context":
        printed = source["source_text"]
        choice_context = printed
        if not printed or not any(
            printed in line for line in written.mark_scheme if line.startswith("AO2")
        ):
            raise ValueError(
                "the information failure credit must apply the printed quality problem"
            )
        check = "How does the marking connect imperfect information to welfare loss?"
        choices = [
            "Buyers misjudge quality and consume a different quantity from the fully informed choice",
            "Buyers and sellers already share all relevant information",
            "The product becomes scarce regardless of its quality",
            "Information cannot influence demand",
        ]
    elif question.stimulus_kind == "context_extract":
        printed = source["source_text"]
        choice_context = printed
        check = "Which diagram is credited by the printed task and marking?"
        choices = [
            "Social cost above private cost, with market output beyond the efficient output and the welfare loss marked",
            "Social cost below private cost, with output below the efficient level",
            "A demand shift without either cost curve",
            "A supply curve with no labelled outputs or welfare loss",
        ]
    elif question.stimulus_kind == "labour_inactivity_context":
        printed = source["source_text"]
        choice_context = printed
        if not printed or not any(
            printed in line for line in written.mark_scheme if line.startswith("AO2")
        ):
            raise ValueError(
                "the inactivity credit must apply the printed labour-force change"
            )
        check = "What effect of increased inactivity does this marking describe?"
        choices = [
            "A smaller effective labour supply can reduce productive potential",
            "All inactive people necessarily count as unemployed",
            "A larger effective labour supply raises productive potential",
            "Inactivity guarantees that every unemployed person finds work",
        ]
    else:
        printed = source["source_text"]
        choice_context = printed
        check = "What trade-off does the marking credit for higher borrowing costs?"
        choices = [
            "Lower inflation pressure with weaker output and a risk of higher unemployment",
            "Higher inflation pressure with stronger output",
            "Higher borrowing costs with no effect on expenditure",
            "Lower interest rates and higher borrowing",
        ]
    written_review = _review_contrasts(
        client,
        stem="\n".join([check, printed, written.prompt, *written.mark_scheme]),
        choices=choices,
    )
    if not written_review.approved:
        raise ValueError(
            f"question-{question.number}({written.label}) failed printed source and credit review: {written_review.issues}"
        )
    if question.stimulus_kind == "shutdown_cost_table":
        correct_text = "The firm covers its variable costs but makes a loss overall"
        supported = [
            option.label for option in choice.options if option.text == correct_text
        ]
        if supported != [choice.correct_option]:
            raise ValueError(
                "the shutdown option does not match the printed cost comparison"
            )
        _verify_printed_amounts(
            client,
            "Copy these three printed values in pounds. Return price, avc and ac.\n"
            + "\n".join(
                f"{label}: {value}"
                for label, value in zip(rows[0][1:], rows[1][1:], strict=True)
            ),
            {"price": price, "avc": avc, "ac": ac},
        )
        return
    if question.stimulus_kind == "labour_inactivity_context":
        expected = "A decrease in the productive potential of the economy"
        if [option.label for option in choice.options if option.text == expected] != [
            choice.correct_option
        ]:
            raise ValueError(
                "the inactivity option must describe reduced productive potential"
            )
        # The written review above independently checks the same causal premise.
        return
    choice_review = review_printed_choice(
        client,
        stem=f"{choice_context}\n{choice.prompt}",
        choices=[option.text for option in choice.options],
        credited_index="ABCD".index(choice.correct_option),
    )
    if not choice_review.approved:
        raise ValueError(
            f"question-{question.number}({choice.label}) failed printed choice review: {choice_review.issues}"
        )


def _verify_printed_amounts(
    client: JSONGenerationClient, prompt: str, amounts: dict[str, Decimal]
) -> None:
    result = request_json(
        client,
        GenerationRequest(
            prompt,
            "review",
            {
                "type": "object",
                "required": list(amounts),
                "additionalProperties": False,
                "properties": {name: {"type": "number"} for name in amounts},
            },
            temperature=0,
            output_budget=64,
        ),
    )
    if result.keys() != amounts.keys() or not all(
        type(result[name]) in (int, float) and Decimal(str(result[name])) == expected
        for name, expected in amounts.items()
    ):
        raise ValueError("the editor did not recover the requested printed amounts")


def _review_printed_externality(
    client: JSONGenerationClient, question: QuestionBlueprint
) -> None:
    source = candidate_stimulus_data(question)
    givens = source["givens"]
    market = Decimal(givens["Market output (million doses)"])
    efficient = Decimal(givens["Socially efficient output (million doses)"])
    cost = Decimal(givens["External marginal cost per dose"].removeprefix("£"))
    excess = market - efficient
    credit = " ".join(question.mark_scheme)
    if not (cost > 0 and excess > 0) or not all(
        _has_printed_quantity(credit, phrase)
        for phrase in (
            f"{market} million",
            f"{efficient} million",
            f"£{cost}",
            f"{excess} million",
        )
    ):
        raise ValueError(
            "the externality credit must use the printed output and cost data"
        )
    cost_sentence = next(
        (
            line
            for line in re.split(r"(?<=[.!?])\s+", source["source_text"])
            if "external marginal" in line.casefold()
        ),
        None,
    )
    if cost_sentence is None:
        raise ValueError("Missing printed external marginal cost sentence")
    _verify_printed_amounts(
        client,
        "Read the extract sentence. Copy the external marginal cost per dose in pounds into cost_per_dose.\n"
        + cost_sentence,
        {"cost_per_dose": cost},
    )
    credit_review = _review_contrasts(
        client,
        stem="\n".join(
            [
                "Which causal chain does this marking reward?",
                question.prompt,
                *question.mark_scheme,
            ]
        ),
        choices=[
            "Private costs omit the third-party cost, so output exceeds the efficient quantity and welfare is lost",
            "Private costs include the third-party cost, so output is below the efficient quantity",
            "Social cost is below private cost, so extra output raises total welfare",
            "The third-party cost has no effect on efficient output",
        ],
    )
    if not credit_review.approved:
        raise ValueError(f"externality review failed: {credit_review.issues}")


def _review_printed_labour_case(
    client: JSONGenerationClient, question: QuestionBlueprint
) -> None:
    source = candidate_stimulus_data(question)["source_text"]
    measures = specialist_labour_measures(source)
    if measures is None:
        raise ValueError("Missing specialist labour figures in the printed extract")
    label, vacancies, weeks, pay, turnover = measures
    credit = " ".join(question.mark_scheme)
    if not question.source_reference.endswith(f"Extract {label}") or not all(
        phrase in credit
        for phrase in (
            f"Use Extract {label}: vacancies rose by {vacancies},",
            f"the median vacancy lasted {weeks} weeks,",
            f"annual staff turnover reached {turnover} despite a {pay} wage rise.",
        )
    ):
        raise ValueError(
            "the labour-market credit must use the printed vacancy change, duration, pay and turnover"
        )
    _verify_printed_amounts(
        client,
        "Copy the percentage rise in vacancies into vacancies_percent.\n"
        + source.split(". ", 1)[0],
        {"vacancies_percent": Decimal(vacancies.removesuffix("%"))},
    )
    semantic = _review_contrasts(
        client,
        stem="\n".join(
            [
                "Which two distinct labour factors does the marking credit?",
                *question.mark_scheme[:6],
            ]
        ),
        choices=[
            "Time and barriers to train specialists, and conditions affecting retention",
            "Changes in the price of medicine and the consumer tax rate",
            "Unemployment benefits and central-bank interest rates",
            "Two descriptions of the same vacancy statistic",
        ],
    )
    if not semantic.approved:
        raise ValueError(f"labour-market review failed: {semantic.issues}")


@dataclass(frozen=True)
class _BoundSourceStem:
    instruction: str
    choices: tuple[str, ...]
    frame: str
    review: Callable[[JSONGenerationClient, QuestionBlueprint], None] | None
    field: str = "focus"
    output_budget: int = 64
    feedback: str = "Choose one of the supplied question focuses."

    def request(self, prompt: str, *, seed: int, attempt: int) -> GenerationRequest:
        return GenerationRequest(
            prompt,
            "authoring_component",
            {
                "type": "object",
                "required": [self.field],
                "additionalProperties": False,
                "properties": {
                    self.field: {"type": "string", "enum": list(self.choices)}
                },
            },
            generation_seed=seed,
            attempt=attempt,
            output_budget=self.output_budget,
        )


def _short_run_supply_market(question: QuestionBlueprint) -> str:
    """Use the sector printed in the price/quantity comparison, including on resume."""
    if (
        question.topic_id != "1.2.3"
        or question.marks != 5
        or not question.source_reference.startswith("Figure ")
    ):
        return ""
    match = re.search(r"prices in (.+?) increased by \d+%", question.source_text)
    return match[1] if match else ""


def _bound_source_stem(question: QuestionBlueprint) -> _BoundSourceStem | None:
    case = question.source_text.casefold()
    if question.parts:
        return None
    if (
        (question.section, question.marks) == ("B", 8)
        and not question.source_reference
        and question.topic_id in {"3.6", "4.3"}
        and question.prompt.startswith("Examine two factors")
    ):
        scenario = SCENARIOS[question.topic_id]
        return _BoundSourceStem(
            "Choose whether the two factors are shaping or determining the effect. Return focus.",
            ("shaping", "determining"),
            f"examine two factors {{focus}} how {scenario.event} affects {scenario.outcome}.",
            _review_bound_factors,
        )
    if (
        (question.section, question.marks) == ("B", 10)
        and not question.source_reference
        and question.topic_id in {"3.6", "4.3"}
        and question.prompt.startswith("Assess the likely effects")
    ):
        scenario = SCENARIOS[question.topic_id]
        return _BoundSourceStem(
            f"Choose a verb for how {scenario.event} could affect {scenario.outcome}. "
            "Return focus as 'affect' or 'influence'.",
            ("affect", "influence"),
            f"assess how {scenario.event} could {{focus}} {scenario.outcome}.",
            _review_bound_assessment,
        )
    if (
        (question.section, question.marks) == ("C", 25)
        and not question.source_reference
        and question.prompt.startswith("Evaluate the likely effects of ")
    ):
        event, separator, outcome = (
            question.prompt.removeprefix("Evaluate the likely effects of ")
            .removesuffix(".")
            .partition(" on ")
        )
        if separator:
            return _BoundSourceStem(
                f"Choose a verb for how {event} could affect {outcome}. "
                "Return focus as 'affect' or 'influence'.",
                ("affect", "influence"),
                f"evaluate how {event} could {{focus}} {outcome}.",
                _review_bound_assessment,
            )
    if (
        (question.section, question.topic_id, question.marks) == ("B", "1.2.3", 5)
        and question.source_reference == "Figure 3 and Extract D"
        and "capacity, contracts and access to inputs" in case
        and (market := _short_run_supply_market(question))
    ):
        return _BoundSourceStem(
            "Choose whether to ask why supply is price inelastic or why it responds weakly "
            "to price in the short run. Return focus.",
            ("is relatively price inelastic", "responds weakly to a price rise"),
            f"explain one reason why supply {{focus}} in the short run in {market}.",
            _review_bound_short_run_supply,
        )
    if not question.source_reference.startswith("Extract "):
        return None
    if (question.section, question.topic_id, question.marks) == ("B", "4.3", 5) and (
        "trains local workers" in case and "buys some domestic inputs" in case
    ):
        return _BoundSourceStem(
            "Choose a verb for a question about the effect of foreign direct investment "
            "on development. Return focus as 'influence' or 'shape'.",
            ("influence", "shape"),
            "explain one way foreign direct investment could {focus} economic development.",
            _review_bound_fdi,
        )
    if (question.section, question.topic_id, question.marks) == ("B", "3.6", 5) and (
        "price ceiling below" in case
    ):
        return _BoundSourceStem(
            "Choose a verb for a question about the effect of a binding maximum price. "
            "Return focus as 'affect' or 'influence'.",
            ("affect", "influence"),
            "explain one way a binding maximum price could {focus} firms and consumers.",
            _review_bound_price_ceiling,
        )
    prefix = f"With reference to {question.source_reference}, "
    if (
        question.topic_id == "1.4"
        and question.marks == 12
        and "without reimbursement" in case
        and "inspection fee" in case
        and question.prompt.startswith(
            prefix + "discuss whether government intervention may change incentives in "
        )
    ):
        context = question.prompt.removeprefix(
            prefix + "discuss whether government intervention may change incentives in "
        )
        return _BoundSourceStem(
            "Choose a short phrase for how policy might change incentives. "
            "Return focus as 'could reshape' or 'can alter'.",
            ("could reshape", "can alter"),
            "discuss whether government intervention {focus} incentives in " + context,
            _review_bound_intervention,
        )
    if (
        (question.section, question.topic_id, question.marks) == ("B", "3.3", 8)
        and "flour cost" in case
        and question.prompt.startswith(prefix + "examine two factors")
    ):
        return _BoundSourceStem(
            "Choose a verb describing the effect of higher production costs on profits "
            "and output. Return focus as 'affect' or 'influence'.",
            ("affect", "influence"),
            "examine two factors that determine how higher production costs {focus} firms' profits and output.",
            _review_bound_factors,
        )
    if (
        (question.section, question.marks) in {("B", 12), ("B", 15)}
        and question.topic_id in {"3.6", "4.3"}
        and question.number in {"6(d)", "6(e)"}
    ):
        scenario = SCENARIOS[question.topic_id]
        dependency = f"{scenario.event} for {scenario.outcome}"
        return (
            _BoundSourceStem(
                "Choose a noun for a question weighing whether benefits exceed costs. "
                "Return focus as 'benefits' or 'gains'.",
                ("benefits", "gains"),
                f"discuss whether the {{focus}} of {dependency} are likely to outweigh the costs.",
                _review_bound_assessment,
            )
            if question.marks == 12
            else _BoundSourceStem(
                "Choose a verb for how the policy could affect outcomes in the short and long run. "
                "Return focus as 'affect' or 'influence'.",
                ("affect", "influence"),
                f"discuss how {scenario.event} could {{focus}} {scenario.outcome} in the short and long run.",
                _review_bound_assessment,
            )
        )
    if question.section in {"A", "B"} and question.marks == 25:
        prefix = f"With reference to {question.source_reference}, "
        stem = question.prompt.removeprefix(prefix)
        demand = "evaluate the likely microeconomic and macroeconomic effects of "
        if stem.startswith(demand):
            subject = stem.removeprefix(demand)
            return _BoundSourceStem(
                "Choose the best way to phrase a synoptic evaluation covering both markets "
                "and the wider economy. Return focus as 'impact' or 'consequences'.\n"
                + subject,
                ("impact", "consequences"),
                "evaluate the microeconomic and macroeconomic {focus} of " + subject,
                _review_bound_synoptic_scope,
            )
    return None


def _review_bound_short_run_supply(
    client: JSONGenerationClient, question: QuestionBlueprint
) -> None:
    data = re.search(
        r"prices in .+? increased by (\d+)% in \d+, while quantity supplied increased by (\d+)%",
        question.source_text,
    )
    if not data:
        raise ValueError("the supply explanation needs both printed changes")
    price, quantity = map(Decimal, data.groups())
    credit = " ".join(question.mark_scheme)
    if (
        not 0 < quantity < price
        or not _has_printed_quantity(credit, f"{price}%")
        or not _has_printed_quantity(credit, f"{quantity}%")
        or "limited capacity" not in credit
        or "fixed contracts" not in credit
    ):
        raise ValueError(
            "the supply credit must match the two figures and the constraints"
        )
    result = _review_contrasts(
        client,
        stem="Which mechanism makes this short-run response possible?\n"
        + "\n".join([question.prompt, question.source_text]),
        choices=[
            "Fixed capacity, contracts or input delays can prevent a proportional expansion of output",
            "A price rise always raises quantity supplied by the same percentage",
            "Consumers' easier substitution increases the immediate production capacity of firms",
            "A count of active suppliers by itself establishes how elastic supply is",
        ],
    )
    if not result.approved:
        raise ValueError(f"short-run supply review failed: {result.issues}")


def _review_bound_assessment(
    client: JSONGenerationClient, question: QuestionBlueprint
) -> None:
    result = _review_contrasts(
        client,
        stem="Which answer structure satisfies the question and its evaluation credit?\n"
        + "\n".join(
            [
                question.prompt,
                question.source_text,
                *(
                    point
                    for point in question.mark_scheme
                    if point.startswith("Evaluation ")
                ),
            ]
        ),
        choices=[
            "Explain likely effects and assess when competing effects or qualifications matter",
            "List names or definitions of two effects without explaining them",
            "Explain one effect and assume it applies equally in every setting",
            "Calculate an outcome without providing an assessment",
        ],
    )
    if not result.approved:
        raise ValueError(f"assessment review failed: {result.issues}")


def _review_bound_synoptic_scope(
    client: JSONGenerationClient, question: QuestionBlueprint
) -> None:
    if (
        not question.source_text.strip()
        or not any("up to 16 KAA marks" in point for point in question.mark_scheme)
        or not any("up to 9 marks" in point for point in question.mark_scheme)
    ):
        raise ValueError(
            "the synoptic task requires its printed extract and both mark budgets"
        )
    result = _review_contrasts(
        client,
        stem="Which response meets the scope of this question?\n"
        + "\n".join([question.prompt, question.source_text]),
        choices=[
            "Use the extract to weigh effects on individual markets or agents and on the wider economy",
            "Use the extract only to describe what happens in a single market",
            "Analyse only the economy-wide impact and omit how individual agents are affected",
            "Summarise the extract without developing any economic arguments",
        ],
    )
    if not result.approved:
        raise ValueError(f"synoptic source review failed: {result.issues}")
    result = _review_contrasts(
        client,
        stem="Which approach meets the top evaluation band for this question?\n"
        + "\n".join([question.prompt, *question.mark_scheme[8:11]]),
        choices=[
            "Weigh conditions with source evidence and use them to justify a judgement",
            "Name several points but leave their importance and conclusion unexplained",
            "Report one figure with no economic argument",
            "Treat both sides as equally important whatever the evidence shows",
        ],
    )
    if not result.approved:
        raise ValueError(f"synoptic evaluation review failed: {result.issues}")


def _review_bound_factors(
    client: JSONGenerationClient, question: QuestionBlueprint
) -> None:
    reviewed = _review_contrasts(
        client,
        stem="\n".join(
            [
                "What work must an answer do for this eight-mark question?",
                question.prompt,
                *([question.source_text] if question.source_reference else []),
                *question.mark_scheme,
            ]
        ),
        choices=[
            "Examine two distinct factors and explain how their effects can vary",
            "Name a factor only and give no explanation",
            "Give one effect with no condition or alternative",
            "Give an overall judgement without explaining any factors",
        ],
    )
    if not reviewed.approved:
        raise ValueError(f"factor review failed: {reviewed.issues}")


def _review_bound_price_ceiling(
    client: JSONGenerationClient, question: QuestionBlueprint
) -> None:
    credit = " ".join(question.mark_scheme)
    if not all(
        term in credit
        for term in (
            question.source_reference,
            "below the existing equilibrium",
            "rising maintenance costs",
        )
    ):
        raise ValueError("the price-ceiling credit must use the printed service case")
    result = _review_contrasts(
        client,
        stem="\n".join(
            [
                "Which market effect of the binding price ceiling does the marking credit?",
                question.prompt,
                *question.mark_scheme,
            ]
        ),
        choices=[
            "Quantity demanded exceeds quantity supplied and some customers may be rationed",
            "Quantity supplied exceeds quantity demanded",
            "The equilibrium price necessarily stays legal",
            "The ceiling automatically removes suppliers' costs",
        ],
    )
    if not result.approved:
        raise ValueError(f"price-ceiling review failed: {result.issues}")


def _review_bound_fdi(
    client: JSONGenerationClient, question: QuestionBlueprint
) -> None:
    credit = " ".join(question.mark_scheme)
    if not all(
        term in credit
        for term in (
            question.source_reference,
            "trains local workers",
            "domestic inputs",
        )
    ):
        raise ValueError("FDI marking must use the printed factory example")
    result = _review_contrasts(
        client,
        stem="\n".join(
            [
                "Which possible development effect can follow from the marked factory example?",
                question.prompt,
                *question.mark_scheme,
            ]
        ),
        choices=[
            "Training and purchases from local suppliers can raise skills and incomes",
            "Profit repatriation necessarily increases the income retained locally",
            "The project has no possible effect on local employment",
            "A foreign factory cannot purchase any locally produced inputs",
        ],
    )
    if not result.approved:
        raise ValueError(f"FDI review failed: {result.issues}")


def _review_bound_intervention(
    client: JSONGenerationClient, question: QuestionBlueprint
) -> None:
    credit = " ".join(question.mark_scheme)
    if not all(
        term in credit
        for term in (question.source_reference, "unreimbursed", "inspection fee")
    ):
        raise ValueError(
            "intervention marking must engage with the printed source and qualifications"
        )
    result = _review_contrasts(
        client,
        stem="\n".join(
            [
                "Does the marking ask the student to compare the possible effects of policies?",
                question.prompt,
                *(
                    point
                    for point in question.mark_scheme
                    if "tax" in point or "inspection fee" in point
                ),
            ]
        ),
        choices=[
            "Compare how policy changes incentives and the conditions that limit those effects",
            "Assume every policy succeeds in the same way",
            "State the name of a tax with no explanation",
            "Calculate the reported price change only",
        ],
    )
    if not result.approved:
        raise ValueError(f"intervention review failed: {result.issues}")


def _review_specification(
    topic: SyllabusTopic,
    question: QuestionBlueprint,
    blueprint: PaperBlueprint | None = None,
) -> dict[str, object]:
    printed_sources: dict[str, object] = {}
    placement = "Candidate source projection; question stem and part-level responses are reviewed separately."
    if blueprint is not None and blueprint.paper_id == "paper_3":
        section = [q for q in blueprint.questions if q.section == question.section]
        if len(section) == 5:
            extracts = paper_three_extracts(
                question.section, [q.source_text for q in section], paragraphs=True
            )
            for label, text in extracts.items():
                if label in question.source_reference:
                    printed_sources[label] = text
                    paragraphs = text.splitlines()
                    if (
                        len(paragraphs) > 1
                        and paragraphs.count(question.source_text) == 1
                    ):
                        position = paragraphs.index(question.source_text) + 1
                        placement = (
                            f"{label} is shared by several questions. For {question.number}, "
                            f"source_text is paragraph {position} of {len(paragraphs)}. "
                            "Check this paragraph and any cited figure against the whole "
                            "extract. Other paragraphs may address different tasks."
                        )
        match = re.search(r"Figure (\d+)", question.source_reference)
        if match and question.source_instance:
            source = question.source_instance
            printed_sources[case_figure_title(int(match.group(1)))] = (
                source.printed_case_rows() if source.rows else source.context
            )
    return {
        **({"printed_sources": printed_sources} if printed_sources else {}),
        "topic": topic.model_dump(mode="json"),
        "rendered_stimulus": {
            **candidate_stimulus_data(question),
            "description": _stimulus_description(question.stimulus_kind),
            "source_text": question.source_instance.context
            if question.source_instance
            else question.source_text,
            "placement": placement,
        },
    }


def _stimulus_description(kind: str) -> str:
    if kind == "cost_revenue_graph":
        return (
            "The paper renders labelled costs/revenues and output axes for the "
            "candidate's AR, MR, AC and MC diagram before both subparts."
        )
    return ""


def _clean_prompt(prompt: str, *, keep_source_labels: bool = False) -> str:
    cleaned = re.sub(r"[\(\[]\s*\d+\s*marks?\s*[\)\]]", "", prompt, flags=re.IGNORECASE)
    cleaned = re.sub(
        r"\(Total\s+for\s+(Question\s+)?\d+\s*=\s*\d+\s*marks?\s*\)",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    if not keep_source_labels:
        cleaned = re.sub(
            r"\bfigure\s+\d+\b", "the diagram", cleaned, flags=re.IGNORECASE
        )
        cleaned = re.sub(r"\btable\s+\d+\b", "the table", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(
        r"\bconsider both positive and negative arguments to support your answer\.?",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r",?\s*considering both positive and negative impacts?\.?",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"\b(?:include|use)\s+relevant\s+economic\s+theor(?:y|ies)\s+to\s+support\s+your\s+(?:discussion|answer)\.?",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"\byou\s+should\s+weigh\s+up\s+both\s+sides\b",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"\bexplore\s+both\s+(?:sides\s+of\s+the\s+)?argument",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"\bbring\s+in\s+relevant\s+economic\s+concepts\b",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r",?\s*both\s+in\s+the\s+short\s+run\s+and\s+the\s+long\s+run\.?",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"\bon\s+firm's\b", "on a firm's", cleaned, flags=re.IGNORECASE)
    return " ".join(cleaned.split())


def _validate_ai_question(
    original: QuestionBlueprint,
    candidate: QuestionBlueprint,
) -> None:
    """An authored stem may change only the prompt, including on replay."""
    for field in (
        "section",
        "number",
        "marks",
        "command_word",
        "topic_id",
        "stimulus_kind",
        "choice_group",
    ):
        if not same_json(getattr(original, field), getattr(candidate, field)):
            raise ValueError(
                f"question-{original.number} changed an immutable blueprint field"
            )
    expected = original.model_copy(update={"prompt": candidate.prompt})
    # Reject malformed model copies before serialisation. Python equality alone
    # also treats numeric and Boolean values as interchangeable.
    if candidate != expected or not same_json(
        candidate.model_dump(mode="json"), expected.model_dump(mode="json")
    ):
        raise ValueError(f"question-{original.number} changed verified assessment data")
    _validate_stem(original, candidate)
    _validate_question_credit(candidate)


def _validate_stem(original: QuestionBlueprint, candidate: QuestionBlueprint) -> None:
    if not candidate.prompt.strip():
        raise ValueError(f"question-{original.number} returned empty question text")
    maximum_stem_words = max(12, len(original.prompt.split()) + 2)
    if len(candidate.prompt.split()) > maximum_stem_words:
        raise ValueError(
            f"question-{original.number} exceeds the {maximum_stem_words}-word stem word budget"
        )
    candidate_scope_text = candidate.prompt.casefold().replace("firms'", "firm's")
    if scenario := _open_effect(original):
        # A direction in the printed cause (e.g. a fall in income) is required.
        # A direction supplied for the outcome gives away part of the answer.
        framing = candidate_scope_text.replace(scenario.event.casefold(), "").replace(
            scenario.outcome.casefold(), ""
        )
        if re.search(
            r"\b(increas(?:e[sd]?|ing)|decreas(?:e[sd]?|ing)|ris(?:es?|ing)|falls?|falling|higher|lower|grew|declines?|reduced)\b",
            framing,
        ):
            raise ValueError(
                f"question-{original.number} must leave the direction open. "
                f"Ask how {scenario.outcome} might change. Include {scenario.event}."
            )
    if "one chain of effects" in original.prompt and not re.search(
        r"\bone (?:connected |linked |causal )?(?:chain|sequence)\b",
        candidate_scope_text,
    ):
        raise ValueError(
            f"question-{original.number} requires one connected chain covering all three groups"
        )
    if (
        original.topic_id == "2.6"
        and original.marks == 5
        and (
            "one likely effect" not in candidate.prompt.casefold()
            or "on inflation" not in candidate.prompt.casefold()
        )
    ):
        raise ValueError(
            f"question-{original.number} changed the required effect-on-inflation task framing"
        )
    issues = []
    if not original.parts and not _matches_expected_question_style(
        original, candidate.prompt
    ):
        opening = (
            f"With reference to {original.source_reference}, {original.command_word}"
            if original.source_reference
            else original.command_word.capitalize()
        )
        issues.append(f"must preserve the source and command. Begin with '{opening}'")
    if _hospitality_labour_task(original) and (
        not re.search(
            r"\bexamine two (?:labour[- ]market )?factors\b", candidate_scope_text
        )
        or not re.search(r"\blabour[- ]market\b", candidate_scope_text)
    ):
        issues.append(
            "must examine two labour-market factors, including their effects on staffing and costs"
        )
    missing_scope_terms = [
        term
        for term in _required_scope_terms(original)
        if term not in candidate_scope_text
    ]
    if missing_scope_terms:
        issues.append(
            "changed required scope term(s): " + ", ".join(missing_scope_terms)
        )
    if issues:
        raise ValueError(f"question-{original.number} " + ". ".join(issues))
    original_text = " ".join(
        [original.prompt, *(part.prompt for part in original.parts)]
    )
    candidate_text = " ".join(
        [candidate.prompt, *(part.prompt for part in candidate.parts)]
    )
    validate_economics_causal_direction(
        " ".join(
            [
                candidate_text,
                *candidate.mark_scheme,
                *candidate.indicative_content,
                *(
                    point
                    for part in candidate.parts
                    for point in [*part.mark_scheme, *part.indicative_content]
                ),
            ]
        )
    )
    assert_materially_new(
        original_text,
        candidate_text,
        item_id=f"question-{original.number}",
        similarity_limit=0.9,
        preserve_numbers=False,
    )


def _validate_question_credit(candidate: QuestionBlueprint) -> None:
    for candidate_part in candidate.parts:
        _validate_content_lists(
            candidate_part.marks,
            candidate_part.mark_scheme,
            candidate_part.indicative_content,
            item_id=f"question-{candidate.number}-{candidate_part.label}",
        )
        if (
            candidate_part.options or candidate_part.correct_option
        ) and not _valid_choice(candidate_part):
            raise ValueError(
                f"question-{candidate.number}-{candidate_part.label} "
                "has invalid multiple-choice data"
            )
    if not candidate.parts:
        _validate_content_lists(
            candidate.marks,
            candidate.mark_scheme,
            candidate.indicative_content,
            item_id=f"question-{candidate.number}",
        )
    if (
        candidate.stimulus_kind
        and candidate.graph_params.kind
        and (
            (
                candidate.graph_params.eq_price is not None
                and not 20 <= candidate.graph_params.eq_price <= 200
            )
            or (
                candidate.graph_params.eq_quantity is not None
                and not 30 <= candidate.graph_params.eq_quantity <= 300
            )
        )
    ):
        raise ValueError(
            f"question-{candidate.number} has out-of-range graph parameters"
        )


def _validate_content_lists(
    marks: int,
    mark_scheme: list[str],
    indicative_content: list[str],
    *,
    item_id: str,
) -> None:
    scheme = [item.strip() for item in mark_scheme if item.strip()]
    indicative = [item.strip() for item in indicative_content if item.strip()]
    minimum = min(8, max(1, marks))
    indicative_minimum = min(6, max(1, marks))
    if len(set(item.casefold() for item in scheme)) < minimum:
        raise ValueError(f"{item_id} has insufficient specific marking guidance")
    if (
        marks >= 5
        and len(set(item.casefold() for item in indicative)) < indicative_minimum
    ):
        raise ValueError(f"{item_id} has insufficient indicative content")


def _hospitality_labour_task(question: QuestionBlueprint) -> bool:
    return (
        question.topic_id == "3.5"
        and question.marks == 8
        and "chef and hospitality-supervisor vacancies" in question.source_text
    )


def _required_scope_terms(question: QuestionBlueprint) -> tuple[str, ...]:
    prompt = question.prompt.casefold().replace("firms'", "firm's")
    terms = [
        "non-profit objectives",
        "training, childcare and infrastructure",
    ]
    if market := _short_run_supply_market(question):
        terms.append(market.casefold())
    if _hospitality_labour_task(question):
        terms.extend(
            ("examine two", "factors", "staffing", "costs", "tourism and hospitality")
        )
    if "government intervention may change incentives in " in prompt:
        sector = prompt.partition("government intervention may change incentives in ")[
            2
        ].rstrip(".?")
        terms.extend(("government intervention", f"incentives in {sector}"))
    scenario = SCENARIOS.get(question.topic_id)
    if scenario is not None:
        for scope in (
            scenario.event,
            scenario.outcome,
            *scenario.outcome.split(" and "),
        ):
            normalised = scope.replace("firms'", "firm's")
            if normalised in prompt:
                terms.append(normalised)
    return tuple(dict.fromkeys(term for term in terms if term in prompt))


def _merge_question_text(
    question: QuestionBlueprint, generated: str, *, for_review: bool = False
) -> str:
    if question.parts:
        if question.section == "A" and question.stimulus_kind:
            return question.prompt
        source = " ".join(question.source_text.split())
        if source:
            sentence = re.split(r"(?<=[.!?])\s+", source, maxsplit=1)[0]
            return " ".join(sentence.split()[:50])
        return f"This question concerns {question.source_title or question.topic_id}."
    cleaned = _clean_prompt(generated, keep_source_labels=True)
    restored = _restore_source_reference(cleaned, question.source_reference)
    # Validation needs the actual reply to give useful feedback on rejected attempts.
    if not for_review and not _matches_expected_question_style(question, restored):
        return question.prompt
    return restored


# Keep calibrated Section A stimuli aligned with rendered assessment data.
def _uses_review_only_generation(question: QuestionBlueprint) -> bool:
    return question.section == "A" and bool(question.stimulus_kind)


def _restore_source_reference(prompt: str, source_reference: str) -> str:
    restored = prompt
    if not source_reference:
        return restored
    figure = re.search(r"Figure\s+\d+", source_reference, flags=re.IGNORECASE)
    table = re.search(r"Table\s+\d+", source_reference, flags=re.IGNORECASE)
    extract = re.search(r"Extract\s+[A-Z]", source_reference, flags=re.IGNORECASE)
    if figure:
        restored = re.sub(
            r"\bthe diagram\b", figure.group(0), restored, count=1, flags=re.IGNORECASE
        )
    if table:
        restored = re.sub(
            r"\bthe table\b", table.group(0), restored, count=1, flags=re.IGNORECASE
        )
    if extract:
        restored = re.sub(
            r"\bthe extract\b", extract.group(0), restored, count=1, flags=re.IGNORECASE
        )
    return restored


def _has_word_starts(text: str, *words: str) -> bool:
    lowered = text.lstrip()
    for word in words:
        pattern = rf"^(?:critically\s+)?{re.escape(word)}\b"
        if re.search(pattern, lowered):
            return True
    return False


def _matches_expected_question_style(question: QuestionBlueprint, prompt: str) -> bool:
    command_text = prompt.strip().casefold()
    source = question.source_reference.casefold()
    if source:
        # A partial match such as "Figure 2" must not stand in for
        # "Figure 2 and Extract A". Allow the citation at either end.
        reference = re.escape(source)
        if source == "source material":
            reference = rf"(?:the )?{reference}"
        citation = rf"with reference to {reference}"
        leading = re.match(rf"{citation},\s+", command_text)
        if leading:
            command_text = command_text[leading.end() :]
        elif not re.search(rf"\b{citation}[.?!]?$", command_text):
            return False
    elif question.prompt.casefold().startswith("with reference to the evidence,"):
        command_text = command_text.removeprefix("with reference to the evidence,")

    if question.marks == 15 and question.section == "B":
        return _has_word_starts(command_text, "discuss")
    if question.marks == 12:
        return _has_word_starts(
            command_text, "discuss whether", "discuss the extent", "to what extent"
        )
    if question.marks == 10:
        if command_text.startswith("assess how "):
            bound = _bound_source_stem(question)
            return bound is not None and any(
                command_text == bound.frame.format(focus=focus).casefold()
                for focus in bound.choices
            )
        return _has_word_starts(
            command_text, "assess whether", "assess the", "to what extent"
        )
    if question.marks == 8:
        return _has_word_starts(command_text, "examine")
    if question.marks == 5 and question.section in {"A", "B"}:
        return _has_word_starts(command_text, "explain")
    if question.marks == 25:
        return _has_word_starts(command_text, "evaluate", "to what extent")
    return _has_word_starts(command_text, question.command_word.casefold())


def _merge_source_text(
    generated: str, fallback: str, question: QuestionBlueprint
) -> str:
    if question.section == "A" and question.stimulus_kind:
        return fallback
    cleaned = " ".join(generated.split())
    if not cleaned:
        return fallback
    lowered = cleaned.lower()
    if lowered.startswith("this source concerns"):
        cleaned = cleaned[len("this source concerns") :].strip()
        cleaned = cleaned[0].upper() + cleaned[1:] if cleaned else cleaned
    if (
        "may include evidence" in lowered
        or "|" in cleaned
        or "---" in cleaned
        or (question.section == "A" and len(cleaned) > 220)
        or (question.section == "B" and len(cleaned) < 700)
        or (question.section == "C" and len(cleaned) < 80)
    ):
        return fallback
    return cleaned
