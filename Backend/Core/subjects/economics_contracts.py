# Candidate data and bounded Edexcel calculations, never draft answer keys.

from __future__ import annotations

import hashlib
import json
import math
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import StrEnum
from itertools import pairwise
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from Backend.Core.numeric_integrity import (
    NUMBER,
    NumericOutput,
    NumericUnit,
    numeric_result,
)

ECONOMICS_CONTRACT_VERSION: Literal["edexcel-instance-v1"] = "edexcel-instance-v1"
ECONOMICS_SOURCE_BINDING_VERSION = "edexcel-instance-v2"
AQA_ECONOMICS_EXTRACT_SCOPE = "aqa-economics-extract-causal-v1"
_AQA_UNPRICED_COST_PREMISE = (
    "Production creates an estimated external cost that is not included in "
    "firms' private costs or the market price."
)
_AQA_SUPPLY_INVESTMENT_PREMISE = (
    "Government-funded training and transport investment are expected to raise "
    "labour productivity and reduce production bottlenecks."
)
OCR_ECONOMICS_IDENTIFICATION_SCOPE = "ocr-economics-extract-identification-v1"
OCR_MARKET_COST_DIAGRAM_SCOPE = "ocr-economics-marginal-cost-diagram-v1"
OCR_RESOURCE_TRANSFER_SCOPE = "ocr-economics-resource-transfer-v1"
OCR_RESOURCE_ACTIVITIES = (
    "road repairs",
    "flood protection",
    "school maintenance",
    "park restoration",
)
OCR_MARKET_COST_DIAGRAM_PROMPT = (
    "Using the change in suppliers' marginal costs described in Extract 1, explain, "
    "with a supply and demand diagram, the effect on equilibrium price and quantity."
)
OCR_ECONOMICS_FIGURE_PERCENTAGE_SCOPE = "ocr-economics-figure-percentage-v1"
OCR_ECONOMICS_FIGURE_RELATIONSHIP_SCOPE = "ocr-economics-figure-relationship-v1"
OCR_ACTIVITY_COMPARISON_SCOPE = "ocr-economics-activity-comparison-v1"
OCR_ACTIVITY_COMPARISON_PROMPT = "Using Figure 1, compare the activity index in {first} with the activity index in {last}."
OCR_ACTIVITY_POINTS_PROMPT = (
    "Using Figure 1, compare the activity index in {first} and {last}. "
    "Give the direction and size of the change in index points."
)
OCR_VALUE_JUDGEMENT_SCOPE = "ocr-economics-positive-normative-v1"
OCR_CIRCULAR_FLOW_SCOPE = "ocr-economics-circular-flow-withdrawals-v1"
OCR_AUTOMATIC_STABILISER_SCOPE = "ocr-economics-automatic-stabilisers-v1"
OCR_POLLUTION_OUTPUT_SCOPE = "ocr-economics-efficient-output-v1"
OCR_POLLUTION_TYPES = ("air pollution", "water pollution")
OCR_MARGINAL_COST_SCOPE = "ocr-economics-marginal-and-average-cost-v1"
OCR_INTEREST_RATE_SCOPE = "ocr-economics-interest-rate-transmission-v1"
OCR_INTEREST_RATE_FOCUSES = ("households", "firms")
OCR_TRADE_ADJUSTMENT_SCOPE = "ocr-economics-trade-volume-adjustment-v1"
OCR_TRADE_ADJUSTMENT_FOCUSES = ("strong", "weak")
OCR_TRADE_ELASTICITY_SCOPE = "ocr-economics-trade-elasticity-v1"
OCR_TRADE_ELASTICITY_FOCUSES = ("condition", "threshold")
OCR_INVESTMENT_CHANGE_SCOPE = "ocr-economics-planned-investment-v1"
OCR_PROFIT_COMPARISON_SCOPE = "ocr-economics-conditional-profit-v1"
OCR_MONOPSONY_SCOPE = "ocr-economics-monopsony-choice-v1"
OCR_MONOPSONY_EMPLOYERS = ("a hospital", "a care provider")
OCR_SPECIALISATION_SCOPE = "ocr-economics-specialisation-and-trade-v1"
OCR_SPECIALISATION_POINTS = (
    "Specialisation means concentrating production on a narrower range of goods or services.",
    "Trade lets specialist producers exchange their output for goods and services they do not produce.",
)


# A syllabus heading can span several lessons. A two-mark definition
# needs one concept with room for a second, developing detail.
_OCR_DEFINITION_TERMS = {
    "scarcity and choice": "scarcity",
    "resource allocation and incentives": "resource allocation",
    "opportunity cost and production possibility curves": "opportunity cost",
    "demand, supply and equilibrium": "market equilibrium",
    "elasticity and economic welfare": "price elasticity of demand",
    "costs, revenues and profit": "economic profit",
    "growth and efficiency": "productive efficiency",
    "objectives of firms": "profit maximisation",
    "competition and monopoly": "monopoly",
    "contestability and concentration": "market contestability",
    "demand and supply of labour": "derived demand for labour",
    "trade unions and monopsony": "monopsony",
    "externalities and public goods": "a public good",
    "taxes, subsidies and regulation": "a subsidy",
}


def ocr_definition_term(point: str) -> str:
    # Retain individual terms and the linked specialisation and trade task.
    return _OCR_DEFINITION_TERMS.get(point, point)


def ocr_specialisation_work(prompt: str) -> list[str] | None:
    if re.fullmatch(
        r"Explain (?:the meaning of|the economic concept of) specialisation and trade\.",
        prompt,
    ):
        return list(OCR_SPECIALISATION_POINTS)
    return None


def ocr_circular_flow_work(prompt: str, choices: list[str]) -> tuple[str, str] | None:
    if (
        prompt
        not in {
            "Which is classified as a withdrawal in the circular flow of income?",
            "Which transaction is a withdrawal from the domestic circular flow of income?",
        }
        or len(choices) != 4
    ):
        return None
    withdrawals = {
        "Households putting income into savings": "Saving withdraws income from current spending.",
        "A household buys goods imported from abroad": "Imports direct spending outside the domestic circular flow.",
    }
    injections = {
        "Firms buying new equipment",
        "Foreign buyers buying exports",
        "The government paying contractors for road repairs",
        "A foreign customer buys a domestic export",
        "The government purchases domestically produced equipment",
        "A firm invests in new domestically produced machinery",
    }
    if len(set(choices)) != 4 or any(
        option not in withdrawals and option not in injections for option in choices
    ):
        return None
    supported = [option for option in choices if option in withdrawals]
    return (supported[0], withdrawals[supported[0]]) if len(supported) == 1 else None


def ocr_automatic_stabiliser_work(
    prompt: str, choices: list[str]
) -> tuple[str, str] | None:
    if (
        prompt
        not in {
            "Which change is an automatic fiscal stabiliser during a recession?",
            "Which change occurs without a new fiscal policy decision when incomes fall in a recession?",
        }
        or len(choices) != 4
    ):
        return None
    automatic = {
        "More eligible people claim unemployment benefits under existing rules": "Existing benefit rules raise spending as eligible unemployment rises.",
        "Income tax receipts fall under the existing tax schedule": "The existing tax schedule collects less when taxable income falls.",
    }
    deliberated = {
        "Parliament votes to cut the basic income tax rate",
        "The government approves a new rail investment programme",
        "The central bank votes to cut its policy rate",
        "Parliament increases the income tax threshold",
        "The government announces a new business subsidy",
        "The government brings forward a planned construction project",
    }
    if len(set(choices)) != 4 or any(
        option not in automatic and option not in deliberated for option in choices
    ):
        return None
    supported = [option for option in choices if option in automatic]
    return (supported[0], automatic[supported[0]]) if len(supported) == 1 else None


def ocr_pollution_output_choice(pollution: str) -> tuple[str, list[str]]:
    if pollution not in OCR_POLLUTION_TYPES:
        raise ValueError("the pollution example is outside the efficient-output task")
    return (
        f"Competitive firms ignore {pollution} costs imposed on households. "
        "With no other distortions, why does output differ from socially efficient output?",
        [
            "Output is too high because the last unit costs society more than it benefits society",
            "Output is too low because households bear costs that firms exclude from their prices",
            "Output is too high because pollution raises the marginal external benefit of production",
            "Output is too low because private marginal cost exceeds social marginal cost",
        ],
    )


def ocr_pollution_output_work(
    prompt: str, choices: list[str]
) -> tuple[str, list[str]] | None:
    for pollution in OCR_POLLUTION_TYPES:
        expected, options = ocr_pollution_output_choice(pollution)
        if (
            prompt == expected
            and len(choices) == len(options)
            and set(choices) == set(options)
        ):
            return options[0], [
                "Include the extra pollution damage in the marginal social cost of production.",
                "At the market quantity the last unit's private cost equals its benefit. "
                "Adding the external damage makes its social cost exceed its benefit, so reducing output improves welfare.",
            ]
    return None


def ocr_marginal_cost_choice(relation: str) -> tuple[str, list[str]]:
    if relation not in {"below", "above"}:
        raise ValueError("the marginal cost must be above or below the current average")
    correct, incorrect = (
        ("falls", "rises") if relation == "below" else ("rises", "falls")
    )
    return (
        f"The cost of producing one more unit is {relation} the current average cost. "
        "What happens to average cost when the firm produces that unit?",
        [
            f"Average cost {correct}",
            f"Average cost {incorrect}",
            "Average cost remains unchanged",
            "Average cost becomes zero",
        ],
    )


def ocr_marginal_cost_work(
    prompt: str, choices: list[str]
) -> tuple[str, list[str]] | None:
    for relation in ("below", "above"):
        stem, options = ocr_marginal_cost_choice(relation)
        if (
            prompt == stem
            and len(choices) == len(options)
            and set(choices) == set(options)
        ):
            return options[0], [
                f"The additional unit costs {relation} the average of all units already produced.",
                f"Including that unit moves the average towards its cost, so {options[0].lower()}.",
            ]
    return None


def ocr_interest_rate_choice(focus: str) -> tuple[str, list[str]]:
    borrowers = {
        "households": ("households", "household spending"),
        "firms": ("firms", "business investment"),
    }
    if focus not in borrowers:
        raise ValueError("choose a permitted borrower for the monetary-policy question")
    borrower, spending = borrowers[focus]
    return (
        f"Which is a likely short-run effect of higher interest rates on {borrower} using new variable-rate loans?",
        [
            f"Higher interest charges can reduce credit-financed {spending}",
            f"Lower interest charges can increase credit-financed {spending}",
            "Interest charges on new variable-rate loans are always fixed",
            "The loans must all be repaid immediately",
        ],
    )


def ocr_interest_rate_work(
    prompt: str, choices: list[str]
) -> tuple[str, list[str]] | None:
    for focus in OCR_INTEREST_RATE_FOCUSES:
        stem, options = ocr_interest_rate_choice(focus)
        if prompt == stem and len(choices) == 4 and set(choices) == set(options):
            return options[0], [
                "Higher interest raises the cost of borrowing, which can discourage credit-financed purchases."
            ]
    return None


def ocr_trade_adjustment_choice(focus: str) -> tuple[str, list[str]]:
    responses = {"strong": "0.8", "weak": "0.3"}
    if focus not in responses:
        raise ValueError("choose a permitted trade response")
    return (
        "Trade is initially balanced. The currency depreciates slightly, and domestic and foreign "
        f"suppliers can meet changes in demand at unchanged producer prices. The absolute price "
        f"elasticities of demand for exports and imports are {responses[focus]} and 0.6 respectively. "
        "What happens to the trade balance once quantities adjust?",
        [
            "The trade balance moves into surplus",
            "The trade balance moves into deficit",
            "Trade stays balanced because neither volume responds",
            "The trade balance is unaffected because producer prices are unchanged",
        ],
    )


def ocr_trade_adjustment_work(
    prompt: str, choices: list[str]
) -> tuple[str, list[str]] | None:
    for focus in OCR_TRADE_ADJUSTMENT_FOCUSES:
        stem, options = ocr_trade_adjustment_choice(focus)
        if stem == prompt and len(choices) == 4 and set(choices) == set(options):
            match = re.search(r"are ([0-9.]+) and ([0-9.]+) respectively", prompt)
            if match is None:
                return None
            export, imports = map(Decimal, match.groups())

            combined = export + imports
            improves = combined > 1
            return options[0 if improves else 1], [
                f"Add the absolute demand elasticities: {export} + {imports} = {combined}.",
                f"The sum is {'above' if improves else 'below'} one. The quantity response is "
                f"{'sufficient' if improves else 'insufficient'} to offset the price effect after depreciation.",
            ]
    return None


def ocr_trade_elasticity_choice(focus: str) -> tuple[str, list[str]]:
    stems = {
        "condition": "Under the Marshall–Lerner condition, what must be true for a small currency depreciation to improve an initially balanced trade account?",
        "threshold": "What threshold must export and import demand elasticities meet for the Marshall–Lerner condition to hold after depreciation?",
    }
    if focus not in stems:
        raise ValueError("choose a permitted focus for the trade elasticity task")
    return stems[focus], [
        "The absolute export and import demand elasticities sum to more than one",
        "The absolute export and import demand elasticities sum to less than one",
        "The absolute export and import demand elasticities must be equal",
        "The absolute export and import demand elasticities sum to exactly one",
    ]


def ocr_trade_elasticity_work(
    prompt: str, choices: list[str]
) -> tuple[str, str] | None:
    for focus in OCR_TRADE_ELASTICITY_FOCUSES:
        stem, options = ocr_trade_elasticity_choice(focus)
        if prompt == stem and len(choices) == 4 and set(choices) == set(options):
            return options[0], (
                "The Marshall–Lerner condition requires the combined absolute "
                "price elasticities of demand for exports and imports to exceed one."
            )
    return None


def ocr_investment_change_work(
    prompt: str, choices: list[str]
) -> tuple[str, list[str]] | None:
    scenario = re.fullmatch(
        r"The economy has spare capacity\. Its upward-sloping short-run aggregate supply "
        r"curve does not shift\. Firms (increase|reduce) planned investment\. All other components of "
        r"aggregate demand are unchanged\. What happens to aggregate demand and real output in the short run\?",
        prompt,
    )
    if scenario is None or len(choices) != 4:
        return None
    rises = scenario[1] == "increase"
    direction, opposite = ("rise", "fall") if rises else ("fall", "rise")
    verb = "rises" if rises else "falls"
    answer = f"Aggregate demand and real output both {direction}"
    if set(choices) != {
        answer,
        f"Aggregate demand and real output both {opposite}",
        "Aggregate demand and real output do not change",
        f"Aggregate demand {verb} but real output does not change",
    }:
        return None
    return answer, [
        f"Investment is a component of aggregate demand. With other components fixed, aggregate demand {verb}.",
        f"With unchanged upward-sloping short-run supply and spare capacity, equilibrium real output also {verb}.",
    ]


def ocr_profit_comparison_work(
    prompt: str, choices: list[str]
) -> tuple[str, list[str]] | None:
    if len(choices) != 4 or len(set(choices)) != 4:
        return None
    standard = re.fullmatch(
        r"Two equipment-hire firms are considering a common online booking standard\. "
        r"It would cost one firm £(\d+) per month\. Before that cost, the firm's "
        r"monthly contribution would rise by £(\d+) if it adopts the standard alone, "
        r"or £(\d+) if both firms adopt it\. What can the firm conclude about profit\?",
        prompt,
    )
    cinema = re.fullmatch(
        r"A cinema is considering a loyalty scheme that costs £(\d+) per month\. "
        r"The scheme would add £(\d+) in monthly contribution before its cost "
        r"if the rival cinema does not match it, but £(\d+) if it does\. What can "
        r"the cinema conclude about the effect on profit\?",
        prompt,
    )
    if standard:
        cost, low, high = map(int, standard.groups())
        answer = "Adopting the standard raises profit only if its rival adopts it too, because only then does the extra contribution cover the cost"
        expected = {
            answer,
            "Adopting the standard raises profit only if the firm adopts it alone, because only then does the extra contribution cover the cost",
            "Adopting the standard raises profit in both cases because both outcomes add contribution",
            "Adopting the standard lowers profit in both cases because the firm pays for it either way",
        }
    elif cinema:
        cost, high, low = map(int, cinema.groups())
        answer = "The scheme raises profit only if its rival does not match it, because only then does the extra contribution cover the cost"
        expected = {
            answer,
            "The scheme raises profit only when the rival matches it, because only then does the extra contribution cover the cost",
            "The scheme raises profit in both cases because both outcomes add contribution",
            "The scheme lowers profit in both cases because the cinema pays for it either way",
        }
    else:
        return None
    if not (0 < low < cost < high and set(choices) == expected):
        return None
    return answer, [
        f"Subtract the monthly cost £{cost} from the lower contribution £{low}, giving a profit change of −£{cost - low}.",
        f"Subtract the same cost from the higher contribution £{high}, giving a profit change of +£{high - cost}.",
    ]


