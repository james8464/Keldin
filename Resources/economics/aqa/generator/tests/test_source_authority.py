from __future__ import annotations

import random
from copy import deepcopy
from pathlib import Path

import pymupdf as fitz
import pytest
from aqaecongen import generator, render_pdf
from aqaecongen.cli import generate_package
from aqaecongen.configs import RULES
from aqaecongen.investigation import investigation_for
from aqaecongen.syllabus import load_syllabus
from aqaecongen.written_tasks import PROFILES
from reportlab.graphics.shapes import Line, PolyLine, String

from Backend.Core.assessment_package import _extract_items, write_assessment_package
from Backend.Core.independent_solver import IndependentSolver, reconcile_solution
from Backend.Core.layout_conformance import conform_generated_documents
from Backend.Core.layout_master import LayoutConformanceError
from Backend.Core.preview_presentation import preview_presentation

SYLLABUS_PATH = Path(__file__).parents[1] / "data/syllabus.json"
SYLLABUS = load_syllabus(SYLLABUS_PATH)


@pytest.mark.parametrize(
    ("seed", "topic", "affected_outcomes", "marking_evidence"),
    [
        (1, "4.1.4", "equilibrium price and quantity", "both equilibria"),
        (1, "4.1.7", "the distribution of disposable income", "line of equality"),
        (3, "4.1.1", "production possibilities", "both frontiers"),
    ],
)
def test_diagram_task_asks_for_the_outcome_its_scheme_assesses(
    seed, topic, affected_outcomes, marking_evidence
):
    paper = generator.build_paper(RULES["paper_1"], SYLLABUS, seed=seed)
    question = next(
        option.questions[2]
        for option in paper.sections[0].options
        if option.questions[2].topic_id == topic
    )
    assert f"is likely to affect {affected_outcomes}" in question.prompt
    assert question.authoring_context["preserve_prompt"] is True
    assert question.authoring_context["preserve_mark_scheme"] is True
    top_level = next(point for point in question.mark_scheme if "top level" in point)
    assert marking_evidence in top_level
    if topic != "4.1.4":
        assert "equilibria" not in top_level


def test_price_comparison_source_justifies_the_consumer_demand_shift():
    paper = generator.build_paper(RULES["paper_1"], SYLLABUS, seed=0)
    option = next(
        option
        for option in paper.sections[0].options
        if option.questions[2].topic_id == "4.1.2"
    )
    assert "better value than buyers previously believed" in " ".join(option.stimulus)
    assert "favourable new information about value" in option.questions[2].prompt


@pytest.mark.parametrize("paper_id", ["paper_1", "paper_3"])
def test_mark_scheme_paginates_long_item_guidance(tmp_path, paper_id):
    paper = generator.build_paper(RULES[paper_id], SYLLABUS, seed=72)
    question = paper.sections[1].options[0].questions[-1]
    expected = []
    for index, credit in enumerate(question.structured_mark_scheme[:8]):
        for field, label in (("allow", "Allow"), ("do_not_accept", "Do not accept")):
            instruction = (
                f"Evidence marker {index} {label}. "
                "The argument must distinguish the transmission channel and compare "
                "distributional effects with the short-run aggregate outcome. "
                "The final judgement should be supported by evidence from the case."
            )
            setattr(credit, field, [instruction])
            expected.append(f"{label}: {instruction}")
    assert len(expected) == 16
    path = tmp_path / "scheme.pdf"
    with preview_presentation(True):
        render_pdf.render_mark_scheme(paper, path)
    with fitz.open(path) as document:
        text = " ".join(" ".join(page.get_text() for page in document).split())
        page_count = document.page_count
    assert all(instruction in text for instruction in expected)
    paper_number = paper_id[-1]
    package = write_assessment_package(
        paper,
        tmp_path / "assessment.json",
        subject="economics_aqa",
        paper_number=paper_number,
        preview=True,
        provider=None,
        model=None,
    )
    report = conform_generated_documents(
        "economics_aqa",
        paper_number,
        {"mark_scheme": path, "assessment_package": package},
    )["mark_scheme"]
    assert report["actual_page_count"] == page_count
    assert report["rendered_scheme_matches_blueprint"] is True


