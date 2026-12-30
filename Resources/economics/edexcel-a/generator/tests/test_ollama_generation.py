import re
from pathlib import Path

import pytest
from pastpapergen.generator import build_paper_blueprint
from pastpapergen.ollama_client import (
    _clean_prompt,
    _merge_question_text,
    _merge_source_text,
    _validate_ai_question,
    generate_questions_with_ollama,
    review_blueprint_difficulty,
)
from pastpapergen.paper_configs import load_builtin_paper_config
from pastpapergen.syllabus import load_syllabus

from Backend.Core.assessment_checkpoints import (
    AssessmentCheckpointStore,
    identity_for_blueprint,
)
from Backend.Core.events import GenerationUpdate
from tests.generator_fixtures import json_array, json_object
from tests.support.solver_responses import complete_solver_response

GUIDANCE = [
    "AO1: Defines the exact syllabus concept used in the question.",
    "AO1: Distinguishes the concept from a plausible alternative.",
    "AO2: Applies the concept directly to the stated market context.",
    "AO2: Uses the evidence in the source to support the application.",
    "AO3: Develops a causal chain from incentives to market outcomes.",
    "AO3: Explains the likely effect on consumers and producers.",
    "AO4: Identifies a condition that could change the predicted effect.",
    "AO4: Reaches a supported judgement tied to the question.",
]


@pytest.mark.parametrize(
    ("paper", "seed", "number", "source"),
    [
        ("paper_1", 26094618, "6(a)", "Extract A"),
        ("paper_2", 26094619, "6(a)", "Extract A"),
        ("paper_3", 26094620, "1(c)", "Extract B"),
        ("paper_1", 26094618, "6(c)", ""),
        ("paper_2", 26094619, "6(c)", ""),
        ("paper_3", 26094620, "1(d)", "Extract C"),
        ("paper_3", 26094620, "1(e)", "Extract C"),
        ("paper_1", 26094618, "6(d)", "Extract C"),
        ("paper_1", 26094618, "6(e)", "Extract D"),
        ("paper_1", 26094618, "7", ""),
        ("paper_2", 26094619, "6(d)", "Extract C"),
        ("paper_2", 26094619, "6(e)", "Extract D"),
        ("paper_3", 26094620, "2(a)", "Figure 3 and Extract D"),
        ("paper_3", 26094620, "2(b)", "Extract E"),
        ("paper_3", 26094620, "2(c)", "Extract E"),
        ("paper_3", 26094620, "2(d)", "Extract E"),
        ("paper_3", 26094620, "2(e)", "Extract F"),
    ],
)
def test_compact_source_wording_keeps_the_printed_reference(
    paper, seed, number, source
):
    from pastpapergen.ollama_client import _bound_source_stem

    syllabus = load_syllabus(Path(__file__).parents[1] / "data" / "syllabus_seed.json")
    blueprint = build_paper_blueprint(
        load_builtin_paper_config(paper), syllabus, seed=seed
    )
    question = next(
        question for question in blueprint.questions if question.number == number
    )
    bound = _bound_source_stem(question)
    assert bound is not None and question.source_reference == source
    for focus in bound.choices:
        wording = bound.frame.format(focus=focus)
        stem = (
            f"With reference to {source}, {wording}"
            if source
            else wording[0].upper() + wording[1:]
        )
        _validate_ai_question(question, question.model_copy(update={"prompt": stem}))
        assert stem != question.prompt


@pytest.mark.parametrize(
    ("paper", "seed", "number", "part_index", "expected_steps"),
    [
        ("paper_1", 26094618, "1", 0, 3),
        ("paper_1", 26094618, "1", 1, 1),
        ("paper_1", 26094618, "2", 0, 3),
        ("paper_1", 26094618, "2", 1, 1),
        ("paper_2", 26094619, "1", 0, 1),
        ("paper_2", 26094619, "1", 1, 1),
        ("paper_3", 26094620, "1(a)", 0, 3),
        ("paper_3", 26094620, "1(b)", 0, 4),
        ("paper_3", 26080120, "2(a)", 0, 3),
        ("paper_3", 26080120, "2(b)", 0, 4),
    ],
)
def test_verified_workload_follows_the_printed_edexcel_source(
    paper, seed, number, part_index, expected_steps
):
    from pastpapergen.ollama_client import (
        _difficulty_candidate,
        _question_solver_projection,
    )

    from Backend.Core.independent_solver import (
        IndependentSolver,
        require_solution_matches_scheme,
    )
    from Backend.Core.model_review import _verified_source_workload

    syllabus = load_syllabus(Path(__file__).parents[1] / "data" / "syllabus_seed.json")
    blueprint = build_paper_blueprint(
        load_builtin_paper_config(paper), syllabus, seed=seed
    )
    question = next(
        question for question in blueprint.questions if question.number == number
    )
    part = question.parts[part_index] if question.parts else question
    if paper == "paper_3":
        action = (
            "explain how a negative production externality from discharging untreated "
            "chemical waste affects market output and economic welfare."
            if number.endswith("(a)")
            else "examine two labour-market factors that could affect capacity and "
            "costs in healthcare and pharmaceuticals."
        )
        stem = f"With reference to {question.source_reference}, {action}"
        part = part.model_copy(update={"prompt": stem})
    projection = _question_solver_projection(question, part)
    workload = _verified_source_workload(
        _difficulty_candidate(question, part, solver_item=projection.item)
    )
    solution = IndependentSolver().solve_if_deterministic(
        projection.item, projection.evidence
    )
    assert workload is not None and solution is not None
    assert len(solution.steps) == expected_steps
    assert solution.steps == workload.steps
    require_solution_matches_scheme(
        solution, projection.item, expected_choice=projection.expected_choice
    )
    if number in {"1(a)", "2(a)"}:
        figure, extract = question.source_reference.split(" and ")
        assert figure in solution.answer and extract in solution.answer
        assert "an excess of 17 million" in solution.answer
        assert "£6 per dose" in solution.answer


