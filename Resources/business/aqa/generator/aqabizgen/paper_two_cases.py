# Business 2 case facts, questions and indicative credit for nine-mark analysis.

from dataclasses import dataclass

from Backend.Core.business_scheme_content import (
    BUSINESS_CASE_SOURCE_REVISION,
    BUSINESS_PAPER_TWO_APPLIED_REVISIONS,
    BUSINESS_PAPER_TWO_BOUND_CASE_REVISIONS,
    BUSINESS_PAPER_TWO_VOLUME,
    uses_written_business_credit,
)
from Backend.Core.credit_policy import alternative_permission
from Backend.Core.exam_blueprints import GeneratedQuestion, MarkSchemePoint
from Backend.Core.mark_scheme_enrichment import marking_boundaries
from Backend.Core.subjects.business_case_explanations import (
    business_case_explanation_prompt,
)

# Award application for drawing an inference from the case, not copying the extract.
_CASE_APPLICATIONS = {
    "01.3": "The refund targets customers most at risk of leaving after delays, but may be worth little to buyers who needed an order by a deadline.",
    "01.4": "If both invoices are dated on delivery, the firm must finance a 16-day gap even when approved customers pay on time.",
    "02.3": "An incorrect specification caught at entry avoids two demands on staff time, amending a confirmed order and making a second call.",
    "02.4": "Sales in the six-week window mix genuine new demand with purchases brought forward, so managers need to track full-price repeat orders.",
    "03.1": "An order placed just after the weekly cut-off could be processed later that day instead of waiting almost a week.",
    "03.2": "An extra authorised employee on a busy shift could release orders that would otherwise miss that shift's dispatch.",
    "03.3": "With only partial backup capacity, managers would need to prioritise which customers to protect during another interruption.",
}

# Credit statements are authored separately from the public explanation routes.
CASE_EXPLANATIONS = {"01.2", "02.2"}
_EXPLANATION_CREDIT = {
    "aqa-business-case-engagement-v1": (
        "business-6",
        2,
        (
            "Engagement reflects how involved employees feel in their work.",
            "Staff who feel more involved may be more willing to attend their shifts.",
            "Absence has recently risen at the busiest site in Extract 2.",
            "Better engagement could reduce that absence where disengagement is contributing to it.",
        ),
    ),
    "aqa-business-case-transport-v1": (
        "business-4",
        2,
        (
            "Transport costs can be operating expenses when moving inputs or deliveries.",
            "Higher expenses reduce operating profit if revenue and other costs are unchanged.",
            "The suppliers in Extract 2 warn of volatility in transport costs, so the firm faces a risk of an increase.",
            "If the firm absorbs an increase passed on by suppliers, transporting the same quantity costs more and reduces its operating profit.",
        ),
    ),
    "aqa-business-case-partnership-v1": (
        "business-9",
        3,
        (
            "A partnership lets firms share access to resources or markets.",
            "Reaching additional customers can increase sales.",
            "Splitting control requires agreement between partners and can slow decisions if their aims differ.",
            "The larger rival could help the firm enter the new regional markets described in Extract 3.",
            "Those regions could bring orders that the firm would not secure through its existing markets.",
            "Shared investment decisions in Extract 3 could delay a planned investment if the partner disagrees about committing funds.",
        ),
    ),
}


def _explanation_credit(
    scope: str, *, revision: str
) -> tuple[str, str, list[MarkSchemePoint]]:
    topic, extract, credit = _EXPLANATION_CREDIT[scope]
    reference = f"Extract {extract}"
    applied_credit = revision in BUSINESS_PAPER_TWO_APPLIED_REVISIONS
    if applied_credit and scope == "aqa-business-case-transport-v1":
        credit = (
            *credit[:2],
            "If the suppliers in Extract 2 pass on a freight surcharge, the firm pays more per delivery even at unchanged order volumes.",
            "Without a matching price rise, each delivery leaves less revenue to cover other expenses, cutting operating profit.",
        )
    if applied_credit and scope == "aqa-business-case-engagement-v1":
        credit = (
            *credit[:2],
            "An extra absence at the busiest site in Extract 2 puts pressure on colleagues covering peak demand.",
            "If involvement encourages regular attendance there, fewer shifts need emergency cover.",
        )
    half = len(credit) // 2
    objectives = ["AO1"] * half + ["AO2"] * half
    if (
        revision == BUSINESS_PAPER_TWO_VOLUME
        and scope == "aqa-business-case-partnership-v1"
    ):
        # Keep the three marks for each side together in the printed scheme.
        objectives = ["AO1", "AO1", "AO2", "AO1", "AO2", "AO2"]
        credit = (
            "A partnership can give a firm access to its partner's customer base.",
            "Reaching additional customers can increase sales.",
            "The larger rival in Extract 3 could introduce the firm to buyers in new regional markets.",
            "Shared control limits each firm's freedom to make decisions alone.",
            "Disagreement over joint investment in Extract 3 could delay entry into a new region.",
            "That delay could give competitors time to win orders from buyers in that region.",
        )
    points = [
        MarkSchemePoint(text=text, marks=1, assessment_objective=objective)
        for text, objective in zip(credit, objectives, strict=True)
    ]
    return topic, reference, points


