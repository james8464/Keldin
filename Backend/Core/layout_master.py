# Apply measured page geometry and reject text that cannot fit its assigned slot.

from __future__ import annotations

import math
import os
import tempfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from fractions import Fraction
from itertools import islice
from pathlib import Path
from typing import Any

from Backend.Core.json_io import read_json
from Backend.Core.temporary_cleanup import remove_failed_temporary


class LayoutConformanceError(ValueError):
    pass


@dataclass(frozen=True)
class PageCountPolicy:
    minimum: int
    maximum: int

    def __post_init__(self) -> None:
        if (
            type(self.minimum) is not int
            or type(self.maximum) is not int
            or self.minimum < 1
            or self.maximum < self.minimum
        ):
            raise ValueError("invalid page-count policy")

    @classmethod
    def exact(cls, count: int) -> PageCountPolicy:
        return cls(count, count)

    @classmethod
    def range(cls, minimum: int, maximum: int) -> PageCountPolicy:
        return cls(minimum, maximum)

    @property
    def kind(self) -> str:
        return "exact" if self.minimum == self.maximum else "range"

    def accepts(self, count: int) -> bool:
        return self.minimum <= count <= self.maximum


@dataclass(frozen=True)
class Rect:
    x0: float
    y0: float
    x1: float
    y1: float

    @classmethod
    def from_value(cls, value: Iterable[float]) -> Rect:
        values = tuple(float(item) for item in islice(value, 5))
        if len(values) != 4:
            raise ValueError("a rectangle requires four coordinates")
        if not all(map(math.isfinite, values)):
            raise ValueError("rectangle coordinates must be finite")
        rect = cls(*values)
        if rect.x1 < rect.x0 or rect.y1 < rect.y0:
            raise ValueError("rectangle coordinates are inverted")
        return rect

    @property
    def width(self) -> float:
        return self.x1 - self.x0

    @property
    def height(self) -> float:
        return self.y1 - self.y0

    def close_to(self, other: Rect, tolerance: float = 0.1) -> bool:
        return all(
            math.isclose(left, right, abs_tol=tolerance)
            for left, right in zip(
                (self.x0, self.y0, self.x1, self.y1),
                (other.x0, other.y0, other.x1, other.y1),
                strict=True,
            )
        )


@dataclass(frozen=True)
class TextSlot:
    rect: Rect
    font_name: str
    font_size: float
    leading: float
    align: str = "left"
    minimum_font_size: float | None = None

    def __post_init__(self) -> None:
        sizes: tuple[float, ...] = (self.font_size, self.leading)
        if self.minimum_font_size is not None:
            sizes += (self.minimum_font_size,)
        if any(not math.isfinite(size) or size <= 0 for size in sizes):
            raise ValueError(
                "font size, leading and minimum must be finite and positive"
            )
        if self.align not in {"left", "centre", "right"}:
            raise ValueError(f"unsupported alignment: {self.align}")


@dataclass(frozen=True)
class PageMaster:
    number: int
    role: str
    media_box: Rect
    crop_box: Rect
    trim_box: Rect
    bleed_box: Rect
    art_box: Rect
    content_box: Rect | None
    text_lines: tuple[dict[str, Any], ...]
    drawings: tuple[dict[str, Any], ...]
    images: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class PaperMaster:
    family: str
    paper: str
    document_role: str
    source_sha256: str
    pages: tuple[PageMaster, ...]
    recurring_furniture: tuple[dict[str, Any], ...]

    @property
    def page_count(self) -> int:
        return len(self.pages)


