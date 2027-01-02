from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pymupdf
import pytest
from reportlab.pdfgen import canvas

from Backend.Core.assessment_package import _extract_items
from Backend.Core.layout_master import LayoutConformanceError


@pytest.mark.parametrize(
    "mutation",
    [
        None,
        "missing",
        "wrong-owner",
        "duplicate",
        "blank",
        "wrong-package",
        "front-orientation",
        "prompt-only",
        "numeric-alternative",
        "wrong-alternative-label",
        "missing-label",
        "labels-complete",
        "dependency-complete",
        "dependency-missing",
        "dependency-wrong-label",
        "dependency-wrong-owner",
        "split-credit",
        "split-across-columns",
    ],
)
def test_ocr_scheme_checks_credit_per_question_not_reference_page_count(
    tmp_path, mutation
):
    from Backend.Core.ocr_scheme_content import verify_ocr_scheme_content

    questions: list[dict[str, Any]] = [
        {
            "number": "1(a)",
            "prompt": "Give the first result.",
            "marks": 1,
            "mark_scheme": ["8"],
            "structured_mark_scheme": [],
        },
        {
            "number": "1(b)",
            "prompt": "Explain the second result.",
            "marks": 2,
            "mark_scheme": [
                "8",
                "Cost increases as output falls.",
                "A developed causal chain links the market context to incentives and the resulting allocation of resources.",
            ],
            "structured_mark_scheme": [
                {
                    "text": "Cost increases as output falls.",
                    "allow": ["Equivalent reasoning."],
                    "do_not_accept": ["A change in revenue alone."],
                }
            ],
        },
    ]
    if mutation == "prompt-only":
        questions[1]["mark_scheme"].append("second result")
    if mutation in {"numeric-alternative", "wrong-alternative-label"}:
        questions[1]["structured_mark_scheme"][0]["allow"].append("9")
    if mutation in {"missing-label", "labels-complete"}:
        questions[1]["structured_mark_scheme"][0]["do_not_accept"] = [
            "Equivalent reasoning."
        ]
    if mutation and mutation.startswith("dependency-"):
        questions[1]["structured_mark_scheme"][0]["depends_on"] = [
            "A correct intermediate deduction."
        ]
    blueprint = {"sections": [{"options": [{"questions": questions}]}]}
    package = tmp_path / "assessment.json"
    package.write_text(
        json.dumps(
            {
                "subject": "economics_ocr"
                if mutation != "wrong-package"
                else "economics",
                "paper": "1",
                "blueprint": blueprint,
                "items": _extract_items(
                    blueprint, subject="economics_ocr", paper_number="1"
                ),
            }
        )
    )
    path = tmp_path / "scheme.pdf"
    pdf = canvas.Canvas(str(path), pagesize=(594.96, 842.04))
    for i in range(10):
        if i == 2 and mutation != "front-orientation":
            pdf.setPageSize((841.92, 595.32))
        pdf.drawString(50, 500, f"General marking instruction page {i + 1}")
        pdf.showPage()
    pdf.setPageSize((841.92, 595.32))
    pdf.setFont("Helvetica", 11)
    for index, (identifier, text) in enumerate(
        [
            ("1(a)", "8"),
            (
                "1(a)" if mutation == "wrong-owner" else "1(b)",
                "18" if mutation == "missing" else "8",
            ),
            ("1(b)", "Cost increases as output falls."),
            ("1(b)", "Allow: Equivalent reasoning."),
            (
                "1(b)",
                "Do not accept: Equivalent reasoning."
                if mutation == "labels-complete"
                else "Do not accept: A change in revenue alone.",
            ),
        ]
    ):
        y = 515 - index * 50
        pdf.drawString(48, y, identifier)
        pdf.drawString(122, y, text)
        if mutation == "missing" and index == 1:
            pdf.drawString(435, y, "8")  # A tariff is not an answer credit.
    split_credit = mutation in {"split-credit", "split-across-columns"}
    first, separator, last = questions[1]["mark_scheme"][2].partition(" to incentives")
    pdf.drawString(48, 265, "1(b)")
    pdf.drawString(122, 265, first if split_credit else questions[1]["mark_scheme"][2])
    if split_credit:
        pdf.drawString(470, 265, "Credit evidence from the source.")
    pdf.drawString(48, 215, "1(b)")
    pdf.drawString(122, 215, questions[1]["prompt"])
    if mutation in {"numeric-alternative", "wrong-alternative-label"}:
        prefix = "Do not accept" if mutation == "wrong-alternative-label" else "Allow"
        pdf.drawString(470, 215, f"{prefix}: 9")
    if mutation in {
        "dependency-complete",
        "dependency-wrong-label",
        "dependency-wrong-owner",
    }:
        label = "Allow" if mutation == "dependency-wrong-label" else "Depends on"
        y = 515 if mutation == "dependency-wrong-owner" else 215
        pdf.drawString(470, y, f"{label}: A correct intermediate deduction.")
    if split_credit:
        pdf.setFont("Helvetica", 11)
        pdf.drawCentredString(421, 27, "11")
    pdf.showPage()
    if split_credit:
        pdf.setFont("Helvetica", 11)
        for x, label in (
            (48, "Question"),
            (122, "Answer"),
            (435, "Mark"),
            (470, "Guidance"),
        ):
            pdf.drawString(x, 540, label)
        pdf.drawString(48, 515, "1(b)")
        pdf.drawString(
            122 if mutation == "split-credit" else 470,
            515,
            (separator + last).strip(),
        )
        pdf.showPage()
    if mutation == "blank":
        pdf.drawString(48, 540, "Question Answer Mark Guidance")
        pdf.showPage()
    pdf.setPageSize((595.32, 841.92))
    pdf.drawString(50, 700, "Independent practice material")
    pdf.drawString(
        50, 680, "Not produced, endorsed or approved by any examination board."
    )
    pdf.save()
    if mutation == "duplicate":
        with pymupdf.open(path) as doc:
            doc.fullcopy_page(10, 11)
            doc.saveIncr()
    if mutation not in {
        None,
        "numeric-alternative",
        "labels-complete",
        "dependency-complete",
        "split-credit",
    }:
        with pytest.raises(LayoutConformanceError):
            verify_ocr_scheme_content(path, package, paper="1", reference_count=30)
    else:
        result = verify_ocr_scheme_content(path, package, paper="1", reference_count=30)
        assert result["actual_page_count"] == (13 if split_credit else 12)
        assert result["checked_parts"] == 2
        assert result["complete_printed_credit"] is True


