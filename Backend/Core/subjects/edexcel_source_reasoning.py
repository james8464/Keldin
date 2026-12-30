"""Worked reasoning for tightly specified Edexcel tasks, using printed evidence only."""

import re
import sys
from decimal import Decimal
from itertools import pairwise
from typing import NamedTuple

DATA_CHOICE_SCOPE = "edexcel-data-interpretation-v1"
INDEX_CHANGE_SCOPE = "edexcel-index-change-v1"
DIAGRAM_CHOICE_SCOPE = "edexcel-diagram-interpretation-v1"
INVESTMENT_DEMAND_SCOPE = "edexcel-investment-aggregate-demand-v1"
INVESTMENT_FALL_SCOPE = "edexcel-investment-percentage-points-v1"
PED_CHOICE_SCOPE = "edexcel-ped-relative-response-v1"
PED_SCOPE = "edexcel-ped-causal-comparison-v1"
EXPORT_SCOPE = "edexcel-sterling-export-chain-v1"
EXTERNAL_DIAGRAM_SCOPE = "edexcel-production-welfare-diagram-v1"
STERLING_SCOPE = "edexcel-sterling-chart-direction-v1"
SHUTDOWN_SCOPE = "edexcel-shutdown-cost-reasoning-v1"
SHUTDOWN_CHOICE_SCOPE = "edexcel-shutdown-cost-choice-v1"
SHUTDOWN_CHOICE = "The firm covers its variable costs but makes a loss overall"
INTERVENTION_SCOPE = "edexcel-incentives-and-spillovers-v1"
LABOUR_MARKET_SCOPE = "edexcel-specialist-labour-source-v1"
NUMERIC_TWO_MARK_SCOPE = "edexcel-source-calculation-two-mark-v1"
EXTERNAL_COST_SCOPE = "edexcel-external-cost-and-output-v1"

PED_CHOICE_STEM = (
    "Which one of the following statements is correct? Refer to the table above."
)
PED_CHOICE_ANSWER = (
    "The 16–18 group is more responsive to price changes than the adult group"
)
PED_CHOICE_DISTRACTORS = (
    "The adult group is more responsive to price changes than the 16–18 group",
    "Both age groups have perfectly price-inelastic demand",
    "Both age groups have a price elasticity of demand with absolute value 1",
)
STERLING_STEM = (
    "Which is a likely effect of the change in sterling's exchange rate "
    "from Year 1 to Year 7 shown in the chart?"
)
STERLING_EXPORT_PRICE = "Exports may become more expensive to overseas buyers"
STERLING_DISTRACTORS = (
    "Imports must become more expensive for UK consumers",
    "Inflation must always rise",
    "The current account must immediately improve",
)


class PrintedReasoning(NamedTuple):
    scope: str
    steps: list[str]
    evidence_id: str
    answer: str | None = None


def _data_choice(item: dict, source: dict, source_id: str) -> PrintedReasoning | None:
    """Read the displayed column or series before comparing with the keyed option."""
    if item.get("command_word") != "mcq" or item.get("kind") != "multiple_choice":
        return None
    choices = set(item["choices"])
    if source["kind"] == "elasticity_data_table":
        rows = source.get("rows", [])
        if (
            item.get("prompt")
            != (
                "Using the table, which one of the following goods has the largest "
                "percentage rise in demand for a 1% rise in income, other things equal?"
            )
            or len(rows) != 4
            or rows[0] != ["Good", "PED", "YED"]
            or any(
                len(row) != 3
                or not row[0].strip()
                or not re.fullmatch(r"[0-9]{1,8}(?:[.][0-9]{1,8})?", row[2])
                for row in rows[1:]
            )
        ):
            return None
        rates = {name: Decimal(yed) for name, _, yed in rows[1:]}
        if choices != {*rates, "All three have the same percentage rise"}:
            return None
        highest = max(rates.values())
        goods = [name for name, rate in rates.items() if rate == highest]
        if highest <= 0 or len(goods) != 1:
            return None
        answer = goods[0]
        step = f"For a 1% rise in income, {answer} has the largest YED ({highest})."
    else:
        values = source.get("values")
        answer = "The current account was in deficit in every year shown"
        if (
            item.get("prompt")
            != "With reference to the chart above, which one of the following is correct?"
            or choices
            != {
                answer,
                "The current account deficit widened in every year shown",
                "The current account was in surplus in the final year shown",
                "The current account balance was positive in every year shown",
            }
            or source.get("unit") != "%"
            or source.get("y_label") != "% GDP"
            or source.get("x_label") != "Year"
            or source.get("point_labels") != [f"Year {year}" for year in range(1, 11)]
            or not isinstance(values, list)
            or len(values) != 10
            or not all(
                type(v) in (int, float)
                and -sys.float_info.max <= v < 0
                and round(v, 1) == v
                for v in values
            )
            or not any(a < b for a, b in pairwise(values))
        ):
            return None
        step = "All ten readings are below zero, so each year has a deficit. The deficit narrows in at least one interval."
    return PrintedReasoning(DATA_CHOICE_SCOPE, [step], source_id, answer)