def load_layout_master(path: Path) -> PaperMaster:
    payload = read_json(path)
    if payload.get("schema_version") != 2:
        raise ValueError(
            f"unsupported layout-master schema: {payload.get('schema_version')}"
        )
    pages = tuple(_page_from_payload(item) for item in payload["pages"])
    if not pages or tuple(page.number for page in pages) != tuple(
        range(1, len(pages) + 1)
    ):
        raise ValueError("layout-master pages must be sequential")
    return PaperMaster(
        family=str(payload["family"]),
        paper=str(payload["paper"]),
        document_role=str(payload["document_role"]),
        source_sha256=str(payload["source_sha256"]),
        pages=pages,
        recurring_furniture=tuple(payload.get("recurring_furniture", ())),
    )


def _page_from_payload(payload: dict[str, Any]) -> PageMaster:
    boxes = payload["boxes"]
    content = payload.get("content_box")
    return PageMaster(
        number=int(payload["number"]),
        role=str(payload["role"]),
        media_box=Rect.from_value(boxes["media"]),
        crop_box=Rect.from_value(boxes["crop"]),
        trim_box=Rect.from_value(boxes["trim"]),
        bleed_box=Rect.from_value(boxes["bleed"]),
        art_box=Rect.from_value(boxes["art"]),
        content_box=Rect.from_value(content) if content else None,
        text_lines=tuple(payload.get("text_lines", ())),
        drawings=tuple(payload.get("drawings", ())),
        images=tuple(payload.get("images", ())),
    )


def wrap_text(text: str, font_name: str, font_size: float, width: float) -> list[str]:
    from reportlab.pdfbase import pdfmetrics

    paragraphs = text.splitlines() or [""]
    lines: list[str] = []
    for paragraph in paragraphs:
        words = paragraph.split()
        if not words:
            lines.append("")
            continue
        remaining = iter(words)
        current = next(remaining)
        if pdfmetrics.stringWidth(current, font_name, font_size) > width:
            raise LayoutConformanceError(f"word does not fit fixed slot: {current!r}")
        for word in remaining:
            candidate = f"{current} {word}"
            if pdfmetrics.stringWidth(candidate, font_name, font_size) <= width:
                current = candidate
            else:
                if pdfmetrics.stringWidth(word, font_name, font_size) > width:
                    raise LayoutConformanceError(
                        f"word does not fit fixed slot: {word!r}"
                    )
                lines.append(current)
                current = word
        lines.append(current)
    return lines


# Draw in a PDF top-origin slot on a ReportLab canvas.
#
# Returns the font size used. Text is never clipped: an impossible fit raises.
def draw_text_slot(pdf: Any, page_height: float, slot: TextSlot, text: str) -> float:

    minimum = slot.minimum_font_size or slot.font_size
    size = slot.font_size

    def fitting_lines(candidate: float) -> list[str] | None:
        try:
            candidate_lines = wrap_text(
                text, slot.font_name, candidate, slot.rect.width
            )
        except LayoutConformanceError:
            return None
        leading = slot.leading * (candidate / slot.font_size)
        return (
            candidate_lines
            if len(candidate_lines) * leading <= slot.rect.height + 1e-6
            else None
        )

    lines = fitting_lines(size) if size >= minimum else None
    if lines is None and size > minimum:
        first_step = round(size - 0.25, 2)
        if first_step >= size:
            raise LayoutConformanceError("font reduction cannot make progress")
        # Width and wrapped height only decrease as the font shrinks. Search the
        # same quarter-point grid lazily, with the exact minimum as its endpoint.
        first_exact = Fraction(first_step)
        last = max(0, math.ceil((first_exact - Fraction(minimum)) * 4))

        lines = fitting_lines(minimum)
        if lines is not None:
            low, high = 0, last
            size = minimum
            while low < high:
                middle = (low + high) // 2
                candidate = round(float(first_exact - Fraction(middle, 4)), 2)
                candidate_lines = fitting_lines(candidate)
                if candidate_lines is None:
                    low = middle + 1
                else:
                    high = middle
                    size, lines = candidate, candidate_lines
    if lines is None:
        raise LayoutConformanceError(
            f"text overflows fixed slot {slot.rect}; minimum font size is {minimum}"
        )

    leading = slot.leading * (size / slot.font_size)
    pdf.saveState()
    try:
        pdf.setFont(slot.font_name, size)
        baseline = page_height - slot.rect.y0 - size
        for line in lines:
            if slot.align == "centre":
                pdf.drawCentredString((slot.rect.x0 + slot.rect.x1) / 2, baseline, line)
            elif slot.align == "right":
                pdf.drawRightString(slot.rect.x1, baseline, line)
            else:
                pdf.drawString(slot.rect.x0, baseline, line)
            baseline -= leading
    finally:
        pdf.restoreState()
    return size


