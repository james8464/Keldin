import itertools
from pathlib import Path

import pymupdf as fitz
import pytest
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from Backend.Core.exam_pages import ExamPageProfile, draw_exam_page


def _render(tmp_path: Path, profile: ExamPageProfile) -> fitz.Document:
    path = tmp_path / "page.pdf"
    pdf = canvas.Canvas(str(path), pagesize=A4)
    pdf.setTitle("Exam page geometry")
    draw_exam_page(
        pdf,
        profile,
        width=A4[0],
        height=A4[1],
        font="Helvetica",
        bold_font="Helvetica-Bold",
        page_number=36,
    )
    pdf.save()
    return fitz.open(path)


def _horizontal_lines(page: fitz.Page) -> list[fitz.Rect]:
    return [
        drawing["rect"]
        for drawing in page.get_drawings()
        if drawing["rect"].height <= 1 and drawing["rect"].width > 100
    ]


def test_aqa_cs_print_warning_fits_between_frame_and_safe_margin(tmp_path: Path):
    from types import SimpleNamespace

    from cspapergen.render_pdf import _draw_question_page_header

    path = tmp_path / "aqa-cs-gutter.pdf"
    pdf = canvas.Canvas(str(path), pagesize=A4)
    _draw_question_page_header(
        pdf, 2, SimpleNamespace(delivery_mode="written", paper_code="7517/2")
    )
    pdf.save()
    with fitz.open(path) as document:
        page = document[0]
        gutter = [
            word for word in page.get_text("words") if word[0] > 539 and word[1] < 100
        ]
        assert " ".join(word[4] for word in gutter) == "Do not write outside the box"
        assert all(word[2] <= page.rect.x1 - 5 * mm for word in gutter)
        assert any(
            drawing["rect"].width == pytest.approx(500, abs=0.1)
            and drawing["rect"].height == pytest.approx(713, abs=0.1)
            and drawing["rect"].x0 == pytest.approx(39, abs=0.1)
            and drawing["rect"].x1 == pytest.approx(539, abs=0.1)
            for drawing in page.get_drawings()
        )


@pytest.mark.parametrize("page_number", [2, 3])
def test_edexcel_economics_print_labels_clear_both_margins_and_the_frame(
    tmp_path: Path, page_number: int
):
    from pastpapergen.models import PaperBlueprint
    from pastpapergen.render_pdf import _draw_question_footer, _prepare_answer_page

    path = tmp_path / "edexcel-economics-rail.pdf"
    pdf = canvas.Canvas(str(path), pagesize=A4)
    blueprint = PaperBlueprint.model_construct(paper_code="9EC0/01")
    _prepare_answer_page(pdf, blueprint, page_number)
    pdf.drawString(72, 680, "Question text")
    _draw_question_footer(pdf, blueprint, page_number)
    pdf.save()
    with fitz.open(path) as document:
        page = document[0]
        spans = [
            span
            for block in page.get_text("dict")["blocks"]
            for line in block.get("lines", [])
            for span in line["spans"]
            if span["text"] == "DO NOT WRITE IN THIS AREA"
        ]
        assert len(spans) == 3
        before, after = page.get_text(sort=False).split("Question text")
        assert before.count("DO NOT WRITE IN THIS AREA") == 1
        assert after.count("DO NOT WRITE IN THIS AREA") == 2
        for span in spans:
            start, _, end, _ = span["bbox"]
            assert span["size"] == pytest.approx(12, abs=0.1)
            assert start >= 5 * mm and end <= page.rect.x1 - 5 * mm
            assert (end < 34) if page_number % 2 else (start > 534)