def verified_explanation_credit(
    question: GeneratedQuestion, scope: str, business: str, *, revision: str
) -> list[str] | None:
    """Compare the fixed rubric with the scope derived from the printed extract."""
    context = question.authoring_context
    if (
        scope not in _EXPLANATION_CREDIT
        or revision not in BUSINESS_PAPER_TWO_BOUND_CASE_REVISIONS
        or revision != context.get(BUSINESS_CASE_SOURCE_REVISION)
    ):
        return None
    topic, reference, points = _explanation_credit(scope, revision=revision)
    half = len(points) // 2
    expected = [point.text for point in points]
    permissions = alternative_permission("equivalent-assessed-route")
    boundaries, guidance = marking_boundaries(
        question, written_business=uses_written_business_credit(question)
    )
    rules = {**permissions, **boundaries}

    if (
        question.number != ("02.2" if reference == "Extract 3" else "01.2")
        or question.topic_id != topic
        or question.source_references != [reference]
        or question.prompt != business_case_explanation_prompt(scope, business)
        or question.marks != len(points)
        or question.assessment_objectives != {"AO1": half, "AO2": half}
        or question.structured_mark_scheme != points
        or question.mark_scheme
        != [*expected, *permissions["valid_alternatives"], *guidance]
        or any(context.get(key) != value for key, value in rules.items())
        or context.get("observable_mark_points") != expected
    ):
        return None
    return expected


def apply_case_explanation(
    question: GeneratedQuestion, business: str, *, revision: str
) -> GeneratedQuestion:
    if question.number == "02.2":
        scope = "aqa-business-case-partnership-v1"
    elif question.topic_id == "business-6":
        scope = "aqa-business-case-engagement-v1"
    else:
        scope = "aqa-business-case-transport-v1"
    topic, reference, points = _explanation_credit(scope, revision=revision)
    return question.model_copy(
        update={
            "topic_id": topic,
            "source_references": [reference],
            "prompt": business_case_explanation_prompt(scope, business),
            "mark_scheme": [point.text for point in points],
            "structured_mark_scheme": points,
            "authoring_context": {
                **question.authoring_context,
                "item_specific_mark_scheme": True,
                "preserve_prompt": True,
                "preserve_mark_scheme": True,
            },
        }
    )


@dataclass(frozen=True)
class CaseAnalysis:
    extract: int
    topic_id: str
    decision: str
    outcome: str
    facts: str
    knowledge: str
    analysis: str
    limitation: str

    def apply(
        self,
        question: GeneratedQuestion,
        business: str,
        *,
        applied_credit: bool = False,
    ) -> GeneratedQuestion:
        reference = f"Extract {self.extract}"
        return question.model_copy(
            update={
                "topic_id": self.topic_id,
                "source_references": [reference],
                "prompt": (
                    f"Using {reference}, analyse how the {self.decision} could affect "
                    f"{self.outcome} at {business}."
                ),
                "mark_scheme": [
                    f"AO1: {self.knowledge}",
                    f"AO2 ({reference}, {self.decision}): {_CASE_APPLICATIONS[question.number] if applied_credit else self.facts}",
                    f"AO3: {self.analysis}",
                    f"AO3, alternative or limitation: {self.limitation}",
                ],
                "authoring_context": {
                    **question.authoring_context,
                    "item_specific_mark_scheme": True,
                    "preserve_prompt": True,
                    "preserve_mark_scheme": True,
                    "required_prompt_terms": [reference, self.decision, self.outcome],
                },
            }
        )


# Retained for exact replay of assessment packages through revision 7.
REGIONAL_DISTRIBUTION = CaseAnalysis(
    extract=3,
    topic_id="business-9",
    decision="distribution partnership",
    outcome="the rate of revenue growth",
    facts=(
        "Under the proposed distribution partnership, the larger rival would "
        "make room for the company's products in established sales channels. "
        "It would take a share of the revenue from every sale through those channels."
    ),
    knowledge="A strategic partnership can give a business access to another firm's resources.",
    analysis=(
        "Access to existing channels can reach new customers before an organic "
        "expansion could build its own network. If those channels generate "
        "additional sales, revenue could rise sooner, increasing the rate of revenue growth."
    ),
    limitation=(
        "If the partner promotes its own products first, access may yield few "
        "sales. The revenue share also reduces funds available for later expansion."
    ),
)