def validate_pdf_geometry(
    pdf_path: Path,
    master: PaperMaster,
    *,
    tolerance: float = 0.1,
) -> list[str]:
    try:
        from Backend.Core import pdf as pdf_engine
    except ImportError as error:
        raise RuntimeError(
            "The PDF engine is required for layout validation"
        ) from error

    with pdf_engine.open(pdf_path) as document:
        errors: list[str] = []
        if document.page_count != master.page_count:
            errors.append(
                f"page count {document.page_count} does not match measured master "
                f"{master.page_count}"
            )
        for index in range(min(document.page_count, master.page_count)):
            page = document[index]
            expected = master.pages[index]
            actual_boxes = {
                "media": Rect.from_value(page.mediabox),
                "crop": Rect.from_value(page.cropbox),
                "trim": Rect.from_value(page.trimbox),
                "bleed": Rect.from_value(page.bleedbox),
                "art": Rect.from_value(page.artbox),
            }
            for name, expected_box in (
                ("media", expected.media_box),
                ("crop", expected.crop_box),
                ("trim", expected.trim_box),
                ("bleed", expected.bleed_box),
                ("art", expected.art_box),
            ):
                if not actual_boxes[name].close_to(expected_box, tolerance):
                    errors.append(
                        f"page {index + 1} {name} box {actual_boxes[name]} does not match "
                        f"{expected_box}"
                    )
        return errors


def _rect_values(rect: Rect) -> tuple[float, float, float, float]:
    return rect.x0, rect.y0, rect.x1, rect.y1


def _clamp_rect(rect: Any, media: Any) -> Any:
    from Backend.Core import pdf as pdf_engine

    return pdf_engine.Rect(
        max(rect.x0, media.x0),
        max(rect.y0, media.y0),
        min(rect.x1, media.x1),
        min(rect.y1, media.y1),
    )


def _rect_close(actual: Any, expected: Any, tolerance: float = 0.1) -> bool:
    return all(
        abs(float(left) - float(right)) <= tolerance
        for left, right in zip(actual, expected, strict=True)
    )


def _page_matches_box_set(
    page: Any,
    boxes: Mapping[str, Iterable[float]],
) -> bool:
    from Backend.Core import pdf as pdf_engine

    media = pdf_engine.Rect(*boxes["media"])
    expected = {
        "media": media,
        "crop": _clamp_rect(pdf_engine.Rect(*boxes["crop"]), media),
        "trim": _clamp_rect(pdf_engine.Rect(*boxes["trim"]), media),
        "bleed": _clamp_rect(pdf_engine.Rect(*boxes["bleed"]), media),
        "art": _clamp_rect(pdf_engine.Rect(*boxes["art"]), media),
    }
    return all(
        _rect_close(actual, expected[name])
        for name, actual in (
            ("media", page.mediabox),
            ("crop", page.cropbox),
            ("trim", page.trimbox),
            ("bleed", page.bleedbox),
            ("art", page.artbox),
        )
    )


def _save_layout(document: Any, destination: Path) -> None:
    # Write through the reserved descriptor, never through an existing sibling.
    descriptor, name = tempfile.mkstemp(
        dir=destination.parent, prefix=".layout-", suffix=".pdf"
    )
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            document.save(stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, destination)
    except BaseException as error:
        remove_failed_temporary(temporary, error)
        raise


