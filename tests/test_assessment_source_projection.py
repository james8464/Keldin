from __future__ import annotations

import json
from dataclasses import replace
from importlib import import_module
from pathlib import Path
from types import SimpleNamespace

import pytest
from aqaaccountgen.configs import RULES
from aqaaccountgen.generator import build_paper
from aqaaccountgen.syllabus import load_syllabus

from Backend.Core.ai_assessment import (
    _difficulty_candidate,
    _generation_prompt,
    _independently_validate_candidate,
    _review_prompt,
    _Task,
    _tasks,
)
from Backend.Core.assessment_contracts import AssessmentContract, EvidenceRecord
from Backend.Core.assessment_prompts import task_source
from Backend.Core.candidate_identity import candidate_review_content
from Backend.Core.exam_blueprints import GeneratedOption, GeneratedQuestion
from tests.support.fixtures import OfflineAssessmentClient


@pytest.mark.parametrize("seed", [123, 270100, 270101])
def test_accounting_essay_editorial_reuses_exact_evidence_without_losing_roles(seed):
    syllabus = load_syllabus(
        Path("Resources/accounting/aqa/generator/data/syllabus.json")
    )
    paper = build_paper(RULES["paper_2"], syllabus, seed, live_choice_credit=True)
    tasks = _tasks(paper, {topic.id: topic for topic in syllabus.topics})
    task = next(item for item in tasks if item.question.number == "16")
    original = task_source(task, include_option_title_without_source=False)
    prompt = _review_prompt([task], [task.question], subject="AQA A-level Accounting")
    instructions, raw = prompt.split("REVIEW_DATA=", 1)
    source = json.loads(raw)[0]["source"]
    assert "question_context_aliases" in instructions
    aliases = source.pop("question_context_aliases")
    assert aliases == {
        "source_data": "candidate_source",
        "observable_mark_points": "accounting_source_content[].text",
    }
    context = source["question_context"]
    assert "source_data" not in context and "observable_mark_points" not in context
    wire_context = json.dumps(source, ensure_ascii=False).encode()
    context["source_data"] = context["candidate_source"]
    context["observable_mark_points"] = [
        row["text"] for row in context["accounting_source_content"]
    ]
    assert source == original
    assert (
        len(json.dumps(source, ensure_ascii=False).encode()) - len(wire_context) > 3_000
    )


def test_accounting_editorial_preserves_type_differences_and_mark_point_order():
    task = task_with_source(
        context={
            "candidate_source": {"units": 1},
            "source_data": {"units": True},
            "accounting_source_content": [
                {"role": "first", "text": "first row"},
                {"role": "second", "text": "second row"},
            ],
            "observable_mark_points": ["second row", "first row"],
        }
    )
    prompt = _review_prompt([task], [task.question], subject="AQA A-level Accounting")
    instructions, raw = prompt.split("REVIEW_DATA=", 1)
    source = json.loads(raw)[0]["source"]
    assert "question_context_aliases" not in source
    assert "question_context_aliases" not in instructions
    context = source["question_context"]
    assert type(context["candidate_source"]["units"]) is int
    assert context["source_data"]["units"] is True
    assert context["observable_mark_points"] == ["second row", "first row"]


class CapturedSolverPrompt(Exception):
    pass


class CaptureSolverClient(OfflineAssessmentClient):
    compact_local_ollama: bool

    def generate_json(self, prompt):
        raise CapturedSolverPrompt(prompt)


def solver_prompt(task, *, compact_local_ollama=False):
    # Stop at the external-model boundary; source projection and blind-key
    # removal both execute normally.
    client = CaptureSolverClient()
    client.compact_local_ollama = compact_local_ollama
    with pytest.raises(CapturedSolverPrompt) as captured:
        _independently_validate_candidate(task, task.question, client=client)
    return str(captured.value)


def solver_payload(task):
    return json.loads(solver_prompt(task).split("\n", 1)[1])


def task_with_source(
    *, context=None, prompt="Use the case evidence to assess the employer."
):
    question = GeneratedQuestion(
        rule_id="source-test",
        number="1",
        marks=6,
        kind="extended_response",
        command_word="assess",
        topic_id="accounting",
        prompt=prompt,
        mark_scheme=["Credit a supported judgement."],
        assessment_objectives={"AO1": 2, "AO2": 2, "AO3": 2},
        authoring_context=context or {},
    )
    return _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(
            id="case",
            title="Employer",
            questions=[question],
            stimulus=["Extract 1. Revenue is £710000; staff turnover is 19%."],
        ),
        topic=SimpleNamespace(id="accounting", title="Accounting", points=[]),
    )


