# One instance supplies the paper's source, credit, solver and review views.

from __future__ import annotations

import random
import re
from decimal import Decimal
from typing import Literal

from Backend.Core.json_io import same_json
from Backend.Core.subjects.economics_contracts import (
    ECONOMICS_CONTRACT_VERSION,
    ECONOMICS_SOURCE_BINDING_VERSION,
    EconomicsSource,
    SourceCell,
    calculation,
    calculation_label,
    calculation_prompt,
    calculation_working,
)
from pastpapergen.credit_contracts import (
    TOPIC_CHAINS,
    drawing_contract,
    extended_credit,
    objective_budget,
    short_credit,
)
from pastpapergen.extended_scenarios import concrete_fallback
from pastpapergen.models import QuestionBlueprint, QuestionPart
from pastpapergen.selection_contracts import DIAGRAM_TASKS, selection_contract
from pastpapergen.stimulus_data import LINE_CHART_SERIES, TABLE_ROWS, line_chart_data

# Give the generic index plots an economic meaning and a matching causal task.
_INDEX_MEASURES = {
    "1.2.2": "household incomes for buyers of a normal good",
    "1.2.3": "the price of a raw material used by manufacturers",
    "1.2.4": "the number of buyers in a market with unchanged supply",
    "2.1": "real aggregate demand in an economy with unchanged productive capacity",
    "2.5": "labour productivity following investment in training",
    "3.1": "the output of a firm adding a production line at its own factory",
    "3.3": "a firm's average total cost at a constant selling price",
    "3.4": "the cost of entering an industry",
    "3.5": "job vacancies in a market with unchanged labour supply",
    "4.1": "the external value of the domestic currency",
    "4.2": "transfer payments to lower-income households",
}

_EFFECT_PROMPTS = {
    "1.1": "Explain how a rational consumer decides whether to buy one more unit of a good.",
    "1.2.2": "Explain the likely effect of higher incomes on the equilibrium price of a normal good.",
    "1.2.3": "Explain one likely effect of a rise in input costs on the equilibrium price of the finished good.",
    "1.2.4": "Explain how a rise in demand affects the equilibrium price when supply is unchanged.",
    "1.3": "Explain why this market may produce more than the socially efficient output.",
    "1.4": "Explain how an indirect tax could reduce external costs.",
    "2.1": "Explain one likely effect of a fall in aggregate demand on employment.",
    "2.3": "Explain how higher labour productivity may affect aggregate supply.",
    "2.4": "Explain how the multiplier may affect national income following this increase in spending.",
    "2.5": "Explain how an increase in labour productivity could raise potential output.",
    "2.6": "Explain how this change in interest rates could help reduce demand-pull inflation.",
    "3.1": "Explain one way in which a larger scale of production could reduce average costs.",
    "3.2": "Explain one likely effect on profit of the change in the firm's objective.",
    "3.3": "Explain how a rise in average total cost affects profit at an unchanged price and output.",
    "3.4": "Explain how high entry costs could affect the pricing power of established firms.",
    "3.5": "Explain how increased demand for labour could affect the equilibrium wage rate.",
    "3.6": "Explain one likely effect of this subsidy on consumers.",
    "4.1": "Explain one likely effect of an appreciation of the currency on export volumes.",
    "4.2": "Explain how these transfers may affect income inequality.",
    "4.3": "Explain how improved transport infrastructure could promote economic development.",
    "4.4": "Explain one likely effect of this expansion of bank lending on business investment.",
}


_Unit = Literal["1", "GBP", "%", "index", "units"]