def _source_choice(item: dict, source: dict, source_id: str) -> PrintedReasoning | None:
    """Derive a single answer from the candidate's view, independently of option order."""
    choices = item.get("choices")
    if (
        item.get("marks") != 1
        or not isinstance(choices, list)
        or len(choices) != 4
        or not all(isinstance(value, str) for value in choices)
        or len(set(choices)) != 4
    ):
        return None
    kind = source.get("kind")
    if kind in {"elasticity_data_table", "current_account_line_chart"}:
        return _data_choice(item, source, source_id)
    stem = item.get("prompt", "")
    if kind in {"line_graph", "index_number_chart", "data_table"}:
        if kind == "data_table":
            rows = source.get("rows")
            if (
                not isinstance(rows, list)
                or len(rows) != 4
                or not all(isinstance(row, list) and len(row) == 3 for row in rows)
                or rows[0] != ["Year", "Quantity demanded index", "Average price index"]
                or [row[0] for row in rows[1:]] != ["2021", "2022", "2023"]
                or not re.fullmatch(
                    r"Using Table \d+, which of the following is the change in the average price index between 2021 and 2023, in index points\?",
                    stem,
                )
            ):
                return None
            initial, final = rows[1][2], rows[-1][2]
        else:
            values = source.get("values")
            if (
                source.get("unit") != "index"
                or source.get("y_label") != "Index"
                or source.get("point_labels")
                != ["Year 1", "Year 2", "Year 3", "Year 4"]
                or not isinstance(values, list)
                or len(values) != 4
                or not re.fullmatch(
                    r"Using Figure \d+, which of the following is the change in the index between Year 1 and Year 4, in index points\?",
                    stem,
                )
            ):
                return None
            initial, final = values[0], values[-1]
        if not all(
            re.fullmatch(r"-?\d{1,8}(?:\.\d{1,8})?", str(x))
            for x in (initial, final, *choices)
        ):
            return None
        change = Decimal(str(final)) - Decimal(str(initial))
        matches = [option for option in choices if Decimal(option) == change]
        if len(matches) == 1:
            return PrintedReasoning(
                INDEX_CHANGE_SCOPE,
                [
                    f"The final index is {final} and the initial index is {initial}.",
                    f"The change in index points is {final} - {initial} = {change:f}.",
                ],
                source_id,
                matches[0],
            )
        return None
    diagram = source.get("diagram")
    if (
        not isinstance(diagram, dict)
        or diagram.get("version") != "edexcel-stimulus-figures-v1"
    ):
        return None
    relationships = diagram.get("relationships")
    if (
        kind == "poverty_trap_diagram"
        and stem
        == "Which policy would most directly break the link between low saving and low investment shown in the diagram?"
        and relationships
        == [
            "Low income -> low savings -> low investment -> low productivity -> low income"
        ]
        and set(choices)
        == {
            "Guaranteeing a higher price for crops",
            "Reducing income tax on farm workers",
            "Training workers in harvesting techniques",
            "Providing equipment loans funded by overseas lenders",
        }
    ):
        return PrintedReasoning(
            DIAGRAM_CHOICE_SCOPE,
            [
                "The diagram links low saving to low investment. External loans fund capital purchases despite a shortage of domestic deposits."
            ],
            source_id,
            "Providing equipment loans funded by overseas lenders",
        )
    if (
        kind == "phillips_curve"
        and stem
        == "As inflation rises, what happens to unemployment along the long-run Phillips curve shown?"
        and relationships
        == [
            "Unemployment is on the horizontal axis and inflation on the vertical axis. The SRPC slopes down and the dashed LRPC is vertical."
        ]
        and set(choices)
        == {
            "It remains unchanged",
            "It falls",
            "It rises",
            "It first rises and then falls",
        }
    ):
        return PrintedReasoning(
            DIAGRAM_CHOICE_SCOPE,
            [
                "Every inflation rate on the vertical long-run curve corresponds to the same unemployment rate."
            ],
            source_id,
            "It remains unchanged",
        )
    return None


