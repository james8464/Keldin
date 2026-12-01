import pytest
from cspapergen.cli import generate_package
from cspapergen.generator import (
    build_paper1_blueprint,
    build_paper2_blueprint,
    build_topic_question_bank,
)
from cspapergen.render_pdf import (
    FONT,
    _logic_gate_names,
    render_mark_scheme,
    render_question_paper,
)
from cspapergen.syllabus import load_syllabus

from Backend.Core.generation_date import GENERATION_DATE_ENV
from Backend.Core.pdf_text import extract_pdf_text
from Backend.Core.pdf_validation import extract_pdf_evidence


def test_question_paper_contains_aqa_style_cover_and_rail(tmp_path):
    paths = generate_package(output_dir=tmp_path, seed=3, dry_run=True)
    data = extract_pdf_text(paths["question_paper"])

    assert "A-level" in data
    assert "COMPUTER SCIENCE" in data
    assert "Paper 2" in data
    assert "Do not write" in data
    assert "outside the" in data
    assert "cs-paper-2-source-booklet" not in data


def test_mark_scheme_contains_aqa_style_table_headings(tmp_path):
    paths = generate_package(output_dir=tmp_path, seed=3, dry_run=True)
    data = extract_pdf_text(paths["mark_scheme"])

    assert "Mark scheme" in data
    assert "Qu" in data
    assert "Pt" in data
    assert "Marking guidance" in data
    assert "Total" in data
    assert "marks" in data


def test_paper1_cover_rules_meet_the_print_minimum(tmp_path):
    paper, _ = build_paper1_blueprint(load_syllabus(), seed=270248)
    output = tmp_path / "paper1.pdf"
    render_question_paper(paper, output)

    width = extract_pdf_evidence(output)["pages"][0]["minimum_rule_width"]
    assert width is not None
    assert width >= 0.35


def test_paper1_prints_the_rehash_rule_and_credits_its_full_table_case(tmp_path):
    paper, _ = build_paper1_blueprint(load_syllabus(), seed=270248)
    question = paper.questions[0]
    assert question.total_marks == 11
    assert [part.marks for part in question.parts[:3]] == [1, 4, 1]
    subject = tmp_path / "paper.pdf"
    scheme = tmp_path / "scheme.pdf"
    render_question_paper(paper, subject)
    render_mark_scheme(paper, scheme)

    subject_text = " ".join(extract_pdf_text(subject).split())
    scheme_text = " ".join(extract_pdf_text(scheme).split())
    assert (
        "trying the next slot, wrapping to the first slot after the last"
        in subject_text
    )
    assert "all slots are occupied" in subject_text
    assert "Use the hash of the key as the starting index" in scheme_text
    assert "Report that the table is full if every slot has been checked" in scheme_text
    assert (
        "More occupied slots can mean more probes before reaching the key"
        in scheme_text
    )


@pytest.mark.parametrize(
    "month,series", [("06", "June"), ("11", "November"), ("09", "September")]
)
def test_mark_scheme_uses_reference_header_and_table_insets(
    tmp_path, monkeypatch, month, series
):
    import pymupdf as fitz
    from reportlab.pdfbase import pdfmetrics

    monkeypatch.setenv(GENERATION_DATE_ENV, f"2026-{month}-02")
    blueprint = build_paper2_blueprint(load_syllabus(), seed=42)
    output = tmp_path / "scheme.pdf"
    render_mark_scheme(blueprint, output)

    with fitz.open(output) as document:
        page = document[5]
        full_header = f"MARK SCHEME – A-LEVEL COMPUTER SCIENCE – {blueprint.paper_code} – {series.upper()} 2026"
        matches = page.search_for(full_header)
        assert len(matches) == 1
        header = matches[0]
        guidance = page.search_for("Marking guidance")[0]
        question = page.search_for("01")[0]
        assert header.x0 == pytest.approx(
            556 - pdfmetrics.stringWidth(full_header, FONT, 11), abs=0.3
        )
        assert header.x1 == pytest.approx(556, abs=0.3)
        assert 43 <= header.x0 < header.x1 <= page.rect.width - 36
        if month == "06":
            assert 175 <= header.x0 <= 185
        assert 37 <= header.y0 <= 42
        assert 85 <= guidance.y0 <= 102
        assert 43 <= question.x0 <= 53
        assert 110 <= question.y0 <= 130
        assert any(
            drawing["rect"].x0 <= 44 and drawing["rect"].x1 >= 555
            for drawing in page.get_drawings()
        )


def test_mark_scheme_guidance_uses_available_column_width_without_spilling(tmp_path):
    import pymupdf as fitz

    blueprint = build_paper2_blueprint(load_syllabus(), seed=42)
    output = tmp_path / "scheme.pdf"
    render_mark_scheme(blueprint, output)

    with fitz.open(output) as document:
        lines = [
            (line["bbox"], "".join(span["text"] for span in line["spans"]))
            for page in list(document)[5:]
            for block in page.get_text("dict")["blocks"]
            if "lines" in block
            for line in block["lines"]
        ]
    assert any(
        "A. Blank 1 must name application software; blank 2 must name utility software."
        in text
        for _bbox, text in lines
    )
    assert all(bbox[2] <= 511 for bbox, text in lines if text.startswith(("A.", "R.")))


def test_single_part_questions_do_not_render_duplicate_subquestion_number(tmp_path):
    blueprint = build_paper2_blueprint(load_syllabus(), seed=968382730775149540)
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)
    text = _pdf_text(output)

    assert "0 1 . 1" not in text


