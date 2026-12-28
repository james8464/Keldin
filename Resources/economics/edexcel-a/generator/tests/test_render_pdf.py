import re
from decimal import Decimal
from pathlib import Path

import pytest
from pastpapergen.generator import build_paper_blueprint
from pastpapergen.paper_configs import load_builtin_paper_config
from pastpapergen.render_pdf import (
    ANSWER_FRAME_H,
    ANSWER_FRAME_Y,
    ANSWER_LINE_GAP_PT,
    ANSWER_PAGE_START_Y,
    BLANK_AXIS_HEIGHT_PT,
    BLANK_AXIS_WIDTH_PT,
    BODY_FONT_SIZE_PT,
    CROSS_BOX_TOKEN,
    EDEXCEL_CROP_BOX,
    EDEXCEL_MEDIA_BOX,
    RAIL_H,
    RAIL_Y,
    SECTION_A_INSTRUCTION_LINES,
    _apply_edexcel_page_boxes,
    _extra_answer_pages,
    _table_rows,
    render_mark_scheme,
    render_question_paper,
    render_source_booklet,
)
from pastpapergen.syllabus import load_syllabus

from Backend.Core.generation_date import formatted_generation_date
from Backend.Core.pdf_text import extract_pdf_text, pdf_font_names
from tests.generator_fixtures import pdf_page_count, required


def _blueprint_with_section_a_question(config, syllabus, predicate):
    for seed in range(500):
        blueprint = build_paper_blueprint(config, syllabus, seed=seed)
        for question in blueprint.questions:
            if question.section == "A" and predicate(question):
                return blueprint, question
    raise AssertionError("No matching Section A question generated")


def _normalised(text: str) -> str:
    return " ".join(text.split()).lower()


def test_rail_warnings_booklet_cover_and_mark_rows_follow_reading_order(tmp_path):
    from Backend.Core import pdf
    from Backend.Core.pdf_validation import _reading_order_score

    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_1")
    blueprint = build_paper_blueprint(config, syllabus, seed=42)
    paper = tmp_path / "paper.pdf"
    booklet = tmp_path / "booklet.pdf"
    scheme = tmp_path / "scheme.pdf"
    render_question_paper(blueprint, paper)
    render_source_booklet(blueprint, syllabus, booklet)
    render_mark_scheme(blueprint, syllabus, scheme)

    with pdf.open(paper) as document:
        page = document[2]
        warning = "DO NOT WRITE IN THIS AREA"
        parts = page.get_text().split(warning)
        assert len(parts) == 4
        assert "(b)" in parts[1]
        assert not parts[2].strip()
        assert _reading_order_score(page) >= 0.95
    with pdf.open(booklet) as document:
        assert _reading_order_score(document[0]) >= 0.95
    with pdf.open(scheme) as document:
        assert _reading_order_score(document[4]) >= 0.95


def test_render_question_paper_writes_pdf(tmp_path):
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_1")
    blueprint = build_paper_blueprint(config, syllabus, seed=42)
    output = tmp_path / "paper.pdf"
    sibling = tmp_path / "paper.tmp.pdf"
    sibling.write_bytes(b"existing document")

    render_question_paper(blueprint, output)

    assert sibling.read_bytes() == b"existing document"
    assert output.read_bytes().startswith(b"%PDF")


@pytest.mark.parametrize("paper", ["paper_1", "paper_2", "paper_3"])
def test_reference_tab_clears_the_subject_frame_and_materials_match_paper(
    tmp_path, paper
):
    import pymupdf

    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config(paper)
    output = tmp_path / "paper.pdf"
    render_question_paper(build_paper_blueprint(config, syllabus, seed=42), output)
    with pymupdf.open(output) as document:
        page = document[0]
        frames = [drawing["rect"] for drawing in page.get_drawings()]
        tab = next(
            box
            for box in frames
            if abs(box.width - 125) < 0.1 and abs(box.height - 30) < 0.1
        )
        subject = next(
            box for box in frames if box.width > 300 and abs(box.height - 94) < 0.1
        )
        assert subject.y0 - tab.y1 >= 3
        assert ("You must have a calculator." in page.get_text()) == (
            paper == "paper_1"
        )


def test_ppf_prints_figure_label_above_the_named_point(tmp_path):
    import pymupdf

    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_2")
    blueprint = build_paper_blueprint(config, syllabus, seed=123)
    question = next(q for q in blueprint.questions if q.number == "4")
    assert question.stimulus_kind == "production_possibility_frontier"
    assert question.source_reference == "Figure 1"
    output = tmp_path / "paper.pdf"
    render_question_paper(blueprint, output)
    with pymupdf.open(output) as pdf:
        figure_page = next(
            page for page in pdf if page.search_for("interprets point A in Figure 1")
        )
        assert question.source_reference in figure_page.get_text().splitlines()
        caption, stem_reference = figure_page.search_for(question.source_reference)
        assert caption.y1 < stem_reference.y0