def test_marker_instructions_on_structured_credit_are_printed(tmp_path):
    paper = generator.build_paper(RULES["paper_1"], SYLLABUS, seed=72)
    question = paper.sections[0].options[0].questions[3]
    credit = question.structured_mark_scheme[0]
    credit.alternatives = ["An evidence-based rival policy."]
    credit.allow = ["Use the output band <Q> & show evidence."]
    credit.do_not_accept = ["An unsupported claim about all consumers."]
    credit.ignore = ["A repeated example without further analysis."]
    credit.depends_on = ["A causal explanation grounded in the extract."]
    path = tmp_path / "scheme.pdf"
    render_pdf.render_mark_scheme(paper, path)
    with fitz.open(path) as document:
        text = " ".join(" ".join(page.get_text() for page in document).split())
    for instruction in (
        "Accept: An evidence-based rival policy.",
        "Allow: Use the output band <Q> & show evidence.",
        "Do not accept: An unsupported claim about all consumers.",
        "Ignore: A repeated example without further analysis.",
        "Depends on: A causal explanation grounded in the extract.",
    ):
        assert instruction in text


def test_income_inequality_investigation_has_two_relevant_comparisons():
    paper = generator.build_paper(RULES["paper_3"], SYLLABUS, seed=1422981550)
    case = next(section.options[0] for section in paper.sections if section.id == "B")
    question = case.questions[0]
    assert question.number == "31"
    assert "disposable-income inequality" in question.prompt
    extract_b = case.stimulus[1]
    credit = "\n".join(question.mark_scheme)
    for indicator in ("Gini coefficient", "poorest fifth"):
        assert indicator in extract_b
        assert indicator in credit
    assert "does not by itself demonstrate causation" in credit
    assert "and state whether it supports the proposition" not in credit
    assert "and state whether it supports the proposition" not in "\n".join(
        case.questions[1].mark_scheme
    )


@pytest.mark.parametrize("seed", [3, 11, 29])
@pytest.mark.parametrize("topic", SYLLABUS.topics, ids=lambda topic: topic.id)
def test_every_investigation_owns_its_printed_comparisons_and_credit(topic, seed):
    rule = RULES["paper_3"]
    section = next(section for section in rule.sections if section.id == "B")
    case, next_number = generator._build_written_option(
        rule,
        generator.resolve_question_rules(section, 1),
        section.id,
        1,
        31,
        topic,
        random.Random(seed),
    )
    case_id = int(case.title.rsplit("(", maxsplit=1)[1][:-1])
    expected = investigation_for(topic.id, case_id)
    assert next_number == 34
    assert len(set(expected.observations)) == 2
    assert expected.source_text in case.stimulus[1]
    assert all(
        point in " ".join(case.questions[0].mark_scheme)
        for point in expected.marking_points
    )
    assert all(
        "activity index changed" not in " ".join(q.mark_scheme)
        for q in case.questions[1:]
    )
    assert [q.marks for q in case.questions] == [10, 15, 25]
    awarded = {
        p.assessment_objective: p.text
        for p in case.questions[0].structured_mark_scheme
        if p.marks
    }
    assert all(observation in awarded["AO2"] for observation in expected.observations)
    assert "Explain the economic mechanism" in awarded["AO3"]
    assert "Reach a supported judgement" in awarded["AO4"]


def test_income_inequality_comparisons_are_printed_in_insert_and_scheme(tmp_path):
    paths = generate_package(
        paper="3", output_dir=tmp_path, syllabus_path=SYLLABUS_PATH, seed=1422981550
    )
    conform_generated_documents("economics_aqa", "3", paths)
    evidence = investigation_for("4.1.7", 4874)
    for role in ("source_booklet", "mark_scheme"):
        with fitz.open(paths[role]) as document:
            text = " ".join(" ".join(page.get_text() for page in document).split())
            assert all(observation in text for observation in evidence.observations)
            assert evidence.limitation in text


@pytest.mark.parametrize("paper", ["1", "2"])
def test_context_mark_scheme_has_no_empty_guidance_continuations(tmp_path, paper):
    paths = generate_package(
        paper=paper, output_dir=tmp_path, syllabus_path=SYLLABUS_PATH, seed=72
    )
    with fitz.open(paths["mark_scheme"]) as document:
        pages = [" ".join(page.get_text().split()) for page in document]
    continuations = [page for page in pages if "Guidance page 2 of 2." in page]
    assert sum("Expected diagram" in page for page in continuations) == 2
    assert all("Expected diagram" in page or "•" in page for page in continuations)
    report = conform_generated_documents("economics_aqa", paper, paths)
    assert report["mark_scheme"]["checked_parts"] == 14