def test_question_paper_page_two_has_aqa_answer_all_questions_header(tmp_path):
    blueprint = build_paper2_blueprint(load_syllabus(), seed=968382730775149540)
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)
    text = _pdf_text(output)

    assert "Answer all questions." in text


@pytest.mark.parametrize(
    "prompt_end",
    ["when descending left links before visiting nodes.", "including the diagonal."],
)
def test_topic_bank_keeps_short_part_with_its_answer_rules(tmp_path, prompt_end):
    import pymupdf

    bank = build_topic_question_bank(load_syllabus(), topic_id="4.2", seed=270208)
    output = tmp_path / "bank.pdf"
    render_question_paper(bank, output)

    with pymupdf.open(output) as document:
        hits = [
            (page.number, match)
            for page in document
            for match in page.search_for(prompt_end)
        ]
        assert len(hits) == 1
        page_index, prompt = hits[0]
        rules_after_prompt = [
            draw["rect"]
            for draw in document[page_index].get_drawings()
            if abs(draw["rect"].x0 - 118) < 0.1
            and abs(draw["rect"].x1 - 534) < 0.1
            and draw["rect"].height < 0.1
            and draw["rect"].y0 > prompt.y1
        ]
        assert len(rules_after_prompt) == 7


def test_topic_bank_keeps_all_seven_rules_that_fit_below_live_queue_prompt(tmp_path):
    import pymupdf

    bank = build_topic_question_bank(load_syllabus(), topic_id="4.2", seed=270218)
    first = bank.questions[0]
    first.parts[0].prompt = (
        "Describe a safe dequeue operation for a circular queue that uses a fixed-size "
        "array, a front pointer, and a count, ensuring that an empty queue is correctly "
        "identified and handled."
    )
    first.parts[1].prompt = (
        "Explain why a circular queue can utilise a fixed array more efficiently than a "
        "linear queue when storing elements in sequence."
    )
    output = tmp_path / "bank.pdf"
    render_question_paper(bank, output)

    with pymupdf.open(output) as document:
        page = document[1]
        prompt = page.search_for("in sequence.")[0]
        rules = [
            draw["rect"]
            for draw in page.get_drawings()
            if abs(draw["rect"].x0 - 118) < 0.1
            and abs(draw["rect"].x1 - 534) < 0.1
            and draw["rect"].height < 0.1
            and draw["rect"].y0 > prompt.y1
        ]
        assert len(rules) == 7
        totals = [
            draw["rect"]
            for draw in page.get_drawings()
            if abs(draw["rect"].x0 - 547) < 0.1
            and abs(draw["rect"].x1 - 579) < 0.1
            and abs(draw["rect"].height - 42) < 0.1
        ]
        assert len(totals) == 1
        assert totals[0].y1 <= page.rect.height - 76


def test_topic_bank_end_marker_shares_a_question_or_additional_answer_page(tmp_path):
    import pymupdf

    bank = build_topic_question_bank(load_syllabus(), topic_id="4.2", seed=270208)
    output = tmp_path / "bank.pdf"
    render_question_paper(bank, output)

    with pymupdf.open(output) as document:
        pages = [page.get_text() for page in document]
        marker_pages = [page for page in pages if "END OF QUESTIONS" in page]
        assert len(marker_pages) == 1
        assert (
            "Discuss advantages and disadvantages" in marker_pages[0]
            or "Additional page, if required" in marker_pages[0]
        )
        assert sum("Additional page, if required" in page for page in pages) == 3


def test_topic_bank_labels_a_real_answer_continuation(tmp_path):
    import pymupdf

    bank = build_topic_question_bank(load_syllabus(), topic_id="4.2", seed=270218)
    bank.questions[0].parts[1].answer_lines = 30
    output = tmp_path / "bank.pdf"
    render_question_paper(bank, output)

    with pymupdf.open(output) as document:
        continuation = document[2]
        label = continuation.search_for("Question 01.2 continued")
        assert len(label) == 1
        prompts = document[1].search_for("effectively than a linear queue.")
        assert len(prompts) == 1
        rules = [
            draw["rect"]
            for page, start in ((document[1], prompts[0]), (continuation, label[0]))
            for draw in page.get_drawings()
            if abs(draw["rect"].x0 - 118) < 0.1
            and abs(draw["rect"].x1 - 534) < 0.1
            and draw["rect"].height < 0.1
            and draw["rect"].y0 > start.y1
        ]
        assert len(rules) == 30


def test_topic_bank_extra_answer_sheet_prints_its_real_page_number(tmp_path):
    import pymupdf

    bank = build_topic_question_bank(load_syllabus(), topic_id="4.2", seed=270208)
    output = tmp_path / "bank.pdf"
    render_question_paper(bank, output)

    with pymupdf.open(output) as document:
        for page in document[-3:]:
            folio = str(page.number + 1)
            assert f"7517/QB • {folio} • UNOFFICIAL PRACTICE" in page.get_text()
            header = page.get_text(clip=pymupdf.Rect(0, 0, page.rect.width, 44))
            assert header.strip() == folio


def test_logic_renderer_recognises_all_six_aqa_boolean_operations():
    assert _logic_gate_names("A·B + C̅ ⊕ (D ⊼ E) ⊽ F") == [
        "AND",
        "OR",
        "NOT",
        "XOR",
        "NAND",
        "NOR",
    ]


def _pdf_text(path):
    return extract_pdf_text(path)
