from pathlib import Path

import pytest
from aqabizgen.configs import RULES
from aqabizgen.generator import build_paper
from aqabizgen.syllabus import load_syllabus

from Backend.Core.assessment_package import _extract_items
from Backend.Core.assessment_prompts import AssessmentPromptTask, task_source
from Backend.Core.mark_scheme_quality import validate_mark_scheme_item

SYLLABUS = load_syllabus(Path(__file__).resolve().parents[1] / "data/syllabus.json")


@pytest.mark.parametrize("seed", [123, 140])
@pytest.mark.parametrize(
    ("section", "index", "source", "decision", "outcome"),
    [
        (0, 2, 1, "service guarantee", "customer retention"),
        (1, 2, 2, "automatic quality checks", "operating costs"),
        (2, 0, 3, "distribution partnership", "rate of growth"),
        (2, 1, 2, "training programme", "ability to meet delivery deadlines"),
    ],
)
def test_paper_two_analysis_uses_the_same_named_evidence_in_print_review_and_credit(
    seed: int, section: int, index: int, source: int, decision: str, outcome: str
) -> None:
    paper = build_paper(RULES["paper_2"], SYLLABUS, seed)
    option = paper.sections[section].options[0]
    question = option.questions[index]
    reference = f"Extract {source}"
    printed = option.stimulus[source - 1]

    assert question.marks == 9
    assert question.assessment_objectives == {"AO1": 2, "AO2": 3, "AO3": 4}
    assert question.source_references == [reference]
    assert all(term in question.prompt for term in (reference, decision, outcome))
    assert decision in printed
    assert question.authoring_context["preserve_prompt"] is True
    assert question.authoring_context["preserve_mark_scheme"] is True
    assert any(
        reference in credit and decision in credit for credit in question.mark_scheme
    )
    assert any(
        outcome in credit for credit in question.mark_scheme if credit.startswith("AO3")
    )

    reviewer_source = task_source(
        AssessmentPromptTask(
            (section, 0, index), question, option, None, paper.paper_code
        )
    )
    assert {row["id"]: row["text"] for row in reviewer_source["evidence"]}[
        reference
    ] == printed
    items = _extract_items(
        paper.model_dump(mode="json"), subject="business_aqa", paper_number="2"
    )
    export = next(
        item for item in items if item["id"].startswith(f"{question.number}@")
    )
    assert export["evidence_ids"] == [reference]
    assert any(printed in passage for passage in export["context"])
    validate_mark_scheme_item(export)


def test_paper_two_operations_case_names_the_redesign_not_an_unrelated_topic() -> None:
    paper = build_paper(RULES["paper_2"], SYLLABUS, 123)
    extract = paper.sections[1].options[0].stimulus[1]

    assert "expects the redesign to improve consistency and reduce waste" in extract
    assert "business ownership and external environment would improve" not in extract