# Apply measured page boxes without importing any reference artwork or text.
def conform_pdf_page_boxes(
    pdf_path: Path,
    master: PaperMaster,
    *,
    strict_page_count: bool = True,
) -> None:
    """Fit source artwork to the measured crop, including same-size media."""
    sequence = [
        {
            "media": _rect_values(page.media_box),
            "crop": _rect_values(page.crop_box),
            "trim": _rect_values(page.trim_box),
            "bleed": _rect_values(page.bleed_box),
            "art": _rect_values(page.art_box),
        }
        for page in master.pages
    ]
    _apply_boxes(
        pdf_path,
        sequence,
        master.page_count if strict_page_count else None,
        fit_artwork=True,
    )


def conform_pdf_to_box_template(
    pdf_path: Path,
    boxes: dict[str, Iterable[float]] | list[dict[str, Iterable[float]]],
    *,
    expected_page_count: int | None = None,
    strict_page_count: bool = True,
) -> None:
    """Repeat one template or extend a measured sequence with its last page."""
    templates = boxes if isinstance(boxes, list) else [boxes]
    # Values may be generators. Capture them once before comparing or rewriting.
    sequence = [
        {
            key: _rect_values(Rect.from_value(template[key]))
            for key in ("media", "crop", "trim", "bleed", "art")
        }
        for template in templates
    ]
    _apply_boxes(
        pdf_path,
        sequence,
        expected_page_count if strict_page_count else None,
        fit_artwork=False,
    )


def _apply_boxes(
    pdf_path: Path,
    sequence: list[dict[str, tuple[float, float, float, float]]],
    expected_count: int | None,
    *,
    fit_artwork: bool,
) -> None:
    from Backend.Core import pdf as engine

    if not sequence:
        raise LayoutConformanceError("at least one page-box template is required")

    with engine.open(pdf_path) as source:
        if expected_count is not None and source.page_count != expected_count:
            raise LayoutConformanceError(
                f"{pdf_path.name} has {source.page_count} pages; expected {expected_count}"
            )
        targets = [
            sequence[min(index, len(sequence) - 1)] for index in range(len(source))
        ]
        if all(
            _page_matches_box_set(page, boxes)
            for page, boxes in zip(source, targets, strict=True)
        ):
            return

        # A template may update page furniture directly, but a measured master
        # must place the artwork inside its crop even when dimensions agree.
        if not fit_artwork and all(
            _same_sheet(page.rect, engine.Rect(*boxes["media"]))
            for page, boxes in zip(source, targets, strict=True)
        ):
            for page, boxes in zip(source, targets, strict=True):
                page.set_mediabox(engine.Rect(*boxes["media"]))
                _set_print_boxes(page, boxes)
            _save_layout(source, pdf_path)
            return

        with engine.open() as rewritten:
            rewritten.set_metadata(source.metadata)
            for index, boxes in enumerate(targets):
                media = engine.Rect(*boxes["media"])
                page = rewritten.new_page(width=media.width, height=media.height)
                crop = _clamp_rect(engine.Rect(*boxes["crop"]), page.mediabox)
                page.show_pdf_page(crop, source, index)
                _set_print_boxes(page, boxes)
            _save_layout(rewritten, pdf_path)


def _same_sheet(actual: Any, target: Any) -> bool:
    return (
        abs(actual.width - target.width) <= 1
        and abs(actual.height - target.height) <= 1
    )


def _set_print_boxes(page: Any, boxes: Mapping[str, Iterable[float]]) -> None:
    from Backend.Core import pdf as engine

    media = page.mediabox
    page.set_cropbox(_clamp_rect(engine.Rect(*boxes["crop"]), media))
    page.set_trimbox(_clamp_rect(engine.Rect(*boxes["trim"]), media))
    page.set_bleedbox(_clamp_rect(engine.Rect(*boxes["bleed"]), media))
    page.set_artbox(_clamp_rect(engine.Rect(*boxes["art"]), media))