def test_edexcel_export_reconstructs_the_verified_source_workload():
    from pastpapergen.ollama_client import (
        _difficulty_candidate,
        _question_demand_items,
        _question_solver_projection,
    )

    from Backend.Core.assessment_package import _export_difficulty_candidate_projection
    from Backend.Core.independent_solver import IndependentSolver
    from Backend.Core.model_review import (
        require_difficulty_review,
        validate_saved_difficulty_evidence,
    )
    from Backend.Core.reference_demand import build_item_demand_target, profile_for

    class Editor:
        compact_local_ollama = True

        def generate_json(self, _prompt):
            return {"verdict": "pass", "failed_checks": []}

    syllabus = load_syllabus(Path(__file__).parents[1] / "data" / "syllabus_seed.json")
    paper = build_paper_blueprint(
        load_builtin_paper_config("paper_1"), syllabus, seed=26094618
    )
    question = paper.questions[0]
    part = question.parts[0]
    projection = _question_solver_projection(question, part)
    solution = IndependentSolver().solve_if_deterministic(
        projection.item, projection.evidence
    )
    assert solution is not None
    target = build_item_demand_target(
        _question_demand_items(question)[0],
        profile_for("pearson-edexcel/economics-a-2015", "1"),
    )
    receipt = require_difficulty_review(
        Editor(),
        item_id="1(a)",
        subject="Edexcel A-level Economics A",
        target=target,
        candidate=_difficulty_candidate(question, part, solver_item=projection.item),
        specification={},
        canonical_solution=solution,
    ).model_dump(mode="json")
    exported = _export_difficulty_candidate_projection(
        raw=part.model_dump(mode="json"),
        parent=question.model_dump(mode="json"),
        item={"difficulty_evidence": receipt},
        subject="economics",
        paper_number="1",
        path="questions.0.parts.0",
    )
    validate_saved_difficulty_evidence(
        receipt, target, item_id="1(a)", candidate=exported
    )


@pytest.mark.parametrize("workers", [1, 2])
def test_blueprint_receives_a_separate_reference_demand_review(workers) -> None:
    syllabus = load_syllabus(Path(__file__).parents[1] / "data" / "syllabus_seed.json")
    config = load_builtin_paper_config("paper_1")
    full = build_paper_blueprint(config, syllabus, seed=7)
    hardest = sorted(full.questions, key=lambda question: question.marks, reverse=True)[
        :2
    ]
    blueprint = full.model_copy(update={"questions": hardest})

    class Client:
        parallel_review_workers = workers

        def __init__(self) -> None:
            self.prompts: list[str] = []

        def generate_json(self, prompt: str) -> dict[str, object]:
            self.prompts.append(prompt)
            if "Independently solve" in prompt:
                return {
                    "answer": "A supported judgement.",
                    "steps": ["Analyse the evidence.", "Reach a judgement."],
                    "mark_points": ["Analyse the evidence."],
                    "evidence_ids": [],
                    "alternatives": [],
                    "partial_credit_boundaries": [],
                    "follow_through_rules": [],
                }
            return {
                "approved": True,
                "estimated_demand": "high",
                "reasoning_steps": 6,
                "tariff_fit": True,
                "command_word_fit": True,
                "context_fit": True,
                "profile_fit": True,
                "observed_cognitive_operations": [
                    "retrieve",
                    "apply",
                    "transform",
                    "explain",
                    "contextualise",
                    "analyse",
                    "integrate",
                    "judge",
                ],
                "cognitive_operations_fit": True,
                "reasoning_range_fit": True,
                "shortcut_resistant": True,
                "timing_fit": True,
                "scaffolding_fit": True,
                "estimated_minutes": 30.0,
                "issues": [],
            }

    client = Client()
    reviewed = review_blueprint_difficulty(client, blueprint, syllabus)

    difficulty_prompts = [
        prompt
        for prompt in client.prompts
        if "difficulty calibration specialist" in prompt
    ]
    assert len(difficulty_prompts) == 2
    assert '"reference_profile_fingerprint"' in difficulty_prompts[0]
    assert '"requires_judgement": true' in difficulty_prompts[0]
    assert reviewed.questions[0].difficulty_evidence["approved"] is True
    assert reviewed.questions[1].difficulty_evidence["approved"] is True
    assert [question.number for question in reviewed.questions] == [
        question.number for question in hardest
    ]


