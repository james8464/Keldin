# Repair source-reading tasks without setting a general selected-response demand policy.

from __future__ import annotations

import random
from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple


class DiagramTask(NamedTuple):
    context: str
    question: str
    choices: tuple[str, str, str, str]
    explain: str
    knowledge: str
    application: str
    analysis: str


# Each diagram supplies a one-mark interpretation and a distinct four-mark application.
# The first option is the key before the paper's seeded shuffle.
DIAGRAM_TASKS = {
    "poverty_trap_diagram": DiagramTask(
        "In a rural economy most households depend on farm income. Local banks rely on household deposits to finance loans to farmers.",
        "Which policy would most directly break the link between low saving and low investment shown in the diagram?",
        (
            "Providing equipment loans funded by overseas lenders",
            "Training workers in harvesting techniques",
            "Guaranteeing a higher price for crops",
            "Reducing income tax on farm workers",
        ),
        "With reference to the diagram, explain how a grant for irrigation equipment could help farmers escape the poverty trap.",
        "Investment is spending on capital goods. New equipment can raise output per worker.",
        "A grant allows farmers to install irrigation even when low local saving limits bank finance.",
        "More reliable harvests raise output per worker and farm incomes, allowing households to save and finance further investment.",
    ),
    "lorenz_curve": DiagramTask(
        "Households are ranked from the lowest to the highest disposable income. The government increases benefits for the poorest households, financed by a tax on the richest.",
        "Which change in the diagram would indicate a rise in the Gini coefficient?",
        (
            "A larger area between the curve and the equality line",
            "A smaller area between the curve and the equality line",
            "The curve coinciding with the equality line",
            "A rise in each household's income by the same percentage",
        ),
        "Using the diagram, explain the likely effect of the tax and benefit changes on the distribution of disposable income.",
        "The Lorenz curve plots cumulative shares of income against cumulative shares of households ranked by income.",
        "The transfer increases the share of disposable income received by the poorest households.",
        "The curve moves towards the equality line as the cumulative income share at lower ranks rises, reducing inequality.",
    ),
    "laffer_curve": DiagramTask(
        "A government is considering a small cut in its single rate of income tax. The economy initially lies to the right of the peak shown.",
        "According to the curve, how would a small reduction in the tax rate affect total tax revenue from this starting point?",
        (
            "Revenue would rise",
            "Revenue would fall",
            "Revenue would stay at its maximum",
            "Revenue would fall to zero",
        ),
        "Using the diagram, explain one reason why a higher rate of income tax may reduce tax revenue.",
        "Tax revenue depends on both the tax rate and the amount of income declared for tax.",
        "The economy is on the downward-sloping section of the Laffer curve, beyond the revenue-maximising rate.",
        "A lower reward for extra work may reduce hours worked and taxable earnings enough to outweigh the higher tax rate.",
    ),
    "money_market_diagram": DiagramTask(
        "The central bank increases the supply of money. Demand for money is unchanged.",
        "Which change in the money market diagram represents the central bank's action?",
        (
            "A rightward shift of the vertical curve",
            "A leftward shift of the vertical curve",
            "A rightward shift of the downward-sloping curve",
            "A leftward shift of the downward-sloping curve",
        ),
        "Using the diagram, explain one likely effect of the increase in the money supply on business investment.",
        "The interest rate is the cost of borrowing. Equilibrium occurs where the demand for money equals the money supply.",
        "An increase in money supply creates excess supply at the original interest rate, so the equilibrium rate falls.",
        "Lower borrowing costs make more investment projects profitable, encouraging firms to buy capital goods.",
    ),
    "tariff_diagram": DiagramTask(
        "The government of a small economy imposes an import tariff. The world price remains unchanged.",
        "At the higher price shown, what happens to domestic production and domestic consumption?",
        (
            "Production rises and consumption falls",
            "Production falls and consumption rises",
            "Production and consumption both rise",
            "Production and consumption both fall",
        ),
        "Using the diagram, explain how the government could calculate its revenue from the tariff.",
        "A specific tariff is a tax per unit imported. Total receipts are the tax per unit multiplied by the number of units imported.",
        "The vertical distance between the two price lines measures the tariff per unit.",
        "At the higher price subtract domestic supply from domestic demand. Multiply this narrower import gap by the tariff per unit.",
    ),
    "exchange_rate_diagram": DiagramTask(
        "US households increase their purchases of British exports. The supply of sterling on the foreign exchange market is unchanged.",
        "Which movement of the equilibrium in the diagram is most likely?",
        (
            "More dollars per pound and more pounds traded",
            "More dollars per pound and fewer pounds traded",
            "Fewer dollars per pound and more pounds traded",
            "Fewer dollars per pound and fewer pounds traded",
        ),
        "Using the diagram, explain one likely effect of this change in export demand on the sterling cost of imports from the USA.",
        "An appreciation means a unit of domestic currency buys more foreign currency.",
        "US buyers demand more pounds to pay exporters. The demand curve shifts right, increasing the number of dollars per pound.",
        "A UK buyer needs fewer pounds to pay a fixed dollar price, reducing the sterling cost of the import.",
    ),
    "phillips_curve": DiagramTask(
        "An economy starts at its natural rate of unemployment. The government increases spending to stimulate aggregate demand.",
        "As inflation rises, what happens to unemployment along the long-run Phillips curve shown?",
        (
            "It remains unchanged",
            "It falls",
            "It rises",
            "It first rises and then falls",
        ),
        "Using the short-run Phillips curve, explain one possible conflict between government macroeconomic objectives following this increase in spending.",
        "Expansionary fiscal policy raises aggregate demand. Firms may increase output and demand more labour.",
        "Unemployment falls as the economy moves up the short-run curve from the natural rate.",
        "Greater pressure on capacity raises prices more quickly, so lower unemployment can conflict with low and stable inflation.",
    ),
    "keynesian_as_diagram": DiagramTask(
        "The government is considering an increase in spending. Firms can bring idle machinery back into use at low cost.",
        "On which part of the aggregate supply curve would a given rise in aggregate demand have the smallest effect on the price level?",
        (
            "The flattest section",
            "The steepest section",
            "The point where aggregate demand initially crosses supply",
            "Every section would show the same price change",
        ),
        "With reference to the diagram, explain how spare capacity affects the impact of higher government spending on real GDP.",
        "Government spending is a component of aggregate demand. Spare capacity means resources are available to increase production.",
        "Idle machinery allows production to expand along the flatter part of the Keynesian aggregate supply curve.",
        "Higher demand therefore raises real GDP with little price pressure. Near capacity, higher costs limit the output response.",
    ),
    "ad_as_diagram": DiagramTask(
        "Firms in an economy experience a fall in the price of imported energy. Aggregate demand is unchanged.",
        "Which change in the diagram would result from a fall in firms' unit costs?",
        (
            "Aggregate supply shifts to the right",
            "Aggregate supply shifts to the left",
            "Aggregate demand shifts to the right",
            "Aggregate demand shifts to the left",
        ),
        "With reference to the diagram, explain one likely effect of the fall in energy prices on real GDP.",
        "Aggregate supply is the output firms are willing to produce at each price level. Lower unit costs make additional output profitable.",
        "Cheaper imported energy shifts the upward-sloping supply curve to the right at unchanged aggregate demand.",
        "The new intersection lies further along the demand curve at a lower price level and a higher level of real GDP.",
    ),
}


