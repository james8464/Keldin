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


@pytest.mark.parametrize("seed", [26080112, 7])
def test_written_functional_traces_have_four_blank_rows_below_the_prompt(
    tmp_path, seed
):
    import pymupdf

    bank = build_topic_question_bank(load_syllabus(), topic_id="4.12", seed=seed)
    output = tmp_path / "traces.pdf"
    render_question_paper(bank, output)
    with pymupdf.open(output) as document:
        assert len(document) == 11
        for question, page_number, heading, rules in (
            (1, 2, "Function call", 15),
            (2, 4, "Argument", 10),
            (4, 7, "Function call", 15),
        ):
            part = bank.questions[question - 1].parts[0]
            page = document[page_number - 1]
            prompt = page.search_for(part.prompt)[-1]
            (header,) = [
                hit for hit in page.search_for("Returned value") if hit.y0 > prompt.y1
            ]
            # Search for the exact first column title, not 'argument' in the stem.
            assert any(abs(hit.y0 - header.y0) < 1 for hit in page.search_for(heading))
            assert prompt.y1 < header.y0
            assert f"[{part.marks} marks]" in page.get_text()

            rectangles = [item["rect"] for item in page.get_drawings()]
            cells = [
                rect
                for rect in rectangles
                if rect.y0 > header.y1 and rect.width > 150 and rect.height >= 30
            ]
            # The table spans the first to last replaced writing rule, 20 pt apart.
            top = max(rect.y0 for rect in rectangles if rect.contains(header))
            assert len(cells) == 8
            assert max(cell.y1 for cell in cells) - top == pytest.approx(
                (rules - 1) * 20, abs=0.1
            )
            assert len({cell.x0 for cell in cells}) == 2
            assert len({cell.y0 for cell in cells}) == 4
            assert all(
                118 <= cell.x0 < cell.x1 <= 534 and cell.y1 < 710 for cell in cells
            )
            assert all(not page.get_text(clip=cell).strip() for cell in cells)


def test_functional_bank_leaves_the_roles_and_recurrence_to_the_student(tmp_path):
    paper = build_topic_question_bank(load_syllabus(), topic_id="4.12", seed=26080112)
    path = tmp_path / "questions.pdf"
    render_question_paper(paper, path)
    text = " ".join(extract_pdf_text(path).split())
    assert "which of map and ways" in text
    assert "ways n = ways (n - 1) + ways (n - 2)" in text
    assert "map applies its function" not in text
    assert "map is the higher-order function" not in text
    assert "ways takes an integer" not in text
    assert "repeated calculations" not in text


