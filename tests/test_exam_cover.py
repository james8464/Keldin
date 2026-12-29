from pathlib import Path

import pymupdf as fitz
import pytest
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate

from Backend.Core.exam_cover import CoverProfile, MarkSchemeCover, QuestionPaperCover
from Backend.Core.fonts import register_fonts
from Backend.Core.pdf_validation import extract_pdf_evidence

FONT = "AQAArial"
FONT_BOLD = "AQAArial-Bold"
register_fonts(FONT, FONT_BOLD)


def _render(tmp_path: Path, board: str) -> fitz.Document:
    path = tmp_path / f"{board}-cover.pdf"
    profile = CoverProfile(
        board=board,
        subject="Accounting" if board == "aqa" else "Economics",
        code="7127/1" if board == "aqa" else "H460/01",
        paper_title=(
            "Paper 1: Financial Accounting" if board == "aqa" else "Microeconomics"
        ),
        duration="2 hours",
        total_marks=80,
    )
    document = SimpleDocTemplate(str(path), pagesize=A4)
    document.build(
        [
            MarkSchemeCover(
                profile,
                font=FONT,
                bold_font=FONT_BOLD,
            )
        ]
    )
    return fitz.open(path)


def _bbox(page: fitz.Page, text: str) -> fitz.Rect:
    return page.search_for(text)[0]


@pytest.mark.parametrize("board", ["aqa", "ocr"])
def test_current_cover_uses_public_brand_without_official_approval_claim(
    tmp_path, board
):
    with _render(tmp_path, board) as document:
        text = document[0].get_text()
        assert "KELDIN" in text
        assert "PRACTICE" in text
        assert "Paper Creator" not in text and "CREATOR" not in text
        assert "unofficial" in text.casefold()


@pytest.mark.parametrize("owned_series", [None, "February 2040"])
def test_aqa_cover_owned_series_is_optional_and_default_keeps_existing_date(
    tmp_path, monkeypatch, owned_series
):
    monkeypatch.setenv("KELDIN_GENERATED_ON", "2035-06-01")
    profile = CoverProfile(
        "aqa",
        "Business",
        "7132/2",
        "Business 2",
        "2 hours",
        100,
        mark_scheme_series=owned_series,
    )
    path = tmp_path / "series-cover.pdf"
    SimpleDocTemplate(str(path), pagesize=A4).build(
        [MarkSchemeCover(profile, font=FONT, bold_font=FONT_BOLD)]
    )
    with fitz.open(path) as document:
        assert (owned_series or "June 2035") in document[0].get_text()


@pytest.mark.parametrize(
    "rows",
    [
        (("A", 1), ("B", 50)),
        (("A", True), ("B", 79)),
        (("A", -1), ("B", 81)),
        (("A", 40), ("A", 40)),
    ],
)
def test_cover_rejects_inconsistent_or_invalid_section_totals(rows):
    with pytest.raises(ValueError, match="Cover section marks"):
        CoverProfile(
            "aqa", "Economics", "7136/3", "Paper 3", "2 hours", 80, mark_rows=rows
        )


def test_aqa_mark_scheme_cover_matches_measured_title_grid(tmp_path: Path) -> None:
    document = _render(tmp_path, "aqa")
    try:
        page = document[0]
        assert _bbox(page, "KELDIN").x0 == pytest.approx(46.8, abs=2)
        assert _bbox(page, "KELDIN").y0 == pytest.approx(86, abs=4)
        assert _bbox(page, "PRACTICE").y1 == pytest.approx(134, abs=4)
        assert _bbox(page, "A-level").x0 == pytest.approx(46.8, abs=2)
        spans = [
            s
            for b in page.get_text("dict")["blocks"]
            for line in b.get("lines", [])
            for s in line["spans"]
        ]
        for text, baseline in (
            ("A-level", 190.28),
            ("Paper 1", 294.56),
            ("Mark scheme", 323.6),
        ):
            span = next(s for s in spans if s["text"].startswith(text))
            assert span["origin"][1] == pytest.approx(baseline, abs=0.2)

        rule = next(
            drawing["rect"]
            for drawing in page.get_drawings()
            if drawing["rect"].width > 500 and drawing["rect"].height <= 1
        )
        assert tuple(rule) == pytest.approx((41.9, 147.6, 552.9, 147.6), abs=2)
        rules = [d for d in page.get_drawings() if d["rect"].width > 500]
        assert any(
            d["rect"].y0 == pytest.approx(305.66, abs=0.2)
            and d["width"] == pytest.approx(3)
            for d in rules
        )
        assert any(
            d["rect"].y0 == pytest.approx(360.44, abs=0.2)
            and d["width"] == pytest.approx(0.48)
            for d in rules
        )

        bars = [
            drawing["rect"]
            for drawing in page.get_drawings()
            if drawing["type"] == "f" and 740 < drawing["rect"].y0 < 790
        ]
        assert bars
        assert min(rect.x0 for rect in bars) == pytest.approx(47.9, abs=2)
        assert max(rect.x1 for rect in bars) == pytest.approx(224.6, abs=8)
    finally:
        document.close()


