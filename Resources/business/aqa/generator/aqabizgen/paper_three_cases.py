"""Indicative credit for the six decisions in the synoptic source booklet."""

from dataclasses import replace

from aqabizgen.paper_two_cases import CaseAnalysis, CaseEvaluation

SYNOPTIC_ANALYSES = {
    "01": CaseAnalysis(
        1,
        "business-3",
        "entry of lower-priced rivals",
        "customer retention",
        "Customers value reliability and transparent prices. Two new entrants offer lower prices, and the forecast relies on a small market research sample.",
        "Competitive pricing can influence switching, while a distinct service proposition can support customer loyalty.",
        "Price-sensitive buyers may try the new entrants, reducing repeat orders and retention. If existing buyers value reliability more than a saving, dependable service and clear pricing can give them reasons to stay.",
        "The small sample may overrepresent buyers who value reliability. Monitor repeat orders by segment before deciding how much custom is likely to be lost.",
    ),
    "02": CaseAnalysis(
        2,
        "business-6",
        "training required by the process redesign",
        "productivity",
        "Absence and turnover have risen at the busiest site. The proposed redesign needs six weeks of training, and employee representatives are concerned about workload and timing.",
        "Labour productivity measures output per unit of labour input. Training can reduce errors by improving how consistently staff perform tasks.",
        "Staff who understand the redesigned process can make fewer mistakes and waste less material, raising usable output per hour. This gain matters when rising absence leaves fewer staff available.",
        "Training initially takes staff away from operations. If managers cannot provide cover, extra workload may increase absence and curtail the productivity gain.",
    ),
}

SYNOPTIC_EVALUATIONS = {
    "03": CaseEvaluation(
        3,
        "business-9",
        "partnership with a larger rival",
        "be a better route to growth than organic expansion",
        "The partner can open new regional markets but would share control of investment. Organic growth would be slower and funded from retained profit.",
        "A strategic partnership can share resources and distribution. Organic expansion relies on capabilities developed within the business.",
        "The partner's existing market access could bring orders sooner. Earlier sales can spread fixed costs over more units if additional demand is sufficient.",
        "Joint approval of investments can slow or block decisions on market entry. Organic expansion is likely to take longer, yet management retains control and avoids depending on the rival's future prices.",
        "Prefer the partnership if its demand forecast is credible and the venture agreement protects crucial pricing and investment decisions. Prefer organic expansion if margins depend on retaining that control.",
    ),
    "04": CaseEvaluation(
        4,
        "business-3",
        "rival's cheaper digital service",
        "justify reducing prices",
        "A rival has launched a cheaper digital service. Regulation could raise costs, and the available evidence covers one quarter.",
        "The effect of a price cut depends on demand response and contribution per sale. Differentiation can make customers less sensitive to price.",
        "A price cut could reduce switching and protect demand while customers are still forming preferences for the rival service. Additional sales would have to offset the lower contribution per sale.",
        "A possible regulatory cost increase reduces room to cut prices. Interest in repairability offers a way to differentiate, while a single quarter provides weak evidence that the shift in demand will last.",
        "Credit a reasoned judgement for or against cutting prices. A cut is justified if retained sales outweigh lost margin. Holding prices is justified if buyers value repairability or compliance costs rise.",
    ),
    "05": CaseEvaluation(
        5,
        "business-1",
        "prioritisation of investor returns",
        "be the best guide to long-term strategy",
        "Investors want a return within a stated period. Staff favour training and predictable hours, residents want fewer emissions, and the finance director prioritises liquidity.",
        "Stakeholder objectives can conflict. A short payback can reduce financial exposure but excludes later benefits if it is the only decision rule.",
        "Prioritising a return can retain investors' support and discipline spending. Screening proposals for cash needs can protect liquidity and keep viable investments affordable.",
        "An investor deadline can rule out training whose savings arrive later, leaving staff less able to resolve customer problems. Cutting emissions spending to meet that deadline risks local opposition and delays to expansion.",
        "Credit either supported judgement. Prioritise timely returns if losing investor support threatens liquidity. Favour training and emissions cuts if later savings and fewer delays outweigh the funding risk.",
    ),
    "06": CaseEvaluation(
        6,
        "business-1",
        "central sales forecast",
        "justify committing to extra capacity now",
        "The central scenario forecasts growth, the downside predicts falling sales, and the upside would constrain capacity. Forecasts omit a major supply interruption and an unexpected competitor acquisition.",
        "Scenario analysis compares plausible outcomes without assigning certainty. Committing to capacity has an opportunity cost and can be hard to reverse.",
        "Investing now can prevent a bottleneck if the upside materialises. Providing for peak demand can preserve otherwise lost orders and give the business time to prepare capacity before it becomes scarce.",
        "If the downside materialises, unused capacity raises fixed costs per unit and commits cash that could address a supply shock. The central sales forecast alone neither proves a bottleneck nor shows that additional capacity would pay for itself.",
        "Award full credit for either conclusion supported by a comparison of the scenarios. A long lead time may justify investing now if the business can absorb downside costs. Otherwise, staging investment until orders approach capacity can limit losses.",
    ),
}