def test_function_type_bank_requires_the_result_list_type(tmp_path):
    from cspapergen.ollama_client import (
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    from tests.generator_fixtures import OfflineClient

    paper = build_topic_question_bank(load_syllabus(), topic_id="4.12", seed=26080112)
    question = paper.questions[2]
    part = question.parts[0]
    assert "Boolean" not in question.stem
    assert "deduce" in part.prompt and "[f n]" in part.prompt
    solution, _ = _solve_and_reconcile_part(
        OfflineClient(), part, _part_solver_projection(question, part)
    )
    assert "list of Boolean values" in solution.answer
    path = tmp_path / "scheme.pdf"
    render_mark_scheme(paper, path)
    scheme = " ".join(extract_pdf_text(path).split())
    assert "Accept [Boolean]" in scheme and "Do not credit Boolean alone" in scheme


def test_language_comparison_requires_four_explanations(tmp_path):
    from cspapergen.ollama_client import (
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    from tests.generator_fixtures import OfflineClient

    paper = build_paper2_blueprint(load_syllabus(), seed=26080109)
    question = paper.questions[0]
    part = question.parts[2]
    assert part.assessment_objectives == {"AO1": 4}
    solution, _ = _solve_and_reconcile_part(
        OfflineClient(), part, _part_solver_projection(question, part)
    )
    assert len(solution.steps) == 4
    assert "wrong comparison operator" in solution.steps[-1]
    path = tmp_path / "scheme.pdf"
    render_mark_scheme(paper, path)
    scheme = " ".join(extract_pdf_text(path).split())
    assert "Each must link the contrast to abstraction" in scheme
    assert "logic error can survive translation in both languages" in scheme


def test_question_paper_contains_aqa_style_cover_and_rail(tmp_path):
    paths = generate_package(output_dir=tmp_path, seed=3, dry_run=True)
    data = extract_pdf_text(paths["question_paper"])

    assert "A-level" in data
    assert "COMPUTER SCIENCE" in data
    assert "Paper 2" in data
    assert "Do not write" in data
    assert "outside the" in data
    assert "cs-paper-2-source-booklet" not in data


@pytest.mark.parametrize("seed", [1602249284, 26094809])
def test_paper2_printed_cover_classification_and_blank_page_reading_order(
    tmp_path, seed
):
    import pymupdf

    from Backend.Core.pdf_validation import _reading_order_score

    paper = build_paper2_blueprint(load_syllabus(), seed=seed)
    output = tmp_path / "paper2.pdf"
    render_question_paper(paper, output)
    with pymupdf.open(output) as document:
        for index in (0, 1, 10):
            assert _reading_order_score(document[index]) >= 0.95
        blank = document[10].get_text()
    assert blank.count("Turn over >") == 1
    assert blank.index("Turn over >") < blank.index("UNOFFICIAL PRACTICE")


def test_mark_scheme_contains_aqa_style_table_headings(tmp_path):
    paths = generate_package(output_dir=tmp_path, seed=3, dry_run=True)
    data = extract_pdf_text(paths["mark_scheme"])

    assert "Mark scheme" in data
    assert "Qu" in data
    assert "Pt" in data
    assert "Marking guidance" in data
    assert "Total" in data
    assert "marks" in data


def test_paper1_prints_section_timings_and_one_end_marker(tmp_path):
    import pymupdf

    paper, _ = build_paper1_blueprint(load_syllabus(), seed=270248)
    output = tmp_path / "paper1.pdf"
    render_question_paper(paper, output)
    with pymupdf.open(output) as document:
        body = " ".join(
            " ".join(page.get_text().split()) for page in list(document)[1:]
        )
    for minutes, occurrences in ((40, 1), (20, 2), (70, 1)):
        assert (
            body.count(f"spend about {minutes} minutes on this section") == occurrences
        )
    assert body.count("END OF QUESTIONS") == 1
    for letter in "ABCD":
        section = body.split(f"Section {letter} You are advised", 1)[1]
        section = section.split("Section ", 1)[0]
        assert (
            section.count(
                "Enter your answers in the supplied Electronic Answer Document."
            )
            == 1
        )


def test_paper1_cover_rules_meet_the_print_minimum(tmp_path):
    paper, _ = build_paper1_blueprint(load_syllabus(), seed=270248)
    output = tmp_path / "paper1.pdf"
    render_question_paper(paper, output)

    width = extract_pdf_evidence(output)["pages"][0]["minimum_rule_width"]
    assert width is not None
    assert width >= 0.35


def test_paper1_prints_the_linear_probing_rule_and_credits_its_full_table_case(
    tmp_path,
):
    paper, _ = build_paper1_blueprint(load_syllabus(), seed=2)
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
    assert "uses linear probing" in subject_text
    assert "Explain why insertion of a new key" in subject_text
    assert "Justify why wrapping is necessary" in subject_text
    assert "Skipping the first empty slot would make lookup stop" in scheme_text
    assert (
        "returning to the start in unit steps proves no slot was missed" in scheme_text
    )
    assert "rehashes" not in subject_text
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
        lines = page.get_text(sort=False).splitlines()
        assert lines[0] == full_header
        assert lines.index("Marking guidance") < lines.index("6")
        assert lines[-1] == "6"
        folio = page.search_for("6", clip=fitz.Rect(0, 795, 60, 820))[0]
        assert (folio.x0, folio.y0) == pytest.approx((43, 799.7), abs=0.3)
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


def test_paper1_mark_scheme_keeps_final_reference_solution_before_its_folio(tmp_path):
    import pymupdf as fitz

    blueprint, _ = build_paper1_blueprint(load_syllabus(), seed=270248)
    output = tmp_path / "scheme.pdf"
    render_mark_scheme(blueprint, output)

    with fitz.open(output) as document:
        page = document[-1]
        lines = page.get_text(sort=False).splitlines()
        assert lines[1] == "Question 12: Example Python 3 solution"
        assert lines[-1] == str(page.number + 1)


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
        "A. Award one mark independently for each correctly identified blank. For Blank 1,"
        in text
        for _bbox, text in lines
    )
    assert any(
        "If only one blank is correct, award one mark." in text for _, text in lines
    )
    assert all(bbox[2] <= 511 for bbox, text in lines if text.startswith(("A.", "R.")))


def test_single_part_questions_do_not_render_duplicate_subquestion_number(tmp_path):
    blueprint = build_paper2_blueprint(load_syllabus(), seed=968382730775149540)
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)
    text = _pdf_text(output)

    assert "0 1 . 1" not in text


