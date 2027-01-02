"""Candidate-visible chart labels and source booklet rows."""

import random
from dataclasses import dataclass

from Backend.Core.business_scheme_content import (
    BUSINESS_CASE_SOURCE_REVISION,
    BUSINESS_PAPER_THREE_RESEARCH_REVISIONS,
    BUSINESS_PAPER_TWO_MARKET_SERIES,
    BUSINESS_PAPER_TWO_VOLUME,
)
from Backend.Core.exam_blueprints import GeneratedOption
from Backend.Core.subjects.selected_response import SelectedResponseContract


@dataclass(frozen=True)
class BreakEvenFigure:
    maximum_output: float
    maximum_value: float
    lines: tuple[tuple[str, float, float], ...]
    intersections: tuple[tuple[str, float, float], ...]

    @classmethod
    def from_contract(cls, contract: SelectedResponseContract) -> "BreakEvenFigure":
        values = {key: float(value) for key, value in contract.inputs.items()}
        before = values["fixed_cost_before"] / (
            values["price_before"] - values["variable_cost_before"]
        )
        after = values["fixed_cost_after"] / (
            values["price_after"] - values["variable_cost_after"]
        )
        maximum_output = max(before, after) * 1.35
        lines = (
            ("TR1", 0.0, values["price_before"]),
            ("TC1", values["fixed_cost_before"], values["variable_cost_before"]),
            ("TR2", 0.0, values["price_after"]),
            ("TC2", values["fixed_cost_after"], values["variable_cost_after"]),
        )
        return cls(
            maximum_output,
            max(start + rate * maximum_output for _, start, rate in lines),
            lines,
            (
                ("M", before, values["price_before"] * before),
                ("N", after, values["price_after"] * after),
            ),
        )

    def review_context(self) -> tuple[str, ...]:
        return (
            "Figure 1: change in the break-even point (unscaled axes). Positions "
            "below are relative to the visible graph, not printed monetary amounts.",
            "Horizontal: Output. Vertical: Costs / revenue.",
            *(
                f"{label}: left height {start / self.maximum_value:.3g}; "
                f"right height {(start + rate * self.maximum_output) / self.maximum_value:.3g}"
                for label, start, rate in self.lines
            ),
            *(
                f"{label}: horizontal {output / self.maximum_output:.3g}; "
                f"vertical {amount / self.maximum_value:.3g}"
                for label, output, amount in self.intersections
            ),
        )


def index_series(rng: random.Random) -> list[float]:
    values = [float(rng.randint(72, 126))]
    for _ in range(4):
        values.append(round(values[-1] * (1 + rng.randint(-8, 14) / 100), 1))
    return values


# Each extract has its own five-year index and two historical percentage
# measures. No series depends on a conclusion in the marking guidance.
_SYNOPTIC_FIGURES = {
    1: ("Advertising spend", ("Online orders", 32, 55), ("Repeat customers", 41, 63)),
    2: (
        "Output per hour",
        ("Employee engagement", 52, 72),
        ("Capacity utilisation", 65, 85),
    ),
    3: ("Retained profit", ("Gearing", 24, 42), ("Fixed-rate debt", 21, 39)),
    4: (
        "Market sales volume",
        ("Market sales online", 23, 44),
        ("Recycled packaging", 20, 45),
    ),
    5: (
        "Delivery mileage",
        ("Staff on fixed hours", 45, 65),
        ("Dividend payout ratio", 15, 40),
    ),
    6: ("Orders received", ("Seasonal staff", 8, 18), ("Orders subcontracted", 3, 12)),
}


def _research_case(option: GeneratedOption) -> bool:
    return bool(option.questions) and (
        option.questions[0].authoring_context.get(BUSINESS_CASE_SOURCE_REVISION)
        in BUSINESS_PAPER_THREE_RESEARCH_REVISIONS
    )