def ocr_monopsony_choice(employer: str) -> tuple[str, list[str]]:
    if employer not in OCR_MONOPSONY_EMPLOYERS:
        raise ValueError("the employer is outside the labour-market task")
    return (
        f"In a local labour market, {employer} employs most specialist staff "
        "and faces an upward-sloping labour supply curve. Compared with a competitive "
        "labour market, what can its buying power allow?",
        [
            "Lower wages and fewer staff employed",
            "Higher wages and more staff employed",
            "Higher wages with exactly the same employment",
            "Higher employment because no workers need to be attracted by wages",
        ],
    )


def ocr_monopsony_work(prompt: str, choices: list[str]) -> tuple[str, list[str]] | None:
    for employer in OCR_MONOPSONY_EMPLOYERS:
        stem, options = ocr_monopsony_choice(employer)
        if (
            prompt == stem
            and len(choices) == len(options)
            and set(choices) == set(options)
        ):
            return options[0], [
                "The major employer faces an upward-sloping supply of labour, so the marginal cost of hiring exceeds the wage.",
                "Hiring where marginal revenue product equals marginal labour cost gives lower employment and a lower wage than in the competitive market.",
            ]
    return None


OCR_INCOME_ELASTICITY_SCOPE = "ocr-economics-income-elasticity-v1"
OCR_ELASTICITY_SPENDING_SCOPE = "ocr-economics-elasticity-spending-v1"
OCR_ECONOMICS_TABLE_RELATIONSHIP_SCOPE = "ocr-economics-table-relationship-v1"
OCR_ECONOMICS_RELATIONSHIP_RULES = {
    "relationship_3": ("Figure 1", "figure"),
    "relationship_4": ("Table 1", "table"),
}
OCR_ECONOMICS_FIGURE_RELATIONSHIP_PROMPT = (
    "Explain whether Figure 1 shows the expected relationship between real output per head "
    "and real household consumption per head from {first} to {last}. Use the figures."
)
OCR_ECONOMICS_TABLE_RELATIONSHIP_PROMPT = (
    "Using Table 1, explain the relationship between capital per worker and output per hour. "
    "Use figures to support the overall pattern and identify an exception."
)
OCR_ECONOMICS_IDENTIFICATION_PROMPT = (
    "Using Extract 1, identify the proposed policy and one limitation of the evidence."
)
OCR_ECONOMICS_POLICY_EVALUATION_PROMPT = "Using Extract 1, evaluate whether the proposed policy would improve resource allocation."
OCR_ECONOMICS_POLICY_EVALUATION_SCOPE = "ocr-economics-policy-allocation-v1"
OCR_ECONOMICS_ACTIVITY_EVALUATION_SCOPE = "ocr-economics-activity-evaluation-v1"
OCR_ECONOMICS_EVALUATION_SOURCES = {
    "evaluation_8": ("Extract 1",),
    "evaluation_12": ("Extract 2", "Extract 3"),
}
_OCR_ACTIVITY_FACTORS = {
    "micro-1": (
        "resource constraints",
        "output per unit of scarce land and skilled labour",
        "Scarce land or skilled workers can limit output even when demand increases. Moving a scarce input to a different use can raise output there at the opportunity cost of forgone production elsewhere.",
    ),
    "micro-2": (
        "shifts in demand and supply",
        "the average price and number of transactions",
        "A rise in demand with fixed supply conditions can raise price and transactions. A rise in supply can also increase transactions while lowering price, so the two mechanisms need separate price and quantity evidence.",
    ),
    "micro-3": (
        "changes in firms' costs",
        "average cost, revenue and operating profit",
        "A fall in unit costs can improve profit margins if selling prices and output are maintained. Changing sales or prices can also move profit without any cost change.",
    ),
    "micro-4": (
        "barriers to entry",
        "market share and the rate of new entry",
        "Lower entry barriers can make it easier for entrants to win customers from incumbents. Changes in market share also depend on how existing firms respond.",
    ),
    "micro-5": (
        "wage-setting conditions",
        "vacancy rates, employment and median hourly pay",
        "An increase in employers' demand for labour may raise wages and employment in a competitive market. A change in the supply of skilled labour can move employment and pay in different directions, while employer buying power affects the wage offered.",
    ),
    "micro-6": (
        "unpriced external costs",
        "emissions, consumption and third-party costs",
        "If buyers and sellers overlook third-party costs, private decisions can sustain too much activity and pollution. The effect on the index also depends on firms' and households' responses to any change in policy or prices.",
    ),
    "macro-1": (
        "spare capacity",
        "real output, investment and spare capacity",
        "With idle labour and equipment, firms can raise output when demand rises. "
        "When capacity is strained, the same demand can raise prices with less output growth.",
    ),
    "macro-2": (
        "real income",
        "real income per head, inflation and employment",
        "Higher real income increases what households can buy. If they spend some "
        "of it, additional demand can raise employment where firms can expand production.",
    ),
    "macro-3": (
        "government borrowing",
        "government borrowing and productive capacity",
        "Borrowing can finance investment that adds to capacity. It has a smaller "
        "long-run output effect if it mainly pays for current expenditure or displaces private investment.",
    ),
    "macro-4": (
        "exchange rates",
        "export volumes, import expenditure and the exchange rate",
        "A depreciation can make exports cheaper abroad and imports dearer at home. "
        "Volumes respond after contracts adjust if demand is sufficiently price-sensitive.",
    ),
    "macro-5": (
        "credit conditions",
        "lending, arrears and the cost of credit",
        "Easier credit can lower the cost of financing purchases or investment and "
        "increase lending. Effects on arrears depend on borrowers' ability to repay.",
    ),
}
AQA_ECONOMICS_DIAGRAM_SCOPE = "aqa-economics-equilibrium-diagram-v1"
AQA_ECONOMICS_DISCUSSION_SCOPE = "aqa-economics-policy-discussion-v1"
AQA_ECONOMICS_JUDGEMENT = "A judgement for or against the view earns credit if the preceding analysis supports it."
AQA_ECONOMICS_THEORY_SCOPE = "aqa-economics-theory-explanation-v1"
AQA_ECONOMICS_EVALUATION_SCOPE = "aqa-economics-theory-evaluation-v1"
AQA_ECONOMICS_CONCEPT_CHOICE_SCOPE = "aqa-economics-concept-choice-v1"
AQA_ECONOMICS_MULTIPLIER_INVESTIGATION_SCOPE = (
    "aqa-economics-multiplier-investigation-v1"
)
AQA_ECONOMICS_MULTIPLIER_EXPLANATION_SCOPE = "aqa-economics-multiplier-explanation-v1"
AQA_ECONOMICS_INVESTMENT_RECOMMENDATION_SCOPE = (
    "aqa-economics-investment-recommendation-v1"
)


def _aqa_multiplier_changes(
    extract_a: str, extract_b: str
) -> tuple[Decimal, Decimal] | None:
    if (
        "firms report spare capacity and a stable short-run aggregate supply schedule"
        not in extract_a
    ):
        return None
    number = r"(-?\d+(?:\.\d+)?)"
    evidence = re.search(
        rf"Additional autonomous investment against baseline changed from {number} million pounds per year to {number} million pounds per year\. "
        rf"Real output above the same baseline changed from {number} million pounds per year to {number} million pounds per year\.",
        extract_b,
    )
    if evidence is None:
        return None
    initial_investment, final_investment, initial_output, final_output = map(
        Decimal, evidence.groups()
    )
    return final_investment - initial_investment, final_output - initial_output


def _aqa_exchange_changes(
    extract_a: str, extract_b: str
) -> tuple[Decimal, Decimal] | None:
    if (
        "export and import demand become more price responsive after existing contracts expire"
        not in extract_a
    ):
        return None
    number = r"(-?\d+(?:\.\d+)?)"
    evidence = re.search(
        rf"Trade-weighted exchange-rate index changed from {number} to {number}\. "
        rf"Real net exports changed from {number} million pounds per year to {number} million pounds per year\.",
        extract_b,
    )
    if evidence is None:
        return None
    start_rate, end_rate, start_exports, end_exports = map(Decimal, evidence.groups())
    return end_rate - start_rate, end_exports - start_exports


def aqa_economics_multiplier_investigation_steps(
    prompt: str, extract_a: str, extract_b: str
) -> list[str] | None:
    trade = re.fullmatch(
        r"Assess the extent to which the data in the source insert support the claim "
        r"that a depreciation can raise net exports when demand elasticities and supply "
        r"capacity permit quantities to adjust in (.+)\.",
        prompt,
    )
    if trade and f"The activity index for {trade[1]} changed from " in extract_a:
        changes = _aqa_exchange_changes(extract_a, extract_b)
        if changes is None:
            return None
        rate, exports = changes
        support = (
            "The pair of changes is consistent with the claim."
            if rate < 0 and exports > 0
            else "The pair of changes does not show both a depreciation and improved net exports."
        )
        return [
            "Compare the trade-weighted index across the two printed dates to determine the direction of the currency change.",
            f"The exchange-rate index changes by {rate:+f} points in Extract B.",
            f"Real net exports change by {exports:+f} million pounds per year. {support}",
            "Extract A indicates contracts delay quantity adjustments. After they expire, more responsive demand and spare export capacity can improve net exports.",
            "Foreign demand and domestic spending may also have changed. The printed figures do not measure elasticities or isolate the effect of the exchange rate.",
            "The data support an assessment of how far the outcomes are consistent with the claim. They cannot establish that depreciation caused them.",
        ]
    case = re.fullmatch(
        r"Assess the extent to which the data in the source insert support the claim "
        r"that the multiplier makes the final increase in aggregate demand larger "
        r"than the initial injection in (.+)\.",
        prompt,
    )
    if (
        case is None
        or f"The activity index for {case[1]} changed from " not in extract_a
        or "The common baseline is estimated from the previous five years of data."
        not in extract_b
    ):
        return None
    changes = _aqa_multiplier_changes(extract_a, extract_b)
    if changes is None:
        return None
    injection, output = changes
    if injection <= 0:
        return None
    interpretation = (
        "The larger output increase is consistent with a multiplier above one."
        if output > injection
        else "The output increase is no larger than the injection, so this comparison does not support a multiplier above one."
    )
    ratio = f"{output / injection:.2f}"
    return [
        "Treat the increase in autonomous investment as the initial injection into aggregate demand.",
        f"Extract B shows additional investment rising by £{injection:f} million per year above its baseline.",
        f"The change in additional real output is £{output:f} million per year against the same baseline, a ratio of {ratio} to the injection. {interpretation}",
        "The first round of spending creates income, part of which is spent again. Successive rounds add to demand but become smaller because of leakages.",
        "Extract A reports spare capacity and stable short-run aggregate supply, so higher demand could lead to higher real output.",
        "Comparing real output with investment is indirect evidence about demand. The baseline is estimated and other spending or supply changes may have contributed, so it cannot identify the causal multiplier.",
    ]


def aqa_economics_multiplier_explanation_steps(
    prompt: str, extract_a: str, extract_b: str
) -> list[str] | None:
    if prompt == (
        "Explain the conditions under which a currency depreciation can improve the current-account balance. "
        "Use evidence from the source insert to apply your explanation."
    ):
        changes = _aqa_exchange_changes(extract_a, extract_b)
        if changes is None:
            return None
        rate, exports = changes
        return [
            "If depreciation passes through to prices, exports become cheaper to foreign buyers and imported goods become more expensive domestically.",
            "Export quantity can rise and import quantity fall. Under standard conditions the sum of absolute export and import demand elasticities must exceed one for the resulting trade gain to dominate.",
            "Extract A warns existing contracts delay the quantity response. The higher import bill can worsen the balance before quantities adjust.",
            "Exporters need spare capacity to meet the extra orders. Imported inputs can raise costs and inflation can offset some of the real exchange-rate gain.",
            f"Extract B shows a {rate:+f}-point exchange-rate change and a {exports:+f} million pounds per year real net export change, without identifying elasticities or causation.",
            "The current account also contains net income and transfers. An improvement in trade raises the overall balance only to the extent that other components do not offset it.",
        ]
    if prompt != (
        "Explain how an increase in autonomous investment can create a multiplied increase "
        "in national income. Use evidence from the source insert to apply your explanation."
    ):
        return None
    changes = _aqa_multiplier_changes(extract_a, extract_b)
    if changes is None or changes[0] <= 0:
        return None
    injection, output = changes
    return [
        f"Extract B shows a £{injection:f} million annual increase in autonomous investment, the initial injection into aggregate demand.",
        "Investment orders pay equipment suppliers and workers. Their income rises in the first round.",
        "Recipients spend part of the additional income domestically, increasing revenue and income in other businesses.",
        "Each successive round adds income, but saving, taxation and imports reduce the amount that passes into the next round.",
        "Extract A reports spare capacity and stable short-run supply. Firms can meet extra demand by producing more, so nominal spending can translate into higher real national income.",
        f"Extract B records a change in real output of £{output:f} million per year. The common baseline is estimated, so this observation cannot isolate the multiplier.",
    ]


def aqa_economics_investment_recommendation_steps(
    prompt: str, extract_a: str, extract_b: str, extract_c: str, extract_d: str
) -> list[str] | None:
    trade = re.fullmatch(
        r"After considering Extract D and the evidence in Extracts A, B and C, "
        r"would you recommend a package that improves export productivity rather than targeting the exchange rate alone "
        r"for (.+)\? Justify your recommendation\.",
        prompt,
    )
    if trade and f"The activity index for {trade[1]} changed from " in extract_a:
        changes = _aqa_exchange_changes(extract_a, extract_b)
        if (
            changes is None
            or "improves export productivity rather than targeting the exchange rate alone"
            not in extract_c
            or "Bank lending criteria and electricity tariffs changed during the survey period."
            not in extract_d
        ):
            return None
        rate, exports = changes
        return [
            "Productivity support can lower export unit costs or improve quality, strengthening competitiveness without relying on repeated depreciations.",
            "If exporters can increase capacity and sell the additional output, better competitiveness can increase export sales and real net exports.",
            "Extract A reports delayed quantity adjustments after depreciation. Targeting only the exchange rate risks a period of higher import costs before exports respond.",
            f"Extract B shows an exchange-rate index change of {rate:+f} points beside a real net export change of {exports:+f} million pounds per year. The figures identify no causal exchange-rate effect.",
            "The proposal in Extract C consumes finance and administrative capacity. Investment and training take time and may have low returns if support is poorly targeted.",
            "Extract D records changes in lending criteria and tariffs that may also affect spending. Compare productivity support with measures that address export bottlenecks directly or help viable firms reach foreign markets sooner.",
            "Support the package if weak productivity is a persistent obstacle and benefits justify costs. If evidence instead shows a temporary relative-price problem or limited project returns, delay or choose a more targeted response.",
        ]
    case = re.fullmatch(
        r"After considering Extract D and the evidence in Extracts A, B and C, "
        r"would you recommend a temporary programme of high-return public investment "
        r"for (.+)\? Justify your recommendation\.",
        prompt,
    )
    if (
        case is None
        or f"The activity index for {case[1]} changed from " not in extract_a
    ):
        return None
    changes = _aqa_multiplier_changes(extract_a, extract_b)
    if (
        changes is None
        or changes[0] <= 0
        or "Policymakers are considering a temporary programme of high-return public investment."
        not in extract_c
        or "The budget is fixed for two years. Staff would transfer from existing projects."
        not in extract_c
        or "Bank lending criteria and electricity tariffs changed during the survey period."
        not in extract_d
    ):
        return None
    injection, output = changes
    return [
        "Extract C proposes temporary public investment. Contracts create demand directly and the incomes they pay can generate further consumption.",
        "Extract A reports spare capacity and stable short-run supply. If firms can use that spare capacity, additional spending can raise output with less price pressure.",
        f"Extract B shows a £{injection:f} million annual investment change alongside a £{output:f} million annual real-output change. This comparison gives an indication of the possible scale of the effect.",
        "Extract D records changes in lending criteria and electricity tariffs. Credit availability and production costs may therefore have changed too. The figures therefore cannot measure the programme's causal impact or prove that its specific projects will pay off.",
        "Productive infrastructure can lower private production costs, but project delays, imported inputs and the opportunity cost of funds or administrative capacity can reduce the benefit. At capacity there is also a risk of inflation or crowding out.",
        "Lower interest rates could stimulate credit-financed spending faster if transmission is strong, though they are less targeted. Supply-side measures that remove private investment bottlenecks may help more when demand is sufficient.",
        "Recommend a limited programme if appraisal shows strong returns and feasible delivery while spare capacity persists. Delay or choose a more targeted alternative if costs, implementation lags or competing uses outweigh those gains.",
    ]


