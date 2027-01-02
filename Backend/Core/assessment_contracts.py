# Describe each item's data, numeric outputs and evidence in a shared contract.

from __future__ import annotations

import re
from collections.abc import Iterable
from enum import StrEnum
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StrictFloat, model_validator

NUMBER_PATTERN = re.compile(
    r"(?<![\w.])[£$€]?[+-]?\d+(?:[,.]\d+)*(?:\s?(?:%|(?:000|m|bn)\b))?",
    flags=re.IGNORECASE,
)
PRECISION_PATTERN = re.compile(
    r"\b(one|two|three|four|five|\d+)\s+(decimal\s+places?|significant\s+figures?)\b",
    flags=re.IGNORECASE,
)
CONTEXT_YEAR = re.compile(r"\s*(?:in|during)\s+((?:19|20)\d{2}),", re.IGNORECASE)


class NumericRole(StrEnum):
    ASSESSMENT_DATA = "assessment_data"
    MARK = "mark"
    DATE = "date"
    ITEM_IDENTIFIER = "item_identifier"
    DISPLAY_LABEL = "display_label"
    CODE_LINE_LABEL = "code_line_label"


class NumericValueContract(BaseModel):
    model_config = ConfigDict(frozen=True)

    text: str = Field(min_length=1)
    role: NumericRole = NumericRole.ASSESSMENT_DATA
    ordered: bool = Field(default=False, strict=True)


class GeneratedNumericField(BaseModel):
    model_config = ConfigDict(frozen=True, allow_inf_nan=False)

    name: str = Field(min_length=1)
    minimum: StrictFloat
    maximum: StrictFloat

    @model_validator(mode="after")
    def validate_range(self) -> GeneratedNumericField:
        if self.minimum > self.maximum:
            raise ValueError("minimum must not exceed maximum")
        return self

    def validate_value(self, value: float) -> float:
        if type(value) not in (int, float) or not self.minimum <= value <= self.maximum:
            raise ValueError(
                f"{self.name} must be between {self.minimum} and {self.maximum}"
            )
        return value


class EvidenceRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str = Field(min_length=1)
    text: str = Field(min_length=1)


class GraphContract(BaseModel):
    model_config = ConfigDict(frozen=True, allow_inf_nan=False)

    title: str = ""
    labels: list[str] = Field(default_factory=list)
    values: list[StrictFloat] = Field(default_factory=list)
    x_min: StrictFloat | None = None
    x_max: StrictFloat | None = None
    y_min: StrictFloat | None = None
    y_max: StrictFloat | None = None

    @model_validator(mode="after")
    def validate_geometry(self) -> GraphContract:
        if len(self.labels) != len(self.values):
            raise ValueError("graph labels and values must have equal length")
        for name, minimum, maximum in (
            ("x", self.x_min, self.x_max),
            ("y", self.y_min, self.y_max),
        ):
            if minimum is not None and maximum is not None and minimum >= maximum:
                raise ValueError(f"graph {name} minimum must be below its maximum")
        return self


class AssessmentContract(BaseModel):
    model_config = ConfigDict(frozen=True)

    item_id: str = Field(min_length=1)
    marks: int = Field(gt=0, strict=True)
    assessment_objectives: dict[str, Annotated[int, Field(strict=True, ge=0)]]
    numeric_values: list[NumericValueContract] = Field(default_factory=list)
    generated_numeric_fields: list[GeneratedNumericField] = Field(default_factory=list)
    allow_additional_numeric_values: bool = Field(default=False, strict=True)
    evidence: list[EvidenceRecord] = Field(default_factory=list)
    allowed_evidence_ids: set[str] = Field(default_factory=set)
    graph: GraphContract | None = None
    expected_answer_form: str = "constructed_response"
    completion_time_minutes: StrictFloat | None = Field(
        default=None, gt=0, allow_inf_nan=False
    )
    prerequisite_knowledge: list[str] = Field(default_factory=list)
    misconception_targets: list[str] = Field(default_factory=list)
    observable_mark_points: list[str] = Field(default_factory=list)
    valid_alternatives: list[str] = Field(default_factory=list)
    partial_credit_boundaries: list[str] = Field(default_factory=list)
    common_errors: list[str] = Field(default_factory=list)
    follow_through_rules: list[str] = Field(default_factory=list)
    level_policy_id: str | None = None

    @model_validator(mode="after")
    def validate_assessment_metadata(self) -> AssessmentContract:
        if sum(self.assessment_objectives.values()) != self.marks:
            raise ValueError("assessment objective marks must equal the item marks")
        evidence_ids = [record.id for record in self.evidence]
        if len(evidence_ids) != len(set(evidence_ids)):
            raise ValueError("evidence record identifiers must be unique")
        if not set(evidence_ids).issubset(self.allowed_evidence_ids):
            raise ValueError(
                "evidence records must be included in allowed evidence ids"
            )
        field_names = [field.name for field in self.generated_numeric_fields]
        if len(field_names) != len(set(field_names)):
            raise ValueError("generated numeric field names must be unique")
        for name in (
            "prerequisite_knowledge",
            "misconception_targets",
            "observable_mark_points",
            "valid_alternatives",
            "partial_credit_boundaries",
            "common_errors",
            "follow_through_rules",
        ):
            values = getattr(self, name)
            if any(not value.strip() for value in values):
                raise ValueError(f"{name} must not contain empty values")
        return self

    def validate_evidence_ids(self, references: Iterable[str]) -> None:
        unknown = set(references) - self.allowed_evidence_ids
        if unknown:
            raise ValueError(
                f"{self.item_id} cites unknown evidence: {sorted(unknown)}"
            )