def _contextual_options(
    kind: str, prompt: str
) -> tuple[str, list[str] | None, list[str], str]:
    """Resolve fixed economic scenarios separately from numerical sources."""
    working = ""
    answers = None
    reasons: list[str] = []
    if kind == "business_objective_context":
        prompt = "For the firm with a downward-sloping demand curve, which one of the following conditions identifies unconstrained revenue maximisation?"
        answers = ["MR = 0", "MC = MR", "AC = AR", "MC = AC"]
        reasons = [
            "MC = MR identifies profit maximisation, not revenue maximisation.",
            "AC = AR identifies normal profit, not maximum revenue.",
            "MC = AC identifies minimum average cost, not maximum revenue.",
        ]
    elif kind == "xed_context":
        prompt = "Goods A and B have positive cross elasticity of demand. If the price of B falls, what is the likely effect on demand for A, other things equal?"
        answers = [
            "Demand for A shifts left",
            "Demand for A shifts right",
            "Supply of A shifts left",
            "Supply of A shifts right",
        ]
        reasons = [
            "A cheaper substitute attracts buyers away from A, not towards it.",
            "The change affects demand for A rather than A's production costs.",
            "The change affects demand for A rather than A's production costs.",
        ]
    elif kind == "imperfect_information_context":
        prompt = (
            "Which feature explains the information failure described in the source?"
        )
        answers = [
            "Buyers cannot assess quality accurately before purchase",
            "Buyers know quality but prefer cheaper products",
            "All buyers and sellers possess the same complete quality information",
            "Production uses scarce resources",
        ]
        reasons = [
            "An informed preference is not itself information failure.",
            "Complete shared information removes this particular asymmetry.",
            "Scarcity does not explain buyers' missing quality information.",
        ]
    elif kind == "minimum_wage_context":
        prompt = "How does the hourly wage gap between drivers and packers change after the increase?"
        answers = [
            "It narrows from £2 to £1",
            "It widens from £1 to £2",
            "It stays at £2",
            "It falls from £2 to zero",
        ]
        working = "The original gap is £13 − £11 = £2. The new gap is £13 − £12 = £1."
        reasons = [
            "Drivers’ pay is fixed while packers’ pay rises, so the gap narrows.",
            "This ignores the rise in packers’ pay.",
            "Drivers still earn £1 more per hour.",
        ]
    elif kind == "contestability_barrier_table":
        prompt = (
            "Based on the table, which change directly reduces the barrier currently "
            "classified as High?"
        )
        answers = [
            "Lower sunk costs",
            "Higher legal barriers to entry",
            "Exclusive access to key inputs",
            "Stronger brand loyalty for incumbents",
        ]
        reasons = [
            "The table classifies legal barriers as Low, and raising them increases rather than reduces a barrier.",
            "Exclusive input access creates a barrier but is not the High row identified in the table.",
            "Brand loyalty creates a barrier but is not the High row identified in the table.",
        ]
    elif kind == "multiplier_context":
        prompt = "Which phase of the economic cycle is associated with output near a peak and strong demand pressure?"
        answers = ["Boom", "Trough", "Recession", "Early recovery from a trough"]
        reasons = [
            "A trough is a low point in output.",
            "A recession involves falling output, not a peak.",
            "Early recovery starts from depressed output rather than the cycle's peak.",
        ]
    elif kind == "unemployment_rate_bar_chart":
        prompt = "Suppose unemployment rises in one of the economies shown. Which consequence is most likely, other things equal?"
    return prompt, answers, reasons, working