def solve_aqa_economics_concept_choice(item: dict) -> dict | None:
    if item.get("kind") != "multiple_choice" or item.get("marks") != 1:
        return None
    distractors: set[str] | None = None
    premise = re.fullmatch(
        r"Demand is price (inelastic|elastic)\. Which outcome follows from a "
        r"(rise|fall) in price, other things equal\?",
        item["prompt"],
    )
    if premise is not None:
        elasticity, price_change = premise.groups()
        same_direction = elasticity == "inelastic"
        expenditure_rises = (price_change == "rise") == same_direction
        direction = "rises" if expenditure_rises else "falls"
        expected = rf"Total expenditure(?: on the product)? (?:{direction}|must {direction.removesuffix('s')})"
        response = "smaller" if same_direction else "larger"
        steps = [
            f"With price-{elasticity} demand, the percentage quantity change is {response} than the percentage price change.",
            f"Quantity moves against price, so their product, total expenditure, {direction}.",
        ]
    elif item["prompt"] == "Which change represents an increase in opportunity cost?":
        expected = (
            "More of one product must be sacrificed to produce an extra unit of another"
        )
        distractors = {
            "Less of one product must be sacrificed to produce an extra unit of another",
            "The money price of one product rises in line with the general price level",
            "The same output of both products can be produced with fewer resources",
        }
        steps = [
            "An increase in opportunity cost means giving up more of the next best alternative for each extra unit."
        ]
    elif (
        item["prompt"] == "Which behaviour is most consistent with bounded rationality?"
    ):
        expected = r"Using a simple rule of thumb because information is costly"
        steps = [
            "Bounded rationality allows limited information or costly search, so a decision-maker uses a rule of thumb instead of a fully informed optimum."
        ]
    elif item["prompt"] == "Which statement about a firm's costs is correct?":
        expected = r"Marginal cost crosses average cost at the minimum of average cost"
        steps = [
            "An additional unit pulls average cost down when its marginal cost is below the existing average and up when its marginal cost is above the average.",
            "Average cost reaches its minimum where marginal cost changes from below average cost to above it.",
        ]
    elif item["prompt"] == "Which feature is most likely to make a market contestable?":
        expected = r"Low sunk costs for firms entering and leaving"
        steps = [
            "Low irrecoverable costs make it easier for rivals to enter when prices are high and leave if it is unprofitable."
        ]
    elif (
        item["prompt"]
        == "Which outcome is associated with a monopsonistic labour market?"
    ):
        expected = r"A powerful employer can hold wages below the competitive level"
        steps = [
            "A buyer of labour with market power can face an upward-sloping labour supply curve and pay below the competitive wage by restricting hiring."
        ]
    elif (
        item["prompt"]
        == "Which change would unambiguously make a Lorenz curve show less income inequality?"
    ):
        expected = r"The curve moves closer to the line of equality"
        steps = [
            "If cumulative income shares at each population percentile move towards equal shares, the distribution becomes more equal."
        ]
    elif (
        item["prompt"]
        == "Production creates an external cost. Which quantity is normally socially efficient?"
    ):
        expected = (
            r"The output where social marginal cost equals social marginal benefit"
        )
        steps = [
            "Include the external cost in marginal cost when evaluating output for society.",
            "Find the usual interior optimum where the social marginal gain from another unit equals its social marginal cost.",
        ]
    elif (
        item["prompt"]
        == "Which measure is most useful when comparing average material living standards over time?"
    ):
        expected = r"Real GDP per head"
        distractors = {
            "Nominal GDP per head",
            "Total real GDP",
            "Total nominal GDP",
        }
        steps = [
            "Compare output in constant prices so inflation does not appear as higher output.",
            "Divide real output by population to compare the average amount per person.",
        ]
    elif (
        item["prompt"]
        == "The marginal propensity to consume rises. What happens to the simple multiplier?"
    ):
        expected = r"It becomes larger"
        steps = [
            "In the simple model the multiplier is one divided by one minus the marginal propensity to consume.",
            "A higher propensity to consume makes that denominator smaller and increases the multiplier.",
        ]
    elif (
        item["prompt"]
        == "Which combination is most consistent with a positive output gap?"
    ):
        expected = r"Actual output exceeds the economy's sustainable trend"
        steps = ["A positive output gap means actual output is above potential output."]
    elif (
        item["prompt"]
        == "A central bank raises its policy interest rate. Which is the most likely short-run effect?"
    ):
        expected = r"Credit-financed consumption and investment weaken"
        steps = [
            "A higher policy rate usually raises the cost of new borrowing.",
            "Some credit-financed consumption and investment become less attractive.",
        ]
    else:
        return None
    options = [choice for choice in item["choices"] if re.fullmatch(expected, choice)]
    if len(options) != 1:
        raise ValueError(
            "the printed Economics question requires one correct concept option"
        )
    if distractors is not None and (
        len(item["choices"]) != 4 or set(item["choices"]) != {options[0], *distractors}
    ):
        raise ValueError("Unexpected distractors in the printed Economics question")
    return {
        "answer": options[0],
        "steps": steps,
        "mark_points": options,
        "evidence_ids": [],
        "verified_scope": AQA_ECONOMICS_CONCEPT_CHOICE_SCOPE,
    }


_THEORY_EVALUATIONS = {
    "investment in new technology will always increase a firm's profit": [
        "New technology can raise output per worker. At an unchanged wage, this lowers labour cost per unit and can reduce average total cost.",
        "At unchanged selling prices and sales volumes, a lower average cost raises profit. Technology that improves quality may also let a firm sell more or charge a higher price.",
        "Installation, training and maintenance raise costs and may disrupt production. The firm may earn less during implementation even if it later produces more efficiently.",
        "If demand is weak, extra capacity can remain idle. Competitors may adopt the same technology or cut prices, passing some of the cost reduction on to customers.",
        "An investment must outperform feasible alternatives such as training staff or improving an existing process. Compare costs, achievable sales, risks and the time over which the investment will pay off.",
        "Profit can increase when sales and cost savings outweigh the additional costs over the technology's useful life. The result depends on demand, implementation and the firm's competitive position.",
    ],
    "removing barriers to entry is sufficient to protect consumers from monopoly power": [
        "Lower barriers make entry and exit easier. When sunk costs are low, a rival can enter to undercut high prices without risking a large unrecoverable investment.",
        "A credible threat of entry can limit the incumbent's mark-up and encourage better quality, even before a rival takes any sales.",
        "Entry may remain slow if capacity takes time to build. An incumbent may also use loyalty arrangements, exclusive access or retaliation to frustrate new firms.",
        "Consumers still need information and feasible switching. If buyers cannot compare quality or leave their supplier, new entry may have little effect on market power.",
        "Competition enforcement can address exclusion or coordination; consumer information and switching rules can make entry more effective. Regulation also costs money and requires reliable information.",
        "Entry reform can protect consumers where entry is credible and buyers can switch. Where those conditions are absent, it is unlikely to be sufficient by itself.",
    ],
    "increasing competition is the best way to improve consumer welfare in a market": [
        "Effective rivals can constrain mark-ups, reducing prices and expanding output. At unchanged quality, consumers who buy or keep more income gain surplus.",
        "Competition may also encourage quality improvements and innovation as firms try to attract or retain customers.",
        "If production has substantial economies of scale, many small providers can duplicate infrastructure and raise costs. Low prices can also matter less than reliability or safety.",
        "Disclosure or common standards can improve choices where buyers lack information. In a natural monopoly, price or access regulation may yield greater benefits than duplicating the network.",
        "Enforcement and regulation have costs and can be captured or poorly designed. Judge the alternatives against prices, quality, access and the time consumers wait for benefits.",
        "Competition is strongest when buyers can compare and switch and entry is viable. Where infrastructure scale or serious information failures dominate, targeted regulation can protect welfare more effectively.",
    ],
    "an indirect tax is the best way to correct a negative externality in production": [
        "When production imposes costs on others, private marginal cost lies below social marginal cost. The unregulated market produces too much relative to the social optimum.",
        "A per-unit tax equal to marginal external cost at the efficient output can raise the effective marginal cost facing firms and reduce output toward that point.",
        "A useful tax changes incentives whenever firms can reduce taxable harm. Its incidence and output response depend on demand and supply elasticities.",
        "The regulator may lack reliable harm or cost estimates. A tax unrelated to actual emissions gives weaker incentives to adopt cleaner methods and may burden households with few substitutes.",
        "An emissions standard can impose a clear safety floor; tradable permits can cap emissions while letting lower-cost firms make more reductions. Both require measurement and enforcement.",
        "A tax is often suitable when harm is measurable and marginal damage changes gradually. A cap or standard may be preferable when exceeding a threshold is particularly costly.",
    ],
    "maintaining low inflation should take priority over reducing unemployment": [
        "Low and stable inflation protects purchasing power and gives households and firms more confidence when making long-term decisions.",
        "When spending exceeds productive capacity, tightening policy can reduce inflationary pressure. Weaker demand can also slow output and increase cyclical unemployment.",
        "If unemployment is high because demand is weak, support can raise employment with little inflation while spare capacity persists.",
        "A supply shock can raise inflation and unemployment together. Tighter demand policy can limit second-round price increases but cannot restore the lost supply.",
        "Timely targeted employment measures can limit scarring while a credible medium-term inflation objective anchors expectations. Judge both against the cause and persistence of the shock.",
        "Inflation deserves priority when excess demand or unanchored expectations threaten lasting price instability. When demand is weak and expectations are stable, reducing cyclical unemployment may matter more in the short run.",
    ],
    "higher interest rates are the best response to above-target inflation": [
        "A higher policy rate usually raises borrowing costs and increases the reward for saving. Credit-financed consumption and investment can fall.",
        "Less spending reduces aggregate demand. If excess demand was pushing against capacity, this can limit firms' ability to raise prices and bring demand-pull inflation down.",
        "Transmission can be delayed by fixed-rate contracts and by weak pass-through from the policy rate. The cost can include lower output, investment and employment.",
        "A rate rise cannot directly restore disrupted supplies. It can restrain second-round wage and price increases, but tight policy can worsen a downturn caused by a supply shock.",
        "Fiscal restraint can reduce excess demand, with distributional and political costs. Improving supply addresses a bottleneck more directly, although the benefits may come slowly.",
        "Rates are a strong response when excessive spending is the main cause and credit transmission works. The case is weaker for a temporary supply shock while inflation expectations remain anchored.",
    ],
    "increasing government investment is the most effective way to raise real output": [
        "Government investment is an injection into aggregate demand. Orders for construction and equipment create income for suppliers and workers.",
        "Spending from this extra income creates a multiplier. More of the injection becomes real output where spare capacity is available and the marginal leakages into saving, taxes and imports are small.",
        "Effective infrastructure can lower private production costs and raise potential output. Delays, weak targeting and cost overruns reduce the gain and use resources with competing uses.",
        "If capacity is already constrained, extra spending may raise prices or crowd out private activity rather than generating much extra real output.",
        "Temporary tax measures or monetary easing can support spending faster in some downturns. Training or measures that improve private investment incentives may address supply constraints more directly.",
        "Investment is strongest when both spare capacity and productive projects are available. Compare speed, borrowing cost and long-run returns with other policies before calling it the most effective.",
    ],
    "better consumer information is more effective than regulation at improving economic decision making": [
        "Information disclosure can reduce asymmetric information by letting consumers compare price, quality and risks. Better choices and more switching can reward suppliers that offer better value.",
        "Information preserves choice and can be less costly to enforce than a detailed rule. It works best when the message is credible, simple and available when people choose.",
        "Consumers can still ignore complex disclosures, follow defaults or give too much weight to the immediate price. Disclosure does not reliably prevent high costs where consumers face serious risks and cannot easily switch.",
        "Regulation can set minimum standards or stop a harmful practice even when consumers do not read warnings. It can also restrict legitimate choices or raise compliance costs if the regulator lacks good information.",
        "For example, standardised total-cost labels can help active comparison shoppers, while minimum safety standards can protect consumers who cannot check hidden hazards before buying.",
        "Information is preferable when the main barrier is the cost of comparison. Where bounded attention persists and the harm is severe, a proportionate regulation may improve decisions or outcomes more reliably.",
    ],
    "more progressive taxation is the best policy for reducing income inequality": [
        "More progressive tax means higher-income households pay a larger fraction of their income. Holding market incomes fixed, increasing that difference compresses disposable income gaps.",
        "If the revenue funds transfers or benefits taken up by low-income households, the direct reduction in inequality can be stronger. Higher marginal rates may also encourage avoidance or change work and investment decisions.",
        "Compare targeted transfers. They can direct resources to households with little taxable income, where a higher top rate by itself does not raise income. Eligibility errors, low take-up and abrupt withdrawal rates can limit the result.",
        "Wage progression, skills and childcare can narrow the market-income gap before taxes. These may address persistent causes of inequality, although the benefits take longer and depend on access.",
        "Judge success using disposable income and the affected distribution rather than the top statutory rate alone. Costs, compliance and the design of the tax base matter alongside the schedule.",
        "Progressive taxation is a strong instrument for immediate redistribution where the base is enforceable, especially when paired with transfers. Where low earnings drive persistent inequality, changing earning opportunities is also needed.",
    ],
    "improving labour mobility is the best way to reduce the economic cost of scarce resources": [
        "Opportunity cost is the best alternative forgone. When skills or workers cannot move to sectors with vacancies, labour is underused in some places while more valuable output is forgone elsewhere.",
        "Retraining or relocation assistance can reduce switching costs and improve matching. Higher employment and productivity can increase output from existing resources.",
        "Training takes time and skilled workers may still face housing, care or transport constraints. Mobility cannot create viable jobs where the main problem is weak demand rather than mismatch.",
        "Investment in technology and capital can reduce the resources required per unit of output. Infrastructure or demand support may be more effective where the constraint is transport, productive capacity or too few vacancies.",
        "Each intervention also uses scarce public and private resources. Compare the output gained with what its finance, time and labour could have produced elsewhere.",
        "Mobility is most effective where vacancies coexist with structural unemployment and barriers can be removed at reasonable cost. Other policies dominate when a lack of jobs or productive capital is the main constraint.",
    ],
    "growth in real GDP per head is the best indicator of improved economic performance": [
        "Real GDP per head measures constant-price output per person. It helps distinguish genuine growth from higher prices or population and indicates how average material output has changed.",
        "Its broad coverage and consistent time series help compare performance over time. Rising average output can give households more goods and services and enable an expanded tax base.",
        "An average says little about distribution, unemployment or inflation stability. The same growth can coexist with stagnant median incomes, fewer hours of paid work for some groups or pressure on prices.",
        "Growth may rely on depletion, pollution or borrowing and may omit improvements in unpaid activity and service quality. It is therefore an incomplete measure of sustainable performance or wellbeing.",
        "Compare unemployment, productivity, prices, household income distribution and environmental measures. The relevant mix depends on the objective and whether the period includes temporary shocks.",
        "Real GDP per head is a strong starting measure for material output. A broader set is more reliable for judging inclusive and sustainable performance, especially when the indicators move in different directions.",
    ],
    "interventionist supply-side policy is more effective than free-market reform at improving economic performance": [
        "Public investment and training can address infrastructure bottlenecks, knowledge spillovers and skills gaps that private firms underfund.",
        "Better transport and skills can raise productivity and potential output. The pay-off may be delayed and depends on scheme quality and whether private activity is crowded in or displaced.",
        "Free-market reform can reduce barriers to entry and strengthen incentives to innovate, lower costs and allocate resources efficiently. Effects depend on effective competition and whether removing a rule exposes consumers or workers to market failures.",
        "Subsidies or government projects may be poorly targeted or captured by incumbent firms. Conversely, a market alone may fail to supply public infrastructure or training with wider benefits.",
        "Compare costs, fiscal capacity, timescale and the main barrier to higher productivity. A mixed design can use public funding for shared inputs while keeping delivery and entry competitive.",
        "Intervention is strongest where there is clear underinvestment or a public-good problem. Reform may do more where restrictive entry and weak competition are the binding constraints, so the ranking depends on the diagnosis.",
    ],
    "currency depreciation is the best way to reduce a persistent current-account deficit": [
        "A depreciation can make exports cheaper abroad and imports dearer at home. If export and import volumes respond sufficiently, the trade balance and hence the current account can improve.",
        "Initially existing contracts can keep quantities fixed while the domestic-currency import bill rises. Later improvement depends on demand elasticities, pricing decisions, spare capacity and the availability of substitutes.",
        "More expensive imported energy and inputs can raise inflation and costs. This may erode the real exchange-rate gain, while depreciation does not directly fix a deficit driven by net income payments.",
        "Supply-side improvements can strengthen export capacity and quality, although they take time. Action to address excessive domestic spending may cut imports more rapidly but risks weaker output and employment.",
        "Compare the cause and persistence of the deficit. A price competitiveness problem is different from weak non-price competitiveness, capacity limits or high foreign income outflows.",
        "Depreciation is attractive when price competitiveness is the main issue, pass-through and volume response are favourable and inflation is manageable. A persistent structural deficit is likely to require complementary changes.",
    ],
}


def aqa_economics_theory_evaluation_steps(prompt: str) -> list[str] | None:
    request = re.fullmatch(
        r"Evaluate the view that (.+)\. Use relevant economic theory and your economic knowledge\.",
        prompt,
    )
    return _THEORY_EVALUATIONS.get(request[1]) if request else None


