"""Derive conditional Business analysis from the candidate's task."""

import re
from dataclasses import dataclass
from typing import Any

FISCAL_POLICY_PROMPT = (
    "Analyse how a government changing its fiscal policy might affect a "
    "business which provides healthcare products."
)
AQA_BUSINESS_FISCAL_SCOPE = "aqa-business-fiscal-policy-effects-v1"
INNOVATION_HR_PROMPT = (
    "Analyse how adopting an innovation strategy might affect the human "
    "resources function of a business."
)
AQA_BUSINESS_INNOVATION_HR_SCOPE = "aqa-business-innovation-hr-v1"
AQA_BUSINESS_CUSTOMER_RETENTION_SCOPE = "aqa-business-customer-retention-v1"
AQA_BUSINESS_MARKET_SHARE_SCOPE = "aqa-business-market-share-v1"
BUSINESS_EVALUATION_OUTCOMES = {
    AQA_BUSINESS_CUSTOMER_RETENTION_SCOPE: "customer retention",
    AQA_BUSINESS_MARKET_SHARE_SCOPE: "market share",
    "aqa-business-operating-profit-v1": "operating profit",
    "aqa-business-long-term-cash-flow-v1": "long-term cash flow",
}
_SCOPE_FOR_OUTCOME = {
    outcome: scope for scope, outcome in BUSINESS_EVALUATION_OUTCOMES.items()
}

_STRATEGY_ESSAY = re.compile(
    r"A business operating in (?P<market>[^.]+?) recorded revenue growth of "
    r"(?P<growth>[-−]?\d+(?:\.\d+)?%) last year and has an investment budget of "
    r"(?P<budget>£\d+m)\. Evaluate whether prioritising "
    r"(?P<driver>[^.]+?) rather than (?P<comparator>[^.]+?) is likely to be "
    r"the better way to improve (?P<outcome>[^.]+?) over the next "
    r"(?P<horizon>[3-6] years)\."
)


@dataclass(frozen=True)
class _EvaluationCase:
    routes: dict[str, str]
    limitation: str
    evidence: str
    timing: str
    judgement: str