def model_sources(task):
    writer = _generation_prompt(
        [task],
        subject="Accounting",
        seed=1,
        attempt=1,
        previous_failure="",
    )
    reviewer = _review_prompt([task], [task.question], subject="Accounting")
    return (
        json.loads(writer.split("BLUEPRINT_DATA=", 1)[1])[0]["immutable_source"],
        json.loads(reviewer.split("REVIEW_DATA=", 1)[1])[0]["source"],
        candidate_review_content(_difficulty_candidate(task, task.question))[
            "parent_source"
        ],
    )


def editorial_item(task, candidate):
    prompt = _review_prompt([task], [candidate], subject="Accounting")
    return json.loads(prompt.split("REVIEW_DATA=", 1)[1])[0]


def printed_stimulus(source):
    if "stimulus_evidence_ids" in source:
        records = {record["id"]: record["text"] for record in source["evidence"]}
        return [records[key] for key in source["stimulus_evidence_ids"]]
    return source["stimulus"]


def test_editorial_request_carries_exact_extracts_and_context_once():
    task = task_with_source(context={"max_prompt_words": 30})
    task.question.source_references = ["Extract 1"]
    item = editorial_item(task, task.question)
    assert item["source"]["question_context"] == {"max_prompt_words": 30}
    assert "authoring_context" not in item["question"]
    assert "stimulus" not in item["source"]
    assert item["source"]["stimulus_evidence_ids"] == ["Extract 1"]
    assert printed_stimulus(item["source"]) == [
        "Extract 1. Revenue is £710000; staff turnover is 19%."
    ]
    assert item["question"]["mark_scheme"] == ["Credit a supported judgement."]


def test_editorial_request_preserves_different_candidate_context():
    task = task_with_source(context={"max_prompt_words": 30})
    candidate = task.question.model_copy(
        update={"authoring_context": {"max_prompt_words": 12}}
    )
    item = editorial_item(task, candidate)
    assert item["source"]["question_context"] == {"max_prompt_words": 30}
    assert item["question"]["authoring_context"] == {"max_prompt_words": 12}


def test_editorial_request_does_not_coalesce_distinct_json_types():
    task = task_with_source(context={"preserve_prompt": True})
    candidate = task.question.model_copy(
        update={"authoring_context": {"preserve_prompt": 1}}
    )
    item = editorial_item(task, candidate)
    assert item["source"]["question_context"]["preserve_prompt"] is True
    assert type(item["question"]["authoring_context"]["preserve_prompt"]) is int


def test_editorial_request_accepts_mixed_wire_json_metadata_keys():
    task = task_with_source(context={"lookup": {1: "one", "mode": "two"}})
    item = editorial_item(task, task.question)
    assert item["source"]["question_context"]["lookup"] == {"1": "one", "mode": "two"}
    assert "authoring_context" not in item["question"]


def test_editorial_extract_ids_follow_printed_headings_not_matching_text():
    task = task_with_source()
    task.question.source_references = ["Extract A", "Extract B"]
    task.option.stimulus = ["Extract A: Turnover fell.", "Extract B: Staff left."]
    task.question.contract = AssessmentContract(
        item_id="source-test",
        marks=6,
        assessment_objectives={"AO1": 2, "AO2": 2, "AO3": 2},
        evidence=[
            EvidenceRecord(id="supplement-1", text=task.option.stimulus[0]),
            EvidenceRecord(id="supplement-2", text=task.option.stimulus[1]),
        ],
        allowed_evidence_ids={"supplement-1", "supplement-2"},
    )
    source = editorial_item(task, task.question)["source"]
    assert source["stimulus_evidence_ids"] == ["Extract A", "Extract B"]
    assert printed_stimulus(source) == task.option.stimulus