_THEORY_EXPLANATIONS = {
    "Explain how increasing labour productivity can affect a firm's average costs and profit.": [
        "Higher labour productivity means more output per worker or hour. At an unchanged wage, the firm incurs less labour cost per unit of output.",
        "Lower labour cost per unit can reduce average total cost when other unit costs stay the same. If output rises, unchanged fixed costs are spread across more units.",
        "At an unchanged price and sales volume, a lower average cost increases the margin per unit and raises total profit.",
        "When demand is strong enough for the firm to sell extra units, higher output can also increase revenue. Additional unsold output generates no revenue.",
        "Productivity gains that require higher wages, training or capital spending can raise other costs. Profit only rises if revenue gains and savings exceed those costs.",
    ],
    "Explain how low sunk costs can make a concentrated market contestable and influence the behaviour of incumbent firms.": [
        "A sunk cost cannot be recovered on exit. Low sunk costs mean a new firm risks less if entry fails or only remains profitable briefly.",
        "High incumbent prices can then attract an entrant that offers a lower price and leaves when its margin disappears.",
        "The risk of losing sales can induce incumbents to limit mark-ups or improve quality even when few firms currently operate.",
        "For example, an entrant using hired equipment can withdraw with less loss than one that must build a dedicated network.",
        "The threat depends on other entry and switching barriers. Low sunk costs alone have limited effect where an entrant lacks essential access or customers cannot move.",
    ],
    "Explain how price elasticity of demand affects the change in a firm's total revenue following an increase in price.": [
        "Total revenue is price times quantity sold, so the firm gains more per unit but normally sells fewer units after raising price.",
        "Price elasticity of demand compares the percentage fall in quantity demanded with the percentage increase in price.",
        "Over a range of inelastic demand, quantity falls proportionally less than price rises. On a continuous inelastic segment, raising price increases revenue.",
        "With elastic demand the quantity response is proportionally larger, so the same direction of price change reduces total revenue. Unit elasticity gives unchanged revenue locally.",
        "Elasticity can differ along the demand curve and with time for consumers to substitute. A larger price change needs evidence on elasticity over the relevant range.",
    ],
    "Explain why a negative externality in production can cause a market to allocate too many resources to a product.": [
        "A production externality imposes a cost on a third party that is absent from the producer's private cost, such as pollution-related health damage.",
        "Social marginal cost is the producer's private marginal cost plus the marginal external harm.",
        "The unregulated market equates the marginal benefit of consumption with private marginal cost, ignoring the harm caused by an extra unit.",
        "The socially efficient quantity is lower when marginal social cost exceeds private marginal cost and marginal benefit falls as output rises.",
        "For the extra units between efficient and market output, the marginal harm and production cost exceed consumers' marginal benefit. Those units create a welfare loss and draw too many resources into production.",
    ],
    "Explain how a fall in aggregate demand can create a negative output gap and cyclical unemployment.": [
        "Lower household, business, government or foreign spending reduces planned demand for domestic output.",
        "Firms receive fewer orders and initially accumulate unwanted inventories. They reduce production to match weaker sales.",
        "If sustainable productive capacity is unchanged, actual real output below potential output produces a negative output gap and unused capacity.",
        "Lower production reduces the derived demand for labour. Firms may reduce hours or employment, increasing demand-deficient unemployment.",
        "The scale and timing depend on how quickly firms adjust employment and how strongly income and spending respond. A later recovery in demand can reverse the cyclical loss.",
    ],
    "Explain how an increase in the policy interest rate can reduce demand-pull inflation.": [
        "Higher policy rates tend to raise household and business borrowing costs.",
        "Households postpone some credit-financed purchases and businesses cancel projects whose expected returns no longer cover borrowing costs.",
        "Lower consumption and investment reduce aggregate demand, easing pressure on productive capacity.",
        "With less excess demand, firms have less ability to raise prices. The overall price level can still rise, but more slowly.",
        "The effect depends on how quickly the policy rate is passed through. Existing fixed-rate borrowing and the share of spending financed by credit can change the timing and size of the response.",
    ],
    "Explain how an increase in autonomous investment can create a multiplied increase in national income.": [
        "The initial investment raises aggregate demand independently of current income.",
        "Orders for equipment and construction pay suppliers and workers, increasing their income in the first round.",
        "Those recipients spend some of their additional disposable income. Their purchases create income for other firms and workers.",
        "Successive rounds add to the first injection; saving, taxes and imports make each round smaller. Stronger domestic spending from extra income raises the multiplier.",
        "Spare productive capacity lets firms meet the orders with extra output. Near capacity more of the extra spending may instead raise prices.",
    ],
    "Explain how bounded rationality and the use of rules of thumb can cause consumers to choose a product that does not maximise their utility.": [
        "Consumers have limited information, time and processing capacity, so comparing every option may cost more than further search seems worth.",
        "A rule of thumb, such as selecting a familiar brand or accepting a default, saves search and decision effort.",
        "The rule can screen out alternatives by reputation rather than by their price and quality. For example, a familiar brand may cost more without meeting the buyer's needs better.",
        "If a cheaper overlooked product meets the same needs, buying it would leave more income for other goods and raise total utility. The rule has therefore led to a potentially suboptimal choice.",
        "Persistent reliance on the same rule may also reduce switching and weaken the pressure on firms to offer better value, reinforcing the welfare loss.",
    ],
    "Explain how income inequality after taxes and transfers could fall through progressive taxation and targeted benefits.": [
        "Disposable income is market income after direct taxes and cash transfers.",
        "When the average effective tax rate rises with income, higher-income households lose a larger share of their market income in tax.",
        "If transfers go mainly to lower-income households, their disposable income rises relative to the amount they earned in the market.",
        "Taken together, the tax and transfer changes narrow relative gaps and raise the income share of lower-income groups. On comparable population and income definitions, the Lorenz curve moves toward equality and the Gini coefficient falls.",
        "The effect depends on effective rates, compliance and benefit take-up. A withdrawal rate or behavioural response can reduce the gain without changing the direct incidence of the policy.",
    ],
    "Explain why allocating more resources to capital goods creates an opportunity cost in terms of current consumer goods.": [
        "At a point on the production possibility frontier, available labour and capital are fully employed given current productivity.",
        "To make more capital goods, producers divert some of those resources from consumer goods. The economy moves along the current frontier rather than gaining extra resources immediately.",
        "The loss of consumer goods is the alternative forgone. The opportunity cost of an extra unit of capital goods is the consumer output sacrificed to make it.",
        "If resources become less suitable for capital-goods production as more are moved, increasing amounts of consumer output must be given up for each additional unit.",
        "Extra capital can later expand productive capacity and shift the frontier outward. That prospective gain follows the initial trade-off and does not remove it.",
    ],
    "Explain the main limitations of using real GDP per head to compare living standards over time.": [
        "Dividing output by population gives an average per person, and deflating it allows output to be compared in constant prices.",
        "The average hides income distribution: gains concentrated at the top can raise GDP per head while the median household sees little material improvement.",
        "GDP excludes much unpaid work. A move from unpaid care to paid care can raise measured output even when the amount of care is unchanged.",
        "Shorter leisure time, pollution or resource depletion can accompany more production. GDP can rise while these costs lower welfare.",
        "An aggregate price index can differ from the costs facing particular households, and measurement revisions or quality changes can distort comparisons across years. Use distributional and wellbeing measures alongside the output trend.",
    ],
    "Explain how interventionist supply-side policies can increase an economy's productive capacity.": [
        "Productive capacity is the sustainable output available with the country's resources and technology.",
        "State-funded training can correct underinvestment in transferable skills, raising the output each worker can produce with given equipment.",
        "Transport and communications investment can reduce delays and allow labour and goods to move more efficiently, increasing the usable services from existing resources.",
        "Research support can speed the adoption of better methods. Higher productivity and a larger effective capital stock shift the production possibility frontier outward.",
        "Potential output rises so the economy can sustain more real activity before encountering capacity pressure. Training and infrastructure take time, and poor targeting or crowding out can limit the gain.",
    ],
    "Explain the conditions under which a currency depreciation can improve the current-account balance.": [
        "A depreciation lowers the currency's external value. With pass-through, exports become cheaper to foreign buyers and imports become dearer in domestic currency.",
        "Export volumes can rise and import volumes can fall. The trade balance improves only if those quantity changes outweigh the higher domestic-currency cost of each imported unit.",
        "Under standard assumptions and a trade balance initially near equilibrium, the sum of the absolute export and import demand elasticities must exceed one for that volume response to dominate.",
        "Existing contracts and slow substitution can initially hold volumes fixed, so the import bill rises before adjustment. Later quantity changes can reverse that initial deterioration.",
        "Firms need spare capacity and competitive goods to expand exports. Imported input costs, inflation and changes in net income flows can offset a trade improvement, so the whole current account need not improve automatically.",
    ],
}


def aqa_economics_theory_steps(prompt: str) -> list[str] | None:
    return _THEORY_EXPLANATIONS.get(prompt)


def aqa_economics_discussion_steps(
    prompt: str, extract_a: str, extract_c: str
) -> list[str] | None:
    request = re.fullmatch(
        r"Discuss the view that (?P<claim>.+)\. Use the extracts about "
        r"(?P<case>.+) and your economic knowledge\.",
        prompt,
    )
    if request is None:
        return None
    case = request["case"]
    if (
        request["claim"]
        == "interventionist supply-side policy is more effective than free-market reform at improving economic performance"
        and _AQA_SUPPLY_INVESTMENT_PREMISE in extract_a
        and "targeted training and infrastructure investment" in extract_c
    ):
        return [
            f"Extract A gives two supply constraints in {case}. Skills and delays can leave firms "
            "producing less from the same labour and equipment.",
            "Training can raise output per worker. Better transport can shorten delivery times and reduce interruptions. "
            "The targeted investment proposed in Extract C can therefore increase potential output if it reaches those constraints.",
            "There is a case for intervention when firms cannot capture all the benefits of training or cannot coordinate shared infrastructure. "
            "The expected productivity gain still needs to justify the resources diverted from other projects.",
            "Free-market reform can reduce barriers to entry and strengthen incentives to invest and innovate. "
            "That can improve productivity without a large public programme, but may leave underprovided skills or shared networks unresolved.",
            "Delivery delays, weak targeting and cost overruns reduce the value of intervention. "
            "Market reforms can also have adjustment costs and unequal gains if workers or firms cannot adapt quickly.",
            "Intervention is more defensible where skills and infrastructure failures are the binding constraints and projects can be delivered well. "
            "Free-market reform may be more effective where entry barriers or weak competitive incentives are the main problem.",
        ]
    if (
        request["claim"]
        == "an indirect tax is the best way to correct a negative externality in production"
        and _AQA_UNPRICED_COST_PREMISE in extract_a
        and "an indirect tax calibrated to the estimated external cost" in extract_c
    ):
        return [
            f"Extract A reports an unpriced production cost in {case}. Firms base output on private costs, "
            "so units can be produced even when their full social cost is greater than their benefit.",
            "Extract C proposes a tax calibrated to that cost. A per-unit tax equal to the marginal "
            "external cost at the efficient output can raise the cost facing firms and reduce output toward that level.",
            "Measurement matters: a tax below the true cost leaves excess output, and a tax above it "
            "can deter production whose benefit exceeds its social cost.",
            "The response depends on price elasticity and what the tax measures. Where demand is inelastic, "
            "customers may bear more of the charge while output changes little. A tax tied to harm can also reward cleaner production.",
            "Where harm is concentrated or the marginal cost is hard to estimate, an enforceable standard "
            "can directly constrain harmful practices. A standard still needs monitoring and can increase compliance costs.",
            "The best instrument depends on whether harm can be measured, who bears the burden and how readily firms can reduce it. "
            "A calibrated tax is defensible when producers respond to it and monitoring costs are manageable. A standard may be stronger for urgent local harm.",
        ]
    if (
        request["claim"]
        == "investment in new technology will always increase a firm's profit"
        and "raises output per worker and lowers unit costs after an initial installation expense"
        in extract_a
        and "a time-limited investment allowance for productivity-enhancing technology"
        in extract_c
    ):
        return [
            f"Extract A reports higher output per worker and lower unit costs in {case}. At unchanged prices and sales volumes, lower unit costs increase operating profit.",
            "The same extract reports an installation expense. Training, disruption and ongoing maintenance can also absorb savings before profit improves.",
            "Expansion can raise sales where demand is strong. If demand is weak, spare capacity or discounts can reduce the return on the investment.",
            "Competitors may adopt similar technology or cut prices, passing some of the unit-cost savings to customers.",
            "Extract C proposes a temporary investment allowance, which can reduce after-tax project costs for eligible firms. A firm could instead improve skills or its existing process at lower risk.",
            "Profit increases when expected cost savings and extra contribution exceed the relevant costs over the useful life. The extract supports the possibility of a gain without establishing that every project clears that threshold.",
        ]
    if (
        request["claim"]
        == "better consumer information is more effective than regulation at improving economic decision making"
        and "A verified comparison tool has reduced search costs" in extract_a
        and "a verified comparison service with simplified disclosures" in extract_c
    ):
        return [
            f"Extract A reports that buyers in {case} learned that an offer represented better value at the same price. Easier comparison can correct information failure and improve their choices.",
            "A credible comparison service can reduce search costs and encourage switching, which rewards suppliers offering better price or quality.",
            "The simplified disclosures in Extract C help only if buyers see, understand and act on them. Complex risks, limited attention or urgent purchases can leave them exposed.",
            "A minimum standard can prevent harmful practices even among buyers who never consult the comparison. Poorly designed rules can raise costs or restrict legitimate choice.",
            "Compare the expected reduction in poor decisions with enforcement costs and any loss of choice. Information and a limited rule can complement each other.",
            "The extract supports information when search costs are the key problem. A credible rule may be more effective where the main risk is hard to observe or the harm is severe.",
        ]
    if (
        request["claim"]
        == "increasing government investment is the most effective way to raise real output"
        and "firms report spare capacity and a stable short-run aggregate supply schedule"
        in extract_a
        and "a temporary programme of high-return public investment" in extract_c
    ):
        return [
            f"The public investment proposed in Extract C raises demand for construction and capital goods in {case}, increasing suppliers' orders and workers' income.",
            "The spare capacity reported in Extract A means firms can meet more orders with actual output. Successive rounds of spending can amplify that effect, with saving, taxes and imports limiting the multiplier.",
            "Effective infrastructure can lower private production costs and raise potential output over time. The extract does not guarantee that each project will deliver a high return.",
            "Procurement delays, cost overruns and scarce labour or finance can reduce the benefit. Near capacity, public borrowing or use of resources can crowd out private investment.",
            "Monetary easing or a temporary tax reduction may support spending faster where credit and spending respond. Training or targeted reforms can address particular supply constraints.",
            "Public investment is strongest if projects can start promptly, capacity is spare and long-run returns exceed the opportunity cost. A faster demand measure may be more effective where projects take too long to start.",
        ]
    if (
        request["claim"]
        == "currency depreciation is the best way to reduce a persistent current-account deficit"
        and "export and import demand become more price responsive after existing contracts expire"
        in extract_a
        and "improves export productivity rather than targeting the exchange rate alone"
        in extract_c
    ):
        return [
            f"A weaker currency can make exports from {case} cheaper to overseas buyers and imports dearer at home. If quantities respond enough, net exports and the current account can improve.",
            "Extract A indicates existing contracts delay the response. Before contracts expire the import bill can rise while volumes barely change, making the trade balance worse initially.",
            "After renewal, more price-responsive buyers can increase export orders and substitute away from imports. Exporters also need the capacity to fill the extra orders.",
            "Depreciation raises the price of imported inputs and can fuel inflation. It does not directly reduce deficits driven by net income payments or by weak non-price competitiveness.",
            "Extract C proposes improving export productivity. Lower unit costs or better quality can expand exports without repeated depreciations, but the investment takes time and has an opportunity cost.",
            "Depreciation is attractive if lost price competitiveness caused the deficit and the quantity response outweighs import costs. The printed evidence favours comparing that possibility with the slower productivity route for a persistent deficit.",
        ]
    if (
        request["claim"]
        == "a statutory minimum wage will improve outcomes for all workers in a labour market"
        and "each trained worker can now produce more output per hour" in extract_a
        and "a carefully monitored statutory minimum wage" in extract_c
    ):
        return [
            f"Extract C proposes a monitored wage floor in {case}. A floor above the existing "
            "wage raises hourly pay for covered workers who keep their jobs and hours.",
            "In a competitive market, the higher cost of labour can cause firms to cut employment or hours. "
            "The stronger the response of labour demand to the wage, the greater the risk to workers who lose work.",
            "In a monopsony, a firm can restrict hiring and pay below the competitive wage. A moderate floor "
            "can raise wages and employment together; a floor above the competitive wage can again reduce hiring.",
            "Extract A reports higher output per hour for trained workers and stronger demand for the final service. "
            "Those changes can support demand for trained labour, but give no comparable assurance for other workers.",
            "Enforcement affects how many workers receive the higher wage. Firms can also change hours, benefits "
            "or prices, so the hourly rate alone does not determine whether each worker is better off.",
            "The policy may help many low-paid workers, especially with a moderate floor and employer market power. "
            "Universal improvement is unsupported without evidence about local wages, market structure and lost hours.",
        ]
    if (
        request["claim"]
        == "higher interest rates are the best response to above-target inflation"
        and "a high share of household spending and business investment is credit-financed"
        in extract_a
        and "a measured increase in the policy interest rate" in extract_c
    ):
        return [
            f"Extract C proposes a measured rate rise in {case}. Higher policy rates tend to raise "
            "borrowing costs, so households postpone some purchases and firms defer some investment.",
            "Extract A reports high reliance on credit for both kinds of spending. If excessive demand "
            "is driving inflation, that exposure makes lower spending more likely to reduce inflationary pressure.",
            "Transmission takes time, particularly when borrowers have fixed-rate contracts. A rate rise can "
            "therefore weaken output and employment before inflation returns to target.",
            "If a supply disruption is raising costs, higher rates cannot repair the supply loss. They may "
            "limit second-round price rises while worsening the output loss and increasing debt-service burdens.",
            "A targeted fiscal contraction can reduce excess demand, with distributional and political costs. "
            "For a persistent supply constraint, measures that expand capacity address the cause, though often slowly.",
            "A measured rate increase is strongest when demand is excessive and credit transmission is effective. "
            "The case does not establish the source of inflation, so the best response depends on that diagnosis "
            "and the cost of weaker activity.",
        ]
    if (
        request["claim"]
        == "removing barriers to entry is sufficient to protect consumers from monopoly power"
        and "a common distribution platform opened to new firms" in extract_a
        and "open-access rules that reduce entry and switching costs" in extract_c
    ):
        return [
            f"Extract C proposes open-access rules in {case}. Extract A reports that new firms "
            "can use a common distribution platform, reducing the cost of serving customers.",
            "With lower sunk costs, a firm can enter to undercut high prices and withdraw at less cost. "
            "Incumbents may therefore reduce their mark-ups even before actual entry.",
            "Extract A also reports planned capacity, which makes the threat more credible. Planned "
            "capacity still does not establish how quickly entrants can supply the market.",
            "Entry alone will not discipline prices if buyers cannot observe prices or quality, if "
            "incumbents and entrants coordinate, or if capacity takes too long to expand.",
            "Competition enforcement can address coordination and exclusion. Consumer information "
            "and easier switching can help buyers move to an entrant. Either intervention has monitoring costs.",
            "Removing barriers can be sufficient where entry is credible and customers can switch. "
            "The case supports contestability but does not establish those conditions throughout the market.",
        ]
    if (
        request["claim"]
        == "maintaining low inflation should take priority over reducing unemployment"
        and "spare capacity and fewer new orders" in extract_a
        and "a temporary demand-support package" in extract_c
    ):
        return [
            f"Low and stable inflation protects purchasing power and reduces uncertainty for workers and firms in {case}. "
            "Allowing high inflation to become entrenched can require a sharper later tightening.",
            "Extract A reports weaker spending, spare capacity and fewer new orders. "
            "Under those conditions, a general tightening may deepen the downturn before bringing inflation down.",
            "Extract C proposes targeted temporary demand support. Where spare capacity is usable, "
            "more orders can lead firms to raise output and employment without large immediate price rises.",
            "If the economy is near capacity or expectations have become unanchored, stimulating demand "
            "can raise inflation more than employment. A supply shock can also raise inflation while lowering employment.",
            "Temporary targeted support can address regional joblessness while a credible medium-term inflation "
            "objective anchors expectations. The right balance depends on the output gap, labour-market scarring and source of inflation.",
            "The case supports putting greater weight on cyclical unemployment in the short run. "
            "Priority would change if inflation were persistent and demand-driven, which the extracts do not establish.",
        ]
    return None


