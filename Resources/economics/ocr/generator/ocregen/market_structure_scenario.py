"""Keep a market-structure analysis distinct from the ferry competition case."""

from typing import NamedTuple

from Backend.Core.exam_blueprints import GeneratedPaper, MarkSchemePoint
from ocregen.retrieval_choices import section_answer_positions

MARKET_STRUCTURE_SLOT = 9
MARKET_STRUCTURE_SCENARIO = "market_structure_scenario"
MARKET_STRUCTURE_VERSION = "rival-response-v1"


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
    cost = 400 + 50 * (seed // 4 % 5)
    low, high = cost - 200, cost + 200
    if seed // 2 % 2:
        return MarketStructureChoice(
            f"A cinema is considering a loyalty scheme that costs £{cost} per month. "
            f"The scheme would add £{high} in monthly contribution before its cost "
            f"if the rival cinema does not match it, but £{low} if it does. What can "
            "the cinema conclude about the effect on profit?",
            "The scheme raises profit only if its rival does not match it, because only then does the extra contribution cover the cost",
            (
                "The scheme raises profit only when the rival matches it, because only then does the extra contribution cover the cost",
                "The scheme raises profit in both cases because both outcomes add contribution",
                "The scheme lowers profit in both cases because the cinema pays for it either way",
            ),
        )
    return MarketStructureChoice(
        "Two equipment-hire firms are considering a common online booking standard. "
        f"It would cost one firm £{cost} per month. Before that cost, the firm's "
        f"monthly contribution would rise by £{low} if it adopts the standard alone, "
        f"or £{high} if both firms adopt it. What can the firm conclude about profit?",
        "Adopting the standard raises profit only if its rival adopts it too, because only then does the extra contribution cover the cost",
        (
            "Adopting the standard raises profit only if the firm adopts it alone, because only then does the extra contribution cover the cost",
            "Adopting the standard raises profit in both cases because both outcomes add contribution",
            "Adopting the standard lowers profit in both cases because the firm pays for it either way",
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
