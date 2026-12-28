"""Candidate-visible inputs and exact arithmetic for OCR economics choices."""

from __future__ import annotations

import random
import re
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

OCRCalculation = Literal[
    "consumer_price_inflation",
    "exchange_purchase_cost",
    "unit_labour_cost_reduction",
    "four_firm_concentration",
    "signed_cross_price_elasticity",
    "simple_expenditure_multiplier",
]

# Slot order is part of the seeded Paper 3 blueprint.
CALCULATION_SLOTS: dict[int, tuple[OCRCalculation, str]] = {
    5: ("consumer_price_inflation", "macro-2"),
    10: ("exchange_purchase_cost", "macro-4"),
    15: ("unit_labour_cost_reduction", "micro-5"),
    20: ("four_firm_concentration", "micro-4"),
    25: ("signed_cross_price_elasticity", "micro-2"),
    30: ("simple_expenditure_multiplier", "macro-1"),
}
CALCULATION_PLACES: dict[OCRCalculation, int] = {
    "consumer_price_inflation": 1,
    "exchange_purchase_cost": 2,
    "unit_labour_cost_reduction": 2,
    "four_firm_concentration": 1,
    "signed_cross_price_elasticity": 2,
    "simple_expenditure_multiplier": 1,
}
OCR_CALCULATION_CHOICE_SCOPE = "ocr-economics-calculation-choice-v1"
CALCULATION_INPUT_WORK = {
    "consumer_price_inflation": "Identify the consumer rather than producer price index as the household series.",
    "exchange_purchase_cost": "Identify the unit price, purchase quantity and euros available per pound.",
    "unit_labour_cost_reduction": "Identify the unchanged hourly cost and the two hourly output rates.",
    "four_firm_concentration": "Identify the four firms' sales and the whole-market denominator.",
    "signed_cross_price_elasticity": "Identify the signed change in demand for Y and the signed change in price of X.",
    "simple_expenditure_multiplier": "Identify the propensity to consume and the closed economy without taxes.",
}


@dataclass(frozen=True, slots=True)
class CalculationCase:
    context: str
    task: str
    step: str
    choices: tuple[str, ...]

    @property
    def prompt(self) -> str:
        return f"{self.context} {self.task}"


def _read(inputs: Mapping[str, str | Decimal], *fields: str) -> tuple[Decimal, ...]:
    if set(inputs) != set(fields):
        raise ValueError("invalid public calculation inputs")
    values = tuple(str(inputs[field]) for field in fields)
    if any(
        not re.fullmatch(r"-?[0-9]{1,6}(?:\.[0-9]{1,4})?", value) for value in values
    ):
        raise ValueError("invalid public calculation inputs")
    return tuple(Decimal(value) for value in values)