SYNOPTIC_QUESTIONS: dict[str, CaseAnalysis | CaseEvaluation] = {
    **SYNOPTIC_ANALYSES,
    **SYNOPTIC_EVALUATIONS,
}

# Only the latest revision uses these sources and marking points.
RESEARCH_QUESTIONS = {
    **SYNOPTIC_QUESTIONS,
    "01": CaseAnalysis(
        extract=1,
        topic_id="business-3",
        decision="choice of survey respondents",
        outcome="advertising effectiveness",
        facts=(
            "The survey records what matters to repeat buyers. The campaign "
            "aims to persuade people who have yet to place an order."
        ),
        knowledge=(
            "A sample that excludes part of the target market can give a biased "
            "estimate of what influences a purchase."
        ),
        analysis=(
            "Repeat buyers have experienced the delivery service. A first-time "
            "buyer may be more concerned about product quality. If the adverts "
            "stress delivery and leave that concern unanswered, fewer enquiries "
            "may turn into first orders."
        ),
        limitation=(
            "New buyers may also need goods by a deadline. Evidence of reliable "
            "delivery could then reduce the risk of trying an unfamiliar supplier "
            "and increase first orders."
        ),
    ),
    "04": CaseEvaluation(
        extract=4,
        topic_id="business-3",
        decision="rival's cheaper online offer",
        objective="justify reducing prices",
        facts=(
            "Both prices include delivery, so customers can obtain a comparable "
            "product for less even after delivery charges."
        ),
        knowledge=(
            "The effect of a price cut on total contribution depends on the "
            "response of sales volume and the contribution per unit."
        ),
        benefit=(
            "A narrower price gap could keep customers from switching online. "
            "If enough sales are retained, their contribution can outweigh "
            "the margin lost on orders that would have been placed anyway."
        ),
        drawback=(
            "Compliance costs could rise, leaving less room for a cut. Reducing "
            "packaging waste could appeal to buyers without cutting the price "
            "on every sale."
        ),
        judgement=(
            "Credit a reasoned judgement for or against cutting prices. Cut if the "
            "contribution from retained sales outweighs the margin lost on other "
            "orders. Hold prices if one quarter gives little evidence of switching "
            "or buyers value less packaging."
        ),
    ),
}

FORECAST_QUESTIONS = {
    **RESEARCH_QUESTIONS,
    "05": replace(
        SYNOPTIC_EVALUATIONS["05"],
        knowledge=(
            "A dividend distributes profit to shareholders. Payback measures the time "
            "a project's net cash inflows take to recover its initial outlay."
        ),
        facts=(
            "Investors want higher dividends. The managing director favours a short "
            "payback, but the finance director needs cash to pay suppliers."
        ),
        benefit=(
            "Meeting the dividend deadline could keep investors willing to finance "
            "expansion. A project that generates cash early could make those payments "
            "affordable without delaying payments to suppliers."
        ),
    ),
    "06": replace(
        SYNOPTIC_EVALUATIONS["06"],
        facts=(
            "Spare capacity may absorb the central forecast rise in units sold by "
            "the final year. Only the upside case explicitly predicts a bottleneck."
        ),
        judgement=(
            "Credit either conclusion supported by a comparison of the scenarios. "
            "Apply the level descriptors to the whole response. A long installation "
            "time may justify investing now if the firm can absorb downside costs. "
            "Otherwise, staging investment until orders approach capacity limits exposure."
        ),
    ),
}
