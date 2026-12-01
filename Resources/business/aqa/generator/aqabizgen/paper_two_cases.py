# Business 2 case facts, questions and indicative credit for nine-mark analysis.

from dataclasses import dataclass

from Backend.Core.exam_blueprints import GeneratedQuestion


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