def printed_reasoning(item: dict) -> PrintedReasoning | None:
    source = item.get("stimulus")
    if not isinstance(source, dict):
        return None
    stem = item.get("prompt", "")
    rows = source.get("rows", [])
    source_id = source.get("source_id")
    choices = item.get("choices", [])
    if (
        not isinstance(source_id, str)
        or not source_id.strip()
        or not isinstance(stem, str)
        or type(item.get("marks")) is not int
        or not isinstance(source.get("kind", ""), str)
        or not isinstance(source.get("source_text", ""), str)
        or not isinstance(rows, list)
        or not all(
            isinstance(row, list) and all(isinstance(cell, str) for cell in row)
            for row in rows
        )
        or not isinstance(choices, list)
        or not all(isinstance(option, str) for option in choices)
    ):
        return None
    if choice := _source_choice(item, source, source_id):
        return choice
    if source.get("kind") in {"investment_line_chart", "exchange_rate_index_chart"}:
        return _chart_reasoning(item, source, source_id)
    if item["marks"] >= 5:
        return _extract_reasoning(item, source, source_id)
    if (
        source.get("kind") == "ped_data_table"
        and len(rows) == 3
        and rows[0] == ["Age group", "PED"]
        and all(len(row) == 2 for row in rows)
        and [row[0] for row in rows[1:]] == ["16-18", "Adult"]
        and all(re.fullmatch(r"-[0-9]+(?:\.[0-9]+)?", row[1]) for row in rows[1:])
    ):
        young, adult = (Decimal(row[1]) for row in rows[1:])
        if (
            young < adult < 0
            and abs(young) != 1
            and item.get("marks") == 1
            and stem == PED_CHOICE_STEM
            and len(item.get("choices", [])) == 4
            and set(item["choices"]) == {PED_CHOICE_ANSWER, *PED_CHOICE_DISTRACTORS}
        ):
            return PrintedReasoning(
                PED_CHOICE_SCOPE,
                [
                    f"Compare absolute values: {abs(young)} exceeds {abs(adult)}, so demand from ages 16–18 is more responsive."
                ],
                source_id,
                PED_CHOICE_ANSWER,
            )
        if (
            young < adult < 0
            and item.get("marks") == 4
            and stem
            == (
                "Using the age-group coefficients above, explain why demand from "
                "16–18-year-old consumers may be more price responsive than demand from adults."
            )
        ):
            return PrintedReasoning(
                PED_SCOPE,
                [
                    f"The absolute PED is {abs(young)} for ages 16–18 and {abs(adult)} for adults.",
                    "The larger absolute PED means that quantity demanded by the younger group changes by a greater proportion for the same price change.",
                    "If young buyers have less disposable income, a price rise takes more of their budget. They may therefore cut purchases or switch to cheaper alternatives more readily.",
                ],
                source_id,
            )
    if (
        source.get("kind") == "shutdown_cost_table"
        and len(rows) == 2
        and rows[0] == ["Output", "Price", "AVC", "AC"]
        and len(rows[1]) == 4
        and all(re.fullmatch(r"£?[0-9]+(?:\.[0-9]+)?", cell) for cell in rows[1])
    ):
        output, price, avc, ac = (Decimal(cell.removeprefix("£")) for cell in rows[1])
        if output > 0 and 0 < avc < price < ac:
            comparison = f"At £{price:g}, price exceeds AVC of £{avc:g} but is below AC of £{ac:g}."
            if (
                item.get("marks") == 1
                and stem
                == "Which one of the following is most likely to be correct? Refer to the table above."
                and len(item.get("choices", [])) == 4
                and set(item["choices"])
                == {
                    SHUTDOWN_CHOICE,
                    "The firm earns supernormal profit",
                    "Total revenue is zero",
                    "Average variable cost exceeds price by £18",
                }
            ):
                return PrintedReasoning(
                    SHUTDOWN_CHOICE_SCOPE, [comparison], source_id, SHUTDOWN_CHOICE
                )
            if (
                item.get("marks") == 4
                and stem
                == f"Using the table, explain why producing {output:g} units reduces the firm's short-run loss compared with shutting down."
            ):
                loss = output * (ac - price)
                fixed_cost = output * (ac - avc)
                return PrintedReasoning(
                    SHUTDOWN_SCOPE,
                    [
                        comparison,
                        f"Production contributes £{price - avc:g} per unit towards fixed costs. At output {output:g}, the operating loss is £{loss:,} compared with fixed costs of £{fixed_cost:,} if the firm shuts down.",
                        "Fixed costs remain payable on shutdown, so covering part of them through production reduces the short-run loss.",
                    ],
                    source_id,
                )
    if (
        item.get("marks") == 4
        and stem
        == "Draw a negative production externality diagram showing market output, socially efficient output and welfare loss."
        and source.get("kind") == "context_extract"
        and source.get("candidate_draws_diagram") is True
        and source.get("source_text")
        == "In this illustrative scenario, production imposes a cost on people outside the market transaction."
        and not item.get("choices")
    ):
        return PrintedReasoning(
            EXTERNAL_DIAGRAM_SCOPE,
            [
                "Label output and marginal costs and benefits. With no consumption spillover, MSB coincides with MPB.",
                "The cost imposed on third parties places MSC above MPC.",
                "Market output at MPB = MPC exceeds efficient output at MSB = MSC.",
                "Shade the welfare loss between MSC and MSB from efficient to market output.",
            ],
            source_id,
        )
    return None


