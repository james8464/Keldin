"""Keep a short-run output inference tied to the assumptions candidates see."""

from __future__ import annotations

import random
from typing import NamedTuple

from Backend.Core.exam_blueprints import GeneratedPaper, MarkSchemePoint
from ocregen.retrieval_choices import section_answer_positions

INVESTMENT_SLOT = 19
INVESTMENT_SCENARIO = "investment_scenario"
SCENARIO_VERSION = "short-run-supply-v1"


class InvestmentChoice(NamedTuple):
    prompt: str
    correct: str
    distractors: tuple[str, str, str]

    def credit(self) -> MarkSchemePoint:
        return MarkSchemePoint(
            text=self.correct, marks=1, credit_type="answer", assessment_objective="AO3"
        )


def investment_choice(seed: int) -> InvestmentChoice:
    rng = random.Random(f"ocr-economics-investment-v1:{seed}")
    change, direction, opposite = rng.choice(
        (("increase", "rise", "fall"), ("reduce", "fall", "rise"))
    )
    return InvestmentChoice(
        "The economy has spare capacity. Its upward-sloping short-run aggregate supply "
        f"curve does not shift. Firms {change} planned investment. All other components of "
        "aggregate demand are unchanged. What happens to aggregate demand and real output in the short run?",
        f"Aggregate demand and real output both {direction}",
        (
            f"Aggregate demand and real output both {opposite}",
            "Aggregate demand and real output do not change",
            f"Aggregate demand {'rises' if direction == 'rise' else 'falls'} but real output does not change",
        ),
    )


def validate_investment_scenario(paper: GeneratedPaper) -> None:
    """Verify the new source-owned case without reinterpreting historical items."""
    marked = [
        (section.id, index, question)
        for section in paper.sections
        for index, option in enumerate(section.options, start=1)
        for question in option.questions
        if INVESTMENT_SCENARIO in question.authoring_context
        or (
            paper.paper_id == "paper_3"
            and section.id == "A"
            and index == INVESTMENT_SLOT
            and question.authoring_context.get("preserve_prompt") is True
            and question.authoring_context.get("preserve_mark_scheme") is True
        )
    ]
    if not marked:
        return
    if paper.paper_id != "paper_3" or [(sid, i) for sid, i, _ in marked] != [
        ("A", INVESTMENT_SLOT)
    ]:
        raise ValueError("Invalid locked OCR investment scenario placement")
    _, _, question = marked[0]
    choice = investment_choice(paper.seed)
    position = section_answer_positions(30, paper.seed)[INVESTMENT_SLOT - 1]
    context = question.authoring_context
    if (
        question.number != str(INVESTMENT_SLOT)
        or question.kind != "multiple_choice"
        or question.topic_id != "macro-1"
        or question.marks != 1
        or question.assessment_objectives != {"AO3": 1}
        or question.task_operation != "analyse"
        or question.source_dependency != "stem"
        or context.get(INVESTMENT_SCENARIO) != SCENARIO_VERSION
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
        raise ValueError("Invalid locked OCR investment scenario")