_MARKET_SHOCKS = {
    "favourable new information about value": (
        "D",
        "buyers previously believed at the same price",
        "The comparison changes buyers' willingness to purchase at the same price.",
    ),
    "an increase in consumer demand": (
        "D",
        "stronger demand, while productive capacity is unchanged",
        "The case reports stronger demand at unchanged capacity; buyers seek more at each price.",
    ),
    "an increase in labour productivity": (
        "S",
        "raises output per worker and lowers unit costs",
        "The new process lowers unit costs and makes production profitable at lower prices.",
    ),
    "entry by new firms": (
        "S",
        "several entrants plan to expand capacity",
        "Lower entry costs and additional capacity allow more output at each price once firms enter.",
    ),
}

_AGGREGATE_DEMAND_SHOCKS = {
    "an increase in real aggregate demand": (
        "right",
        "Real GDP has risen faster than population",
        "The question posits higher aggregate demand. The reported real GDP increase "
        "is consistent with higher output, though it does not identify the cause.",
    ),
    "an increase in autonomous investment": (
        "right",
        "Autonomous investment has increased",
        "Higher autonomous investment raises aggregate spending even at unchanged income.",
    ),
    "a fall in business and consumer confidence": (
        "left",
        "Business confidence and household consumption have fallen",
        "Weaker confidence reduces household spending and can cause firms to defer investment.",
    ),
    "a depreciation that increases net exports": (
        "right",
        "export and import demand become more price responsive",
        "Once quantities respond, the question posits an increase in net exports. "
        "This adds to aggregate spending; the timing depends on contracts and elasticities.",
    ),
}


def ocr_economics_policy_facts(extract: str) -> tuple[str, str]:
    if not extract.startswith("Extract 1: "):
        raise ValueError("OCR Economics policy requires the printed Extract 1")
    policies = re.findall(
        r"Policy-makers considered ([^.]+)\. Supporters predicted", extract
    )
    limitations = re.findall(r"However, ([^.]+)\. The figures therefore", extract)
    if len(policies) != 1 or len(limitations) != 1:
        raise ValueError(
            "Extract 1 must state a distinct proposed policy and evidence limitation"
        )
    return policies[0], limitations[0]


_OCR_POLICY_ALLOCATION_LINKS = {
    "a targeted subsidy with a fixed three-year budget": (
        "A subsidy reduces the net cost of producing or buying the targeted activity. "
        "If it is underprovided, more labour and capital used for it can improve allocation.",
        "Payments for activity that would already occur use the fixed budget "
        "without creating the extra provision the policy is intended to buy.",
        "The proposal is stronger where the subsidy buys genuinely additional "
        "provision worth more than the next best use of public funds.",
    ),
    "a gradually rising levy accompanied by information provision": (
        "A levy raises the relative cost of the targeted activity and information "
        "helps people identify substitutes. Switching can reduce resources used for "
        "an activity whose social cost exceeds its private cost.",
        "Where substitutes are scarce, purchasers may pay more and change behaviour "
        "very little, while the levy still costs resources to administer.",
        "A net gain is more likely where people can change behaviour enough to reduce "
        "the social cost by more than the cost of the intervention.",
    ),
    "competition rules supported by stronger disclosure requirements": (
        "With better disclosure, buyers can compare terms and move to providers "
        "offering better value. Competition rules can protect the ability to switch, "
        "so demand can direct resources towards those providers.",
        "If new providers cannot spread compliance costs over many customers, some "
        "may leave or stay out. Reduced choice can weaken the gains from better information.",
        "The gains are more likely to outweigh costs if customers can switch and "
        "compliance does not drive useful competitors out of the market.",
    ),
    "public investment financed through a mix of taxation and borrowing": (
        "Public investment directs labour and capital towards capacity that private firms "
        "may underprovide when they cannot charge for all its social benefits.",
        "Taxation or borrowing can reduce resources available for other valuable "
        "uses, so the extra capacity alone does not establish a net gain.",
        "Allocation improves if the social value of the extra capacity exceeds "
        "the value of the best alternative use of the resources and financing.",
    ),
    "a time-limited regulatory standard followed by an independent review": (
        "A minimum standard can require improvements buyers cannot observe or "
        "contract for, directing resources towards quality that buyers value.",
        "Complying costs staff time and money. If the required quality adds little "
        "value, those resources could have met more important needs elsewhere.",
        "The standard improves allocation where the value of the quality gain "
        "outweighs the compliance cost. The review can test that comparison.",
    ),
}


def ocr_economics_policy_evaluation_work(extract: str) -> list[str]:
    policy, limitation = ocr_economics_policy_facts(extract)
    if policy not in _OCR_POLICY_ALLOCATION_LINKS:
        raise ValueError("Extract 1 contains an unsupported OCR Economics proposal")
    return [
        f"Extract 1 proposes {policy}. Its evidence is limited because {limitation}.",
        *_OCR_POLICY_ALLOCATION_LINKS[policy],
    ]


OCR_MACRO_INDEX_INSTRUCTION = "Use figures from both extracts to support your analysis."
OCR_MACRO_INDEX_CREDIT = (
    "Within AO3, two marks assess how the candidate uses the index changes "
    "in both extracts to explain the competing effects. A quotation alone is insufficient."
)


def ocr_economics_activity_prompt(topic_id: str) -> str:
    factor, _, _ = _OCR_ACTIVITY_FACTORS[topic_id]
    prompt = (
        f"Using Extracts 2 and 3, evaluate whether {factor} or expectations "
        "better explain the index changes."
    )
    if topic_id.startswith("macro-"):
        return f"{prompt} {OCR_MACRO_INDEX_INSTRUCTION}"
    return prompt


def ocr_economics_activity_readings(
    topic: str, extracts: list[str]
) -> list[tuple[Decimal, Decimal]]:
    """Use the same printed index changes for Figure 2 and the evaluation scheme."""
    if len(extracts) != 2 or topic not in _OCR_ACTIVITY_FACTORS:
        raise ValueError(
            "OCR Economics activity comparison requires two printed extracts and a known topic"
        )
    _, measure, _ = _OCR_ACTIVITY_FACTORS[topic]
    pattern = re.compile(
        rf"An index of {re.escape(measure)} changed from (\d+(?:\.\d+)?) to (\d+(?:\.\d+)?)\.(?=\s|$)"
    )
    pairs = []
    for index, extract in enumerate(extracts, start=2):
        readings = pattern.findall(extract)
        if not extract.startswith(f"Extract {index}: ") or len(readings) != 1:
            raise ValueError(
                f"OCR Economics activity comparison cannot verify Extract {index}"
            )
        start, end = readings[0]
        pairs.append((Decimal(start), Decimal(end)))
    return pairs


def ocr_economics_activity_work(prompt: str, extracts: list[str]) -> list[str] | None:
    for topic in _OCR_ACTIVITY_FACTORS:
        current = ocr_economics_activity_prompt(topic)
        # Saved Paper 2 tasks predate the explicit reference to both readings.
        previous = current.removesuffix(f" {OCR_MACRO_INDEX_INSTRUCTION}")
        if prompt in (current, previous):
            break
    else:
        return None
    _, _, mechanism = _OCR_ACTIVITY_FACTORS[topic]
    pairs = ocr_economics_activity_readings(topic, extracts)
    readings = []
    horizons = []
    limits = []
    for index, (extract, (start, end)) in enumerate(
        zip(extracts, pairs, strict=True), start=2
    ):
        horizon = re.search(
            r"a movement expected to last more than (\d+) years", extract
        )
        limit = re.search(r"However, ([^.]+)\. The figures therefore", extract)
        if not (horizon and limit):
            raise ValueError(
                f"OCR Economics activity comparison cannot verify Extract {index}"
            )
        direction = (
            "rose" if end > start else "fell" if end < start else "was unchanged"
        )
        readings.append(
            f"Extract {index}: the index {direction} from {start} to {end}."
        )
        horizons.append(
            f"Extract {index} reports a stronger response to movements expected to last more than {horizon[1]} years."
        )
        limits.append(f"Extract {index} reports that {limit[1]}.")
    return [
        " ".join(readings),
        mechanism,
        " ".join(horizons)
        + " Buyers and firms are more likely to commit spending or investment when they expect a change to persist.",
        " ".join(limits)
        + " Neither extract isolates the effect of one explanation with other conditions held constant.",
        "Expectations may amplify the response to a change in conditions. The stronger explanation depends on timing and on whether behaviour changed before or after conditions did.",
    ]


class MarginalCostChange(StrEnum):
    RISE = "rise"
    FALL = "fall"

    @property
    def supply_offset_sign(self) -> int:
        return -1 if self is MarginalCostChange.RISE else 1

    @property
    def supply_direction(self) -> str:
        return "left" if self is MarginalCostChange.RISE else "right"

    @property
    def equilibrium_changes(self) -> tuple[str, str]:
        return (
            ("higher", "lower")
            if self is MarginalCostChange.RISE
            else ("lower", "higher")
        )

    def credit(self, market: str) -> list[str]:
        price, quantity = self.equilibrium_changes
        return [
            "Labels price and quantity on the correct axes.",
            "Draws and labels the original downward-sloping demand and upward-sloping supply curves and identifies their initial intersection.",
            f"Shows that supply shifts {self.supply_direction} in the market for {market} because Extract 1 states that marginal costs {self.value}, leaving demand unchanged.",
            f"Identifies the new intersection and explains that it has a {price} equilibrium price and a {quantity} equilibrium quantity.",
        ]


def ocr_market_cost_diagram_work(
    prompt: str, extracts: list[str]
) -> tuple[list[str], list[str]] | None:
    if prompt != OCR_MARKET_COST_DIAGRAM_PROMPT:
        return None
    matches = (
        re.findall(
            r"For part \(b\) only, suppose an industry-wide change in input prices for "
            r"([^.!?\n]+) means suppliers' marginal costs (rise|fall)\. "
            r"Assume market demand remains unchanged\.",
            extracts[0],
        )
        if len(extracts) == 1 and extracts[0].startswith("Extract 1:")
        else []
    )
    if len(matches) != 1:
        raise ValueError(
            "The OCR diagram needs one printed cost change and fixed demand in Extract 1"
        )
    market, direction = matches[0]
    change = MarginalCostChange(direction)
    price, quantity = change.equilibrium_changes
    return [
        "Set up the price and quantity axes and locate the initial equilibrium.",
        f"Read the cost change from Extract 1 and shift supply to the {change.supply_direction}, keeping demand fixed.",
        f"Locate the new intersection to show a {price} price and a {quantity} quantity.",
    ], change.credit(market)


def ocr_resource_transfer_text(origin: str, destination: str) -> tuple[str, list[str]]:
    if (
        origin not in OCR_RESOURCE_ACTIVITIES
        or destination not in OCR_RESOURCE_ACTIVITIES
        or origin == destination
    ):
        raise ValueError("Choose two distinct activities for the resource transfer")
    return (
        f"A council moves skilled workers from {origin} to {destination}. "
        "They cannot do both jobs at the same time. Which option identifies the opportunity cost of this transfer?",
        [
            f"The {origin} those workers would otherwise have completed",
            f"The additional {destination} the council gains",
            f"The {origin} still completed by other workers",
            "The total work completed by the council after the transfer",
        ],
    )


def ocr_resource_transfer_work(
    prompt: str, choices: list[str]
) -> tuple[str, list[str]] | None:
    fields = re.match(
        r"A council moves skilled workers from ([a-z ]+) to ([a-z ]+)\.", prompt
    )
    if fields is None:
        return None
    origin, destination = fields.groups()
    expected_prompt, expected_choices = ocr_resource_transfer_text(origin, destination)
    if prompt != expected_prompt or sorted(choices) != sorted(expected_choices):
        raise ValueError(
            "The OCR resource transfer must retain its public activities and choices"
        )
    return expected_choices[0], [
        f"Identify the activity losing scarce workers: {origin}.",
        f"The next best output forgone is the {origin} those workers would have completed.",
    ]


def ocr_economics_identification_work(
    prompt: str, extracts: list[str]
) -> tuple[list[str], list[str]] | None:
    if prompt != OCR_ECONOMICS_IDENTIFICATION_PROMPT:
        return None
    if len(extracts) != 1:
        raise ValueError(
            "OCR Economics identification requires one exact printed Extract 1"
        )
    policy, limitation = ocr_economics_policy_facts(extracts[0])
    steps = [
        f"Read the proposed policy in Extract 1: {policy}.",
        f"Read a limitation of the evidence in Extract 1: {limitation}.",
    ]
    return steps, [
        f"Award 1 mark for the proposed policy: {policy}.",
        f"Award 1 mark for one evidence limitation: {limitation}.",
    ]


def _valid_figure_readings(values: object, count: int) -> bool:
    if not isinstance(values, list) or len(values) != count:
        return False
    try:
        return all(
            type(value) in (float, int) and math.isfinite(value) for value in values
        )
    except OverflowError:
        # JSON integers can exceed the representable range of chart coordinates.
        return False


def _valid_figure_labels(labels: object) -> bool:
    return (
        isinstance(labels, list)
        and len(labels) >= 2
        and all(isinstance(label, str) and label.strip() for label in labels)
    )


