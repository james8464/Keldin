"""Keep a market-structure analysis distinct from the ferry competition case."""

from typing import NamedTuple

from Backend.Core.exam_blueprints import GeneratedPaper, MarkSchemePoint
from ocregen.retrieval_choices import section_answer_positions

MARKET_STRUCTURE_SLOT = 9
MARKET_STRUCTURE_SCENARIO = "market_structure_scenario"
MARKET_STRUCTURE_VERSION = "firm-demand-v1"


class MarketStructureChoice(NamedTuple):
    prompt: str
    correct: str
    distractors: tuple[str, str, str]

    def credit(self) -> MarkSchemePoint:
        return MarkSchemePoint(
            text=self.correct, marks=1, credit_type="answer", assessment_objective="AO3"
        )


def market_structure_choice(seed: int) -> MarketStructureChoice:
    # Use both forms within each of the two Themes cases.
    if seed // 2 % 2:
        return MarketStructureChoice(
            "Several bakeries sell bread. Some customers prefer one bakery's recipes "
            "or location. The other bakeries leave their prices unchanged. What could "
            "happen if one bakery raises its prices slightly?",
            "It can retain some customers at the higher price because the products are not identical",
            (
                "It must lose every customer because all the other bakeries charge less",
                "It must keep every customer because a preference prevents them from switching",
                "It must sell more because raising its prices makes the other bakeries more expensive",
            ),
        )
    return MarketStructureChoice(
        "Many stalls sell identical packs of rice. Buyers know all prices and can switch freely. "
        "Other stalls keep their prices unchanged and can meet demand. What happens if "
        "one stall sets a price above the others?",
        "It loses all its sales at the higher price because buyers can get the same product elsewhere",
        (
            "It loses some sales but not all because buyers cannot compare prices",
            "It keeps all its sales because its quantity supplied has not changed",
            "It gains sales because the higher price makes the identical packs more scarce",
        ),
    )


def validate_market_structure_scenario(paper: GeneratedPaper) -> None:
    """Validate current source-owned choices without re-keying older papers."""
    marked = [
        (section.id, index, question)
        for section in paper.sections
        for index, option in enumerate(section.options, start=1)
        for question in option.questions
        if MARKET_STRUCTURE_SCENARIO in question.authoring_context
        or (
            paper.paper_id == "paper_3"
            and section.id == "A"
            and index == MARKET_STRUCTURE_SLOT
            and question.authoring_context.get("preserve_prompt") is True
            and question.authoring_context.get("preserve_mark_scheme") is True
        )
    ]
    if not marked:
        return
    if paper.paper_id != "paper_3" or [(sid, i) for sid, i, _ in marked] != [
        ("A", MARKET_STRUCTURE_SLOT)
    ]:
        raise ValueError("Invalid locked OCR market structure scenario placement")
    _, _, question = marked[0]
    choice = market_structure_choice(paper.seed)
    position = section_answer_positions(30, paper.seed)[MARKET_STRUCTURE_SLOT - 1]
    context = question.authoring_context
    if (
        question.number != str(MARKET_STRUCTURE_SLOT)
        or question.kind != "multiple_choice"
        or question.topic_id != "micro-4"
        or question.marks != 1
        or question.assessment_objectives != {"AO3": 1}
        or question.task_operation != "analyse"
        or question.source_dependency != "stem"
        or context.get(MARKET_STRUCTURE_SCENARIO) != MARKET_STRUCTURE_VERSION
        or context.get("app_owned_choice_position") is not True
        or context.get("preserve_prompt") is not True
        or context.get("preserve_mark_scheme") is not True
        or type(question.correct_choice) is not int
        or question.correct_choice != position
        or question.prompt != choice.prompt
        or sorted(question.choices) != sorted((choice.correct, *choice.distractors))
        or question.choices[position] != choice.correct
        or question.mark_scheme != [choice.correct]
        or question.structured_mark_scheme != [choice.credit()]
    ):
        raise ValueError("Invalid locked OCR market structure scenario")