# Return an explicit item contract or hydrate one for a legacy blueprint.
def contract_for_question(question: Any) -> AssessmentContract:

    explicit = getattr(question, "contract", None)
    context = getattr(question, "authoring_context", {})
    if not isinstance(context, dict):
        raise ValueError("Expected an object for question authoring context")
    if "accounting_source_content" in context or "accounting_marking_policy" in context:
        from Backend.Core.accounting_levels import validate_accounting_level_contract

        raw_contract = (
            explicit.model_dump(mode="json")
            if isinstance(explicit, AssessmentContract)
            else context.get("assessment_contract", context)
        )
        validate_accounting_level_contract(
            {
                "marks": getattr(question, "marks", None),
                "scheme_mode": getattr(question, "scheme_mode", "points"),
                "mark_scheme": getattr(question, "mark_scheme", []),
                "authoring_context": context,
            },
            raw_contract if isinstance(raw_contract, dict) else {},
        )
    if isinstance(explicit, AssessmentContract):
        return explicit

    raw_contract = context.get("assessment_contract")
    if raw_contract is not None:
        return AssessmentContract.model_validate(raw_contract)

    prompt = str(getattr(question, "prompt", ""))
    references = {
        str(reference)
        for reference in getattr(question, "source_references", [])
        if str(reference).strip()
    }
    return AssessmentContract(
        item_id=str(question.rule_id),
        marks=question.marks,
        assessment_objectives=dict(getattr(question, "assessment_objectives", {})),
        numeric_values=_numeric_contracts(
            prompt, multiple_choice=getattr(question, "kind", "") == "multiple_choice"
        ),
        allowed_evidence_ids=references,
        allow_additional_numeric_values=context.get(
            "allow_additional_numeric_values", False
        ),
        expected_answer_form=str(
            context.get("expected_answer_form", "constructed_response")
        ),
        completion_time_minutes=getattr(question, "expected_minutes", None),
        prerequisite_knowledge=context.get("prerequisite_knowledge", []),
        misconception_targets=context.get("misconception_targets", []),
        observable_mark_points=context.get("observable_mark_points", []),
        valid_alternatives=context.get("valid_alternatives", []),
        partial_credit_boundaries=context.get("partial_credit_boundaries", []),
        common_errors=context.get("common_errors", []),
        follow_through_rules=context.get("follow_through_rules", []),
        level_policy_id=context.get("level_policy_id"),
    )


def _numeric_contracts(
    prompt: str, *, multiple_choice: bool
) -> list[NumericValueContract]:
    contracts: list[NumericValueContract] = []
    context_year = CONTEXT_YEAR.match(prompt) if multiple_choice else None
    for match in NUMBER_PATTERN.finditer(prompt):
        # Precision is checked independently, including equivalent words.
        if PRECISION_PATTERN.match(prompt, match.start()):
            continue
        prefix = prompt[max(0, match.start() - 24) : match.start()]
        suffix = prompt[match.end() : match.end() + 16]
        if re.search(r"\bline\s*$", prefix, flags=re.IGNORECASE):
            role = NumericRole.CODE_LINE_LABEL
        elif re.search(
            r"\b(?:question|extract|figure|table)\s*$",
            prefix,
            flags=re.IGNORECASE,
        ):
            role = NumericRole.DISPLAY_LABEL
        elif re.match(r"\s*marks?\s*\]", suffix, flags=re.IGNORECASE):
            role = NumericRole.MARK
        elif context_year and match.span() == context_year.span(1):
            # A leading context year may be omitted from a rewritten choice stem.
            role = NumericRole.DATE
        else:
            role = NumericRole.ASSESSMENT_DATA
        contracts.append(NumericValueContract(text=match.group(0), role=role))
    return contracts