CASE_ANALYSES = {
    "01.3": CaseAnalysis(
        extract=1,
        topic_id="business-3",
        decision="service guarantee",
        outcome="customer retention",
        facts=(
            "The proposed service guarantee would offer a refund if an order "
            "misses its agreed date. In a recent customer survey, late orders "
            "were the most common reason given for switching to a rival."
        ),
        knowledge="Customer retention means continuing to sell to existing customers.",
        analysis=(
            "A refund reduces the risk of ordering again after a poor experience. "
            "If customers trust the promise, more may reorder rather than switch, "
            "improving customer retention."
        ),
        limitation=(
            "The guarantee alone does not make orders arrive on time. If delays "
            "continue, customers may switch despite receiving refunds."
        ),
    ),
    "02.3": CaseAnalysis(
        extract=2,
        topic_id="business-4",
        decision="automatic quality checks",
        outcome="operating costs",
        facts=(
            "The proposed automatic quality checks would compare each order "
            "with the customer's specification before confirmation. If staff find "
            "an error in a confirmed order, they must correct the record and contact the customer again."
        ),
        knowledge="Quality control detects errors before they create additional costs.",
        analysis=(
            "Catching mismatches before confirmation reduces rework and repeat calls. "
            "That can reduce operating costs by cutting overtime and administration."
        ),
        limitation=(
            "Software subscriptions and staff time investigating false alerts add "
            "costs. The net saving depends on how many costly errors are prevented."
        ),
    ),
    "03.1": CaseAnalysis(
        extract=3,
        topic_id="business-9",
        decision="distribution partnership",
        outcome="the rate of revenue growth",
        facts=(
            "Under the proposed distribution partnership, an online platform would "
            "process orders twice daily instead of weekly. The platform would "
            "charge a fixed annual fee and could limit orders at peak times."
        ),
        knowledge="Revenue growth measures the percentage change in sales revenue over a period.",
        analysis=(
            "Twice-daily processing could shorten waits, so fewer customers cancel. "
            "Completing more sales at the same price would increase revenue this year "
            "relative to last year and raise the rate of revenue growth."
        ),
        limitation=(
            "If the platform limits peak orders, customers may still cancel. "
            "The annual fee affects profit directly, not sales revenue."
        ),
    ),
    "03.2": CaseAnalysis(
        extract=2,
        topic_id="business-6",
        decision="training programme",
        outcome="the ability to meet delivery deadlines",
        facts=(
            "The training programme would qualify more staff to carry out the final "
            "order checks. Completed orders or bookings must be approved before "
            "staff can confirm them. At the busiest site, only a small group can "
            "approve them, so some wait until the next shift."
        ),
        knowledge="Training can improve workforce flexibility by increasing the tasks staff can perform.",
        analysis=(
            "More qualified staff can clear the queue for final checks when shifts "
            "are busy. Earlier confirmation leaves more time to fulfil orders and improves "
            "the ability to meet delivery deadlines."
        ),
        limitation=(
            "Training takes staff away from their regular work at first. Even with "
            "more qualified staff, deadlines will not improve if suppliers cannot provide what was promised."
        ),
    ),
}


@dataclass(frozen=True)
class CaseEvaluation:
    extract: int
    topic_id: str
    decision: str
    objective: str
    facts: str
    knowledge: str
    benefit: str
    drawback: str
    judgement: str
    judgement_check: str = ""

    def apply(
        self,
        question: GeneratedQuestion,
        business: str,
        *,
        applied_credit: bool = False,
    ) -> GeneratedQuestion:
        reference = f"Extract {self.extract}"
        return question.model_copy(
            update={
                "topic_id": self.topic_id,
                "source_references": [reference],
                "prompt": (
                    f"Using {reference}, evaluate whether the {self.decision} "
                    f"would {self.objective} at {business}."
                ),
                "mark_scheme": [
                    f"AO1: {self.knowledge}",
                    f"AO2 ({reference}, {self.decision}): {_CASE_APPLICATIONS[question.number] if applied_credit else self.facts}",
                    f"AO3: {self.benefit}",
                    f"AO3, counterargument: {self.drawback}",
                    f"AO4, judgement: {self.judgement}",
                ],
                "authoring_context": {
                    **question.authoring_context,
                    "item_specific_mark_scheme": True,
                    "preserve_prompt": True,
                    "required_prompt_terms": [reference, self.decision, self.objective],
                },
            }
        )


