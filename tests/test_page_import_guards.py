"""Check PDF import limits and the distinction between text and vector symbols."""

from types import SimpleNamespace

import pytest
from reportlab.pdfgen.canvas import Canvas

from Backend.Core import pdf, pdf_accessibility
from Backend.Core.overlay import science
from Backend.Core.pdf import layout, raster


def test_page_order_requires_real_structure_and_bounded_raster(tmp_path):
    path = tmp_path / "sample.pdf"
    canvas = Canvas(str(path))
    canvas.drawString(80, 670, "Question one")
    canvas.save()
    with pdf.open(path) as doc:
        assert not pdf_accessibility.has_logical_page_order(doc, doc[0])
    with pytest.raises(ValueError, match="dimensions"):
        raster.render(path.read_bytes(), 0, 100, None, None, False)
    pdf_accessibility.add_page_structure_tree(path)
    with pdf.open(path) as doc:
        assert pdf_accessibility.has_logical_page_order(doc, doc[0])


def test_layout_does_not_replace_arbitrary_text(monkeypatch):
    page = SimpleNamespace(cropbox=(0, 0, 600, 800), mediabox=(0, 0, 600, 800))
    result = layout.Layout(layout.PDFResourceManager(), page)
    result.end_tag()
    result.paint_path(None, False, False, False, [])
    assert not result.operations
    for drawing in (False, True):
        result.tags.append((b"\xfe\xff\x00X", len(result.spans), len(result.drawings)))
        result.spans.append({"text": "Printed"})
        if drawing:
            result.drawings.append({})
        result.end_tag()
        assert result.spans[-1]["text"] == "Printed"
    result.glyph_count = 100_000
    with pytest.raises(ValueError, match="import limit"):
        result.render_char()
    result.cur_item = SimpleNamespace(_objs=[])
    for method in ("render_string", "render_image"):
        monkeypatch.setattr(
            layout.PDFPageAggregator,
            method,
            lambda *_: result.cur_item._objs.append(None),
        )
        with pytest.raises(ValueError, match="Unexpected"):
            getattr(result, method)(*([None] * (4 if method == "render_string" else 2)))
    assert layout.rgb((0, 0.25, 1, 0.25)) == (0.75, 0.5, 0)


def test_science_diagrams_reject_incomplete_inputs():
    with pytest.raises(ValueError, match="vessel"):
        science.apparatus_diagram(science.ApparatusSpec(()))
    assert science.apparatus_diagram(science.ApparatusSpec(("container",))).contents
    with pytest.raises(ValueError, match="atom"):
        science.molecule_diagram(science.MoleculeSpec((), ()))
    atoms = (science.Atom("N", 0, 0), science.Atom("N", 1, 0))
    with pytest.raises(ValueError, match="bond order"):
        science.molecule_diagram(science.MoleculeSpec(atoms, (science.Bond(0, 1, 4),)))
    cell = science.CircuitComponent("cell")
    for parts in ((cell,), (cell, science.CircuitComponent("other"))):
        with pytest.raises(ValueError):
            science.circuit_diagram(science.CircuitSpec(parts))
    with pytest.raises(ValueError, match="distances"):
        science.ray_diagram(science.RaySpec(0, 10, 20))