def _chart_reasoning(
    item: dict, source: dict, source_id: str
) -> PrintedReasoning | None:
    stem = item.get("prompt", "")
    values = source.get("values", [])
    if (
        source.get("kind") == "investment_line_chart"
        and source.get("y_label") == "% GDP"
        and source.get("x_label") == "Quarter"
        and source.get("unit") == "%"
        and source.get("point_labels") == [f"Quarter {i}" for i in range(1, 12)]
        and isinstance(values, list)
        and len(values) == 11
        and all(type(v) in (int, float) and 0 <= v <= 100 for v in values)
    ):
        # Bind printed labels to values once for both parts. Reading parallel
        # arrays by position was unreliable even when the arithmetic was right.
        series = dict(zip(source["point_labels"], values, strict=True))
        first, last = (Decimal(str(series[q])) for q in ("Quarter 4", "Quarter 7"))
        if first <= last or any(x != x.quantize(Decimal("0.1")) for x in (first, last)):
            return None
        reading = f"Read Quarter 4 as {first}% of GDP and Quarter 7 as {last}% of GDP."
        choices = item.get("choices")
        if (
            item.get("marks") == 4
            and not choices
            and item.get("kind") == "investment_line_chart"
            and stem
            == (
                "Using Quarter 4 and Quarter 7, explain how the fall in investment as a share of "
                "GDP would affect aggregate demand if GDP and other components remained unchanged."
            )
        ):
            return PrintedReasoning(
                INVESTMENT_DEMAND_SCOPE,
                [
                    reading,
                    "At unchanged GDP the lower investment share means less spending on capital goods, a component of aggregate demand.",
                    "Other components unchanged, planned expenditure falls at each price level, shifting aggregate demand to the left.",
                ],
                source_id,
            )
        if (
            item.get("marks") != 1
            or item.get("kind") != "multiple_choice"
            or stem
            != (
                "What is the fall in investment as a share of GDP from Quarter 4 "
                "to Quarter 7, in percentage points?"
            )
            or not isinstance(choices, list)
            or len(choices) != 4
            or not all(
                isinstance(c, str)
                and re.fullmatch(r"-?[0-9]+\.[0-9] percentage points", c)
                for c in choices
            )
            or len({Decimal(c.split()[0]) for c in choices}) != 4
        ):
            return None
        answer = f"{first - last:.1f} percentage points"
        if answer in choices:
            return PrintedReasoning(
                INVESTMENT_FALL_SCOPE,
                [
                    reading,
                    f"Subtract the later share from the earlier share: {first} − {last} = {answer}.",
                ],
                source_id,
                answer,
            )
    if (
        source.get("kind") != "exchange_rate_index_chart"
        or source.get("point_labels") != [f"Year {i}" for i in range(1, 8)]
        or not isinstance(values, list)
        or len(values) != 7
        or not all(
            type(v) in (int, float) and v > 0 and v <= sys.float_info.max
            for v in values
        )
        or values[-1] <= values[0]
    ):
        return None
    if (
        item.get("marks") == 2
        and stem
        == "Explain one likely effect of the change in the exchange rate index on exporters."
        and source.get("source_text")
        == "The chart tracks sterling's exchange rate against a basket of currencies. A higher index means a stronger pound."
        and not item.get("choices")
    ):
        return PrintedReasoning(
            EXPORT_SCOPE,
            [
                f"The rise from {values[0]:g} to {values[-1]:g} indicates appreciation. At unchanged sterling prices, UK exports cost more in foreign currency.",
                "Higher overseas prices reduce quantity demanded, other things equal. The extent of the fall in sales depends on price elasticity of demand.",
            ],
            source_id,
        )
    if (
        stem == STERLING_STEM
        and item.get("marks") == 1
        and len(item.get("choices", [])) == 4
        and set(item["choices"]) == {STERLING_EXPORT_PRICE, *STERLING_DISTRACTORS}
    ):
        start, end = source["values"][::6]
        return PrintedReasoning(
            STERLING_SCOPE,
            [
                f"The index rises from {start:g} to {end:g}, indicating appreciation. At unchanged sterling prices, overseas buyers pay more in their currency.",
            ],
            source_id,
            STERLING_EXPORT_PRICE,
        )
    return None


