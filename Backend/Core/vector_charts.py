"""Monochrome, source-bound time series for printed assessment figures."""

from collections.abc import Sequence
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from itertools import pairwise

from reportlab.graphics.shapes import Circle, Drawing, Line, PolyLine, Rect, String
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import getAscentDescent, stringWidth

from Backend.Core.fonts import register_fonts

INK = colors.HexColor("#171717")
GRID = colors.HexColor("#c6c6c6")
SHADE = colors.HexColor("#b9b9b9")
FONT = "AQAArial"
BOLD = "AQAArial-Bold"
register_fonts(FONT, BOLD)


def chart_ticks(low: Decimal, high: Decimal, *, bars: bool = False) -> list[Decimal]:
    """Snap the axis to an exact decimal step, including both extrema."""
    if low > high:
        raise ValueError("Chart extrema are reversed")
    if bars:
        if low < 0:
            raise ValueError("Index bars require non-negative values")
        low, high = Decimal(0), max(Decimal(1), high)
    elif low == high:
        low -= 1
        high += 1
    target = (high - low) / 5
    unit = Decimal(1).scaleb(target.adjusted())
    step = next(s * unit for s in (1, 2, Decimal("2.5"), 5, 10) if s * unit >= target)
    first = int((low / step).to_integral_value(rounding=ROUND_FLOOR))
    last = int((high / step).to_integral_value(rounding=ROUND_CEILING))
    return [step * i for i in range(first, last + 1)]


def _bounds(label: String) -> tuple[float, float, float, float]:
    width = stringWidth(label.text, label.fontName, label.fontSize)
    left = label.x - width * {"start": 0, "middle": 0.5, "end": 1}[label.textAnchor]
    ascent, descent = getAscentDescent(label.fontName, label.fontSize)
    return left, label.y + descent, left + width, label.y + ascent


def _finish(drawing: Drawing, labels: list[String]) -> Drawing:
    """Check actual glyph metrics and emit PDF text in visual reading order."""
    placed: list[tuple[float, float, float, float]] = []
    for label in sorted(labels, key=lambda node: (-node.y, node.x)):
        left, bottom, right, top = _bounds(label)
        if not (
            0 <= left < right <= drawing.width and 0 <= bottom < top <= drawing.height
        ):
            raise ValueError(f"Chart label outside figure: {label.text!r}")
        for x0, y0, x1, y1 in placed:
            if (
                min(right, x1) > max(left, x0) - 1
                and min(top, y1) > max(bottom, y0) - 1
            ):
                raise ValueError(f"Overlapping chart label: {label.text!r}")
        placed.append((left, bottom, right, top))
        drawing.add(label)
    return drawing


def curve_height(
    points: Sequence[tuple[float, float]], left: float, right: float
) -> float:
    """Highest point of an ascending-x polyline under the full label width."""
    heights: list[float] = []
    for (x1, y1), (x2, y2) in pairwise(points):
        lo, hi = max(left, x1), min(right, x2)
        if lo <= hi:
            heights.extend(y1 + (p - x1) / (x2 - x1) * (y2 - y1) for p in (lo, hi))
    return max(heights)


def _point_label(
    points: list[tuple[float, float]], index: int, value: Decimal
) -> String:
    # The curve can rise sharply on either side of the labelled point.
    # Measure both ends of each segment under the complete label.
    x, y = points[index]
    anchor, shift = (
        ("start", 4)
        if index == 0
        else ("end", -4)
        if index == len(points) - 1
        else ("middle", 0)
    )
    label = String(
        x + shift, 0, f"{value:.1f}", fontName=FONT, fontSize=8, textAnchor=anchor
    )
    left, descent, right, _ = _bounds(label)
    label.y = max(y, curve_height(points, left, right)) + label.fontSize / 2 - descent
    return label


def _sample(drawing: Drawing, x: float, y: float, second: bool) -> None:
    if second:
        drawing.add(Circle(x, y, 2.4, strokeColor=INK, fillColor=colors.white))
    else:
        drawing.add(Rect(x - 2, y - 2, 4, 4, strokeColor=INK, fillColor=INK))


def _values(values: Sequence[float | Decimal], count: int) -> list[Decimal]:
    if len(values) != count:
        raise ValueError("Each chart series must have exactly one value per period")
    result = []
    for value in values:
        if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
            raise ValueError("Chart values must be numeric")
        number = Decimal(str(value))
        if (
            not number.is_finite()
            or abs(number) > 10**9
            or int(number.normalize().as_tuple().exponent) < -6
        ):
            raise ValueError("Chart value outside printable numeric range")
        result.append(number)
    return result


