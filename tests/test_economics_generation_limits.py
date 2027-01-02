"""Contracts for missing, malformed and contradictory economics evidence."""

import json
import random
from typing import Any

import pytest
from ocregen import generator as ocr
from ocregen.configs import load_rule
from ocregen.syllabus import Topic
from pastpapergen.ollama_client import _question_solver_item

from Backend.Core.exam_blueprints import QuestionRule
from Backend.Core.subjects import economics_contracts as econ
from tests.support.edexcel import forced_part


def rule(name: str, kind: str = "data_response") -> QuestionRule:
    return QuestionRule(id=name, kind=kind, marks=15, command_word="Explain")


def topic(name: str = "micro-1") -> Topic:
    return Topic(id=name, component=1, title="Scarcity", points=["supply", "demand"])


def figure() -> ocr._ThemeFigure:
    return {
        "number": "1.1",
        "labels": ["2020", "2021"],
        "title": "Activity",
        "units": "index",
        "reading_table_layout": "rows",
        "series": [
            {"label": "Output index", "values": [100, 110]},
            {"label": "Export index", "values": [95, 92]},
        ],
    }


def test_extract_and_credit_follow_the_same_series() -> None:
    chart = figure()
    source = ocr._extract(topic(), "trade", 1000, random.Random(5), 1, figure=chart)
    assert "output index changed from 100 to 110" in source.text
    assert "export index changed from 95 to 92" in source.text
    _, credit = ocr._data_response(
        rule("other"), "supply", "Extract 1", chart, [100, 110], {}, []
    )
    assert "export index changes from 95 to 92" in credit[2]
    *_, context, refs = ocr._question_source(
        rule("extract_1_compare"),
        topic(),
        "trade",
        [],
        random.Random(5),
        [chart],
        None,
        None,
    )
    assert context["bound_concepts"] == ["supply", "demand"]
    assert refs == ["Extract 1"]


def test_single_series_prompt_and_source_reference() -> None:
    refs: list[str] = []
    prompt, credit = ocr._data_response(
        rule("extract_1_compare"), "growth", "Extract 1", None, [100, 102], {}, refs
    )
    assert "Figure 1.1, explain" in prompt
    assert refs == ["Figure 1.1"]
    assert "increase of 2.0" in credit[1]


@pytest.mark.parametrize("context", [{}, {"figure": figure()}])
def test_comparison_requires_named_activity_series(context: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="comparison"):
        ocr._data_response(
            rule("comparison"), "growth", "Extract 1", None, [100, 102], context, []
        )


def test_comparison_rejects_ambiguous_interior_years() -> None:
    readings = [100, 104, 109, 116]
    chart = {
        "number": "1",
        "labels": ["2021", "2022", "2022", "2024"],
        "series": [{"label": "Activity index", "values": readings}],
    }
    with pytest.raises(ValueError, match="printed Activity index"):
        ocr._data_response(
            rule("comparison"),
            "growth",
            "Figure 1",
            None,
            readings,
            {"figure": chart},
            [],
        )


@pytest.mark.parametrize(
    "marks, phrase", [(8, "effectiveness of a policy"), (12, "main influence")]
)
def test_unbound_evaluation_uses_the_supplied_context_and_tariff(marks, phrase):
    evaluation = QuestionRule(
        id=f"evaluation_{marks}",
        kind="extended_response",
        marks=marks,
        command_word="Evaluate",
    )
    question = ocr._question(
        evaluation, "1(d)", topic(), "housing", 1, [100, 110], random.Random(2)
    )
    assert phrase in question.prompt and "extracts about housing" in question.prompt
    assert not question.source_references
    assert any(f"–{marks})" in line for line in question.mark_scheme)


def test_calculation_and_identification_need_printed_inputs() -> None:
    with pytest.raises(ValueError, match="primary index figure"):
        ocr._calculation_credit(
            rule("extract_1_calc"), [100, 110], 1, None, "Extract 1", None, {}, []
        )
    with pytest.raises(ValueError, match="Extract 1"):
        ocr._identification_credit(None, {}, [])