def ocr_activity_comparison_work(prompt: str, figure: dict) -> list[str] | None:
    labels = figure.get("labels", [])
    series = figure.get("series", [])
    if (
        figure.get("number") != "1"
        or not _valid_figure_labels(labels)
        or not isinstance(series, list)
        or len(series) != 1
        or not isinstance(series[0], dict)
        or series[0].get("label") != "Activity index"
    ):
        return None
    values = series[0].get("values", [])
    if not _valid_figure_readings(values, len(labels)):
        return None
    if len(labels) >= 4 and prompt == OCR_ACTIVITY_POINTS_PROMPT.format(
        first=labels[1], last=labels[-2]
    ):
        if (
            figure.get("units", "index points") != "index points"
            or any(not re.fullmatch(r"[0-9]{4}", year) for year in labels)
            or labels != sorted(set(labels))
            or any(value <= 0 or round(value, 1) != value for value in values)
        ):
            return None
        start, end = Decimal(str(values[1])), Decimal(str(values[-2]))
        movement = "rose" if end > start else "fell"
        return [
            f"In Figure 1, the index was unchanged at {start:.1f} in {labels[1]} and {labels[-2]}."
            if start == end
            else f"In Figure 1, the index {movement} from {start:.1f} in {labels[1]} to {end:.1f} in {labels[-2]}.",
            f"The difference is {abs(end - start):.1f} index points.",
        ]
    # Earlier packages compared the same endpoints as the percentage question.
    if prompt != OCR_ACTIVITY_COMPARISON_PROMPT.format(
        first=labels[0], last=labels[-1]
    ):
        return None
    change = Decimal(str(values[-1])) - Decimal(str(values[0]))
    if change == 0:
        comparison = f"The activity index is unchanged in {labels[-1]}."
    else:
        direction = "higher" if change > 0 else "lower"
        comparison = (
            f"It is {abs(change):.1f} index points {direction} in {labels[-1]}."
        )
    return [
        f"The activity index is {values[0]} in {labels[0]} and {values[-1]} in {labels[-1]}.",
        comparison,
    ]


def ocr_value_judgement_work(prompt: str, choices: list[str]) -> tuple[str, str] | None:
    normative = prompt == "Which statement makes a value judgement?"
    if (
        not normative
        and prompt != "Which statement can be tested against reported evidence?"
    ):
        return None
    if len(choices) != 4:
        return None
    # These are the explicit judgement cues used in the two OCR retrieval variants.
    cue = re.compile(r"\b(?:should|deserves|would be fairer)\b", re.IGNORECASE)
    eligible = [choice for choice in choices if bool(cue.search(choice)) == normative]
    if len(eligible) != 1:
        return None
    reason = (
        "Identify the option prescribing what ought to happen."
        if normative
        else "Identify the claim about a measurable change, which can be tested against evidence."
    )
    return eligible[0], reason


def ocr_income_elasticity_work(
    prompt: str, choices: list[str]
) -> tuple[str, str] | None:
    labels = (
        "An inferior good",
        "An income-neutral good",
        "A normal necessity",
        "A normal luxury",
    )
    if len(choices) != 4 or set(choices) != set(labels):
        return None
    question = "How is the product classified by its response to income?"
    match = re.fullmatch(
        r"A product has an income elasticity of demand of ([+-]?\d+(?:\.\d+)?)\. "
        + re.escape(question),
        prompt,
    )
    if match is None:
        if prompt != (
            "A household buys less of a product as its income rises, "
            "other things being equal. " + question
        ):
            return None
        return labels[0], "Falling demand as income rises identifies an inferior good."
    elasticity = Decimal(match[1])
    if elasticity < 0:
        return labels[0], "Negative income elasticity identifies an inferior good."
    if elasticity == 0:
        return labels[1], "At zero income elasticity, demand is unchanged by income."
    if elasticity < 1:
        return labels[
            2
        ], "Positive income elasticity below one identifies a normal necessity."
    if elasticity > 1:
        return labels[3], "Income elasticity above one identifies a normal luxury."
    return None


def ocr_elasticity_spending_work(
    prompt: str, choices: list[str]
) -> tuple[str, list[str]] | None:
    match = re.fullmatch(
        r"A firm raises price by (\d+(?:\.\d+)?)% and quantity demanded falls by (\d+(?:\.\d+)?)%\. Which conclusion is supported\?",
        prompt,
    )
    if match is None or len(choices) != 4:
        return None
    price, quantity = map(Decimal, match.groups())
    answer = "Demand is price inelastic, so total spending rises"
    expected_choices = {
        answer,
        "Demand is price elastic, so total spending rises",
        f"Supply must have shifted left by {price - quantity:g}%",
        "Total spending falls because quantity demanded falls",
    }
    if not (
        0 < quantity < price
        and (100 + price) * (100 - quantity) > 10_000
        and set(choices) == expected_choices
    ):
        return None
    return answer, [
        f"Compare the percentage changes: the absolute elasticity is {quantity:g}/{price:g}, below one.",
        f"Multiply the price and quantity factors, (1 + {price / 100:g}) × (1 − {quantity / 100:g}), to verify spending rises.",
    ]


def ocr_economics_relationship_work(
    prompt: str, reference: str, evidence: str
) -> tuple[str, list[str], list[str]] | None:
    """Derive open-response credit from the named, candidate-visible data."""
    try:
        data = json.loads(evidence)
    except (ValueError, RecursionError):
        return None
    if reference == "Figure 1" and isinstance(data, dict):
        if activity_steps := ocr_activity_comparison_work(prompt, data):
            return OCR_ACTIVITY_COMPARISON_SCOPE, activity_steps, activity_steps
        labels, series = data.get("labels", []), data.get("series", [])
        if (
            data.get("number") != "1"
            or not _valid_figure_labels(labels)
            or not isinstance(series, list)
            or not all(isinstance(row, dict) for row in series)
            or [row.get("label") for row in series]
            != ["Real output per head", "Real household consumption per head"]
            or prompt
            != OCR_ECONOMICS_FIGURE_RELATIONSHIP_PROMPT.format(
                first=labels[0], last=labels[-1]
            )
        ):
            return None
        output, consumption = (row.get("values") for row in series)
        if any(
            not _valid_figure_readings(values, len(labels))
            for values in (output, consumption)
        ):
            return None
        first, second = output[-1] - output[0], consumption[-1] - consumption[0]
        if first == 0 or second == 0:
            judgement = (
                "At least one index ends unchanged, so the endpoints do not demonstrate "
                "the expected positive relationship."
            )
        elif (first > 0) == (second > 0):
            judgement = "The indices move in the same direction overall, as expected."
        else:
            judgement = (
                "The indices move in opposite directions overall, contrary to the "
                "expected positive relationship."
            )
        mechanism = (
            "Higher real output per head is usually associated with higher real incomes, "
            "allowing households to spend more in real terms."
        )
        comparison = (
            f"Figure 1: output moves from {output[0]:g} to {output[-1]:g}, while "
            f"consumption moves from {consumption[0]:g} to {consumption[-1]:g}."
        )
        return (
            OCR_ECONOMICS_FIGURE_RELATIONSHIP_SCOPE,
            [f"{comparison} {judgement}", mechanism],
            [
                judgement,
                mechanism,
                f"{comparison} Relate both movements to the judgement.",
            ],
        )
    if (
        reference != "Table 1"
        or prompt != OCR_ECONOMICS_TABLE_RELATIONSHIP_PROMPT
        or not isinstance(data, list)
        or len(data) < 4
        or data[0] != ["Area", "Capital per worker (£000)", "Output per hour (£)"]
    ):
        return None
    rows = data[1:]
    if not all(
        isinstance(row, list)
        and len(row) == 3
        and isinstance(row[0], str)
        and all(type(value) is int for value in row[1:])
        for row in rows
    ):
        return None
    first, last = rows[0], rows[-1]
    adjacent = list(pairwise(rows))
    if (
        len({row[0] for row in rows}) != len(rows)
        or not all(a[1] < b[1] for a, b in adjacent)
        or first[2] >= last[2]
    ):
        return None
    reversals = [(a, b) for a, b in adjacent if b[2] < a[2]]
    if len(reversals) != 1:
        return None
    before, after = reversals[0]
    summary = "The overall relationship is positive, but not uniform."
    mechanism = (
        "More or better equipment can let workers produce more in the same time, "
        "raising output per hour."
    )
    comparison = (
        f"Table 1: area {first[0]} has £{first[1]}000 of capital per worker and £{first[2]} "
        f"of output per hour; area {last[0]} has £{last[1]}000 and £{last[2]} respectively."
    )
    exception = (
        f"Area {after[0]} has more capital per worker than area {before[0]} "
        f"(£{after[1]}000 against £{before[1]}000), but lower output per hour "
        f"(£{after[2]} against £{before[2]})."
    )
    return (
        OCR_ECONOMICS_TABLE_RELATIONSHIP_SCOPE,
        [f"{summary} {comparison}", mechanism, exception],
        [
            summary,
            mechanism,
            f"{comparison} Credit an equivalent supporting comparison.",
            f"{exception} Credit an equivalent exception.",
        ],
    )


def ocr_economics_figure_percentage_work(
    context: dict, prompt: str, *, synoptic: bool = False
) -> list[str] | None:
    figure = context.get("figure")
    if not isinstance(figure, dict):
        return None
    labels = figure.get("labels") or []
    series = figure.get("series") or []
    if not isinstance(series, list) or not series or not isinstance(series[0], dict):
        return None
    values = series[0].get("values")
    label = series[0].get("label")
    if (
        not isinstance(labels, list)
        or not isinstance(values, list)
        or not isinstance(label, str)
        or not label.strip()
    ):
        return None
    years = re.search(r"\bfrom (\d{4}) to (\d{4})\b", prompt)
    number = figure.get("number")
    if synoptic:
        extract = context.get("extract_text")
        if (
            number != "1.1"
            or context.get("bound_extract_id") != "Extract 1"
            or not isinstance(extract, str)
            or "Figure 1.1" not in extract
            or not prompt.startswith(
                "Using Figure 1.1 and the information in Extract 1, calculate the "
                f"percentage change in the {label} from "
            )
            or not prompt.endswith("Give a signed percentage to one decimal place.")
        ):
            return None
    elif number != "1" or "Using Figure 1," not in prompt:
        return None
    if (
        len(values) < 2
        or len(values) != len(labels)
        or years is None
        or years.groups() != (str(labels[0]), str(labels[-1]))
        or "one decimal place" not in prompt
        or context.get("calculation_variables")
        != {"start": values[0], "end": values[-1]}
        or context.get("calculation_expression") != "(end - start) / start * 100"
    ):
        return None
    return [
        f"Read {values[0]} for {labels[0]} and {values[-1]} for {labels[-1]} "
        f"from the {label} series in Figure {number}.",
        "Divide the difference by the starting index, multiply by 100 "
        "and give the signed percentage to one decimal place.",
    ]


def aqa_economics_extract_fact(extract: str) -> str:
    premise = re.search(
        r"The case concerns [^.]+\. (.+?) The index records relative activity",
        extract,
    )
    if premise is None or not premise[1].strip():
        raise ValueError("Economics explanation requires the case facts from Extract A")
    return premise[1]


_AQA_EXTERNAL_COST_EXPLANATION = (
    "Explain how an unpriced external cost causes market output to exceed the "
    "socially efficient quantity in "
)
_AQA_SUPPLY_INVESTMENT_EXPLANATION = (
    "Explain how effective supply-side investment can raise productivity and "
    "productive capacity in "
)


def aqa_economics_extract_steps(prompt: str, fact: str) -> list[str] | None:
    if (
        prompt.startswith(_AQA_SUPPLY_INVESTMENT_EXPLANATION)
        and _AQA_SUPPLY_INVESTMENT_PREMISE in fact
    ):
        return [
            "The extract identifies funded training and transport investment. Training can improve skills "
            "so workers complete more production in each hour.",
            "Better transport can cut delivery delays and keep equipment and workers supplied. More output "
            "can then be produced from the same inputs.",
            "If the programme removes those constraints, the economy can sustain more output with its "
            "available resources. This raises productive capacity and potential output.",
        ]
    if (
        prompt.startswith(_AQA_EXTERNAL_COST_EXPLANATION)
        and _AQA_UNPRICED_COST_PREMISE in fact
    ):
        return [
            "The extract says the cost to third parties is outside firms' private "
            "costs and the price. Adding that marginal external cost puts marginal "
            "social cost above marginal private cost.",
            "The market produces where marginal benefit meets marginal private cost. "
            "At that quantity, marginal social cost exceeds marginal benefit.",
            "The socially efficient quantity is where marginal social cost meets "
            "marginal benefit. The unpriced external cost therefore leaves market "
            "output above the socially efficient quantity.",
        ]
    if (
        prompt.startswith(
            "Explain how lower search costs reduce information failure and can change consumer demand"
        )
        and "offers better value than buyers previously believed at the same price"
        in fact
    ):
        return [
            "The verified comparison lowers search costs so buyers can see otherwise overlooked information on value and compare alternatives.",
            "At the unchanged price in the extract, the better-than-expected value raises some buyers' willingness to buy rather than merely changing quantity in response to a price move.",
            "The increase in quantity wanted at the same price shifts demand for this product to the right.",
        ]
    if (
        prompt.startswith(
            "Explain how higher productivity lowers average cost and can raise profit at a given price in "
        )
        and "raises output per worker and lowers unit costs after an initial installation expense"
        in fact
    ):
        return [
            "The case reports that the new process raises output per worker. At a given wage, more output from the same labour lowers labour cost per unit and can lower average cost.",
            "With an unchanged selling price, lower average cost increases the margin per unit and can raise profit.",
            "The case also reports an installation expense, so the ongoing unit-cost savings must offset that expense before overall profit rises.",
        ]
    if (
        prompt.startswith(
            "Explain how the multiplier makes the final increase in aggregate demand larger than the initial injection in "
        )
        and "Autonomous investment has increased, and firms report spare capacity and a stable short-run aggregate supply schedule"
        in fact
    ):
        return [
            "The increase in autonomous investment reported in the case is initial spending that becomes income for workers and suppliers.",
            "When recipients spend part of this income, their purchases generate more income and spending. These additional rounds make the total increase in aggregate demand greater than the initial injection.",
            "The reported spare capacity and stable short-run supply allow businesses to respond with more production and income, rather than only higher prices.",
        ]
    if (
        prompt.startswith("Explain how a depreciation can raise net exports")
        and "export and import demand become more price responsive after existing contracts expire"
        in fact
    ):
        return [
            "Depreciation can lower export prices to foreign buyers and raise import prices in domestic currency.",
            "The case says trade demand becomes more price responsive after contracts expire. Before renewal, fixed quantities can leave a higher import bill without much extra export volume.",
            "After renewal, buyers can respond to the relative prices. If export supply can grow and the volume responses outweigh the higher import price, net exports increase.",
        ]
    if (
        prompt.startswith(
            "Explain how higher marginal revenue product raises firms' demand for labour in "
        )
        and "each trained worker can now produce more output per hour" in fact
    ):
        return [
            "The case reports more output per trained worker per hour. At unchanged "
            "marginal revenue per unit, this increases the marginal revenue product of labour.",
            "At the existing wage and employment level, the next worker now brings in "
            "more extra revenue relative to what the worker costs.",
            "Firms therefore want to hire more labour at the same wage while the "
            "extra revenue from hiring exceeds the extra wage cost.",
        ]
    if (
        prompt.startswith(
            "Explain how higher interest rates affect credit-financed consumption and investment in "
        )
        and "a high share of household spending and business investment is credit-financed"
        in fact
    ):
        return [
            "Higher policy rates make new borrowing more expensive for households and firms.",
            "Higher borrowing costs make some purchases unaffordable and reduce the "
            "profitability of marginal investment projects.",
            "The extract reports high reliance on credit for both kinds of spending, "
            "so dearer loans lead households to cut some purchases and firms to postpone projects.",
        ]
    if (
        prompt.startswith("Explain how lower barriers to entry increase contestability")
        and "a common distribution platform opened to new firms" in fact
    ):
        return [
            "The case reports that new firms can use a common distribution platform, "
            "so a potential entrant need not build its own network.",
            "Lower entry costs widen the set of firms that could profitably enter. "
            "Planned capacity in the case makes that threat credible.",
            "If incumbents charge high prices, profitable entry could draw customers away. "
            "The threat limits incumbent pricing even before extra firms enter.",
        ]
    if (
        prompt.startswith(
            "Explain how weaker aggregate demand affects real output and cyclical unemployment in "
        )
        and "Business confidence and household consumption have fallen" in fact
    ):
        return [
            "The case reports lower household consumption and weaker business confidence. "
            "Lower spending means fewer orders for firms.",
            "With spare capacity, firms can reduce production rather than expand it. "
            "The reduction in demand therefore lowers short-run real output.",
            "Lower production reduces firms' need for workers and hours. Job losses "
            "caused by the downturn raise cyclical unemployment.",
        ]
    return None


def aqa_economics_extract_outcomes(prompt: str) -> tuple[tuple[str, str], ...]:
    if prompt.startswith(_AQA_SUPPLY_INVESTMENT_EXPLANATION):
        return (("output per worker", "increase"), ("productive capacity", "increase"))
    if prompt.startswith(_AQA_EXTERNAL_COST_EXPLANATION):
        return (("market output relative to the socially efficient quantity", "above"),)
    if prompt.startswith("Explain how lower search costs reduce information failure"):
        return (("demand", "increase"),)
    if prompt.startswith(
        "Explain how higher productivity lowers average cost and can raise profit"
    ):
        return (("average cost", "decrease"), ("profit", "increase"))
    if prompt.startswith(
        "Explain how the multiplier makes the final increase in aggregate demand"
    ):
        return (("aggregate demand", "increase"),)
    if prompt.startswith("Explain how a depreciation can raise net exports"):
        return (("net exports", "increase"),)
    if prompt.startswith("Explain how higher marginal revenue product"):
        return (("demand for labour", "increase"),)
    if prompt.startswith("Explain how higher interest rates"):
        return (("credit-financed consumption and investment", "decrease"),)
    if prompt.startswith("Explain how lower barriers to entry"):
        return (("the threat of entry", "increase"),)
    if prompt.startswith("Explain how weaker aggregate demand"):
        return (
            ("real output", "decrease"),
            ("demand-deficient unemployment", "increase"),
        )
    raise ValueError("Unrecognised verified Economics explanation")


