"""Check the evidence shown to compact editors for independently solved items."""

from types import SimpleNamespace

import pytest

from Backend.Core import ai_assessment as ai
from Backend.Core.assessment_prompts import AssessmentPromptTask
from Backend.Core.exam_blueprints import (
    GeneratedOption,
    GeneratedPaper,
    GeneratedQuestion,
    GeneratedSection,
    MarkSchemePoint,
    PaperRule,
)
from Backend.Core.independent_solver import CanonicalSolution
from Backend.Core.subjects.ocr_case_discussion import (
    OCR_CONTACT_RECORDS_CASE,
    OCR_CONTACT_RECORDS_STEM,
)
from tests.support.fixtures import OfflineAssessmentClient


class Editor(OfflineAssessmentClient):
    compact_local_ollama = True

    def __init__(self, *replies):
        self.replies = list(replies)
        self.prompts = []

    def generate_request(self, request):
        assert request.operation == "review"
        self.prompts.append(request.prompt)
        return self.replies.pop(0)


def make_task(paper, *, stimulus=(), **fields):
    question = GeneratedQuestion(
        **{
            "number": "1",
            "assessment_objectives": {"AO1": fields.get("marks", 2)},
            "rule_id": "analysis",
            "marks": 2,
            "kind": "analysis",
            "command_word": "Explain",
            "topic_id": "markets",
            "prompt": "Explain the effects of a change in prices.",
            "mark_scheme": ["Credit a supported explanation."],
            **fields,
        }
    )
    option = GeneratedOption(
        id="A", title="Section A", questions=[question], stimulus=list(stimulus)
    )
    topic = SimpleNamespace(points=["specialisation and trade"])
    return AssessmentPromptTask((0, 0, 0), question, option, topic, paper)


def assess(editor, paper, *, scope="none", source="independent-model", **fields):
    task = make_task(paper, **fields)
    question = task.question
    solution = CanonicalSolution(
        item_id=task.id,
        answer=question.choices[0] if question.choices else "Independent response",
        verified_scope=scope,
        solution_source=source,
        is_choice=bool(question.choices),
    )
    subject = {"7132": "Business", "H446": "Computer Science"}.get(
        paper.split("/")[0], "Economics"
    )
    result = ai._SolvedQuestionReview(task, question, editor, solution, True).select(
        subject
    )
    assert result is not None and not editor.replies
    return result


@pytest.mark.parametrize(
    "scope", [ai.OCR_STRUCTURE_RECALL_SCOPE, ai.OCR_ALGORITHM_RECALL_SCOPE]
)
def test_computing_recall_excludes_uncredited_notes(scope):
    editor = Editor({"verdict": "defect", "issue": "The order is reversed."})
    result = assess(
        editor,
        "H446/02",
        scope=scope,
        prompt="Describe a stack.",
        structured_mark_scheme=[
            MarkSchemePoint(text="First in, first out.", marks=1),
            MarkSchemePoint(text="Private annotation", marks=0),
        ],
    )
    assert not result.approved
    assert "First in, first out." in editor.prompts[0]
    assert "Private annotation" not in editor.prompts[0]


def test_case_discussion_checks_printed_case_and_blind_answer_together():
    editor = Editor({"verdict": "sound", "issue": ""})
    result = assess(
        editor,
        "H446/01",
        prompt=OCR_CONTACT_RECORDS_STEM,
        stimulus=[OCR_CONTACT_RECORDS_CASE],
    )
    assert result.approved
    assert all(
        text in editor.prompts[0]
        for text in (
            OCR_CONTACT_RECORDS_CASE,
            OCR_CONTACT_RECORDS_STEM,
            "Blind answer: Independent response",
            "Credit a supported explanation.",
        )
    )


