from pathlib import Path

import pymupdf
import pytest
from ocregen.configs import RULES
from ocregen.generator import build_paper
from ocregen.render_pdf import render_mark_scheme
from ocregen.syllabus import load_syllabus

from Backend.Core.level_of_response import registered_level_policies

SYLLABUS = load_syllabus(Path(__file__).resolve().parents[1] / "data/syllabus.json")


@pytest.mark.parametrize(
    ("index", "question_number", "tariff", "ranges"),
    [
        (2, "33", 15, ("(11–15)", "(6–10)", "(1–5)", "(0)")),
        (5, "36", 15, ("(11–15)", "(6–10)", "(1–5)", "(0)")),
        (7, "38", 8, ("(5–8)", "(1–4)", "(0)")),
    ],
)
def test_paper_three_uses_the_same_ocr_bands_in_scheme_and_contract(
    index: int, question_number: str, tariff: int, ranges: tuple[str, ...]
) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    question = paper.sections[1].options[0].questions[index]
    assert question.number == question_number and question.marks == tariff
    printed = [
        line.split(":")[0] for line in question.mark_scheme if line.startswith("Level ")
    ]
    assert printed == [
        f"Level {level} {limits}"
        for level, limits in zip(range(len(ranges) - 1, -1, -1), ranges, strict=True)
    ]
    assert (
        question.authoring_context["level_policy_id"]
        == f"ocr-economics-themes-{tariff}-mark"
    )
    policy = registered_level_policies()[question.authoring_context["level_policy_id"]]
    assert policy.board == "ocr"
    assert policy.maximum_mark == tariff and len(policy.levels) == len(ranges)
    assert sum(question.assessment_objectives.values()) == tariff


def test_themes_pdf_does_not_print_the_generic_four_band_grid(tmp_path: Path) -> None:
    path = tmp_path / "scheme.pdf"
    render_mark_scheme(build_paper(RULES["paper_3"], SYLLABUS, 123), path)
    with pymupdf.open(path) as document:
        text = " ".join(page.get_text() for page in document)
    assert "Level 4" not in text
    assert text.count("Level 3 (11–15)") == 2
    assert "Level 2 (5–8)" in text