@pytest.mark.parametrize("paper_id", ["paper_1", "paper_2", "paper_3"])
def test_generation_and_package_use_identical_demand_targets(paper_id) -> None:
    from pastpapergen.ollama_client import _question_demand_items

    from Backend.Core.assessment_package import _extract_items
    from Backend.Core.reference_demand import build_item_demand_target, profile_for

    syllabus = load_syllabus(Path(__file__).parents[1] / "data" / "syllabus_seed.json")
    blueprint = build_paper_blueprint(
        load_builtin_paper_config(paper_id), syllabus, seed=7
    )
    profile = profile_for(
        "pearson-edexcel/economics-a-2015", paper_id.removeprefix("paper_")
    )
    original = [item for q in blueprint.questions for item in _question_demand_items(q)]
    exported = _extract_items(
        blueprint.model_dump(mode="json"),
        subject="economics",
        paper_number=paper_id.removeprefix("paper_"),
    )
    assert len(original) == len(exported)
    for before, after in zip(original, exported, strict=True):
        assert build_item_demand_target(before, profile) == build_item_demand_target(
            after, profile
        ), after["id"]


def test_solver_view_includes_chart_values_and_all_choices_without_answer_key() -> None:
    from pastpapergen.ollama_client import _question_solver_item

    from Backend.Core.independent_solver import IndependentSolver

    syllabus = load_syllabus(Path(__file__).parents[1] / "data" / "syllabus_seed.json")
    blueprint = build_paper_blueprint(
        load_builtin_paper_config("paper_2"), syllabus, seed=7
    )
    question = blueprint.questions[0]
    part = question.parts[0]
    captured = []

    class Client:
        def generate_json(self, prompt):
            captured.append(prompt)
            return complete_solver_response(
                {
                    "answer": part.options[0].text,
                    "mark_points": [part.options[0].text],
                    "steps": ["Read the chart"],
                }
            )

    item = _question_solver_item(question, part)
    IndependentSolver(Client()).solve(item, [])
    assert json_object(item["stimulus"])["values"]
    assert all(option.text in captured[0] for option in part.options)
    assert "correct_option" not in captured[0]
    assert "mark_scheme" not in captured[0]


@pytest.mark.parametrize(
    "kind", ["line_graph", "index_number_chart", "market_share_bar_chart", "data_table"]
)
def test_review_stimulus_uses_rendered_defaults(kind) -> None:
    from pastpapergen.models import QuestionBlueprint
    from pastpapergen.render_pdf import (
        _bar_chart_data,
        _table_rows,
        candidate_stimulus_data,
    )
    from pastpapergen.stimulus_data import line_chart_data

    question = QuestionBlueprint(
        section="A",
        number="1",
        marks=1,
        command_word="mcq",
        topic_id="test",
        prompt="Read the figure.",
        stimulus_kind=kind,
    )
    data = candidate_stimulus_data(question)
    if kind == "data_table":
        assert data["rows"] == _table_rows(kind)
    elif kind == "market_share_bar_chart":
        assert data["values"] == _bar_chart_data(kind)[2]
    else:
        assert data["values"] == line_chart_data(kind)[2]
        assert len(json_array(data["point_labels"])) == len(json_array(data["values"]))


class BlueprintAwareClient:
    supports_parallel_generation = True

    def generate_json(self, prompt: str) -> dict[str, object]:
        if "second-pass UK A-level assessment editor" in prompt:
            return {
                "approved": True,
                "factual_issues": [],
                "marking_issues": [],
                "source_issues": [],
                "difficulty_issues": [],
                "ambiguity_issues": [],
            }
        command = _line(prompt, "Command word")
        marks = int(_line(prompt, "Marks"))
        draft = _line(prompt, "Draft intent")
        reference_match = re.search(r"Extract [A-Z]", draft)
        reference = reference_match.group(0) if reference_match else ""
        question_text = _new_question(
            command=command,
            marks=marks,
            reference=reference,
            draft=draft,
        )
        draw = "4 marks, draw:" in _line(prompt, "Parts")
        part_a = (
            "Draw a cost and revenue diagram for a retailer choosing between "
            "two output objectives."
            if draw
            else (
                "With reference to the data above, explain how the evidence "
                "could alter a firm's pricing decision."
            )
        )
        return {
            "question_text": question_text,
            "source_text": "",
            "source_reference": reference,
            "mark_breakdown": "AO1 2, AO2 2, AO3 2, AO4 2",
            "indicative_content": GUIDANCE,
            "mark_scheme": GUIDANCE,
            "parts": [
                {
                    "label": "a",
                    "prompt": part_a,
                    "indicative_content": GUIDANCE,
                    "mark_scheme": GUIDANCE,
                },
                {
                    "label": "b",
                    "prompt": (
                        "Which one of the following is most likely to follow "
                        "from the changed incentive?"
                    ),
                    "options": [
                        {"label": "A", "text": "Output rises"},
                        {"label": "B", "text": "Scarcity disappears"},
                        {"label": "C", "text": "Demand becomes infinite"},
                        {"label": "D", "text": "All costs become fixed"},
                    ],
                    "correct_option": "A",
                    "indicative_content": [],
                    "mark_scheme": ["The only correct answer is A"],
                },
            ],
        }


class EmptyClient(BlueprintAwareClient):
    def generate_json(self, prompt: str) -> dict[str, object]:
        if "second-pass UK A-level assessment editor" in prompt:
            return super().generate_json(prompt)
        return {}


class RejectingReviewerClient(BlueprintAwareClient):
    def generate_json(self, prompt: str) -> dict[str, object]:
        if "second-pass UK A-level assessment editor" in prompt:
            return {
                "approved": False,
                "factual_issues": ["Unsupported causal claim"],
                "marking_issues": [],
                "source_issues": [],
                "difficulty_issues": [],
                "ambiguity_issues": [],
            }
        return super().generate_json(prompt)


