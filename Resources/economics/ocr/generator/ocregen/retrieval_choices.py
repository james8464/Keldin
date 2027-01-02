"""Original retrieval variants that do not give away the analysis answers."""

from __future__ import annotations

import random
from itertools import groupby
from typing import NamedTuple

from Backend.Core.exam_blueprints import (
    GeneratedPaper,
    GeneratedQuestion,
    MarkSchemePoint,
    app_owns_choice_credit,
)
from Backend.Core.subjects.economics_contracts import ocr_trade_elasticity_work


class RetrievalChoice(NamedTuple):
    prompt: str
    correct: str
    distractors: tuple[str, str, str]

    def credit(self) -> MarkSchemePoint:
        return MarkSchemePoint(
            text=self.correct, marks=1, credit_type="answer", assessment_objective="AO1"
        )


# The slot keeps its original topic and one-mark retrieval objective.
_LEGACY_RETRIEVAL: dict[int, tuple[str, tuple[RetrievalChoice, RetrievalChoice]]] = {
    2: (
        "normative_positive",
        (
            RetrievalChoice(
                "Which statement makes a value judgement?",
                "The council should give bus travel priority over parking",
                (
                    "Council parking charges rose last year",
                    "A litre of fuel costs more today than yesterday",
                    "The number of bus journeys fell in May",
                ),
            ),
            RetrievalChoice(
                "Which statement can be tested against reported evidence?",
                "The number of apprenticeships rose last year",
                (
                    "The government should subsidise apprenticeships",
                    "Every employee deserves a longer holiday",
                    "Higher pay for apprentices would be fairer",
                ),
            ),
        ),
    ),
    4: (
        "income_elasticity",
        (
            RetrievalChoice(
                "A household buys less of a product as its income rises, other things being equal. How is the product classified by its response to income?",
                "An inferior good",
                ("A normal necessity", "A normal luxury", "An income-neutral good"),
            ),
            RetrievalChoice(
                "A product has an income elasticity of demand of +1.4. How is the product classified by its response to income?",
                "A normal luxury",
                ("An inferior good", "A normal necessity", "An income-neutral good"),
            ),
        ),
    ),
    6: (
        "fixed_variable_cost",
        (
            RetrievalChoice(
                "Which of a bakery’s costs is fixed this month, whatever its output?",
                "Rent for the premises, at the sum agreed in the lease",
                (
                    "Flour used in baking",
                    "Boxes used for each order",
                    "A fee charged per delivery",
                ),
            ),
            RetrievalChoice(
                "Which of a printer’s costs varies directly with the number of books printed this week?",
                "Paper used for each copy",
                (
                    "A fixed weekly insurance premium",
                    "Rent agreed for the whole year",
                    "The fixed fee for a software licence",
                ),
            ),
        ),
    ),
    8: (
        "monopolistic_competition",
        (
            RetrievalChoice(
                "Many firms sell differentiated products and new firms can enter easily. Which market structure fits these conditions?",
                "Monopolistic competition",
                ("Perfect competition", "An oligopoly", "A pure monopoly"),
            ),
            RetrievalChoice(
                "Which feature gives an individual firm under monopolistic competition some control over its selling price?",
                "Consumers see its product as distinct from rivals’ products",
                (
                    "A single firm supplies the whole market",
                    "All firms must charge the same regulated price",
                    "Consumers see every firm’s product as identical",
                ),
            ),
        ),
    ),
    11: (
        "derived_labour_demand",
        (
            RetrievalChoice(
                "Why is demand for construction workers described as derived demand?",
                "It depends on demand for the buildings and services the workers produce",
                (
                    "It is set only by the training the workers receive",
                    "It is identical to the workers’ demand for jobs",
                    "It depends solely on the number of competing employers",
                ),
            ),
            RetrievalChoice(
                "A firm hires advisers because customers buy its planning services. What does this illustrate?",
                "Demand for labour is derived from demand for its output",
                (
                    "The supply of labour creates demand for the service",
                    "Demand for labour is the same at every wage",
                    "Consumers supply labour when they buy the service",
                ),
            ),
        ),
    ),
    12: (
        "asymmetric_information",
        (
            RetrievalChoice(
                "In which sale does the seller have information that the buyer lacks before agreeing a price?",
                "The seller knows a laptop has a hidden fault that the buyer cannot observe",
                (
                    "Both parties read the same inspection report",
                    "Both parties know the product’s age and condition",
                    "Neither party knows when new stock will arrive",
                ),
            ),
            RetrievalChoice(
                "An insurer cannot observe a driver’s accident history, which the driver knows before signing. What does this illustrate?",
                "Asymmetric information",
                (
                    "Equal information",
                    "Complete information for both parties",
                    "Uncertainty shared equally by both parties",
                ),
            ),
        ),
    ),
    14: (
        "circular_flow_withdrawals",
        (
            RetrievalChoice(
                "Which is classified as a withdrawal in the circular flow of income?",
                "Households putting income into savings",
                (
                    "Firms buying new equipment",
                    "Foreign buyers buying exports",
                    "The government paying contractors for road repairs",
                ),
            ),
            RetrievalChoice(
                "Which transaction is a withdrawal from the domestic circular flow of income?",
                "A household buys goods imported from abroad",
                (
                    "A foreign customer buys a domestic export",
                    "The government purchases domestically produced equipment",
                    "A firm invests in new domestically produced machinery",
                ),
            ),
        ),
    ),
    16: (
        "disinflation",
        (
            RetrievalChoice(
                "The inflation rate falls from 6% to 3%. What happens to the price level during the later period?",
                "It rises at a slower rate",
                ("It falls", "It remains unchanged", "It rises at a faster rate"),
            ),
            RetrievalChoice(
                "Annual inflation falls from 4% to 1%. Which term describes this change?",
                "Disinflation",
                ("Deflation", "Accelerating inflation", "Zero inflation"),
            ),
        ),
    ),
    18: (
        "automatic_stabilisers",
        (
            RetrievalChoice(
                "Which change is an automatic fiscal stabiliser during a recession?",
                "More eligible people claim unemployment benefits under existing rules",
                (
                    "Parliament votes to cut the basic income tax rate",
                    "The government approves a new rail investment programme",
                    "The central bank votes to cut its policy rate",
                ),
            ),
            RetrievalChoice(
                "Which change occurs without a new fiscal policy decision when incomes fall in a recession?",
                "Income tax receipts fall under the existing tax schedule",
                (
                    "Parliament increases the income tax threshold",
                    "The government announces a new business subsidy",
                    "The government brings forward a planned construction project",
                ),
            ),
        ),
    ),
}