CASE_EVALUATIONS = {
    "01.4": CaseEvaluation(
        extract=2,
        topic_id="business-5",
        decision="30-day trade credit",
        judgement_check=(
            "Would larger orders cover the cost of waiting for payment? "
            "Look for a reason why the decision might change if customers pay late."
        ),
        objective="improve financial performance",
        facts=(
            "The finance team proposes 30-day trade credit for approved business "
            "customers. Its main suppliers expect payment within 14 days. The "
            "team had to chase some invoices during a previous limited trial."
        ),
        knowledge="Trade credit delays cash receipt; it does not delay recognition of a sale.",
        benefit=(
            "Giving customers time to collect their own receipts may let them place "
            "larger orders. Extra contribution can increase profit if those customers "
            "pay and the business has capacity to fulfil their orders."
        ),
        drawback=(
            "The 14-day supplier terms mean cash can go out before customers pay, "
            "creating a cash shortfall even if recorded profit rises. Chasing "
            "overdue invoices also costs time and bad debts can erase the profit."
        ),
        judgement=(
            "Offer credit selectively if checks, limits and a cash buffer can cover "
            "the gap. If customers already order the same amounts upfront or pay late, "
            "requiring payment on confirmation is more likely to protect the business."
        ),
    ),
    "02.4": CaseEvaluation(
        extract=1,
        topic_id="business-3",
        decision="introductory discount",
        judgement_check=(
            "Does the answer distinguish orders brought forward from repeat purchases "
            "at full price? What evidence would justify extending the offer?"
        ),
        objective="improve long-term performance",
        facts=(
            "Managers propose an introductory discount on first orders for six weeks. "
            "Existing customers would continue to pay the standard price. "
            "Managers do not yet know how many new buyers would return at that price."
        ),
        knowledge=(
            "If variable costs per sale are unchanged, a discount can increase total "
            "contribution only if additional sales outweigh the lower contribution per sale."
        ),
        benefit=(
            "A discount could reduce the risk of a first purchase and attract buyers "
            "who would otherwise choose the cheaper entrants. A good experience "
            "could then persuade some of them to return at the standard price."
        ),
        drawback=(
            "Existing customers may resent missing out, and first-time buyers who would "
            "have paid full price now yield lower contribution. Sales during the trial "
            "do not show that customers will keep buying at the ordinary price."
        ),
        judgement=(
            "A limited trial is worth continuing if repeat purchases bring enough "
            "additional contribution to cover the discount and protect existing "
            "relationships. If purchases concentrate in the discount window, end it."
        ),
    ),
    "03.3": CaseEvaluation(
        extract=3,
        topic_id="business-4",
        decision="addition of a second supplier",
        judgement_check=(
            "Would the orders protected during a disruption outweigh the higher price "
            "and any lost volume discount? How much demand could the backup supplier meet?"
        ),
        objective="improve operational resilience enough to justify the extra cost",
        facts=(
            "Managers are considering the addition of a second supplier for a critical "
            "input. The current supplier gives a volume discount, but two recent interruptions "
            "affected customers. The second supplier charges more and can cover only part of demand."
        ),
        knowledge="An alternative source can reduce exposure to interruption at one supplier.",
        benefit=(
            "The second supplier can keep orders or bookings running during an interruption. "
            "Fulfilling some orders may avoid cancellations and preserve customer trust."
        ),
        drawback=(
            "Splitting purchases could lose the volume discount as well as raising the "
            "unit price. If both suppliers rely on the same transport or inputs, a shared "
            "disruption can still stop supply, while the extra cost is paid throughout the year."
        ),
        judgement=(
            "Use the second source if its spare capacity is reliable and the expected "
            "losses the second supplier can avoid exceed the premium, including any lost "
            "volume discount. Otherwise, a contingency agreement with the existing "
            "supplier may protect continuity at a lower cost."
        ),
    ),
}

# Keep the seeded company and numerical draws; put each company in a market
# compatible with its case rather than assigning a random sector to its name.
CASE_MARKETS = {
    "Aster Cycles": "cargo bicycle",
    "Beacon Foods": "plant-based food",
    "Cobalt Learning": "specialist training",
    "Driftwood Furniture": "repairable furniture",
    "Elm Health": "home care equipment",
    "Fjord Outdoor": "accessible tourism",
    "Grove Mobility": "accessible transport",
    "Harbour Analytics": "business analytics software",
}

# Each unit can be sold for £26 to £165 and delivered to order. Earlier
# papers retain CASE_MARKETS so their extracts can be reproduced.
CASE_PRODUCT_MARKETS = {
    "Aster Cycles": "cargo bike accessories",
    "Beacon Foods": "plant-based meal kit",
    "Cobalt Learning": "school science kit",
    "Driftwood Furniture": "flat-pack furniture",
    "Elm Health": "home care equipment",
    "Fjord Outdoor": "hiking equipment",
    "Grove Mobility": "walking aid",
    "Harbour Analytics": "energy monitor",
}
