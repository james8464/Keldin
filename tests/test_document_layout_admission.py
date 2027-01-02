"""Check page-local cover geometry and vector-preserving PDF inspection."""

from io import BytesIO
from pathlib import Path

import pytest
from pypdf.generic import DictionaryObject, NameObject
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas

from Backend.Core import exam_cover as cover
from Backend.Core import pdf
from Backend.Core.pdf_validation import _font_embedding


@pytest.fixture
def profile() -> cover.CoverProfile:
    return cover.CoverProfile(
        "aqa",
        "Business",
        "7132/2",
        "Supporting material",
        "2 hours",
        80,
        candidate_fields=False,
    )


@pytest.fixture
def insert(profile: cover.CoverProfile) -> bytes:
    stream = BytesIO()
    canvas = Canvas(stream, pagesize=A4)
    component = cover.QuestionPaperCover(
        profile, font="Helvetica", bold_font="Helvetica-Bold"
    )
    component.drawOn(canvas, 0, 0)
    canvas.showPage()
    canvas.save()
    return stream.getvalue()


def test_insert_identifier_and_barcode_stay_in_printable_footer(insert: bytes) -> None:
    with pdf.open(stream=insert) as document:
        page = document[0]
        assert "Supporting material" in page.get_text()
        (footer,) = page.search_for("UNOFFICIAL PRACTICE")
        (identifier,) = page.search_for("7132/2")
        bars = [
            row["rect"]
            for row in page.get_drawings()
            if row["type"] == "f" and row["rect"].height == pytest.approx(10 * mm)
        ]
        assert bars
        assert max(bar.x1 for bar in bars) < identifier.x0 < footer.x0
        assert all(bar.y0 < identifier.y0 < bar.y1 for bar in bars)
        assert (
            max(footer.y1, identifier.y1, *(bar.y1 for bar in bars))
            <= page.rect.height - 5 * mm
        )


def test_mark_scheme_draw_is_page_scoped(profile: cover.CoverProfile) -> None:
    stream = BytesIO()
    canvas = Canvas(stream, pagesize=A4)
    component = cover.MarkSchemeCover(
        profile, font="Helvetica", bold_font="Helvetica-Bold"
    )
    component.draw()
    component.drawOn(canvas, 33, 40)
    canvas.save()
    with pdf.open(stream=stream.getvalue()) as document:
        assert len(document) == 1
        assert document[0].get_text().count("7132/2") == 1
    assert cover._wrap("   ", "Helvetica", 12, 60) == [""]


def test_new_document_has_no_source_stream() -> None:
    with pdf.open() as document:
        assert not document.is_repaired
        with pytest.raises(ValueError, match="existing PDF"):
            document.pdf_catalog()
        blank = document.new_page(*A4)
        assert blank.get_fonts() == []
        assert blank.read_contents() == b""


def test_read_only_copy_preserves_page_stream_and_catalog(
    insert: bytes, tmp_path: Path
) -> None:
    path = tmp_path / "copy.pdf"
    with pdf.open(stream=insert) as document:
        with pytest.raises(ValueError, match="new PDF"):
            document.new_page(*A4)
        data = document[0].read_contents()
        assert data
        document.save(path)
        assert document.writer is None
    with pdf.open(path) as copy:
        assert copy[0].read_contents() == data
        assert copy.xref_get_key(copy.pdf_catalog(), "Pages/Count") == ("int", "1")
        assert copy.xref_get_key(copy[0].xref, "Type") == ("value", "/Page")
        assert "Supporting material" in copy[0].get_text()


def test_missing_catalog_reference_is_reported(
    insert: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pdf.open(stream=insert) as document:
        assert document.reader
        monkeypatch.setattr(document.reader.root_object, "indirect_reference", None)
        with pytest.raises(pdf.FileDataError, match="Missing PDF catalog"):
            document.pdf_catalog()


def test_font_walk_visits_shared_form_resources_once() -> None:
    stream = BytesIO()
    canvas = Canvas(stream, pagesize=A4)
    canvas.beginForm("Stamp")
    canvas.setFont("Courier", 10)
    canvas.drawString(20, 20, "Stamp")
    canvas.endForm()
    canvas.doForm("Stamp")
    canvas.save()
    with pdf.open(stream=stream.getvalue()) as document:
        page = document[0]
        resources = page.page["/Resources"]
        # The typeface is used only inside the form.
        del resources["/Font"]
        fonts = page.get_fonts()
        assert "Courier" in {font[3] for font in fonts}
        forms = resources["/XObject"]
        forms[NameObject("/Alias")] = next(iter(forms.values()))
        assert page.get_fonts() == fonts


def test_inline_font_has_no_cross_reference() -> None:
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    stream = BytesIO()
    with pdf.open() as document:
        page = document.new_page(*A4)
        resources = page.page["/Resources"]
        resources[NameObject("/Font")] = DictionaryObject({NameObject("/F1"): font})
        document.save(stream)
    with pdf.open(stream=stream.getvalue()) as source:
        page = source[0]
        (entry,) = page.get_fonts()
        assert entry == (0, "n/a", "Type1", "Helvetica", "F1", "")
        assert _font_embedding(source, *entry[:2]) == (False, None)
        del page.page["/Resources"]
        assert page.get_fonts() == []