def _line(prompt: str, label: str) -> str:
    match = re.search(rf"^{re.escape(label)}:\s*(.+)$", prompt, re.MULTILINE)
    assert match
    return match.group(1).strip()


def _new_question(*, command: str, marks: int, reference: str, draft: str) -> str:
    prefix = f"With reference to {reference}, " if reference else ""
    if "business expansion" in draft.casefold() and command == "explain":
        return (
            f"{prefix}explain how business expansion may affect firms' average "
            "costs and consumers."
        )
    if "business expansion" in draft.casefold() and command == "examine":
        return "Examine how business expansion may affect firms' average costs and consumers."
    if "business expansion" in draft.casefold() and command == "assess":
        return (
            f"{prefix}assess whether business expansion may affect firms' average "
            "costs and consumers."
        )
    if "business expansion" in draft.casefold() and command == "discuss":
        return (
            f"{prefix}discuss whether business expansion may affect firms' average "
            "costs and consumers."
        )
    if command == "evaluate" and draft.casefold().startswith(
        "evaluate the likely effects of "
    ):
        return "Evaluate how " + draft[len("Evaluate the likely effects of ") :]
    if marks == 5:
        return (
            f"{prefix}explain how changing production technology could alter "
            "a growing firm's unit costs."
        )
    if marks == 8:
        return "Examine two ways limited management capacity could constrain expansion."
    if marks == 10:
        return "Assess whether lower barriers to entry will always improve competition."
    if marks == 12:
        return (
            f"{prefix}discuss whether vertical integration is preferable to "
            "expanding within the firm's existing market."
        )
    if marks == 15:
        return (
            f"{prefix}discuss how a demerger may affect workers, consumers "
            "and long-run costs."
        )
    if marks == 25:
        return (
            "Evaluate the likely microeconomic effects of a sustained fall in "
            "market concentration."
        )
    return f"{command.title()} the likely effect of a change in market incentives."


def _paper(seed: int = 5):
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_1")
    return syllabus, build_paper_blueprint(config, syllabus, seed=seed)


def test_generation_reviews_fixed_stimuli_and_reauthors_extended_questions() -> None:
    syllabus, blueprint = _paper()
    events: list[str | GenerationUpdate] = []

    generated = generate_questions_with_ollama(
        BlueprintAwareClient(),
        blueprint,
        syllabus,
        progress=events.append,
    )

    for original, candidate in zip(
        blueprint.questions, generated.questions, strict=True
    ):
        original_text = " ".join(
            [original.prompt, *(part.prompt for part in original.parts)]
        )
        candidate_text = " ".join(
            [candidate.prompt, *(part.prompt for part in candidate.parts)]
        )
        if original.section == "A" and original.stimulus_kind:
            assert (
                candidate.model_copy(update={"provenance": original.provenance})
                == original
            )
            assert candidate.provenance == "reviewed-deterministic-contract"
        else:
            assert candidate_text != original_text
        assert candidate.marks == original.marks
        assert candidate.topic_id == original.topic_id
        assert [part.prompt for part in candidate.parts] == [
            part.prompt for part in original.parts
        ]
    assert isinstance(events[0], str) and isinstance(events[-1], str)
    assert events[0].startswith("Generating question 1/12: 1 ")
    assert events[-1].startswith("Generated and reviewed question 12/12: 8 ")


@pytest.mark.parametrize("workers", [0, 1, 2])
def test_generation_resumes_family_questions_from_checkpoint(
    tmp_path: Path,
    workers: int,
) -> None:
    syllabus, blueprint = _paper()
    identity = identity_for_blueprint(
        {
            "paper_id": blueprint.paper_id,
            "seed": 5,
            "blueprint": blueprint.model_dump(mode="json"),
        },
        provider="ollama",
        model="test",
        prompt_version="edexcel-economics-v1",
    )
    store = AssessmentCheckpointStore(tmp_path / "job.json", identity)

    class Client(BlueprintAwareClient):
        provider = "ollama" if workers else "openai"
        supports_parallel_generation = not workers
        parallel_review_workers = workers or 1

    generated = generate_questions_with_ollama(
        Client(),
        blueprint,
        syllabus,
        checkpoint_store=store,
    )

    class NoCallsClient(Client):
        def generate_json(self, _prompt: str) -> dict[str, object]:
            raise AssertionError("accepted Edexcel questions must resume")

    resumed = generate_questions_with_ollama(
        NoCallsClient(),
        blueprint,
        syllabus,
        checkpoint_store=store,
    )

    assert resumed == generated


def test_resume_validation_rejects_changed_verified_marking_data() -> None:
    _syllabus, blueprint = _paper(seed=26080122)
    question = blueprint.questions[7]
    stale = question.model_copy(update={"mark_scheme": question.mark_scheme[:10]})

    with pytest.raises(ValueError, match="verified assessment data"):
        _validate_ai_question(question, stale)


def test_generated_stem_cannot_exceed_reference_word_budget() -> None:
    _syllabus, blueprint = _paper(seed=26080122)
    question = blueprint.questions[7]
    verbose = question.model_copy(
        update={
            "prompt": question.prompt
            + " with additional unnecessary wording that changes the page rhythm"
        }
    )

    with pytest.raises(ValueError, match="stem word budget"):
        _validate_ai_question(question, verbose)


