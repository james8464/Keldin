"""Validate concise marking guidance and the integrity of registered rubrics."""

import pytest

from Backend.Core.mark_scheme_enrichment import _enrich_question
from tests.test_mark_scheme_enrichment import question, topic


def test_concise_objectives_apply_only_once():
    item = question(
        kind="analysis",
        command_word="Compare",
        marks=4,
        assessment_objectives={"AO1": 1, "AO2": 1, "AO3": 1, "AO4": 1},
    )
    guidance = _enrich_question(item, topic(), "economics").mark_scheme
    for objective in item.assessment_objectives:
        assert sum(line.startswith(objective + ":") for line in guidance) == 1
    assert any("comparison" in line for line in guidance)
    assert any("published statements" in line for line in guidance)


@pytest.mark.parametrize("marks", [3, 6])
def test_missing_analysis_evidence_rejected_before_rendering(marks):
    source = topic()
    source.points = [" "]
    item = question(
        kind="analysis",
        command_word="Explain",
        marks=marks,
        assessment_objectives={"AO3": marks},
    )
    with pytest.raises(ValueError, match="syllabus point"):
        _enrich_question(item, source, "economics")


def test_one_syllabus_point_cannot_be_its_own_second_route():
    source = topic()
    source.points = ["costs", " costs "]
    item = question(
        kind="analysis",
        command_word="Analyse",
        marks=6,
        assessment_objectives={"AO3": 6},
    )
    guidance = _enrich_question(item, source, "economics").mark_scheme
    assert sum("costs" in line for line in guidance) == 1
    assert not any("second valid route" in line for line in guidance)


@pytest.mark.parametrize(
    ("marks", "scheme", "message"),
    [
        (9, ["Credit an analysis."], "does not match"),
        (12, ["Level 1 (1–3): simple response"], "already has a marking rubric"),
    ],
)
def test_registered_rubric_requires_matching_tariff_and_no_existing_levels(
    marks, scheme, message
):
    item = question(
        kind="analysis", command_word="Analyse", marks=marks, mark_scheme=scheme
    )
    with pytest.raises(ValueError, match=message):
        _enrich_question(
            item,
            topic(),
            "business",
            printed_level_policy="aqa-business-12-mark-analysis",
        )