def test_concentration_table_prints_the_reference_used_by_the_question(tmp_path):
    import pymupdf

    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_1")
    blueprint = build_paper_blueprint(config, syllabus, seed=141)
    question = next(q for q in blueprint.questions if q.number == "1")
    assert question.stimulus_kind == "concentration_ratio_table"
    assert question.source_reference == "Table 1"
    output = tmp_path / "paper.pdf"
    render_question_paper(blueprint, output)
    with pymupdf.open(output) as pdf:
        table_page = next(
            page
            for page in pdf
            if page.search_for("26.6%") and page.search_for("19.5%")
        )
        captions = table_page.search_for(question.source_reference)
        assert captions
        assert captions[0].y1 < table_page.search_for("26.6%")[0].y0


def test_new_section_a_visual_stimuli_have_renderer_rows():
    assert _table_rows("marginal_utility_table")[0] == [
        "Units consumed",
        "Total utility",
        "Marginal utility",
    ]
    assert _table_rows("opportunity_cost_ppc_table")[0] == [
        "Consumer goods",
        "100",
        "85",
        "60",
        "20",
    ]
    assert _table_rows("income_tax_schedule_table")[0] == [
        "Band",
        "Taxable income",
        "Marginal rate",
    ]


def test_render_question_paper_uses_exam_style_strings(tmp_path):
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_1")
    blueprint = build_paper_blueprint(config, syllabus, seed=42)
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)
    pdf_text = _pdf_text(output)

    assert "Level 3 GCE" in pdf_text
    assert "You do not need any other materials." in pdf_text
    assert "Total Marks" in pdf_text
    assert "Candidate surname" in pdf_text
    assert "Paper" in pdf_text
    assert "reference" in pdf_text
    assert "DO NOT WRITE IN THIS AREA" in pdf_text
    assert "9EC001" in pdf_text


def test_cover_includes_exam_date(tmp_path):
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_1")
    blueprint = build_paper_blueprint(config, syllabus, seed=42)
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)
    first_page = _pdf_text(output).split("\f")[0]

    assert formatted_generation_date() in first_page
    assert "Morning (Time: 2 hours)" in first_page


def test_paper_2_cover_uses_official_afternoon_session(tmp_path):
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_2")
    blueprint = build_paper_blueprint(config, syllabus, seed=42)
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)
    first_page = _pdf_text(output).split("\f")[0]

    assert formatted_generation_date() in first_page
    assert "Afternoon (Time: 2 hours)" in first_page


def test_cover_uses_date_panel_not_mock_examination_label(tmp_path):
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_1")
    blueprint = build_paper_blueprint(config, syllabus, seed=42)
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)
    first_page = _pdf_text(output).split("\f")[0]

    assert "Mock Examination" not in first_page


def test_cover_matches_measured_typographic_hierarchy(tmp_path):
    import pymupdf as fitz

    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    blueprint = build_paper_blueprint(
        load_builtin_paper_config("paper_1"),
        syllabus,
        seed=42,
    )
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)

    with fitz.open(output) as document:
        page = document[0]

        def measured(text: str):
            return next(
                span
                for block in page.get_text("dict")["blocks"]
                for line in block.get("lines", [])
                for span in line.get("spans", [])
                if span.get("text", "").strip() == text
            )

        expected = {
            "Economics A": (24, 228.4),
            "Instructions": (14, 397.5),
            "Information": (14, 553.1),
            "Advice": (14, 633.8),
            "Turn over": (12, 730.0),
        }
        for text, (size, y0) in expected.items():
            span = measured(text)
            assert span["size"] == pytest.approx(size, abs=0.1)
            assert span["bbox"][1] == pytest.approx(y0, abs=2)

        turn_over = measured("Turn over")
        assert turn_over["bbox"][2] == pytest.approx(556.2, abs=2)


def test_even_answer_pages_keep_one_right_rail_with_print_safe_labels(tmp_path):
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_1")
    blueprint = build_paper_blueprint(config, syllabus, seed=42)
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)

    import pymupdf as fitz
    from reportlab.lib.units import mm

    with fitz.open(output) as document:
        page = document[1]
        spans = [
            span
            for block in page.get_text("dict")["blocks"]
            for line in block.get("lines", [])
            for span in line.get("spans", [])
            if "DO NOT WRITE IN THIS AREA" in span.get("text", "")
        ]
        rail = next(
            item["rect"]
            for item in page.get_drawings()
            if item["rect"].x0 == pytest.approx(page.rect.width - 36.8, abs=0.1)
            and item["rect"].width == pytest.approx(21, abs=0.1)
            and item["rect"].height == pytest.approx(RAIL_H, abs=0.1)
        )
        safe_right = page.rect.x1 - 5 * mm

    assert len(spans) == 3
    assert all(span["size"] == pytest.approx(12, abs=0.1) for span in spans)
    assert all(
        rail.x0 <= span["bbox"][0] < span["bbox"][2] <= min(rail.x1, safe_right)
        for span in spans
    )