def _aggregate_demand_source(source: EconomicsSource, seed: int) -> EconomicsSource:
    initial_investment = 42 + seed % 13
    initial_consumption = 125 + seed % 17
    investment_rise = 11 + seed % 9
    consumption_fall = 2 + (seed // 9) % 3
    return source.model_copy(
        update={
            "context": (
                "The economy has spare productive capacity. Firms have idle "
                "machinery and could use existing staff to produce more."
            ),
            "rows": [
                [
                    SourceCell(text="Planned spending (£bn)"),
                    SourceCell(text="Year 1"),
                    SourceCell(text="Year 2"),
                ],
                [
                    SourceCell(text="Planned investment"),
                    SourceCell(number=Decimal(initial_investment)),
                    SourceCell(number=Decimal(initial_investment + investment_rise)),
                ],
                [
                    SourceCell(text="Planned household consumption"),
                    SourceCell(number=Decimal(initial_consumption)),
                    SourceCell(number=Decimal(initial_consumption - consumption_fall)),
                ],
            ],
        }
    )


_INDICATOR_PATTERNS: dict[str, tuple[str, _Unit]] = {
    "Price change": (r"prices .*?increased by (\d+(?:\.\d+)?)%", "%"),
    "Quantity supplied change": (
        r"quantity supplied increased by (\d+(?:\.\d+)?)%",
        "%",
    ),
    "Capital spending change": (
        r"increased capital spending by (\d+(?:\.\d+)?)%",
        "%",
    ),
    "Unit input cost reduction": (
        r"reduced unit input costs by (\d+(?:\.\d+)?)%",
        "%",
    ),
    "Market output (million doses)": (
        r"market produced (\d+) million doses",
        "units",
    ),
    "Socially efficient output (million doses)": (
        r"was (\d+) million doses",
        "units",
    ),
    "External marginal cost per dose": (
        r"health cost of £(\d+(?:\.\d+)?) per dose",
        "GBP",
    ),
    "Vacancy growth": (r"vacancies .*?rose by (\d+(?:\.\d+)?)%", "%"),
    "Median vacancy duration (weeks)": (
        r"median vacancy duration of (\d+) weeks",
        "1",
    ),
    "Pay growth": (r"increased average pay by (\d+(?:\.\d+)?)%", "%"),
    "Annual staff turnover": (
        r"annual staff turnover reached (\d+(?:\.\d+)?)%",
        "%",
    ),
    "Later-period price change": (r"prices changed by (\d+(?:\.\d+)?)%", "%"),
    "Sector output change": (
        r"Output in the sector changed by (\d+(?:\.\d+)?)%",
        "%",
    ),
    "Planned investment change": (
        r"planned investment by (\d+(?:\.\d+)?)%",
        "%",
    ),
    "International price change": (
        r"international prices moved by (\d+(?:\.\d+)?)%",
        "%",
    ),
}


# These illustrative figures supplement the qualitative case extracts.
# Keep prices comparable even when the extract mentions smaller packs.
_CASE_FIGURES = {
    "1.2.2": {
        "Annual change in real household income": SourceCell(
            number=Decimal(-4), unit="%"
        ),
        "Own-brand food per 500 g": SourceCell(number=Decimal("1.80"), unit="GBP"),
        "Premium food per 500 g": SourceCell(number=Decimal("2.40"), unit="GBP"),
    },
    "3.3": {
        "Bags of flour bought per month": SourceCell(number=Decimal(100), unit="units"),
        "Loaves sold per month": SourceCell(number=Decimal(5000), unit="units"),
    },
    "3.4": {
        "Sunk development cost per game": SourceCell(number=Decimal(60000), unit="GBP"),
        "Cost to a player of switching platforms": SourceCell(
            number=Decimal(45), unit="GBP"
        ),
    },
}


def _extract_indicators(
    question: QuestionBlueprint, source: EconomicsSource
) -> EconomicsSource:
    givens = {
        label: SourceCell(
            number=Decimal(match.group(1)),
            unit=unit,
        )
        for label, (pattern, unit) in _INDICATOR_PATTERNS.items()
        if (match := re.search(pattern, question.source_text))
    }
    rows = []
    if "Figure" in question.source_reference:
        if not givens:
            givens = _CASE_FIGURES[question.topic_id].copy()
        rows = [
            [SourceCell(text="Indicator"), SourceCell(text="Value")],
            *[[SourceCell(text=name), cell] for name, cell in givens.items()],
        ]
    return source.model_copy(update={"givens": givens, "rows": rows})


def _source_rows(kind: str) -> list[list[SourceCell]]:
    rows = []
    for row in TABLE_ROWS[kind]:
        cells = []
        for column, text in enumerate(row):
            token = (
                text.replace("£", "").replace("%", "").replace(" ", "").replace(",", "")
            )
            if re.fullmatch(r"[+\-]?\d+(?:\.\d+)?", token):
                unit: _Unit = "GBP" if "£" in text else "%" if "%" in text else "1"
                if (
                    kind in {"data_table", "inflation_index_table"}
                    and column > 0
                    and "%" not in text
                ):
                    unit = "index"
                if kind == "opportunity_cost_ppc_table" or (
                    kind == "shutdown_cost_table" and column == 0
                ):
                    unit = "units"
                cells.append(SourceCell(number=Decimal(token), unit=unit))
            else:
                cells.append(SourceCell(text=text))
        rows.append(cells)
    return rows


def _line_chart_source(
    source: EconomicsSource, number: str, seed: int
) -> EconomicsSource:
    kind = source.kind
    y, x, readings = line_chart_data(kind)
    values = [Decimal(str(v)) for v in readings]
    if kind in {
        "household_savings_line_chart",
        "current_account_line_chart",
        "terms_of_trade_index_chart",
        "exchange_rate_index_chart",
    }:
        rng = random.Random(f"{seed}:{number}:{kind}")
        offset = Decimal(rng.choice([1, 2, 3, 4, 5])) / (10 if "%" in y else 1)
        values = [
            v + offset if kind != "current_account_line_chart" else v - offset
            for v in values
        ]
        # Vary extrema and endpoint differences as well as the origin.
        position = (
            values.index(max(values))
            if kind == "household_savings_line_chart"
            else len(values) - 1
        )
        values[position] += offset if kind != "current_account_line_chart" else -offset
    return source.model_copy(
        update={
            "values": values,
            "y_label": y,
            "x_label": x,
            "unit": "%" if "%" in y else "index" if y == "Index" else "1",
            "labels": [f"{x} {i + 1}" for i in range(len(values))],
        }
    )


def source_instance(question, seed: int) -> EconomicsSource:
    kind = question.stimulus_kind
    source = EconomicsSource.model_validate(
        dict(
            version=ECONOMICS_SOURCE_BINDING_VERSION,
            source_id=f"{seed}-{question.section}-{question.number}",
            kind=kind,
            context=question.source_text,
        )
    )
    if kind in {"line_graph", "index_number_chart"}:
        measure = _INDEX_MEASURES[question.topic_id]
        source = source.model_copy(
            update={
                "context": f"The chart shows an index of {measure} over four years."
            }
        )
    elif kind == "data_table":
        source = source.model_copy(
            update={
                "context": "More buyers entered the market between 2021 and 2023. Supply conditions were unchanged."
            }
        )
    if kind in DIAGRAM_TASKS:
        return source.model_copy(update={"context": DIAGRAM_TASKS[kind].context})
    if kind == "aggregate_demand_spending_table":
        return _aggregate_demand_source(source, seed)
    if kind == "context_extract" and question.parts and question.topic_id != "1.2.1":
        source = source.model_copy(
            update={
                "context": "In this illustrative scenario, "
                + TOPIC_CHAINS[question.topic_id][0][:1].lower()
                + TOPIC_CHAINS[question.topic_id][0][1:]
            }
        )
    if kind == "context_extract" and question.parts and question.topic_id == "4.3":
        source = source.model_copy(
            update={
                "context": (
                    "Farmers in a low-income region truck crops to a distant rail depot. A railway crosses "
                    "their district but has no loading facilities. Long road journeys raise distribution costs."
                )
            }
        )
    if not question.parts and question.number.startswith(("1(", "2(")):
        return _extract_indicators(question, source)
    if kind == "pes_data_table" or (
        kind == "elasticity_data_table"
        and any(part.command_word == "calculate" for part in question.parts)
    ):
        name, value = (
            ("quantity_supply_change", "3.6")
            if kind == "pes_data_table"
            else ("price_change", "-5")
        )
        source = source.model_copy(
            update={"givens": {name: SourceCell(number=Decimal(value), unit="%")}}
        )
    if kind == "income_tax_schedule_table":
        source = source.model_copy(
            update={
                "givens": {
                    "Additional taxable income": SourceCell(
                        number=Decimal("200"), unit="GBP"
                    )
                }
            }
        )
    if kind in TABLE_ROWS:
        return source.model_copy(update={"rows": _source_rows(kind)})
    if kind in {*LINE_CHART_SERIES, "line_graph", "index_number_chart"}:
        return _line_chart_source(source, question.number, seed)
    if kind in {
        "bar_chart",
        "market_share_bar_chart",
        "gdp_growth_bar_chart",
        "unemployment_rate_bar_chart",
    }:
        charts: dict[str, tuple[list[float], list[str], str]] = {
            "market_share_bar_chart": (
                [26.6, 19.5, 12.7, 11.7, 10.9],
                ["Firm A", "Firm B", "Firm C", "Firm D", "Firm E"],
                "Firm",
            ),
            "gdp_growth_bar_chart": (
                [0.4, 0.1, -0.1, 0.1, 0.1],
                [f"Q{i}" for i in range(1, 6)],
                "Quarter",
            ),
            "unemployment_rate_bar_chart": (
                [3.9, 5.8, 7.1, 4.6],
                ["Economy A", "Economy B", "Economy C", "Economy D"],
                "Economy",
            ),
            "bar_chart": (
                [52, 80, 38, 96],
                ["Firm A", "Firm B", "Firm C", "Firm D"],
                "Firm",
            ),
        }
        bars, labels, axis = charts[kind]
        return source.model_copy(
            update={
                "values": [Decimal(str(v)) for v in bars],
                "labels": labels,
                "unit": "%",
                "y_label": "%",
                "x_label": axis,
            }
        )
    if kind == "payoff_matrix":
        payoffs = [
            ["Firm A / Firm B", "High price", "Low price"],
            ["High price", "8, 8", "4, 10"],
            ["Low price", "10, 4", "6, 6"],
        ]
        return source.model_copy(
            update={
                "context": source.context
                + " Each cell lists Firm A's payoff, then Firm B's payoff.",
                "rows": [[SourceCell(text=cell) for cell in row] for row in payoffs],
            }
        )
    return source


def _bind_selection(
    question: QuestionBlueprint,
    part: QuestionPart,
    source: EconomicsSource,
    *,
    freight: bool,
):
    options = part.options
    if freight:
        prompt = "Which local investment would directly remove the obstacle identified by these farmers?"
        distractors = iter(
            (
                "Building a passenger station",
                "Extending track beyond the distant depot",
                "Adding a road lane near the distant depot",
            )
        )
        options = [
            o.model_copy(
                update={
                    "text": "Building a rail freight terminal"
                    if o.label == part.correct_option
                    else next(distractors)
                }
            )
            for o in options
        ]
        scheme = [
            f"The only correct answer is {part.correct_option}: Building a rail freight terminal",
            "Only the terminal lets farmers load crops on the existing railway in their district. Award no credit for other options.",
        ]
    elif source.kind == "household_savings_line_chart":
        peak = source.labels[source.values.index(max(source.values))]
        near = sorted(
            range(len(source.values)),
            key=lambda i: source.values[i],
            reverse=True,
        )[1:4]
        quarters = (source.labels[i] for i in near)
        options = [
            o.model_copy(
                update={
                    "text": f"The saving rate reached its maximum in {peak if o.label == part.correct_option else next(quarters)}"
                }
            )
            for o in options
        ]
        prompt = "Which statement correctly identifies the quarter with the highest saving rate?"
        scheme = [
            f"The only correct answer is {part.correct_option}: "
            + next(o.text for o in options if o.label == part.correct_option),
            "Do not award a mark for any other option.",
        ]
        scheme.extend(
            f"Reject {o.label}: the rate in {o.text.rsplit(' in ', 1)[1]} is below the maximum {max(source.values)}% in {peak}."
            for o in options
            if o.label != part.correct_option
        )
    elif source.kind == "terms_of_trade_index_chart":
        answer = next(iter(calculation(source, 2)["answer"].values()))
        first, final = source.values[0], source.values[-1]
        wrong = [
            final - first,
            (final - first) / final * 100,
            final / first * 100,
        ]
        wrong_text = [f"{value:.1f}%" for value in wrong]
        if len(set([answer, *wrong_text])) != 4:
            raise ValueError("terms-of-trade distractors collide after rounding")
        distractors = iter(wrong_text)
        options = [
            o.model_copy(
                update={
                    "text": answer
                    if o.label == part.correct_option
                    else next(distractors)
                }
            )
            for o in options
        ]
        prompt = f"What is the percentage increase in the terms-of-trade index from {source.labels[0]} to {source.labels[-1]}? Give your answer to 1 decimal place."
        scheme = [
            f"The only correct answer is {part.correct_option}: {answer}",
            "Do not award a mark for any other option.",
        ]
        reasons = iter(
            [
                "reports the index-point difference as a percentage",
                "uses the final index as the denominator",
                "reports the final-to-initial ratio rather than the percentage increase",
            ]
        )
        scheme.extend(
            f"Reject {o.label}: it {next(reasons)}."
            for o in options
            if o.label != part.correct_option
        )
    else:
        prompt, options, scheme = selection_contract(
            part, source, source_reference=question.source_reference
        )
    return prompt, options, scheme


def _written_part(
    question: QuestionBlueprint,
    part: QuestionPart,
    source: EconomicsSource,
    *,
    organic_growth: bool,
):
    prompt = part.prompt
    if part.command_word == "calculate":
        result = calculation(source, part.marks)
        _role, answer = next(iter(result["answer"].items()))
        prompt = calculation_prompt(source, part.marks)
        scheme = [
            f"{calculation_label(source, part.marks)}: {answer}",
            f"Full {part.marks} marks for the correct final answer with its unit.",
            f"Working: {calculation_working(source, part.marks)}",
            f"Method: {result['steps'][0]}",
        ]
        if source.kind == "current_account_line_chart":
            scheme[1] += (
                " Accept percentage points or percentage points of GDP. "
                "Award 1 AO2 mark only for the correct number with an omitted or incorrect unit, even with correct working."
            )
        if part.marks == 2:
            scheme.append(
                "If the final answer is incorrect, award 1 AO2 mark for the correct source substitution and operation; no credit for an unrelated operation."
            )
        else:
            scheme.append(
                "If the final answer is incorrect: AO1, up to 2 marks for identifying the appropriate measure and method; AO2, 1 mark for correct source substitution. The remaining AO2 mark requires the correct final answer. Do not add these marks to full-answer credit."
            )
    elif (
        source.kind == "aggregate_demand_spending_table"
        and part.command_word == "explain"
    ):
        prompt = (
            "Use the information on spare productive capacity to explain how "
            "the rise in investment alone is likely to affect short-run real output."
        )
        scheme = [
            "AO1 (2 marks): Award one mark for identifying investment as spending on capital goods and one mark for explaining that investment is a component of aggregate demand.",
            "AO2 (1 mark): Apply the case's spare productive capacity by explaining that firms can use existing idle machinery or labour to meet additional orders.",
            "AO3 (1 mark): Higher investment raises aggregate demand; firms respond to the extra demand by producing more, increasing real output in the short run.",
            "Accept a different valid analytical route to the short-run output effect, such as a rise in incomes and induced spending. A quotation by itself does not earn application credit.",
        ]
    elif (
        source.kind == "concentration_ratio_table"
        and part.command_word == "explain"
        and part.marks == 4
    ):
        table = question.source_reference or "the table"
        leader, rival = sorted(
            range(1, len(source.rows)),
            key=lambda row: source.cell(row, 1, "%"),
            reverse=True,
        )[:2]
        prompt = (
            f"Using {table}, explain why a price cut by the largest firm "
            "may not lead to a lasting increase in its market share."
        )
        scheme = [
            "AO1 (2 marks): One mark for explaining that a small number of firms dominates an oligopoly; one mark for explaining that interdependence means a firm's pricing decision depends on expected rivals' responses.",
            (
                "AO2 (1 mark): Use one rival's printed share to show it has "
                f"sales to defend. In {table}, {source.rows[rival][0].printed()}'s "
                f"{source.cell(rival, 1, '%'):f}% identifies a substantial rival "
                f"to {source.rows[leader][0].printed()} "
                f"({source.cell(leader, 1, '%'):f}%); comparison is not required."
            ),
            "AO3 (1 mark): If that rival matches the price cut, it removes the additional price advantage over that rival, limiting customer switching and any lasting gain in market share.",
            "Accept a supported response by the same or another rival, such as a rival that undercuts the largest firm and retains price-sensitive buyers. Link the response to switching or market share.",
            "A table quotation or a concentration-ratio calculation alone does not earn the application mark.",
        ]
    elif (
        source.kind == "contestability_barrier_table" and part.command_word == "explain"
    ):
        scheme = [
            "AO1 (2 marks): Identify sunk entry costs as a barrier and explain that these cannot be recovered on exit.",
            "AO2 (1 mark): Apply the high sunk costs in the table to a potential entrant's risk.",
            "AO3 (1 mark): Explain that the risk of unrecoverable losses deters entry, weakening the competitive threat to incumbent firms.",
            "Accept a developed alternative using the table's switching-cost or legal-barrier evidence; award the same four-mark budget, not extra marks.",
        ]
    elif source.kind == "elasticity_data_table" and part.command_word == "explain":
        prompt = (
            "Using the YED figures in the table, explain why an increase in "
            "consumer income is likely to raise demand for one of the goods shown."
        )
        scheme = [
            "AO1 (2 marks): Define YED as the percentage change in quantity demanded divided by the percentage change in income (1). State that a positive YED identifies a normal good (1).",
            "AO2 (1 mark): Apply one positive YED from the table: Bus travel (0.2), Cinema (1.8) or Fuel (0.1).",
            "AO3 (1 mark): With positive YED, a rise in income increases the quantity demanded of the chosen good at each price, so its demand curve shifts right.",
            "Accept any one correctly identified positive-YED good and its developed demand link; do not award extra credit for naming more than one good.",
        ]
    elif part.command_word == "draw":
        prompt, scheme = drawing_contract(question, part)
    elif (
        source.kind in DIAGRAM_TASKS
        and part.command_word == "explain"
        and part.marks == 4
    ):
        task = DIAGRAM_TASKS[source.kind]
        prompt = task.explain
        scheme = [
            f"AO1 (2 marks): {task.knowledge}",
            f"AO2 (1 mark): {task.application}",
            f"AO3 (1 mark): {task.analysis}",
            "Accept an equivalent explanation that uses the diagram.",
        ]
    else:
        scheme = short_credit(question, part, source)
        if source.kind in {
            "context_extract",
            "line_graph",
            "index_number_chart",
            "data_table",
        }:
            prompt = _EFFECT_PROMPTS.get(question.topic_id, prompt)
            if organic_growth:
                prompt = "Explain how the prospect of lower average costs could motivate this firm's organic growth."
            if source.values or source.rows:
                prompt = f"Refer to {question.source_reference}. {prompt}"
        if (
            source.kind == "labour_inactivity_context"
            and part.command_word == "explain"
            and part.marks == 4
        ):
            prompt = "Using the information provided, explain one likely effect of rising labour force inactivity on the economy's productive potential."
        if source.kind == "investment_line_chart":
            prompt = f"Using {source.labels[3]} and {source.labels[6]}, explain how the fall in investment as a share of GDP would affect aggregate demand if GDP and other components remained unchanged."
        if source.kind == "unemployment_rate_bar_chart":
            prompt = "Suppose unemployment rises in one of the economies shown. Explain one likely macroeconomic effect."
    return prompt, scheme


def bind_question(question, seed: int):
    question = concrete_fallback(question)
    if (
        question.section == "A"
        and question.topic_id == "2.2"
        and question.stimulus_kind == "context_extract"
        and [(part.command_word, part.marks) for part in question.parts]
        == [("explain", 4), ("mcq", 1)]
    ):
        question = question.model_copy(
            update={
                "stimulus_kind": "aggregate_demand_spending_table",
                "source_reference": "Table 1",
                "prompt": "The table below shows planned spending in a fictional economy.",
            }
        )
    if not question.parts and question.number.startswith(("1(", "2(")):
        question = question.model_copy(
            update={
                "source_title": "Fictional regional economy: "
                + question.source_title
                + " and related markets"
            }
        )
    source = source_instance(question, seed)
    updates = {"source_instance": source, "source_text": source.context}
    if question.parts:
        organic_growth = (
            source.kind in {"line_graph", "index_number_chart"}
            and question.topic_id == "3.1"
        )
        if organic_growth:
            updates["prompt"] = (
                "The chart shows the output index for a firm adding a production line at its own factory."
            )
        freight = source.kind == "context_extract" and question.topic_id == "4.3"
        if freight:
            updates["prompt"] = (
                "Read the information below about crop transport in a low-income region."
            )
        parts = []
        for part in question.parts:
            budget = objective_budget(part.marks, part.command_word)
            if part.command_word == "mcq":
                prompt, options, scheme = _bind_selection(
                    question, part, source, freight=freight
                )
            else:
                options = part.options
                prompt, scheme = _written_part(
                    question, part, source, organic_growth=organic_growth
                )
            contract = {
                "version": ECONOMICS_CONTRACT_VERSION,
                "source_fingerprint": source.fingerprint(),
                "task": part.command_word,
                "marks": part.marks,
                "assessment_objectives": budget,
                "objective_basis": "declared generated task design; published MCQ allocation unknown"
                if options
                else "task-specific reference style",
                "scheme_mode": "points",
                "credit": scheme,
                "published_scheme": scheme,
            }
            parts.append(
                part.model_copy(
                    update={
                        "prompt": prompt,
                        "options": options,
                        "assessment_objectives": budget,
                        "assessment_contract": contract,
                        "mark_breakdown": ", ".join(
                            f"{key} {value}" for key, value in budget.items()
                        ),
                        "mark_scheme": scheme,
                        "indicative_content": scheme,
                    }
                )
            )
        updates.update(
            parts=parts, mark_scheme=[], indicative_content=[], mark_breakdown=""
        )
    else:
        budget = objective_budget(question.marks, question.command_word)
        scheme, credit = extended_credit(question, budget, source)
        updates.update(
            assessment_objectives=budget,
            assessment_contract={
                "version": ECONOMICS_CONTRACT_VERSION,
                "source_fingerprint": source.fingerprint(),
                "marks": question.marks,
                "assessment_objectives": budget,
                **credit,
                "published_scheme": scheme,
            },
            mark_scheme=scheme,
            indicative_content=scheme,
            scheme_mode=credit["scheme_mode"],
            mark_breakdown=", ".join(f"{key} {value}" for key, value in budget.items()),
        )
        if (
            question.topic_id == "4.1"
            and question.marks == 5
            and "trade barriers" in question.prompt
            and "tariffs on manufactured products and components" in source.context
        ):
            updates["prompt"] = (
                f"With reference to {question.source_reference}, explain one chain of effects "
                "linking a reduction in trade barriers to changes for firms, consumers and the wider economy."
            )
        if question.topic_id == "3.1" and question.marks == 5:
            updates["prompt"] = (
                "With reference to Extract A, explain one way in which business expansion "
                "may affect a firm's average costs and, consequently, its consumers."
            )
    return question.model_copy(update=updates)


def validate_assessment_contract(question, item):
    if question.source_instance is None:
        return  # Legacy in-memory callers; persisted generation has a new version.
    contract = item.assessment_contract
    expected = {
        "version": ECONOMICS_CONTRACT_VERSION,
        "source_fingerprint": question.source_instance.fingerprint(),
        "marks": item.marks,
        "assessment_objectives": item.assessment_objectives,
        "published_scheme": item.mark_scheme,
        "scheme_mode": item.scheme_mode,
    }
    if isinstance(item, QuestionPart):
        expected.update(task=item.command_word, credit=item.mark_scheme)
    if not same_json({key: contract.get(key) for key in expected}, expected):
        raise ValueError("Edexcel source, credit or AO contract changed")
    credit = contract.get("credit")
    if (
        not isinstance(credit, list)
        or not credit
        or not all(isinstance(line, str) and line.strip() for line in credit)
        or not same_json(
            item.assessment_objectives, objective_budget(item.marks, item.command_word)
        )
        or sum(item.assessment_objectives.values()) != item.marks
    ):
        raise ValueError("Edexcel assessment contract has an incomplete tariff")
    if item.mark_breakdown != ", ".join(
        f"{key} {value}" for key, value in item.assessment_objectives.items()
    ):
        raise ValueError("Edexcel printed allocation differs from its credit contract")