_EVALUATION_CASES = {
    ("plant-based food", "customer retention"): _EvaluationCase(
        routes={
            "motivation and engagement": (
                "Motivation and engagement can improve how consistently staff respond to customers and resolve problems. "
                "A quick and accurate response to a product or delivery problem can protect repeat orders."
            ),
            "workforce planning and objectives": (
                "Workforce planning can put enough trained staff in production and customer service when required. "
                "Fewer missed deliveries and more consistent product quality can give customers a reason to buy again."
            ),
        },
        limitation="Recognition and feedback can improve engagement but cannot repair a staffing or skills shortage at peak times.",
        evidence=(
            "Last year's {growth} revenue growth might increase pressure on capacity, but revenue does not show why customers return. "
            "Compare the cost of each strategy within the {budget} investment budget."
        ),
        timing=(
            "Over {horizon}, a pilot could compare repeat-order rates and complaints before committing the full budget. "
            "Predictable staffing can give motivated teams the time and skills to serve customers well."
        ),
        judgement=(
            "Prioritise motivation where the same staffing can deliver better service. Workforce planning is stronger where "
            "understaffing causes recurring errors or delays. The better choice depends on the source of lost repeat orders."
        ),
    ),
    ("repairable electronics", "customer retention"): _EvaluationCase(
        routes={
            "competitive positioning": (
                "The firm can differentiate its repairable electronics by offering readily available parts and dependable repair service. "
                "Customers who trust the products will remain usable have more reason to buy from the firm again."
            ),
            "direction, risk and strategic fit": (
                "By testing how a repair service fits its capabilities, the firm can prioritise staff training, parts supply or a repair partner. "
                "Reliable repairs reduce the risk of leaving existing customers without support and can improve repeat purchasing."
            ),
        },
        limitation=(
            "Positioning cannot retain customers if the firm fails to fulfil its service promise. Equally, a sound operating plan offers "
            "little differentiation unless customers can see why the offer is more valuable."
        ),
        evidence=(
            "The {growth} revenue growth could reflect new buyers or prices. It gives no repeat-purchase rate. Compare repair capacity "
            "and the cost of communicating the offer within the {budget} investment budget."
        ),
        timing=(
            "Over {horizon}, compare repeat purchases across customer groups and check repair completion and parts availability. "
            "A repair pilot can test delivery before a market-wide positioning campaign."
        ),
        judgement=(
            "Prioritise positioning if the firm already supplies dependable repairs that too few customers recognise. "
            "Prioritise strategic fit if unreliable support puts existing customers at risk."
        ),
    ),
    ("home energy", "market share"): _EvaluationCase(
        routes={
            "mission, objectives and performance": (
                "Setting a clear goal for market share can align teams around gaining home energy customers. Tracking conversion "
                "against that goal helps the firm identify and address weak sales channels."
            ),
            "investment appraisal and strategic options": (
                "Appraising different products or sales channels can identify which proposal offers enough new demand at an acceptable cost. "
                "Investing in the stronger option can grow sales faster than rivals and raise market share."
            ),
        },
        limitation=(
            "Targets alone do not finance customer acquisition. Appraisals also depend on uncertain forecasts and can favour "
            "cash returns without establishing whether the firm gains customers relative to rivals."
        ),
        evidence=(
            "Revenue grew {growth} last year. It does not show that growth exceeded the rest of the market. "
            "With a {budget} budget, compare likely customer gains against the cost of each feasible investment."
        ),
        timing=(
            "Over {horizon}, track sales relative to the market and review customer acquisition as investments mature. "
            "Short-run revenue growth may reflect higher prices rather than a lasting gain in customer numbers."
        ),
        judgement=(
            "Prioritise appraisal if the main choice is where to commit scarce capital. Prioritise objectives and performance "
            "measurement if teams already have viable investments but are not working towards market-share growth."
        ),
    ),
    ("home energy", "customer retention"): _EvaluationCase(
        routes={
            "financial objectives and accounts": (
                "Financial objectives and accounts can show whether the firm earns enough from current home energy services to sustain support. "
                "A clear objective for service spending can prevent indiscriminate cuts that would drive customers away."
            ),
            "ratios, investment appraisal and budgeting": (
                "Budgets and appraisal can compare investments in installation, maintenance or customer support, while ratios help test affordability. "
                "Funding the option that reliably resolves customer problems can protect repeat purchases."
            ),
        },
        limitation=(
            "Accounts record financial performance but cannot by themselves explain why customers leave. An investment appraisal can also "
            "overstate the retention gain if its forecasts are unreliable."
        ),
        evidence=(
            "The {growth} revenue change could come from price, volume or both. It does not establish a retention problem. "
            "The {budget} investment budget is a limit, so compare the expected benefit with the competing uses of that funding."
        ),
        timing=(
            "Over {horizon}, compare repeat purchases and complaints with cash outflows and service costs. Stage expenditure if the cause "
            "of lost customers is uncertain or the benefit will take time to appear."
        ),
        judgement=(
            "Prioritise appraisal and budgeting where the firm has plausible service investments and needs to choose between them. "
            "Financial objectives and accounts matter first if the firm has no reliable picture of what it can keep funding."
        ),
    ),
}


_MARKET_INVESTMENTS = {
    "urban delivery": ("electric delivery vans", "route planning software"),
    "home energy": (
        "home insulation installations",
        "aftercare for existing installations",
    ),
    "specialist training": (
        "remote specialist courses",
        "additional on-site instructors",
    ),
    "plant-based food": (
        "higher-capacity packing equipment",
        "refrigerated distribution",
    ),
    "accessible tourism": ("accessible transport", "staff training in accessibility"),
    "repairable electronics": ("a spare-parts service", "repair technician training"),
}