@pytest.mark.parametrize("paper", ["paper_1", "paper_2", "paper_3"])
def test_identifiers_clear_frame_and_inner_warnings_reverse_on_facing_pages(
    tmp_path, paper
):
    import pymupdf as fitz

    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    blueprint = build_paper_blueprint(
        load_builtin_paper_config(paper), syllabus, seed=42
    )
    output = tmp_path / "paper.pdf"
    render_question_paper(blueprint, output)
    with fitz.open(output) as doc:
        for index, direction in [(1, 1), (2, -1)]:
            page = doc[index]
            bars = [
                item["rect"]
                for item in page.get_drawings()
                if item["fill"]
                and item["rect"].width < 5
                and item["rect"].height > 12
                and item["rect"].y0 > page.rect.height - 70
            ]
            assert len(bars) >= 40
            assert min(bar.y0 for bar in bars) > page.rect.height - ANSWER_FRAME_Y + 2
            assert (bars[0].x0 + bars[-1].x1) / 2 == pytest.approx(
                page.rect.width / 2, abs=1.5
            )
            labels = [
                line
                for block in page.get_text("dict")["blocks"]
                for line in block.get("lines", [])
                if any(
                    "DO NOT WRITE IN THIS AREA" in span["text"]
                    for span in line["spans"]
                )
            ]
            assert len(labels) == 3
            assert all(line["dir"][1] == direction for line in labels)
        if paper == "paper_3":
            body = [
                span
                for block in doc[2].get_text("dict")["blocks"]
                for line in block.get("lines", [])
                for span in line["spans"]
                if len(span["text"]) > 50 and not span["text"].startswith("Source:")
            ]
            assert body and all(
                span["size"] == pytest.approx(12, abs=0.01) and span["bbox"][2] < 482
                for span in body
            )


def test_cover_inner_boxes_stay_inside_outer_panel(tmp_path):
    import pymupdf as fitz

    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_1")
    blueprint = build_paper_blueprint(config, syllabus, seed=42)
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)
    doc = fitz.open(output)
    try:
        first_page_words = doc[0].get_text("words")
        visible_labels = {word[4] for word in first_page_words if 45 <= word[1] <= 430}

        assert {"Candidate", "surname", "Number", "reference"}.issubset(visible_labels)
    finally:
        doc.close()


def test_answer_line_spacing_matches_measured_reference():
    assert pytest.approx(28.2, abs=0.01) == ANSWER_LINE_GAP_PT


def test_question_text_size_matches_reference_body_scale():
    assert BODY_FONT_SIZE_PT == 12


def test_question_paper_uses_closer_reference_font_family(tmp_path):
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_1")
    blueprint = build_paper_blueprint(config, syllabus, seed=42)
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)
    fonts = pdf_font_names(output)
    assert any("Arimo" in font for font in fonts)
    assert "ArialMT" not in fonts


def test_answer_line_style_matches_reference_dot_text_grammar(tmp_path):
    import pymupdf as fitz

    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    blueprint = build_paper_blueprint(
        load_builtin_paper_config("paper_3"),
        syllabus,
        seed=42,
    )
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)

    with fitz.open(output) as document:
        page = document[31]
        rules = [
            span
            for block in page.get_text("dict")["blocks"]
            for line in block.get("lines", [])
            for span in line.get("spans", [])
            if span.get("text", "").startswith("...")
        ]

    assert len(rules) == 26
    assert all(len(rule["text"]) == 276 for rule in rules)
    assert all(rule["size"] == pytest.approx(6, abs=0.1) for rule in rules)
    assert all(rule["color"] == 0x767676 for rule in rules)
    assert rules[0]["bbox"][:3] == pytest.approx((42.5, 61.2, 550.3), abs=1)
    assert rules[-1]["bbox"][1] == pytest.approx(765.6, abs=1)


def test_print_registration_keeps_each_original_a4_content_stream(tmp_path):
    from pypdf import PdfReader
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    output = tmp_path / "registration.pdf"
    pdf = canvas.Canvas(str(output), pagesize=A4, pageCompression=0)
    pdf.setTitle("Print registration")
    for label in ("Front", "Back"):
        pdf.drawString(30, 750, label)
        pdf.line(28.35, 40.125, 556.2, 40.125)
        pdf.showPage()
    pdf.save()

    with PdfReader(output, strict=True) as source:
        artwork = [required(page.get_contents()).get_data() for page in source.pages]

    _apply_edexcel_page_boxes(output)

    with PdfReader(output, strict=True) as printed:
        assert required(printed.metadata).title == "Print registration"
        assert len(printed.pages) == 2
        for page, original in zip(printed.pages, artwork, strict=True):
            assert page.bleedbox == page.mediabox
            assert page.cropbox == page.trimbox == page.artbox
            assert tuple(page.cropbox) == pytest.approx(
                (28.35, 28.340018, 623.62, 870.23007), rel=0, abs=0.000001
            )
            content = required(page.get_contents())
            assert content.get_data().count(original) == 1
            operations = content.operations
            assert [op for _, op in operations[:5]] == [b"q", b"cm", b"re", b"W", b"n"]
            assert tuple(operations[1][0]) == pytest.approx(
                (0.99999, 0, 0, 0.99999, 28.34998, 28.34409), rel=0, abs=0.000001
            )
            assert tuple(operations[2][0]) == pytest.approx(
                (0, 0, *A4), rel=0, abs=0.0001
            )
            assert operations[-1][1] == b"Q"