@pytest.mark.parametrize(
    ("number", "extract_id", "figure_id", "endpoints", "series_count"),
    [
        ("32", "Extract 1", "Figure 1.1", (88.0, 98.6), 1),
        ("38", "Extract 3", "Figure 3.1", (108.0, 109.1), 2),
    ],
)
def test_ocr_paper_three_models_receive_only_matching_printed_source(
    number, extract_id, figure_id, endpoints, series_count
):
    rules = import_module("ocregen.configs").RULES
    syllabus = import_module("ocregen.syllabus").load_syllabus(
        Path("Resources/economics/ocr/generator/data/syllabus.json")
    )
    paper = import_module("ocregen.generator").build_paper(
        rules["paper_3"], syllabus, 123
    )
    task = next(
        task
        for task in _tasks(paper, {topic.id: topic for topic in syllabus.topics})
        if task.question.number == number
    )
    for source in [*model_sources(task), {"evidence": solver_payload(task)["sources"]}]:
        records = {record["id"]: record["text"] for record in source["evidence"]}
        assert set(records) == {extract_id, figure_id}
        assert records[extract_id].startswith(f"{extract_id}:")
        figure = json.loads(records[figure_id])
        assert figure["number"] == figure_id.removeprefix("Figure ")
        assert len(figure["series"]) == series_count
        values = figure["series"][0]["values"]
        assert (values[0], values[-1]) == endpoints


@pytest.mark.parametrize("label", ["Table 1", "Diagram A", "Chart 2", "Figure 1.1"])
def test_printed_visual_heading_preserves_its_evidence_id(label):
    task = task_with_source(prompt=f"Using {label}, assess the case.")
    task.question.source_references = [label]
    task.option.stimulus = [f"{label}: Recorded revenue was £500."]
    source = editorial_item(task, task.question)["source"]
    assert source["stimulus_evidence_ids"] == [label]
    assert printed_stimulus(source) == [f"{label}: Recorded revenue was £500."]


def test_named_figure_records_do_not_serialize_private_keys_to_the_solver():
    task = task_with_source(
        context={
            "figure": {
                "number": "1.1",
                "title": "Revenue index",
                "labels": ["2024", "2025"],
                "series": [
                    {
                        "label": "Revenue",
                        "values": [100, 114],
                        "mark_scheme": "PRIVATE_FIGURE_KEY",
                    }
                ],
                "mark_scheme": "PRIVATE_FIGURE_KEY",
            }
        },
        prompt="Using Figure 1.1 and Extract 1, assess the employer.",
    )
    task.question.source_references = ["Extract 1", "Figure 1.1"]
    prompt = solver_prompt(task)
    assert "PRIVATE_FIGURE_KEY" not in prompt
    records = {
        record["id"]: record["text"]
        for record in json.loads(prompt.split("\n", 1)[1])["sources"]
    }
    assert json.loads(records["Figure 1.1"])["series"] == [
        {"label": "Revenue", "values": [100, 114]}
    ]


def test_textual_figure_and_its_structured_chart_share_the_printed_reference():
    task = task_with_source(
        context={
            "figure": {
                "number": "1",
                "labels": ["2025"],
                "series": [{"label": "Revenue", "values": [114]}],
            }
        },
        prompt="Use Figure 1 to assess the employer.",
    )
    task.question.source_references = ["Figure 1"]
    task.option.stimulus = ["Figure 1: Revenue in 2025 was 114."]
    source = editorial_item(task, task.question)["source"]
    assert printed_stimulus(source) == ["Figure 1: Revenue in 2025 was 114."]
    assert source["question_context"]["figure"]["series"][0]["values"] == [114]


def test_corrected_named_bindings_change_replay_identity_on_generation_and_export():
    from Backend.Core.assessment_package import _extract_items
    from Backend.Core.candidate_identity import (
        candidate_content_identity,
        difficulty_candidate_projection,
    )

    rules = import_module("ocregen.configs").RULES
    syllabus = import_module("ocregen.syllabus").load_syllabus(
        Path("Resources/economics/ocr/generator/data/syllabus.json")
    )
    paper = import_module("ocregen.generator").build_paper(
        rules["paper_3"], syllabus, 123
    )
    tasks = _tasks(paper, {topic.id: topic for topic in syllabus.topics})
    exported = _extract_items(
        paper.model_dump(mode="json"), subject="economics_ocr", paper_number="3"
    )
    for task, item in zip(tasks, exported, strict=True):
        old = difficulty_candidate_projection(
            route="shared",
            review_content={
                "part": task.question.model_dump(mode="json"),
                "parent_source": task.option.model_dump(
                    mode="json", exclude={"questions"}
                ),
            },
        )
        identity = candidate_content_identity(
            _difficulty_candidate(task, task.question)
        )
        assert (
            candidate_content_identity(item["difficulty_candidate_projection"])
            == identity
        )
        if task.question.number == "32":
            assert candidate_content_identity(old) != identity
        if task.question.number == "1":
            assert candidate_content_identity(old) == identity