# Each route identifies the mechanism and the condition under which it is useful.
# Projects are hypothetical uses of the printed budget, never extra case facts.
_STRATEGY_ROUTES = {
    "business objectives and stakeholders": "If owners and customers value different features, agree targets for {project} that balance expected returns with customer needs.",
    "business ownership and external environment": "If access to finance limits {project}, compare retained control with raising external equity, and check whether regulation or demand changes its viability.",
    "risk, reward and opportunity cost": "If committing to {project} excludes {alternative}, compare the value of the next-best use of funds and test the downside if uptake falls short.",
    "leadership styles": "If staff have knowledge needed to deliver {project}, involve them in decisions so that operational problems surface before rollout.",
    "decision-making models and data": "If expected usage of {project} is uncertain, estimate take-up and costs under different scenarios, then test the assumptions with a pilot.",
    "stakeholder power and conflict": "If staff or customers can impede {project}, negotiate how to meet their needs and identify which concessions could avoid costly delays or lost custom.",
    "market research and objectives": "If demand for {project} is poorly understood, research willingness to buy and use it to set a measurable sales target before committing funds.",
    "segmentation, targeting and positioning": "If customer needs differ, target {project} at the segment most likely to value it and communicate why it serves them better than competitors' offers.",
    "marketing mix and digital marketing": "If awareness is weak, match the price, sales channel and promotion of {project} to the intended customers and track conversions before expanding.",
    "capacity, productivity and efficiency": "If a capacity bottleneck delays delivery, redesign work around {project} to serve more customers using the same staff hours.",
    "quality and inventory management": "If defects or shortages undermine reliability, set quality checks and reorder points for the resources needed to deliver {project}.",
    "supply chains and operational objectives": "If delays originate with suppliers, compare delivery reliability and lead times when selecting partners for {project}.",
    "financial objectives and accounts": "If existing margins are unclear, use cost and revenue information to set a performance threshold for {project} that makes further investment worthwhile.",
    "ratios, investment appraisal and budgeting": "If affordability is uncertain, check liquidity and forecast the timing and size of the returns from {project} before setting a spending limit.",
    "cash flow, profit and sources of finance": "If bills fall due before customer receipts arrive, compare borrowing with staging the payments for {project} to avoid running out of cash.",
    "workforce planning and objectives": "If skills gaps constrain {project}, forecast staff requirements and train or recruit in time to keep delivery reliable.",
    "motivation and engagement": "If avoidable errors reflect low engagement, give staff feedback and ownership of improvements to {project} so that problems are reported and corrected sooner.",
    "organisational design and employer-employee relations": "If slow approval or poor cooperation delays {project}, clarify who can decide and consult employees on new responsibilities to reduce disruption.",
    "mission, objectives and performance": "If teams pursue conflicting goals, set a shared objective for {project} and use regular performance checks to redirect effort before problems compound.",
    "SWOT, PEST and competitive forces": "If external conditions may change, check the business's ability to deliver {project} against regulation and competitor responses before committing.",
    "investment appraisal and strategic options": "If several feasible projects compete for funding, compare future net cash benefits from {project} and {alternative}, allowing for timing and uncertain assumptions.",
    "Ansoff's matrix": "If growth from current customers is limited, compare offering {project} to the existing market with taking an existing offer into a new market, accounting for differing knowledge and risk.",
    "competitive positioning": "If close substitutes make price the main basis of competition, use {project} to offer a distinctive benefit customers value and test whether it changes buying behaviour.",
    "direction, risk and strategic fit": "If skills and systems may be insufficient, assess what {project} requires and pilot it before committing to a strategy the firm may struggle to deliver.",
    "organic growth, mergers and alliances": "If building capacity internally would take too long, compare an alliance for {project} with internal development, weighing speed against control and a share of returns.",
    "innovation and digital technology": "If a process problem limits current service, pilot a new process or digital tool for {project}, measuring whether it improves reliability before scaling it.",
    "internationalisation and globalisation": "If domestic suppliers cannot support {project} at the required scale, compare overseas suppliers while allowing for shipping reliability and exchange-rate exposure.",
    "forces for change and resistance": "If employees oppose the changes needed for {project}, identify the causes of resistance and use consultation or training to reduce delays and rework.",
    "culture and implementation": "If teams work in isolation, assign shared delivery milestones for {project} and make reporting problems routine so teams can resolve them before they reach customers.",
    "strategic drift and reasons for failure": "If past practices no longer meet customer expectations, compare recent service evidence with competitors and revise {project} before investing in an outdated offer.",
}

_OUTCOME_TESTS = {
    "operating profit": (
        "Check whether the extra revenue or operating cost savings exceed any additional operating costs.",
        "increase in revenue less operating costs",
    ),
    "market share": (
        "Check whether gaining or serving customers grows sales faster than rivals in the same market.",
        "growth in sales relative to the market",
    ),
    "long-term cash flow": (
        "Check whether extra cash receipts or lower payments exceed the cash outlays, accounting for timing and payment delays.",
        "improvement in net cash receipts after investment outflows",
    ),
    "customer retention": (
        "Check whether the improvement gives current customers a reason to return or removes a reason for switching.",
        "improvement in repeat purchases by existing customers",
    ),
}


