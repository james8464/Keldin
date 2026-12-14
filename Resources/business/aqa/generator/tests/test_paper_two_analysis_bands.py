from pathlib import Path

import pymupdf
import pytest
from aqabizgen.configs import RULES
from aqabizgen.generator import build_paper
from aqabizgen.render_pdf import render_mark_scheme
from aqabizgen.syllabus import load_syllabus

SYLLABUS = load_syllabus(Path(__file__).resolve().parents[1] / "data/syllabus.json")


@pytest.mark.parametrize("number", ["01.3", "02.3", "03.1", "03.2"])
def test_paper_two_nine_mark_analysis_uses_board_band_cutoffs(number: str) -> None:
    paper = build_paper(RULES["paper_2"], SYLLABUS, 140)
    item = next(
        item
        for section in paper.sections
        for option in section.options
        for item in option.questions
        if item.number == number
    )
    assert item.marks == 9
    assert item.assessment_objectives == {"AO1": 2, "AO2": 3, "AO3": 4}
    assert item.authoring_context["level_policy_id"] == "aqa-business-9-mark-analysis"
    bands = [
        row.split(":", 1)[0]
        for row in item.mark_scheme
        if row.startswith("Level ") and not row.startswith("Level 0 ")
    ]
    assert bands == ["Level 3 (7–9)", "Level 2 (4–6)", "Level 1 (1–3)"]


def test_saved_paper_two_keeps_inline_nine_mark_bands(tmp_path: Path) -> None:
    paper = build_paper(
        RULES["paper_2"], SYLLABUS, 140, case_revision="business-paper2-case-marking-v6"
    )
    scheme = tmp_path / "scheme.pdf"
    render_mark_scheme(paper, scheme)
    with pymupdf.open(scheme) as document:
        text = " ".join(page.get_text() for page in document)
    assert "Level 3 (8–9)" not in text
    assert text.count("Level 3 (7–9)") == 4
    assert text.count("Level 2 (4–6)") == 4
    assert text.count("Level 1 (1–3)") == 4
