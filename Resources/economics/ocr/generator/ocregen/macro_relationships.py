"""Original quantitative stimulus and credit for the OCR macroeconomics opening."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from Backend.Core.exam_blueprints import MarkSchemePoint

OUTPUT = "Real output per head"
CONSUMPTION = "Real household consumption per head"


@dataclass(frozen=True)
class MacroRelationships:
    output: tuple[float, ...]
    case: int

    def figure(self) -> dict:
        # Keep the existing calculation inputs. Vary whether the other measure
        # supports the usual relationship without shifting any later RNG draws.
        directions = (Decimal("0.75"), Decimal("-0.55"), Decimal("0"))
        scale = directions[self.case % len(directions)]
        start = Decimal(str(self.output[0]))
        consumption = [
            float(round(100 + (Decimal(str(value)) - start) * scale, 1))
            for value in self.output
        ]
        return {
            "number": "1",
            "title": "Real output and household consumption per head (indices)",
            "labels": [str(2021 + index) for index in range(len(self.output))],
            "series": [
                {"label": OUTPUT, "values": list(self.output)},
                {"label": CONSUMPTION, "values": consumption},
            ],
            "units": "index points",
        }

    def table(self) -> dict:
        offset = self.case % 13
        exception = 2 + self.case % 2
        return {
            "title": "Table 1: Capital and productivity in five areas",
            "number": "1",
            "headings": [
                "Area",
                "Capital per worker (£000)",
                "Output per hour (£)",
            ],
            "rows": [
                [
                    chr(65 + index),
                    32 + offset + index * 6,
                    20 + offset + index * 4 - (9 if index == exception else 0),
                ]
                for index in range(5)
            ],
        }

    def figure_credit(self, figure: dict) -> tuple[str, list[MarkSchemePoint]]:
        first, *_, last = figure["labels"]
        output, consumption = (series["values"] for series in figure["series"])
        change = (output[-1] - output[0]) * (consumption[-1] - consumption[0])
        judgement = (
            "The indices move in the same direction overall, as expected."
            if change > 0
            else "The indices move in opposite directions overall, contrary to the expected positive relationship."
            if change < 0
            else "At least one index ends unchanged, so the endpoints do not demonstrate the expected positive relationship."
        )
        return (
            f"Explain whether Figure 1 shows the expected relationship between real output per head "
            f"and real household consumption per head from {first} to {last}. "
            "Use the figures.",
            [
                _point(judgement, "AO1"),
                _point(
                    "Higher real output per head is usually associated with higher real "
                    "incomes, allowing households to spend more in real terms.",
                    "AO1",
                ),
                _point(
                    f"Figure 1: output moves from {output[0]:g} to {output[-1]:g}, while "
                    f"consumption moves from {consumption[0]:g} to {consumption[-1]:g}. "
                    "Relate both movements to the judgement.",
                    "AO2",
                ),
            ],
        )

    def table_credit(self, table: dict) -> tuple[str, list[MarkSchemePoint]]:
        first, *_, last = table["rows"]
        exception_index = 2 + self.case % 2
        previous, exception = table["rows"][exception_index - 1 : exception_index + 1]
        return (
            "Using Table 1, explain the relationship between capital per worker and "
            "output per hour. Use figures to support the overall pattern and identify an exception.",
            [
                _point("The overall relationship is positive, but not uniform.", "AO1"),
                _point(
                    "More or better equipment can let workers produce more in the same "
                    "time, raising output per hour.",
                    "AO1",
                ),
                _point(
                    f"Table 1: area {first[0]} has £{first[1]}000 of capital per worker "
                    f"and £{first[2]} of output per hour; area {last[0]} has £{last[1]}000 "
                    f"and £{last[2]} respectively. Credit an equivalent supporting comparison.",
                    "AO2",
                ),
                _point(
                    f"Area {exception[0]} has more capital per worker than area {previous[0]} "
                    f"(£{exception[1]}000 against £{previous[1]}000), but lower output per hour "
                    f"(£{exception[2]} against £{previous[2]}). Credit an equivalent exception.",
                    "AO2",
                ),
            ],
        )


def _point(text: str, objective: str) -> MarkSchemePoint:
    return MarkSchemePoint(text=text, marks=1, assessment_objective=objective)