def _strategy_comparison(request: re.Match[str]) -> list[str] | None:
    market, driver, comparator, outcome = (
        request[key] for key in ("market", "driver", "comparator", "outcome")
    )
    investments = _MARKET_INVESTMENTS.get(market)
    first = _STRATEGY_ROUTES.get(driver)
    second = _STRATEGY_ROUTES.get(comparator)
    if investments is None or first is None or second is None or driver == comparator:
        return None
    project, alternative = investments
    causal_test, measure = _OUTCOME_TESTS[outcome]
    return [
        f"For {driver} in {market}, consider {project}. "
        f"{first.format(project=project, alternative=alternative)} {causal_test}",
        f"For {comparator}, consider whether a different approach would be better. "
        f"{second.format(project=project, alternative=alternative)} {causal_test}",
        f"Last year's revenue growth of {request['growth']} measures revenue change. It cannot establish "
        f"the effect on {outcome} or distinguish a price change from a volume change.",
        f"The {request['budget']} investment budget limits feasible scale. Compare staging {project} "
        f"with funding {alternative}, which also uses funds that cannot be spent twice.",
        f"Over {request['horizon']}, look for a sustained {measure}. "
        "Compare how soon each route could show results and how uncertainty affects the comparison.",
        f"Prioritise {driver} if addressing its constraint offers a larger likely {measure} within the horizon. "
        f"Give {comparator} priority if its constraint is more important. Use pilot results and implementation costs to revisit the choice.",
    ]


def business_evaluation_work(prompt: str) -> tuple[str, list[str]] | None:
    request = _STRATEGY_ESSAY.fullmatch(prompt)
    if request is None:
        return None
    scope = _SCOPE_FOR_OUTCOME.get(request["outcome"])
    if scope is None:
        return None
    case = _EVALUATION_CASES.get((request["market"], request["outcome"]))
    if case is None or set(case.routes) != {request["driver"], request["comparator"]}:
        steps = _strategy_comparison(request)
        return (scope, steps) if steps is not None else None
    return scope, [
        case.routes[request["driver"]],
        case.routes[request["comparator"]],
        case.limitation,
        case.evidence.format_map(request.groupdict()),
        case.timing.format_map(request.groupdict()),
        case.judgement,
    ]


_ANALYSES = {
    FISCAL_POLICY_PROMPT: (
        AQA_BUSINESS_FISCAL_SCOPE,
        [
            "If higher public healthcare spending funds purchases of these products, "
            "hospitals can order more from the supplier.",
            "If the supplier fulfils the additional orders at the same positive selling price, "
            "the higher number of units sold increases its sales revenue.",
            "If the employer tax rate rises while the taxable wage bill stays the same, "
            "the supplier pays more tax on employment and its labour costs increase.",
            "If procurement contracts hold prices fixed and volumes and other costs stay the same, "
            "the extra labour cost lowers profit and the profit margin.",
        ],
    ),
    INNOVATION_HR_PROMPT: (
        AQA_BUSINESS_INNOVATION_HR_SCOPE,
        [
            "If the proposed innovation needs expertise the workforce lacks, HR can identify "
            "the missing skills and specify them in recruitment criteria.",
            "Hiring people who already have those skills can help the business introduce and "
            "test new processes, though it increases recruitment and staffing costs.",
            "Where staff can develop the skills internally, HR can organise practice and "
            "training in the new systems.",
            "Training can help employees switch to the new working methods, but it can take "
            "them away from routine work while they learn.",
        ],
    ),
}


def business_analysis_work(item: dict[str, Any]) -> tuple[str, list[str]] | None:
    if (item.get("kind"), item.get("marks"), item.get("command_word")) == (
        "essay",
        25,
        "Evaluate",
    ):
        return business_evaluation_work(str(item.get("prompt", "")))
    if (item.get("kind"), item.get("marks"), item.get("command_word")) != (
        "analysis",
        9,
        "Analyse",
    ):
        return None
    work = _ANALYSES.get(str(item.get("prompt", "")))
    return (work[0], list(work[1])) if work else None