def test_context_mark_scheme_rejects_a_duplicated_page(tmp_path):
    paths = generate_package(
        paper="1", output_dir=tmp_path, syllabus_path=SYLLABUS_PATH, seed=72
    )
    tampered = tmp_path / "tampered.pdf"
    with fitz.open(paths["mark_scheme"]) as document:
        document.delete_page(7)
        document.copy_page(4, to=7)
        document.save(tampered)
    paths["mark_scheme"] = tampered
    with pytest.raises(LayoutConformanceError, match="marking content"):
        conform_generated_documents("economics_aqa", "1", paths)


@pytest.mark.parametrize("paper", ["1", "2"])
def test_expected_diagram_stays_inside_the_answer_column(tmp_path, paper):
    paths = generate_package(
        paper=paper, output_dir=tmp_path, syllabus_path=SYLLABUS_PATH, seed=123
    )
    with fitz.open(paths["mark_scheme"]) as document:
        diagrams = [page for page in document if "Expected diagram" in page.get_text()]
        assert len(diagrams) == 2
        for page in diagrams:
            paths = page.get_drawings()
            vertical_grid = sorted(
                {
                    path["rect"].x0
                    for path in paths
                    if path["width"] == 0.5
                    and path["rect"].width == 0
                    and path["rect"].height > 100
                }
            )
            assert len(vertical_grid) == 4
            answer_right = vertical_grid[-2]
            axes = [
                path["rect"]
                for path in paths
                if path["rect"].height == 0 and 200 < path["rect"].width < 400
            ]
            assert axes
            assert all(axis.x1 < answer_right for axis in axes)


def test_seeded_public_calculation_agrees_with_its_output_contract():
    paper = generator.build_paper(RULES["paper_1"], SYLLABUS, seed=72)
    before = deepcopy(paper.model_dump(mode="json"))
    option = paper.sections[0].options[0]
    question = option.questions[0]
    assert option.chart_values == [88.0, 99.4, 112.3, 113.4, 111.1]
    assert question.authoring_context["calculation_variables"] == {
        "start": 88.0,
        "end": 111.1,
    }
    assert "((111.1 − 88.0) ÷ 88.0) × 100" in question.mark_scheme[0]
    solution = IndependentSolver().solve(question.model_dump(mode="json"), [])
    assert solution.answer_slots == {"percentage_change": "26.3%"}
    assert reconcile_solution(solution, question).passed
    assert "Correct answer: 26.3%." in question.mark_scheme
    exported = _extract_items(before, subject="economics_aqa", paper_number="1")[0]
    assert "Correct answer: 26.3%." in exported["mark_scheme"]
    assert reconcile_solution(solution, exported).passed
    stale = question.model_copy(update={"mark_scheme": ["Correct answer: 26.2%."]})
    assert not reconcile_solution(solution, stale).passed
    assert paper.model_dump(mode="json") == before


@pytest.mark.parametrize(
    ("start", "end", "answer"),
    [
        (80.0, 80.6, "0.8%"),
        (80.0, 79.4, "−0.8%"),
        (100.0, 105.0, "5.0%"),
        (100.0, 100.0, "0.0%"),
    ],
)
def test_calculation_and_indicative_content_share_the_numeric_display(
    start, end, answer
):
    topic = next(topic for topic in SYLLABUS.topics if topic.id == "4.1.3")
    profile = PROFILES[topic.id]
    values = [start, end]
    question = generator._written_question(
        RULES["paper_1"].sections[0].questions[0],
        "1",
        topic,
        "rail freight",
        1234,
        values,
        random.Random(1),
        is_data=True,
        paper_id="paper_1",
        task_profile=profile,
    )
    solution = IndependentSolver().solve(question.model_dump(mode="json"), [])
    assert solution.answer_slots == {"percentage_change": answer}
    assert f"Correct answer: {answer}." in question.mark_scheme
    indicative = generator._paper_three_indicative_content(
        topic,
        "rail freight",
        1234,
        values,
        "demand",
        include_evaluation=False,
    )
    assert f"equivalent to {answer}," in indicative[0]
    assert values == [start, end]