def source_chart_title(option: GeneratedOption, extract: int) -> str:
    if extract and _research_case(option):
        return f"{_SYNOPTIC_FIGURES[extract][0]} index (2020 = 100)"
    return option.chart_title


def chart_values(option: GeneratedOption, extract: int = 0) -> list[float]:
    if not extract:
        return list(option.chart_values)
    if _research_case(option):
        if extract == 1:
            return list(option.chart_values)
        # Use only public case inputs so saved packages reproduce every chart.
        seed = f"chart:{extract}:{option.title}:{option.chart_values}"
        return index_series(random.Random(seed))
    multiplier = 1 + (extract - 1) * 0.03
    return [round(value * multiplier, 1) for value in option.chart_values]


def printed_points(
    option: GeneratedOption, values: list[float]
) -> tuple[tuple[str, str], ...]:
    return tuple(
        (label, f"{value:.1f}")
        for label, value in zip(option.chart_labels, values, strict=True)
    )


def grouped_chart_title(title: str) -> str:
    return f"Market value and {title} sales (index values)"


# Five annual observations for the 2021 to 2025 case. Endpoints are far enough
# apart that a business trend cannot rule out every market scenario.
_MARKET_INDICES = (
    (100.0, 94.5, 96.0, 88.5, 84.0),
    (100.0, 98.0, 102.5, 97.5, 99.0),
    (100.0, 105.5, 104.0, 109.0, 114.0),
    (100.0, 108.0, 117.5, 115.0, 129.0),
)


def market_chart_values(option: GeneratedOption) -> list[float]:
    """Keep the market distractor distinct from the assessed sales growth."""
    if not option.questions:
        raise ValueError("Grouped market chart requires a case question")
    revision = option.questions[0].authoring_context.get(BUSINESS_CASE_SOURCE_REVISION)
    sales = option.chart_values
    if revision not in (BUSINESS_PAPER_TWO_MARKET_SERIES, BUSINESS_PAPER_TWO_VOLUME):
        # Historical package evidence includes the original plotted values.
        return [round(value * 5.4, 1) for value in sales]

    if len(sales) != 5 or not all(0 < value <= 10**13 for value in sales):
        raise ValueError("Expected five positive business sales indices")
    sales_index = 100 * sales[-1] / sales[0]
    eligible = [
        series for series in _MARKET_INDICES if abs(series[-1] - sales_index) >= 5
    ]
    return list(eligible[int(sales[0]) % len(eligible)])


def printed_index_chart(option: GeneratedOption, *, grouped: bool) -> dict:
    sales = {
        "label": "Business sales index",
        "values": chart_values(option),
        "values_are_labels": True,
    }
    series = [sales]
    if grouped:
        series.insert(
            0,
            {
                "label": "Market value index",
                "values": market_chart_values(option),
                "values_are_labels": False,
            },
        )
    return {
        "title": grouped_chart_title(option.title) if grouped else option.chart_title,
        "years": list(option.chart_labels),
        "series": series,
    }


def source_table_rows(option: GeneratedOption, index: int) -> list[list[str]]:
    values = chart_values(option, index)
    if _research_case(option):
        measure, first, second = _SYNOPTIC_FIGURES[index]
        rng = random.Random(f"table:{index}:{option.title}:{option.chart_values}")
        rows = [
            ["Measure", *option.chart_labels[-3:]],
            [f"{measure} index", *(f"{value:.1f}" for value in values[-3:])],
        ]
        for label, low, high in (first, second):
            rows.append([label, *(f"{rng.randint(low, high)}%" for _ in range(3))])
        return rows
    return [
        ["Measure", "2023", "2024", "2025"],
        ["Performance index", *(f"{value:.1f}" for value in values[2:5])],
        ["Employee engagement", f"{54 + index}%", f"{57 + index}%", f"{59 + index}%"],
        ["Capacity utilisation", f"{68 + index}%", f"{72 + index}%", f"{70 + index}%"],
    ]