@pytest.mark.parametrize("choice", ["A", "B"])
def test_definition_requires_both_credit_points(choice):
    editor = Editor({"choice": choice})
    result = assess(
        editor,
        "H460/01",
        rule_id="definition",
        kind="short_answer",
        source_dependency="none",
        authoring_context={"authoring_syllabus_point": "specialisation and trade"},
        prompt="Explain specialisation and trade.",
        structured_mark_scheme=[
            MarkSchemePoint(text="Concentrate on one good.", marks=1),
            MarkSchemePoint(text="Exchange output.", marks=1),
            MarkSchemePoint(text="Private annotation", marks=0),
        ],
    )
    assert result.approved == (choice == "A")
    assert "Concentrate on one good.\nExchange output." in editor.prompts[0]
    assert "Private annotation" not in editor.prompts[0]


@pytest.mark.parametrize(
    "paper,reply,expected,verified",
    [
        ("H460/03", {"best_option": "B", "wording_issue": ""}, False, False),
        ("H460/03", {"best_option": "A", "wording_issue": ""}, True, False),
        ("7136/3", {"verdict": "sound", "issue": ""}, True, True),
        ("7132/1", {"verdict": "defect", "issue": "Ambiguous wording."}, False, True),
    ],
)
def test_recall_choice_distinguishes_blind_and_verified_review(
    paper, reply, expected, verified
):
    editor = Editor(reply)
    result = assess(
        editor,
        paper,
        kind="multiple_choice",
        rule_id="mcq",
        marks=1,
        task_operation="retrieve",
        source_dependency="none",
        correct_choice=0,
        prompt="Which is a factor of production?",
        choices=["Land", "Inflation", "Demand", "Price"],
    )
    assert result.approved is expected
    assert ("Verified answer: Land" in editor.prompts[0]) is verified
    assert "Inflation" in editor.prompts[0]


@pytest.mark.parametrize(
    "paper,contract,phrase,reply",
    [
        (
            "7136/3",
            {
                "operation": "economic_shift",
                "inputs": {
                    "curve": "S",
                    "direction": "right",
                    "x_axis": "quantity",
                    "y_axis": "price",
                },
            },
            "S to the right. The axes are quantity (horizontal) and price (vertical).",
            {"verdict": "sound", "issue": ""},
        ),
        (
            "7132/1",
            {"operation": "break_even_change", "unit": "effect", "decimal_places": 0},
            "break-even point N left of M",
            {"verdict": "sound", "issue": ""},
        ),
        (
            "H460/03",
            {"operation": "consumer_price_inflation"},
            "Which quantity",
            {"choice": "A"},
        ),
    ],
)
def test_selected_response_uses_printed_source_or_calculation_target(
    paper, contract, phrase, reply
):
    editor = Editor(reply)
    result = assess(
        editor,
        paper,
        number="6",
        kind="multiple_choice",
        rule_id="mcq",
        marks=1,
        source="deterministic-candidate-inputs",
        task_operation="transform" if paper == "H460/03" else "analyse",
        correct_choice=0,
        prompt="Which change follows?",
        choices=["Increase", "Decrease", "No change", "Uncertain"],
        authoring_context={"selected_response_contract": contract},
    )
    assert result.approved
    assert phrase in editor.prompts[0]