@pytest.mark.parametrize("paper_id", ["paper_1", "paper_2"])
def test_accounting_export_preserves_each_reviewed_source_demand(paper_id):
    from Backend.Core.ai_assessment import _demand_item
    from Backend.Core.assessment_package import _extract_items
    from Backend.Core.candidate_identity import candidate_content_identity
    from Backend.Core.model_review import (
        DifficultyReviewResult,
        require_difficulty_review,
        validate_saved_difficulty_evidence,
    )
    from Backend.Core.reference_demand import build_item_demand_target, profile_for

    syllabus = load_syllabus(
        Path("Resources/accounting/aqa/generator/data/syllabus.json")
    )
    paper = build_paper(RULES[paper_id], syllabus, 26092840)
    tasks = _tasks(paper, {topic.id: topic for topic in syllabus.topics})
    number = paper_id.removeprefix("paper_")
    exported = _extract_items(
        paper.model_dump(mode="json"), subject="aqa/accounting", paper_number=number
    )
    profile = profile_for("aqa/accounting", number)
    for task, item in zip(tasks, exported, strict=True):
        reviewed = build_item_demand_target(_demand_item(task), profile)
        assert build_item_demand_target(item, profile) == reviewed, task.question.number
        if (number, task.question.number) == ("1", "06"):
            # Export must not accept a second copy of the stem as evidence
            # for a different printed task.
            with pytest.raises(ValueError, match="visible wording"):
                build_item_demand_target(
                    {**item, "prompt": item["prompt"] + " Ignore the returns."},
                    profile,
                )
        assert candidate_content_identity(
            item["difficulty_candidate_projection"]
        ) == candidate_content_identity(_difficulty_candidate(task, task.question))

        class Reviewer:
            def generate_json(self, prompt, target=reviewed):
                return DifficultyReviewResult(
                    approved=True,
                    estimated_demand=target.demand_band,
                    reasoning_steps=target.minimum_reasoning_steps,
                    tariff_fit=True,
                    command_word_fit=True,
                    context_fit=True,
                    profile_fit=True,
                    observed_cognitive_operations=target.required_cognitive_operations,
                    estimated_minutes=float(target.expected_minutes_min),
                ).model_dump(
                    mode="json",
                    exclude={
                        "candidate_content_identity",
                        "public_task_operation_evidence",
                    },
                )

        evidence = require_difficulty_review(
            Reviewer(),
            item_id=task.question.number,
            subject="Accounting",
            target=reviewed,
            candidate=_difficulty_candidate(task, task.question),
            specification={},
        ).model_dump(mode="json")
        validate_saved_difficulty_evidence(
            evidence,
            build_item_demand_target(item, profile),
            item_id=item["id"],
            candidate=item["difficulty_candidate_projection"],
        )


def test_accounting_14_2_solver_uses_printed_company_case_not_unprinted_option_extracts():
    syllabus = load_syllabus(
        Path("Resources/accounting/aqa/generator/data/syllabus.json")
    )
    paper = build_paper(RULES["paper_1"], syllabus, 26092840)
    task = next(
        task
        for task in _tasks(paper, {topic.id: topic for topic in syllabus.topics})
        if task.question.number == "14.2"
    )
    assert task.option.stimulus == []
    # Deliberately inject legacy planning text to keep testing the exclusion
    # boundary even though new generation no longer invents these extracts.
    task.option.stimulus = [
        "Unprinted planning revenue is 710000.",
        "Staff turnover is 19%.",
    ]

    for source in model_sources(task):
        text = json.dumps(source)
        assert "19%" not in text
        assert "710000" not in text
        assert "6789600" in text  # Printed revenue needed to recompute profit.
        assert '"supplier_invoice": 3059' in text
        assert '"trade_receivable": 186714' in text
    prompt = solver_prompt(task, compact_local_ollama=True)
    assert task.question.prompt in prompt
    assert "£1,001,495" in prompt
    assert "write-off of £168,043" in prompt
    assert "supplier invoice of £3,059" in prompt
    assert all(
        value not in prompt
        for value in ("19%", "710000", "6789600", "verified_answers")
    )
    assert len(prompt) < 1200


def test_self_contained_solver_excludes_contradictory_unrelated_option_data():
    task = task_with_source(
        prompt="Assess whether profit alone establishes financial security."
    )
    payload = solver_payload(task)
    assert payload["sources"] == []
    assert "19%" not in json.dumps(payload)


def test_standalone_editorial_review_does_not_label_unrelated_option_as_source():
    task = task_with_source(
        prompt="Assess whether profit alone establishes financial security."
    )
    _, source, _ = model_sources(task)
    assert source["scope"] == "self_contained_question"
    assert "title" not in source
    assert "stimulus" not in source