def _on_curve(point, curve):
    x1, y1, x2, y2 = curve.points
    x, y = point
    assert (x - x1) * (y2 - y1) == pytest.approx((y - y1) * (x2 - x1))
    assert min(x1, x2) <= x <= max(x1, x2)
    assert min(y1, y2) <= y <= max(y1, y2)


def test_externality_guides_show_original_and_new_social_optima():
    contract = deepcopy(PROFILES["4.1.8"].diagram_contract)
    before = deepcopy(contract)
    drawing = render_pdf._economic_diagram("4.1.8", "3", contract)
    msb, mpc, original_msc, new_msc = [
        item for item in drawing.contents if isinstance(item, PolyLine)
    ]
    guides = [
        item
        for item in drawing.contents
        if isinstance(item, Line) and item.strokeDashArray == [3, 3]
    ]
    assert len(guides) == 3
    new_social, original_social, market = guides
    assert new_social.x1 < original_social.x1 < market.x1
    for guide, cost in (
        (new_social, new_msc),
        (original_social, original_msc),
        (market, mpc),
    ):
        assert guide.x1 == guide.x2
        assert guide.y1 == 28
        _on_curve((guide.x2, guide.y2), msb)
        _on_curve((guide.x2, guide.y2), cost)
    labels = {item.text: item for item in drawing.contents if isinstance(item, String)}
    assert labels["Qs2"].x + 7 == new_social.x1
    assert labels["Qs1"].x + 7 == original_social.x1
    assert labels["Qm"].x + 7 == market.x1
    assert {"MSB", "MPC", "MSC1", "MSC2", "Qs1", "Qs2", "Qm"} <= labels.keys()
    assert contract == before


def test_generated_expected_diagram_uses_the_bound_source_without_mutation(monkeypatch):
    paper = generator.build_paper(RULES["paper_1"], SYLLABUS, seed=6)
    before = deepcopy(paper.model_dump(mode="json"))
    question = paper.sections[0].options[1].questions[2]
    assert question.topic_id == "4.1.8" and question.kind == "diagram_analysis"
    original = render_pdf._economic_diagram
    captured = []

    def capture(topic_id, number, visual):
        drawing = original(topic_id, number, visual)
        captured.append(drawing)
        return drawing

    monkeypatch.setattr(render_pdf, "_economic_diagram", capture)
    render_pdf._scheme_question_page(question, segment=2, segment_count=2)
    assert len(captured) == 1
    curves = [item for item in captured[0].contents if isinstance(item, PolyLine)]
    guides = [
        item
        for item in captured[0].contents
        if isinstance(item, Line) and item.strokeDashArray == [3, 3]
    ]
    for guide, cost in zip(guides, (curves[3], curves[2], curves[1]), strict=True):
        _on_curve((guide.x2, guide.y2), curves[0])
        _on_curve((guide.x2, guide.y2), cost)
    assert paper.model_dump(mode="json") == before


@pytest.mark.parametrize(
    ("first", "second", "message"),
    [
        ([0, 0, 1, 1], [0, 1, 1, 2], "no unique intersection"),
        ([0, 0, 1, 1], [2, 0, 2, 1], "outside drawn segments"),
    ],
)
def test_intersection_refuses_non_intersecting_segments(first, second, message):
    with pytest.raises(ValueError, match=message):
        render_pdf._line_intersection(first, second)


@pytest.mark.parametrize(
    ("topic_id", "first_curve"),
    [
        ("4.1.1", [86, 129, 168, 120, 248, 96, 316, 59]),
        ("4.1.7", [78, 28, 358, 133]),
        ("4.1.3", [133, 44, 353, 132]),
        ("4.1.6", [133, 44, 353, 132]),
        ("4.2.2", [133, 44, 353, 132]),
        ("4.2.5", [133, 130, 353, 44]),
    ],
)
def test_other_economic_diagram_kinds_keep_their_curve_operations(
    topic_id, first_curve
):
    contract = deepcopy(PROFILES[topic_id].diagram_contract)
    before = deepcopy(contract)
    drawing = render_pdf._economic_diagram(topic_id, "3", contract)
    curves = [item for item in drawing.contents if isinstance(item, PolyLine)]
    assert curves[0].points == first_curve
    assert not any(
        isinstance(item, Line) and item.strokeDashArray == [3, 3]
        for item in drawing.contents
    )
    assert contract == before