def test_question_paper_page_two_has_aqa_answer_all_questions_header(tmp_path):
    from pypdf import PdfReader

    blueprint = build_paper2_blueprint(load_syllabus(), seed=968382730775149540)
    output = tmp_path / "paper.pdf"

    render_question_paper(blueprint, output)
    with PdfReader(output) as document:
        text = " ".join(document.pages[1].extract_text().split())

    assert "Do not write outside the box Answer all questions." in text


def test_paper2_continuation_emits_body_before_footer_in_unchanged_insets(tmp_path):
    import pymupdf as fitz

    blueprint = build_paper2_blueprint(load_syllabus(), seed=26080109)
    output = tmp_path / "paper.pdf"
    render_question_paper(blueprint, output)

    with fitz.open(output) as document:
        page = document[2]
        lines = page.get_text(sort=False).splitlines()
        assert lines[0] == "3"
        assert lines.index("Question 1 continued") < lines.index("[2 marks]")
        assert lines.index("[2 marks]") < lines.index("Turn over >")
        assert lines[-3:] == ["Turn over >", "03", "Keldin / 7517/2"]

        footer = page.search_for("Keldin / 7517/2")[0]
        caption = page.search_for("03")[0]
        heading = page.search_for("Question 1 continued")[0]
        assert (footer.x1, footer.y0) == pytest.approx((539, 806.7), abs=0.3)
        assert ((caption.x0 + caption.x1) / 2, caption.y0) == pytest.approx(
            (83, 817.7), abs=0.3
        )
        assert ((heading.x0 + heading.x1) / 2, heading.y0) == pytest.approx(
            (282, 114.9), abs=0.3
        )


def test_paper1_last_question_page_emits_footer_after_end_marker(tmp_path):
    import pymupdf as fitz

    blueprint, _ = build_paper1_blueprint(load_syllabus(), seed=270248)
    output = tmp_path / "paper.pdf"
    render_question_paper(blueprint, output)

    with fitz.open(output) as document:
        page = document[-1]
        assert page.get_text(sort=False).splitlines()[-2:] == [
            "END OF QUESTIONS",
            "Keldin / 7517/1 / Unofficial practice",
        ]
        footer = page.search_for("Keldin / 7517/1 / Unofficial practice")[0]
        assert (footer.x0, footer.y0) == pytest.approx((50.76, 817.8), abs=0.3)


@pytest.mark.parametrize("seed", [26080110, 270208])
def test_written_graph_grids_match_the_requested_rows_and_leave_all_cells_blank(
    tmp_path, seed
):
    import pymupdf

    bank = build_topic_question_bank(load_syllabus(), topic_id="4.2", seed=seed)
    output = tmp_path / "graph.pdf"
    render_question_paper(bank, output)
    with pymupdf.open(output) as document:
        assert len(document) == 11
        question = next(
            q for q in bank.questions if q.style_id == "data_structures_graph"
        )
        for index, page_number, rows in ((0, 6, "ABCD"), (2, 7, "AB")):
            part = question.parts[index]
            assert part.marks == 2
            assert part.response_slots == [f"row-{label}" for label in rows]
            page = document[page_number - 1]
            prompt = page.search_for(part.prompt)[-1]
            cells = [
                draw["rect"]
                for draw in page.get_drawings()
                if draw["rect"].y0 > prompt.y1
                and draw["rect"].width == draw["rect"].height == 22
            ]
            assert len(cells) == (len(rows) + 1) * 5
            assert [page.get_text(clip=cell).strip() for cell in cells] == [
                "",
                *"ABCD",
                *(value for row in rows for value in [row, "", "", "", ""]),
            ]
            rules = [
                draw["rect"]
                for draw in page.get_drawings()
                if draw["rect"].y0 > cells[-1].y1
                and draw["rect"].width == 416
                and draw["rect"].height < 0.1
            ]
            assert len(rules) == 7