def ocr_calculation_case(
    operation: OCRCalculation, inputs: Mapping[str, str | Decimal]
) -> CalculationCase:
    match operation:
        case "consumer_price_inflation":
            before, after, producer_before, producer_after = _read(
                inputs,
                "consumer_previous",
                "consumer_current",
                "producer_previous",
                "producer_current",
            )
            if not (0 < before < after and 0 < producer_before < producer_after):
                raise ValueError("invalid public calculation inputs")
            change = after - before
            values = (
                100 * change / before,
                100 * (producer_after - producer_before) / producer_before,
                100 * change / after,
                change,
            )
            context = (
                f"The consumer price index was {before} last year and {after} this year. "
                f"The producer price index was {producer_before} and {producer_after} in those years."
            )
            task = "What was the percentage change in prices paid by households? Give your answer to one decimal place."
            step = "Divide the consumer index increase by its previous value and multiply by 100."
        case "exchange_purchase_cost":
            price, rate, quantity = _read(
                inputs, "euro_price", "euros_per_pound", "quantity"
            )
            if min(price, rate, quantity) <= 0 or quantity % 1:
                raise ValueError("invalid public calculation inputs")
            total = price * quantity
            values = total / rate, total, total * rate, price / rate
            context = (
                f"A UK retailer orders {quantity} identical items at €{price} each. "
                f"The exchange rate is £1 = €{rate}. There are no fees."
            )
            task = "What is the total cost in pounds, to two decimal places?"
            step = (
                "Multiply the euro price by the quantity and divide by euros per pound."
            )
        case "unit_labour_cost_reduction":
            wage, before, after = _read(
                inputs, "hourly_wage", "before_output", "after_output"
            )
            if not (wage > 0 and 0 < before < after):
                raise ValueError("invalid public calculation inputs")
            old_cost, new_cost = wage / before, wage / after
            # One division preserves exact half-penny boundaries.
            reduction = wage * (after - before) / (before * after)
            values = reduction, -reduction, old_cost, new_cost
            context = (
                f"A worker earns £{wage} per hour. Their output rises from "
                f"{before} to {after} units per hour and their hourly wage is unchanged."
            )
            task = "By how many pounds does the labour cost per unit fall? Give your answer to two decimal places."
            step = "Subtract the new hourly wage per unit of hourly output from the old value."
        case "four_firm_concentration":
            a, b, c, d, total = _read(
                inputs, "first", "second", "third", "fourth", "total"
            )
            leaders = a + b + c + d
            if not (a >= b >= c >= d > 0 and total >= leaders):
                raise ValueError("invalid public calculation inputs")
            values = (
                leaders * 100 / total,
                (a + b + c) * 100 / total,
                a * 100 / total,
                leaders / total,
            )
            context = (
                f"The four largest firms in a market sell {a}, {b}, {c} and {d} thousand units. "
                f"Total market sales are {total} thousand units."
            )
            task = "What percentage of total sales do the four largest firms account for, to one decimal place?"
            step = "Add the sales of the four largest firms, divide by total sales and multiply by 100."
        case "signed_cross_price_elasticity":
            price, demand = _read(
                inputs, "price_increase_percent", "demand_decrease_percent"
            )
            if min(price, demand) <= 0 or demand > 100:
                raise ValueError("invalid public calculation inputs")
            ratio, inverse = -demand / price, price / demand
            values = ratio, -ratio, -inverse, inverse
            context = (
                f"The price of good X rises by {price}%. The quantity demanded of good Y "
                f"falls by {demand}%, other things being equal."
            )
            task = "What is the cross-price elasticity of demand for Y with respect to X, to two decimal places?"
            step = "Divide the negative percentage change in quantity demanded by the positive percentage change in price."
        case "simple_expenditure_multiplier":
            (mpc,) = _read(inputs, "marginal_propensity_to_consume")
            if not 0 < mpc < 1:
                raise ValueError("invalid public calculation inputs")
            values = 1 / (1 - mpc), 1 / mpc, mpc, 1 - mpc
            context = (
                "In a closed economy with no taxes, the marginal propensity to consume "
                f"is {mpc}."
            )
            task = "What is the simple expenditure multiplier, to one decimal place?"
            step = "Subtract the marginal propensity to consume from one, then take the reciprocal."

    quantum = Decimal(1).scaleb(-CALCULATION_PLACES[operation])
    choices = tuple(
        str(value.quantize(quantum, rounding=ROUND_HALF_UP)) for value in values
    )
    return CalculationCase(context, task, step, choices)


def seeded_calculation_inputs(operation: OCRCalculation, seed: int) -> dict[str, str]:
    rng = random.Random(f"ocr-quantitative-v1:{operation}:{seed}")
    match operation:
        case "consumer_price_inflation":
            consumer = rng.randint(112, 135)
            producer = rng.randint(90, 115)
            public_values = {
                "consumer_previous": str(consumer),
                "consumer_current": str(consumer + rng.randint(6, 12)),
                "producer_previous": str(producer),
            }
            # Both series rise. Keep the competing producer rate distinct after rounding.
            for increase in rng.sample(range(3, 15), 12):
                inputs = {**public_values, "producer_current": str(producer + increase)}
                choices = ocr_calculation_case(operation, inputs).choices
                if len(set(choices)) == 4:
                    return inputs
            raise ValueError("could not select distinct inflation choices")
        case "exchange_purchase_cost":
            price = rng.randint(35, 185)
            rate = rng.choice(
                [Decimal("1.2"), Decimal("1.25"), Decimal("1.5"), Decimal("1.6")]
            )
            return {
                "euro_price": f"{price * rate:.2f}",
                "euros_per_pound": str(rate),
                "quantity": str(rng.randint(2, 5)),
            }
        case "unit_labour_cost_reduction":
            wage = rng.randint(12, 24)
            before = rng.randint(12, 32)
            return {
                "hourly_wage": str(wage),
                "before_output": str(before),
                "after_output": str(before + rng.randint(4, 10)),
            }
        case "four_firm_concentration":
            leaders = sorted(rng.sample(range(21, 65), 4), reverse=True)
            return dict(
                zip(
                    ("first", "second", "third", "fourth", "total"),
                    map(str, [*leaders, sum(leaders) + rng.randint(80, 175)]),
                    strict=True,
                )
            )
        case "signed_cross_price_elasticity":
            return {
                "price_increase_percent": str(rng.randint(10, 20)),
                "demand_decrease_percent": str(rng.randint(1, 5)),
            }
        case "simple_expenditure_multiplier":
            return {"marginal_propensity_to_consume": f"0.{rng.randint(55, 89)}"}