def aqa_economics_diagram(
    prompt: str, fact: str
) -> tuple[dict[str, str], list[str]] | None:
    request = re.fullmatch(
        r"With the help of a correctly labelled diagram and using the extracts about "
        r"(?P<case>.+), explain how (?P<cause>.+) is likely to affect "
        r"(?P<outcomes>.+) in (?P=case)\.",
        prompt,
    )
    if request is None:
        return None
    cause, outcomes = request["cause"], request["outcomes"]
    if (cause, outcomes) == (
        "an increase in labour productivity",
        "employment and the wage rate",
    ) and "each trained worker can now produce more output per hour" in fact:
        model = dict(
            visual_kind="labour_market_shift",
            curve="D",
            direction="right",
            x_axis="Employment",
            y_axis="Wage rate",
            demand_label="DL",
            supply_label="SL",
        )
        steps = [
            "The case reports more output per trained worker per hour. If marginal revenue per "
            "unit is unchanged, higher marginal productivity raises the marginal revenue product of labour.",
            "Firms will hire more labour at a given wage when an extra worker brings in more revenue. "
            "Draw labour demand shifting right against an unchanged upward-sloping labour supply curve.",
            "Label employment on the horizontal axis and the wage rate on the vertical axis. Mark "
            "both equilibria: with those assumptions, both employment and the wage rate rise.",
        ]
    elif (
        (cause, outcomes)
        == (
            "an increase in the policy interest rate",
            "real output and the price level",
        )
        and "a high share of household spending and business investment is credit-financed"
        in fact
    ):
        model = dict(
            visual_kind="aggregate_shift",
            curve="AD",
            direction="left",
            x_axis="Real output",
            y_axis="Price level",
            demand_label="",
            supply_label="",
        )
        steps = [
            "The case reports high use of credit for household spending and business investment. "
            "Higher policy rates make borrowing dearer, discouraging credit-financed purchases and projects.",
            "Lower consumption and investment reduce total spending at a given price level. "
            "Draw aggregate demand shifting left against an unchanged upward-sloping short-run aggregate supply curve.",
            "Label real output on the horizontal axis and the price level on the vertical axis. "
            "Mark both equilibria: under those assumptions, short-run real output and the price level are lower than otherwise.",
        ]
    elif (cause, outcomes) == (
        "an increase in the external cost of production",
        "the difference between market output and socially efficient output",
    ) and _AQA_UNPRICED_COST_PREMISE in fact:
        model = dict(
            visual_kind="externality",
            curve="MSC",
            direction="above_mpc",
            x_axis="Output",
            y_axis="Costs and benefits",
            demand_label="MSB",
            supply_label="MPC",
        )
        steps = [
            "The extract says firms do not pay the external cost. An increase in this cost "
            "raises marginal social cost but leaves marginal private cost and marginal benefit unchanged.",
            "Put output on the horizontal axis and costs and benefits on the vertical axis. "
            "An upward shift from MSC1 to MSC2 does not change market output Qm, where MSB meets MPC.",
            "Mark the intersections of MSB with MSC1 and MSC2. With the usual curve slopes, "
            "socially efficient output falls from Qs1 to Qs2, widening the gap from market output.",
        ]
    elif (cause, outcomes) == (
        "an effective supply-side investment programme",
        "productive capacity and the price level",
    ) and _AQA_SUPPLY_INVESTMENT_PREMISE in fact:
        model = dict(
            visual_kind="aggregate_shift",
            curve="LRAS",
            direction="right",
            x_axis="Real output",
            y_axis="Price level",
            demand_label="",
            supply_label="",
        )
        steps = [
            "Use the training and transport proposal in the extract. Better skills raise output per worker, "
            "and fewer transport bottlenecks allow more output from existing resources.",
            "Label real output horizontally and the price level vertically. Shift long-run aggregate supply right "
            "to represent the increase in productive capacity.",
            "Keep aggregate demand unchanged. The new long-run intersection has higher potential output and a lower "
            "price level than otherwise. The programme relieves price pressure if it actually removes the identified constraints.",
        ]
    elif (
        outcomes == "equilibrium price and quantity"
        and (market := _MARKET_SHOCKS.get(cause))
        and market[1] in fact
    ):
        curve, _, mechanism = market
        model = dict(
            visual_kind="market_shift",
            curve=curve,
            direction="right",
            x_axis="Quantity",
            y_axis="Price",
            demand_label="",
            supply_label="",
        )
        movement, result = (
            (
                "demand right against an unchanged upward-sloping supply curve",
                "both equilibrium price and quantity rise",
            )
            if curve == "D"
            else (
                "supply right against an unchanged downward-sloping demand curve",
                "equilibrium price falls and quantity rises",
            )
        )
        steps = [
            mechanism,
            f"Label price vertically and quantity horizontally. Shift {movement}.",
            f"Label the initial and new intersections: under that assumption, {result}.",
        ]
    elif (
        outcomes
        in {
            "real output and the price level",
            "real output and the price level in the short run",
        }
        and (aggregate := _AGGREGATE_DEMAND_SHOCKS.get(cause))
        and aggregate[1] in fact
    ):
        direction, _, mechanism = aggregate
        model = dict(
            visual_kind="aggregate_shift",
            curve="AD",
            direction=direction,
            x_axis="Real output",
            y_axis="Price level",
            demand_label="",
            supply_label="",
        )
        effect = "higher" if direction == "right" else "lower"
        steps = [
            mechanism,
            f"Put the price level on the vertical axis and real output on the horizontal axis. "
            f"Draw aggregate demand shifting {direction} against an unchanged upward-sloping short-run aggregate supply curve.",
            f"Label both equilibria: with those assumptions, real output and the price level are {effect}.",
        ]
    else:
        return None
    return {**model, "cause": cause, "outcomes": outcomes}, steps


# Independent of the generator's private marking profile. Two legitimate
# questions can describe the same economic change with different wording.
_DIAGRAM_EFFECTS = {
    ("ppf_shift", "PPF", "outward"): (
        "an outward shift of the production possibility frontier",
    ),
    ("market_shift", "D", "right"): (
        "a rightward shift of demand, raising equilibrium price and quantity",
        "a rise in equilibrium price and equilibrium quantity",
    ),
    ("market_shift", "S", "right"): (
        "a rightward shift of supply, lowering equilibrium price and raising quantity",
        "a rightward shift of market supply, lowering equilibrium price and raising quantity",
    ),
    ("labour_market_shift", "D", "right"): (
        "a rightward shift of labour demand, raising employment and the wage rate",
    ),
    ("lorenz_shift", "Lorenz", "towards_equality"): (
        "a Lorenz curve closer to the line of equality and a lower Gini coefficient",
    ),
    ("externality", "MSC", "above_mpc"): (
        "marginal social cost shifting from MSC1 to MSC2, reducing socially efficient "
        "output from Qs1 to Qs2 while market output Qm stays unchanged",
    ),
    ("aggregate_shift", "AD", "right"): (
        "a rise in real output and the price level in the short run",
        "a rightward shift of aggregate demand, raising real output and the price level",
    ),
    ("aggregate_shift", "AD", "left"): (
        "a leftward shift of aggregate demand, reducing real output and the price level",
    ),
    ("aggregate_shift", "LRAS", "right"): (
        "a rightward shift of long-run aggregate supply, raising capacity and reducing price pressure",
    ),
}


def _is_effect_instruction(line: object) -> bool:
    if not isinstance(line, str):
        raise ValueError("Economics diagram credit disagrees with the printed case")
    return bool(re.match(r"\s*show\s", line, re.IGNORECASE))


def verify_aqa_economics_diagram_credit(question: dict, model: dict[str, str]) -> None:
    credit = question.get("authoring_context", {}).get("written_diagram_contract")
    if not isinstance(credit, dict) or not credit.get("effect"):
        raise ValueError("Economics diagram requires an explicit marked effect")
    key = (
        model.get("visual_kind", ""),
        model.get("curve", ""),
        model.get("direction", ""),
    )
    effect = f"Show {credit['effect']}."
    # Exactly one instruction must carry the effect in each representation.
    # Finding the correct line somewhere would also accept a second, contrary one.
    scheme = question.get("mark_scheme")
    structured = question.get("structured_mark_scheme")
    if (
        not isinstance(scheme, list)
        or not isinstance(structured, list)
        or not all(isinstance(point, dict) for point in structured)
    ):
        raise ValueError("Economics diagram credit disagrees with the printed case")
    instructions = [line for line in scheme if _is_effect_instruction(line)]
    points = [
        point for point in structured if _is_effect_instruction(point.get("text"))
    ]
    if (
        credit["effect"] not in _DIAGRAM_EFFECTS.get(key, ())
        or {name: value for name, value in credit.items() if name != "effect"} != model
        or instructions != [effect]
        or len(points) != 1
        or points[0]["text"] != effect
        or type(points[0].get("marks")) is not int
        or points[0]["marks"] <= 0
    ):
        raise ValueError("Economics diagram credit disagrees with the printed case")


def _printable_decimal(value: Decimal) -> Decimal:
    # Bound fixed-point expansion before formatting, including zero with a large scale.
    if (
        not value.is_finite()
        or abs(value.adjusted()) > 28
        or len(value.as_tuple().digits) > 28
    ):
        raise ValueError("source number exceeds the printable decimal range")
    return value


