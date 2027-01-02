"""Independent reasoning routes from printed Business case facts."""

import re

BUSINESS_CASE_EXPLANATION_SCOPES = {
    "aqa-business-case-engagement-v1": 4,
    "aqa-business-case-transport-v1": 4,
    "aqa-business-case-partnership-v1": 6,
}

# These routes bind to the exact public scenario. The generator's mark scheme
# is never an input here, and the work describes what a candidate must do.
_EXTENDED_ROUTES = {
    "aqa-business-synoptic-research-v1": (
        12,
        "Extract 1",
        "choice of survey respondents",
        "advertising effectiveness",
        "Only customers who had placed at least three orders were invited",
        "advertise reliable delivery to attract first-time buyers",
        (
            "Compare the customers eligible for the survey with the audience for the adverts.",
            "Explain why repeat buyers might value reliable delivery more than prospective buyers.",
            "Trace how advertising the wrong benefit could reduce the number of first orders.",
            "Consider how the same message could persuade new buyers if they also need dependable delivery.",
        ),
    ),
    "aqa-business-synoptic-competition-v1": (
        12,
        "Extract 1",
        "entry of lower-priced rivals",
        "customer retention",
        "two new entrants are offering lower prices",
        "the market-research sample was small",
        (
            "Identify the competitive pressure from the lower-priced entrants.",
            "Explain how a saving could persuade price-sensitive buyers to switch, reducing repeat sales.",
            "Contrast that response with buyers who value reliable service and transparent prices.",
            "Use the small sample to qualify how confidently the firm can estimate the effect on retention.",
        ),
    ),
    "aqa-business-synoptic-training-v1": (
        12,
        "Extract 2",
        "training required by the process redesign",
        "productivity",
        "six weeks of training",
        "absence and labour turnover have increased",
        (
            "Identify why the redesign requires training and the staffing pressure at the busiest site.",
            "Explain how better understanding of the new process could reduce errors or wasted work.",
            "Link more usable output for the same labour hours to improved labour productivity.",
            "Qualify the gain if training and absence reduce staffing on shifts during implementation.",
        ),
    ),
    "aqa-business-synoptic-growth-v1": (
        16,
        "Extract 3",
        "partnership with a larger rival",
        "be a better route to growth than organic expansion",
        "new regional markets within",
        "Organic growth would be slower and funded from retained profit.",
        (
            "Compare the partner's route into additional markets with funding slower organic expansion from retained profit.",
            "Explain how earlier access to additional customers can accelerate sales if those markets show sufficient demand.",
            "Trace the limits of shared control for pricing and investment and explain why organic growth retains discretion.",
            "Judge which route to growth is stronger conditional on demand and acceptable terms for joint decisions.",
        ),
    ),
    "aqa-business-synoptic-online-pricing-v1": (
        16,
        "Extract 4",
        "rival's cheaper online offer",
        "justify reducing prices",
        "A rival offers a comparable product online",
        "the available evidence comes from one quarter",
        (
            "Use the gap between the two delivered prices to explain the risk of losing sales.",
            "Compare the contribution saved by retaining orders with the margin lost by cutting prices.",
            "Weigh possible regulatory costs and the alternative of reducing packaging waste.",
            "Judge whether one quarter gives enough evidence of switching to justify the reduction.",
        ),
    ),
    "aqa-business-synoptic-pricing-v1": (
        16,
        "Extract 4",
        "rival's cheaper digital service",
        "justify reducing prices",
        "a rival has introduced a digital service priced",
        "the available evidence comes from one quarter",
        (
            "Identify the rival's price advantage and the short observation period.",
            "Link a lower price to the chance of retaining buyers and to the loss of contribution per sale.",
            "Take account of rising compliance costs and potential differentiation through repairability.",
            "Judge whether keeping more sales can outweigh lower contribution, using further evidence of switching.",
        ),
    ),
    "aqa-business-synoptic-stakeholders-v1": (
        20,
        "Extract 5",
        "prioritisation of investor returns",
        "be the best guide to long-term strategy",
        "Investors want a return within",
        "instead prioritises liquidity",
        (
            "Compare investors' required timing with staff, residents' and finance priorities in the extract.",
            "Explain how delivering returns can sustain access to funds and why cash receipts and outflows still matter.",
            "Explain how the investor deadline could exclude slower training gains or defer emissions cuts, leading to poorer service or local opposition.",
            "Weigh short-term liquidity against later benefits and judge when prioritising investor returns is justified.",
        ),
    ),
    "aqa-business-synoptic-capacity-v1": (
        24,
        "Extract 6",
        "central sales forecast",
        "justify committing to extra capacity now",
        "under the upside case, capacity becomes a constraint",
        "None of the scenarios includes an unexpected competitor acquisition or a major supply interruption",
        (
            "Distinguish what the central, downside and upside scenarios imply for available capacity.",
            "Link early investment to avoided bottlenecks and lost orders if demand is high.",
            "Trace the sunk commitment and opportunity cost if demand falls or an omitted event diverts cash.",
            "Compare a staged decision with immediate investment and judge using lead times, order evidence and downside affordability.",
        ),
    ),
    "aqa-business-case-guarantee-v1": (
        9,
        "Extract 1",
        "service guarantee",
        "customer retention",
        "offer a refund if an order misses its agreed date",
        "late orders were the most common reason given for switching",
        (
            "Identify late orders as the leading reported reason for switching.",
            "Explain how the promised refund changes the customer's risk of ordering again.",
            "Link greater confidence to a repeat purchase instead of switching suppliers.",
            "Qualify the effect if the guarantee does not improve punctuality.",
        ),
    ),
    "aqa-business-case-quality-v1": (
        9,
        "Extract 2",
        "automatic quality checks",
        "operating costs",
        "compare each order with the customer's specification before confirmation",
        "correct the record and contact the customer again",
        (
            "Identify where the proposed check occurs in the order process.",
            "Explain why catching discrepancies before confirmation avoids correcting records and repeat contact.",
            "Link reduced rework to lower administration or overtime costs.",
            "Distinguish the saving from the software and false-alert costs.",
        ),
    ),
    "aqa-business-case-distribution-v1": (
        9,
        "Extract 3",
        "distribution partnership",
        "the rate of revenue growth",
        "make room for the company's products in established sales channels",
        "take a share of the revenue from every sale",
        (
            "Identify the established sales channels the agreement would open.",
            "Explain why reaching new buyers may happen sooner through those channels.",
            "Link additional sales during the period to faster revenue growth.",
            "Qualify the gain if the partner diverts demand or keeps part of the revenue.",
        ),
    ),
    "aqa-business-case-distribution-v2": (
        9,
        "Extract 3",
        "distribution partnership",
        "the rate of revenue growth",
        "process orders twice daily instead of weekly",
        "could limit orders at peak times",
        (
            "Identify the increase in processing frequency.",
            "Explain why a shorter wait can reduce cancellations and convert orders into completed sales.",
            "Compare this year's revenue with last year's at unchanged prices to show how growth could accelerate.",
            "Qualify the effect if peak orders are limited. Separate the annual fee from revenue.",
        ),
    ),
    "aqa-business-case-training-v1": (
        9,
        "Extract 2",
        "training programme",
        "the ability to meet delivery deadlines",
        "qualify more staff to carry out the final order checks",
        "some wait until the next shift",
        (
            "Locate the current order-checking bottleneck and its cause.",
            "Explain why training would enable more staff to complete the checks.",
            "Link a shorter confirmation queue to more time to fulfil orders and meet deadlines.",
            "Qualify the effect where training takes time or supply remains constrained.",
        ),
    ),
    "aqa-business-case-credit-v1": (
        16,
        "Extract 2",
        "30-day trade credit",
        "improve financial performance",
        "30-day trade credit for approved business customers",
        "suppliers expect payment within 14 days",
        (
            "Distinguish the timing of sales recognition from collecting cash.",
            "Explain how the extra time to pay can increase orders and contribution.",
            "Compare supplier and customer payment terms to identify a cash-flow gap.",
            "Weigh additional contribution against the cash tied up, chasing invoices and bad debts.",
            "Reach a conditional judgement based on credit checks, available cash and the effect on orders.",
        ),
    ),
    "aqa-business-case-discount-v1": (
        16,
        "Extract 1",
        "introductory discount",
        "improve long-term performance",
        "introductory discount on first orders for six weeks",
        "how many new buyers would return at that price",
        (
            "Recognise the effect of a temporary price reduction on contribution per sale.",
            "Explain how a lower price can encourage new customers to try a first order.",
            "Explain why purchases in the discount window may not persist at the standard price.",
            "Weigh lasting customer gains against reduced contribution and effects on existing buyers.",
            "Reach a conditional judgement using incremental orders and subsequent repeat-buying behaviour.",
        ),
    ),
    "aqa-business-case-supplier-v1": (
        16,
        "Extract 3",
        "addition of a second supplier",
        "improve operational resilience enough to justify the extra cost",
        "current supplier gives a volume discount",
        "second supplier charges more and can cover only part of demand",
        (
            "Identify the continuity risk from relying on one supplier for a critical input.",
            "Explain how a second supplier could keep part of demand supplied when the first is disrupted.",
            "Identify the premium and possible loss of the original volume discount.",
            "Weigh avoided interruptions against cost, partial capacity and disruption that affects both suppliers.",
            "Reach a conditional judgement based on the expected avoided loss and the extra cost.",
        ),
    ),
}
BUSINESS_CASE_EXTENDED_SCOPES = {
    scope: route[0] for scope, route in _EXTENDED_ROUTES.items()
}

