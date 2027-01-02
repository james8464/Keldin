"""Exercise review dispatch and rejection with a single offline provider response."""

import pytest

from Backend.Core import ai_assessment as assessment
from Backend.Core.assessment_prompts import AssessmentPromptTask
from Backend.Core.exam_blueprints import (
    GeneratedOption,
    GeneratedQuestion,
    MarkSchemePoint,
)
from Backend.Core.independent_solver import CanonicalSolution
from tests.support.fixtures import OfflineAssessmentClient


class Editor(OfflineAssessmentClient):
    compact_local_ollama = True

    def __init__(self, reply):
        self.reply = reply
        self.prompts = []

    def generate_request(self, request):
        assert request.operation == "review"
        self.prompts.append(request.prompt)
        return self.reply


def review(
    editor, scope, prompt, *, schema=None, code=None, answer="Independent answer"
):
    question = GeneratedQuestion(
        number="1",
        rule_id="calculation" if schema else "analysis",
        topic_id="operations",
        kind="trace" if code is not None else "calculation" if schema else "analysis",
        marks=2,
        command_word="Calculate" if schema else "Explain",
        prompt=prompt,
        mark_scheme=["Check the working."],
        authoring_context={"cs_input_contract": schema} if schema else {},
    )
    option = GeneratedOption(
        id="A", title="Section A", questions=[question], stimulus=code or []
    )
    task = AssessmentPromptTask(
        (0, 0, 0), question, option, None, "H446/01" if schema else "H460/01"
    )
    solution = CanonicalSolution(item_id=task.id, answer=answer, verified_scope=scope)
    return assessment._checkpointed_review(
        task,
        question,
        editor,
        "Computer Science" if schema else "Economics",
        solution,
        None,
    )


@pytest.mark.parametrize(
    "schema,stem,accepted,rejected",
    [
        (
            {"kind": "boolean-evaluation", "expression": "(NOT A) AND B"},
            "Evaluate (NOT A) AND B.",
            {"operator": "AND"},
            {"operator": "OR"},
        ),
        (
            {"kind": "unsigned-sum"},
            "Calculate the sum and indicate overflow.",
            {"choice": "A"},
            {"choice": "B"},
        ),
        (
            {"kind": "floating-encode"},
            "Encode using mantissa followed by exponent.",
            {"evidence": "mantissa", "choice": "A"},
            {"evidence": "mantissa", "choice": "unclear"},
        ),
        (
            {"kind": "bitmap-bytes"},
            "Calculate the bitmap size in bytes.",
            {"choice": "A"},
            {"choice": "B"},
        ),
        (
            {
                "kind": "sound-bytes",
                "sample_rate": 8000,
                "sample_depth": 16,
                "duration": 3,
            },
            "Calculate the size of 3 seconds at 8000 Hz and 16 bits.",
            {"sample_rate": 8000, "sample_depth": 16, "duration": 3},
            {"sample_rate": 8000, "sample_depth": 8, "duration": 3},
        ),
        (
            {"kind": "denary-hex", "value": 45},
            "Convert 45 to hexadecimal.",
            {"denary_input": 45, "output_base": 16},
            {"denary_input": 45, "output_base": 2},
        ),
    ],
)
def test_computing_editor_rejects_incorrect_readings_without_retry(
    schema, stem, accepted, rejected
):
    for expected, reply in ((True, accepted), (False, rejected)):
        editor = Editor(reply)
        result = review(editor, "declared-numeric-outputs-only", stem, schema=schema)
        assert result.approved is expected
        assert bool(result.issues) is not expected
        assert len(editor.prompts) == 1
        assert "Independent answer" not in editor.prompts[0]


@pytest.mark.parametrize("code", [[], ["Header"], ["Header", "  "]])
def test_trace_needs_printed_code_before_request(code):
    editor = Editor({"choice": "A"})
    with pytest.raises(ValueError, match="printed pseudocode"):
        review(
            editor,
            "declared-numeric-outputs-only",
            "Trace.",
            schema={"kind": "bounded-sum-trace"},
            code=code,
        )
    assert not editor.prompts