def test_generated_stem_preserves_required_specification_scope() -> None:
    _syllabus, blueprint = _paper(seed=26080122)
    question = blueprint.questions[6]
    narrowed = question.model_copy(
        update={
            "prompt": "Examine two conflicts between profit maximisation and revenue maximisation objectives."
        }
    )

    with pytest.raises(ValueError, match="required scope term"):
        _validate_ai_question(question, narrowed)

    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    paper_two = build_paper_blueprint(
        load_builtin_paper_config("paper_2"), syllabus, seed=26080123
    )
    policy_question = paper_two.questions[8]
    broadened = policy_question.model_copy(
        update={
            "prompt": "With reference to Extract C, discuss the likely effectiveness of supply-side policies."
        }
    )
    with pytest.raises(ValueError, match="training, childcare and infrastructure"):
        _validate_ai_question(policy_question, broadened)


# An authored stem cannot narrow the immutable expansion task to one route.
def test_generated_stem_preserves_scenario_event_and_outcome_scope() -> None:

    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    blueprint = build_paper_blueprint(
        load_builtin_paper_config("paper_1"), syllabus, seed=26091719
    )
    question = next(item for item in blueprint.questions if item.number == "6(a)")
    narrowed = question.model_copy(
        update={
            "prompt": (
                "With reference to Extract A, explain one likely effect of organic "
                "growth on a firm's average costs."
            )
        }
    )

    with pytest.raises(
        ValueError,
        match="business expansion, consumers",
    ):
        _validate_ai_question(question, narrowed)


def test_generated_stem_repairs_singular_possessive_article() -> None:
    _, blueprint = _paper(seed=26091719)
    question = next(item for item in blueprint.questions if item.number == "6(b)")

    merged = _merge_question_text(
        question,
        "Examine two factors influencing the effects of business expansion on "
        "firm's average costs and consumers.",
    )

    assert merged.endswith("on a firm's average costs and consumers.")


@pytest.mark.parametrize("supports_parallel", [False, True])
def test_generation_rejects_missing_question_text(supports_parallel) -> None:
    syllabus, full_blueprint = _paper()
    question = next(
        question for question in full_blueprint.questions if not question.parts
    )
    blueprint = full_blueprint.model_copy(update={"questions": [question]})

    client = EmptyClient()
    client.supports_parallel_generation = supports_parallel
    with pytest.raises(ValueError, match="empty question text"):
        generate_questions_with_ollama(client, blueprint, syllabus)


def test_generation_rejects_old_fallback_checkpoint(tmp_path: Path) -> None:
    syllabus, full_blueprint = _paper()
    question = next(
        question for question in full_blueprint.questions if not question.parts
    )
    blueprint = full_blueprint.model_copy(update={"questions": [question]})
    identity = identity_for_blueprint(
        blueprint.model_dump(mode="json"),
        provider="ollama",
        model="test",
        prompt_version="test",
    )
    store = AssessmentCheckpointStore(tmp_path / "job.json", identity)
    key = f"question-{question.number}"
    stale = question.model_copy(
        update={"provenance": "reviewed-deterministic-contract"}
    )
    store.save_payload(key, stale.model_dump(mode="json"))
    client = EmptyClient()
    client.supports_parallel_generation = False
    with pytest.raises(ValueError, match="empty question text"):
        generate_questions_with_ollama(
            client, blueprint, syllabus, checkpoint_store=store
        )


def test_generation_rejects_failed_second_pass_review() -> None:
    syllabus, blueprint = _paper()

    with pytest.raises(ValueError, match="Unsupported causal claim"):
        generate_questions_with_ollama(
            RejectingReviewerClient(),
            blueprint,
            syllabus,
        )


def test_local_generation_retries_only_the_rejected_question() -> None:
    syllabus, full_blueprint = _paper()
    question = next(
        question for question in full_blueprint.questions if not question.parts
    )
    blueprint = full_blueprint.model_copy(update={"questions": [question]})

    class FlakyClient(BlueprintAwareClient):
        supports_parallel_generation = False

        def __init__(self) -> None:
            self.authoring_calls = 0

        def generate_json(self, prompt: str) -> dict[str, object]:
            if "second-pass UK A-level assessment editor" in prompt:
                return super().generate_json(prompt)
            self.authoring_calls += 1
            if self.authoring_calls == 1:
                return {}
            return super().generate_json(prompt)

    client = FlakyClient()
    generated = generate_questions_with_ollama(
        client,
        blueprint,
        syllabus,
    )

    assert client.authoring_calls == 2
    assert generated.questions[0].prompt != blueprint.questions[0].prompt


def test_local_generation_stops_before_queued_question_after_failure() -> None:
    syllabus, full_blueprint = _paper()
    questions = [
        question for question in full_blueprint.questions if not question.parts
    ][:2]
    blueprint = full_blueprint.model_copy(update={"questions": questions})

    class RejectingLocalClient(EmptyClient):
        supports_parallel_generation = False

        def __init__(self) -> None:
            self.authoring_calls = 0

        def generate_json(self, prompt: str) -> dict[str, object]:
            if "second-pass UK A-level assessment editor" in prompt:
                return {
                    "approved": False,
                    "factual_issues": ["Seeded fallback remains invalid"],
                    "marking_issues": [],
                    "source_issues": [],
                    "difficulty_issues": [],
                    "ambiguity_issues": [],
                }
            self.authoring_calls += 1
            return {}

    client = RejectingLocalClient()
    with pytest.raises(ValueError, match="failed after 3 authoring attempts"):
        generate_questions_with_ollama(client, blueprint, syllabus)

    assert client.authoring_calls == 3