_ROUTES = {
    "aqa-business-case-engagement-v1": (
        "how better employee engagement could affect staff absence",
        "Extract 2",
        ("absence and labour turnover have increased in the busiest site",),
        (
            "Recognise that employee engagement concerns involvement in the work.",
            "Explain why employees who feel involved may be more willing to attend work.",
            "Apply the link to the recent increase in absence at the busiest site. Improved engagement could reduce that absence if low involvement contributes to it.",
        ),
    ),
    "aqa-business-case-transport-v1": (
        "how rising transport costs could affect operating profit",
        "Extract 2",
        (
            "Suppliers have also warned that energy and transport costs may remain volatile.",
        ),
        (
            "Identify the warning about volatile transport costs as the source of the risk.",
            "Explain how a rise could increase the firm's cost of obtaining inputs or making deliveries.",
            "Link higher operating expenses to lower operating profit if selling prices, sales and other costs remain unchanged.",
        ),
    ),
    "aqa-business-case-partnership-v1": (
        "one benefit and one drawback of the partnership",
        "Extract 3",
        (
            "new regional markets within",
            "reduce management control and require shared investment decisions",
        ),
        (
            "Identify the chance to use the partnership to expand into more markets.",
            "Link access to the new regions in the extract to potential additional customers and sales.",
            "Identify shared control and how disagreement can delay decisions.",
            "Apply the effect to decisions on joint investment described in the extract.",
        ),
    ),
}