def test_question_paper_uses_reference_bleed_and_crop_boxes(tmp_path):
    import pymupdf as fitz

    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_1")
    blueprint = build_paper_blueprint(config, syllabus, seed=42)
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)
    doc = fitz.open(output)
    try:
        page = doc[0]
        assert round(page.mediabox.width, 2) == round(EDEXCEL_MEDIA_BOX[2], 2)
        assert round(page.mediabox.height, 2) == round(EDEXCEL_MEDIA_BOX[3], 2)
        assert round(page.cropbox.width, 2) == round(
            EDEXCEL_CROP_BOX[2] - EDEXCEL_CROP_BOX[0], 2
        )
        assert round(page.cropbox.height, 2) == round(
            EDEXCEL_CROP_BOX[3] - EDEXCEL_CROP_BOX[1], 2
        )
    finally:
        doc.close()


def test_answer_frame_geometry_matches_reference_page():
    assert ANSWER_FRAME_Y == 48
    assert ANSWER_FRAME_Y + ANSWER_FRAME_H == 808
    assert pytest.approx(803.3, abs=0.01) == ANSWER_PAGE_START_Y
    assert RAIL_Y == 50
    assert RAIL_H == 760
    assert any(CROSS_BOX_TOKEN in line for line in SECTION_A_INSTRUCTION_LINES)


@pytest.mark.parametrize("paper", ("paper_1", "paper_2", "paper_3"))
def test_rendered_answer_rules_stay_inside_the_writing_frame(tmp_path, paper):
    import pymupdf as fitz

    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    blueprint = build_paper_blueprint(
        load_builtin_paper_config(paper), syllabus, seed=42
    )
    output = tmp_path / "paper.pdf"
    render_question_paper(blueprint, output)

    checked_sides = set()
    with fitz.open(output) as document:
        for page in document:
            rules = [
                span["bbox"]
                for block in page.get_text("dict")["blocks"]
                for line in block.get("lines", [])
                for span in line.get("spans", [])
                if len(span["text"]) > 20 and set(span["text"]) == {"."}
            ]
            if not rules:
                continue
            checked_sides.add(page.number % 2)
            drawings = page.get_drawings()
            (frame,) = (
                item["rect"]
                for item in drawings
                if item["width"]
                and item["rect"].height > 740
                and item["rect"].width > 450
            )
            (rail,) = (
                item["rect"]
                for item in drawings
                if item["fill"]
                and item["rect"].height > 740
                and 15 < item["rect"].width < 30
            )
            assert frame.x1 + 1 <= rail.x0 or rail.x1 + 1 <= frame.x0
            assert all(
                frame.x0 + 3 <= left < right <= frame.x1 - 3
                for left, _, right, _ in rules
            ), f"{paper} page {page.number + 1}: answer rules cross the frame inset"
            registration_bars = [
                item["rect"]
                for item in drawings
                if item["width"] == pytest.approx(2.4, abs=0.1)
                and item["rect"].height < 1
                and item["rect"].width > 10
            ]
            assert len(registration_bars) == 4
            assert all(
                bar.x1 <= frame.x0 - 2 or bar.x0 >= frame.x1 + 2
                for bar in registration_bars
            ), f"{paper} page {page.number + 1}: registration bars cross the frame"
    assert checked_sides == {0, 1}


def test_section_a_instruction_lines_fit_question_frame():
    assert (
        max(
            len(line.replace(CROSS_BOX_TOKEN, "X"))
            for line in SECTION_A_INSTRUCTION_LINES
        )
        <= 78
    )


def test_paper_1_render_uses_question_specific_pages(tmp_path):
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_1")
    blueprint = build_paper_blueprint(config, syllabus, seed=42)
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)

    assert pdf_page_count(output) == 32


def test_paper_1_long_question_4_context_keeps_mcq_on_source_page(tmp_path):
    syllabus = load_syllabus(Path(__file__).parents[1] / "data/syllabus_seed.json")
    config = load_builtin_paper_config("paper_1")
    blueprint = build_paper_blueprint(config, syllabus, seed=26092819)
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)

    assert pdf_page_count(output) == 32
    assert _first_page_containing(output, "possible business objective") == 7
    assert _first_page_containing(output, "Total for Question 4") == 7
    assert _first_page_containing(output, "output index for a firm adding") == 8
    assert _answer_rule_count(output, 7) >= 10
    import pymupdf

    with pymupdf.open(output) as pdf:
        source_page = " ".join(pdf[6].get_text().split())
        question = next(q for q in blueprint.questions if q.number == "4")
        mcq = next(part for part in question.parts if part.command_word == "mcq")
        assert question.source_text in source_page
        assert mcq.prompt in source_page
        assert len(mcq.options) == 4
        for option in mcq.options:
            assert f"{option.label} {option.text}" in source_page
        prompt_spans = [
            span
            for block in pdf[6].get_text("dict")["blocks"]
            for line in block.get("lines", [])
            for span in line.get("spans", [])
            if "possible business objective" in span.get("text", "")
        ]
    assert prompt_spans and all(span["color"] == 0 for span in prompt_spans)


