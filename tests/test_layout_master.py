from __future__ import annotations

import hashlib
import io
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pytest
from reportlab.pdfgen import canvas

from Backend.Core.layout_conformance import REGISTRY_PATH
from Backend.Core.layout_master import (
    LayoutConformanceError,
    PageCountPolicy,
    Rect,
    TextSlot,
    conform_pdf_to_box_template,
    draw_text_slot,
    load_layout_master,
)
from tests.support.fixtures import required
from tools.build_layout_masters import write_layout_master


def _sample_pdf(path: Path) -> None:
    pdf = canvas.Canvas(str(path), pagesize=(595.32, 841.92))
    for page in range(2):
        pdf.setFont("Helvetica", 11)
        pdf.drawString(50, 790, f"Question {page + 1}")
        pdf.line(40, 40, 555, 40)
        pdf.drawCentredString(297.66, 20, str(page + 1))
        pdf.showPage()
    pdf.save()


def test_edexcel_compact_diagram_axis_label_clears_the_next_mark(tmp_path):
    from types import SimpleNamespace

    import pymupdf
    from pastpapergen.render_pdf import _draw_draw_part_with_axes, _draw_mcq_part

    output = tmp_path / "diagram-followed-by-mcq.pdf"
    pdf = canvas.Canvas(str(output), pagesize=(595.2756, 841.8898))
    draw = SimpleNamespace(label="a", prompt="Draw a demand diagram.", marks=4)
    mcq = SimpleNamespace(
        label="b",
        prompt="Which statement is correct?",
        marks=1,
        options=[
            SimpleNamespace(label=label, text=text)
            for label, text in zip(
                "ABCD",
                ("First option", "Second option", "Third option", "Fourth option"),
                strict=True,
            )
        ],
    )
    y = _draw_draw_part_with_axes(pdf, draw, 42, 700, max_axis_height=220)
    _draw_mcq_part(pdf, mcq, 42, y - 4)
    pdf.save()
    with pymupdf.open(output) as document:
        axis_label = document[0].search_for("Quantity")[0]
        mark = document[0].search_for("(1)")[0]
        assert mark.y0 >= axis_label.y1 + 4


@pytest.mark.parametrize(
    "mutation", [None, "missing-credit", "blank-padding", "missing-package"]
)
def test_content_driven_cs_scheme_requires_complete_credit(tmp_path, mutation):
    import pymupdf
    from cspapergen.cli import generate_package

    from Backend.Core.layout_conformance import conform_generated_documents

    paths = generate_package(output_dir=tmp_path, seed=26092701, dry_run=True)
    if mutation == "missing-package":
        paths.pop("assessment_package")
    elif mutation:
        with pymupdf.open(paths["mark_scheme"]) as document:
            if mutation == "missing-credit":
                page = next(
                    page
                    for page in document
                    if "Final answer = 24.72 MiB" in page.get_text()
                )
                for rect in page.search_for("Final answer = 24.72 MiB"):
                    page.add_redact_annot(rect)
                page.apply_redactions()
            else:
                document.new_page(width=595.32, height=841.92)
            document.saveIncr()
    if mutation:
        with pytest.raises(LayoutConformanceError, match=r"requires|omits|padding"):
            conform_generated_documents("computer_science", "2", paths)
    else:
        result = conform_generated_documents("computer_science", "2", paths)[
            "mark_scheme"
        ]
        assert result["checked_parts"] > 30
        assert result["actual_page_count"] < result["reference_page_count"]


def test_content_driven_cs_paper1_scheme_checks_every_assessed_part(tmp_path):
    from cspapergen.cli import generate_package

    from Backend.Core.layout_conformance import (
        _aqa_cs_printed_credit,
        runtime_page_count_policy,
    )

    paths = generate_package(output_dir=tmp_path, paper="1", seed=42, dry_run=True)
    result = _aqa_cs_printed_credit(
        paths["mark_scheme"],
        paths["assessment_package"],
        reference_count=41,
        paper="1",
    )
    assert (
        runtime_page_count_policy("aqa-computer-science", "mark-scheme", 41, paper="1")[
            "kind"
        ]
        == result["policy"]
    )
    assert result["checked_parts"] > 12
    assert result["checked_credit_statements"] > result["checked_parts"]
    assert result["actual_page_count"] < 41