def test_aqa_additional_page_matches_measured_response_grid(tmp_path: Path) -> None:
    from Backend.Core.pdf_validation import _reading_order_score

    document = _render(
        tmp_path,
        ExamPageProfile(
            board="aqa",
            code="7127/1",
            heading="Additional page, if required",
            variant="additional",
        ),
    )
    try:
        page = document[0]
        drawings = page.get_drawings()
        grid = next(
            drawing["rect"]
            for drawing in drawings
            if drawing["rect"].width == pytest.approx(478.5, abs=2)
            and drawing["rect"].height > 500
        )
        assert tuple(grid) == pytest.approx((50, 66.5, 528.5, 748.6), abs=2)

        lines = sorted(_horizontal_lines(page), key=lambda rect: rect.y0)
        ruled = [line for line in lines if 95 < line.y0 < 749]
        gaps = [right.y0 - left.y0 for left, right in itertools.pairwise(ruled)]
        assert len(ruled) >= 25
        assert 24.5 <= sorted(gaps)[len(gaps) // 2] <= 26.5

        text = page.get_text()
        from Backend.Core import pdf

        with pdf.open(stream=document.tobytes()) as generated:
            assert _reading_order_score(generated[page.number]) == 1
        assert "Question\nnumber" in text
        assert "Write the question numbers in the left-hand margin" in text
        warning = [
            word for word in page.get_text("words") if word[0] > 535 and word[1] < 100
        ]
        assert " ".join(word[4] for word in warning) == "Do not write outside the box"
        assert all(word[2] <= page.rect.x1 - 5 * mm for word in warning)
        assert "7127/1 • 36 • UNOFFICIAL PRACTICE" in text
        assert "Independent practice material" not in text
    finally:
        document.close()


# Catch inherited grey strokes and small type on the shared answer shell.
def test_aqa_answer_grid_prints_black_with_full_size_header(tmp_path: Path) -> None:
    document = _render(
        tmp_path,
        ExamPageProfile("aqa", "7127/2", "Additional page, if required", "additional"),
    )
    try:
        page = document[0]
        rules = [
            d for d in page.get_drawings() if d["rect"].width > 400 and d["type"] == "s"
        ]
        assert rules and all(d["color"] == (0, 0, 0) for d in rules)
        spans = [
            s
            for b in page.get_text("dict")["blocks"]
            for line in b.get("lines", [])
            for s in line["spans"]
        ]
        heading = next(s for s in spans if s["text"].startswith("Additional page"))
        instruction = next(
            s for s in spans if s["text"].startswith("Write the question")
        )
        assert heading["size"] == pytest.approx(10.56, abs=0.1)
        assert instruction["size"] == pytest.approx(10.56, abs=0.1)
        assert heading["origin"][1] == pytest.approx(80.76, abs=0.2)
        assert instruction["origin"][1] == pytest.approx(92.88, abs=0.2)
        assert instruction["font"].endswith("Bold")
    finally:
        document.close()


# A legal note must not shorten the diagonal or move the central warning.
@pytest.mark.parametrize(
    "module_name", ["aqaaccountgen.render_pdf", "aqabizgen.render_pdf"]
)
def test_aqa_final_blank_uses_page_coordinates_not_remaining_flow_height(
    tmp_path: Path, module_name: str
) -> None:
    import importlib

    from reportlab.platypus import SimpleDocTemplate

    renderer = importlib.import_module(module_name)
    path = tmp_path / "final-blank.pdf"
    SimpleDocTemplate(str(path), pagesize=A4).build(
        renderer._no_questions_page(include_legal_notice=True)
    )
    with fitz.open(path) as document:
        page = document[0]
        warning = page.search_for("DO NOT WRITE ON THIS PAGE")[0]
        assert 390 < warning.y0 < 410
        diagonal = [
            d["rect"]
            for d in page.get_drawings()
            if 420 < d["rect"].width < 430 and d["rect"].height > 600
        ]
        assert len(diagonal) == 1
        assert tuple(diagonal[0]) == pytest.approx((114, 54, 538.6, 662.1), abs=3)
        assert "Independent practice material" in page.get_text()
        mask = next(
            d
            for d in page.get_drawings()
            if d.get("fill") == (1, 1, 1) and 31 < d["rect"].height < 33
        )
        frame = next(
            d["rect"]
            for d in page.get_drawings()
            if 498 < d["rect"].width < 500 and d["rect"].height > 700
        )
        centre = (frame.x0 + frame.x1) / 2
        for line in ("DO NOT WRITE ON THIS PAGE", "ANSWER IN THE SPACES PROVIDED"):
            text = page.search_for(line)[0]
            assert mask["rect"].contains(text)
            assert (text.x0 + text.x1) / 2 == pytest.approx(centre, abs=0.5)
        heading = page.search_for("There are no questions printed on this page")[0]
        assert (heading.x0 + heading.x1) / 2 == pytest.approx(centre, abs=0.5)
        assert (mask["rect"].x0 + mask["rect"].x1) / 2 == pytest.approx(centre, abs=0.5)


@pytest.mark.parametrize(
    ("module_name", "paper_code"),
    [("aqaaccountgen.render_pdf", "7127/2"), ("aqabizgen.render_pdf", "7132/2")],
)
def test_aqa_answer_frame_warning_stays_inside_print_margin(
    tmp_path: Path, module_name: str, paper_code: str
) -> None:
    from importlib import import_module
    from types import SimpleNamespace

    path = tmp_path / "question-chrome.pdf"
    pdf = canvas.Canvas(str(path), pagesize=A4)
    import_module(module_name)._chrome(
        pdf, SimpleNamespace(page=2), paper_code, "Question paper"
    )
    pdf.save()

    with fitz.open(path) as document:
        page = document[0]
        warning = [
            word
            for word in page.get_text("words")
            if word[0] > 538.6 and word[1] < 32 * mm
        ]
        assert " ".join(word[4] for word in warning) == "Do not write outside the box"
        assert len({word[1] for word in warning}) == 3
        assert min(page.rect.x1 - word[2] for word in warning) >= 5 * mm
        assert any(
            tuple(draw["rect"]) == pytest.approx((39.7, 54, 538.6, 765.8), abs=0.2)
            for draw in page.get_drawings()
        )


def test_accounting_first_mcq_page_explains_selection_and_correction_before_questions(
    tmp_path,
):
    from aqaaccountgen.configs import RULES
    from aqaaccountgen.generator import build_paper
    from aqaaccountgen.render_pdf import render_question_paper
    from aqaaccountgen.syllabus import load_syllabus

    syllabus = load_syllabus(
        Path("Resources/accounting/aqa/generator/data/syllabus.json")
    )
    paper = build_paper(RULES["paper_1"], syllabus, 42)
    path = tmp_path / "accounting.pdf"
    render_question_paper(paper, path)
    with fitz.open(path) as document:
        page = document[1]
        assert "one answer" in page.get_text()
        assert "cross out" in page.get_text()
        assert "ring" in page.get_text()
        panel = next(
            d
            for d in page.get_drawings()
            if d["rect"].width > 450 and 156 < d["rect"].height < 158
        )
        assert panel["width"] == pytest.approx(0.35)
        text = page.get_text()
        assert text.index("CORRECT METHOD") < text.index("To change your answer")
        corners = [item for item in panel["items"] if item[0] == "c"]
        assert len(corners) == 4
        # Source radius is 26.125pt, not a square or token-size corner.
        assert abs(corners[0][-1].x - corners[0][1].x) == pytest.approx(26.125, abs=0.2)
        prompt = paper.sections[0].options[0].questions[0].prompt
        assert 295 < page.search_for(prompt)[0].y0 < 330
        # The four ratios in question two must fit below the guide on page two.
        rules = [
            d["rect"]
            for d in page.get_drawings()
            if 500 < d["rect"].y0 < 750
            and d["rect"].height < 1
            and 45 < d["rect"].width < 120
        ]
        assert len(rules) == 4
        assert "÷" not in page.get_text()
        assert page.search_for("Current assets")[0].y1 < rules[0].y0
        assert page.search_for("current liabilities")[0].y0 > rules[0].y0
        lines = [
            d["rect"]
            for d in document[23].get_drawings()
            if 415 < d["rect"].width < 422 and d["rect"].height < 1
        ]
        assert len(lines) == 27
        assert all(114 < line.x0 < 116 for line in lines)
        assert [line.y0 for line in lines] == pytest.approx(
            [79.5 + 25.5 * index for index in range(27)], abs=0.25
        )
        assert len(document) == 36


def test_aqa_legal_notice_page_reserves_the_measured_lower_region(
    tmp_path: Path,
) -> None:
    document = _render(
        tmp_path,
        ExamPageProfile(
            board="aqa",
            code="7127/1",
            heading="Additional page, if required",
            variant="additional",
            legal_notice=True,
        ),
    )
    try:
        page = document[0]
        grid = next(
            drawing["rect"]
            for drawing in page.get_drawings()
            if drawing["rect"].width == pytest.approx(478.5, abs=2)
            and drawing["rect"].height > 400
        )
        assert grid.y1 == pytest.approx(556.3, abs=2)
        assert "Independent practice material" in page.get_text()
    finally:
        document.close()


def test_aqa_continuation_page_matches_open_rule_geometry(tmp_path: Path) -> None:
    document = _render(
        tmp_path,
        ExamPageProfile(
            board="aqa",
            code="7132/1",
            heading="",
            variant="continuation",
        ),
    )
    try:
        lines = sorted(_horizontal_lines(document[0]), key=lambda rect: rect.y0)
        ruled = [line for line in lines if 70 < line.y0 < 760]
        assert len(ruled) == 27
        assert ruled[0].x0 == pytest.approx(91.2, abs=1)
        assert ruled[0].x1 == pytest.approx(533.0, abs=1)
        assert ruled[0].y0 == pytest.approx(79.5, abs=1)
        assert ruled[-1].y0 == pytest.approx(749.2, abs=1)
    finally:
        document.close()


def test_aqa_additional_page_visually_clears_existing_family_chrome(
    tmp_path: Path,
) -> None:
    path = tmp_path / "cleared-page.pdf"
    pdf = canvas.Canvas(str(path), pagesize=A4)
    pdf.setStrokeColorRGB(1, 0, 0)
    pdf.setLineWidth(4)
    pdf.rect(40, 42, A4[0] - 80, A4[1] - 84, stroke=1, fill=0)
    draw_exam_page(
        pdf,
        ExamPageProfile(
            board="aqa",
            code="7132/1",
            heading="Additional page, if required",
            variant="additional",
        ),
        width=A4[0],
        height=A4[1],
        font="Helvetica",
        bold_font="Helvetica-Bold",
        page_number=29,
    )
    pdf.save()

    document = fitz.open(path)
    try:
        page = document[0]
        pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
        # The old left rail is under the white clearing layer. A tolerance is
        # used because the rasteriser anti-aliases the edge of the old stroke.
        red, green, blue = pixmap.pixel(80, 600)
        assert red > 245 and green > 245 and blue > 245
        red, green, blue = pixmap.pixel(400, 84)
        assert red > 245 and green > 245 and blue > 245
    finally:
        document.close()


def test_aqa_blank_page_has_no_response_grid(tmp_path: Path) -> None:
    document = _render(
        tmp_path,
        ExamPageProfile(
            board="aqa",
            code="7132/2",
            heading="There are no questions printed on this page",
            variant="blank",
        ),
    )
    try:
        page = document[0]
        assert "There are no questions printed on this page" in page.get_text()
        assert not [
            drawing
            for drawing in page.get_drawings()
            if drawing["type"] != "f"
            and drawing["rect"].width > 450
            and drawing["rect"].height > 500
        ]
    finally:
        document.close()


def test_aqa_do_not_write_blank_matches_measured_diagonal_shell(
    tmp_path: Path,
) -> None:
    document = _render(
        tmp_path,
        ExamPageProfile(
            board="aqa",
            code="7136/3",
            heading="There are no questions printed on this page",
            variant="blank",
            legal_notice=True,
            do_not_write=True,
        ),
    )
    try:
        page = document[0]
        text = page.get_text()
        assert "DO NOT WRITE ON THIS PAGE" in text
        assert "Independent practice material" in text
        diagonal = next(
            drawing["rect"]
            for drawing in page.get_drawings()
            if 420 < drawing["rect"].width < 430 and 600 < drawing["rect"].height < 620
        )
        assert tuple(diagonal) == pytest.approx((114, 54, 538.6, 662.1), abs=3)
        footer = next(
            fitz.Rect(span["bbox"])
            for block in page.get_text("dict")["blocks"]
            for line in block.get("lines", [])
            for span in line.get("spans", [])
            if "UNOFFICIAL PRACTICE" in span.get("text", "")
        )
        barcode_bars = [
            drawing["rect"]
            for drawing in page.get_drawings()
            if drawing.get("fill") == (0.0, 0.0, 0.0) and drawing["rect"].height > 20
        ]
        assert not any(footer.intersects(bar) for bar in barcode_bars)
    finally:
        document.close()


def test_ocr_additional_page_matches_open_dotted_rule_geometry(
    tmp_path: Path,
) -> None:
    document = _render(
        tmp_path,
        ExamPageProfile(
            board="ocr",
            code="H446/01",
            heading="EXTRA ANSWER SPACE",
            variant="additional",
            legal_notice=True,
        ),
    )
    try:
        page = document[0]
        drawings = page.get_drawings()
        rules = [
            span
            for block in page.get_text("dict")["blocks"]
            for line in block.get("lines", [])
            for span in line.get("spans", [])
            if span.get("text", "").strip().startswith("...")
        ]
        assert len(rules) == 20
        assert len(rules[0]["text"].strip()) == 162
        assert rules[0]["size"] == pytest.approx(11, abs=0.1)
        assert rules[0]["bbox"][0] == pytest.approx(49.6, abs=1)
        assert rules[0]["bbox"][2] == pytest.approx(545.0, abs=1)
        assert rules[0]["bbox"][1] == pytest.approx(126.8, abs=1)
        assert rules[-1]["bbox"][1] == pytest.approx(620.8, abs=1)
        guide = next(
            drawing["rect"]
            for drawing in drawings
            if drawing["rect"].width <= 1 and drawing["rect"].height > 490
        )
        assert tuple(guide) == pytest.approx((106.3, 137.1, 106.3, 632.1), abs=1)

        text = page.get_text()
        assert "EXTRA ANSWER SPACE" in text
        assert "write the question numbers clearly in the margin" in text.replace(
            "\n", " "
        )
        assert "Independent practice material" in text
    finally:
        document.close()


@pytest.mark.parametrize(
    ("legal_notice", "expected_lines", "expected_last_y"),
    [(False, 27, 761.7), (True, 22, 631.7)],
)
def test_ocr_continuation_page_uses_full_open_rule_field(
    tmp_path: Path,
    legal_notice: bool,
    expected_lines: int,
    expected_last_y: float,
) -> None:
    document = _render(
        tmp_path,
        ExamPageProfile(
            board="ocr",
            code="H446/02",
            heading="",
            variant="continuation",
            legal_notice=legal_notice,
        ),
    )
    try:
        page = document[0]
        rules = [
            span
            for block in page.get_text("dict")["blocks"]
            for line in block.get("lines", [])
            for span in line.get("spans", [])
            if span.get("text", "").strip().startswith("...")
        ]
        assert len(rules) == expected_lines
        assert len(rules[0]["text"]) == 155
        assert rules[0]["size"] == pytest.approx(11, abs=0.1)
        assert rules[0]["bbox"][0] == pytest.approx(72.3, abs=1)
        assert rules[0]["bbox"][2] == pytest.approx(544.8, abs=1)
        assert rules[0]["bbox"][1] == pytest.approx(80.8, abs=1)
        assert rules[-1]["bbox"][1] == pytest.approx(expected_last_y - 4.9, abs=1)
        assert not [
            drawing
            for drawing in page.get_drawings()
            if drawing["rect"].width <= 1 and drawing["rect"].height > 490
        ]
        assert "write the question numbers clearly" not in page.get_text()
    finally:
        document.close()


def test_ocr_blank_page_has_only_declared_messages_and_no_answer_table(
    tmp_path: Path,
) -> None:
    document = _render(
        tmp_path,
        ExamPageProfile(
            board="ocr",
            code="H460/02",
            heading="BLANK PAGE",
            variant="blank",
            do_not_write=True,
        ),
    )
    try:
        page = document[0]
        text = page.get_text()
        assert "BLANK PAGE" in text
        assert "PLEASE DO NOT WRITE ON THIS PAGE" in text
        visible_sizes = {
            span["text"].strip(): span["size"]
            for block in page.get_text("dict")["blocks"]
            for line in block.get("lines", [])
            for span in line.get("spans", [])
        }
        assert visible_sizes["BLANK PAGE"] == pytest.approx(11, abs=0.1)
        assert visible_sizes["PLEASE DO NOT WRITE ON THIS PAGE"] == pytest.approx(
            11, abs=0.1
        )
        assert page.search_for("BLANK PAGE")[0].y0 == pytest.approx(62, abs=3)
        assert page.search_for("PLEASE DO NOT WRITE ON THIS PAGE")[0].y0 == (
            pytest.approx(416, abs=3)
        )
        assert not [
            drawing
            for drawing in page.get_drawings()
            if drawing["type"] != "f"
            and drawing["rect"].width > 450
            and drawing["rect"].height > 500
        ]
    finally:
        document.close()


@pytest.mark.parametrize("board", ["aqa", "ocr"])
def test_question_footer_follows_top_to_bottom_print_order(tmp_path: Path, board: str):
    from types import SimpleNamespace

    from Backend.Core import pdf as pdf_engine
    from Backend.Core.exam_pages import draw_aqa_answer_footer, draw_ocr_footer
    from Backend.Core.fonts import register_fonts
    from Backend.Core.pdf_validation import _reading_order_score

    register_fonts("AQAArial", "AQAArial-Bold")
    path = tmp_path / f"{board}.pdf"
    target = canvas.Canvas(str(path), pagesize=A4)
    if board == "aqa":
        draw_aqa_answer_footer(target, 3, "7127/1")
    else:
        draw_ocr_footer(target, SimpleNamespace(page=3), "H460/01", "Question paper")
    target.save()
    with pdf_engine.open(path) as document:
        page = document[0]
        assert "Turn over" in page.get_text()
        assert _reading_order_score(page) == 1