def test_ocr_mark_scheme_cover_matches_measured_title_grid(tmp_path: Path) -> None:
    document = _render(tmp_path, "ocr")
    try:
        page = document[0]
        assert _bbox(page, "KELDIN").x0 == pytest.approx(59.5, abs=2)
        assert _bbox(page, "KELDIN").y0 == pytest.approx(35, abs=4)
        assert _bbox(page, "PRACTICE").y1 == pytest.approx(82, abs=4)
        assert _bbox(page, "GCE").x0 == pytest.approx(59.5, abs=2)
        assert _bbox(page, "GCE").y0 == pytest.approx(146.7, abs=3)
        assert _bbox(page, "Economics").y0 == pytest.approx(200.1, abs=3)
        assert _bbox(page, "H460/01").y0 == pytest.approx(243.1, abs=3)
        assert _bbox(page, "A Level").y0 == pytest.approx(293.7, abs=3)
        assert _bbox(page, "Mark Scheme for").y0 == pytest.approx(346.9, abs=3)
    finally:
        document.close()


@pytest.mark.parametrize(
    "code,title_y,session_y", [("7136/1", 290.3, 350.54), ("7136/3", 296.33, 356.57)]
)
def test_aqa_economics_scheme_cover_rules_follow_its_compact_title_grid(
    tmp_path, code, title_y, session_y
):
    path = tmp_path / "economics-scheme-cover.pdf"
    profile = CoverProfile("aqa", "Economics", code, "Paper booklet", "2 hours", 80)
    SimpleDocTemplate(str(path), pagesize=A4).build(
        [MarkSchemeCover(profile, font=FONT, bold_font=FONT_BOLD)]
    )
    with fitz.open(path) as document:
        page = document[0]
        rules = [d for d in page.get_drawings() if d["rect"].width > 500]
        assert any(
            d["rect"].y0 == pytest.approx(title_y + 11.1, abs=0.2)
            and d["width"] == pytest.approx(3)
            for d in rules
        )
        assert any(
            d["rect"].y0 == pytest.approx(session_y + 10.62, abs=0.2)
            and d["width"] == pytest.approx(0.48)
            for d in rules
        )


# Frame padding must not displace the identity block or candidate grid.
@pytest.mark.parametrize(
    "candidate_fields,left,title_baseline", [(True, 41.04, 311.2), (False, 48.0, 150.0)]
)
def test_aqa_question_cover_anchors_to_paper_not_story_margins(
    tmp_path, candidate_fields, left, title_baseline
):
    path = tmp_path / "question-cover.pdf"
    profile = CoverProfile(
        "aqa",
        "Economics",
        "7136/1",
        "Paper 1  Markets and market failure",
        "2 hours",
        80,
        candidate_fields=candidate_fields,
    )
    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=72).build(
        [QuestionPaperCover(profile, font=FONT, bold_font=FONT_BOLD)]
    )
    with fitz.open(path) as document:
        spans = [
            s
            for b in document[0].get_text("dict")["blocks"]
            for line in b.get("lines", [])
            for s in line["spans"]
        ]
        title = next(s for s in spans if s["text"] == "A-level")
        assert title["origin"] == pytest.approx((left, title_baseline), abs=1.5)
        bars = [
            d["rect"]
            for d in document[0].get_drawings()
            if d["type"] == "f" and d["rect"].height > 20 and d["rect"].width < 2
        ]
        if candidate_fields:
            assert bars and all(bar.y0 > 775 for bar in bars)
        else:
            assert not bars