def test_ocr_scheme_policy_changes_only_schemes():
    from Backend.Core.layout_conformance import runtime_page_count_policy

    policy = runtime_page_count_policy("ocr-economics", "mark-scheme", 30, paper="1")
    assert policy["kind"] == "generated-ocr-economics-mark-scheme-content-v1"
    assert (
        runtime_page_count_policy("ocr-economics", "question-paper", 20, paper="1")[
            "kind"
        ]
        == "exact"
    )


def test_ocr_scheme_overflow_retains_landscape_pages_and_final_portrait(
    tmp_path, monkeypatch
):
    from ocregen import render_pdf as renderer
    from ocregen.cli import generate_package

    from Backend.Core.layout_conformance import conform_generated_documents
    from Backend.Core.ocr_scheme_content import verify_ocr_scheme_content

    # Large print forces overflow without depending on the length of a seed's essays.
    monkeypatch.setattr(renderer.STYLES["scheme"], "fontSize", 15)
    monkeypatch.setattr(renderer.STYLES["scheme"], "leading", 20)
    paths = generate_package(
        output_dir=tmp_path,
        paper="1",
        seed=123,
        dry_run=True,
        syllabus_path=Path("Resources/economics/ocr/generator/data/syllabus.json"),
    )
    result = conform_generated_documents("economics_ocr", "1", paths)["mark_scheme"]
    assert result["actual_page_count"] > result["reference_page_count"]
    with pymupdf.open(paths["mark_scheme"]) as document:
        for index, page in enumerate(document):
            assert (page.rect.width < page.rect.height) == (
                index < 2 or index == len(document) - 1
            )
    assert verify_ocr_scheme_content(
        paths["mark_scheme"],
        paths["assessment_package"],
        paper="1",
        reference_count=result["reference_page_count"],
    )["complete_printed_credit"]


def test_ocr_scheme_requires_the_printed_best_fit_allocation(tmp_path, monkeypatch):
    from ocregen import render_pdf as renderer
    from ocregen.cli import generate_package

    from Backend.Core.ocr_scheme_content import verify_ocr_scheme_content

    draft_dir = tmp_path / "without-allocation"
    draft_dir.mkdir()
    monkeypatch.setattr(renderer, "level_budget_summary", lambda _points: "")
    paths = generate_package(
        output_dir=draft_dir,
        paper="3",
        seed=123,
        dry_run=True,
        syllabus_path=Path("Resources/economics/ocr/generator/data/syllabus.json"),
    )
    with pytest.raises(LayoutConformanceError, match=r"omits or truncates.*for 33"):
        verify_ocr_scheme_content(
            paths["mark_scheme"],
            paths["assessment_package"],
            paper="3",
            reference_count=27,
        )