@pytest.mark.parametrize("choice", ["A", "B", "unclear"])
def test_trace_checks_the_code_instead_of_the_supplied_answer(choice):
    editor = Editor({"choice": choice})
    code = "FOR i = 1 TO 3\n total = total + i\nNEXT i\nOUTPUT total"
    result = review(
        editor,
        "declared-numeric-outputs-only",
        "Trace.",
        schema={"kind": "bounded-sum-trace"},
        code=["Header", code],
    )
    assert result.approved == (choice == "A")
    assert len(editor.prompts) == 1
    assert code in editor.prompts[0]
    assert "Independent answer" not in editor.prompts[0]


@pytest.mark.parametrize(
    "scope,phrase",
    [
        (assessment.OCR_MONOPSONY_SCOPE, "labour market"),
        (assessment.OCR_CIRCULAR_FLOW_SCOPE, "withdrawal"),
        (assessment.OCR_AUTOMATIC_STABILISER_SCOPE, "fiscal rules"),
        (assessment.OCR_INTEREST_RATE_SCOPE, "borrowing"),
        (assessment.OCR_INVESTMENT_CHANGE_SCOPE, "supply assumption"),
        (assessment.OCR_POLLUTION_OUTPUT_SCOPE, "decision criterion"),
    ],
)
def test_economics_reviewer_uses_the_matching_editorial_question(scope, phrase):
    for choice in ("A", "B", "unclear"):
        editor = Editor({"choice": choice})
        result = review(editor, scope, "Identify the relevant feature.")
        assert result.approved == (choice == "A")
        assert len(editor.prompts) == 1
        assert phrase in editor.prompts[0]
        assert "Independent answer" not in editor.prompts[0]


@pytest.mark.parametrize("cost", [20, 21])
def test_cost_review_uses_printed_sentence_and_omits_solution(cost):
    editor = Editor({"monthly_cost": cost})
    result = review(
        editor,
        assessment.OCR_PROFIT_COMPARISON_SCOPE,
        "Rent costs £20 per month. Sales are £75.",
    )
    assert result.approved == (cost == 20)
    assert "£20" in editor.prompts[0]
    assert "£75" not in editor.prompts[0]


def test_incomplete_pass_count_does_not_fall_through_to_an_unrelated_solver():
    from Backend.Core.subjects import computer_science_contracts as contracts

    item = {
        "kind": "hash_search_sort",
        "context": contracts.AQA_PAPER_ONE_ALGORITHMS_STEM,
        "marks": 1,
        "response_slots": ["passes"],
        "prompt": "How many passes?",
        "authoring_context": {"cs_input_contract": {"kind": "denary-hex", "value": 12}},
    }
    assert contracts.solve_computer_science_contract(item) is None
    answer = contracts.solve_computer_science_contract(
        {"authoring_context": item["authoring_context"]}
    )
    assert answer is not None
    assert answer["answer"] == {"hexadecimal": "0C"}


@pytest.mark.parametrize("left,right", [(0, 0), (254, 1), (255, 1), (255, 255)])
def test_unsigned_sum_distinguishes_the_carry_from_the_eight_bit_answer(left, right):
    from Backend.Core.subjects.computer_science_contracts import (
        solve_computer_science_contract,
    )

    result = solve_computer_science_contract(
        {
            "authoring_context": {
                "cs_input_contract": {
                    "kind": "unsigned-sum",
                    "left": left,
                    "right": right,
                }
            }
        }
    )
    assert result is not None
    assert result["answer"] == {
        "8-bit-result": format((left + right) & 255, "08b"),
        "overflow": "yes" if left + right >= 256 else "no",
    }