@pytest.mark.parametrize(
    ("name", "kind", "message"),
    [
        ("extract_2_identify", "short_answer", "printed figure"),
        ("diagram", "diagram_analysis", "printed cost change"),
        ("extract_1_explain", "data_response", "printed evidence"),
    ],
)
def test_question_needs_bound_evidence(name: str, kind: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        ocr._question(
            rule(name, kind), "31", topic(), "trade", 5, [100, 110], random.Random(5)
        )


def test_theme_requires_extract_identifier() -> None:
    theme = ocr.theme_for_seed(5)
    topics = {d.topic_id: topic(d.topic_id) for d in theme.decisions}
    with pytest.raises(ValueError, match="has no extract"):
        ocr._written_option(
            load_rule("paper_3"),
            "B",
            0,
            topic(),
            [rule("other")],
            random.Random(5),
            theme=theme,
            topics_by_id=topics,
            live=False,
        )


def evaluation(**kwargs: Any) -> tuple[str, list[str]]:
    return ocr._evaluation_credit(
        rule("extract_1_eval", "extended_response"),
        topic(),
        "growth",
        "Extract 1",
        "trade",
        {},
        [],
        policy_extract=None,
        macro_essay=None,
        **kwargs,
    )


def test_registered_decision_requires_matching_extract() -> None:
    with pytest.raises(ValueError, match="Missing extract"):
        evaluation(
            extract_number=None,
            theme_decision=ocr.theme_for_seed(1).decisions[0],
            activity_extracts=None,
        )
    prompt, credit = evaluation(
        extract_number=1, theme_decision=None, activity_extracts=None
    )
    assert "Extract 1" in prompt
    assert len(credit) == 4 and all("Level " not in line for line in credit)


def test_activity_credit_requires_a_recognised_prompt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        ocr, "ocr_economics_activity_prompt", lambda _: "Unrecognised prompt"
    )
    with pytest.raises(ValueError, match="public source contract"):
        evaluation(extract_number=None, theme_decision=None, activity_extracts=[])


def test_unreserved_retrieval_uses_topic_and_answer_position() -> None:
    option = ocr._mcq(31, topic("macro-4"), random.Random(2), rule("mcq"), 2, 1)
    item = option.questions[0]
    assert item.choices[2] == "When trade elasticities are sufficiently high"
    assert item.mark_scheme == [item.choices[2]]


RELATION = econ.OCR_ECONOMICS_FIGURE_RELATIONSHIP_PROMPT.format(
    first="2020", last="2021"
)


@pytest.mark.parametrize(
    "update",
    [
        {"labels": None},
        {"labels": "AB"},
        {"labels": ["2020", {}]},
        {"series": None},
        {"series": [None]},
        {"series": [{}, None]},
        {"series": [{}, {}]},
        {"series": [{"label": "Activity index", "values": None}]},
        {
            "series": [
                {"label": "Real output per head"},
                {"label": "Real household consumption per head", "values": [1, 2]},
            ]
        },
    ],
)
def test_invalid_figure_schema_cannot_earn_credit(update: dict[str, Any]) -> None:
    raw = json.dumps({"number": "1", "labels": ["2020", "2021"], **update})
    assert econ.ocr_economics_relationship_work(RELATION, "Figure 1", raw) is None


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ([100, 100], "unchanged"),
        ([100, 105], "same direction"),
        ([100, 90], "opposite directions"),
        ([100, True], None),
        ([100, 10**400], None),
        ([100], None),
    ],
)
def test_endpoint_judgement(values: list[int], expected: str | None) -> None:
    raw = json.dumps(
        dict(
            number="1",
            labels=["2020", "2021"],
            series=[
                {"label": "Real output per head", "values": [90, 101]},
                {"label": "Real household consumption per head", "values": values},
            ],
        )
    )
    result = econ.ocr_economics_relationship_work(RELATION, "Figure 1", raw)
    if expected is None:
        assert result is None
    else:
        assert result and expected in result[2][0]


