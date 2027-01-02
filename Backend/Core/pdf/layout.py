"""Preserve PDF painting order, including text hidden behind later artwork."""

from __future__ import annotations

import re
from copy import copy
from typing import TypedDict

from pdfminer.converter import PDFPageAggregator
from pdfminer.layout import LTChar, LTImage
from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager
from pdfminer.pdftypes import resolve1
from pdfminer.utils import apply_matrix_pt

from .geometry import Point, Rect


class _Character(TypedDict):
    c: str
    origin: tuple[float, float]
    bbox: Rect


class _Span(TypedDict):
    bbox: Rect
    origin: tuple[float, float]
    size: float
    font: str
    chars: list[_Character]
    text: str
    color: int


_BASE_FONT_EXTENTS = {
    "Helvetica": (1.075, 0.299),
    "Helvetica-Bold": (1.070, 0.307),
}


def _continues_block(previous: _Span, current: _Span) -> bool:
    # Join only consecutive lines of one typeface and column. In particular
    # a return to a higher baseline must remain visible to order checks.
    size = previous["size"]
    leading = current["origin"][1] - previous["origin"][1]
    if (
        previous["font"] != current["font"]
        or abs(size - current["size"]) > 0.1
        or not 0.9 * size <= leading <= 1.4 * size
        or size <= 0
    ):
        return False
    a, b = previous["bbox"], current["bbox"]
    return (
        abs(a.x0 - b.x0) < 0.5
        or abs(a.x1 - b.x1) < 0.5
        or abs((a.x0 + a.x1) - (b.x0 + b.x1)) < 1
    )


def _text_blocks(spans):
    blocks: list[list[_Span]] = []
    lines: list[_Span] = []
    for span in spans:
        if lines and not _continues_block(lines[-1], span):
            blocks.append(lines)
            lines = []
        lines.append(span)
    if lines:
        blocks.append(lines)
    return [
        (
            *union(line["bbox"] for line in block),
            "".join(line["text"] + "\n" for line in block),
            index,
            0,
        )
        for index, block in enumerate(blocks)
    ]


def union(boxes):
    it = iter(boxes)
    result = Rect(next(it))
    for box in it:
        result.include_rect(box)
    return result


def rgb(value):
    if isinstance(value, (int, float)):
        return (value,) * 3
    if len(value) == 4:
        return tuple(1 - min(1, v + value[3]) for v in value[:3])
    return tuple(value)


class Interpreter(PDFPageInterpreter):
    device: Layout

    def init_state(self, ctm):
        super().init_state(ctm)
        self.opacity = (1, 1)
        self.alphas = []

    def do_q(self):
        super().do_q()
        self.alphas.append(self.opacity)

    def do_Q(self):
        super().do_Q()
        if self.alphas:
            self.opacity = self.alphas.pop()
        self.device.opacity = self.opacity

    def do_gs(self, name):
        states = resolve1(self.resources.get("ExtGState", {}))
        props = resolve1(states.get(name.name, {}))
        self.opacity = (
            props.get("ca", self.opacity[0]),
            props.get("CA", self.opacity[1]),
        )
        self.device.opacity = self.opacity