_NEW_RETRIEVAL: dict[int, tuple[str, tuple[RetrievalChoice, RetrievalChoice]]] = {
    24: (
        "resources_and_free_goods",
        (
            RetrievalChoice(
                "Which feature distinguishes a free good from an economic good?",
                "It can be used without giving up an alternative use",
                (
                    "It is sold below its average cost",
                    "It is financed by the government rather than its users",
                    "It can only be used by one person at a time",
                ),
            ),
            RetrievalChoice(
                "What is the role of enterprise as a factor of production?",
                "Organising the other factors and bearing business risk",
                (
                    "Providing the natural resources used as inputs",
                    "Supplying the buildings and machinery used in production",
                    "Providing the hours of work required to make the good",
                ),
            ),
        ),
    ),
    26: (
        "types_of_demand",
        (
            RetrievalChoice(
                "What is the term for demand for complementary products that buyers use together?",
                "Joint demand",
                ("Competitive demand", "Composite demand", "Derived demand"),
            ),
            RetrievalChoice(
                "What is the term for demand for one product that can be used for several different purposes?",
                "Composite demand",
                ("Competitive demand", "Joint demand", "Derived demand"),
            ),
        ),
    ),
    27: (
        "average_and_marginal_revenue",
        (
            RetrievalChoice(
                "Which expression gives a firm's average revenue?",
                "Total revenue divided by the number of units sold",
                (
                    "Total cost divided by the number of units sold",
                    "Total revenue minus total cost",
                    "The increase in total revenue from one more sale",
                ),
            ),
            RetrievalChoice(
                "What is the name for the change in total revenue when a firm sells one additional unit?",
                "Marginal revenue",
                ("Marginal cost", "Average revenue", "Average profit"),
            ),
        ),
    ),
    29: (
        "market_structure_and_conduct",
        (
            RetrievalChoice(
                "Which condition explains why a market may be a natural monopoly?",
                "One firm can supply the entire market at a lower cost than several firms",
                (
                    "The government has issued a patent for one branded product",
                    "Consumers prefer particular brands despite identical production costs",
                    "Each producer faces rising average costs as it expands output",
                ),
            ),
            RetrievalChoice(
                "Which behaviour is an example of collusion among firms in an oligopoly?",
                "Rival firms agree a common minimum price",
                (
                    "One firm independently introduces a loyalty scheme",
                    "Firms separately lower prices after their input costs fall",
                    "A firm chooses a lower price to take sales from its rivals",
                ),
            ),
        ),
    ),
}

