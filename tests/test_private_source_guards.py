"""Protect private source ingestion before a local model sees any image."""

from io import BytesIO
from unittest.mock import MagicMock

import pytest

from Backend.Core import custom_assessment_contract as contract
from Backend.Core import custom_assessment_vision as vision
from Backend.Core import custom_assessment_visual as visual
from Backend.Core.custom_assessment_evidence import LocalSource


def test_draft_requires_unique_readable_papers_and_sections():
    page = contract.PageCitation(document_sha256="a" * 64, page=1)
    data = dict(
        id="a", title="Part A", question_count=1, answer_count=1, formats=("essay",)
    )
    with pytest.raises(ValueError, match="Page citations"):
        contract.DraftSection(**data, sources=(page, page))
    section = contract.DraftSection(**data, sources=(page,))
    assert (
        contract.CustomFormatDraft("Paper", None, (section,), ()).candidate_marks
        is None
    )
    for name, minutes, sections, docs, reason in [
        (" ", None, [section], [], "name"),
        ("Paper", True, [section], [], "duration"),
        ("Paper", None, [], [], "sections"),
        ("Paper", None, [section] * 2, [], "identifiers"),
        ("Paper", None, [section], [MagicMock(sha256="a")] * 2, "source set"),
        ("Paper", None, [section], [], "three distinct"),
    ]:
        with pytest.raises(ValueError, match=reason):
            contract.review_custom_format(
                name, docs, sections, duration_minutes=minutes
            )


def test_visual_rejects_invalid_content_before_parsing(monkeypatch):
    monkeypatch.setattr(visual, "MAX_SOURCE_BYTES", 10)
    with pytest.raises(ValueError, match="size"):
        visual.render_custom_source_page(
            LocalSource("question-paper", b"%PDF-123456"), 1
        )
    with pytest.raises(ValueError, match="readable PDF"):
        visual.render_custom_source_page(LocalSource("question-paper", b"invalid"), 1)


@pytest.mark.parametrize(
    "fault,reason",
    [
        ("locked", "unlocked"),
        ("page", "page dimensions"),
        ("pixels", "image dimensions"),
        ("png", "size limit"),
        ("raster", "Could not render"),
    ],
)
def test_visual_limits_are_checked_before_returning_image(monkeypatch, fault, reason):
    doc = MagicMock(needs_pass=fault == "locked", is_repaired=False, page_count=1)
    doc.__enter__.return_value = doc
    monkeypatch.setattr(visual.pdf_engine, "open", lambda **_: doc)
    monkeypatch.setattr(visual, "require_passive_pdf", lambda _: None)
    page = doc[0]
    page.rect.width = float("nan") if fault == "page" else 600
    page.rect.height = 840
    pixels = page.get_pixmap.return_value
    pixels.width = visual.MAX_IMAGE_EDGE + 1 if fault == "pixels" else 600
    pixels.height = 840
    if fault == "raster":
        page.get_pixmap.side_effect = RuntimeError("invalid image")
    monkeypatch.setattr(visual, "MAX_IMAGE_BYTES", 10)
    pixels.tobytes.return_value = b"x" * 11
    with pytest.raises(ValueError, match=reason):
        visual.render_custom_source_page(LocalSource("question-paper", b"%PDF-test"), 1)
    doc.__exit__.assert_called_once()
    if fault in ("locked", "page"):
        page.get_pixmap.assert_not_called()


def test_vision_rejects_excess_metadata_before_rendering(monkeypatch):
    monkeypatch.setattr(
        vision, "open_ollama_request", lambda *args, **kwargs: BytesIO(b"x" * 32)
    )
    with pytest.raises(ValueError, match="size limit"):
        vision._read_local("/api/show", {}, timeout=5, limit=31)
    with pytest.raises(ValueError, match="Could not verify"):
        vision.analyze_custom_source_page(
            LocalSource("question-paper", b"private"), 1, model="vision:local"
        )