def _external_cost(stem: str, source: dict, source_id: str) -> PrintedReasoning | None:
    reference, _, task = stem.partition(", ")
    if reference not in {
        "With reference to Figure 1 and Extract A",
        "With reference to Figure 3 and Extract D",
    } or not re.fullmatch(
        r"explain how a negative production externality from (?:discharging|releasing) "
        r"untreated chemical waste affects market output and economic welfare\.",
        task,
    ):
        return None
    figure, label = reference.removeprefix("With reference to ").split(" and ")
    extract = source.get("source_text", "")
    rows = source.get("rows", [])
    if (
        len(rows) != 4
        or any(len(row) != 2 for row in rows)
        or [row[0] for row in rows]
        != [
            "Indicator",
            "Market output (million doses)",
            "Socially efficient output (million doses)",
            "External marginal cost per dose",
        ]
    ):
        return None
    _, (_, market), (_, efficient), (_, cost) = rows
    if not (
        re.fullmatch(r"[1-9][0-9]{0,8}", market)
        and re.fullmatch(r"[1-9][0-9]{0,8}", efficient)
        and int(market) > int(efficient)
        and re.fullmatch(r"£[1-9][0-9]*", cost)
        and extract.startswith(f"{figure} compares pharmaceutical output ")
        and f"The private market produced {market} million doses." in extract
        and f"marginal social cost, was {efficient} million doses." in extract
        and f"{label} reports that some producers discharged untreated chemical waste."
        in extract
        and f"health cost of {cost} per dose." in extract
        and "Producers did not pay this cost" in extract
    ):
        return None
    return PrintedReasoning(
        EXTERNAL_COST_SCOPE,
        [
            f"{figure} shows output of {market} million doses against the efficient {efficient} million, an excess of {int(market) - int(efficient)} million.",
            f"{label} reports an unpaid third-party clean-up and health cost of {cost} per dose. This makes marginal social cost greater than marginal private cost.",
            "Producers use private cost, so beyond the efficient output they produce units whose marginal social cost exceeds marginal social benefit. Those extra units cause a deadweight welfare loss.",
        ],
        source_id,
    )