@pytest.mark.parametrize(
    "rows",
    [
        [],
        [["A", 1, 1], ["B", 2, 2], ["C", 3, True]],
        [["A", 1, 1], ["B", 2, 3], ["A", 3, 2]],
        [["A", 1, 1], ["B", 2, 2], ["C", 3, 3]],
    ],
)
def test_table_needs_distinct_areas_and_one_reversal(rows: list[list[Any]]) -> None:
    raw = json.dumps(
        [["Area", "Capital per worker (£000)", "Output per hour (£)"], *rows]
    )
    assert (
        econ.ocr_economics_relationship_work(
            econ.OCR_ECONOMICS_TABLE_RELATIONSHIP_PROMPT, "Table 1", raw
        )
        is None
    )


def test_missing_and_unrecognised_evidence() -> None:
    assert econ.ocr_economics_relationship_work(RELATION, "Figure 1", "{") is None
    assert econ.ocr_elasticity_spending_work("", []) is None
    assert econ.aqa_economics_discussion_steps("Explain", "", "") is None
    assert econ.solve_aqa_economics_concept_choice({}) is None
    item = {
        "kind": "multiple_choice",
        "marks": 1,
        "prompt": "Unrecognised",
        "choices": ["A", "B", "C", "D"],
    }
    assert econ.solve_aqa_economics_concept_choice(item) is None
    item["prompt"] = (
        "A central bank raises its policy interest rate. Which is the most likely short-run effect?"
    )
    with pytest.raises(ValueError, match="one correct"):
        econ.solve_aqa_economics_concept_choice(item)
    with pytest.raises(ValueError, match="printed cost change"):
        econ.ocr_market_cost_diagram_work(econ.OCR_MARKET_COST_DIAGRAM_PROMPT, [])
    with pytest.raises(ValueError, match="unsupported OCR"):
        econ.ocr_economics_policy_evaluation_work(
            "Extract 1: Policy-makers considered a gift. Supporters predicted growth. However, data is sparse. The figures therefore need scrutiny."
        )


def test_edexcel_operation_bound_to_source() -> None:
    question = forced_part("household_savings_line_chart", "calculate", 2)
    item = _question_solver_item(question, question.parts[0])
    with pytest.raises(ValueError, match="different requested operation"):
        econ.solve_economics_contract({**item, "command_word": "Discuss"})