def _gini_change_options(source):
    # Both magnitude and direction must distinguish the keyed response.
    values = source.values
    if len(values) < 3 or not 0 <= values[-1] < values[1] < values[0] <= 1:
        raise ValueError("The Gini comparison needs a fall over both intervals")
    initial, second, final = values[0], values[1], values[-1]
    fall = initial - final
    first_interval = initial - second
    answers = [
        f"The Gini coefficient {direction} by {amount:f} over the period shown"
        for amount in (fall, first_interval)
        for direction in ("fell", "rose")
    ]
    reasons = [
        "The size is correct but the final coefficient is lower.",
        "This measures only the first interval.",
        "This reverses the first interval and ignores the remaining years.",
    ]
    working = f"The fall over the full period is {initial:f} − {final:f} = {fall:f}."
    return answers, reasons, working


def _rebased_index_options(source):
    # The written question uses the first and last years. Here students
    # rebase two other readings. Each wrong answer uses a different year.
    years = dict(zip(source.values[1:-1], source.labels[1:-1], strict=True))
    if len(years) < 5 or min(years) <= 0:
        raise ValueError("Rebasing needs five distinct positive interior readings")
    base, target, *others = random.Random(source.source_id).sample(list(years), 5)
    prompt = (
        f"If {years[base]} were the base year (100), what would the terms-of-trade "
        f"index be in {years[target]}? Give your answer to 1 decimal place."
    )
    answers = [
        str((100 * value / base).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
        for value in (target, *others)
    ]
    working = f"{target} ÷ {base} × 100 = {answers[0]} (to 1 decimal place)."
    reasons = [
        f"This uses {years[value]} instead of {years[target]}." for value in others
    ]
    return prompt, answers, reasons, working


def selection_contract(part, source, *, source_reference=""):
    kind = source.kind
    prompt = part.prompt
    answers = None
    reasons = []
    working = ""
    if kind in {"line_graph", "index_number_chart", "data_table"}:
        if kind == "data_table":
            first, last = source.cell(1, 2, "index"), source.cell(3, 2, "index")
            measure = "the average price index between 2021 and 2023"
        else:
            first, last = source.values[0], source.values[-1]
            measure = f"the index between {source.labels[0]} and {source.labels[-1]}"
        prompt = f"Using {source_reference}, which of the following is the change in {measure}, in index points?"
        answers = [
            f"{number:f}" for number in (last - first, first - last, first, last)
        ]
        working = f"Subtract the first index from the last. {last:f} - {first:f} = {answers[0]} index points."
        reasons = [
            "The order of subtraction is reversed.",
            "This is the initial level of the index.",
            "This is the final level of the index.",
        ]
    elif kind == "market_share_bar_chart":
        ranked = sorted(source.values, reverse=True)
        answers = [f"{value:.1f}%" for value in ranked[:4]]
        reasons = ["This is a smaller firm's share, not the largest share."] * 3
    elif kind == "concentration_ratio_table":
        largest, second, third = sorted(
            (source.cell(row, 1, "%") for row in range(1, len(source.rows))),
            reverse=True,
        )[:3]
        table = source_reference or "the table"
        prompt = f"Using {table}, what is the two-firm concentration ratio?"
        answers = [
            f"{largest + second:f}%",
            f"{largest + third:f}%",
            f"{second + third:f}%",
            f"{largest:f}%",
        ]
        working = (
            f"The two largest shares in {table} are {largest:f}% and {second:f}%. "
            f"Adding them gives {answers[0]}."
        )
        reasons = [
            "This combines the largest and third-largest firms.",
            "This combines the second- and third-largest firms.",
            "This gives only the largest firm's share.",
        ]
    elif kind == "production_possibility_frontier":
        figure = source_reference or "the figure"
        prompt = f"Which statement correctly interprets point A in {figure}?"
        answers = [
            "It is an attainable and productively efficient combination",
            "It is an attainable but productively inefficient combination",
            "It is a combination beyond the economy's productive capacity",
            "It shows maximum production of Good X and no production of Good Y",
        ]
        working = (
            f"In {figure}, A lies on the frontier. More of either good could be "
            "produced only by giving up some of the other."
        )
        reasons = [
            "A is on the frontier, not inside it.",
            "A is on the frontier, not outside it.",
            "A is not at the Good X intercept; it shows positive output of both goods.",
        ]
    elif kind == "inequality_line_chart":
        answers, reasons, working = _gini_change_options(source)
    elif kind == "terms_of_trade_index_chart":
        prompt, answers, reasons, working = _rebased_index_options(source)
    elif kind == "current_account_line_chart":
        if not source.values or not all(value < 0 for value in source.values):
            raise ValueError("current-account source must show a deficit in every year")
        narrowing_index = next(
            (
                index
                for index in range(1, len(source.values))
                if source.values[index] > source.values[index - 1]
            ),
            None,
        )
        if narrowing_index is None:
            raise ValueError("current-account source needs a non-widening interval")
        answers = [
            "The current account was in deficit in every year shown",
            "The current account deficit widened in every year shown",
            "The current account was in surplus in the final year shown",
            "The current account balance was positive in every year shown",
        ]
        reasons = [
            "The deficit narrows between "
            f"{source.labels[narrowing_index - 1]} and {source.labels[narrowing_index]}; "
            "the line moves towards zero rather than widening throughout.",
            f"The final reading is {source.values[-1]}, which is below zero and therefore a deficit.",
            "Every plotted reading is below zero, so the balance is never positive.",
        ]
    elif kind == "opportunity_cost_ppc_table":
        # Read the transposed table by the requested capital-output labels.
        initial = next(i for i, c in enumerate(source.rows[1]) if c.number == 20)
        final = next(i for i, c in enumerate(source.rows[1]) if c.number == 40)
        cost = source.cell(0, initial, "units") - source.cell(0, final, "units")
        answers = [
            f"{cost:f} consumer goods",
            "20 consumer goods",
            "40 consumer goods",
            "85 consumer goods",
        ]
        reasons = [
            "This uses the capital-goods increase instead of consumer goods forgone.",
            "This uses final capital output instead of the opportunity cost.",
            "This is initial consumer output, not its reduction.",
        ]
    elif kind == "investment_line_chart":
        first, final = source.values[3], source.values[6]
        answers = [
            f"{first - final:.1f} percentage points",
            f"{(first - final) / first * 100:.1f} percentage points",
            f"{final:.1f} percentage points",
            f"{final - first:.1f} percentage points",
        ]
        prompt = f"What is the fall in investment as a share of GDP from {source.labels[3]} to {source.labels[6]}, in percentage points?"
        reasons = [
            "This is the relative percentage fall, not the percentage-point difference.",
            "This is the final investment share, not the fall.",
            "The requested fall is a positive size, not the signed final-minus-initial change.",
        ]
    elif kind == "aggregate_demand_spending_table":
        table = source_reference or "the table"
        investment_rise = source.cell(1, 2, "1") - source.cell(1, 1, "1")
        consumption_fall = source.cell(2, 1, "1") - source.cell(2, 2, "1")
        change = investment_rise - consumption_fall
        prompt = (
            f"Using {table}, what is the combined effect of the two spending changes "
            "on aggregate demand before any multiplier effects? Assume other components are unchanged."
        )
        answers = [
            f"An increase of £{value:f} billion"
            for value in (
                change,
                investment_rise + consumption_fall,
                investment_rise,
            )
        ] + [f"A decrease of £{consumption_fall:f} billion"]
        working = (
            f"Investment rises by £{investment_rise:f} billion and household "
            f"consumption falls by £{consumption_fall:f} billion. The net initial "
            f"increase in aggregate demand is £{change:f} billion."
        )
        reasons = [
            "This adds the fall in household consumption instead of subtracting it.",
            "This counts the rise in investment but omits the fall in household consumption.",
            "This reports the size of the consumption fall, not the combined effect.",
        ]
    else:
        prompt, answers, reasons, working = _contextual_options(kind, prompt)
    if answers is None:
        return prompt, part.options, part.mark_scheme
    if len(set(answers)) != 4:
        raise ValueError(f"{kind} has colliding source-derived options")
    labels = [option.label for option in part.options]
    if len(labels) != 4 or len(set(labels)) != 4 or part.correct_option not in labels:
        raise ValueError("Expected four distinct options including the keyed answer")
    wrong = iter(zip(answers[1:], reasons, strict=True))
    options, rejected = [], []
    for option in part.options:
        if option.label == part.correct_option:
            answer = answers[0]
        else:
            answer, reason = next(wrong)
            rejected.append(f"Reject {option.label}: {reason}")
        options.append(option.model_copy(update={"text": answer}))
    return (
        prompt,
        options,
        [
            f"The only correct answer is {part.correct_option}: {answers[0]}",
            *([working] if working else []),
            *rejected,
            (
                "Do not award a mark for any other option."
                if kind == "current_account_line_chart"
                else "Award one mark for the keyed response only; explanations do not create extra credit."
            ),
        ],
    )