@pytest.mark.parametrize(
    "scope,objective,reply,phrase",
    [
        (ai.AQA_ECONOMICS_THEORY_SCOPE, "AO2", {"credit": "recall"}, "causes"),
        (
            ai.AQA_ECONOMICS_MULTIPLIER_EXPLANATION_SCOPE,
            "AO3",
            {"credit": "recall"},
            "causes",
        ),
        (
            ai.AQA_ECONOMICS_MULTIPLIER_INVESTIGATION_SCOPE,
            "AO4",
            {"judging": "fixed"},
            "the stated claim",
        ),
        (
            ai.AQA_ECONOMICS_INVESTMENT_RECOMMENDATION_SCOPE,
            "AO4",
            {"judging": "fixed"},
            "the programme",
        ),
    ],
)
def test_economic_review_only_uses_credited_relevant_objectives(
    scope, objective, reply, phrase
):
    editor = Editor(reply)
    result = assess(
        editor,
        "7136/2",
        scope=scope,
        structured_mark_scheme=[
            MarkSchemePoint(
                text="Relevant criterion", marks=1, assessment_objective=objective
            ),
            MarkSchemePoint(
                text="Recall criterion", marks=1, assessment_objective="AO1"
            ),
            MarkSchemePoint(
                text="Teacher guidance", marks=0, assessment_objective=objective
            ),
        ],
    )
    assert not result.approved and result.marking_issues
    prompt = editor.prompts[0]
    assert phrase in prompt and "Relevant criterion" in prompt
    assert "Recall criterion" not in prompt and "Teacher guidance" not in prompt


@pytest.mark.parametrize(
    "model,effect,first,second",
    [
        (
            {"visual_kind": "externality"},
            "socially efficient output falls while market output is unchanged",
            "fall",
            "unchanged",
        ),
        (
            {"visual_kind": "shift", "curve": "LRAS"},
            "productive capacity rises and price pressure falls",
            "rise",
            "fall",
        ),
    ],
)
def test_diagram_rejects_wrong_second_outcome(model, effect, first, second):
    for direction in (second, "rise"):
        editor = Editor({"direction": first}, {"direction": direction})
        result = assess(
            editor,
            "7136/2",
            scope=ai.AQA_ECONOMICS_DIAGRAM_SCOPE,
            kind="diagram_analysis",
            mark_scheme=[f"Show {effect}.", "Unrelated credit."],
            authoring_context={
                "preserve_prompt": True,
                "preserve_mark_scheme": True,
                "written_diagram_contract": {**model, "effect": effect},
            },
        )
        assert result.approved == (direction == second)
        assert all("Unrelated credit." not in prompt for prompt in editor.prompts)


@pytest.mark.parametrize(
    "paper,subject", [("7136/3", "economics_aqa"), ("7132/1", "business_aqa")]
)
def test_recall_solver_receives_public_choices_without_private_credit(
    monkeypatch, paper, subject
):
    task = make_task(
        paper,
        kind="multiple_choice",
        rule_id="mcq",
        marks=1,
        task_operation="retrieve",
        source_dependency="none",
        correct_choice=0,
        prompt="Which is a factor of production?",
        choices=["Land", "Inflation", "Demand", "Price"],
        mark_scheme=["Credit option A."],
        authoring_context={"internal_note": "Private annotation"},
    )

    class SolverUnavailable(Exception):
        pass

    def inspect_request(self, item, sources):
        assert item["subject"] == subject
        assert item["prompt"] == task.question.prompt
        assert item["choices"] == task.question.choices
        assert not {
            "correct_choice",
            "mark_scheme",
            "structured_mark_scheme",
            "authoring_context",
        }.intersection(item)
        assert not sources
        raise SolverUnavailable

    monkeypatch.setattr(ai.IndependentSolver, "solve", inspect_request)
    with pytest.raises(SolverUnavailable):
        ai._independently_validate_candidate(task, task.question, client=Editor())


@pytest.mark.parametrize(
    "updates,message",
    [
        ({"evidence_ids": ["unprinted"]}, "printed case"),
        ({"answer": "The system lost 300 records."}, "numerical claim"),
        ({"mark_points": ["Award for deleting 5 duplicates."]}, "numerical claim"),
        ({"steps": ["Verify"] * 4}, "four distinct operations"),
        ({"steps": ["Verify", "Compare", "Merge"]}, "four distinct operations"),
    ],
)
def test_case_solution_requires_evidence_and_distinct_supported_operations(
    monkeypatch, updates, message
):
    task = make_task(
        "H446/01", prompt=OCR_CONTACT_RECORDS_STEM, stimulus=[OCR_CONTACT_RECORDS_CASE]
    )
    solution = CanonicalSolution(
        item_id=task.id,
        answer="Check records.",
        evidence_ids=[ai.DISCUSSION_CASE_ID],
        steps=["Verify", "Compare", "Merge", "Archive"],
    ).model_copy(update=updates)
    monkeypatch.setattr(
        ai.IndependentSolver, "solve", lambda self, item, sources: solution
    )
    with pytest.raises(ValueError, match=message):
        ai._independently_validate_candidate(task, task.question, client=Editor())