class SourceCell(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    text: str = ""
    number: Decimal | None = None
    unit: Literal["1", "GBP", "%", "index", "units"] = "1"

    @model_validator(mode="after")
    def coherent(self):
        if self.number is None:
            return self
        _printable_decimal(self.number)
        if self.text:
            raise ValueError(
                "source cell must contain finite numeric data or text, not both"
            )
        return self

    def printed(self) -> str:
        if self.number is None:
            return self.text
        value = format(_printable_decimal(self.number), "f")
        return (
            f"£{value}"
            if self.unit == "GBP"
            else value + ("%" if self.unit == "%" else "")
        )


class EconomicsSource(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    version: Literal["edexcel-instance-v1", "edexcel-instance-v2"] = (
        ECONOMICS_CONTRACT_VERSION
    )
    source_id: str
    kind: str
    context: str = ""
    provenance: Literal["illustrative-generated"] = "illustrative-generated"
    rows: list[list[SourceCell]] = Field(default_factory=list)
    values: list[Decimal] = Field(default_factory=list)
    labels: list[str] = Field(default_factory=list)
    y_label: str = ""
    x_label: str = ""
    unit: Literal["1", "%", "index"] = "1"
    givens: dict[str, SourceCell] = Field(default_factory=dict)

    def printed_givens(self) -> tuple[str, ...]:
        return tuple(
            f"{name.replace('_', ' ').capitalize()}: {cell.printed()}."
            for name, cell in self.givens.items()
        )

    def printed_rows(self) -> list[list[str]]:
        return [[cell.printed() for cell in row] for row in self.rows]

    def printed_points(self) -> tuple[tuple[str, str], ...]:
        return tuple(
            (label, format(_printable_decimal(value), "f"))
            for label, value in zip(self.labels, self.values, strict=True)
        )

    def printed_case_rows(self) -> list[tuple[str, str]]:
        return [(row[0], row[1]) for row in self.printed_rows()]

    @model_validator(mode="after")
    def coherent(self):
        for value in self.values:
            _printable_decimal(value)
        if len(self.values) != len(self.labels):
            raise ValueError("source series needs finite values and matching labels")
        if self.rows and len({len(row) for row in self.rows}) != 1:
            raise ValueError("source table must be rectangular")
        return self

    def fingerprint(self) -> str:
        return hashlib.sha256(
            json.dumps(self.model_dump(mode="json"), sort_keys=True).encode()
        ).hexdigest()

    def cell(self, row: int, column: int, unit: str) -> Decimal:
        cell = self.rows[row][column]
        if cell.number is None or cell.unit != unit:
            raise ValueError("numeric source cell has wrong value type or unit")
        return cell.number


SUPPORTED_CALCULATIONS = {
    ("household_savings_line_chart", 2),
    ("current_account_line_chart", 2),
    ("terms_of_trade_index_chart", 2),
    ("exchange_rate_index_chart", 2),
    ("inequality_line_chart", 2),
    ("inequality_line_chart", 4),
    ("pes_data_table", 4),
    ("data_table", 2),
    ("data_table", 4),
    ("elasticity_data_table", 4),
    ("concentration_ratio_table", 4),
    ("opportunity_cost_ppc_table", 4),
    ("shutdown_cost_table", 4),
    ("wage_rate_table", 4),
    ("inflation_index_table", 2),
    ("inflation_index_table", 4),
    ("development_data_table", 2),
    ("income_tax_schedule_table", 2),
    ("public_spending_pie_table", 2),
    ("gdp_growth_bar_chart", 2),
}

# Deliberately latent: no candidate-visible denominator, scale, time series or
# before/after geometry. Listing a template does not make it answerable.
UNSUPPORTED_CALCULATIONS = {
    ("ped_data_table", 4): "missing price change and selected age group",
    ("market_share_bar_chart", 4): "missing market sales value and currency scale",
    ("balance_payments_table", 2): "missing currency and scale",
    ("balance_payments_table", 4): "missing currency and scale",
    ("cost_revenue_graph", 4): "missing before/after price, output and average cost",
    ("development_data_table", 4): "missing GDP currency, price basis and year",
    (
        "labour_inactivity_context",
        2,
    ): "missing working-age population and inactivity rate",
    (
        "multiplier_context",
        4,
    ): "missing injection, currency scale and multiplier assumptions",
    (
        "unemployment_rate_bar_chart",
        2,
    ): "cross-economy observations are not a time change",
    ("macro_chart", 2): "AD/AS geometry is not a percentage observation series",
    ("line_graph", 2): "declared percentage-point task has an index source",
}


# Code-owned requested operation, not a draft/model-provided instruction.
def section_b_extract_indices(question_count: int) -> tuple[int, ...]:
    # Q6(c) has no separately labelled extract. Q6(d) owns Extract C.
    return (0, 1, 3, 4) if question_count >= 5 else tuple(range(question_count))


def paper_three_extracts(
    section: str, texts: list[str], *, paragraphs: bool = False
) -> dict[str, str]:
    # Existing whole-paper receipts hash the space-separated version.
    separator = "\n" if paragraphs else " "
    first, second, third, fourth, fifth = texts
    if section == "A":
        return {
            "Extract A": separator.join(dict.fromkeys((first, second))),
            "Extract B": third,
            "Extract C": separator.join((fourth, fifth)),
        }
    if section == "B":
        return {
            "Extract D": first,
            "Extract E": separator.join(dict.fromkeys((second, third, fourth))),
            "Extract F": fifth,
        }
    raise ValueError("unrecognised Edexcel Paper 3 source section")


def case_figure_title(number: int) -> str:
    return f"Figure {number}: illustrative case information"


def calculation_prompt(source: EconomicsSource, marks: int) -> str:
    kind = source.kind
    if (kind, marks) not in SUPPORTED_CALCULATIONS:
        raise ValueError(f"unsupported Edexcel calculation: {kind}/{marks}")
    tasks = {
        "household_savings_line_chart": "Calculate the range of the saving rate, in percentage points, over the quarters shown.",
        "current_account_line_chart": "Calculate the increase in the size of the current-account deficit, in percentage points of GDP, from the first to the final year. State the unit.",
        "terms_of_trade_index_chart": "Calculate the percentage increase in the terms-of-trade index from the first to the final year.",
        "exchange_rate_index_chart": "Calculate the percentage increase in the exchange-rate index from the first to the final year.",
        "inequality_line_chart": "Calculate the fall in the Gini coefficient from the first to the final year."
        if marks == 2
        else "Calculate the percentage fall in the Gini coefficient from the first to the final year.",
        "pes_data_table": "Calculate the percentage increase in price in the rural market using the stated increase in quantity supplied and the rural PES coefficient.",
        "data_table": "Calculate the difference between the quantity-demanded and average-price indices in 2023, in index points."
        if marks == 2
        else "Calculate the percentage increase in the quantity-demanded index from 2021 to 2023.",
        "elasticity_data_table": "Calculate the percentage change in quantity demanded for cinema visits following the stated price change, using the cinema PED coefficient.",
        "concentration_ratio_table": "Calculate the three-firm concentration ratio as a percentage.",
        "opportunity_cost_ppc_table": "Calculate the opportunity cost, in units of consumer goods, of increasing capital-goods output from 20 to 40 units.",
        "shutdown_cost_table": "Calculate the firm's total profit at the output shown. Give a negative value if it makes a loss.",
        "wage_rate_table": "Calculate the percentage increase in the average hourly wage from 2021 to 2024.",
        "inflation_index_table": "Calculate the increase in the CPI from 2021 to 2023, in index points."
        if marks == 2
        else "Calculate the percentage increase in the CPI from 2021 to 2023.",
        "development_data_table": "Calculate the difference between the two economies' HDI values, subtracting the lower value from the higher value.",
        "income_tax_schedule_table": "Calculate the additional tax due on the stated additional taxable income, assuming all of it falls within the higher band of the illustrative schedule.",
        "public_spending_pie_table": "Calculate the difference between the health and education spending shares, in percentage points.",
        "gdp_growth_bar_chart": "Calculate the change in the real GDP growth rate from the first to the final quarter, in percentage points. Give a negative value for a fall.",
    }
    dp = (
        0
        if kind == "opportunity_cost_ppc_table"
        else 3
        if kind == "development_data_table"
        else 2
        if kind in {"shutdown_cost_table", "income_tax_schedule_table"}
        or (kind == "inequality_line_chart" and marks == 2)
        else 1
    )
    return (
        tasks[kind]
        + f" Give your final answer to {dp} decimal {'place' if dp == 1 else 'places'}. Show your working."
    )


def _validate_calculation_source(source: EconomicsSource) -> None:
    # These are semantic input selectors, not answer constants. A numeric cell
    # in the same position under a different heading is a different quantity.
    role_cells = {
        "pes_data_table": {(0, 1): "PES coefficient", (2, 0): "Rural"},
        "elasticity_data_table": {(0, 1): "PED", (2, 0): "Cinema"},
        "data_table": {
            (0, 1): "Quantity demanded index",
            (0, 2): "Average price index",
            (1, 0): "2021",
            (3, 0): "2023",
        },
        "concentration_ratio_table": {(0, 1): "Market share"},
        "opportunity_cost_ppc_table": {
            (0, 0): "Consumer goods",
            (1, 0): "Capital goods",
            (1, 2): "20",
            (1, 3): "40",
        },
        "shutdown_cost_table": {(0, 0): "Output", (0, 1): "Price", (0, 3): "AC"},
        "wage_rate_table": {
            (0, 1): "Average hourly wage",
            (1, 0): "2021",
            (2, 0): "2024",
        },
        "inflation_index_table": {(0, 1): "CPI index", (1, 0): "2021", (3, 0): "2023"},
        "development_data_table": {(0, 1): "HDI"},
        "income_tax_schedule_table": {(0, 2): "Marginal rate", (2, 0): "Higher"},
        "public_spending_pie_table": {
            (0, 1): "Share",
            (1, 0): "Health",
            (2, 0): "Education",
        },
    }
    try:
        if any(
            source.rows[row][column].printed() != label
            for (row, column), label in role_cells.get(source.kind, {}).items()
        ):
            raise ValueError(
                "numeric source role does not match the requested quantity"
            )
    except IndexError as exc:
        raise ValueError("numeric source role is missing") from exc
    series_units = {
        "household_savings_line_chart": "%",
        "current_account_line_chart": "%",
        "terms_of_trade_index_chart": "index",
        "exchange_rate_index_chart": "index",
        "inequality_line_chart": "1",
        "gdp_growth_bar_chart": "%",
    }
    if source.kind in series_units:
        if (
            len(source.values) < 2
            or source.unit != series_units[source.kind]
            or len(set(source.labels)) != len(source.labels)
        ):
            raise ValueError(
                "Edexcel series has missing observations, labels or wrong units"
            )
        if source.kind == "current_account_line_chart" and any(
            v >= 0 for v in (source.values[0], source.values[-1])
        ):
            raise ValueError("deficit-size task requires initial and final deficits")
        if source.kind == "inequality_line_chart" and any(
            not 0 <= v <= 1 for v in source.values
        ):
            raise ValueError("Gini coefficients must use the zero-to-one scale")
        if source.kind in {
            "terms_of_trade_index_chart",
            "exchange_rate_index_chart",
        } and any(v <= 0 for v in source.values):
            raise ValueError("price indices must be positive")
    for name in {
        "pes_data_table": ["quantity_supply_change"],
        "elasticity_data_table": ["price_change"],
    }.get(source.kind, []):
        given = source.givens.get(name)
        if given is None or given.number is None or given.unit != "%":
            raise ValueError("missing candidate percentage input")
    if source.kind == "income_tax_schedule_table":
        given = source.givens.get("Additional taxable income")
        if (
            given is None
            or given.number is None
            or given.unit != "GBP"
            or given.number <= 0
        ):
            raise ValueError("missing candidate additional-income input")


def calculation_label(source: EconomicsSource, marks: int) -> str:
    return {
        "household_savings_line_chart": "Saving rate range",
        "current_account_line_chart": "Increase in deficit size",
        "terms_of_trade_index_chart": "Terms-of-trade percentage increase",
        "exchange_rate_index_chart": "Exchange-rate percentage increase",
        "inequality_line_chart": "Gini coefficient fall"
        if marks == 2
        else "Gini percentage fall",
        "pes_data_table": "Percentage price increase",
        "data_table": "Index difference"
        if marks == 2
        else "Quantity-index percentage increase",
        "elasticity_data_table": "Quantity-demanded percentage change",
        "concentration_ratio_table": "Three-firm concentration ratio",
        "opportunity_cost_ppc_table": "Consumer goods forgone",
        "shutdown_cost_table": "Total profit",
        "wage_rate_table": "Hourly-wage percentage increase",
        "inflation_index_table": "CPI index increase"
        if marks == 2
        else "CPI percentage increase",
        "development_data_table": "HDI difference",
        "income_tax_schedule_table": "Additional tax",
        "public_spending_pie_table": "Spending-share difference",
        "gdp_growth_bar_chart": "GDP-growth rate change",
    }[source.kind]


def _three_largest_shares(source: EconomicsSource) -> list[Decimal]:
    if len(source.rows) < 4 or any(len(row) not in {2, 3} for row in source.rows):
        raise ValueError("Concentration ratio requires at least three identified firms")
    firms = [row[0].text.strip().casefold() for row in source.rows[1:]]
    if not all(firms) or len(set(firms)) != len(firms):
        raise ValueError("Concentration shares require distinct firm identities")
    shares = [source.cell(row, 1, "%") for row in range(1, len(source.rows))]
    if any(not share.is_finite() or not 0 <= share <= 100 for share in shares):
        raise ValueError(
            "Market shares must be finite percentages between zero and 100"
        )
    if not 0 < sum(shares) <= 100:
        raise ValueError(
            "Listed market shares must have a positive total no greater than 100%"
        )
    return sorted(shares, reverse=True)[:3]


# Show substituted inputs without inventing unchecked intermediate outputs.
def calculation_working(source: EconomicsSource, marks: int) -> str:
    c, v, kind = source.cell, source.values, source.kind
    if kind == "household_savings_line_chart":
        return f"{max(v)} − {min(v)}"
    if kind == "current_account_line_chart":
        return f"|{v[-1]}| − |{v[0]}|"
    if kind in {"terms_of_trade_index_chart", "exchange_rate_index_chart"}:
        return f"({v[-1]} − {v[0]}) ÷ {v[0]} × 100"
    if kind == "inequality_line_chart":
        return (
            f"{v[0]} − {v[-1]}" if marks == 2 else f"({v[0]} − {v[-1]}) ÷ {v[0]} × 100"
        )
    if kind == "pes_data_table":
        return f"{source.givens['quantity_supply_change'].number} ÷ {c(2, 1, '1')}"
    if kind == "elasticity_data_table":
        return f"{c(2, 1, '1')} × ({source.givens['price_change'].number})"
    if kind == "data_table":
        return (
            f"{c(3, 1, 'index')} − {c(3, 2, 'index')}"
            if marks == 2
            else f"({c(3, 1, 'index')} − {c(1, 1, 'index')}) ÷ {c(1, 1, 'index')} × 100"
        )
    if kind == "concentration_ratio_table":
        return " + ".join(str(share) for share in _three_largest_shares(source))
    if kind == "opportunity_cost_ppc_table":
        return f"{c(0, 2, 'units')} − {c(0, 3, 'units')}"
    if kind == "shutdown_cost_table":
        return f"(£{c(1, 1, 'GBP')} − £{c(1, 3, 'GBP')}) × {c(1, 0, 'units')}"
    if kind == "wage_rate_table":
        return f"(£{c(2, 1, 'GBP')} − £{c(1, 1, 'GBP')}) ÷ £{c(1, 1, 'GBP')} × 100"
    if kind == "inflation_index_table":
        return (
            f"{c(3, 1, 'index')} − {c(1, 1, 'index')}"
            if marks == 2
            else f"({c(3, 1, 'index')} − {c(1, 1, 'index')}) ÷ {c(1, 1, 'index')} × 100"
        )
    if kind == "development_data_table":
        high, low = sorted((c(1, 1, "1"), c(2, 1, "1")), reverse=True)
        return f"{high} − {low}"
    if kind == "income_tax_schedule_table":
        return f"£{source.givens['Additional taxable income'].number} × {c(2, 2, '%')} ÷ 100"
    if kind == "public_spending_pie_table":
        return f"{c(1, 1, '%')} − {c(2, 1, '%')}"
    return f"{v[-1]} − {v[0]}"


def _positive_denominator(value: Decimal) -> Decimal:
    if value <= 0:
        raise ValueError("Edexcel calculation requires a positive denominator")
    return value


def calculation(source: EconomicsSource, marks: int) -> dict:
    kind = source.kind
    if (kind, marks) not in SUPPORTED_CALCULATIONS:
        raise ValueError(f"unsupported Edexcel calculation: {kind}/{marks}")
    _validate_calculation_source(source)
    c, v = source.cell, source.values

    def given(key: str) -> Decimal:
        number = source.givens[key].number
        if number is None:
            raise ValueError(f"Missing numeric input for {key}")
        return number

    unit: NumericUnit
    role, unit, dp = "result", "%", 1
    if kind == "household_savings_line_chart":
        role, unit, value = "saving_rate_range", "percentage points", max(v) - min(v)
        method = "Subtract the minimum saving rate from the maximum saving rate."
    elif kind == "current_account_line_chart":
        role, unit, value = (
            "deficit_size_increase",
            "percentage points",
            abs(v[-1]) - abs(v[0]),
        )
        method = (
            "Subtract the initial absolute deficit from the final absolute deficit."
        )
    elif kind in {"terms_of_trade_index_chart", "exchange_rate_index_chart"}:
        value = (v[-1] - v[0]) / v[0] * 100
        method = "Subtract the first index from the final index, divide by the first index and multiply by 100."
    elif kind == "inequality_line_chart":
        value = v[0] - v[-1]
        if marks == 2:
            unit, dp = "1", 2
        else:
            value = value / _positive_denominator(v[0]) * 100
        method = "Find the initial minus final Gini coefficient." + (
            " Divide by the initial coefficient and multiply by 100."
            if marks == 4
            else ""
        )
    elif kind == "pes_data_table":
        value = given("quantity_supply_change") / _positive_denominator(c(2, 1, "1"))
        method = (
            "Divide the stated percentage quantity-supply increase by the rural PES."
        )
    elif kind == "data_table":
        value = c(3, 1, "index") - c(
            3 if marks == 2 else 1, 2 if marks == 2 else 1, "index"
        )
        if marks == 2:
            unit = "index points"
        else:
            value = value / _positive_denominator(c(1, 1, "index")) * 100
        method = (
            "Use the specified quantity-demanded and price columns in 2023."
            if marks == 2
            else "Find the quantity-index increase, divide by its 2021 baseline and multiply by 100."
        )
    elif kind == "elasticity_data_table":
        value = c(2, 1, "1") * given("price_change")
        method = "Multiply cinema PED by the stated signed percentage price change."
    elif kind == "concentration_ratio_table":
        value = sum(_three_largest_shares(source), Decimal())
        method = "Add the market shares of the three largest firms."
    elif kind == "opportunity_cost_ppc_table":
        value, unit, dp = c(0, 2, "units") - c(0, 3, "units"), "consumer units", 0
        method = "Find the consumer goods forgone between the specified capital-output columns."
    elif kind == "shutdown_cost_table":
        value, unit, dp = (c(1, 1, "GBP") - c(1, 3, "GBP")) * c(1, 0, "units"), "GBP", 2
        method = "Subtract average total cost from price and multiply by output; a negative profit is a loss."
    elif kind == "wage_rate_table":
        value = (
            (c(2, 1, "GBP") - c(1, 1, "GBP"))
            / _positive_denominator(c(1, 1, "GBP"))
            * 100
        )
        method = (
            "Divide the hourly-wage increase by the initial wage and multiply by 100."
        )
    elif kind == "inflation_index_table":
        value = c(3, 1, "index") - c(1, 1, "index")
        if marks == 2:
            unit = "index points"
        else:
            value = value / _positive_denominator(c(1, 1, "index")) * 100
        method = "Use CPI index levels, not the separate annual inflation-rate column."
    elif kind == "development_data_table":
        value, unit, dp = abs(c(1, 1, "1") - c(2, 1, "1")), "1", 3
        method = "Subtract the lower HDI from the higher HDI."
    elif kind == "income_tax_schedule_table":
        value = given("Additional taxable income") * c(2, 2, "%") / 100
        unit, dp = "GBP", 2
        method = "Apply the higher-band marginal rate to the additional taxable income; do not tax the whole income again."
    elif kind == "public_spending_pie_table":
        value, unit = c(1, 1, "%") - c(2, 1, "%"), "percentage points"
        method = "Subtract education's spending share from health's share."
    else:
        value, unit = v[-1] - v[0], "percentage points"
        method = (
            "Subtract the first quarter's growth rate from the final quarter's rate."
        )
    output = NumericOutput(
        role=role,
        unit=unit,
        decimal_places=dp,
        scheme_pattern=rf"^{re.escape(calculation_label(source, marks))}:\s*(?P<value>[−+\-]?£?{NUMBER})",
    )
    try:
        return numeric_result({role: value}, [output], [method])
    except InvalidOperation as error:
        raise ValueError(
            "Edexcel result exceeds the available decimal precision"
        ) from error


def _solve_rebased_index(item: dict, source: EconomicsSource) -> dict:
    """Read the two years from the printed question, independently of the key."""
    _validate_calculation_source(source)
    match = re.fullmatch(
        r"If (Year [0-9]+) were the base year \(100\), what would the terms-of-trade "
        r"index be in (Year [0-9]+)\? Give your answer to 1 decimal place\.",
        item["prompt"],
    )
    readings = dict(zip(source.labels[1:-1], source.values[1:-1], strict=True))
    if not match or not all(label in readings for label in match.groups()):
        raise ValueError("Invalid rebased index years")
    base, target = (readings[label] for label in match.groups())
    results = {
        value: str(
            (value / base * 100).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
        )
        for value in readings.values()
        if value != base
    }
    answer = results.get(target)
    choices = item.get("choices", [])
    if (
        answer is None
        or len(choices) != 4
        or len(set(choices)) != 4
        or answer not in choices
        or not set(choices).issubset(results.values())
    ):
        raise ValueError("Invalid rebased index options")
    return {
        "answer": answer,
        "steps": [
            f"Read {base} in {match[1]} and {target} in {match[2]}.",
            "Divide the target reading by the new base and multiply by 100.",
        ],
        "mark_points": [answer],
    }


def solve_economics_contract(item: dict) -> dict | None:
    contract = (item.get("authoring_context") or {}).get("economics_input_contract")
    if contract is None:
        return None
    source = EconomicsSource.model_validate(contract["source"])
    if contract.get("source_fingerprint") != source.fingerprint():
        raise ValueError("Edexcel numeric source fingerprint mismatch")
    if item.get("prompt") != contract.get("requested_prompt") or item.get(
        "marks"
    ) != contract.get("marks"):
        raise ValueError("Edexcel numeric request changed")
    stimulus = item.get("stimulus", {})
    descriptors = {
        "kind": source.kind,
        "source_id": source.source_id,
        "source_fingerprint": source.fingerprint(),
        "provenance": source.provenance,
        "x_label": source.x_label,
        "y_label": source.y_label,
    }
    # Retained v1 packets may omit these fields; v2 requires the complete set.
    if (
        any(
            stimulus.get(name) != value
            for name, value in descriptors.items()
            if source.version == ECONOMICS_SOURCE_BINDING_VERSION or name in stimulus
        )
        or stimulus.get("values") != [float(v) for v in source.values]
        or stimulus.get("point_labels") != source.labels
        or stimulus.get("rows")
        != [[cell.printed() for cell in row] for row in source.rows]
        or stimulus.get("source_text") != source.context
        or stimulus.get("unit") != source.unit
        or stimulus.get("givens")
        != {name: cell.printed() for name, cell in source.givens.items()}
    ):
        raise ValueError("Edexcel candidate source differs from the numeric contract")
    if (
        source.kind == "terms_of_trade_index_chart"
        and item.get("kind") == "multiple_choice"
        and item.get("command_word") == "mcq"
        and item["marks"] == 1
    ):
        return _solve_rebased_index(item, source)
    if item.get("command_word", "").casefold() != "calculate":
        raise ValueError("Edexcel numeric contract has a different requested operation")
    if item["prompt"] != calculation_prompt(source, int(item["marks"])):
        raise ValueError("Edexcel numeric request changed")
    return calculation(source, int(item["marks"]))