@pytest.mark.parametrize("seed", [26092830, 26092886])
def test_paper_1_tall_question_4_mcq_keeps_adequate_answer_space_and_32_pages(
    tmp_path, seed
):
    syllabus = load_syllabus(Path(__file__).parents[1] / "data/syllabus_seed.json")
    config = load_builtin_paper_config("paper_1")
    blueprint = build_paper_blueprint(config, syllabus, seed=seed)
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)

    assert pdf_page_count(output) == 32
    assert _first_page_containing(output, "Total for Question 4") == 7
    assert _answer_rule_count(output, 7) >= 9


def test_papers_2_and_3_match_current_reference_page_counts(tmp_path):
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    for paper_id in ("paper_2", "paper_3"):
        blueprint = build_paper_blueprint(
            load_builtin_paper_config(paper_id),
            syllabus,
            seed=42,
        )
        output = tmp_path / f"{paper_id}.pdf"

        render_question_paper(blueprint, output)

        assert pdf_page_count(output) == 36


def test_paper_3_ends_with_three_labelled_blank_pages(tmp_path):
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    blueprint = build_paper_blueprint(
        load_builtin_paper_config("paper_3"),
        syllabus,
        seed=42,
    )
    output = tmp_path / "paper-3.pdf"

    render_question_paper(blueprint, output)

    assert all("BLANK PAGE" in page for page in _pdf_text(output).split("\f")[33:36])
    import pymupdf as fitz

    with fitz.open(output) as document:
        blank = document[35]
        assert blank.search_for("BLANK PAGE")[0].y0 == pytest.approx(416.5, abs=1)
        folio = blank.search_for("36")[0]
        assert folio.x0 == pytest.approx(49.3, abs=1)
        assert folio.y0 == pytest.approx(798.4, abs=1)


def test_paper_3_embeds_sources_and_matches_reference_page_sequence(tmp_path):
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    blueprint = build_paper_blueprint(
        load_builtin_paper_config("paper_3"),
        syllabus,
        seed=42,
    )
    output = tmp_path / "paper-3.pdf"

    render_question_paper(blueprint, output)
    pages = _pdf_text(output).split("\f")

    assert "SECTION A" in pages[1]
    assert "Figure 1" in pages[1]
    assert "Extract A" in pages[2]
    assert all(mark in pages[4] for mark in ("(5)", "(8)", "(12)", "(25)"))
    assert "(a)" in pages[5] and "(5)" in pages[5]
    assert "(b)" in pages[6] and "(8)" in pages[6]
    assert "(c)" in pages[8] and "(12)" in pages[8]
    assert "Chosen question number" in pages[11]

    assert "SECTION B" in pages[17]
    assert "Figure 3" in pages[17]
    assert "Extract D" in pages[17]
    assert all(mark in pages[20] for mark in ("(5)", "(8)", "(12)", "(25)"))
    assert "(a)" in pages[21] and "(5)" in pages[21]
    assert "(b)" in pages[22] and "(8)" in pages[22]
    assert "(c)" in pages[24] and "(12)" in pages[24]
    assert "Chosen question number" in pages[27]
    for number, first in ((1, 12), (2, 28)):
        label = f"Question {number}(d) or {number}(e) continued"
        assert all(label in page for page in pages[first : first + 5])
    assert sum("Chosen question number" in page for page in pages) == 2


def test_paper_3_keeps_section_totals_below_the_answer_lines(tmp_path):
    import pymupdf

    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    blueprint = build_paper_blueprint(
        load_builtin_paper_config("paper_3"), syllabus, seed=139
    )
    output = tmp_path / "paper-3.pdf"
    render_question_paper(blueprint, output)

    with pymupdf.open(output) as document:
        assert len(document) == 36
        for index, total in (
            (16, "TOTAL FOR SECTION A = 50 MARKS"),
            (32, "TOTAL FOR SECTION B = 50 MARKS"),
        ):
            page = document[index]
            matches = page.search_for("Total for Question")
            assert len(matches) == 1
            assert len(page.search_for(total)) == 1
            dotted_lines = [
                pymupdf.Rect(span["bbox"])
                for block in page.get_text("dict")["blocks"]
                for line in block.get("lines", [])
                for span in line["spans"]
                if re.fullmatch(r"\.{40,}", span["text"].strip())
            ]
            assert len(dotted_lines) >= 20
            assert max(line.y1 for line in dotted_lines) + 6 <= matches[0].y0
        assert len(document[32].search_for("TOTAL FOR PAPER = 100 MARKS")) == 1


def test_paper_3_prints_each_mark_once_on_summary_and_once_on_answer_page(tmp_path):
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    blueprint = build_paper_blueprint(
        load_builtin_paper_config("paper_3"),
        syllabus,
        seed=42,
    )
    output = tmp_path / "paper-3.pdf"

    render_question_paper(blueprint, output)
    text = _pdf_text(output)

    assert text.count("(5)") == 4
    assert text.count("(8)") == 4
    assert text.count("(12)") == 4
    assert text.count("(25)") == 8


def test_paper_1_section_b_starts_near_reference_page(tmp_path):
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_1")
    blueprint = build_paper_blueprint(config, syllabus, seed=42)
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)

    assert _first_page_containing(output, "SECTION B") == 10


def test_paper_1_25_mark_questions_get_multiple_answer_pages():
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_1")
    blueprint = build_paper_blueprint(config, syllabus, seed=42)
    question_7 = next(
        question for question in blueprint.questions if question.number == "7"
    )

    assert _extra_answer_pages("paper_1", question_7) >= 3