def specialist_labour_measures(extract: str) -> tuple[str, str, str, str, str] | None:
    """Read the extract label, vacancy growth, duration, pay growth and turnover."""
    measures = re.match(
        r"Extract ([AE]) reports that unfilled specialist vacancies in healthcare and "
        r"pharmaceuticals rose by ([1-9][0-9]*%), with a median vacancy duration of "
        r"([1-9][0-9]*) weeks\. Employers increased average pay by ([1-9][0-9]*%), "
        r"but overtime also rose and annual staff turnover reached ([1-9][0-9]*%)\.",
        extract,
    )
    barrier = (
        "Training for specialist roles can take several years, and professional "
        "registration limits how quickly suitably qualified workers can enter."
    )
    if not measures or barrier not in extract:
        return None
    return measures[1], measures[2], measures[3], measures[4], measures[5]


def _specialist_labour(
    stem: str, source: dict, source_id: str
) -> PrintedReasoning | None:
    reference, _, task = stem.partition(", ")
    if reference not in {
        "With reference to Figure 2 and Extract A",
        "With reference to Extract E",
    } or not re.fullmatch(
        r"examine two labour-market factors that could affect "
        r"(?:staffing and operating costs|capacity and costs) in healthcare and pharmaceuticals\.",
        task,
    ):
        return None

    # Both extracts state all four measures. Only Section A also prints a table.
    measures = specialist_labour_measures(source.get("source_text", ""))
    if measures is None:
        return None
    label, vacancies, weeks, pay, turnover = measures
    table = [
        ["Indicator", "Value"],
        ["Vacancy growth", vacancies],
        ["Median vacancy duration (weeks)", weeks],
        ["Pay growth", pay],
        ["Annual staff turnover", turnover],
    ]
    if not reference.endswith(f"Extract {label}") or source.get("rows") != (
        table if label == "A" else []
    ):
        return None
    return PrintedReasoning(
        LABOUR_MARKET_SCOPE,
        [
            f"Vacancies rose by {vacancies} and remained open for a median of {weeks} weeks. Long training and registration restrict new entrants, so labour supply responds slowly.",
            "Unfilled posts reduce treatment capacity and can raise overtime and recruitment costs. Recognising overseas qualifications or funding training can relieve the constraint over time.",
            f"Pay rose by {pay} while turnover reached {turnover} and overtime increased. Unsocial hours and workload can impair retention even when pay rises.",
            "Higher turnover increases hiring costs and reduces staffed capacity. Flexible staffing may improve retention, depending on employers' capacity to change schedules.",
        ],
        source_id,
    )


def _extract_reasoning(
    item: dict, source: dict, source_id: str
) -> PrintedReasoning | None:
    stem = item.get("prompt", "")
    if item["marks"] == 5:
        return _external_cost(stem, source, source_id)
    if item["marks"] == 8:
        return _specialist_labour(stem, source, source_id)
    if (
        item.get("marks") == 12
        and re.fullmatch(
            r"With reference to Extract [BE], discuss whether government intervention "
            r"(?:could reshape|can alter) incentives in (?:healthcare and pharmaceuticals|housing and construction)\.",
            stem,
        )
        and all(
            cue in source.get("source_text", "")
            for cue in (
                "without reimbursement",
                "only two stations",
                "paid no fee",
                "same annual inspection fee",
                "grants for cleaner equipment",
                "immediate emissions limits",
            )
        )
    ):
        return PrintedReasoning(
            INTERVENTION_SCOPE,
            [
                "Residents pay for cleaning and respiratory treatment while producers do not. An emissions limit or tax can make pollution more costly to firms and make cleaner production more attractive.",
                "Monitoring from only two stations makes it hard to target the worst damage. A grant for cleaner equipment can lower adoption costs but may subsidise investment firms would have made anyway.",
                "The backup network also protects neighbours who pay nothing. A conditional grant can reward investment with these spillover benefits when the operator cannot capture them.",
                "The same inspection fee is a larger cost relative to the resources of a small producer. It could deter entry, weakening competition even if an emissions standard lowers damage.",
                "Prefer enforceable limits for the worst discharges once monitoring can establish where they occur. Use targeted, conditional grants where verified wider benefits justify the fiscal cost or the limits cannot be enforced effectively.",
            ],
            source_id,
        )
    return None