def test_missing_trade_elasticities_cannot_be_inferred(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stem, choices = econ.ocr_trade_adjustment_choice("strong")
    redacted = stem.replace("0.8", "unknown")
    monkeypatch.setattr(
        econ, "ocr_trade_adjustment_choice", lambda _: (redacted, choices)
    )
    assert econ.ocr_trade_adjustment_work(redacted, choices) is None
    case = ocr.investment_choice(4)
    assert (
        econ.ocr_investment_change_work(
            case.prompt, [case.correct, *case.distractors[:2], "No effect"]
        )
        is None
    )


def test_calculation_rechecks_mutable_givens(monkeypatch: pytest.MonkeyPatch) -> None:
    source = forced_part("pes_data_table", "calculate", 4).source_instance
    validate = econ._validate_calculation_source

    def mutate_after_validation(data: econ.EconomicsSource) -> None:
        validate(data)
        data.givens["quantity_supply_change"] = econ.SourceCell(text="unknown")

    monkeypatch.setattr(econ, "_validate_calculation_source", mutate_after_validation)
    with pytest.raises(ValueError, match="Missing numeric input"):
        econ.calculation(source, 4)


TRADE_A = "The activity index for Wales changed from 99 to 102. Firms say export and import demand become more price responsive after existing contracts expire."
INVESTMENT_A = "The activity index for Wales changed from 99 to 102. Local firms report spare capacity and a stable short-run aggregate supply schedule."
BASELINE = "The common baseline is estimated from the previous five years of data."
INVESTIGATION = (
    "Assess the extent to which the data in the source insert support the claim that "
)
TRADE_CLAIM = (
    INVESTIGATION
    + "a depreciation can raise net exports when demand elasticities and supply capacity permit quantities to adjust in Wales."
)
INVESTMENT_CLAIM = (
    INVESTIGATION
    + "the multiplier makes the final increase in aggregate demand larger than the initial injection in Wales."
)


def investment_extract(end: int) -> str:
    return f"{BASELINE} Additional autonomous investment against baseline changed from 1 million pounds per year to {end} million pounds per year. Real output above the same baseline changed from 4 million pounds per year to 5 million pounds per year."


@pytest.mark.parametrize(
    ("prompt", "a", "b"),
    [
        (TRADE_CLAIM, TRADE_A, ""),
        (INVESTMENT_CLAIM, INVESTMENT_A, ""),
        (INVESTMENT_CLAIM, INVESTMENT_A, BASELINE),
        (INVESTMENT_CLAIM, INVESTMENT_A, investment_extract(1)),
    ],
)
def test_incomplete_investigation(prompt: str, a: str, b: str) -> None:
    assert econ.aqa_economics_multiplier_investigation_steps(prompt, a, b) is None


def test_investigation_identifies_contrary_evidence() -> None:
    trade = econ.aqa_economics_multiplier_investigation_steps(
        TRADE_CLAIM,
        TRADE_A,
        "Trade-weighted exchange-rate index changed from 108 to 110. Real net exports changed from 10 million pounds per year to 9 million pounds per year.",
    )
    assert trade and "does not show" in trade[2]
    output = econ.aqa_economics_multiplier_investigation_steps(
        INVESTMENT_CLAIM, INVESTMENT_A, investment_extract(3)
    )
    assert output and "ratio of 0.50" in output[2] and "does not support" in output[2]


@pytest.mark.parametrize(
    ("a", "claim", "proposal"),
    [
        (
            TRADE_A,
            "the conditions under which a currency depreciation can improve the current-account balance",
            "a package that improves export productivity rather than targeting the exchange rate alone",
        ),
        (
            INVESTMENT_A,
            "how an increase in autonomous investment can create a multiplied increase in national income",
            "a temporary programme of high-return public investment",
        ),
    ],
)
def test_explanation_and_recommendation_need_case_evidence(
    a: str, claim: str, proposal: str
) -> None:
    explain = f"Explain {claim}. Use evidence from the source insert to apply your explanation."
    assert econ.aqa_economics_multiplier_explanation_steps(explain, a, "") is None
    prompt = f"After considering Extract D and the evidence in Extracts A, B and C, would you recommend {proposal} for Wales? Justify your recommendation."
    assert (
        econ.aqa_economics_investment_recommendation_steps(prompt, a, "", "", "")
        is None
    )
    assert (
        econ.aqa_economics_investment_recommendation_steps(prompt, "", "", "", "")
        is None
    )


def test_alternate_choice_preserves_credit_without_seeded_retrieval(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ocr, "seeded_retrieval_choice", lambda number, seed: None)
    option = ocr._mcq(24, topic(), random.Random(2), rule("mcq"), 1, 1)
    item = option.questions[0]
    assert item.choices[1] == "A free good has no opportunity cost at the point of use"
    assert item.mark_scheme == [item.choices[1]]


@pytest.mark.parametrize("readings", [None, "01", [100, 101]])
def test_activity_series_requires_numeric_readings(readings: Any) -> None:
    prompt = econ.OCR_ACTIVITY_COMPARISON_PROMPT.format(first="2020", last="2021")
    evidence = json.dumps(
        {
            "number": "1",
            "labels": ["2020", "2021"],
            "series": [{"label": "Activity index", "values": readings}],
        }
    )
    result = econ.ocr_economics_relationship_work(prompt, "Figure 1", evidence)
    if isinstance(readings, list):
        assert result and result[0] == econ.OCR_ACTIVITY_COMPARISON_SCOPE
    else:
        assert result is None