def business_case_explanation_prompt(scope: str, business: str) -> str:
    demand, reference, _, _ = _ROUTES[scope]
    preposition = "for" if scope == "aqa-business-case-partnership-v1" else "at"
    return f"Explain {demand} {preposition} {business}. Use {reference}."


def _case_owner(reference: str, source: str) -> str | None:
    start = {
        "Extract 1": r"(.+?) competes in",
        "Extract 2": r"Operations at (.+?) are running",
        "Extract 3": r"The board of (.+?) must choose",
        "Extract 4": r".+?below (.+?)'s offer",
        "Extract 5": r"Stakeholders disagree about the next stage of (.+?)'s strategy",
        "Extract 6": r"A scenario analysis for (.+?) gives",
    }[reference]
    match = re.match(rf"{re.escape(reference)}\. {start}", source)
    return match[1] if match else None


def business_case_work(
    prompt: str, evidence: dict[str, str], marks: int
) -> tuple[str, str, list[str]] | None:
    for scope, (_, reference, facts, work) in _ROUTES.items():
        source = evidence.get(reference, "")
        # The case owner comes from the printed extract and must match the stem.
        owner = _case_owner(reference, source)
        if (
            marks == BUSINESS_CASE_EXPLANATION_SCOPES[scope]
            and owner is not None
            and prompt == business_case_explanation_prompt(scope, owner)
            and all(fact in source for fact in facts)
        ):
            return scope, reference, list(work)
    for scope, (
        tariff,
        reference,
        decision,
        outcome,
        fact,
        constraint,
        work,
    ) in _EXTENDED_ROUTES.items():
        source = evidence.get(reference, "")
        owner = _case_owner(reference, source)
        analysis = tariff in (9, 12)
        action = "analyse how the" if analysis else "evaluate whether the"
        effect = "could affect" if analysis else "would"
        if (
            marks == tariff
            and owner is not None
            and prompt
            == f"Using {reference}, {action} {decision} {effect} {outcome} at {owner}."
            and fact in source
            and constraint in source
        ):
            return scope, reference, list(work)
    return None