def test_aqa_candidate_cover_has_room_to_write_and_a_separate_footer(tmp_path):
    path = tmp_path / "candidate-cover.pdf"
    profile = CoverProfile(
        "aqa",
        "Accounting",
        "7127/1",
        "Paper 1  Financial Accounting",
        "3 hours",
        120,
        materials=("A calculator.",),
        materials_intro="You will need:",
        mark_rows=(("A", 30), ("B", 40), ("C", 50)),
    )
    SimpleDocTemplate(str(path), pagesize=A4).build(
        [QuestionPaperCover(profile, font=FONT, bold_font=FONT_BOLD)]
    )
    with fitz.open(path) as document:
        page = document[0]
        drawings = [d["rect"] for d in page.get_drawings() if d["type"] == "s"]
        number_grids = [
            d
            for d in drawings
            if 135 < d.y0 < 150 and 25 < d.height < 30 and d.width > 100
        ]
        assert [d.width / d.height for d in number_grids] == pytest.approx(
            [5, 4], abs=0.01
        )

        writing_rules = [
            d for d in drawings if 195 < d.y0 < 266 and d.height < 0.1 and d.width > 350
        ]
        assert len(writing_rules) == 3
        signature = _bbox(page, "Candidate signature")
        declaration = _bbox(page, "I declare this is my own work.")
        assert signature.x1 < writing_rules[-1].x0
        assert declaration.y1 > writing_rules[-1].y1 + 10
        assert declaration.x0 == pytest.approx(writing_rules[-1].x0, abs=0.5)

        marks = _bbox(page, "For Examiner's Use")
        assert marks.x0 > 440
        assert _bbox(page, "You will need:").x1 < marks.x0
        assert _bbox(page, "TOTAL").y0 > _bbox(page, "Section").y1
        assert _bbox(page, "The maximum mark for this paper is 120.").x1 < marks.x0
        assert any(
            tuple(rect) == pytest.approx((41.04, 113.5, 545.64, 277.9), abs=0.25)
            for rect in drawings
        )
        footer_rule = next(d for d in drawings if d.y0 > 770 and d.width > 450)
        assert _bbox(page, "TOTAL").y1 < footer_rule.y0
        code = _bbox(page, "7127/1")
        assert code.y0 > footer_rule.y1
        assert _bbox(page, "Unofficial independent practice").x1 < code.x0
    assert extract_pdf_evidence(path, non_printable_margin_mm=5)["pages"][0][
        "safe_print"
    ]


@pytest.mark.parametrize("paper_number", [1, 2])
def test_economics_booklet_cover_has_source_rules_and_readable_footer_code(
    tmp_path, paper_number
):
    path = tmp_path / "booklet-cover.pdf"
    profile = CoverProfile(
        "aqa",
        "Economics",
        f"7136/{paper_number}",
        "Paper booklet",
        "2 hours",
        80,
        candidate_fields=False,
        subject_label="Economics" if paper_number == 1 else "ECONOMICS",
    )
    SimpleDocTemplate(str(path), pagesize=A4).build(
        [QuestionPaperCover(profile, font=FONT, bold_font=FONT_BOLD)]
    )
    with fitz.open(path) as document:
        page = document[0]
        spans = [
            s
            for b in page.get_text("dict")["blocks"]
            for line in b.get("lines", [])
            for s in line["spans"]
        ]
        assert any(s["text"] == profile.subject_label for s in spans)
        code = next(s for s in spans if s["text"] == f"7136/{paper_number}")
        assert code["size"] == pytest.approx(20.04, abs=0.1)
        # Replacement font descenders need 1.2pt more clearance than the source.
        assert code["origin"][1] == pytest.approx(823.2, abs=0.2)
        assert max(s["bbox"][3] for s in spans) <= page.rect.height - 5 * 72 / 25.4
        rules = [
            d["rect"]
            for d in page.get_drawings()
            if d["rect"].width > 490 and d["rect"].height <= 1
        ]
        assert any(r.y0 == pytest.approx(119.52, abs=0.6) for r in rules)
        assert any(r.y0 == pytest.approx(762.35, abs=0.2) for r in rules)


