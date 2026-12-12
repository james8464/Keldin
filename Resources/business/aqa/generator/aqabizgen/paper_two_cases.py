# Business 2 case facts, questions and indicative credit for nine-mark analysis.

from dataclasses import dataclass

from Backend.Core.exam_blueprints import GeneratedQuestion, MarkSchemePoint
from Backend.Core.subjects.business_case_explanations import (
    business_case_explanation_prompt,
)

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


def apply_case_explanation(
    question: GeneratedQuestion, business: str
) -> GeneratedQuestion:
    if question.number == "02.2":
        scope = "aqa-business-case-partnership-v1"
    elif question.topic_id == "business-6":
        scope = "aqa-business-case-engagement-v1"
    else:
        scope = "aqa-business-case-transport-v1"
    topic, extract, credit = _EXPLANATION_CREDIT[scope]
    reference = f"Extract {extract}"
    knowledge = question.assessment_objectives["AO1"]
    return question.model_copy(
        update={
            "topic_id": topic,
            "source_references": [reference],
            "prompt": business_case_explanation_prompt(scope, business),
            "mark_scheme": list(credit),
            "structured_mark_scheme": [
                MarkSchemePoint(
                    text=text,
                    marks=1,
                    assessment_objective="AO1" if index < knowledge else "AO2",
                )
                for index, text in enumerate(credit)
            ],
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

    def apply(self, question: GeneratedQuestion, business: str) -> GeneratedQuestion:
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
                    f"AO2 ({reference}, {self.decision}): {self.facts}",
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

    def apply(self, question: GeneratedQuestion, business: str) -> GeneratedQuestion:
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
                    f"AO2 ({reference}, {self.decision}): {self.facts}",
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
