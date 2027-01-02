# Define paper rules and generated question records shared by the subject families.

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Literal

from pydantic import BaseModel, Field, StrictInt, model_validator

from Backend.Core.assessment_contracts import AssessmentContract
from Backend.Core.assessment_objectives import objective_policy_for
from Backend.Core.json_io import same_json

TaskOperation = Literal[
    "retrieve",
    "describe",
    "explain",
    "contextualise",
    "transform",
    "analyse",
    "judge",
    "design",
    "program",
    "trace",
]
SourceDependency = Literal["none", "stem", "figure", "external"]


class QuestionRule(BaseModel):
    id: str
    marks: int = Field(gt=0)
    kind: str
    command_word: str
    assessment_objectives: dict[str, int] = Field(default_factory=dict)
    intended_demand: Literal["low", "standard", "high"] | None = None
    expected_minutes: float | None = Field(default=None, gt=0)
    task_operation: TaskOperation | None = None
    source_dependency: SourceDependency | None = None


def question_rule(
    id: str,
    marks: int,
    kind: str,
    command: str,
    ao: dict[str, int],
    operation: TaskOperation,
    source: SourceDependency,
) -> QuestionRule:
    return QuestionRule(
        id=id,
        marks=marks,
        kind=kind,
        command_word=command,
        assessment_objectives=ao,
        task_operation=operation,
        source_dependency=source,
    )


def multiple_choice_rule(
    ao: str, operation: TaskOperation, source: SourceDependency
) -> QuestionRule:
    return question_rule(
        "mcq", 1, "multiple_choice", "Select", {ao: 1}, operation, source
    )