def test_paper_1_section_c_lists_both_choices_before_single_answer_space(tmp_path):
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_1")
    blueprint = build_paper_blueprint(config, syllabus, seed=42)
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)
    text = _pdf_text(output)
    section_c = text.split("SECTION C", 1)[1]

    assert section_c.index("7 ") < section_c.index("OR")
    assert section_c.index("8 ") < section_c.index("Chosen question number")
    assert section_c.count("Chosen question number") == 1
    assert "Write your answer here:" in section_c


def test_paper_1_section_b_intro_matches_reference_wording(tmp_path):
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_1")
    blueprint = build_paper_blueprint(config, syllabus, seed=42)
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)
    pages = _pdf_text(output).split("\f")
    section_b_page = pages[required(_first_page_containing(output, "SECTION B")) - 1]

    assert (
        "Read the following extracts (A to D) before answering Question 6"
        in section_b_page
    )
    assert "Write your answers in the spaces provided." in section_b_page
    assert "You are advised to spend 1 hour on this section." in section_b_page
    assert "Extract A" in section_b_page


def test_paper_1_section_b_embeds_extracts_before_question_page(tmp_path):
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_1")
    blueprint = build_paper_blueprint(config, syllabus, seed=42)
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)
    text = _pdf_text(output)

    assert "Source Booklet (enclosed)" not in text
    assert text.index("SECTION B") < text.index("Extract A") < text.index("Extract D")
    question_6_match = re.search(r"\b6\s+\(a\)", text)
    assert question_6_match
    assert text.index("Extract D") < question_6_match.start()


def test_paper_1_section_b_prompt_page_lists_subquestions_with_marks(tmp_path):
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_1")
    blueprint = build_paper_blueprint(config, syllabus, seed=42)
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)
    section_b_page = next(
        page
        for page in _pdf_text(output).split("\f")
        if re.search(r"\b6\s+\(a\)", page)
    )

    for mark in ["(5)", "(8)", "(12)", "(10)", "(15)"]:
        assert mark in section_b_page


def test_section_a_question_splits_written_answer_before_mcq(tmp_path):
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_1")
    blueprint = build_paper_blueprint(config, syllabus, seed=42)
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)
    text = _pdf_text(output)

    assert text.index("(a)") < text.index("Total for Question 1 = 5 marks")
    assert text.index("(b)") < text.index("Total for Question 1 = 5 marks")


@pytest.mark.parametrize(
    "kind, labels",
    [
        ("cost_revenue_graph", {"MC", "AC", "AR", "MR"}),
        ("consumer_surplus_diagram", {"D", "S", "CS", "PS"}),
    ],
)
def test_section_a_graph_labels_and_shading(tmp_path, monkeypatch, kind, labels):
    import pymupdf as fitz

    from Backend.Core.overlay import graphs

    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_1")
    config.sections[0].stimulus_slots[3] = [kind]
    blueprint, question = _blueprint_with_section_a_question(
        config,
        syllabus,
        lambda candidate: (
            candidate.stimulus_kind == kind
            and candidate.parts[0].command_word != "draw"
        ),
    )

    # The PDF embeds a raster graph, so inspect its legend before saving.
    axes = []
    make_axes = graphs._ax

    def capture_axes():
        axis = make_axes()
        axes.append(axis)
        return axis

    monkeypatch.setattr(graphs, "_ax", capture_axes)
    output = tmp_path / "paper.pdf"
    render_question_paper(blueprint, output)
    with fitz.open(output) as document:
        page = next(
            page
            for page in document
            if f"\n{question.number}\nThe diagram below" in page.get_text()
        )
        assert page.get_images()

    axis = next(
        axis for axis in axes if labels <= set(axis.get_legend_handles_labels()[1])
    )
    assert labels <= {
        text.get_text() for text in required(axis.get_legend()).get_texts()
    }
    if kind == "consumer_surplus_diagram":
        shaded = {
            region.get_label()
            for region in axis.collections
            if region.get_visible()
            and (region.get_alpha() or 0) > 0
            and region.get_paths()
        }
        assert {"CS", "PS"} <= shaded


def test_market_share_chart_uses_reference_style_labels(tmp_path):
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_1")
    blueprint = next(
        build_paper_blueprint(config, syllabus, seed=seed)
        for seed in range(100)
        if any(
            question.section == "A"
            and question.stimulus_kind == "market_share_bar_chart"
            for question in build_paper_blueprint(config, syllabus, seed=seed).questions
        )
    )
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)
    text = _pdf_text(output)

    assert "26.6%" in text
    assert "firm a" in _normalised(text)
    assert "Illustrative" in text


def test_section_a_question_3_not_rotated_or_garbled(tmp_path):
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_1")
    blueprint = build_paper_blueprint(config, syllabus, seed=4)
    output = tmp_path / "paper.pdf"
    render_question_paper(blueprint, output)
    pages = _pdf_text(output).split("\f")
    question_three = next(
        question for question in blueprint.questions if question.number == "3"
    )
    prompt_fragment = question_three.parts[0].prompt[:30]
    page_with_q3_a = next(page for page in pages if prompt_fragment in page)
    page_with_q3_b = next(
        page for page in pages if "Total for Question 3 = 5 marks" in page
    )

    assert prompt_fragment in page_with_q3_a
    assert (
        "(a)" in page_with_q3_a
        or "Calculate" in page_with_q3_a
        or "Which one" in page_with_q3_a
    )
    assert "(b)" in page_with_q3_b
    assert page_with_q3_a.count("DO NOT WRITE IN THIS AREA") <= 6