def test_local_paper_three_refuses_seeded_fallback_after_paraphrases() -> None:
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    full_blueprint = build_paper_blueprint(
        load_builtin_paper_config("paper_3"), syllabus, seed=26080124
    )
    question = full_blueprint.questions[0]
    blueprint = full_blueprint.model_copy(update={"questions": [question]})

    class ParaphrasingLocalClient(BlueprintAwareClient):
        supports_parallel_generation = False

        def __init__(self) -> None:
            self.authoring_calls = 0

        def generate_json(self, prompt: str) -> dict[str, object]:
            if "second-pass UK A-level assessment editor" in prompt:
                return super().generate_json(prompt)
            self.authoring_calls += 1
            return {"question_text": question.prompt, "parts": []}

    client = ParaphrasingLocalClient()
    with pytest.raises(ValueError, match="only a paraphrase"):
        generate_questions_with_ollama(client, blueprint, syllabus)
    assert client.authoring_calls == 3


def test_local_paper_one_refuses_source_bound_fallback_after_paraphrases() -> None:
    syllabus, full_blueprint = _paper(seed=26080122)
    question = full_blueprint.questions[5]
    blueprint = full_blueprint.model_copy(update={"questions": [question]})

    class ParaphrasingLocalClient(BlueprintAwareClient):
        supports_parallel_generation = False

        def __init__(self) -> None:
            self.authoring_calls = 0

        def generate_json(self, prompt: str) -> dict[str, object]:
            if "second-pass UK A-level assessment editor" in prompt:
                return super().generate_json(prompt)
            self.authoring_calls += 1
            return {"question_text": question.prompt}

    client = ParaphrasingLocalClient()
    with pytest.raises(ValueError, match="only a paraphrase"):
        generate_questions_with_ollama(client, blueprint, syllabus)
    assert client.authoring_calls == 3


def test_local_generation_refuses_seeded_fallback_after_scope_drift() -> None:
    syllabus, full_blueprint = _paper(seed=26080122)
    question = full_blueprint.questions[6]
    blueprint = full_blueprint.model_copy(update={"questions": [question]})

    class ScopeDriftClient(BlueprintAwareClient):
        supports_parallel_generation = False

        def __init__(self) -> None:
            self.authoring_calls = 0

        def generate_json(self, prompt: str) -> dict[str, object]:
            if "second-pass UK A-level assessment editor" in prompt:
                return super().generate_json(prompt)
            self.authoring_calls += 1
            return {
                "question_text": "Examine two conflicts between profit maximisation and revenue maximisation objectives."
            }

    client = ScopeDriftClient()
    with pytest.raises(ValueError, match="changed required scope term"):
        generate_questions_with_ollama(client, blueprint, syllabus)
    assert client.authoring_calls == 3


def test_multipart_question_keeps_verified_stem_and_source_separate() -> None:
    _syllabus, blueprint = _paper()
    question = blueprint.questions[0]

    merged = _merge_question_text(
        question,
        "A newly established bicycle repair market faces changing input costs.",
    )

    assert merged == question.prompt
    assert "bicycle repair market" not in merged

    fallback = _merge_question_text(question, question.prompt)
    assert fallback == question.prompt


def test_exact_data_chart_is_reviewed_without_model_rewriting() -> None:
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    full_blueprint = build_paper_blueprint(
        load_builtin_paper_config("paper_2"), syllabus, seed=26080123
    )
    question = full_blueprint.questions[0]
    blueprint = full_blueprint.model_copy(update={"questions": [question]})

    class ReviewClient:
        supports_parallel_generation = False
        authoring_calls = 0

        def generate_json(self, prompt: str) -> dict[str, object]:
            if "second-pass UK A-level assessment editor" not in prompt:
                self.authoring_calls += 1
            return {
                "approved": True,
                "factual_issues": [],
                "marking_issues": [],
                "source_issues": [],
                "difficulty_issues": [],
                "ambiguity_issues": [],
            }

    client = ReviewClient()
    generated = generate_questions_with_ollama(client, blueprint, syllabus)

    assert client.authoring_calls == 0
    assert generated.questions == [
        question.model_copy(update={"provenance": "reviewed-deterministic-contract"})
    ]
    assert generated.questions[0].graph_params == question.graph_params


def test_section_a_context_and_stem_remain_bound_to_rendered_source() -> None:
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    blueprint = build_paper_blueprint(
        load_builtin_paper_config("paper_1"), syllabus, seed=26080122
    )
    question = blueprint.questions[3]

    assert (
        _merge_question_text(question, "A consumer has £30 available.")
        == question.prompt
    )
    assert (
        _merge_source_text(
            "A consumer has £30 available.", question.source_text, question
        )
        == question.source_text
    )


def test_generated_paper_three_prompt_restores_numbered_source_reference() -> None:
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    blueprint = build_paper_blueprint(
        load_builtin_paper_config("paper_3"), syllabus, seed=26080124
    )
    question = blueprint.questions[0]

    merged = _merge_question_text(
        question,
        "With reference to the diagram and Extract A, explain why energy supply may respond slowly to a price rise.",
    )

    assert "Figure 1 and Extract A" in merged
    assert "the diagram" not in merged