def test_cs_scheme_policy_checks_family_before_touching_pdf(tmp_path, monkeypatch):
    from Backend.Core import layout_conformance

    registry = tmp_path / "master.json"
    registry.write_text(
        json.dumps(
            {
                "papers": {
                    "computer_science:1": {
                        "family": "ocr-computer-science",
                        "mark-scheme": {
                            "page_count": 41,
                            "page_count_policy": {
                                "kind": layout_conformance.AQA_CS_PAPER1_SCHEME_PAGINATION
                            },
                        },
                    }
                }
            }
        )
    )
    monkeypatch.setattr(layout_conformance, "REGISTRY_PATH", registry)
    with pytest.raises(LayoutConformanceError, match="CS scheme pagination policy"):
        layout_conformance.conform_generated_documents(
            "computer_science", "1", {"mark_scheme": tmp_path / "unopened.pdf"}
        )


def test_stored_exact_and_content_policies_match_runtime_selection():
    from Backend.Core.layout_conformance import runtime_page_count_policy

    registry = json.loads(REGISTRY_PATH.read_bytes())
    for key, record in registry["papers"].items():
        paper = key.rsplit(":", 1)[1]
        for role in ("question-paper", "mark-scheme", "source-booklet"):
            template = record.get(role)
            if template is None or template["page_count_policy"]["kind"] == "range":
                continue
            assert (
                runtime_page_count_policy(
                    record["family"], role, template["page_count"], paper=paper
                )
                == template["page_count_policy"]
            ), (key, role)


@pytest.mark.parametrize("mutation", ["filler", "changed-code"])
def test_cs_paper1_reference_solution_cannot_be_replaced(tmp_path, mutation):
    import pymupdf
    from cspapergen.cli import generate_package

    from Backend.Core.layout_conformance import conform_generated_documents

    paths = generate_package(output_dir=tmp_path, paper="1", seed=42, dry_run=True)
    with pymupdf.open(paths["mark_scheme"]) as document:
        page = next(
            page
            for page in document
            if "Question 04: Example Python 3 solution" in page.get_text()
        )
        if mutation == "filler":
            page.add_redact_annot(page.rect)
            page.apply_redactions()
            page.insert_text(
                (43, 95),
                "Question 04: Example Python 3 solution\n" + "Unrelated filler\n" * 11,
            )
        else:
            rect = page.search_for("return sum(results) / len(results)")[0]
            page.add_redact_annot(rect)
            page.apply_redactions()
            page.insert_text((rect.x0, rect.y1), "return 0")
        document.saveIncr()
    with pytest.raises(LayoutConformanceError, match="reference solution"):
        conform_generated_documents("computer_science", "1", paths)