@pytest.mark.parametrize("paper_number", [1, 2])
def test_economics_booklet_cover_uses_external_answers_and_actual_section_choices(
    tmp_path, paper_number
):
    from aqaecongen.configs import RULES
    from aqaecongen.generator import build_paper
    from aqaecongen.render_pdf import render_question_paper
    from aqaecongen.syllabus import load_syllabus

    syllabus = load_syllabus(
        Path("Resources/economics/aqa/generator/data/syllabus.json")
    )
    paper = build_paper(RULES[f"paper_{paper_number}"], syllabus, 123)
    path = tmp_path / "economics-booklet.pdf"
    render_question_paper(paper, path)
    with fitz.open(path) as document:
        text = " ".join(document[0].get_text().split())
        assert "spaces provided" not in text
        assert "Write your answers in the separate answer booklet." in text
        for section in paper.sections:
            assert f"Section {section.id}: {section.instructions}" in text


def test_aqa_cs_on_screen_cover_does_not_reserve_handwritten_identity_area(tmp_path):
    from cspapergen.generator import build_paper1_blueprint
    from cspapergen.render_pdf import _cover_page
    from cspapergen.syllabus import load_syllabus
    from reportlab.pdfgen.canvas import Canvas

    blueprint, _ = build_paper1_blueprint(load_syllabus(), seed=42)
    path = tmp_path / "on-screen-cover.pdf"
    pdf = Canvas(str(path), pagesize=(595.32, 841.92))
    _cover_page(pdf, blueprint)
    pdf.save()
    with fitz.open(path) as document:
        page = document[0]
        assert "Candidate signature" not in page.get_text()
        assert "For Examiner's Use" not in page.get_text()
        assert "Fill in the boxes" not in page.get_text()
        assert page.search_for("A-level")[0].y0 < 140
        assert "Electronic Answer Document" in page.get_text()
        session = page.search_for(blueprint.session)[0]
        time = page.search_for("Time allowed")[0]
        assert time.x0 > session.x1 + 5


@pytest.mark.parametrize(
    ("topic_id", "topic"),
    [
        ("4.2", "Fundamentals of data structures"),
        ("4.10", "Fundamentals of databases"),
        ("4.12", "Fundamentals of functional programming"),
    ],
)
def test_aqa_cs_topic_bank_has_the_same_distinct_topic_on_both_covers(
    tmp_path, topic_id, topic
):
    from cspapergen.generator import build_topic_question_bank
    from cspapergen.render_pdf import render_mark_scheme, render_question_paper
    from cspapergen.syllabus import load_syllabus

    blueprint = build_topic_question_bank(load_syllabus(), topic_id=topic_id, seed=42)
    expected = f"Topic Question Bank: {topic}"
    for role, render in (
        ("questions", render_question_paper),
        ("scheme", render_mark_scheme),
    ):
        path = tmp_path / f"{role}.pdf"
        render(blueprint, path)
        with fitz.open(path) as paper:
            cover = paper[0]
            assert expected in " ".join(cover.get_text().split())
            (title,) = cover.search_for(expected)
            assert title.x1 < cover.rect.width - 40