def time_series_chart(
    title: str,
    periods: Sequence[str],
    series: Sequence[Sequence[float | Decimal]],
    *,
    height: float,
    legend: Sequence[str] = (),
    caption: str = "",
    bar_labels: tuple[bool, bool] | None = None,
    title_size: int = 9,
) -> Drawing:
    """Draw labelled readings, keyed curves, or a zero-based pair of index bars."""
    bars = bar_labels is not None
    if bar_labels is not None and len(bar_labels) != 2:
        raise ValueError("Specify the printed labels for both bar series")
    if not 2 <= len(periods) <= 12 or len(set(periods)) != len(periods):
        raise ValueError("Chart requires 2 to 12 distinct periods")
    if len(series) not in (1, 2) or (bars and len(series) != 2):
        raise ValueError("Unsupported chart series count")
    if (legend or len(series) == 2) and (
        len(legend) != len(series) or len(set(legend)) != len(legend)
    ):
        raise ValueError("Each chart series requires a distinct legend label")
    if any(
        not isinstance(s, str) or not s.strip() or not s.isprintable()
        for s in [title, *periods, *legend, *([caption] if caption else [])]
    ):
        raise ValueError("Chart text must be printable and non-empty")
    data = [_values(row, len(periods)) for row in series]
    for i, row in enumerate(data):
        labelled = bar_labels[i] if bar_labels else not legend
        if labelled and any(value != round(value, 1) for value in row):
            raise ValueError("Printed operands must be exact to one decimal place")

    ticks = chart_ticks(min(map(min, data)), max(map(max, data)), bars=bars)
    drawing = Drawing(165 * mm, height)
    left, right = 38, drawing.width - 22
    bottom = 38 if legend else 22
    heading = height - 14
    labels = []
    if caption:
        labels.append(String(left, heading, caption, fontName=BOLD, fontSize=9))
        heading -= 14
    labels.append(String(left, heading, title, fontName=BOLD, fontSize=title_size))
    top = heading - (12 if legend and not bars else 20)

    def ordinate(value: Decimal) -> float:
        return bottom + float((value - ticks[0]) / (ticks[-1] - ticks[0])) * (
            top - bottom
        )

    for tick in ticks:
        y = ordinate(tick)
        drawing.add(Line(left - 3, y, right, y, strokeColor=GRID, strokeWidth=0.4))
        labels.append(
            String(
                left - 6,
                y - 2.5,
                format(tick.normalize(), "f"),
                fontName=FONT,
                fontSize=8,
                textAnchor="end",
            )
        )
    drawing.add(Line(left, bottom, left, top, strokeColor=INK, strokeWidth=0.8))
    drawing.add(Line(left, bottom, right, bottom, strokeColor=INK, strokeWidth=0.8))

    step = (
        (right - left) / len(periods)
        if bars
        else (right - left - 12) / (len(periods) - 1)
    )
    centres = [left + (step / 2 if bars else 6) + step * i for i in range(len(periods))]
    for x, period in zip(centres, periods, strict=True):
        labels.append(
            String(
                x, bottom - 13, period, fontName=FONT, fontSize=8, textAnchor="middle"
            )
        )
    for i, row in enumerate(data):
        points = [(x, ordinate(v)) for x, v in zip(centres, row, strict=True)]
        key = left + i * (right - left) / 2
        if bar_labels:
            fill = INK if i else SHADE
            bar_width = min(28, step * 0.26)
            drawing.add(
                Rect(key, 6, 12, 7, fillColor=fill, strokeColor=INK, strokeWidth=0.5)
            )
            for (x, y), value in zip(points, row, strict=True):
                drawing.add(
                    Rect(
                        x + (1 if i else -bar_width - 1),
                        bottom,
                        bar_width,
                        y - bottom,
                        fillColor=fill,
                        strokeColor=INK,
                        strokeWidth=0.4,
                    )
                )
                if bar_labels[i]:
                    text = f"{value:.1f}"
                    shift = max(1 + bar_width / 2, 2 + stringWidth(text, FONT, 8) / 2)
                    labels.append(
                        String(
                            x + (shift if i else -shift),
                            y + 5,
                            text,
                            fontName=FONT,
                            fontSize=8,
                            textAnchor="middle",
                        )
                    )
        else:
            style = dict(
                strokeColor=INK, strokeWidth=1.2, strokeDashArray=[5, 3] if i else None
            )
            drawing.add(PolyLine([p for point in points for p in point], **style))
            for index, (x, y) in enumerate(points):
                _sample(drawing, x, y, bool(i))
                if not legend:
                    labels.append(_point_label(points, index, row[index]))
            if legend:
                drawing.add(Line(key, 10, key + 22, 10, **style))
                _sample(drawing, key + 11, 10, bool(i))
        if legend:
            labels.append(
                String(
                    key + (17 if bars else 27), 7, legend[i], fontName=FONT, fontSize=8
                )
            )
    return _finish(drawing, labels)
