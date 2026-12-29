from collections import Counter
from pathlib import Path

import pymupdf
import pytest
from ocregen.configs import RULES
from ocregen.generator import build_paper
from ocregen.render_pdf import (
    _economics_diagram_pair,
    render_mark_scheme,
    render_question_paper,
)
from ocregen.syllabus import load_syllabus
from reportlab.graphics.shapes import Line, String
from reportlab.pdfbase import pdfmetrics


def test_micro_diagram_credits_distinct_features_of_a_determinate_market_shock():
    syllabus = load_syllabus(
        Path("Resources/economics/ocr/generator/data/syllabus.json")
    )
    directions = set()
    for seed in range(12):
        paper = build_paper(RULES["paper_1"], syllabus, seed)
        option = paper.sections[0].options[0]
        question = option.questions[1]
        assert question.number == "1(b)"
        direction = question.authoring_context["market_marginal_cost_change"]
        assert direction in {"rise", "fall"}
        directions.add(direction)
        assert f"marginal costs {direction}" in option.stimulus[0]
        assert "For part (b) only" in option.stimulus[0]
        assert f"marginal costs {direction}" not in question.prompt
        assert "Extract 1" in question.prompt
        assert "demand remains unchanged" in option.stimulus[0]
        assert "equilibrium price and quantity" in question.prompt
        assert question.topic_id == "micro-2"
        marks: Counter[str] = Counter()
        for criterion in question.structured_mark_scheme:
            marks[criterion.assessment_objective] += criterion.marks
        assert marks == {"AO1": 2, "AO2": 2}
        criteria = [point.text for point in question.structured_mark_scheme]
        assert len(criteria) == len(set(criteria)) == 4
        shift, price, quantity = (
            ("left", "higher", "lower")
            if direction == "rise"
            else ("right", "lower", "higher")
        )
        assert any(f"shifts {shift}" in point for point in criteria)
        assert any(
            "Extract 1" in point and f"marginal costs {direction}" in point
            for point in criteria
        )
        assert any(
            f"{price} equilibrium price" in point
            and f"{quantity} equilibrium quantity" in point
            for point in criteria
        )
        assert question.mark_scheme[:4] == criteria
    assert directions == {"rise", "fall"}


def test_printed_curves_and_equilibrium_move_in_the_credited_direction(tmp_path):
    syllabus = load_syllabus(
        Path("Resources/economics/ocr/generator/data/syllabus.json")
    )
    seen = set()
    for seed in range(12):
        paper = build_paper(RULES["paper_1"], syllabus, seed)
        question = paper.sections[0].options[0].questions[1]
        direction = question.authoring_context["market_marginal_cost_change"]
        if direction in seen:
            continue
        seen.add(direction)
        drawing = _economics_diagram_pair([question, question])
        lines = [shape for shape in drawing.contents if isinstance(shape, Line)]
        initial, shifted = lines[9:11]
        initial_slope = (initial.y2 - initial.y1) / (initial.x2 - initial.x1)
        shifted_slope = (shifted.y2 - shifted.y1) / (shifted.x2 - shifted.x1)
        assert shifted_slope == pytest.approx(initial_slope)
        assert lines[6].x1 < shifted.x1 < shifted.x2 < lines[7].x2
        initial_mid_x = (initial.x1 + initial.x2) / 2
        initial_mid_y = (initial.y1 + initial.y2) / 2
        shifted_mid_y = shifted.y1 + (initial_mid_x - shifted.x1) * shifted_slope
        assert (shifted_mid_y > initial_mid_y) == (direction == "rise")
        equilibrium = lines[11]
        assert (equilibrium.x1 < initial_mid_x) == (direction == "rise")
        assert (equilibrium.y2 > initial_mid_y) == (direction == "rise")
        supply_labels = [
            label
            for label in drawing.contents
            if isinstance(label, String)
            and label.text in {"S", "S1"}
            and label.x > lines[6].x1
        ]
        # The full-width panels are read across the page in height order.
        assert sorted(label.text for label in supply_labels) == ["S", "S1"]
        assert all(label.fontSize >= 7 for label in supply_labels)
        label_bounds = []
        for label in supply_labels:
            ascent, descent = pdfmetrics.getAscentDescent(
                label.fontName, label.fontSize
            )
            width = pdfmetrics.stringWidth(label.text, label.fontName, label.fontSize)
            label_bounds.append(
                pymupdf.Rect(
                    label.x, label.y + descent, label.x + width, label.y + ascent
                )
            )
        assert (label_bounds[0] & label_bounds[1]).is_empty
        pdf_path = tmp_path / f"market-{direction}.pdf"
        render_mark_scheme(paper, pdf_path)
        with pymupdf.open(pdf_path) as pdf:
            texts = [" ".join(page.get_text().split()) for page in pdf]
        assert any(
            "Question 1(b) diagram guidance" in text
            and f"Marginal costs {direction}" in text
            for text in texts
        )
        question_pdf = tmp_path / f"question-{direction}.pdf"
        render_question_paper(paper, question_pdf)
        with pymupdf.open(question_pdf) as pdf:
            texts = [" ".join(page.get_text().split()) for page in pdf]
        assert any(
            "Extract 1" in text and f"marginal costs {direction}" in text
            for text in texts
        )
        question_page = next(
            text for text in texts if "1(b)" in text and "suppliers'" in text
        )
        assert f"marginal costs {direction}" not in question_page
    assert seen == {"rise", "fall"}