@pytest.mark.parametrize(
    "rule,reference,field",
    [
        ("identification", "Extract 1", None),
        ("relationship_3", "Figure 1", "figure"),
        ("relationship_4", "Table 1", "table"),
    ],
)
def test_ocr_economics_rejects_changed_reference_or_data(rule, reference, field):
    task = make_task(
        "H460/02",
        rule_id=rule,
        source_references=[reference],
        authoring_context={field: {"value": 25}} if field else {},
    )
    changes = (
        {"authoring_context": {field: {"value": 26}}}
        if field
        else {"source_references": ["Extract 2"]}
    )
    candidate = task.question.model_copy(update=changes)
    with pytest.raises(ValueError, match=f"changed its printed {reference}"):
        ai._independently_validate_candidate(task, candidate, client=Editor())


@pytest.mark.parametrize("rule", ["evaluation_8", "evaluation_12"])
def test_evaluation_requires_all_named_sources_before_solving(rule):
    task = make_task("H460/02", rule_id=rule, source_references=["Extract 2"])
    with pytest.raises(ValueError, match="requires the named printed extracts"):
        ai._independently_validate_candidate(task, task.question, client=Editor())


@pytest.mark.parametrize(
    "topic_id,index,message",
    [
        ("absent", 0, "question 1 references unknown topic markets"),
        ("markets", 1, "could not locate the authoring unit"),
        ("markets", 0, "cannot rewrite the fixed question"),
    ],
)
def test_regeneration_rejects_invalid_target_before_editing(topic_id, index, message):
    task = make_task(
        "7136/2",
        authoring_context={"preserve_prompt": True, "preserve_mark_scheme": True},
    )
    section = GeneratedSection(
        id="A",
        title="Section A",
        instructions="Answer all questions.",
        options=[task.option],
    )
    paper = GeneratedPaper(
        paper_id="paper_2",
        paper_code=task.paper_code,
        title="Economics",
        duration_minutes=3,
        total_marks=2,
        seed=33,
        sections=[section],
    )
    rule = PaperRule(
        id=paper.paper_id,
        code=paper.paper_code,
        title=paper.title,
        duration_minutes=paper.duration_minutes,
        total_marks=paper.total_marks,
        allowed_topic_ids={topic_id},
        sections=[],
    )
    editor = Editor()
    current = paper.model_copy(deep=True)
    finding = ai.PaperFinding(
        kind="duplicate_demand",
        target_id="paper@sections.0.options.0.questions.0",
        peer_id="paper@sections.0.options.0.questions.1",
        target_quote="private target",
        peer_quote="private peer",
        reason="private explanation",
    )
    with pytest.raises(ValueError, match=message) as failure:
        ai.regenerate_generic_paper_item(
            paper,
            current,
            item_id=f"paper@sections.0.options.0.questions.{index}",
            findings=(finding,),
            rule=rule,
            syllabus_topics=[SimpleNamespace(id=topic_id)],
            syllabus_topic_ids=[topic_id],
            client=editor,
            subject="Economics",
            policy=ai.GenerationPolicy(),
            demand_profile=None,
            progress=None,
        )
    if topic_id == "markets" and index == 0:
        assert str(failure.value) == (
            f"question {task.question.number} failed assessment review: "
            "whole-paper review cannot rewrite the fixed question (duplicate demand)."
        )
    assert not editor.prompts
    assert current == paper