class Layout(PDFPageAggregator):
    def __init__(self, manager, page):
        super().__init__(manager)
        self.glyph_count = 0
        self.path_segments = 0
        self.tags: list[tuple[object, int, int]] = []
        self.operations = []
        self.images = []
        self.drawings = []
        self.traces = []
        self.spans: list[_Span] = []
        self.opacity = (1, 1)
        self.left, _, _, self.top = page.cropbox
        self.left -= page.mediabox[0]
        self.top -= page.mediabox[1]

    def box(self, bbox):
        left, bottom, right, upper = bbox
        return Rect(
            left - self.left, self.top - upper, right - self.left, self.top - bottom
        )

    def render_char(self, *args, **kwargs):
        # Bound work before the aggregator materializes the complete page.
        self.glyph_count += 1
        if self.glyph_count > 100_000:
            raise ValueError("Source text exceeds the import limit")
        return super().render_char(*args, **kwargs)

    def render_image(self, name, stream):
        if len(self.operations) >= 100_000:
            raise ValueError("PDF page has too many drawing operations")
        super().render_image(name, stream)
        im = self.cur_item._objs[-1]
        if not isinstance(im, LTImage):
            raise ValueError("Unexpected image layout element")
        box = self.box(im.bbox)
        self.images.append(dict(bbox=box, width=im.srcsize[0], height=im.srcsize[1]))
        self.operations.append(("fill-image", box))

    def paint_path(self, state, stroke, fill, evenodd, path):
        def pt(x, y):
            a, b = apply_matrix_pt(self.ctm, (x, y))
            return Point(a - self.left, self.top - b)

        self.path_segments += len(path)
        if (
            len(self.operations) >= 100_000
            or len(path) > 100_000
            or self.path_segments > 1_000_000
        ):
            raise ValueError("PDF page has too many drawing operations")
        points: list[Point] = []
        items = []
        for op, *args in path:
            current = [pt(x, y) for x, y in zip(args[::2], args[1::2], strict=True)]
            if op != "m" and current and points:
                items.append((op, points[-1], *current))
            points.extend(current)
        if not points:
            return
        xs, ys = zip(*points, strict=True)
        rect = Rect(min(xs), min(ys), max(xs), max(ys))
        if (
            len(set(xs)) == len(set(ys)) == 2
            and len(set(points)) == 4
            and path[-1][0] == "h"
        ):
            items = [("re", rect, 1)]
        self.drawings.append(
            dict(
                seqno=len(self.operations),
                type=("f" if fill else "") + ("s" if stroke else ""),
                rect=rect,
                items=items,
                width=state.linewidth,
                fill=rgb(state.ncolor) if fill else None,
                color=rgb(state.scolor) if stroke else None,
                fill_opacity=self.opacity[0],
                stroke_opacity=self.opacity[1],
            )
        )
        self.operations.append(("fill-path" if fill else "stroke-path", rect))

    def render_string(self, state, seq, ncs, graphicstate):
        start = len(self.cur_item._objs)
        super().render_string(state, seq, ncs, graphicstate)
        objects = self.cur_item._objs
        first: LTChar | None = None
        chars: list[_Character] = []
        for index in range(start, len(objects)):
            obj = objects[index]
            if not isinstance(obj, LTChar):
                raise ValueError("Unexpected text layout element")
            if index == start:
                first = obj
            origin = (obj.matrix[4] - self.left, self.top - obj.matrix[5])
            bounds = self.box(obj.bbox)
            # PDF base fonts need their full typographic extent for widget
            # clearance, not just the ink height of a particular glyph.
            extents = _BASE_FONT_EXTENTS.get(obj.fontname)
            if extents and obj.matrix[1] == obj.matrix[2] == 0:
                bounds.y0 = origin[1] - extents[0] * obj.size
                bounds.y1 = origin[1] + extents[1] * obj.size
            for c in obj.get_text():
                chars.append(dict(c=c, origin=origin, bbox=bounds))
        if first is None or not chars:
            return
        rect = union(c["bbox"] for c in chars)
        color = rgb(graphicstate.ncolor)
        size = (
            abs(state.fontsize) * (first.matrix[2] ** 2 + first.matrix[3] ** 2) ** 0.5
        )
        span: _Span = dict(
            bbox=rect,
            origin=chars[0]["origin"],
            size=size,
            font=first.fontname.split("+")[-1],
            chars=chars,
            text="".join(c["c"] for c in chars),
            color=sum(
                round(x * 255) << shift
                for x, shift in zip(color, (16, 8, 0), strict=True)
            ),
        )
        self.spans.append(span)
        self.traces.append(
            dict(
                span,
                seqno=len(self.operations),
                type=state.render,
                opacity=self.opacity[0],
                color=color,
                chars=[(ord(c["c"]), 0, c["origin"], c["bbox"]) for c in chars],
            )
        )
        self.operations.append(
            ("ignore-text" if state.render == 3 else "fill-text", rect)
        )

    def begin_tag(self, tag, props=None):
        if len(self.tags) >= 1024:
            raise ValueError("PDF marked content nesting exceeds the import limit")
        value = props.get("ActualText") if isinstance(props, dict) else None
        self.tags.append((value, len(self.spans), len(self.drawings)))

    def end_tag(self):
        if not self.tags:
            return
        value, start, first_path = self.tags.pop()
        if (
            not isinstance(value, bytes)
            or not value.startswith(b"\xfe\xff")
            or len(value) > 6
        ):
            return
        if start + 1 != len(self.spans) or first_path == len(self.drawings):
            return
        # The CS renderer pairs a short selectable placeholder with vector
        # operators. An arbitrary ActualText value cannot replace printed prose.
        text = value.decode("utf-16-be", errors="replace")[1:]
        span = self.spans[start]
        if not (
            (text in {"⊕", "⊼", "⊽"} and span["text"] == "  ")
            or (re.fullmatch("[A-Z]̅", text) and span["text"] == text[0])
        ):
            return
        self.spans[start] = {
            **span,
            "text": text,
            "chars": [{**span["chars"][0], "bbox": span["bbox"], "c": c} for c in text],
        }

    def logical_runs(self):
        # A change of font may split one word into several painting operations.
        # Preserve the original operations for visibility and occlusion checks.
        runs: list[_Span] = []
        for span in self.spans:
            box = span["bbox"]
            if (
                runs
                and abs(runs[-1]["origin"][1] - span["origin"][1]) < 0.1
                and abs(runs[-1]["bbox"].x1 - box.x0) < 0.1
            ):
                last = runs[-1]
                last["chars"].extend(span["chars"])
                last["text"] += span["text"]
                last["bbox"].include_rect(box)
            else:
                runs.append({**span, "chars": list(span["chars"]), "bbox": Rect(box)})
        return runs

    def search(self, needle):
        if not needle:
            return []
        matches = []
        pattern = re.compile(re.escape(needle), re.I)
        for span in self.spans:
            for m in pattern.finditer(span["text"]):
                matches.append(
                    union(c["bbox"] for c in span["chars"][m.start() : m.end()])
                )
        return matches

    def text(self, mode, sort, clip):
        spans = self.spans if mode in ("dict", "rawdict") else self.logical_runs()
        if clip:
            original = spans
            spans = []
            for span in original:
                chars = [c for c in span["chars"] if clip.contains(c["bbox"])]
                if chars:
                    spans.append(
                        {
                            **span,
                            "chars": chars,
                            "text": "".join(c["c"] for c in chars),
                            "bbox": union(c["bbox"] for c in chars),
                        }
                    )
        if sort:
            spans = sorted(spans, key=lambda s: (round(s["origin"][1]), s["bbox"].x0))
        if mode == "words":
            return [
                (
                    *union(c["bbox"] for c in s["chars"][m.start() : m.end()]),
                    m.group(),
                    i,
                    0,
                    j,
                )
                for i, s in enumerate(spans)
                for j, m in enumerate(re.finditer(r"\S+", s["text"]))
            ]
        if mode == "blocks":
            return _text_blocks(spans)
        if mode in ("dict", "rawdict"):
            return {
                "blocks": [
                    dict(
                        type=0, bbox=s["bbox"], lines=[dict(bbox=s["bbox"], spans=[s])]
                    )
                    for s in spans
                ]
            }
        return "".join(s["text"] + "\n" for s in spans)


def inspect_page(page, manager: PDFResourceManager) -> Layout:
    page = copy(page)
    page.rotate = 0
    device = Layout(manager, page)
    Interpreter(manager, device).process_page(page)
    return device