def test_editorial_review_respects_locked_wording_in_a_mixed_batch():
    locked = task_with_source(context={"preserve_prompt": True})
    flexible = replace(task_with_source(), key=(0, 0, 1))
    prompt = _review_prompt(
        [locked, flexible], [locked.question, flexible.question], subject="Accounting"
    )
    instructions, raw = prompt.split("REVIEW_DATA=", 1)
    items = json.loads(raw)
    assert items[0]["immutable_blueprint"]["stem_wording"] == "locked"
    assert "stem_wording" not in items[1]["immutable_blueprint"]
    assert (
        "Only items without locked stem wording require materially new wording"
        in instructions
    )
    assert "while using materially new wording" not in instructions
    assert "distractor" not in instructions
    assert all("choices" not in item["question"] for item in items)


def test_editorial_review_limits_choice_checks_to_multiple_choice_items():
    written = task_with_source()
    choice_question = written.question.model_copy(
        update={
            "kind": "multiple_choice",
            "choices": ["One", "Two", "Three", "Four"],
            "correct_choice": 0,
        }
    )
    choice = replace(written, key=(0, 0, 1), question=choice_question)
    review = _review_prompt(
        [written, choice], [written.question, choice_question], subject="Accounting"
    )
    rules, payload = review.split("REVIEW_DATA=", 1)
    first, second = json.loads(payload)
    assert "For multiple-choice items only" in rules
    assert "Verify exactly one complete answer" in rules
    assert "choices" not in first["question"]
    assert second["question"]["correct_choice_label"] == "A: One"


def test_question_owned_inputs_do_not_inherit_an_unrelated_case_title():
    syllabus = load_syllabus(
        Path("Resources/accounting/aqa/generator/data/syllabus.json")
    )
    paper = build_paper(RULES["paper_2"], syllabus, 26092840)
    task = next(
        task
        for task in _tasks(paper, {topic.id: topic for topic in syllabus.topics})
        if task.question.authoring_context.get("selected_response_contract", {}).get(
            "operation"
        )
        == "contribution_per_unit"
    )
    _, source, _ = model_sources(task)
    assert "title" not in source
    assert (
        source["question_context"]["source_data"]
        == task.question.authoring_context["source_data"]
    )


def test_editorial_review_keeps_the_title_on_question_owned_source():
    task = task_with_source(
        context={"candidate_source": {"business": "Printed Company", "revenue": 250000}}
    )
    _, source, _ = model_sources(task)
    assert source["title"] == "Printed Company"
    assert "stimulus" not in source


@pytest.mark.parametrize(
    "context",
    [{}, {"max_prompt_words": 30, "expected_answer_form": "extended_response"}],
)
def test_relevant_case_extract_survives_authoring_metadata_for_every_reviewer(context):
    task = task_with_source(context=context)
    payload = solver_payload(task)
    assert payload["sources"][0]["text"] == task.option.stimulus[0]
    for source in model_sources(task):
        assert "staff turnover is 19%" in json.dumps(source)
        assert source["title"] == "Employer"


@pytest.mark.parametrize(
    "cue", ["extracts", "charts", "figures", "tables", "sources", "appendices", "cases"]
)
def test_plural_source_references_retain_relevant_option_material(cue):
    task = task_with_source(prompt=f"Using the {cue}, assess the firm's performance.")
    assert solver_payload(task)["sources"][0]["text"] == task.option.stimulus[0]
    for source in model_sources(task):
        assert printed_stimulus(source) == task.option.stimulus