def test_source_length_guard_keeps_layout_safe_fallback() -> None:
    _syllabus, blueprint = _paper()
    section_a = blueprint.questions[0]
    section_b = next(
        question
        for question in blueprint.questions
        if question.section == "B" and question.source_text
    )

    assert (
        _merge_source_text("word " * 80, section_a.source_text, section_a)
        == section_a.source_text
    )
    assert (
        _merge_source_text("too short", section_b.source_text, section_b)
        == section_b.source_text
    )


def test_prompt_cleaning_removes_renderer_owned_marks_and_figure_labels() -> None:
    cleaned = _clean_prompt(
        "(a) Explain the change shown in Figure 1. [5 marks] "
        "Consider both positive and negative arguments to support your answer."
    )

    assert "[5 marks]" not in cleaned
    assert "Figure 1" not in cleaned
    assert "the diagram" in cleaned
    assert "positive and negative" not in cleaned


def test_unreviewed_fixed_source_checkpoint_requires_fresh_review(
    tmp_path: Path,
) -> None:
    syllabus, paper = _paper()
    question = paper.questions[0]
    assert question.section == "A" and question.stimulus_kind
    blueprint = paper.model_copy(update={"questions": [question]})
    identity = identity_for_blueprint(
        blueprint.model_dump(mode="json"),
        provider="ollama",
        model="test",
        prompt_version="test",
    )
    store = AssessmentCheckpointStore(tmp_path / "job.json", identity)
    store.save_payload(f"question-{question.number}", question.model_dump(mode="json"))
    with pytest.raises(ValueError, match="Unsupported causal claim"):
        generate_questions_with_ollama(
            RejectingReviewerClient(), blueprint, syllabus, checkpoint_store=store
        )


@pytest.mark.parametrize(
    ("number", "source", "command"),
    [
        ("1(b)", "Figure 2 and Extract A", "examine"),
        ("2(b)", "Extract E", "examine"),
        ("2(e)", "Extract F", "evaluate"),
    ],
)
def test_source_reference_can_precede_command(
    number: str, source: str, command: str
) -> None:
    syllabus = load_syllabus(Path(__file__).parents[1] / "data" / "syllabus_seed.json")
    paper = build_paper_blueprint(
        load_builtin_paper_config("paper_3"), syllabus, seed=26094620
    )
    question = next(q for q in paper.questions if q.number == number)
    text = f"With reference to {source}, {command} two effects of higher wages."
    assert _merge_question_text(question, text) == text
    assert (
        _merge_question_text(question, text.replace(command, "list")) == question.prompt
    )


def test_intervention_stem_keeps_the_sector_and_policy_scope():
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    blueprint = build_paper_blueprint(
        load_builtin_paper_config("paper_3"), syllabus, seed=26080120
    )
    question = next(item for item in blueprint.questions if item.number == "1(c)")
    prefix = "With reference to Extract B, discuss whether "
    for wording in (
        "price controls improve incentives in tourism and hospitality.",
        "government intervention affects incentives in manufacturing.",
        "tourism and hospitality firms face different incentives following government intervention.",
    ):
        with pytest.raises(ValueError, match="required scope term"):
            _validate_ai_question(
                question, question.model_copy(update={"prompt": prefix + wording})
            )
    _validate_ai_question(
        question,
        question.model_copy(
            update={
                "prompt": prefix
                + "incentives in tourism and hospitality could change following government intervention."
            }
        ),
    )


def test_hospitality_labour_task_keeps_two_factors_and_both_outcomes():
    from pastpapergen.ollama_client import _review_specification, build_question_prompt

    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    blueprint = build_paper_blueprint(
        load_builtin_paper_config("paper_3"), syllabus, seed=26080120
    )
    food, question = blueprint.questions[:2]
    topic = syllabus.get_topic(question.topic_id)
    assert question.number == "1(b)"
    assert "two factors in the labour market" in question.prompt
    assert "two distinct labour-market factors" in question.mark_scheme[0]
    assert "non-wage factors" in build_question_prompt(question, topic)
    spec = _review_specification(topic, question, blueprint)
    assert (
        spec["printed_sources"]["Extract A"]
        == f"{food.source_text}\n{question.source_text}"
    )
    assert "shared by several questions" in spec["rendered_stimulus"]["placement"]
    assert "paragraph 2 of 2" in spec["rendered_stimulus"]["placement"]
    prefix = "With reference to Figure 2 and Extract A, examine "
    for altered in (
        "how wage determination influences employment outcomes in tourism and hospitality.",
        "two labour-market factors affecting staffing in tourism and hospitality.",
    ):
        with pytest.raises(ValueError, match=r"must examine two|required scope term"):
            _validate_ai_question(
                question, question.model_copy(update={"prompt": prefix + altered})
            )
    _validate_ai_question(
        question,
        question.model_copy(
            update={
                "prompt": prefix
                + "two labour-market factors affecting tourism and hospitality firms' staffing and costs."
            }
        ),
    )


