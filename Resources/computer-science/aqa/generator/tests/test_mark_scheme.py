import pytest
from cspapergen.generator import build_paper1_blueprint, build_paper2_blueprint
from cspapergen.render_pdf import render_mark_scheme
from cspapergen.syllabus import load_syllabus
from cspapergen.validation import validate_blueprint

from Backend.Core.generation_date import GENERATION_DATE_ENV
from Backend.Core.open_credit import printed_credit_points
from Backend.Core.pdf_text import extract_pdf_text


def test_every_part_has_specific_marking_guidance():
    blueprint = build_paper2_blueprint(load_syllabus(), seed=99)

    for question in blueprint.questions:
        for part in question.parts:
            assert part.marking.points
            assert part.marking.ao
            assert all(point.strip() for point in part.marking.points)
            assert sum(part.marking.assessment_objectives.values()) == part.marks


def test_validation_rejects_missing_part_mark_scheme():
    blueprint = build_paper2_blueprint(load_syllabus(), seed=99)
    question = blueprint.questions[0]
    broken_part = question.parts[0].model_copy(
        update={"marking": question.parts[0].marking.model_copy(update={"points": []})}
    )
    broken_question = question.model_copy(
        update={"parts": [broken_part, *question.parts[1:]]}
    )
    broken = blueprint.model_copy(
        update={"questions": [broken_question, *blueprint.questions[1:]]}
    )

    try:
        validate_blueprint(broken, load_syllabus())
    except ValueError as error:
        assert "has no marking guidance" in str(error)
    else:
        raise AssertionError("validate_blueprint accepted missing marking guidance")


def test_mark_scheme_cover_uses_generation_date(tmp_path, monkeypatch):
    monkeypatch.setenv(GENERATION_DATE_ENV, "2024-06-18")
    blueprint = build_paper2_blueprint(load_syllabus(), seed=99)
    output = tmp_path / "ms.pdf"

    render_mark_scheme(blueprint, output)

    first_page = extract_pdf_text(output, first_page=1, last_page=1)
    assert "June 2024" in first_page


def test_mark_scheme_cover_uses_shared_measured_title_grid(tmp_path):
    import pymupdf as fitz
    import pytest

    blueprint = build_paper2_blueprint(load_syllabus(), seed=99)
    output = tmp_path / "ms.pdf"

    render_mark_scheme(blueprint, output)

    document = fitz.open(output)
    try:
        page = document[0]
        assert page.search_for("KELDIN")[0].x0 == pytest.approx(46.8, abs=2)
        spans = [
            span
            for block in page.get_text("dict")["blocks"]
            for line in block.get("lines", [])
            for span in line["spans"]
        ]
        for text, baseline in (("A-level", 190.3), ("Mark scheme", 323.6)):
            span = next(span for span in spans if span["text"] == text)
            assert span["origin"][1] == pytest.approx(baseline, abs=0.2)
        rules = [
            drawing for drawing in page.get_drawings() if drawing["rect"].width > 500
        ]
        assert any(
            rule["rect"].y0 == pytest.approx(305.7, abs=0.2) and rule["width"] == 3
            for rule in rules
        )
        assert any(rule["rect"].y0 == pytest.approx(360.4, abs=0.2) for rule in rules)
    finally:
        document.close()


@pytest.mark.parametrize(
    "seed,cycle_point",
    [
        (2, "The control unit sends a memory-read signal"),
        (42, "A write signal causes the value on the data bus to be stored"),
    ],
)
def test_paper_2_mark_scheme_contains_each_question_without_padding(
    tmp_path, seed, cycle_point
):
    import pymupdf as fitz

    blueprint = build_paper2_blueprint(load_syllabus(), seed=seed)
    output = tmp_path / "ms.pdf"

    render_mark_scheme(blueprint, output)

    document = fitz.open(output)
    try:
        text = " ".join(" ".join(page.get_text().split()) for page in document.pages())
        for question in blueprint.questions:
            assert f"{question.number:02d}" in text
        assert "Indicative content continued" not in text
        assert text.count(cycle_point) == 1
        assert text.count("Final answer =") >= 1
    finally:
        document.close()


def test_paper_2_mark_scheme_keeps_reference_like_specific_content_density(
    tmp_path,
):
    import pymupdf as fitz

    blueprint = build_paper2_blueprint(load_syllabus(), seed=26080116)
    output = tmp_path / "ms.pdf"

    render_mark_scheme(blueprint, output)

    document = fitz.open(output)
    try:
        text = " ".join(page.get_text() for page in document.pages()).casefold()
        assert text.count("apply the guidance specifically") == 0
        assert text.count("credit precise technical terminology") <= 1
        assert text.count("do not award the same technical point more than once") <= 1
        for page in list(document.pages())[5:]:
            for block in page.get_text("blocks"):
                if block[4].strip().isdigit():
                    continue
                assert block[1] >= 30
                assert block[3] <= 780
    finally:
        document.close()