@pytest.mark.parametrize(
    "board,package,paper_id,numbers",
    [
        ("ocr", "ocregen", "paper_2", ["1(a)"]),
        ("aqa", "aqaecongen", "paper_1", ["2", "3", "4", "6", "7", "8"]),
        ("aqa", "aqaecongen", "paper_2", ["2", "3", "4", "6", "7", "8"]),
    ],
)
def test_real_economics_extract_questions_share_all_printed_sources(
    board, package, paper_id, numbers, monkeypatch
):
    # Exercise the generic solver transport even for diagram questions now
    # solved from the public cause and case by the deterministic route.
    monkeypatch.setattr(
        "Backend.Core.ai_assessment.aqa_economics_diagram", lambda *_: None
    )
    rules = import_module(f"{package}.configs").RULES
    syllabus = import_module(f"{package}.syllabus").load_syllabus(
        Path(f"Resources/economics/{board}/generator/data/syllabus.json")
    )
    paper = import_module(f"{package}.generator").build_paper(
        rules[paper_id], syllabus, 26092840
    )
    tasks = {
        task.question.number: task
        for task in _tasks(paper, {topic.id: topic for topic in syllabus.topics})
    }
    for number in numbers:
        task = tasks[number]
        if board == "aqa" and task.question.kind == "data_response":
            assert "extract a" in task.question.prompt.casefold()
            assert task.question.source_references == ["Extract A"]
        elif board == "ocr" and task.question.rule_id == "identification":
            assert "extract 1" in task.question.prompt.casefold()
            assert task.question.source_references == ["Extract 1"]
        else:
            assert "extracts" in task.question.prompt.casefold()
        assert len(task.option.stimulus) == (3 if board == "ocr" else 4)
        if board == "ocr":
            solution = _independently_validate_candidate(
                task, task.question, client=CaptureSolverClient()
            )
            assert solution.evidence_ids == ["Extract 1"]
            assert solution.solution_source == "deterministic-candidate-inputs"
        else:
            assert [source["text"] for source in solver_payload(task)["sources"]][
                : len(task.option.stimulus)
            ] == task.option.stimulus
        for source in model_sources(task):
            assert printed_stimulus(source) == task.option.stimulus


def test_explicit_item_evidence_is_not_replaced_by_same_id_option_material():
    task = task_with_source(context={"candidate_source": {"revenue": 250000}})
    task.question.source_references = ["extract-1"]
    task.question.contract = AssessmentContract(
        item_id="source-test",
        marks=6,
        assessment_objectives={"AO1": 2, "AO2": 2, "AO3": 2},
        evidence=[
            EvidenceRecord(id="extract-1", text="Printed source: revenue is £250000.")
        ],
        allowed_evidence_ids={"extract-1"},
    )
    payload = solver_payload(task)
    assert len(payload["sources"]) == 1
    assert payload["sources"][0]["id"] == "extract-1"
    assert payload["sources"][0]["text"] == "Printed source: revenue is £250000."
    for source in model_sources(task):
        assert "Printed source: revenue is" in json.dumps(source)
        assert "710000" not in json.dumps(source)


def test_conflicting_explicit_evidence_cannot_replace_printed_option_stimulus():
    task = task_with_source(prompt="Use Extract 1 to assess the firm's performance.")
    task.question.source_references = ["extract-1"]
    task.question.contract = AssessmentContract(
        item_id="source-test",
        marks=6,
        assessment_objectives={"AO1": 2, "AO2": 2, "AO3": 2},
        evidence=[EvidenceRecord(id="extract-1", text="Revenue is £250000.")],
        allowed_evidence_ids={"extract-1"},
    )
    with pytest.raises(ValueError, match=r"Conflicting.*extract-1"):
        solver_payload(task)
    with pytest.raises(ValueError, match=r"Conflicting.*extract-1"):
        model_sources(task)


def test_relevant_chart_values_reach_blind_solver_not_only_writer():
    task = task_with_source(prompt="Use the chart to assess the change in revenue.")
    task.option.stimulus = []
    task.option.chart_title = "Revenue by year"
    task.option.chart_labels = ["Previous", "Current"]
    task.option.chart_values = [20, 35]
    payload = solver_payload(task)
    assert payload["sources"]
    chart = json.loads(payload["sources"][0]["text"])
    assert chart["chart_labels"] == ["Previous", "Current"]
    assert chart["chart_values"] == [20, 35]


def test_conflicting_explicit_evidence_cannot_replace_printed_chart():
    task = task_with_source(prompt="Use the chart to assess the change in revenue.")
    task.option.stimulus = []
    task.option.chart_labels = ["Previous", "Current"]
    task.option.chart_values = [20, 35]
    task.question.contract = AssessmentContract(
        item_id="source-test",
        marks=6,
        assessment_objectives={"AO1": 2, "AO2": 2, "AO3": 2},
        evidence=[EvidenceRecord(id="case:chart", text="Revenue fell to zero.")],
        allowed_evidence_ids={"case:chart"},
    )
    with pytest.raises(ValueError, match=r"Conflicting.*case:chart"):
        solver_payload(task)


def test_source_projection_does_not_bypass_assessment_contract_validation():
    task = task_with_source(context={"assessment_contract": {"evidence": []}})
    with pytest.raises(ValueError):
        _independently_validate_candidate(
            task, task.question, client=CaptureSolverClient()
        )