def test_trade_explanation_keeps_a_single_chain_across_the_three_groups():
    from pastpapergen.ollama_client import build_question_prompt

    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    blueprint = build_paper_blueprint(
        load_builtin_paper_config("paper_2"), syllabus, seed=26080119
    )
    question = next(item for item in blueprint.questions if item.number == "6(a)")
    prompt = build_question_prompt(question, syllabus.get_topic(question.topic_id))
    assert "one connected sequence" in prompt and "not three separate answers" in prompt
    prefix = "With reference to Extract A, explain "
    groups = "firms, consumers and the wider economy"
    cause = "a reduction in trade barriers"
    ambiguous = f"{prefix}how one likely effect on {groups} responds to {cause}."
    with pytest.raises(ValueError, match="one connected chain"):
        _validate_ai_question(
            question, question.model_copy(update={"prompt": ambiguous})
        )
    connected = (
        f"{prefix}how {groups} may be affected in one causal chain following {cause}."
    )
    _validate_ai_question(question, question.model_copy(update={"prompt": connected}))


def test_supply_discussion_reorders_groups_and_event_without_losing_scope():
    from pastpapergen.ollama_client import build_question_prompt

    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    blueprint = build_paper_blueprint(
        load_builtin_paper_config("paper_1"), syllabus, seed=26080118
    )
    question = next(item for item in blueprint.questions if item.number == "6(d)")
    prompt = build_question_prompt(question, syllabus.get_topic(question.topic_id))
    assert (
        "Place 'consumers and producers' before 'a reduction in market supply'"
        in prompt
    )
    stem = (
        "With reference to Extract C, discuss whether consumers and producers "
        "are likely to gain more than they lose from a reduction in market supply."
    )
    assert _merge_question_text(question, stem) == stem
    _validate_ai_question(question, question.model_copy(update={"prompt": stem}))
    with pytest.raises(ValueError, match="only a paraphrase"):
        _validate_ai_question(question, question)
    with pytest.raises(ValueError, match="required scope"):
        _validate_ai_question(
            question,
            question.model_copy(update={"prompt": stem.replace(" and producers", "")}),
        )


@pytest.mark.parametrize(
    "paper,seed,kind,arithmetic",
    [
        ("1", 26080100, "line_graph", True),
        ("1", 26080104, "index_number_chart", True),
        ("1", 26080110, "data_table", True),
        ("1", 26080100, "concentration_ratio_table", True),
        ("1", 26080101, "minimum_wage_context", True),
        ("1", 26080102, "wage_rate_table", True),
        ("1", 26080105, "pes_data_table", True),
        ("1", 26080106, "opportunity_cost_ppc_table", True),
        ("2", 26080100, "aggregate_demand_spending_table", True),
        ("2", 26080103, "terms_of_trade_index_chart", True),
        ("2", 26080105, "investment_line_chart", True),
        ("2", 26080102, "inequality_line_chart", True),
        ("2", 26080109, "household_savings_line_chart", False),
        ("2", 26080102, "exchange_rate_index_chart", False),
    ],
)
def test_choice_demand_distinguishes_calculation_from_chart_reading(
    paper, seed, kind, arithmetic
):
    from pastpapergen.ollama_client import _question_demand_items

    from Backend.Core.assessment_package import _extract_items
    from Backend.Core.reference_demand import (
        audit_form_demand,
        build_item_demand_target,
        profile_for,
    )

    syllabus = load_syllabus(Path(__file__).parents[1] / "data" / "syllabus_seed.json")
    blueprint = build_paper_blueprint(
        load_builtin_paper_config(f"paper_{paper}"), syllabus, seed=seed
    )
    profile = profile_for("pearson-edexcel/economics-a-2015", paper)
    item = next(
        item
        for q in blueprint.questions
        for item in _question_demand_items(q)
        if item["kind"] == kind and item["command_word"].lower() == "mcq"
    )
    exported = _extract_items(
        blueprint.model_dump(mode="json"), subject="economics", paper_number=paper
    )
    saved = next(row for row in exported if row["prompt"] == item["prompt"])
    target = build_item_demand_target(item, profile)
    assert target == build_item_demand_target(saved, profile)
    assert target.response_mode == "selected-response"
    assert target.requires_context
    assert target.requires_data_transformation is arithmetic
    assert set(target.required_cognitive_operations) == (
        {"retrieve", "contextualise", "transform"}
        if arithmetic
        else {"retrieve", "contextualise"}
    )
    assert target.maximum_reasoning_steps == 2
    summary = audit_form_demand([saved], profile, require_item_evidence=False)
    primary = "transform" if arithmetic else "retrieve"
    assert summary["observed"]["cognitive_operation_distribution"] == {primary: 1.0}


def test_gini_distractors_use_printed_intervals_and_refuse_a_reversed_chart():
    from decimal import Decimal

    from pastpapergen.selection_contracts import _gini_change_options

    from Backend.Core.subjects.economics_contracts import EconomicsSource

    source = EconomicsSource(
        source_id="test",
        kind="inequality_line_chart",
        labels=["Year 1", "Year 2", "Year 3"],
        values=[Decimal("0.50"), Decimal("0.47"), Decimal("0.35")],
    )
    answers, reasons, working = _gini_change_options(source)
    assert len(set(answers)) == 4 and len(reasons) == 3
    assert "fell by 0.15" in answers[0] and "fell by 0.03" in answers[2]
    assert "0.50 − 0.35 = 0.15" in working
    with pytest.raises(ValueError, match="fall over both intervals"):
        _gini_change_options(source.model_copy(update={"values": source.values[::-1]}))