@pytest.mark.parametrize(
    "mutation",
    [
        None,
        "missing-short-credit",
        "embedded-short-credit",
        "signed-short-credit",
        "decimal-short-credit",
        "fraction-short-credit",
        "spaced-sign-short-credit",
        "expression-short-credit",
        "valid-signed-answer",
        "valid-decimal-answer",
        "valid-fraction-answer",
        "duplicate-row",
        "duplicate-page",
        "wrong-question",
        "duplicate-levels",
    ],
)
def test_cs_credit_belongs_to_one_assessed_row_with_valid_levels_continuation(
    tmp_path, mutation
):
    import pymupdf

    from Backend.Core.assessment_package import _extract_items
    from Backend.Core.layout_conformance import _aqa_cs_printed_credit

    # Two assessed parts deliberately share a short answer. Global text presence
    # cannot establish that both parts actually printed their credit.
    blueprint: dict[str, Any] = {
        "questions": [
            {
                "number": 11,
                "parts": [
                    {
                        "label": "1",
                        "prompt": "Give the first result.",
                        "marks": 1,
                        "marking": {"ao": "AO2", "points": ["8;"]},
                    },
                    {
                        "label": "2",
                        "prompt": "Explain the second result.",
                        "marks": 3,
                        "marking": {
                            "ao": "AO2",
                            "points": ["8;"],
                            "accept": ["Equivalent working."],
                            "levels": ["Level 1: a justified result."],
                        },
                    },
                ],
            }
        ]
    }
    wrong_numbers = {
        "embedded-short-credit": "18;",
        "signed-short-credit": "-8;",
        "decimal-short-credit": "0.8;",
        "fraction-short-credit": "1/8;",
        "spaced-sign-short-credit": "- 8;",
        "expression-short-credit": "2 + 8;",
    }
    valid_numbers = {
        "valid-signed-answer": "-8;",
        "valid-decimal-answer": "0.8;",
        "valid-fraction-answer": "1/8;",
    }
    if mutation in wrong_numbers:
        blueprint["questions"][0]["parts"][1]["marking"]["accept"] = [
            wrong_numbers[mutation]
        ]
    elif mutation in valid_numbers:
        blueprint["questions"][0]["parts"][1]["marking"]["points"] = [
            valid_numbers[mutation]
        ]
    package = tmp_path / "assessment.json"
    package.write_text(
        json.dumps(
            {
                "subject": "computer_science",
                "paper": "2",
                "blueprint": blueprint,
                "items": _extract_items(
                    blueprint, subject="computer_science", paper_number="2"
                ),
            }
        ),
        encoding="utf-8",
    )
    path = tmp_path / "scheme.pdf"
    pdf = canvas.Canvas(str(path), pagesize=(595.32, 841.92))
    for page in range(5):
        pdf.drawString(52, 710, f"General guidance {page + 1}")
        pdf.showPage()

    def row(question, part, y, lines, *, continuation=False):
        pdf.setFont("Helvetica", 11)
        pdf.drawString(52, y, question)
        pdf.drawString(86, y, part)
        pdf.drawString(
            125, y, "Extended response levels" if continuation else "All marks AO2"
        )
        for index, line in enumerate(lines, 1):
            pdf.drawString(125, y - 15 * index, line)

    row("11", "1", 672, ["8;"])
    second_lines = ["A. Equivalent", "working."]
    if mutation in wrong_numbers:
        second_lines = ["A. " + wrong_numbers[mutation]]
    elif mutation != "missing-short-credit":
        second_lines.insert(0, valid_numbers.get(mutation, "8;"))
    row("12" if mutation == "wrong-question" else "11", "2", 580, second_lines)
    if mutation == "duplicate-row":
        row("11", "1", 450, ["8;"])
    pdf.showPage()
    row("11", "", 672, ["Level 1: a justified result."], continuation=True)
    if mutation == "duplicate-levels":
        row("11", "", 580, ["Level 1: a justified result."], continuation=True)
    pdf.save()
    if mutation == "duplicate-page":
        with pymupdf.open(path) as document:
            document.fullcopy_page(5)
            document.saveIncr()

    if mutation and mutation not in valid_numbers:
        with pytest.raises(
            LayoutConformanceError, match=r"omits|duplicate|unassessed|continuation"
        ):
            _aqa_cs_printed_credit(path, package, reference_count=24)
    else:
        result = _aqa_cs_printed_credit(path, package, reference_count=24)
        assert result["checked_parts"] == 2
        assert result["checked_credit_statements"] == 4
        assert result["actual_page_count"] == 7