def test_section_a_draw_question_and_mcq_share_reference_page(tmp_path):
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_1")
    blueprint = build_paper_blueprint(config, syllabus, seed=4)
    output = tmp_path / "paper.pdf"
    draw_question = next(
        question
        for question in blueprint.questions
        if any(part.command_word == "draw" for part in question.parts)
    )

    render_question_paper(blueprint, output)
    pages = _pdf_text(output).split("\f")
    draw_page = next(page for page in pages if "draw a" in page.lower())
    assert "draw a" in draw_page.lower()
    assert "which one of the following" in _normalised(draw_page).lower()
    assert f"Total for Question {draw_question.number} = 5 marks" in draw_page
    assert "TOTAL FOR SECTION A = 25 MARKS" in _pdf_text(output)
    assert (
        "Read the following extracts (A to D) before answering Question 6"
        in _pdf_text(output)
    )
    assert "QUESTION 6 BEGINS ON THE NEXT PAGE" not in _pdf_text(output)


def test_section_a_cost_revenue_draw_axes_have_labels(tmp_path):
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_1")
    blueprint, question = _blueprint_with_section_a_question(
        config,
        syllabus,
        lambda candidate: any(
            "Draw a cost and revenue diagram" in part.prompt for part in candidate.parts
        ),
    )
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)
    prompt_text = _normalised(
        next(
            part.prompt
            for part in question.parts
            if "Draw a cost and revenue diagram" in part.prompt
        )
    )
    draw_page = next(
        page
        for page in _pdf_text(output).split("\f")
        if prompt_text in _normalised(page)
    )

    assert "Costs/revenues" in draw_page
    assert "Output" in draw_page


def test_section_a_blank_draw_axes_match_reference_scale(tmp_path):
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_1")
    blueprint, _question = _blueprint_with_section_a_question(
        config,
        syllabus,
        lambda candidate: any(part.command_word == "draw" for part in candidate.parts),
    )
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)
    axis_lines = _blank_axis_lines(output)

    assert max(axis_lines["horizontal"]) >= BLANK_AXIS_WIDTH_PT - 5
    assert max(axis_lines["vertical"]) >= BLANK_AXIS_HEIGHT_PT - 5


def test_section_a_calculate_question_moves_mcq_to_next_page_when_spacing_is_tight(
    tmp_path,
):
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_1")
    config.sections[0].part_command_words[0] = ["calculate", "mcq"]
    blueprint, question = _blueprint_with_section_a_question(
        config,
        syllabus,
        lambda candidate: (
            len(candidate.parts) > 1
            and candidate.parts[0].command_word == "calculate"
            and candidate.parts[1].command_word == "mcq"
        ),
    )
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)
    pages = _pdf_text(output).split("\f")
    prompt_text = _normalised(question.parts[0].prompt)
    calculate_page = next(page for page in pages if prompt_text in _normalised(page))
    next_page = pages[pages.index(calculate_page) + 1]

    assert "which one of the following" not in calculate_page.lower()
    assert "which one of the following" in next_page.lower()
    assert f"Total for Question {question.number} = 5 marks" in next_page


def test_section_a_calculate_page_fills_remaining_answer_space(tmp_path):
    import pymupdf

    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_1")
    config.sections[0].part_command_words[0] = ["calculate", "mcq"]
    blueprint, question = _blueprint_with_section_a_question(
        config,
        syllabus,
        lambda candidate: (
            len(candidate.parts) > 1
            and candidate.parts[0].command_word == "calculate"
            and candidate.parts[1].command_word == "mcq"
        ),
    )
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)
    pages = _pdf_text(output).split("\f")
    prompt_text = _normalised(question.parts[0].prompt)
    page_number = next(
        index + 1
        for index, page in enumerate(pages)
        if prompt_text in _normalised(page)
    )

    # Check the response area reaches the safe footer with the heading inside
    # the frame. A crossed title can leave room for two extra rules, so line
    # count alone would accept an invalid layout.
    assert _answer_rule_count(output, page_number) >= 10
    with pymupdf.open(output) as document:
        page = document[page_number - 1]
        rules = [
            item[1].y
            for path in page.get_drawings()
            for item in path["items"]
            if item[0] == "l"
            and abs(item[1].y - item[2].y) < 0.1
            and abs(item[1].x - item[2].x) > 350
        ]
        assert max(rules) >= page.rect.height - 128 - 24


def test_paper_two_three_part_page_uses_reference_answer_space(tmp_path) -> None:
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    blueprint = build_paper_blueprint(
        load_builtin_paper_config("paper_2"),
        syllabus,
        seed=26082919,
    )
    calculation = blueprint.questions[0].parts[1]
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)
    pages = _pdf_text(output).split("\f")
    prompt = _normalised(calculation.prompt)
    page_number = next(
        index + 1 for index, page in enumerate(pages) if prompt in _normalised(page)
    )

    assert _answer_rule_count(output, page_number) >= 20