@pytest.mark.parametrize(
    ("topic_id", "seed", "rules_count", "marker_on_spare_page"),
    [
        ("4.2", 26080110, 108, True),
        ("4.10", 26080111, 109, False),
        # Three trace tables replace 15, 10 and 15 of the original 107 rules.
        ("4.12", 26080112, 67, False),
    ],
)
def test_aqa_cs_bank_end_marker_respects_available_space_after_the_last_answer(
    tmp_path, topic_id, seed, rules_count, marker_on_spare_page
):
    from cspapergen.generator import build_topic_question_bank
    from cspapergen.render_pdf import render_question_paper
    from cspapergen.syllabus import load_syllabus

    blueprint = build_topic_question_bank(load_syllabus(), topic_id=topic_id, seed=seed)
    path = tmp_path / "bank.pdf"
    render_question_paper(blueprint, path)
    with fitz.open(path) as paper:
        rules = []
        markers: list[tuple[int, fitz.Rect]] = []
        spare_pages = []
        for page in paper:
            for drawing in page.get_drawings():
                rect = drawing["rect"]
                if (
                    abs(rect.x0 - 118) < 0.1
                    and abs(rect.x1 - 534) < 0.1
                    and rect.height < 0.1
                ):
                    rules.append((page.number, rect))
            markers.extend(
                (page.number, rect) for rect in page.search_for("END OF QUESTIONS")
            )
            if page.search_for("Additional page, if required"):
                spare_pages.append(page.number)
        assert len(rules) == rules_count
        ((page_no, marker),) = markers
        last_answer_page, last_rule = rules[-1]
        assert page_no == last_answer_page + marker_on_spare_page
        total_boxes = [
            d["rect"]
            for d in paper[last_answer_page].get_drawings()
            if abs(d["rect"].x0 - 547) < 0.1 and abs(d["rect"].height - 42) < 0.1
        ]
        assert total_boxes
        if marker_on_spare_page:
            assert page_no == spare_pages[0]
            (spare_heading,) = paper[page_no].search_for("Additional page, if required")
            assert marker.y1 < spare_heading.y0
        else:
            assert marker.y0 > max(last_rule.y1, max(box.y1 for box in total_boxes))
        assert marker.y1 < 765
        assert spare_pages == [
            last_answer_page + 1,
            last_answer_page + 2,
            last_answer_page + 3,
        ]


def test_ocr_question_cover_uses_ocr_identity_and_materials_grid(tmp_path):
    profile = CoverProfile(
        "ocr",
        "Computer Science",
        "H446/02",
        "Algorithms and programming",
        "2 hours 30 minutes",
        140,
        materials=(
            "You may use a ruler (cm/mm).",
            "You may use an HB pencil.",
            "No calculators are permitted.",
        ),
        instructions=("Answer all questions.",),
    )
    path = tmp_path / "ocr-question-cover.pdf"
    SimpleDocTemplate(str(path), pagesize=A4).build(
        [QuestionPaperCover(profile, font=FONT, bold_font=FONT_BOLD)]
    )
    with fitz.open(path) as document:
        page = document[0]
        assert "Candidate signature" not in page.get_text()
        assert "No calculators are permitted" in page.get_text()
        assert "Algorithms and programming" in page.get_text()
        assert page.search_for("A Level Computer Science")[0].x0 == pytest.approx(
            94.96, abs=1
        )
        name = page.search_for("First name(s)")[0]
        assert 410 < name.y0 < 425
        materials = [
            d["rect"]
            for d in page.get_drawings()
            if 220 < d["rect"].width < 225 and 115 < d["rect"].height < 122
        ]
        assert len(materials) == 1
        bars = [d["rect"] for d in page.get_drawings() if d["type"] == "f"]
        side = [r for r in bars if 20 < r.width < 22 and r.x0 < 30]
        front = [r for r in bars if 24 < r.height < 26 and r.y0 < 300]
        assert len(side) > 20 and len(front) > 20
        assert min(r.y0 for r in side) == pytest.approx(224, abs=1)
        assert max(r.y1 for r in side) == pytest.approx(338, abs=1)
        assert min(r.x0 for r in front) == pytest.approx(378, abs=1)
        assert max(r.x1 for r in front) == pytest.approx(519, abs=1)
        assert page.search_for("Answer all questions.")[0].x0 == pytest.approx(
            109, abs=1
        )


@pytest.mark.parametrize("module_name", ["ocrcsgen.render_pdf", "ocregen.render_pdf"])
def test_ocr_cover_template_does_not_overlay_body_page_furniture(tmp_path, module_name):
    import importlib
    from types import SimpleNamespace

    from reportlab.pdfgen.canvas import Canvas

    renderer = importlib.import_module(module_name)
    path = tmp_path / "chrome.pdf"
    pdf = Canvas(str(path), pagesize=A4)
    cover = SimpleNamespace(page=1)
    renderer._page_header(pdf, cover, "H446/02", "Question paper")
    pdf.drawString(95, 761, "KELDIN")
    renderer._page_footer(pdf, cover, "H446/02", "Question paper")
    pdf.save()
    with fitz.open(path) as document:
        assert document[0].get_text().strip() == "KELDIN"