@pytest.fixture
def assessment_task():
    credit = "Profit falls because total costs rise while revenue is unchanged."
    question = GeneratedQuestion(
        number="1",
        rule_id="explanation",
        topic_id="profit",
        kind="analysis",
        marks=1,
        command_word="Explain",
        prompt="Explain why rising costs may reduce profit.",
        assessment_objectives={"AO1": 1},
        mark_scheme=[credit],
        structured_mark_scheme=[
            MarkSchemePoint(
                text=credit, marks=1, assessment_objective="AO1", credit_type="point"
            )
        ],
    )
    option = GeneratedOption(id="A", title="Section A", questions=[question])
    return AssessmentPromptTask((0, 0, 0), question, option, None, "7132/1")


def test_cached_item_cannot_bypass_required_difficulty_profile(
    tmp_path, assessment_task
):
    from Backend.Core.assessment_checkpoints import (
        AssessmentCheckpointStore,
        CheckpointIdentity,
    )

    store = AssessmentCheckpointStore(
        tmp_path / "review.json",
        CheckpointIdentity(
            paper_id="paper",
            seed=123,
            provider="test",
            model="fixture",
            blueprint_sha256="b" * 64,
            prompt_version="test",
        ),
    )
    store.save_item(assessment_task.id, assessment_task.question)
    editor = Editor({})
    with pytest.raises(ValueError, match="requires a paper profile"):
        assessment._generate_batch(
            [assessment_task],
            client=editor,
            subject="Business",
            seed=123,
            policy=assessment.GenerationPolicy(require_difficulty_review=True),
            progress=None,
            checkpoint_store=store,
        )
    assert store.load_item(assessment_task.id) == assessment_task.question
    assert not editor.prompts


def test_short_prompts_honour_the_configured_draft_similarity_limit(assessment_task):
    with pytest.raises(ValueError, match="only a paraphrase"):
        assessment._candidate_question(
            assessment_task,
            {"prompt": "Explain how rents influence profits."},
            client=Editor({}),
            policy=assessment.GenerationPolicy(draft_similarity_limit=0),
        )


@pytest.mark.parametrize(
    "values",
    [
        None,
        [],
        {"price": True},
        {"price": False},
        {"price": "2"},
        {"price": None},
        {"price": float("nan")},
        {"price": float("inf")},
        {"price": 10**1000},
        {"price": 2, "tax": []},
        {2: 3},
    ],
)
def test_invalid_generated_numbers_are_rejected_before_contract_checks(
    assessment_task, values
):
    with pytest.raises(ValueError, match="generated_numeric_values"):
        assessment._candidate_question(
            assessment_task,
            {
                "prompt": "Explain how rents influence profits.",
                "generated_numeric_values": values,
            },
            client=Editor({}),
            policy=assessment.GenerationPolicy(),
        )


def test_valid_generated_numbers_reach_contract_validation(assessment_task):
    with pytest.raises(
        ValueError, match=r"undeclared generated numeric fields.*price.*tax"
    ):
        assessment._candidate_question(
            assessment_task,
            {
                "prompt": "Explain how rents influence profits.",
                "generated_numeric_values": {"price": 2, "tax": 0.25},
            },
            client=Editor({}),
            policy=assessment.GenerationPolicy(),
        )


@pytest.mark.parametrize(
    "layout,evidence",
    [
        ("mantissa followed by exponent", "exponent"),
        ("mantissa followed by exponent", ""),
        ("exponent followed by mantissa", "mantissa"),
        ("mantissa followed by mantissa", "mantissa"),
        ("mantissa and exponent", "mantissa"),
    ],
)
def test_field_order_needs_matching_printed_evidence(layout, evidence):
    editor = Editor({"choice": "A", "evidence": evidence})
    result = review(
        editor,
        "declared-numeric-outputs-only",
        f"Encode using {layout}.",
        schema={"kind": "floating-encode"},
    )
    assert not result.approved
    assert len(editor.prompts) == 1
