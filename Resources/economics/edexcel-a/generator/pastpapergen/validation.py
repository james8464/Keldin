# Validate the Edexcel Economics blueprint before publishing its artifacts.

from __future__ import annotations

import re

from pastpapergen.assessment_contracts import validate_assessment_contract
from pastpapergen.models import (
    PaperBlueprint,
    PaperConfig,
    QuestionBlueprint,
    QuestionPart,
    Syllabus,
)


def admit_parent_prompt(question: QuestionBlueprint, seen_prompts: set[str]) -> None:
    """The existing whole-paper parent-stem rule, also used before caching."""
    prompt_key = " ".join(question.prompt.casefold().split())
    if not prompt_key or prompt_key in seen_prompts:
        raise ValueError(f"Question {question.number} is empty or duplicated")
    seen_prompts.add(prompt_key)


def validate_blueprint(
    blueprint: PaperBlueprint,
    config: PaperConfig,
    syllabus: Syllabus,
) -> None:
    if blueprint.paper_code != config.code:
        raise ValueError(
            f"Paper code mismatch: {blueprint.paper_code} != {config.code}"
        )
    if blueprint.total_marks != config.total_marks:
        raise ValueError(
            f"Total marks mismatch: {blueprint.total_marks} != {config.total_marks}"
        )
    if not blueprint.questions:
        raise ValueError("Paper has no questions")
    answer_marks = 0
    choice_marks: dict[str, int] = {}
    numbers: set[str] = set()
    seen_prompts: set[str] = set()

    for question in blueprint.questions:
        number = question.number.strip().casefold()
        if not number or number in numbers:
            raise ValueError("Question numbers must be nonempty and distinct")
        numbers.add(number)
        if type(question.marks) is not int or question.marks <= 0:
            raise ValueError(f"Question {question.number} has invalid marks")
        _reject_mark_text(question.number, question.prompt)
        admit_parent_prompt(question, seen_prompts)
        try:
            topic = syllabus.get_topic(question.topic_id)
        except KeyError as error:
            raise ValueError(
                f"Question {question.number} uses unknown topic {question.topic_id}"
            ) from error
        if topic.theme not in config.allowed_themes:
            raise ValueError(
                f"Question {question.number} topic {topic.id} theme {topic.theme} "
                f"is not allowed for {config.code}"
            )
        if question.choice_group:
            if question.choice_group not in choice_marks:
                choice_marks[question.choice_group] = question.marks
                answer_marks += question.marks
            elif choice_marks[question.choice_group] != question.marks:
                raise ValueError("Questions in one choice group must carry equal marks")
        else:
            answer_marks += question.marks
        if (
            question.parts
            and sum(part.marks for part in question.parts) != question.marks
        ):
            raise ValueError(
                f"Question {question.number} part marks do not total {question.marks}"
            )
        labels: set[str] = set()
        for part in question.parts:
            label = part.label.strip().casefold()
            if not label or label in labels or not part.prompt.strip():
                raise ValueError(
                    f"Question {question.number} has a blank or duplicated part"
                )
            labels.add(label)
            if type(part.marks) is not int or part.marks <= 0:
                raise ValueError(f"Question {question.number} has invalid part marks")
            validate_assessment_contract(question, part)
            _reject_mark_text(f"{question.number}({part.label})", part.prompt)
            if part.command_word == "mcq":
                _validate_choice(question, part)
            _validate_scheme(
                f"{question.number}({part.label})",
                part.mark_scheme,
                part.marks,
            )
        if question.parts:
            if question.source_instance and (
                question.mark_scheme or question.assessment_objectives
            ):
                raise ValueError("Multipart parent must not duplicate part credit")
            continue
        validate_assessment_contract(question, question)
        _validate_scheme(question.number, question.mark_scheme, question.marks)
    if answer_marks != config.total_marks:
        raise ValueError(
            f"Answerable marks mismatch: {answer_marks} != {config.total_marks}"
        )


def _validate_choice(question: QuestionBlueprint, part: QuestionPart) -> None:
    if [o.label for o in part.options] != list("ABCD") or part.correct_option not in {
        "A",
        "B",
        "C",
        "D",
    }:
        raise ValueError(
            f"Question {question.number} MCQ options must be A-D in printed order"
        )
    texts = {" ".join(o.text.casefold().split()) for o in part.options}
    if len(texts) != 4 or "" in texts:
        raise ValueError(
            f"Question {question.number} MCQ requires four distinct nonempty choices"
        )
    answer = part.options["ABCD".index(part.correct_option)].text
    # Distractor explanations mention both the letter and the wrong answer.
    # Both the draft generator and the bound scheme print the key first.
    expected = f"The only correct answer is {part.correct_option}: {answer}"
    if not part.mark_scheme or part.mark_scheme[0] != expected:
        raise ValueError(
            f"Question {question.number} MCQ scheme does not identify the correct option"
        )


def _reject_mark_text(number: str, prompt: str) -> None:
    if re.search(r"\(\s*\d+\s*marks?\s*\)", prompt, flags=re.IGNORECASE):
        raise ValueError(f"Question {number} prompt contains marks text")


def _validate_scheme(number: str, points: list[str], marks: int) -> None:
    normalised = [
        " ".join(point.casefold().split()) for point in points if point.strip()
    ]
    if not normalised:
        raise ValueError(f"Question {number} has no mark scheme")
    if len(normalised) != len(set(normalised)):
        raise ValueError(f"Question {number} repeats a mark-scheme point")
    if marks <= 5 and len(normalised) < min(marks, 2):
        raise ValueError(
            f"Question {number} does not provide enough traceable marking points"
        )