def test_layout_master_preserves_coordinates_without_reference_text(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source.pdf"
    output = tmp_path / "master.json"
    _sample_pdf(source)

    write_layout_master(
        source,
        output,
        family="test-family",
        paper="1",
        document_role="question-paper",
    )

    raw = output.read_text(encoding="utf-8")
    master = load_layout_master(output)
    assert master.page_count == 2
    assert master.pages[0].media_box == Rect(0, 0, 595.32, 841.92)
    assert master.recurring_furniture
    assert '"text"' not in raw
    assert "Question 1" not in raw


def test_fixed_text_slot_rejects_overflow() -> None:
    output = io.BytesIO()
    pdf = canvas.Canvas(output, pagesize=(200, 200))
    slot = TextSlot(
        rect=Rect(10, 10, 40, 20),
        font_name="Helvetica",
        font_size=11,
        leading=13,
    )

    with pytest.raises(LayoutConformanceError):
        draw_text_slot(pdf, 200, slot, "This text cannot fit")


def test_page_count_policy_is_exact_unless_a_measured_range_is_declared() -> None:
    exact = PageCountPolicy.exact(24)
    variable = PageCountPolicy.range(20, 28)

    assert exact.accepts(24)
    assert not exact.accepts(23)
    assert variable.accepts(20)
    assert variable.accepts(26)
    assert not variable.accepts(29)


def test_runtime_registry_covers_every_supported_paper() -> None:
    registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    expected = {
        "accounting_aqa:1",
        "accounting_aqa:2",
        "business_aqa:1",
        "business_aqa:2",
        "business_aqa:3",
        "economics_aqa:1",
        "economics_aqa:2",
        "economics_aqa:3",
        "computer_science:1",
        "computer_science:2",
        "computer_science_ocr:1",
        "computer_science_ocr:2",
        "economics_ocr:1",
        "economics_ocr:2",
        "economics_ocr:3",
        "economics:1",
        "economics:2",
        "economics:3",
    }

    assert set(registry["papers"]) == expected
    assert registry["copyrighted_text_included"] is False
    assert all(
        record["question-paper"]["page_count"] > 0
        and record["question-paper"]["page_count_policy"]["kind"]
        == (
            "generated-aqa-cs-paper1-question-content-v1"
            if key == "computer_science:1"
            else "exact"
        )
        and len(record["question-paper"]["page_boxes"])
        == record["question-paper"]["page_count"]
        and all(
            set(boxes) == {"media", "crop", "trim", "bleed", "art"}
            for boxes in record["question-paper"]["page_boxes"]
        )
        for key, record in registry["papers"].items()
    )


def test_box_conformance_preserves_vector_drawings(tmp_path: Path) -> None:
    import pymupdf as fitz

    path = tmp_path / "drawing.pdf"
    pdf = canvas.Canvas(str(path), pagesize=(595.28, 841.89))
    pdf.setTitle("Metadata survives conformance")
    pdf.line(50, 50, 500, 50)
    pdf.save()

    conform_pdf_to_box_template(
        path,
        {
            "media": [0, 0, 595.32, 841.92],
            "crop": [0, 0, 595.32, 841.92],
            "trim": [0, 0, 595.32, 841.92],
            "bleed": [0, 0, 595.32, 841.92],
            "art": [0, 0, 595.32, 841.92],
        },
    )

    document = fitz.open(path)
    try:
        assert document[0].get_drawings()
        assert required(document.metadata)["title"] == "Metadata survives conformance"
    finally:
        document.close()


def test_box_conformance_is_no_op_when_boxes_already_match(
    tmp_path: Path,
) -> None:
    path = tmp_path / "already-conformant.pdf"
    _sample_pdf(path)
    boxes: dict[str, Iterable[float]] = {
        "media": [0, 0, 595.32, 841.92],
        "crop": [0, 0, 595.32, 841.92],
        "trim": [0, 0, 595.32, 841.92],
        "bleed": [0, 0, 595.32, 841.92],
        "art": [0, 0, 595.32, 841.92],
    }
    conform_pdf_to_box_template(path, boxes)
    first_digest = hashlib.sha256(path.read_bytes()).hexdigest()

    conform_pdf_to_box_template(path, boxes)

    assert hashlib.sha256(path.read_bytes()).hexdigest() == first_digest


def test_layout_master_refuses_to_replace_source(tmp_path: Path) -> None:
    source = tmp_path / "source.pdf"
    _sample_pdf(source)
    original = source.read_bytes()
    alias = tmp_path / "alias.json"
    alias.symlink_to(source)
    for output in (source, alias):
        with pytest.raises(ValueError, match="overwrite"):
            write_layout_master(
                source, output, family="test", paper="1", document_role="question-paper"
            )
        assert source.read_bytes() == original


def test_master_conformance_preserves_artwork_and_rejects_wrong_count(tmp_path):
    from dataclasses import replace

    from Backend.Core import pdf
    from Backend.Core.layout_master import conform_pdf_page_boxes, validate_pdf_geometry

    path = tmp_path / "exam.pdf"
    master_path = tmp_path / "master.json"
    _sample_pdf(path)
    write_layout_master(
        path, master_path, family="exam", paper="1", document_role="question-paper"
    )
    master = load_layout_master(master_path)
    original = path.read_bytes()
    assert validate_pdf_geometry(path, master) == []
    conform_pdf_page_boxes(path, master)
    assert path.read_bytes() == original

    one = replace(master, pages=master.pages[:1])
    assert "page count" in validate_pdf_geometry(path, one)[0]
    with pytest.raises(LayoutConformanceError, match="expected 1"):
        conform_pdf_page_boxes(path, one)
    assert path.read_bytes() == original

    inset = Rect(10, 10, 580, 820)
    shifted = replace(one, pages=(replace(one.pages[0], crop_box=inset),))
    assert any("crop box" in error for error in validate_pdf_geometry(path, shifted))
    conform_pdf_page_boxes(path, shifted, strict_page_count=False)
    with pdf.open(path) as doc:
        assert len(doc) == 2
        for number, page in enumerate(doc, 1):
            assert Rect.from_value(page.cropbox).close_to(inset)
            assert f"Question {number}" in page.get_text()
            assert page.get_drawings()


def test_one_shot_box_coordinates_apply_to_every_page(tmp_path):
    from Backend.Core import pdf

    path = tmp_path / "exam.pdf"
    _sample_pdf(path)
    template = {
        name: iter((0, 0, 300, 400))
        for name in ("media", "crop", "trim", "bleed", "art")
    }
    conform_pdf_to_box_template(path, template)
    with pdf.open(path) as doc:
        assert len(doc) == 2
        assert all(tuple(page.mediabox) == (0, 0, 300, 400) for page in doc)


def test_layout_write_failure_keeps_original_and_cleans_reserved_file(
    tmp_path, monkeypatch
):
    from Backend.Core import pdf

    path = tmp_path / "paper.pdf"
    _sample_pdf(path)
    original = path.read_bytes()

    def fail(self, stream):
        stream.write(b"incomplete")
        raise OSError("write failed")

    monkeypatch.setattr(pdf.Document, "save", fail)
    template = {
        name: (0, 0, 300, 400) for name in ("media", "crop", "trim", "bleed", "art")
    }
    with pytest.raises(OSError, match="write failed"):
        conform_pdf_to_box_template(path, template)
    assert path.read_bytes() == original
    assert list(tmp_path.iterdir()) == [path]


def test_layout_input_boundaries(tmp_path):
    from itertools import repeat

    from Backend.Core.layout_master import wrap_text

    with pytest.raises(ValueError, match="page-count policy"):
        PageCountPolicy.exact(True)
    for invalid, reason in (
        ([1, 2], "four"),
        (repeat(0), "four"),
        ([0, 0, float("inf"), 1], "finite"),
        ([0, 2, 1, 1], "inverted"),
    ):
        with pytest.raises(ValueError, match=reason):
            Rect.from_value(invalid)
    with pytest.raises(ValueError, match="alignment"):
        TextSlot(Rect(0, 0, 1, 1), "Helvetica", 10, 11, align="justify")
    assert wrap_text("one\n  \ntwo", "Helvetica", 10, 40) == ["one", "", "two"]
    path = tmp_path / "layout.json"
    for version, reason in ((1, "unsupported"), (2, "sequential")):
        path.write_text(json.dumps({"schema_version": version, "pages": []}))
        with pytest.raises(ValueError, match=reason):
            load_layout_master(path)
    with pytest.raises(LayoutConformanceError, match="at least one"):
        conform_pdf_to_box_template(tmp_path / "unused.pdf", [])


def test_fixed_slot_restores_graphics_state_after_drawing_error(monkeypatch):
    pdf = canvas.Canvas(io.BytesIO())

    def fail(*args):
        raise RuntimeError("drawing failed")

    monkeypatch.setattr(pdf, "drawRightString", fail)
    slot = TextSlot(Rect(0, 0, 80, 20), "Helvetica", 10, 11, align="right")
    with pytest.raises(RuntimeError, match="drawing failed"):
        draw_text_slot(pdf, 100, slot, "Test")
    assert not pdf.state_stack


def test_template_adjusts_crop_without_scaling_same_sheet(tmp_path):
    from Backend.Core import pdf

    path = tmp_path / "exam.pdf"
    _sample_pdf(path)
    with pdf.open(path) as source:
        size = tuple(source[0].mediabox)
        original = source[0].get_drawings()[0]["rect"]
    template = dict.fromkeys(("media", "art", "trim", "bleed"), size)
    template["crop"] = (0, 0, 590, 840)
    conform_pdf_to_box_template(path, template)
    with pdf.open(path) as adjusted:
        assert tuple(adjusted[0].cropbox) == pytest.approx(template["crop"])
        assert adjusted[0].get_drawings()[0]["rect"] == original


def test_slot_font_limits_and_alignment():
    assert PageCountPolicy.exact(2).kind == "exact"
    pdf = canvas.Canvas(io.BytesIO())
    bounds = Rect(0, 0, 80, 9.5)
    for align in ("centre", "left"):
        slot = TextSlot(bounds, "Helvetica", 12, 12, align, 8)
        assert draw_text_slot(pdf, 100, slot, "two words") == 9.5
    with pytest.raises(ValueError, match="finite and positive"):
        TextSlot(bounds, "Helvetica", 12, 12, minimum_font_size=-1)
    huge = TextSlot(bounds, "Helvetica", 1e20, 12, minimum_font_size=8)
    with pytest.raises(LayoutConformanceError, match="progress"):
        draw_text_slot(pdf, 100, huge, "Question")


def test_geometry_validation_reports_missing_engine(monkeypatch, tmp_path):
    import builtins

    from Backend.Core.layout_master import validate_pdf_geometry

    original = builtins.__import__

    def without_engine(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "Backend.Core" and fromlist == ("pdf",):
            raise ImportError("engine unavailable")
        return original(name, globals, locals, fromlist, level)

    with monkeypatch.context() as patch:
        patch.setattr(builtins, "__import__", without_engine)
        with pytest.raises(RuntimeError, match="PDF engine"):
            validate_pdf_geometry(tmp_path / "unread.pdf", None)
