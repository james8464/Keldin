"""Independent rejection and positive controls for printed source contracts."""

from __future__ import annotations

import random

import pytest
from aqaaccountgen.generator import _management_calculation, _place_answer
from cspapergen.generator import _paper2_sql_task
from cspapergen.models import Question, Stimulus
from cspapergen.topic_bank import build_reference_bank_questions
from ocrcsgen.generator import _boolean_calculation, _trace_content

from Backend.Core.accounting_scheme_content import _require_printed_table
from Backend.Core.computer_science_question_content import _markers
from Backend.Core.exam_blueprints import GeneratedQuestion
from Backend.Core.layout_master import LayoutConformanceError
from Backend.Core.subjects import edexcel_source_reasoning as edexcel
from Backend.Core.subjects.computer_science_contracts import SumTrace


def _sterling_question():
    return {
        "prompt": edexcel.STERLING_STEM,
        "marks": 1,
        "choices": [*edexcel.STERLING_DISTRACTORS, edexcel.STERLING_EXPORT_PRICE],
        "stimulus": {
            "kind": "exchange_rate_index_chart",
            "source_id": "example",
            "point_labels": [f"Year {year}" for year in range(1, 8)],
            "values": [1, 2, 3, 4, 5, 6, 7],
        },
    }


def test_choice_is_derived_from_the_printed_series():
    item = _sterling_question()
    result = edexcel.printed_reasoning(item)
    assert result is not None
    assert result.scope == edexcel.STERLING_SCOPE
    assert result.answer == item["choices"][3]
    assert result.evidence_id == "example"


@pytest.mark.parametrize(
    "field,invalid",
    [
        ("source_id", " "),
        ("source_id", True),
        ("kind", {}),
        ("point_labels", None),
        ("point_labels", ["Year 1"] * 6 + ["Year 7"]),
        ("values", None),
        ("values", [1, 2, 3, 4, 5, 6]),
        ("values", [10, 2, 3, 4, 5, 6, 7]),
        ("values", [1, 2, 3, 4, 5, 6, 1]),
        ("values", [1, 2, True, 4, 5, 6, 7]),
        ("values", [1, 2, 3, 0, 5, 6, 7]),
        ("values", [1, 2, 3, 4, 5, 6, "7"]),
        ("values", [1, 2, 3, 4, 5, 6, float("inf")]),
        ("values", [1, 2, 3, 4, None, 6, 7]),
        ("values", [1, 2, 3, 4, 5, 6, 10**400]),
        ("rows", [None]),
        ("rows", [[True]]),
    ],
)
def test_invalid_series_or_identity_cannot_earn_credit(field, invalid):
    item = _sterling_question()
    item["stimulus"][field] = invalid
    assert edexcel.printed_reasoning(item) is None


@pytest.mark.parametrize(
    "field,invalid",
    [
        ("marks", True),
        ("marks", 1.0),
        ("choices", [[], {}, "3", "4"]),
        ("choices", None),
        ("prompt", {}),
        ("stimulus", "unstructured"),
    ],
)
def test_invalid_choice_projection_has_no_supported_solution(field, invalid):
    item = _sterling_question()
    item[field] = invalid
    assert edexcel.printed_reasoning(item) is None


@pytest.mark.parametrize("cells", [[], ["one"], ["one", "1"], ["one", "", "", "1"]])
def test_missing_or_extra_award_columns_fail_closed(cells):
    headings = ["Account", "Amount", "Mark"]
    with pytest.raises(LayoutConformanceError, match="malformed award columns"):
        _require_printed_table(
            [[[*headings], cells]], headings, [["one", "1"]], "Q", award_columns=True
        )


def test_summary_columns_compare_the_correct_award():
    headings = ["Account", "Amount", "Mark"]
    _require_printed_table(
        [[[*headings], ["one", "£200", "1"]]],
        headings,
        [["one", "1"]],
        "Q",
        award_columns=True,
    )


def _marker(x, digit):
    return (x, 100.0, x + 8, 108.0, digit, 0, 0, 0)


@pytest.mark.parametrize(
    "ones,part", [("11", "1"), ("²", "1"), ("2", "11"), ("2", "²")]
)
def test_question_boxes_must_contain_one_printed_digit(ones, part):
    with pytest.raises(LayoutConformanceError, match="malformed"):
        _markers([_marker(54, "0"), _marker(72, ones), _marker(102, part)])


def test_owner_and_part_boxes_stay_distinct():
    assert _markers([_marker(54, "1"), _marker(72, "2"), _marker(102, "3")]) == [
        (86.0, 12, "3")
    ]


@pytest.mark.parametrize(
    "rule", ["budget", "variance_1", "variance_2", "costing_1", "costing_3"]
)
def test_incomplete_accounting_source_gets_a_diagnostic(rule):
    with pytest.raises(ValueError, match="chart values"):
        _management_calculation(rule, "Example", [1, 2, 3])


def test_sql_select_objectives_match_the_marking_at_construction():
    first = build_reference_bank_questions("4.10", random.Random(42))[0].parts[0]
    assert (
        first.assessment_objectives
        == first.marking.assessment_objectives
        == {"AO2": 3, "AO3": 2}
    )
    assert first.marking.ao == "AO2/AO3"


@pytest.mark.parametrize(
    "stimulus,message",
    [
        (None, "printed schema"),
        (Stimulus(kind="code", title="Missing SQL"), "source contract"),
    ],
)
def test_sql_source_is_validated_before_seed_draws(stimulus, message):
    question = Question.model_construct(stimulus=stimulus)
    rng = random.Random(11)
    initial = rng.getstate()
    with pytest.raises(ValueError, match=message):
        _paper2_sql_task(question, (1, 1, 2, 6, 2), rng)
    assert rng.getstate() == initial


@pytest.mark.parametrize("index", [0, 1, 5])
def test_boolean_question_rejects_unknown_variants(index):
    with pytest.raises(ValueError, match="Boolean calculation"):
        _boolean_calculation(index)


@pytest.mark.parametrize("signed,totals", [(False, [1, 1, 6]), (True, [0, -2, 3])])
def test_running_totals_and_trace_contract_are_consistent(signed, totals):
    trace = SumTrace(
        values=[1, 2, 5],
        threshold=2,
        initial_total=1,
        mode="add-or-subtract" if signed else "add-qualifying",
    )
    prompt, scheme, source = _trace_content(trace, 3)
    assert prompt == trace.prompt()
    assert SumTrace.model_validate(source) == trace
    assert ("mode" in source) == signed
    assert scheme[:3] == [
        f"After iteration {i}, total: {total}." for i, total in enumerate(totals, 1)
    ]
    assert scheme[3] == f"Final output: {totals[-1]}."


@pytest.mark.parametrize("position", [-1, 4, True, 1.0])
def test_invalid_answer_position_cannot_mutate_a_valid_question(position):
    question = GeneratedQuestion.model_construct(
        number="01", choices=["A", "B", "C", "D"], correct_choice=1
    )
    with pytest.raises(ValueError, match="answer position"):
        _place_answer(question, position)
    assert question.choices == ["A", "B", "C", "D"]
    assert question.correct_choice == 1


@pytest.mark.parametrize("position", range(4))
def test_valid_answer_position_updates_printed_key(position):
    question = GeneratedQuestion.model_construct(
        number="01", choices=["x", "right", "y", "z"], correct_choice=1
    )
    _place_answer(question, position)
    assert question.choices[position] == "right"
    assert question.correct_choice == position
    assert question.mark_scheme == [f"Option {'ABCD'[position]}: right."]