class SectionRule(BaseModel):
    id: str
    title: str
    option_count: int = Field(gt=0)
    answer_options: int = Field(gt=0)
    option_marks: int = Field(gt=0)
    questions: list[QuestionRule]
    allowed_topic_ids: set[str] = Field(default_factory=set)
    stimulus_required: bool = False
    question_overrides: dict[int, list[QuestionRule]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def valid_question_overrides(self) -> SectionRule:
        for option_index, override in self.question_overrides.items():
            if option_index < 1 or option_index > self.option_count:
                raise ValueError("question override option index is out of range")
            if len(override) != len(self.questions):
                raise ValueError("question override must cover the complete option")
            for base, replacement in zip(self.questions, override, strict=True):
                if (
                    replacement.id,
                    replacement.marks,
                    replacement.kind,
                    replacement.command_word.casefold(),
                ) != (
                    base.id,
                    base.marks,
                    base.kind,
                    base.command_word.casefold(),
                ):
                    raise ValueError(
                        "question override must preserve slot identity and tariff"
                    )
        return self

    @property
    def candidate_marks(self) -> int:
        return self.answer_options * self.option_marks


class PaperRule(BaseModel):
    id: str
    code: str
    title: str
    duration_minutes: int = Field(gt=0)
    total_marks: int = Field(gt=0)
    allowed_topic_ids: set[str]
    sections: list[SectionRule]


_PAPER_ALIASES = {
    alias: f"paper_{number}"
    for number in ("1", "2", "3")
    for alias in (number, f"paper{number}", f"paper_{number}")
}


def load_paper_rule(value: str, rules: Mapping[str, PaperRule]) -> PaperRule:
    """Return an independent rule because validation enriches nested questions."""
    key = value.strip().lower().replace("-", "_").replace(" ", "")
    try:
        template = rules[_PAPER_ALIASES[key]]
    except KeyError as error:
        choices = "1, 2 or 3" if "paper_3" in rules else "1 or 2"
        raise ValueError(f"paper must be {choices}") from error
    return template.model_copy(deep=True)


class MarkSchemePoint(BaseModel):
    text: str = Field(min_length=1)
    marks: int = Field(ge=0, strict=True)
    credit_type: Literal["answer", "point", "level", "guidance"] = "point"
    assessment_objective: str | None = None
    alternatives: list[str] = Field(default_factory=list)
    allow: list[str] = Field(default_factory=list)
    do_not_accept: list[str] = Field(default_factory=list)
    ignore: list[str] = Field(default_factory=list)
    depends_on: list[str] = Field(default_factory=list)


class GeneratedQuestion(BaseModel):
    rule_id: str
    number: str
    marks: int = Field(gt=0, strict=True)
    kind: str
    command_word: str
    topic_id: str
    prompt: str
    mark_scheme: list[str]
    choices: list[str] = Field(default_factory=list)
    correct_choice: int | None = None
    syllabus_outcomes: list[str] = Field(default_factory=list)
    assessment_objectives: dict[str, StrictInt] = Field(default_factory=dict)
    intended_demand: Literal["low", "standard", "high"] = "standard"
    expected_minutes: float | None = Field(default=None, gt=0)
    scheme_mode: Literal["points", "levels"] = "points"
    structured_mark_scheme: list[MarkSchemePoint] = Field(default_factory=list)
    source_references: list[str] = Field(default_factory=list)
    authoring_context: dict[str, Any] = Field(default_factory=dict)
    contract: AssessmentContract | None = None
    provenance: str = "built-in"
    task_operation: TaskOperation | None = None
    source_dependency: SourceDependency | None = None


def app_owns_choice_credit(question: GeneratedQuestion) -> bool:
    context = question.authoring_context
    if context.get("app_owned_choice_credit") is not True:
        return False
    objectives = question.assessment_objectives
    return (
        question.kind == "multiple_choice"
        and question.marks == 1
        and question.scheme_mode == "points"
        and len(objectives) == 1
        and next(iter(objectives)) in {"AO1", "AO2", "AO3", "AO4"}
        and next(iter(objectives.values())) == 1
        and not (
            context.get("preserve_mark_scheme")
            or "selected_response_contract" in context
            or context.get("required_mark_scheme_terms")
            or context.get("forbidden_mark_scheme_terms")
        )
    )


def validate_choice_credit_projection(question: GeneratedQuestion) -> None:
    if question.mark_scheme != [
        point.text for point in question.structured_mark_scheme
    ]:
        raise ValueError(
            f"Question {question.number} does not match structured choice credit"
        )


def authoring_mark_scheme_locked(question: GeneratedQuestion) -> bool:
    return question.authoring_context.get(
        "preserve_mark_scheme"
    ) is True or app_owns_choice_credit(question)


class GeneratedOption(BaseModel):
    id: str
    title: str
    stimulus: list[str] = Field(default_factory=list)
    chart_title: str = ""
    chart_labels: list[str] = Field(default_factory=list)
    chart_values: list[float] = Field(default_factory=list)
    questions: list[GeneratedQuestion]
    selection_context: dict[str, Any] = Field(default_factory=dict)


class GeneratedSection(BaseModel):
    id: str
    title: str
    instructions: str
    options: list[GeneratedOption]
    answer_options: int | None = Field(default=None, gt=0, strict=True)
    candidate_marks: int | None = Field(default=None, gt=0, strict=True)

    def require_candidate_marks(self) -> int:
        if self.candidate_marks is None:
            raise ValueError(f"Missing candidate marks for section {self.id}")
        return self.candidate_marks

    @model_validator(mode="after")
    def bind_selection_context(self) -> GeneratedSection:
        if self.answer_options is not None and self.candidate_marks is not None:
            for option in self.options:
                expected = {
                    "policy_id": "candidate-paths-v1",
                    "section_id": self.id,
                    "answer_options": self.answer_options,
                    "candidate_marks": self.candidate_marks,
                    "option_ids": [o.id for o in self.options],
                    "bundle_id": option.id,
                    "question_ids": [q.number for q in option.questions],
                }
                # Dict equality alone treats True, 1 and 1.0 as interchangeable.
                if option.selection_context and not same_json(
                    option.selection_context, expected
                ):
                    raise ValueError("saved option selection context is stale")
                option.selection_context = expected
        return self


class GeneratedPaper(BaseModel):
    paper_id: str
    paper_code: str
    title: str
    duration_minutes: int
    total_marks: int
    seed: int
    sections: list[GeneratedSection]


def validate_rule(rule: PaperRule, syllabus_topic_ids: Iterable[str]) -> None:
    objective_policy = objective_policy_for(rule.code)
    objective_policy.validate(rule)
    syllabus_ids = set(syllabus_topic_ids)
    if not rule.sections:
        raise ValueError(f"{rule.id} has no sections")
    if not rule.allowed_topic_ids:
        raise ValueError(f"{rule.id} has no allowed topics")
    unknown = rule.allowed_topic_ids - syllabus_ids
    if unknown:
        raise ValueError(f"{rule.id} references unknown topics: {sorted(unknown)}")

    section_ids: set[str] = set()
    candidate_total = 0
    for section in rule.sections:
        if section.id in section_ids:
            raise ValueError(f"{rule.id} repeats section {section.id}")
        section_ids.add(section.id)
        section_topics = section.allowed_topic_ids or rule.allowed_topic_ids
        outside_paper = section_topics - rule.allowed_topic_ids
        if outside_paper:
            raise ValueError(
                f"{rule.id} section {section.id} references out-of-scope topics: "
                f"{sorted(outside_paper)}"
            )
        if section.answer_options > section.option_count:
            raise ValueError(
                f"{rule.id} section {section.id} answers more options than printed"
            )
        marks = sum(question.marks for question in section.questions)
        resolved_rules = [
            question
            for option_index in range(1, section.option_count + 1)
            for question in resolve_question_rules(section, option_index)
        ]
        for question in resolved_rules:
            if not question.assessment_objectives:
                if objective_policy.explicit_allocations:
                    raise ValueError(
                        f"{rule.id} {question.id} needs explicit assessment objectives"
                    )
                question.assessment_objectives = _objective_allocation(
                    marks=question.marks,
                    kind=question.kind,
                    command_word=question.command_word,
                )
            if sum(question.assessment_objectives.values()) != question.marks:
                raise ValueError(
                    f"{rule.id} question {question.id} AO marks do not total "
                    f"{question.marks}"
                )
            if question.intended_demand is None:
                question.intended_demand = _demand_band(
                    marks=question.marks,
                    command_word=question.command_word,
                )
            if question.expected_minutes is None:
                question.expected_minutes = round(
                    rule.duration_minutes * question.marks / rule.total_marks,
                    2,
                )
        if marks != section.option_marks:
            raise ValueError(
                f"{rule.id} section {section.id} question marks total {marks}, "
                f"expected {section.option_marks}"
            )
        candidate_total += section.candidate_marks
    if candidate_total != rule.total_marks:
        raise ValueError(
            f"{rule.id} candidate marks total {candidate_total}, expected {rule.total_marks}"
        )


def _is_exclusion(text: str) -> bool:
    normalised = " ".join(text.casefold().split())
    return normalised.startswith(
        ("ignore ", "ignore:", "do not accept", "do not award", "do not credit")
    )


def _validate_generated_question(
    question: GeneratedQuestion,
    question_rule: QuestionRule,
    *,
    rule: PaperRule,
    section_rule: SectionRule,
    option: GeneratedOption,
    seen_prompts: set[tuple[str, str]],
) -> None:
    if objective_policy_for(rule.code).computational and (
        not question.assessment_objectives or question.expected_minutes is None
    ):
        raise ValueError(
            "explicit CS objectives and timing are required; saved metadata is stale"
        )
    _hydrate_assessment_metadata(
        question,
        question_rule=question_rule,
    )
    expected = (
        question_rule.id,
        question_rule.marks,
        question_rule.kind,
        question_rule.command_word,
    )
    actual = (
        question.rule_id,
        question.marks,
        question.kind,
        question.command_word,
    )
    if actual != expected:
        raise ValueError(
            f"question {question.number} does not match rule {question_rule.id}"
        )
    if question.contract is not None and (
        question.contract.item_id != question_rule.id
        or question.contract.marks != question_rule.marks
        or question.contract.assessment_objectives
        != question_rule.assessment_objectives
    ):
        raise ValueError(
            f"question {question.number} assessment contract does "
            f"not match rule {question_rule.id}"
        )
    if question.contract is not None:
        question.contract.validate_evidence_ids(question.source_references)
    if (
        question.assessment_objectives != question_rule.assessment_objectives
        or question.intended_demand != question_rule.intended_demand
        or question.expected_minutes != question_rule.expected_minutes
        or question.task_operation != question_rule.task_operation
        or question.source_dependency != question_rule.source_dependency
    ):
        raise ValueError(
            f"question {question.number} assessment metadata does not "
            f"match rule {question_rule.id}"
        )
    if question.authoring_context.get("selected_response_contract") is not None:
        from Backend.Core.subjects.selected_response import (
            solve_selected_response,
        )

        normalized_choices = {
            " ".join(choice.casefold().split()) for choice in question.choices
        }
        if "" in normalized_choices or len(normalized_choices) != 4:
            raise ValueError(
                f"question {question.number} must have four distinct choices"
            )
        selected = solve_selected_response(question.model_dump(mode="json"))
        if (
            selected is None
            or question.correct_choice is None
            or question.correct_choice not in range(len(question.choices))
            or selected["answer"].casefold()
            != question.choices[question.correct_choice].strip().casefold()
        ):
            raise ValueError(
                f"question {question.number} selected-response key differs from public inputs"
            )
    section_topics = section_rule.allowed_topic_ids or rule.allowed_topic_ids
    if question.topic_id not in section_topics:
        raise ValueError(
            f"question {question.number} uses an out-of-scope topic "
            f"for section {section_rule.id}"
        )
    unknown_outcomes = set(question.syllabus_outcomes) - section_topics
    if unknown_outcomes:
        raise ValueError(
            f"question {question.number} uses out-of-scope syllabus "
            f"outcomes: {sorted(unknown_outcomes)}"
        )
    prompt_key = " ".join(question.prompt.casefold().split())
    stimulus_key = " ".join(" ".join(option.stimulus).casefold().split())
    uniqueness_key = (prompt_key, stimulus_key)
    if not prompt_key or uniqueness_key in seen_prompts:
        raise ValueError(f"question {question.number} is empty or duplicated")
    seen_prompts.add(uniqueness_key)
    if question.kind != "multiple_choice" and not _prompt_uses_command_word(
        question.prompt,
        question_rule.command_word,
    ):
        raise ValueError(
            f"question {question.number} prompt does not use command "
            f"word {question_rule.command_word!r}"
        )
    if not question.mark_scheme or not any(
        point.strip() for point in question.mark_scheme
    ):
        raise ValueError(f"question {question.number} has no mark scheme")
    if all(_is_exclusion(point) for point in question.mark_scheme if point.strip()):
        raise ValueError(
            f"question {question.number} mark scheme contains only exclusions"
        )
    if sum(question.assessment_objectives.values()) != question.marks:
        raise ValueError(
            f"question {question.number} assessment objectives total "
            f"{sum(question.assessment_objectives.values())}, "
            f"expected {question.marks}"
        )
    # Expand credit only after checking marks and objectives against
    # the trusted rule and confirming that the scheme has content.
    if not question.structured_mark_scheme:
        question.structured_mark_scheme = _structured_scheme(question)
    if sum(point.marks for point in question.structured_mark_scheme) != question.marks:
        raise ValueError(
            f"question {question.number} structured scheme does not trace every mark"
        )
    awarded_objectives: dict[str, int] = {}
    for point in question.structured_mark_scheme:
        if point.marks and _is_exclusion(point.text):
            raise ValueError(f"question {question.number} credits an exclusion")
        if point.marks and not point.assessment_objective:
            raise ValueError(
                f"question {question.number} has an awarded mark "
                "without an assessment objective"
            )
        if point.assessment_objective:
            awarded_objectives[point.assessment_objective] = (
                awarded_objectives.get(point.assessment_objective, 0) + point.marks
            )
    if awarded_objectives != question.assessment_objectives:
        raise ValueError(
            f"question {question.number} structured scheme AO "
            f"allocation {awarded_objectives} does not match "
            f"{question.assessment_objectives}"
        )
    normalised_points = {
        " ".join(point.text.casefold().split())
        for point in question.structured_mark_scheme
    }
    if len(normalised_points) != len(question.structured_mark_scheme):
        raise ValueError(f"question {question.number} repeats a mark-scheme point")
    if question.kind == "multiple_choice":
        if (
            len(question.choices) != 4
            or not all(choice.strip() for choice in question.choices)
            or len({" ".join(choice.split()).casefold() for choice in question.choices})
            != 4
            or type(question.correct_choice) is not int
            or question.correct_choice not in range(4)
        ):
            raise ValueError(
                f"question {question.number} has invalid multiple-choice data"
            )
        correct = question.choices[question.correct_choice].casefold()
        scheme = " ".join(question.mark_scheme).casefold()
        if correct not in scheme:
            raise ValueError(
                f"question {question.number} scheme does not identify "
                "the correct option"
            )


def validate_generated_paper(
    paper: GeneratedPaper,
    rule: PaperRule,
    syllabus_topic_ids: Iterable[str],
) -> None:
    validate_rule(rule, syllabus_topic_ids)
    objective_policy_for(rule.code).validate(paper)
    if (
        paper.paper_id,
        paper.paper_code,
        paper.duration_minutes,
        paper.total_marks,
    ) != (rule.id, rule.code, rule.duration_minutes, rule.total_marks):
        raise ValueError("generated paper identity does not match its rule")
    if len(paper.sections) != len(rule.sections):
        raise ValueError("generated paper has the wrong section count")

    seen_prompts: set[tuple[str, str]] = set()
    for generated_section, section_rule in zip(
        paper.sections, rule.sections, strict=True
    ):
        if generated_section.id != section_rule.id:
            raise ValueError(
                f"expected section {section_rule.id}, got {generated_section.id}"
            )
        if (
            type(generated_section.answer_options) is not int
            or type(generated_section.candidate_marks) is not int
            or generated_section.answer_options != section_rule.answer_options
            or generated_section.candidate_marks != section_rule.candidate_marks
        ):
            raise ValueError(
                "generated section selection topology differs from its rule"
            )
        if len(generated_section.options) != section_rule.option_count:
            raise ValueError(
                f"section {section_rule.id} has {len(generated_section.options)} options, "
                f"expected {section_rule.option_count}"
            )
        for option_index, option in enumerate(generated_section.options, start=1):
            resolved_rules = resolve_question_rules(section_rule, option_index)
            if len(option.questions) != len(section_rule.questions):
                raise ValueError(
                    f"section {section_rule.id} option {option.id} has wrong question count"
                )
            if option.chart_values and len(option.chart_labels) != len(
                option.chart_values
            ):
                raise ValueError(
                    f"section {section_rule.id} option {option.id} has invalid chart data"
                )
            for question, question_rule in zip(
                option.questions, resolved_rules, strict=True
            ):
                _validate_generated_question(
                    question,
                    question_rule,
                    rule=rule,
                    section_rule=section_rule,
                    option=option,
                    seen_prompts=seen_prompts,
                )


def _hydrate_assessment_metadata(
    question: GeneratedQuestion,
    *,
    question_rule: QuestionRule,
) -> None:
    if not question.syllabus_outcomes:
        question.syllabus_outcomes = [question.topic_id]
    if not question.assessment_objectives:
        question.assessment_objectives = dict(question_rule.assessment_objectives)
    if question.expected_minutes is None:
        question.expected_minutes = question_rule.expected_minutes
    question.intended_demand = question_rule.intended_demand or question.intended_demand
    if question.task_operation is None:
        question.task_operation = question_rule.task_operation
    if question.source_dependency is None:
        question.source_dependency = question_rule.source_dependency
    if any(
        point.casefold().startswith(("level ", "levels-based"))
        for point in question.mark_scheme
    ):
        question.scheme_mode = "levels"


# Return the immutable rules for one printed option (one-based).
def resolve_question_rules(
    section: SectionRule,
    option_index: int,
) -> list[QuestionRule]:
    if option_index < 1 or option_index > section.option_count:
        raise ValueError("question option index is out of range")
    return section.question_overrides.get(option_index, section.questions)


def _prompt_uses_command_word(prompt: str, command_word: str) -> bool:
    aliases = {
        "analyse": {"analyse", "analyze"},
        "analyze": {"analyse", "analyze"},
    }
    expected = aliases.get(command_word.casefold(), {command_word.casefold()})
    words = {word.strip(".,:;!?()[]{}'\"").casefold() for word in prompt.split()}
    return bool(words & expected)


def _objective_allocation(
    *,
    marks: int,
    kind: str,
    command_word: str,
) -> dict[str, int]:
    if kind == "multiple_choice":
        return {"AO1": marks}
    if kind in {"calculation", "data"}:
        return {"AO2": marks}
    if marks >= 8:
        ao1 = max(1, round(marks * 0.2))
        ao2 = max(1, round(marks * 0.2))
        ao3 = max(1, round(marks * 0.3))
        return {
            "AO1": ao1,
            "AO2": ao2,
            "AO3": ao3,
            "AO4": marks - ao1 - ao2 - ao3,
        }
    if command_word.casefold() in {"explain", "analyse", "analyze"}:
        ao1 = (marks + 1) // 2
        return {"AO1": ao1, "AO2": marks - ao1}
    return {"AO1": marks}


def _demand_band(
    *,
    marks: int,
    command_word: str,
) -> Literal["low", "standard", "high"]:
    command = command_word.casefold()
    if marks >= 12 or command in {"assess", "evaluate", "discuss"}:
        return "high"
    if marks <= 3 or command in {"identify", "select", "state"}:
        return "low"
    return "standard"


def level_allocation_text(objective: str) -> str:
    return (
        f"{objective} allocation within the levels grid; apply the band "
        "descriptors and indicative content below."
    )


def _level_budget(
    point: MarkSchemePoint | Mapping[str, object],
) -> tuple[str, int] | None:
    text: object
    marks: object
    credit_type: object
    objective: object
    if isinstance(point, MarkSchemePoint):
        text, marks, credit_type, objective = (
            point.text,
            point.marks,
            point.credit_type,
            point.assessment_objective,
        )
    else:
        text = point.get("text")
        marks = point.get("marks")
        credit_type = point.get("credit_type")
        objective = point.get("assessment_objective")
    if (
        type(marks) is int
        and marks >= 0
        and credit_type == "level"
        and isinstance(objective, str)
        and text == level_allocation_text(objective)
    ):
        return objective, marks
    return None


def is_level_budget(point: MarkSchemePoint | Mapping[str, object]) -> bool:
    return _level_budget(point) is not None


def level_budget_summary(
    points: Iterable[MarkSchemePoint | Mapping[str, object]],
) -> str:
    budgets = (_level_budget(point) for point in points)
    allocation = [f"{row[0]} {row[1]}" for row in budgets if row is not None and row[1]]
    return f"Best-fit allocation: {', '.join(allocation)}." if allocation else ""


def _structured_scheme(question: GeneratedQuestion) -> list[MarkSchemePoint]:
    if question.kind == "multiple_choice":
        return [
            MarkSchemePoint(
                text=question.mark_scheme[0],
                marks=question.marks,
                credit_type="answer",
                assessment_objective=next(
                    iter(question.assessment_objectives),
                    None,
                ),
            )
        ]

    guidance_prefixes = (
        "ao1",
        "ao2",
        "ao3",
        "ao4",
        "accept ",
        "allow ",
        "award ",
        "credit ",
        "do not ",
        "ignore ",
        "indicative content",
        "level ",
        "levels-based",
        "marker check",
        "maximum ",
        "reward ",
    )
    if question.scheme_mode == "levels":
        budgets = [
            MarkSchemePoint(
                text=level_allocation_text(objective),
                marks=marks,
                credit_type="level",
                assessment_objective=objective,
            )
            for objective, marks in question.assessment_objectives.items()
        ]
        budget_text = {point.text for point in budgets}
        return budgets + [
            MarkSchemePoint(
                text=text,
                marks=0,
                credit_type=(
                    "level"
                    if text.casefold().startswith(("level ", "levels-based"))
                    else "guidance"
                    if text.casefold().startswith(guidance_prefixes)
                    else "point"
                ),
            )
            for text in question.mark_scheme
            if text not in budget_text
        ]
    eligible = [
        index
        for index, text in enumerate(question.mark_scheme)
        if text.strip() and not _is_exclusion(text)
    ]
    if not eligible:
        raise ValueError("No credit available outside mark-scheme exclusions")
    content_indices = [
        index
        for index in eligible
        if not question.mark_scheme[index]
        .casefold()
        .lstrip()
        .startswith(guidance_prefixes)
    ]
    if not content_indices:
        # Legacy schemes can express a positive point as "Award ... if ...".
        # Never attach its marks to an introductory exclusion.
        content_indices = eligible[:1]
    objectives = [
        objective
        for objective, count in question.assessment_objectives.items()
        for _ in range(count)
    ]
    allocation: dict[tuple[int, str], int] = {}
    for mark, objective in enumerate(objectives):
        index = content_indices[mark % len(content_indices)]
        key = (index, objective)
        allocation[key] = allocation.get(key, 0) + 1

    result: list[MarkSchemePoint] = []
    for index, text in enumerate(question.mark_scheme):
        lowered = text.casefold()
        if lowered.startswith(("level ", "levels-based")):
            credit_type: Literal["level", "guidance", "point"] = "level"
        elif index not in content_indices:
            credit_type = "guidance"
        else:
            credit_type = "point"
        entries = [
            (objective, marks)
            for (allocated_index, objective), marks in allocation.items()
            if allocated_index == index
        ]
        if not entries:
            result.append(
                MarkSchemePoint(
                    text=text,
                    marks=0,
                    credit_type=credit_type,
                    assessment_objective=None,
                )
            )
            continue
        for objective, marks in entries:
            result.append(
                MarkSchemePoint(
                    text=(
                        text if len(entries) == 1 else f"{text} [{objective} credit]"
                    ),
                    marks=marks,
                    credit_type=credit_type,
                    assessment_objective=objective,
                )
            )
    return result