@pytest.mark.parametrize("style", ["data_structures_tree", "data_structures_graph"])
def test_topic_bank_keeps_short_part_with_its_answer_rules(tmp_path, style):
    import pymupdf

    bank = build_topic_question_bank(load_syllabus(), topic_id="4.2", seed=270208)
    output = tmp_path / "bank.pdf"
    render_question_paper(bank, output)

    with pymupdf.open(output) as document:
        question = next(q for q in bank.questions if q.style_id == style)
        part = question.parts[2]
        assert part.marks == 2
        # The complete current prompt must fit on one page before its seven rules.
        pages = [
            page.number
            for page in document
            if part.prompt in " ".join(page.get_text().split())
        ]
        assert len(pages) == 1
        page = document[pages[0]]
        prompt = page.search_for(part.prompt)[-1]
        rules_after_prompt = [
            draw["rect"]
            for draw in page.get_drawings()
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


def test_topic_bank_additional_page_reads_end_marker_before_instructions(tmp_path):
    import pymupdf

    bank = build_topic_question_bank(load_syllabus(), topic_id="4.2", seed=26096010)
    output = tmp_path / "bank.pdf"
    render_question_paper(bank, output)

    with pymupdf.open(output) as document:
        text = document[8].get_text(sort=False)
        marker = text.index("END OF QUESTIONS")
        instructions = text.index("Additional page, if required")
        footer = text.index("UNOFFICIAL PRACTICE")
        assert marker < instructions < footer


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


def test_truth_variants_print_gates_and_preserve_every_output(tmp_path):
    import pymupdf

    from Backend.Core.subjects.computer_science import truth_table

    expressions = set()
    for seed in range(60):
        blueprint = build_paper2_blueprint(load_syllabus(), seed=seed)
        question = blueprint.questions[8]
        part = question.parts[0]
        expr = part.prompt.removeprefix(
            "Complete Figure 1 for the Boolean expression "
        ).removesuffix(".")
        if expr in expressions:
            continue
        expressions.add(expr)
        assert question.stimulus is not None
        rows = question.stimulus.rows
        assert all({row[i] for row in rows} == {"0", "1"} for i in range(3))
        full = truth_table(expr, variables=("A", "B", "C"))
        expected = [str(int(full[int("".join(row[:3]), 2)]["result"])) for row in rows]
        assert set(expected) == {"0", "1"}
        assert part.marking.closed_answers == {
            f"row-{i}": [v] for i, v in enumerate(expected, 1)
        }
        assert all(row[3] == "" for row in rows)
        dest = tmp_path / f"paper-{seed}.pdf"
        render_question_paper(blueprint, dest)
        with pymupdf.open(dest) as doc:
            assert len(doc) == 40
            for index in (21, 23):
                page = doc[index]
                assert "Logic circuit" in page.get_text()
                assert (
                    sum(it[0] == "c" for d in page.get_drawings() for it in d["items"])
                    >= 3
                )
            assert expr in " ".join(doc[22].get_text().split())
            assert "BOOKING rows (repeated)" in doc[12].get_text()
            assert "BOOKING rows (repeated)" in doc[15].get_text()
            select_page = doc[14]
            update_page = doc[15]
            assert "Write one SELECT query" in select_page.get_text()
            assert (
                sum(
                    abs(draw["rect"].x0 - 118) < 0.1
                    and abs(draw["rect"].x1 - 534) < 0.1
                    and draw["rect"].height < 0.1
                    for draw in select_page.get_drawings()
                )
                == 16
            )
            booking = update_page.search_for("BOOKING rows (repeated)")[0]
            update = update_page.search_for("Identify both bookings")[0]
            assert booking.y1 < update.y0
            sql_source = blueprint.questions[5].stimulus
            assert sql_source is not None and sql_source.sql_contract is not None
            for row in sql_source.sql_contract.sample_tables[0].rows:
                assert " ".join(str(cell).upper() for cell in row) in " ".join(
                    update_page.get_text().split()
                )
            assert all(
                "Relations and primary keys" in doc[index].get_text()
                for index in (13, 14)
            )
            assert all("Mantissa" in doc[index].get_text() for index in (29, 30, 31))
        if len(expressions) == 5:
            break
    assert len(expressions) == 5


def test_paper2_references_and_scheme_headers_follow_visual_order(tmp_path):
    from Backend.Core import pdf
    from Backend.Core.pdf_validation import _reading_order_score

    paper = build_paper2_blueprint(load_syllabus(), seed=26080109)
    for render in (render_question_paper, render_mark_scheme):
        path = tmp_path / f"{render.__name__}.pdf"
        render(paper, path)
        with pdf.open(path) as document:
            for number, page in enumerate(document, 1):
                assert _reading_order_score(page) >= 0.95, (path.name, number)
