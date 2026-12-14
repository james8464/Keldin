from decimal import Decimal
from itertools import pairwise

import pytest
from reportlab.graphics.shapes import Circle, Line, PolyLine, Rect, String
from reportlab.lib.units import mm

from Backend.Core.vector_charts import curve_height, time_series_chart


def _nodes(drawing, kind):
    return [shape for shape in drawing.contents if isinstance(shape, kind)]


@pytest.mark.parametrize(
    "values",
    [
        [98.6, 98.7, 98.8, 98.9, 99.0],
        [73.1, 120.5, 76.2, 114, 88],
        [88, 88, 88, 88, 88],
        [-2.7, -1.7, 1.6, 5.7, 2.2],
    ],
)
def test_ticks_are_exact_and_locate_source_values(values):
    years = [str(2020 + i) for i in range(len(values))]
    chart = time_series_chart("Activity index", years, [values], height=45 * mm)
    labels = _nodes(chart, String)
    assert labels == sorted(labels, key=lambda node: (-node.y, node.x))
    ticks = sorted((node.y + 2.5, Decimal(node.text)) for node in labels if node.x < 38)
    assert len(ticks) >= 3
    assert len({b - a for (_, a), (_, b) in pairwise(ticks)}) == 1
    (begin, low), (end, high) = ticks[0], ticks[-1]
    assert low < high
    curve = _nodes(chart, PolyLine)[0]
    for y, value in zip(curve.points[1::2], values, strict=True):
        reading = float(low) + (y - begin) * float(high - low) / (end - begin)
        assert reading == pytest.approx(value)
        assert begin <= y <= end


def test_label_clearance_checks_the_full_curve_segment():
    points = [(10, 50), (25, 2), (40, 100)]
    assert curve_height(points, 21, 32) == pytest.approx(2 + 98 * 7 / 15)
    assert curve_height(points, 10, 18) == 50


def test_both_legend_samples_match_their_curve_and_symbol():
    drawing = time_series_chart(
        "Transport costs",
        ["2023", "2024", "2025"],
        [[202, 205, 206], [201, 203, 208]],
        legend=["Passenger fares", "Rail freight"],
        height=66 * mm,
        caption="Fig. 2.1",
    )
    keys = [shape for shape in _nodes(drawing, Line) if shape.y1 == shape.y2 == 10]
    curves = _nodes(drawing, PolyLine)
    assert [curve.strokeDashArray for curve in curves] == [None, [5, 3]]
    for key, curve in zip(keys, curves, strict=True):
        assert key.strokeDashArray == curve.strokeDashArray
        assert key.strokeColor == curve.strokeColor
    assert len(_nodes(drawing, Circle)) == 4
    assert len(_nodes(drawing, Rect)) == 4


def test_business_bars_print_sales_and_use_the_same_zero_based_scale():
    chart = time_series_chart(
        "Index values",
        ["2022", "2023"],
        [[545.4, 540], [101, 100]],
        legend=["Market", "Business"],
        bar_labels=(False, True),
        height=64 * mm,
    )
    labels = [node.text for node in _nodes(chart, String)]
    assert "101.0" in labels and "100.0" in labels
    assert "545.4" not in labels
    bars = [node for node in _nodes(chart, Rect) if node.y > 15]
    assert len(bars) == 4 and len({node.y for node in bars}) == 1
    assert bars[0].height == pytest.approx(bars[2].height * 5.4)
    assert bars[1].height == pytest.approx(bars[3].height * 5.4)


@pytest.mark.parametrize(
    ("periods", "series", "legend", "message"),
    [
        (["a", "a"], [[1, 2]], [], "distinct periods"),
        (["a", "b"], [[2]], [], "one value"),
        (["a", "b"], [[1, float("inf")]], [], "printable numeric"),
        (["a", "b"], [[1, float("nan")]], [], "printable numeric"),
        (["a", "b"], [[1, True]], [], "numeric"),
        (["a", "b"], [[1, 1.11]], [], "one decimal"),
        (["a", "b"], [[1, 2], [3, 5]], [], "legend"),
        (["a", "b"], [[1, 2], [3, 5]], ["x", "x"], "legend"),
        (["a", "b"], [[1, 2]] * 3, ["a", "b", "c"], "series count"),
        (["a", "b"], [[1, 2], [3, 5]], ["x", " "], "non-empty"),
        (["a", "b" * 60], [[1, 2]], [], "outside figure"),
        (["a", "B" * 22, "C" * 22, "d", "e"], [[1, 2, 3, 4, 5]], [], "Overlapping"),
    ],
)
def test_unprintable_or_inconsistent_source_cannot_render(
    periods, series, legend, message
):
    with pytest.raises(ValueError, match=message):
        time_series_chart("Activity", periods, series, legend=legend, height=60 * mm)