def test_paper_1_mark_scheme_has_content_driven_rows_without_repeated_padding(tmp_path):
    import pymupdf as fitz

    blueprint, _context = build_paper1_blueprint(load_syllabus(), seed=42)
    output = tmp_path / "ms.pdf"

    render_mark_scheme(blueprint, output)

    document = fitz.open(output)
    try:
        assert document.page_count < 41
        text = "\n".join(page.get_text() for page in document.pages())
        assert "Indicative content continued" not in text
        assert "Example solution guidance continued" not in text
        assert text.count("Example Python 3 solution") == 5
        for question in blueprint.questions:
            assert f"{question.number:02d}" in text
        for page in list(document.pages())[5:]:
            body = page.get_text().replace("MARK SCHEME", "").strip()
            assert len(body.split()) > 10
    finally:
        document.close()


@pytest.mark.parametrize("legacy_matrix", [False, True])
def test_paper_1_mark_scheme_renders_question_specific_answer_artifacts(
    tmp_path, legacy_matrix
):
    import pymupdf as fitz

    blueprint, _context = build_paper1_blueprint(load_syllabus(), seed=42)
    assert all(not part.marking.levels for q in blueprint.questions for part in q.parts)
    if legacy_matrix:
        part = blueprint.questions[2].parts[2]
        part.response_slots = []
        part.marking.closed_answers = {}
    output = tmp_path / "ms.pdf"

    render_mark_scheme(blueprint, output)

    document = fitz.open(output)
    try:
        text = "\n".join(page.get_text() for page in document.pages())
        assert ("Alternative valid matrix" in text) is legacy_matrix
        assert ("Alternative lower-triangle representation" in text) is legacy_matrix
        assert "Completed adjacency matrix" in text
        assert "Call" in text
        # Explicit levels remain covered by test_cs_declared_marking_policy.py.
        assert "Mark range" not in text
        assert "Point-based marking instructions" in text
        normalised_text = " ".join(text.split())
        for question in blueprint.questions:
            for part in question.parts:
                for point in printed_credit_points(
                    part.marking.model_dump(mode="json")
                ):
                    assert " ".join(point.split()) in normalised_text
        assert "Expected: requirement satisfied" not in text
        solution_heading = next(
            page.search_for("Question 04: Example Python 3 solution")[0]
            for page in document.pages()
            if page.search_for("Question 04: Example Python 3 solution")
        )
        assert solution_heading.x0 <= 50
        assert solution_heading.y0 <= 110
    finally:
        document.close()


@pytest.mark.parametrize("paper", ["1", "2", "bank"])
def test_pagination_and_drawing_share_wrapped_marking_lines(
    paper, monkeypatch, tmp_path
):
    from cspapergen import render_pdf
    from cspapergen.generator import build_topic_question_bank

    syllabus = load_syllabus()
    if paper == "1":
        blueprint, _ = build_paper1_blueprint(syllabus, seed=42)
    elif paper == "2":
        blueprint = build_paper2_blueprint(syllabus, seed=99)
        # Levels fit on their own page but not below the credit points.
        first = blueprint.questions[0].parts[0].marking
        first.levels = [f"Descriptor {i:02d}" for i in range(36)]
    else:
        blueprint = build_topic_question_bank(syllabus, topic_id="4.2", seed=42)

    expected = []
    for question in blueprint.questions:
        for part in question.parts:
            marking = part.marking
            expected.extend(printed_credit_points(marking.model_dump(mode="json")))
            expected.extend(f"A. {item}" for item in marking.accept)
            expected.extend(f"R. {item}" for item in marking.reject)
            expected.extend(marking.levels)

    wrapped = []
    wrap = render_pdf._wrap_scheme_text

    def record_wrap(text):
        wrapped.append(text)
        return wrap(text)

    monkeypatch.setattr(render_pdf, "_wrap_scheme_text", record_wrap)
    output = tmp_path / "scheme.pdf"
    render_mark_scheme(blueprint, output)
    assert wrapped == expected
    if paper == "2":
        text = extract_pdf_text(output)
        assert text.count("Extended response levels") == 1
        for descriptor in blueprint.questions[0].parts[0].marking.levels:
            assert text.count(descriptor) == 1