_RETRIEVAL = _LEGACY_RETRIEVAL | _NEW_RETRIEVAL


def seeded_retrieval_choice(
    number: int, seed: int
) -> tuple[str, RetrievalChoice] | None:
    entry = _RETRIEVAL.get(number)
    if entry is None:
        return None
    competency, variants = entry
    rng = random.Random(f"ocr-economics-retrieval-v1:{seed}:{number}")
    return competency, rng.choice(variants)


def section_answer_positions(count: int, seed: int) -> list[int]:
    # Separate from the content RNG so placement cannot change the extracts.
    rng = random.Random(f"ocr-economics-answer-positions-v1:{seed}")
    each, remainder = divmod(count, 4)
    labels = rng.sample(range(4), 4)
    positions = [*range(4)] * each + labels[:remainder]
    for _ in range(64):
        rng.shuffle(positions)
        if all(sum(1 for _ in run) <= 3 for _, run in groupby(positions)):
            return positions
    # A bounded fallback keeps counts without requiring another lucky shuffle.
    return [
        position for _ in range(each) for position in rng.sample(range(4), 4)
    ] + labels[:remainder]


def _validate_trade_choice(question: GeneratedQuestion, position: int) -> None:
    """The author selects the stem. The printed task determines the only valid key."""
    context = question.authoring_context
    work = ocr_trade_elasticity_work(question.prompt, question.choices)
    if (
        work is None
        or not app_owns_choice_credit(question)
        or question.number != "21"
        or question.topic_id != "macro-4"
        or question.task_operation != "retrieve"
        or question.source_dependency != "none"
        or question.assessment_objectives != {"AO1": 1}
        or context.get("retrieval_competency") != "trade_elasticity"
        or context.get("app_owned_choice_position") is not True
        or type(question.correct_choice) is not int
        or question.correct_choice != position
        or question.choices[position] != work[0]
        or question.mark_scheme != [work[0]]
        or question.structured_mark_scheme
        != [
            MarkSchemePoint(
                text=work[0], marks=1, credit_type="answer", assessment_objective="AO1"
            )
        ]
    ):
        raise ValueError("Invalid live OCR retrieval question 21")


def validate_retrieval_choices(paper: GeneratedPaper) -> None:
    """Verify legacy and expanded retrieval sets without re-keying old papers."""
    # Use the whole section to recognise live papers even if Q21 is removed.
    live = any(
        question.authoring_context.get("app_owned_choice_credit") is True
        for section in paper.sections
        for option in section.options
        for question in option.questions
    )
    marked = [
        (section.id, index, question)
        for section in paper.sections
        for index, option in enumerate(section.options, start=1)
        for question in option.questions
        if "retrieval_competency" in question.authoring_context
        or (
            paper.paper_id == "paper_3"
            and section.id == "A"
            and index in _NEW_RETRIEVAL
            and question.authoring_context.get("preserve_prompt") is True
            and question.authoring_context.get("preserve_mark_scheme") is True
        )
    ]
    if not marked and not live:
        return
    if live:
        slots = sorted([*_RETRIEVAL, 21])
    elif any(i in _NEW_RETRIEVAL for _, i, _ in marked):
        slots = list(_RETRIEVAL)
    else:
        slots = list(_LEGACY_RETRIEVAL)
    if paper.paper_id != "paper_3" or [(sid, i) for sid, i, _ in marked] != [
        ("A", index) for index in slots
    ]:
        raise ValueError("Invalid locked OCR retrieval slots")
    positions = section_answer_positions(30, paper.seed)
    for _, index, question in marked:
        if index == 21:
            _validate_trade_choice(question, positions[index - 1])
            continue
        expected = seeded_retrieval_choice(index, paper.seed)
        if expected is None:
            raise ValueError(f"Invalid locked OCR retrieval question {question.number}")
        competency, choice = expected
        context = question.authoring_context
        position = positions[index - 1]
        if (
            question.number != str(index)
            or context.get("retrieval_competency") != competency
            or context.get("app_owned_choice_position") is not True
            or context.get("preserve_prompt") is not True
            or context.get("preserve_mark_scheme") is not True
            or question.marks != 1
            or question.assessment_objectives != {"AO1": 1}
            or type(question.correct_choice) is not int
            or question.correct_choice != position
            or question.prompt != choice.prompt
            or sorted(question.choices) != sorted((choice.correct, *choice.distractors))
            or question.choices[position] != choice.correct
            or question.mark_scheme != [choice.correct]
            or question.structured_mark_scheme != [choice.credit()]
        ):
            raise ValueError(f"Invalid locked OCR retrieval question {question.number}")