def test_section_a_generic_data_table_uses_economic_labels(tmp_path):
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_1")
    blueprint, _question = _blueprint_with_section_a_question(
        config, syllabus, lambda candidate: candidate.stimulus_kind == "data_table"
    )
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)
    text = _pdf_text(output)

    assert "Value A" not in text
    assert "Value B" not in text
    assert "Quantity demanded index" in text
    assert "Average price index" in text


def test_section_a_context_uses_specific_source_text(tmp_path):
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_1")
    blueprint, _question = _blueprint_with_section_a_question(
        config,
        syllabus,
        lambda candidate: candidate.stimulus_kind == "minimum_wage_context",
    )
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)
    text = _pdf_text(output)

    assert "national minimum wage" in _normalised(text)
    assert "A short item of economic context" not in text


def test_paper_2_three_part_section_a_questions_render_all_parts(tmp_path):
    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    config = load_builtin_paper_config("paper_2")
    blueprint = build_paper_blueprint(config, syllabus, seed=0)
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)
    text = _pdf_text(output)
    three_part_question = next(
        question
        for question in blueprint.questions
        if question.section == "A" and len(question.parts) == 3
    )

    assert f"Total for Question {three_part_question.number} = 5 marks" in text
    assert all(f"({part.label})" in text for part in three_part_question.parts)


def _pdf_text(path: Path) -> str:
    return extract_pdf_text(path)


def _first_page_containing(path: Path, text: str) -> int | None:
    for page_no, page in enumerate(_pdf_text(path).split("\f"), start=1):
        if text in page:
            return page_no
    return None


def _answer_rule_count(path: Path, page_number: int) -> int:
    import pymupdf as fitz

    doc = fitz.open(path)
    try:
        page = doc[page_number - 1]
        count = len(
            [
                span
                for block in page.get_text("dict")["blocks"]
                for line in block.get("lines", [])
                for span in line.get("spans", [])
                if span.get("text", "").startswith("...")
            ]
        )
        for drawing in page.get_drawings():
            for item in drawing["items"]:
                if item[0] != "l":
                    continue
                start, end = item[1], item[2]
                if (
                    abs(start.y - end.y) < 0.5
                    and abs(end.x - start.x) > 250
                    and 100 < start.y < 760
                ):
                    count += 1
        return count
    finally:
        doc.close()


def _blank_axis_lines(path: Path) -> dict[str, list[float]]:
    import pymupdf as fitz

    horizontal: list[float] = []
    vertical: list[float] = []
    doc = fitz.open(path)
    try:
        for page in doc.pages():
            text = page.get_text().casefold()
            if "draw" not in text or "diagram" not in text:
                continue
            for drawing in page.get_drawings():
                for item in drawing["items"]:
                    if item[0] != "l":
                        continue
                    start, end = item[1], item[2]
                    width = abs(end.x - start.x)
                    height = abs(end.y - start.y)
                    if height < 0.5 and width > 250:
                        horizontal.append(width)
                    if width < 0.5 and height > 180:
                        vertical.append(height)
        return {"horizontal": horizontal, "vertical": vertical}
    finally:
        doc.close()


def _dark_pixels(
    path: Path, *, page_index: int, rect: tuple[int, int, int, int]
) -> int:
    import pymupdf as fitz

    doc = fitz.open(path)
    try:
        pixmap = doc[page_index].get_pixmap(
            matrix=fitz.Matrix(3, 3), clip=fitz.Rect(*rect), colorspace=fitz.csGRAY
        )
        return sum(1 for value in pixmap.samples if value < 160)
    finally:
        doc.close()


def test_edexcel_chart_keeps_decimal_ticks_and_labels_above_steep_slopes(tmp_path):
    import pymupdf
    from pastpapergen.render_pdf import _draw_instance_chart
    from reportlab.pdfgen.canvas import Canvas

    from Backend.Core.subjects.economics_contracts import EconomicsSource

    source = EconomicsSource(
        source_id="gini-readings",
        kind="inequality_line_chart",
        values=[Decimal("0.351"), Decimal("0.349")] * 5 + [Decimal("0.351")],
        labels=[str(2010 + i) for i in range(11)],
        y_label="Gini coefficient",
    )
    path = tmp_path / "chart.pdf"
    pdf = Canvas(str(path), pagesize=(600, 400))
    _draw_instance_chart(pdf, 104, 330, source)
    pdf.save()
    with pymupdf.open(path) as output:
        page = output[0]
        words = page.get_text("words")
        ticks = [word[4] for word in words if word[2] <= 100]
        assert ticks == ["0.351", "0.3505", "0.35", "0.3495", "0.349"]
        # The first valley rises 126 pt over 37.6 pt on either side.
        # The entire printed value must clear the line under its bounding box.
        valleys = [word for word in words if word[0] > 100 and word[4] == "0.349"]
        assert len(valleys) == 5
        for word in valleys:
            width = word[2] - word[0]
            assert word[3] < 216 - 126 * (width / 2) / 37.6
