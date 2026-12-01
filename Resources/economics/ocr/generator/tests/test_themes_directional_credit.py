from pathlib import Path

import pytest
from ocregen.configs import RULES
from ocregen.generator import build_paper
from ocregen.syllabus import load_syllabus

SYLLABUS = load_syllabus(Path(__file__).resolve().parents[1] / "data/syllabus.json")


@pytest.mark.parametrize(
    ("seed", "index", "reason", "connection"),
    [
        (0, "Loft insulation uptake index", "high installation quotes", "delay"),
        (4, "Loft insulation uptake index", "buying group", "lower"),
        (8, "Loft insulation uptake index", "buying group", "offset"),
        (1, "Ferry journeys index", "new bus connections", "attractive"),
        (11, "Ferry journeys index", "remote work", "commuting"),
    ],
)
def test_explanation_uses_an_observed_reason_for_the_direction_of_the_printed_index(
    seed: int, index: str, reason: str, connection: str
) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed)
    option = paper.sections[1].options[0]
    question = option.questions[1]
    mechanism, reading, application = [
        point for point in question.structured_mark_scheme if point.marks
    ]

    assert question.number == "32"
    assert [
        point.assessment_objective for point in (mechanism, reading, application)
    ] == [
        "AO1",
        "AO2",
        "AO2",
    ]
    assert index.casefold() in option.stimulus[0].casefold()
    assert index.casefold() in reading.text.casefold()
    assert reason in option.stimulus[0].casefold()
    assert reason in application.text.casefold()
    assert connection in application.text.casefold()
    assert "proves a cause" in application.do_not_accept[-1]
    if seed == 8:
        assert "high installation quotes" in application.text.casefold()
        assert "ended unchanged" in reading.text


@pytest.mark.parametrize(
    ("seed", "number", "overall_comparison"),
    [
        (8, "34", "Only one index has a nonzero net change"),
        (10, "37", "Neither index has a net change"),
    ],
)
def test_comparison_treats_return_to_start_as_no_net_change_not_a_flat_series(
    seed: int, number: str, overall_comparison: str
) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed)
    questions = paper.sections[1].options[0].questions
    question = next(item for item in questions if item.number == number)
    series = question.authoring_context["figure"]["series"]
    assert any(
        values[0] == values[-1] and len(set(values)) > 1
        for values in (s["values"] for s in series)
    )
    assert "overall change from 2019 to 2023" in question.prompt
    assert any(overall_comparison in line for line in question.mark_scheme)
