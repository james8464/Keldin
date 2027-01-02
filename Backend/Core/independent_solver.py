# Solve from candidate-visible inputs, then reconcile answers with the draft scheme.

from __future__ import annotations

import ast
import hashlib
import json
import math
import operator
import re
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from decimal import Decimal, DecimalException, Underflow, localcontext
from functools import cached_property
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from Backend.Core.answer_projection import without_private_answer_keys
from Backend.Core.assessment_contracts import EvidenceRecord
from Backend.Core.assessment_objectives import objective_policy_for
from Backend.Core.assessment_quality import content_similarity
from Backend.Core.credit_policy import (
    CREDIT_POLICY_VERSION,
    CreditRule,
    collect_credit_rules,
    declared_rule_metadata_present,
)
from Backend.Core.generation_diagnostics import GenerationEvidenceError
from Backend.Core.generation_requests import (
    GenerationRequest,
    OutputContract,
    make_request,
    request_json,
)
from Backend.Core.json_client import JSONGenerationClient as SolverClient
from Backend.Core.numeric_integrity import (
    MONEY,
    NUMBER,
    NUMERIC_INTEGRITY_VERSION,
    CheckedNumericOutput,
    CheckedTextOutput,
    NumericOutput,
    check_numeric_alternatives,
    check_published_outputs,
    display,
    numeric_result,
)
from Backend.Core.open_credit import validate_open_credit_review
from Backend.Core.solver_prompts import (
    build_compact_written_solver_prompt,
    build_solver_prompt,
    solver_output_contract,
)
from Backend.Core.subjects.accounting import (
    accounting_employee_facts,
    derive_accounting_open_response_context,
    linked_accounting_assessment_facts,
    solve_accounting_calculation,
    solve_accounting_explanation,
)
from Backend.Core.subjects.aqa_cpu_derivation import (
    AQA_CPU_APPLICATION_SCOPES,
    cpu_application_credit_matches,
)
from Backend.Core.subjects.aqa_floating_point import (
    AQA_FLOAT_SCOPES,
    floating_credit_matches,
)
from Backend.Core.subjects.aqa_functional_bank import AQA_FUNCTIONAL_BANK_WORKLOADS
from Backend.Core.subjects.aqa_media_contracts import (
    AQA_MEDIA_EXPLANATION_SCOPES,
    AQA_MEDIA_SCOPES,
    media_credit_matches,
    media_explanation_matches,
)
from Backend.Core.subjects.aqa_program_analysis import (
    AQA_ASSEMBLY_SHIFT_SCOPE,
    AQA_BOOLEAN_SIMPLIFICATION_SCOPE,
    assembly_credit_matches,
    boolean_credit_matches,
)
from Backend.Core.subjects.aqa_sql_derivation import (
    AQA_DATABASE_WRITTEN_SCOPES,
    AQA_SQL_BOOKING_SCOPES,
    AQA_SQL_NULL_SCOPE,
    booking_credit_matches,
)
from Backend.Core.subjects.aqa_truth_table import AQA_TRUTH_SCOPES, truth_credit_matches
from Backend.Core.subjects.business_analysis import business_analysis_work
from Backend.Core.subjects.business_case_explanations import (
    business_case_work,
)
from Backend.Core.subjects.computer_science_contracts import (
    AQA_ADJACENCY_MATRIX_CELLS_SCOPE,
    AQA_ADJACENCY_MATRIX_SCOPE,
    AQA_BINARY_TREE_INORDER_SCOPE,
    AQA_BINARY_TREE_PROPERTIES_SCOPE,
    AQA_BINARY_TREE_STACK_SCOPE,
    AQA_BUBBLE_PASSES_SCOPE,
    AQA_CENTRAL_NETWORK_SCOPE,
    AQA_CIRCULAR_DEQUEUE_SCOPE,
    AQA_CIRCULAR_REUSE_SCOPE,
    AQA_COMPRESSION_REASONS_SCOPE,
    AQA_FUNCTIONAL_BASE_SCOPE,
    AQA_FUNCTIONAL_PATTERN_SCOPE,
    AQA_FUNCTIONAL_PURITY_SCOPE,
    AQA_FUNCTIONAL_RESULT_SCOPE,
    AQA_GRAPH_TREE_CONTRAST_SCOPE,
    AQA_HASH_LOAD_SCOPE,
    AQA_IPV4_APPROACHES_SCOPE,
    AQA_LANGUAGE_LEVELS_SCOPE,
    AQA_LEGAL_SCENARIO_SCOPE,
    AQA_LINEAR_PROBING_SCOPE,
    AQA_LOSSLESS_CONSEQUENCE_SCOPE,
    AQA_PAPER_ONE_ALGORITHM_WORKLOADS,
    AQA_PAPER_ONE_CYCLE_SCOPE,
    AQA_PAPER_ONE_FSM_DETERMINISM_SCOPE,
    AQA_PAPER_ONE_FSM_TRANSITIONS_SCOPE,
    AQA_PARTIAL_APPLICATION_SCOPE,
    AQA_QUEUE_STACK_REVERSE_SCOPE,
    AQA_QUEUE_STORAGE_COMPARE_SCOPE,
    AQA_RECURSIVE_CALLS_SCOPE,
    AQA_RECURSIVE_TRACE_SCOPE,
    AQA_SOFTWARE_CLASSIFICATION_SCOPE,
    AQA_SOFTWARE_PURPOSE_SCOPE,
    aqa_lossless_credit_matches,
    aqa_paper_one_cycle_credit_matches,
    aqa_published_adjacency_rows,
    aqa_published_recursive_calls,
    aqa_software_classification_credit_matches,
    aqa_structure_credit_matches,
    aqa_tree_traversal_credit_matches,
    solve_computer_science_contract,
)
from Backend.Core.subjects.economics_contracts import (
    AQA_ECONOMICS_DIAGRAM_SCOPE,
    AQA_ECONOMICS_DISCUSSION_SCOPE,
    AQA_ECONOMICS_EVALUATION_SCOPE,
    AQA_ECONOMICS_EXTRACT_SCOPE,
    AQA_ECONOMICS_INVESTMENT_RECOMMENDATION_SCOPE,
    AQA_ECONOMICS_MULTIPLIER_EXPLANATION_SCOPE,
    AQA_ECONOMICS_MULTIPLIER_INVESTIGATION_SCOPE,
    AQA_ECONOMICS_THEORY_SCOPE,
    OCR_ACTIVITY_COMPARISON_SCOPE,
    OCR_AUTOMATIC_STABILISER_SCOPE,
    OCR_CIRCULAR_FLOW_SCOPE,
    OCR_ECONOMICS_ACTIVITY_EVALUATION_SCOPE,
    OCR_ECONOMICS_FIGURE_RELATIONSHIP_SCOPE,
    OCR_ECONOMICS_IDENTIFICATION_SCOPE,
    OCR_ECONOMICS_POLICY_EVALUATION_PROMPT,
    OCR_ECONOMICS_POLICY_EVALUATION_SCOPE,
    OCR_ECONOMICS_TABLE_RELATIONSHIP_SCOPE,
    OCR_ELASTICITY_SPENDING_SCOPE,
    OCR_INCOME_ELASTICITY_SCOPE,
    OCR_INTEREST_RATE_SCOPE,
    OCR_INVESTMENT_CHANGE_SCOPE,
    OCR_MARGINAL_COST_SCOPE,
    OCR_MARKET_COST_DIAGRAM_SCOPE,
    OCR_MONOPSONY_SCOPE,
    OCR_POLLUTION_OUTPUT_SCOPE,
    OCR_PROFIT_COMPARISON_SCOPE,
    OCR_RESOURCE_TRANSFER_SCOPE,
    OCR_SPECIALISATION_SCOPE,
    OCR_TRADE_ADJUSTMENT_SCOPE,
    OCR_TRADE_ELASTICITY_SCOPE,
    OCR_VALUE_JUDGEMENT_SCOPE,
    aqa_economics_diagram,
    aqa_economics_discussion_steps,
    aqa_economics_extract_steps,
    aqa_economics_investment_recommendation_steps,
    aqa_economics_multiplier_explanation_steps,
    aqa_economics_multiplier_investigation_steps,
    aqa_economics_theory_evaluation_steps,
    aqa_economics_theory_steps,
    ocr_automatic_stabiliser_work,
    ocr_circular_flow_work,
    ocr_economics_activity_work,
    ocr_economics_identification_work,
    ocr_economics_policy_evaluation_work,
    ocr_economics_relationship_work,
    ocr_elasticity_spending_work,
    ocr_income_elasticity_work,
    ocr_interest_rate_work,
    ocr_investment_change_work,
    ocr_marginal_cost_work,
    ocr_market_cost_diagram_work,
    ocr_monopsony_work,
    ocr_pollution_output_work,
    ocr_profit_comparison_work,
    ocr_resource_transfer_work,
    ocr_specialisation_work,
    ocr_trade_adjustment_work,
    ocr_trade_elasticity_work,
    ocr_value_judgement_work,
    solve_aqa_economics_concept_choice,
    solve_economics_contract,
)
from Backend.Core.subjects.edexcel_source_reasoning import (
    printed_reasoning,
)
from Backend.Core.subjects.ocr_algorithm_tasks import (
    OCR_BOUNDARY_CODE_ID,
    OCR_BOUNDARY_PROMPT,
    OCR_BOUNDARY_PROMPT_V1,
    OCR_BOUNDARY_SCOPE,
    OCR_CYCLE_PROMPT,
    OCR_CYCLE_SCOPE,
    OCR_CYCLE_STEPS,
    OCR_FIRST_ABOVE_PROMPT,
    OCR_FIRST_ABOVE_SCOPE,
    OCR_MATCH_SUMMARY_PROMPT,
    OCR_MATCH_SUMMARY_SCOPE,
    boundary_credit,
    first_above_solution,
    match_summary_solution,
)
from Backend.Core.subjects.ocr_analysis_tasks import (
    ANALYSIS_SCOPES,
    ANALYSIS_TASKS,
    worked_analysis,
)
from Backend.Core.subjects.ocr_case_discussion import (
    DISCUSSION_CASE_ID,
    worked_discussion_case,
)
from Backend.Core.subjects.ocr_macro_essays import (
    OCR_ECONOMICS_ESSAY_SCOPES,
    ocr_economics_essay_for_prompt,
)
from Backend.Core.subjects.ocr_programming_recall import (
    OCR_CONSTRUCT_EXAMPLE_SCOPE,
    OCR_SUBROUTINE_PAIR_SCOPE,
)
from Backend.Core.subjects.ocr_structure_recall import (
    OCR_ALGORITHM_RECALL_SCOPE,
    OCR_STRUCTURE_RECALL_SCOPE,
)
from Backend.Core.subjects.selected_response import (
    choice_identity,
    numeric_choice_identity,
    solve_business_concept_choice,
    solve_selected_response,
)
from Backend.Core.subjects.sql_contracts import SQLValidationResult

_without_answer_key = without_private_answer_keys


# Private durable record of one model-presented SQL attempt.
class SQLProgramAttemptAudit(BaseModel):
    model_config = ConfigDict(frozen=True)

    answer: str
    mark_points: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    validation_result: SQLValidationResult


# Exact raw-provider shape; semantic validation remains item-specific below.
class SolverResponseEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    steps: list[str]
    answer: str | dict[str, str]
    mark_points: list[str] | dict[str, str]
    evidence_ids: list[str]
    alternatives: list[str]
    partial_credit_boundaries: list[str]
    follow_through_rules: list[str]
    has_single_valid_choice: bool | None = None


class _OCRCaseDiscussionAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    approach: str
    user_risk: str
    alternative: str
    test_of_both_designs: str
    case_id: str


class _CompactWrittenSolverResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    steps: list[str] = Field(min_length=1, max_length=12)
    answer: str = Field(min_length=1)
    mark_points: list[str] = Field(min_length=1, max_length=12)
    evidence_ids: list[str]


class _CompactDefinitionSolverResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    meaning: str = Field(min_length=1, max_length=400)
    explanation: str = Field(min_length=1, max_length=400)


class _CompactChoiceSolverResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    choice: Literal["A", "B", "C", "D", "none", "multiple"]
    reason: str = Field(min_length=1)


class _BusinessRestructuringResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    hierarchy_mechanism: str = Field(min_length=1)
    hierarchy_response_time: Literal["shorter", "longer", "unchanged"]
    span_mechanism: str = Field(min_length=1)
    span_response_time: Literal["shorter", "longer", "unchanged"]


class _BusinessAnalysisRoute(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    mechanism: str = Field(min_length=1)
    business_consequence: str = Field(min_length=1)


class _BusinessAnalysisResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    routes: list[_BusinessAnalysisRoute] = Field(min_length=2, max_length=2)


class _EconomicsExtractResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    extract_quote: str
    mechanism: str
    consequence: str


class _AccountingAssessmentResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    usefulness: str
    limitation: str
    judgement: str


class _AccountingSystemRecommendation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    choice: Literal["current records", "bookkeeper", "cloud system"]
    reason: str = Field(min_length=1)
    condition_for_changing: str = Field(min_length=1)


class _ShareholderAssessmentResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    recommendation: Literal["retain", "sell"]
    reason: str
    condition_for_changing: str


class CanonicalSolution(BaseModel):
    model_config = ConfigDict(frozen=True)

    item_id: str
    answer: str
    steps: list[str] = Field(default_factory=list)
    mark_points: list[str] = Field(default_factory=list)
    mark_points_exhaustive: bool = True
    assessment_objectives: dict[str, int] = Field(default_factory=dict)
    alternatives: list[str] = Field(default_factory=list)
    partial_credit_boundaries: list[str] = Field(default_factory=list)
    follow_through_rules: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    numeric_results: dict[str, float] = Field(default_factory=dict)
    solver_context_fields: list[str] = Field(default_factory=list)
    response_slots: list[str] = Field(default_factory=list)
    answer_slots: dict[str, str] = Field(default_factory=dict)
    integrity_version: str = "legacy-unverified"
    solution_source: str = "legacy-unverified"
    verified_scope: str = "none"
    examiner_expectations: list[str] = Field(default_factory=list)
    numeric_checks: list[CheckedNumericOutput] = Field(default_factory=list)
    text_checks: list[CheckedTextOutput] = Field(default_factory=list)
    is_choice: bool = False
    unverified_model_working: dict[str, Any] = Field(default_factory=dict)
    credit_policy_version: str = "legacy-unverified"
    credit_rules: list[CreditRule] = Field(default_factory=list)
    advisory_issues: list[str] = Field(default_factory=list)
    open_credit_contract: dict[str, Any] = Field(default_factory=dict)
    program_validation_version: str = "legacy-unverified"
    program_validation_scope: str = "none"
    source_intent_sha256: str = ""
    program_first_failure: SQLProgramAttemptAudit | None = None


class ReconciliationIssue(BaseModel):
    model_config = ConfigDict(frozen=True)

    field: str
    message: str


class ReconciliationResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    passed: bool
    issues: list[ReconciliationIssue] = Field(default_factory=list)


# Solve an item in a context that deliberately excludes its draft scheme.
class IndependentSolver:
    def __init__(
        self, client: SolverClient | None = None, *, compact_written: bool = False
    ) -> None:
        self.client = client
        self.compact_written = compact_written

    def solve(
        self,
        item: Any,
        sources: Sequence[EvidenceRecord],
        *,
        correction_findings: Sequence[dict[str, Any]] | None = None,
    ) -> CanonicalSolution:
        result = self._solve(item, sources, correction_findings=correction_findings)
        if result is None:
            raise ValueError("independent solver returned no solution")
        return result

    def solve_if_deterministic(
        self, item: Any, sources: Sequence[EvidenceRecord]
    ) -> CanonicalSolution | None:
        """Check supported local contracts without falling back to a model."""
        return self._solve(item, sources, deterministic_only=True)

    def _solve(
        self,
        item: Any,
        sources: Sequence[EvidenceRecord],
        *,
        correction_findings: Sequence[dict[str, Any]] | None = None,
        deterministic_only: bool = False,
    ) -> CanonicalSolution | None:
        raw_item = _as_mapping(item)
        item_id = str(
            raw_item.get("id")
            or raw_item.get("rule_id")
            or raw_item.get("number")
            or "unknown"
        )
        context = dict(raw_item.get("authoring_context") or {})
        policy = objective_policy_for(
            str(raw_item.get("subject", "")),
            str(context.get("objective_subject", "")),
            "computer science" if context.get("cs_input_contract") else "",
        )
        policy.validate(raw_item)
        allowed_source_ids = {source.id for source in sources}
        solver_item = _without_answer_key(raw_item)
        derived_context = derive_accounting_open_response_context(raw_item)
        if derived_context is not None:
            solver_item.setdefault("authoring_context", {})[
                "independently_derived_context"
            ] = derived_context
        response_slots = raw_item.get("response_slots") or []
        if (
            not isinstance(response_slots, list)
            or any(
                not isinstance(slot, str) or not slot.strip() for slot in response_slots
            )
            or len(set(response_slots)) != len(response_slots)
        ):
            raise ValueError(f"{item_id} invalid closed response slot contract")
        choices = raw_item.get("choices")
        if (
            raw_item.get("kind") == "multiple_choice"
            and isinstance(choices, list)
            and "selected_response_contract" not in context
            and all(isinstance(choice, str) for choice in choices)
            and len({choice_identity(choice) for choice in choices}) != len(choices)
        ):
            raise ValueError(f"{item_id} requires distinct choices")

        deterministic = _solve_from_public_inputs(
            item_id, raw_item, solver_item, sources
        )
        # Explicit calculation contracts override a subject result, but only
        # after the subject's own source constraints have been checked.
        calculated = _solve_declared_calculations(item_id, context)
        if calculated is not None:
            deterministic = calculated
        if deterministic is None and deterministic_only:
            return None
        if deterministic and isinstance(deterministic.get("answer"), dict):
            response_slots = list(deterministic["answer"])
        elif not response_slots and _requires_numeric_contract(raw_item):
            raise ValueError(f"{item_id} unsupported closed numeric output contract")
        result: dict[str, Any] = deterministic or {}
        if deterministic is None and self.client is not None:
            compact_written = _can_use_compact_written(
                self.compact_written,
                solver_item,
                context,
                response_slots,
                correction_findings,
                derived_context,
            )
            raw_result = _request_independent_solution(
                self.client,
                item_id,
                solver_item,
                sources,
                response_slots,
                compact_written=compact_written,
                derived_context=derived_context,
                correction_findings=correction_findings,
                sql_contract_present=context.get("sql_answer_contract") is not None,
            )
            result = _validated_model_response(
                self.client,
                item_id,
                raw_item,
                raw_result,
                response_slots,
                compact_written,
            )
        return _canonical_solution(
            item_id,
            raw_item,
            context,
            solver_item,
            response_slots,
            allowed_source_ids,
            result,
            deterministic=bool(deterministic),
        )


def _solve_from_public_inputs(
    item_id: str,
    raw_item: dict[str, Any],
    solver_item: dict[str, Any],
    sources: Sequence[EvidenceRecord],
) -> dict[str, Any] | None:
    subject_result = _deterministic_subject_solution(raw_item)
    if subject_result is not None:
        return subject_result
    if edexcel := printed_reasoning(solver_item):
        if (
            len(sources) != 1
            or sources[0].id != edexcel.evidence_id
            or json.loads(sources[0].text) != solver_item["stimulus"]
        ):
            raise ValueError(
                f"{item_id} Edexcel evidence differs from the printed source"
            )
        answer = edexcel.answer or " ".join(edexcel.steps)
        return {
            "answer": answer,
            "steps": edexcel.steps,
            "mark_points": [answer] if edexcel.answer is not None else edexcel.steps,
            "evidence_ids": [edexcel.evidence_id],
            "verified_scope": edexcel.scope,
        }

    fixed = _solve_fixed_computing(item_id, raw_item, solver_item, sources)
    if fixed is not None:
        return fixed
    subject = raw_item.get("subject")
    if subject == "business_aqa":
        business = _solve_business_case(solver_item, sources)
        if business is not None:
            return business
    if subject == "economics_aqa":
        economics = (
            solve_aqa_economics_concept_choice(solver_item)
            if solver_item.get("choices")
            else _solve_aqa_economics_case(raw_item["prompt"], sources)
        )
        if economics is not None:
            return economics

    # Diagram and index questions can also arrive without a subject label.
    return _solve_printed_economics(item_id, raw_item, solver_item, sources)


def _solve_fixed_computing(
    item_id: str,
    raw_item: dict[str, Any],
    solver_item: dict[str, Any],
    sources: Sequence[EvidenceRecord],
) -> dict[str, Any] | None:
    if (
        raw_item.get("subject") == "computer_science_ocr"
        and len(sources) == 1
        and sources[0].id == DISCUSSION_CASE_ID
        and (
            discussion := worked_discussion_case(
                str(solver_item.get("prompt")), sources[0].text
            )
        )
    ):
        scope, example = discussion
        return {
            "answer": " ".join(example),
            "steps": example,
            "mark_points": example,
            "evidence_ids": [DISCUSSION_CASE_ID],
            "verified_scope": scope,
        }
    if analysis := ANALYSIS_TASKS.get(str(solver_item.get("prompt"))):
        if (
            sources
            or solver_item.get("marks") != analysis.marks
            or solver_item.get("kind") != analysis.kind
        ):
            raise ValueError(
                f"{item_id} fixed analysis must use its printed conditions and mark allocation"
            )
        return {
            "answer": worked_analysis(analysis),
            "steps": list(analysis.steps or analysis.points),
            "mark_points": list(analysis.points),
            "verified_scope": analysis.scope,
        }
    if solver_item.get("prompt") in (OCR_BOUNDARY_PROMPT, OCR_BOUNDARY_PROMPT_V1):
        if len(sources) != 1 or sources[0].id != OCR_BOUNDARY_CODE_ID:
            raise ValueError(f"{item_id} requires the printed strict-threshold code")
        steps = boundary_credit(sources[0].text)
        return {
            "answer": " ".join(steps),
            "steps": steps,
            "mark_points": steps,
            "evidence_ids": [OCR_BOUNDARY_CODE_ID],
            "verified_scope": OCR_BOUNDARY_SCOPE,
        }
    if solver_item.get("prompt") in {
        OCR_FIRST_ABOVE_PROMPT,
        OCR_MATCH_SUMMARY_PROMPT,
    }:
        if sources:
            raise ValueError(f"{item_id} search must use its parameters as inputs")
        first_match = solver_item["prompt"] == OCR_FIRST_ABOVE_PROMPT
        answer, steps = (
            first_above_solution() if first_match else match_summary_solution()
        )
        return {
            "answer": answer,
            "steps": steps,
            "mark_points": steps[1:],
            "verified_scope": OCR_FIRST_ABOVE_SCOPE
            if first_match
            else OCR_MATCH_SUMMARY_SCOPE,
        }
    if solver_item.get("prompt") == OCR_CYCLE_PROMPT:
        if sources:
            raise ValueError(
                f"{item_id} cycle analysis must use its printed conditions"
            )
        return {
            "answer": (
                "On a path A → B → C → A, a late visited update has not happened "
                "for A when the final edge is explored. Recursion can enter A again "
                "and repeat the cycle. Marking each vertex on entry means the check "
                "rejects A at the final edge and breaks the repetition."
            ),
            "steps": list(OCR_CYCLE_STEPS),
            "mark_points": list(OCR_CYCLE_STEPS),
            "verified_scope": OCR_CYCLE_SCOPE,
        }

    return None


def _solve_business_case(
    solver_item: dict[str, Any], sources: Sequence[EvidenceRecord]
) -> dict[str, Any] | None:
    choice = solve_business_concept_choice(solver_item)
    if choice is not None:
        return choice
    if (
        len(sources) == 1
        and (solver_item.get("kind"), solver_item.get("command_word"))
        in {
            ("analysis", "Explain"),
            ("analysis", "Analyse"),
            ("extended_response", "Evaluate"),
        }
        and (
            work := business_case_work(
                solver_item["prompt"],
                {sources[0].id: sources[0].text},
                solver_item["marks"],
            )
        )
        is not None
    ):
        scope, reference, steps = work
        return {
            "answer": " ".join(steps),
            "steps": steps,
            "mark_points": steps,
            "evidence_ids": [reference],
            "verified_scope": scope,
        }
    if not sources and (analysis_work := business_analysis_work(solver_item)):
        scope, steps = analysis_work
        return {
            "answer": " ".join(steps),
            "steps": steps,
            "mark_points": steps[1::2],
            "verified_scope": scope,
        }

    return None


def _solve_inverse_indices(
    prompt: str, sources: Sequence[EvidenceRecord]
) -> dict[str, Any]:
    """Compare directions in the printed figure without consulting the proposed key."""
    charts = [source.text for source in sources if source.id == "Figure 2.1"]
    try:
        (chart,) = charts
        figure = json.loads(chart)
        first, second = figure["series"]
        if not all(
            isinstance(values, list)
            for values in (figure["labels"], first["values"], second["values"])
        ):
            raise ValueError("Expected printed lists")
        start, end = figure["labels"][:2]
        left, right = first["label"].lower(), second["label"].lower()
        a, b = first["values"][:2]
        c, d = second["values"][:2]
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise ValueError("Expected two series and dates in Figure 2.1") from exc
    if (
        figure.get("number") != "2.1"
        or not left
        or not right
        or left == right
        or start == end
        or not all(
            type(x) in (int, float) and Decimal(str(x)).is_finite()
            for x in (a, b, c, d)
        )
        or prompt
        != (
            "Identify what an inverse relationship means. "
            f"Using Figure 2.1, state whether the {left} and the {right} show this relationship from {start} to {end}. "
            "Support your answer with figures for both indices."
        )
    ):
        raise ValueError("Inverse relationship question does not match Figure 2.1")
    a, b, c, d = (Decimal(str(x)) for x in (a, b, c, d))
    opposite = (a < b and c > d) or (a > b and c < d)
    definition = "An inverse relationship means one variable rises as the other falls."
    conclusion = "show" if opposite else "do not show"
    application = (
        f"From {start} to {end}, the {left} moved from {a:g} to {b:g} "
        f"({b - a:+g} index points) and the {right} from {c:g} to {d:g} "
        f"({d - c:+g} index points). These changes {conclusion} an inverse relationship."
    )
    return {
        "answer": f"{definition} {application}",
        "steps": [definition, application],
        "mark_points": [definition, application],
        "evidence_ids": ["Figure 2.1"],
        "verified_scope": "ocr-inverse-index-directions-v1",
    }


def _solve_printed_economics(
    item_id: str,
    raw_item: dict[str, Any],
    solver_item: dict[str, Any],
    sources: Sequence[EvidenceRecord],
) -> dict[str, Any] | None:
    if raw_item.get("rule_id") == "extract_2_identify":
        if (
            raw_item.get("kind"),
            raw_item.get("marks"),
            raw_item.get("source_references"),
        ) != ("short_answer", 2, ["Extract 2", "Figure 2.1"]):
            raise ValueError("Expected the two-mark Extract 2 question and Figure 2.1")
        return _solve_inverse_indices(solver_item["prompt"], sources)
    if diagram_work := ocr_market_cost_diagram_work(
        solver_item.get("prompt") or "",
        [source.text for source in sources if source.id == "Extract 1"],
    ):
        if (solver_item.get("kind"), solver_item.get("marks")) != (
            "diagram_analysis",
            4,
        ):
            raise ValueError(f"{item_id} changed the OCR market diagram tariff")
        steps, credit = diagram_work
        return {
            "answer": " ".join(steps),
            "steps": steps,
            "mark_points": credit,
            "evidence_ids": ["Extract 1"],
            "verified_scope": OCR_MARKET_COST_DIAGRAM_SCOPE,
        }
    if (raw_item.get("rule_id"), raw_item.get("kind"), raw_item.get("marks")) == (
        "comparison",
        "data_response",
        2,
    ) and str(solver_item.get("prompt", "")).startswith(
        "Using Figure 1, compare the activity index in "
    ):
        charts = [source.text for source in sources if source.id == "Figure 1"]
        comparison = (
            ocr_economics_relationship_work(
                solver_item["prompt"], "Figure 1", charts[0]
            )
            if len(charts) == 1
            else None
        )
        if comparison is None or comparison[0] != OCR_ACTIVITY_COMPARISON_SCOPE:
            raise ValueError(f"{item_id} requires the named printed activity indices")
        scope, steps, credit = comparison
        return {
            "answer": " ".join(steps),
            "steps": steps,
            "mark_points": credit,
            "evidence_ids": ["Figure 1"],
            "verified_scope": scope,
        }

    if raw_item.get("subject") == "economics_ocr":
        return _solve_ocr_economics(item_id, solver_item, sources)
    return None


def _solve_ocr_economics(
    item_id: str, solver_item: dict[str, Any], sources: Sequence[EvidenceRecord]
) -> dict[str, Any] | None:
    identification = ocr_economics_identification_work(
        solver_item["prompt"],
        [source.text for source in sources if source.id == "Extract 1"],
    )
    specialisation = (
        ocr_specialisation_work(solver_item["prompt"])
        if not sources and solver_item.get("marks") == 2
        else None
    )
    if specialisation is not None:
        return {
            "answer": " ".join(specialisation),
            "steps": specialisation,
            "mark_points": specialisation,
            "verified_scope": OCR_SPECIALISATION_SCOPE,
        }
    if identification is not None:
        steps, credit = identification
        return {
            "answer": " ".join(steps),
            "steps": steps,
            "mark_points": credit,
            "evidence_ids": ["Extract 1"],
            "verified_scope": OCR_ECONOMICS_IDENTIFICATION_SCOPE,
        }
    if solver_item["prompt"] == OCR_ECONOMICS_POLICY_EVALUATION_PROMPT:
        if len(sources) != 1 or sources[0].id != "Extract 1":
            raise ValueError(f"{item_id} requires the printed policy proposal")
        steps = ocr_economics_policy_evaluation_work(sources[0].text)
        return {
            "answer": " ".join(steps),
            "steps": steps,
            "mark_points": steps[1:],
            "evidence_ids": ["Extract 1"],
            "verified_scope": OCR_ECONOMICS_POLICY_EVALUATION_SCOPE,
        }
    if [source.id for source in sources] == ["Extract 2", "Extract 3"] and (
        activity_steps := ocr_economics_activity_work(
            solver_item["prompt"], [source.text for source in sources]
        )
    ) is not None:
        return {
            "answer": " ".join(activity_steps),
            "steps": activity_steps,
            "mark_points": activity_steps[1:],
            "evidence_ids": ["Extract 2", "Extract 3"],
            "verified_scope": OCR_ECONOMICS_ACTIVITY_EVALUATION_SCOPE,
        }
    if (
        not sources
        and solver_item.get("kind") == "essay"
        and (essay := ocr_economics_essay_for_prompt(solver_item["prompt"])) is not None
    ):
        steps = list(essay.work)
        return {
            "answer": " ".join(steps),
            "steps": steps,
            "mark_points": steps,
            "verified_scope": essay.scope,
        }
    if len(sources) == 1 and solver_item.get("kind") == "data_response":
        source = sources[0]
        relationship = ocr_economics_relationship_work(
            solver_item["prompt"], source.id, source.text
        )
        if relationship is not None:
            scope, steps, credit = relationship
            return {
                "answer": " ".join(steps),
                "steps": steps,
                "mark_points": credit,
                "evidence_ids": [source.id],
                "verified_scope": scope,
            }

    return None


def _solve_declared_calculations(
    item_id: str, context: dict[str, Any]
) -> dict[str, Any] | None:
    expression = context.get("calculation_expression")
    variables = context.get("calculation_variables")
    expressions = context.get("calculation_expressions")
    if expression is None and variables is None and expressions is None:
        return None
    if not isinstance(variables, dict):
        raise ValueError(f"{item_id} incomplete numeric expression contract")
    if expressions is None:
        output = NumericOutput.model_validate(context.get("calculation_output"))
        outputs = [output]
        expressions = {output.role: expression}
    else:
        outputs = [
            NumericOutput.model_validate(raw)
            for raw in context.get("calculation_outputs", [])
        ]
    if (
        not isinstance(expressions, dict)
        or set(expressions) != {output.role for output in outputs}
        or len(expressions) != len(outputs)
        or not outputs
    ):
        raise ValueError(f"{item_id} incomplete numeric output contract")
    units = context.get("calculation_input_units")
    if (
        not isinstance(units, dict)
        or set(units) != set(variables)
        or not all(isinstance(unit, str) and unit.strip() for unit in units.values())
    ):
        raise ValueError(f"{item_id} numeric input units contract is incomplete")
    values: dict[str, Decimal | int | float] = {}
    steps = []
    for role, expr in expressions.items():
        if not isinstance(expr, str):
            raise ValueError(f"{item_id} invalid numeric expression contract")
        value = _safe_calculate(expr, {**variables, **values})
        # The published numeric record stores a float alongside the exact check.
        if value and float(value) == 0:
            raise ValueError(f"{item_id} numeric output underflows at role {role}")
        values[role] = value
        steps.append(f"Evaluate {expr} from candidate inputs for {role}.")
    return numeric_result(
        values,
        outputs,
        steps,
    )


def _can_use_compact_written(
    enabled: bool,
    solver_item: dict[str, Any],
    context: dict[str, Any],
    response_slots: list[str],
    correction_findings: Sequence[dict[str, Any]] | None,
    derived_context: dict[str, Any] | None,
) -> bool:
    return (
        enabled
        and not response_slots
        and not solver_item.get("choices")
        and not correction_findings
        and derived_context is None
        and not any(
            value for key, value in context.items() if key != "expected_answer_form"
        )
        and re.match(
            r"(?i)^discuss\b"
            if solver_item.get("subject") == "computer_science_ocr"
            else r"(?i)^(?:describe|explain|state|outline|compare|analyse)\b",
            str(solver_item.get("prompt", "")),
        )
        is not None
    )


def _request_independent_solution(
    client: SolverClient,
    item_id: str,
    solver_item: dict[str, Any],
    sources: Sequence[EvidenceRecord],
    response_slots: list[str],
    *,
    compact_written: bool,
    derived_context: dict[str, Any] | None,
    correction_findings: Sequence[dict[str, Any]] | None,
    sql_contract_present: bool,
) -> dict[str, object]:
    """Only the answer-free projection may reach a provider."""
    compact_local = getattr(client, "compact_local_ollama", False) is True
    linked_facts = (
        linked_accounting_assessment_facts(solver_item)
        if compact_local and not sources
        else None
    )
    if linked_facts:
        rule = solver_item["rule_id"]
        if rule == "decision_1":
            return _generate_accounting_system_assessment(client, item_id, linked_facts)
        if rule == "decision_2":
            return _generate_shareholder_assessment(client, item_id, linked_facts)
        return _generate_linked_accounting_assessment(
            client, item_id, rule, linked_facts
        )
    if derived_context is not None and compact_local and not sources:
        return _generate_employee_assessment(
            client,
            solver_item["prompt"],
            derived_context["required_numeric_evidence"],
        )
    if compact_written:
        return _generate_compact_written_solution(client, solver_item, sources, item_id)
    if (
        compact_local
        and solver_item.get("subject") in {"business_aqa", "economics_ocr"}
        and (solver_item.get("kind"), solver_item.get("marks"))
        == ("multiple_choice", 1)
        and len(solver_item.get("choices", [])) == 4
        and not (sources or response_slots or correction_findings)
    ):
        return _generate_compact_choice_solution(client, solver_item)
    return _generate_solver_response(
        client,
        build_solver_prompt(
            solver_item,
            sources,
            response_slots,
            correction_findings=correction_findings,
            sql_contract_present=sql_contract_present,
        ),
        item_id=item_id,
        derived_context=derived_context,
        output_contract=solver_output_contract(solver_item, response_slots, sources),
    )


def _validated_model_response(
    client: SolverClient,
    item_id: str,
    raw_item: dict[str, Any],
    raw_result: dict[str, object],
    response_slots: list[str],
    compact_written: bool,
) -> dict[str, Any]:
    is_model_choice = (
        raw_item.get("kind") == "multiple_choice"
        and isinstance(raw_item.get("choices"), list)
        and bool(raw_item["choices"])
        and not response_slots
    )
    choice_validity = raw_result.get("has_single_valid_choice")
    if is_model_choice:
        # Old generate_json-only doubles predate this field. Real typed
        # providers must report validity, not pick a forced wrong option.
        typed_client = callable(getattr(type(client), "generate_request", None))
        if "has_single_valid_choice" in raw_result or typed_client:
            if type(choice_validity) is not bool:
                raise ValueError(
                    f"{item_id} solver requires a Boolean choice-validity result"
                )
            if not choice_validity:
                raise ValueError(
                    f"{item_id} independent solver found no single valid choice"
                )
    elif "has_single_valid_choice" in raw_result:
        raise ValueError(
            f"{item_id} choice-validity result requires a multiple-choice item"
        )
    try:
        envelope = SolverResponseEnvelope.model_validate(raw_result, strict=True)
    except ValidationError as error:
        raise ValueError(
            f"{item_id} returned an invalid solver response envelope"
        ) from error
    if response_slots:
        valid_shape = isinstance(envelope.answer, dict) and isinstance(
            envelope.mark_points, dict
        )
    else:
        valid_shape = isinstance(envelope.answer, str) and isinstance(
            envelope.mark_points, list
        )
    if not valid_shape:
        raise ValueError(f"{item_id} returned an invalid solver response envelope")
    if compact_written:
        _validate_compact_written_response(envelope, item_id)
    if is_model_choice and raw_item.get("marks") == 1 and envelope.alternatives:
        raise ValueError(f"{item_id} one-mark choice alternatives must be empty")
    return envelope.model_dump()


def _canonical_answer(
    item_id: str,
    raw_item: dict[str, Any],
    result: dict[str, Any],
    response_slots: list[str],
) -> tuple[str, dict[str, str]]:
    answer_slots: dict[str, str] = {}
    if response_slots:
        for field in ("answer", "mark_points"):
            slot_values = result.get(field)
            if (
                not isinstance(slot_values, dict)
                or set(slot_values) != set(response_slots)
                or any(
                    not isinstance(value, str) or not value.strip()
                    for value in slot_values.values()
                )
            ):
                raise ValueError(
                    f"{item_id} closed response {field} must fill every slot exactly once"
                )
        answer_slots = {slot: result["answer"][slot].strip() for slot in response_slots}
        if any(
            not _closed_slot_equal(
                slot, answer_slots[slot], result["mark_points"][slot]
            )
            for slot in response_slots
        ):
            raise ValueError(
                f"{item_id} closed response answer and mark_points contradict"
            )
    answer = (
        json.dumps(answer_slots, ensure_ascii=False)
        if response_slots
        else str(result.get("answer", "")).strip()
    )
    choices = raw_item.get("choices")
    if (
        raw_item.get("kind") == "multiple_choice"
        and isinstance(choices, list)
        and not response_slots
    ):
        answer = _normalise_choice_answer(answer, choices)
        points = result.get("mark_points")
        if (
            answer not in choices
            or not isinstance(points, list)
            or len(points) != 1
            or not isinstance(points[0], str)
            or _normalise_choice_answer(points[0], choices) != answer
        ):
            raise ValueError(
                f"{item_id} closed response choice and mark_points must name the same single option"
            )
    if not answer:
        raise ValueError(f"{item_id} independent solver returned no answer")
    return answer, answer_slots


def _canonical_solution(
    item_id: str,
    raw_item: dict[str, Any],
    context: dict[str, Any],
    solver_item: dict[str, Any],
    response_slots: list[str],
    allowed_source_ids: set[str],
    result: dict[str, Any],
    *,
    deterministic: bool,
) -> CanonicalSolution:
    numeric_results: dict[str, float] = (
        dict(result.get("numeric_results") or {}) if deterministic else {}
    )

    evidence_ids = [
        evidence_id
        for evidence_id in _string_list(result.get("evidence_ids"))
        if evidence_id != item_id
    ]
    unavailable = set(evidence_ids) - allowed_source_ids
    if unavailable:
        raise ValueError(
            f"{item_id} canonical solution cites unavailable evidence: "
            f"{sorted(unavailable)}"
        )

    answer, answer_slots = _canonical_answer(item_id, raw_item, result, response_slots)
    is_single_mark_choice = (
        raw_item.get("kind") == "multiple_choice"
        and raw_item.get("marks") == 1
        and isinstance(raw_item.get("choices"), list)
    )
    declared_observable = _string_list(context.get("observable_mark_points"))
    observable = (
        []
        if response_slots
        else (
            [answer]
            if is_single_mark_choice
            else _string_list(result.get("mark_points"))
        )
    )
    answer_form = str(
        context.get("expected_answer_form", "constructed_response")
    ).casefold()
    fixed_answer = (
        bool(response_slots)
        or is_single_mark_choice
        or bool(numeric_results)
        or any(
            token in answer_form
            for token in ("calculation", "numeric", "exact", "choice", "closed")
        )
    )
    credit_rules, advisory_issues = collect_credit_rules(
        context, result, closed=fixed_answer, marks=int(raw_item.get("marks", 0))
    )

    def mandatory(field: str) -> list[str]:
        return [
            rule.text
            for rule in credit_rules
            if rule.kind == field and rule.origin != "model-advisory"
        ]

    return CanonicalSolution(
        item_id=item_id,
        answer=answer,
        steps=_string_list(result.get("steps")),
        mark_points=observable,
        mark_points_exhaustive=fixed_answer,
        examiner_expectations=declared_observable,
        assessment_objectives={
            str(key): int(value)
            for key, value in dict(raw_item.get("assessment_objectives") or {}).items()
        },
        alternatives=mandatory("alternatives"),
        partial_credit_boundaries=mandatory("partial_credit_boundaries"),
        follow_through_rules=mandatory("follow_through_rules"),
        credit_policy_version=CREDIT_POLICY_VERSION,
        credit_rules=credit_rules,
        advisory_issues=advisory_issues,
        open_credit_contract=context.get("open_credit_contract", {}),
        evidence_ids=evidence_ids,
        numeric_results=numeric_results,
        solver_context_fields=sorted(solver_item),
        response_slots=response_slots,
        answer_slots=answer_slots,
        integrity_version=NUMERIC_INTEGRITY_VERSION,
        solution_source="deterministic-candidate-inputs"
        if deterministic
        else "independent-model",
        verified_scope=result.get("verified_scope", "declared-numeric-outputs-only")
        if deterministic
        else "closed-slots"
        if response_slots
        else "semantic-review-only",
        numeric_checks=result.get("numeric_checks", []) if deterministic else [],
        text_checks=result.get("text_checks", []) if deterministic else [],
        is_choice=raw_item.get("kind") == "multiple_choice",
        unverified_model_working={
            key: result[key]
            for key in ("numeric_results", "calculation_details")
            if key in result
        }
        if not deterministic
        else {},
    )


# Repair missing public numeric evidence at the solver, not by rewriting the question.
def _solve_aqa_economics_case(
    prompt: str, sources: Sequence[EvidenceRecord]
) -> dict[str, Any] | None:
    ids = [source.id for source in sources]
    steps: list[str] | None
    if not ids:
        if evaluation := aqa_economics_theory_evaluation_steps(prompt):
            scope, steps = AQA_ECONOMICS_EVALUATION_SCOPE, evaluation
        else:
            scope, steps = (
                AQA_ECONOMICS_THEORY_SCOPE,
                aqa_economics_theory_steps(prompt),
            )
    elif ids == ["Extract A", "Extract B", "Extract C", "Extract D"]:
        scope, steps = (
            AQA_ECONOMICS_INVESTMENT_RECOMMENDATION_SCOPE,
            aqa_economics_investment_recommendation_steps(
                prompt, *(source.text for source in sources)
            ),
        )
    elif ids == ["Extract A", "Extract B"]:
        if explanation := aqa_economics_multiplier_explanation_steps(
            prompt, sources[0].text, sources[1].text
        ):
            scope, steps = AQA_ECONOMICS_MULTIPLIER_EXPLANATION_SCOPE, explanation
        else:
            scope, steps = (
                AQA_ECONOMICS_MULTIPLIER_INVESTIGATION_SCOPE,
                aqa_economics_multiplier_investigation_steps(
                    prompt, sources[0].text, sources[1].text
                ),
            )
    elif ids == ["Extract A", "Extract C"]:
        scope, steps = (
            AQA_ECONOMICS_DISCUSSION_SCOPE,
            aqa_economics_discussion_steps(prompt, sources[0].text, sources[1].text),
        )
    elif ids == ["Extract A"]:
        if diagram := aqa_economics_diagram(prompt, sources[0].text):
            scope, steps = AQA_ECONOMICS_DIAGRAM_SCOPE, diagram[1]
        else:
            scope, steps = (
                AQA_ECONOMICS_EXTRACT_SCOPE,
                aqa_economics_extract_steps(prompt, sources[0].text),
            )
    else:
        return None
    if not steps:
        return None
    return {
        "answer": " ".join(steps),
        "steps": steps,
        "mark_points": steps,
        "evidence_ids": ids,
        "verified_scope": scope,
    }


_PRINTED_ECONOMICS_RULES = (
    (
        "trade_adjustment",
        OCR_TRADE_ADJUSTMENT_SCOPE,
        ocr_trade_adjustment_work,
        "the trade balance must follow the printed demand assumptions",
    ),
    (
        "interest_rate_transmission",
        OCR_INTEREST_RATE_SCOPE,
        ocr_interest_rate_work,
        "the interest-rate answer must follow the printed lending assumptions",
    ),
    (
        "investment_scenario",
        OCR_INVESTMENT_CHANGE_SCOPE,
        ocr_investment_change_work,
        "the investment answer must follow the printed supply assumptions",
    ),
    (
        "market_structure_scenario",
        OCR_PROFIT_COMPARISON_SCOPE,
        ocr_profit_comparison_work,
        "the conditional profit answer must agree with the printed contributions",
    ),
)


_RETRIEVAL_RULES = {
    "trade_elasticity": (OCR_TRADE_ELASTICITY_SCOPE, ocr_trade_elasticity_work),
    "automatic_stabilisers": (
        OCR_AUTOMATIC_STABILISER_SCOPE,
        ocr_automatic_stabiliser_work,
    ),
    "circular_flow_withdrawals": (OCR_CIRCULAR_FLOW_SCOPE, ocr_circular_flow_work),
    "normative_positive": (OCR_VALUE_JUDGEMENT_SCOPE, ocr_value_judgement_work),
    "income_elasticity": (OCR_INCOME_ELASTICITY_SCOPE, ocr_income_elasticity_work),
}


def _choice_solution(scope: str, work: tuple[str, list[str]]) -> dict[str, Any]:
    answer, steps = work
    return {
        "answer": answer,
        "steps": steps,
        "mark_points": [answer],
        "verified_scope": scope,
    }


def _printed_economics_choice(item: dict[str, Any]) -> dict[str, Any] | None:
    """A declared rule must match the printed item, even if a model is available."""
    prompt = item.get("prompt")
    prompt = prompt if isinstance(prompt, str) else ""
    choices = item.get("choices", [])
    context = item.get("authoring_context") or {}
    multiple_choice = item.get("kind") == "multiple_choice"
    if multiple_choice and (work := ocr_pollution_output_work(prompt, choices)):
        return _choice_solution(OCR_POLLUTION_OUTPUT_SCOPE, work)

    for flag, scope, derive, error in _PRINTED_ECONOMICS_RULES:
        if context.get(flag):
            work = derive(prompt, choices)
            if work is None:
                raise ValueError(error)
            return _choice_solution(scope, work)

    if multiple_choice:
        if work := ocr_monopsony_work(prompt, choices):
            return _choice_solution(OCR_MONOPSONY_SCOPE, work)
        if work := ocr_marginal_cost_work(prompt, choices):
            return _choice_solution(OCR_MARGINAL_COST_SCOPE, work)

    if context.get("verify_elasticity_spending"):
        work = ocr_elasticity_spending_work(item.get("prompt") or "", choices)
        if work is None:
            raise ValueError(
                "The OCR elasticity question must use its printed changes and one consistent option"
            )
        return _choice_solution(OCR_ELASTICITY_SPENDING_SCOPE, work)

    competency = context.get("retrieval_competency")
    if competency in _RETRIEVAL_RULES:
        scope, explain = _RETRIEVAL_RULES[competency]
        judgement = explain(item.get("prompt") or "", choices)
        if judgement is None:
            raise ValueError("The OCR retrieval item must have one verified answer")
        answer, reason = judgement
        return _choice_solution(scope, (answer, [reason]))
    if multiple_choice and (
        work := ocr_resource_transfer_work(item.get("prompt") or "", choices)
    ):
        return _choice_solution(OCR_RESOURCE_TRANSFER_SCOPE, work)
    return None


def _deterministic_subject_solution(item: dict[str, Any]) -> dict[str, Any] | None:
    economics = _printed_economics_choice(item)
    if economics is not None:
        return economics
    result = solve_accounting_calculation(item)
    if result is None:
        result = solve_accounting_explanation(item)
    if result is None:
        result = solve_computer_science_contract(item)
    if result is None:
        result = solve_economics_contract(item)
    if result is None:
        result = solve_selected_response(item)
    return result


def _generate_solver_response(
    client: SolverClient,
    prompt: str,
    *,
    item_id: str,
    derived_context: dict[str, Any] | None,
    output_contract: OutputContract,
) -> dict[str, object]:
    required = (derived_context or {}).get("required_numeric_evidence", {})
    attempts: list[dict[str, Any]] = []
    correction = ""
    for _ in range(2 if required else 1):
        raw = request_json(client, make_request(prompt + correction, output_contract))
        if not required:
            return raw
        try:
            envelope = SolverResponseEnvelope.model_validate(raw, strict=True)
        except ValidationError:
            return raw  # Preserve the existing strict envelope rejection.
        if not isinstance(envelope.answer, str):
            return raw
        # Only these fields reach the separate content reviewer. Mark points alone
        # cannot complete an answer whose visible working omits the required facts.
        visible = " ".join([envelope.answer, *envelope.steps])
        numbers = _numbers(visible)
        missing = [
            role
            for role, value in required.items()
            if not any(
                math.isclose(number, value, rel_tol=0, abs_tol=0.005)
                for number in numbers
            )
        ]
        if not missing:
            return raw
        attempts.append(
            {
                "missing_roles": missing,
                "answer": envelope.answer,
                "steps": envelope.steps,
            }
        )
        correction = (
            "\nThe prior independent answer omitted required public numeric evidence. "
            "Use only the original public inputs and independently_derived_context. "
            "Include the missing figures in answer or steps and explain their relevance "
            "to the task. Do not change the question or infer a private marking key. "
            "Return the complete seven-field response again. "
            "PUBLIC_NUMERIC_EVIDENCE_FINDINGS="
            + json.dumps(missing, ensure_ascii=False)
        )
    raise GenerationEvidenceError(
        f"{item_id} independent answer omitted required public numeric evidence",
        details={
            "gate": "independent-solver-numeric-evidence",
            "item_id": item_id,
            "attempts": attempts,
        },
    )


# Retain finite route evidence, but fingerprint open text instead of logging it.
def solution_failure_evidence(
    solution: CanonicalSolution, issues: Sequence[ReconciliationIssue]
) -> dict[str, Any]:
    safe_slots = {}
    for slot, value in solution.answer_slots.items():
        is_route = slot == "route-in-order" and re.fullmatch(
            r"[A-Z](?:\s*(?:,|->|→|-)\s*[A-Z]){1,25}", value
        )
        is_edge_count = slot == "edges" and re.fullmatch(r"\d{1,3}", value)
        is_tree_parent = re.fullmatch(r"node-\d{1,3}-parent", slot) and (
            re.fullmatch(r"\d{1,3}", value)
            or value.casefold() in {"none", "no parent", "null"}
        )
        is_tree_side = re.fullmatch(
            r"node-\d{1,3}-side", slot
        ) and value.casefold() in {
            "left",
            "right",
            "root",
            "none",
            "neither",
            "null",
            "n/a",
        }
        if is_route or is_edge_count or is_tree_parent or is_tree_side:
            safe_slots[slot] = value
    return {
        "kind": "solution_reconciliation",
        "item_id": solution.item_id,
        "answer_sha256": hashlib.sha256(solution.answer.encode()).hexdigest(),
        "answer_slots": safe_slots,
        "issues": [
            {
                "field": issue.field,
                "detail_sha256": hashlib.sha256(issue.message.encode()).hexdigest(),
            }
            for issue in issues
        ],
    }


def _generate_linked_accounting_assessment(
    client: SolverClient, item_id: str, rule: str, facts: list[str]
) -> dict[str, object]:
    if rule == "partnership_3":
        instruction = (
            "Explain how written terms about profit sharing and goodwill could reduce disputes among these partners. "
            "Name one practical limitation of a written agreement. Give a balanced recommendation. "
            "Treat the rules as the partners' choices. Use no other amounts or legal assumptions."
        )
    else:
        instruction = (
            "Compare these costing methods for this product. Explain a possible effect on price at unchanged markup. "
            "Name one cost of switching or one missing piece of pricing evidence. Explain when switching would be worthwhile. "
            "Use no numbers in the response."
        )
    prompt = (
        instruction
        + " Give a full sentence in each of usefulness, limitation and judgement.\n\nCase facts:\n"
        + "\n".join(facts)
    )
    return _request_accounting_assessment(
        client, prompt, item_id, facts, set(_numbers(" ".join(facts)))
    )


def _generate_accounting_system_assessment(
    client: SolverClient, item_id: str, facts: list[str]
) -> dict[str, object]:
    tradeoffs = facts[3:]
    recommendation = _AccountingSystemRecommendation.model_validate(
        request_json(
            client,
            GenerationRequest(
                "Choose one recordkeeping approach from this case. Give a reason that compares "
                "its benefit with a cost or risk and a condition that could change your decision. "
                "Use only these verified comparisons. Give one short sentence per field.\n\n"
                + "\n".join(tradeoffs),
                "solver",
                _AccountingSystemRecommendation.model_json_schema(),
                temperature=0,
                output_budget=128,
            ),
        )
    )
    return _assemble_accounting_assessment(
        item_id,
        facts,
        [
            f"Choose {recommendation.choice}: {recommendation.reason} "
            f"{recommendation.condition_for_changing}",
        ],
        set(),
    )


def _generate_shareholder_assessment(
    client: SolverClient, item_id: str, facts: list[str]
) -> dict[str, object]:
    prompt = (
        "You hold shares in this company. Based on the supplied comparisons, choose retain or sell. "
        "In reason, explain the trade-off between income or financial risk and the potential benefit "
        "from expansion. In condition_for_changing, explain the circumstances or investor priority "
        "that would make the other choice sensible. Write a complete sentence for each explanation. "
        "Use only the supplied facts; future returns are uncertain.\n\nCase facts:\n"
        + "\n".join(facts)
    )
    response = _ShareholderAssessmentResponse.model_validate(
        request_json(
            client,
            GenerationRequest(
                prompt,
                "solver",
                _ShareholderAssessmentResponse.model_json_schema(),
                temperature=0,
                output_budget=512,
            ),
        )
    )
    if not response.reason.strip():
        raise ValueError(f"{item_id} returned incomplete judgement evidence")
    return _assemble_accounting_assessment(
        item_id,
        facts,
        [
            f"Recommendation: {response.recommendation}. {response.reason}",
            response.condition_for_changing,
        ],
        set(_numbers(" ".join(facts))),
    )


def _generate_employee_assessment(
    client: SolverClient, stem: str, amounts: dict[str, float]
) -> dict[str, object]:
    facts = accounting_employee_facts(amounts)
    prompt = (
        "You are an employee reading your employer's annual income statement and considering whether "
        "the business can afford to raise pay or maintain jobs. Assess the usefulness of the statement. "
        "State what its reported profitability suggests, what other company financial information you "
        "would ask for, and how far you could rely on the statement alone. Explain why for each. "
        "Do not invent company facts or repeat figures.\n\n"
        f"Printed question: {stem}\n"
        + " ".join(facts)
        + " No cash balance or cash forecast is printed."
    )
    return _request_accounting_assessment(
        client, prompt, "company_adjustment", facts, set(amounts.values())
    )


def _request_accounting_assessment(
    client: SolverClient,
    prompt: str,
    item_id: str,
    facts: list[str],
    allowed_figures: set[float],
) -> dict[str, object]:
    response = _AccountingAssessmentResponse.model_validate(
        request_json(
            client,
            GenerationRequest(
                prompt,
                "solver",
                _AccountingAssessmentResponse.model_json_schema(),
                temperature=0,
                output_budget=256,
            ),
        )
    )
    return _assemble_accounting_assessment(
        item_id,
        facts,
        [response.usefulness, response.limitation, response.judgement],
        allowed_figures,
    )


def _assemble_accounting_assessment(
    item_id: str, facts: list[str], responses: list[str], allowed_figures: set[float]
) -> dict[str, object]:
    reasoning = [response.strip() for response in responses]
    if not all(reasoning) or len({point.casefold() for point in reasoning}) != len(
        reasoning
    ):
        raise ValueError(f"{item_id} returned missing or duplicate judgement evidence")
    if not set(_numbers(" ".join(reasoning))) <= allowed_figures:
        raise ValueError(
            f"{item_id} returned figures outside the verified judgement evidence"
        )
    steps = [*facts, *reasoning]
    return {
        "answer": " ".join(steps),
        "steps": steps,
        "mark_points": steps,
        "evidence_ids": [],
        "alternatives": [],
        "partial_credit_boundaries": [],
        "follow_through_rules": [],
    }


def _generate_compact_choice_solution(
    client: SolverClient, item: dict[str, Any]
) -> dict[str, object]:
    options = dict(zip("ABCD", item["choices"], strict=True))
    result = _CompactChoiceSolverResponse.model_validate(
        request_json(
            client,
            GenerationRequest(
                "Answer the question. Select the fully correct option, "
                "or choose none or multiple if there is no unique answer. "
                "Give one short reason.\n\n"
                + item["prompt"]
                + "\n"
                + "\n".join(f"{letter}. {text}" for letter, text in options.items()),
                "solver",
                _CompactChoiceSolverResponse.model_json_schema(),
                temperature=0,
                output_budget=96,
            ),
        )
    )
    answer = options.get(result.choice, "")
    return {
        "answer": answer,
        "steps": [result.reason],
        "mark_points": [answer] if answer else [],
        "evidence_ids": [],
        "alternatives": [],
        "partial_credit_boundaries": [],
        "follow_through_rules": [],
        "has_single_valid_choice": bool(answer),
    }


def _generate_compact_written_solution(
    client: SolverClient,
    item: dict[str, Any],
    sources: Sequence[EvidenceRecord],
    item_id: str,
) -> dict[str, object]:
    if (
        item.get("subject") == "economics_ocr"
        and (item.get("kind"), item.get("marks")) == ("short_answer", 2)
        and not sources
    ):
        definition = _CompactDefinitionSolverResponse.model_validate(
            request_json(
                client,
                GenerationRequest(
                    build_compact_written_solver_prompt(item, sources),
                    "solver",
                    _CompactDefinitionSolverResponse.model_json_schema(),
                    temperature=0,
                    output_budget=160,
                ),
            )
        )
        points = [definition.meaning, definition.explanation]
        if definition.meaning.casefold() == definition.explanation.casefold():
            raise ValueError(f"{item_id} repeated the same definition point")
        return {
            "answer": " ".join(points),
            "steps": points,
            "mark_points": points,
            "evidence_ids": [],
            "alternatives": [],
            "partial_credit_boundaries": [],
            "follow_through_rules": [],
        }
    if item.get("subject") == "economics_aqa":
        return _generate_economics_extract_solution(client, item, sources, item_id)
    if item.get("subject") == "business_aqa":
        if sources:
            return _generate_business_restructuring_solution(client, item, sources)
        return _generate_business_analysis_solution(client, item)
    if item.get("subject") == "computer_science_ocr" and sources:
        discussion = _OCRCaseDiscussionAnswer.model_validate(
            request_json(
                client,
                GenerationRequest(
                    build_compact_written_solver_prompt(item, sources),
                    "solver",
                    _OCRCaseDiscussionAnswer.model_json_schema(),
                    temperature=0.1,
                    output_budget=384,
                ),
            )
        )
        points = [
            discussion.approach,
            discussion.user_risk,
            discussion.alternative,
            discussion.test_of_both_designs,
        ]
        return {
            "answer": " ".join(points),
            "steps": points,
            "mark_points": points,
            "evidence_ids": [discussion.case_id],
            "alternatives": [],
            "partial_credit_boundaries": [],
            "follow_through_rules": [],
        }
    request = GenerationRequest(
        build_compact_written_solver_prompt(item, sources),
        "solver",
        _CompactWrittenSolverResponse.model_json_schema(),
        temperature=0.1,
        output_budget=512,
    )
    try:
        result = _CompactWrittenSolverResponse.model_validate(
            request_json(client, request), strict=True
        )
    except ValidationError as error:
        raise ValueError(
            f"{item_id} returned invalid written solution evidence"
        ) from error
    # This route excludes structured/open-credit contracts. The omitted arrays
    # would contain model-advisory examiner guidance rather than solution facts.
    return {
        **result.model_dump(),
        "alternatives": [],
        "partial_credit_boundaries": [],
        "follow_through_rules": [],
    }


def _generate_business_analysis_solution(
    client: SolverClient, item: dict[str, Any]
) -> dict[str, object]:
    stem = item["prompt"]
    routes = _BusinessAnalysisResponse.model_validate(
        request_json(
            client,
            GenerationRequest(
                "Answer the A-level Business analysis as a student. Give two distinct "
                "causal chains. For each, explain a concrete mechanism and then its effect "
                "on the specific business function named in the question. Use conditional "
                f"language and keep each field to one sentence.\n\n{stem}",
                "solver",
                _BusinessAnalysisResponse.model_json_schema(),
                temperature=0,
                output_budget=256,
            ),
        )
    ).routes
    steps = [
        sentence
        for route in routes
        for sentence in (route.mechanism, route.business_consequence)
    ]
    return {
        "answer": " ".join(steps),
        "steps": steps,
        "mark_points": [route.business_consequence for route in routes],
        "evidence_ids": [],
        "alternatives": [],
        "partial_credit_boundaries": [],
        "follow_through_rules": [],
    }


def _generate_business_restructuring_solution(
    client: SolverClient, item: dict[str, Any], sources: Sequence[EvidenceRecord]
) -> dict[str, object]:
    if len(sources) != 1 or sources[0].id != "Restructuring table":
        raise ValueError("Business restructuring requires the printed table")
    from aqabizgen.financials import restructuring_facts

    facts = restructuring_facts(sources[0].text)
    result = _BusinessRestructuringResponse.model_validate(
        request_json(
            client,
            GenerationRequest(
                "Answer the Business question as a student. Explain one possible effect "
                "of the change in hierarchy and one possible effect of the change in span "
                "of control. For each, connect the change through a mechanism to the speed "
                "of handling customer enquiries. In each response_time field, choose the "
                "direction implied by the mechanism. Use the observed directions below.\n\n"
                + "\n".join([item["prompt"], *facts]),
                "solver",
                _BusinessRestructuringResponse.model_json_schema(),
                temperature=0,
                output_budget=256,
            ),
        )
    )
    effects = [
        f"{mechanism.rstrip('.')} This could leave enquiry response times {direction}."
        for mechanism, direction in (
            (result.hierarchy_mechanism, result.hierarchy_response_time),
            (result.span_mechanism, result.span_response_time),
        )
    ]
    return {
        "answer": " ".join(
            sentence for pair in zip(facts, effects, strict=True) for sentence in pair
        ),
        "steps": [*facts, *effects],
        "mark_points": effects,
        "evidence_ids": [sources[0].id],
        "alternatives": [],
        "partial_credit_boundaries": [],
        "follow_through_rules": [],
    }


def _generate_economics_extract_solution(
    client: SolverClient,
    item: dict[str, Any],
    sources: Sequence[EvidenceRecord],
    item_id: str,
) -> dict[str, object]:
    if len(sources) != 1 or sources[0].id != "Extract A":
        raise ValueError(f"{item_id} requires the printed Extract A")
    extract = sources[0]
    request = GenerationRequest(
        "Explain the economics in this question. Copy a relevant phrase verbatim "
        "from Extract A into extract_quote. In mechanism, explain the intermediate "
        "economic link that connects the cause to the outcome. Do not just say that "
        "one causes the other. In consequence, use the quoted fact to explain "
        "the effect on every outcome in the question. Do not reverse the cause "
        "and effect or introduce a new outcome. If asked about demand, explain "
        "why more or less is wanted at an unchanged price or wage. "
        "Use short sentences.\n\n"
        f"{item['prompt']}\nExtract A: {extract.text}",
        "solver",
        _EconomicsExtractResponse.model_json_schema(),
        temperature=0,
        output_budget=256,
    )
    solved = _EconomicsExtractResponse.model_validate(request_json(client, request))
    quote = solved.extract_quote.strip()
    mechanism, consequence = solved.mechanism.strip(), solved.consequence.strip()
    if (
        len(quote.split()) < 4
        or quote not in extract.text
        or not mechanism
        or not consequence
    ):
        raise ValueError(f"{item_id} lacks a source-grounded Economics explanation")
    steps = [quote, mechanism, consequence]
    return {
        "answer": " ".join(steps),
        "steps": steps,
        "mark_points": steps,
        "evidence_ids": [extract.id],
        "alternatives": [],
        "partial_credit_boundaries": [],
        "follow_through_rules": [],
    }


def _validate_compact_written_response(
    envelope: SolverResponseEnvelope, item_id: str
) -> None:
    answer, points = envelope.answer, envelope.mark_points
    if (
        not isinstance(answer, str)
        or not answer.strip()
        or re.match(r'^\s*(?:\[\s*"|\{\s*")', answer)
        or not isinstance(points, list)
        or not points
        or not envelope.steps
        or any(
            not value.strip()
            for value in [
                *points,
                *envelope.steps,
                *envelope.evidence_ids,
            ]
        )
    ):
        raise ValueError(f"{item_id} returned invalid written solution evidence")


def require_solution_matches_scheme(
    solution: CanonicalSolution,
    scheme: dict[str, Any],
    *,
    expected_choice: str | None = None,
) -> None:
    if expected_choice is not None and solution.response_slots == ["choice"]:
        scheme = {**scheme, "closed_answers": {"choice": [expected_choice]}}
        expected_choice = None
    if expected_choice is not None and _closed_normalise(
        solution.answer
    ) != _closed_normalise(expected_choice):
        raise GenerationEvidenceError(
            f"{solution.item_id} independent answer disagrees with the keyed option",
            details=solution_failure_evidence(
                solution,
                [
                    ReconciliationIssue(
                        field="choice",
                        message="independent answer disagrees with keyed option",
                    )
                ],
            ),
        )
    if expected_choice is not None:
        scheme = {
            **scheme,
            "mark_scheme": [*scheme.get("mark_scheme", []), expected_choice],
        }
    result = reconcile_solution(solution, scheme)
    if not result.passed:
        raise GenerationEvidenceError(
            f"{solution.item_id} failed independent solution reconciliation: "
            + "; ".join(issue.message for issue in result.issues),
            details=solution_failure_evidence(solution, result.issues),
        )


def reconcile_solution(
    solution: CanonicalSolution,
    scheme: Any,
) -> ReconciliationResult:
    raw = _as_mapping(scheme)
    points = raw.get("points") or raw.get("structured_mark_scheme") or []
    if not isinstance(points, list):
        points = []
    if not points and isinstance(raw.get("mark_scheme"), list):
        points = [
            {"text": str(text), "marks": 0, "assessment_objective": None}
            for text in raw["mark_scheme"]
        ]
    review = _SchemeReview(solution, raw, points)
    review.check_programming_credit()
    review.check_open_credit()
    review.check_economics_credit()
    review.check_numeric_contract()
    review.check_choice_key()
    review.check_application_credit()
    review.check_program_answers()
    review.check_representation_credit()
    review.check_structure_credit()
    review.check_graph_answers()
    if solution.response_slots:
        review.check_closed_answers()
    review.check_semantic_credit()
    review.check_allocation()
    review.check_observable_points()
    return ReconciliationResult(passed=not review.issues, issues=review.issues)


_STRUCTURE_SCOPES = frozenset(
    {
        AQA_BINARY_TREE_PROPERTIES_SCOPE,
        AQA_BINARY_TREE_STACK_SCOPE,
        AQA_SOFTWARE_PURPOSE_SCOPE,
        AQA_GRAPH_TREE_CONTRAST_SCOPE,
        AQA_QUEUE_STACK_REVERSE_SCOPE,
        AQA_LANGUAGE_LEVELS_SCOPE,
        AQA_SQL_NULL_SCOPE,
        AQA_LEGAL_SCENARIO_SCOPE,
        AQA_CENTRAL_NETWORK_SCOPE,
        AQA_FUNCTIONAL_BASE_SCOPE,
        AQA_FUNCTIONAL_PATTERN_SCOPE,
        AQA_FUNCTIONAL_PURITY_SCOPE,
        AQA_COMPRESSION_REASONS_SCOPE,
        AQA_IPV4_APPROACHES_SCOPE,
        AQA_QUEUE_STORAGE_COMPARE_SCOPE,
        *(
            AQA_PAPER_ONE_ALGORITHM_WORKLOADS.keys()
            - {
                AQA_BUBBLE_PASSES_SCOPE,
                AQA_PAPER_ONE_CYCLE_SCOPE,
                AQA_PAPER_ONE_FSM_TRANSITIONS_SCOPE,
            }
        ),
    }
)

# These tasks require agreement with every accepted value, not just one.
_SOURCE_BOUND_SLOTS = frozenset(
    {
        AQA_ADJACENCY_MATRIX_CELLS_SCOPE,
        AQA_RECURSIVE_TRACE_SCOPE,
        AQA_RECURSIVE_CALLS_SCOPE,
        AQA_BUBBLE_PASSES_SCOPE,
        AQA_PAPER_ONE_FSM_TRANSITIONS_SCOPE,
        AQA_PAPER_ONE_FSM_DETERMINISM_SCOPE,
    }
)

# Their specialist checks validate the complete alternative set.
_SPECIALIST_SLOT_SCOPES = frozenset(
    {
        AQA_SOFTWARE_CLASSIFICATION_SCOPE,
        *AQA_MEDIA_SCOPES,
        *AQA_SQL_BOOKING_SCOPES,
        *AQA_TRUTH_SCOPES,
        *AQA_FLOAT_SCOPES,
    }
)


@dataclass
class _SchemeReview:
    """One reconciliation pass. Derived text and issue state are never shared between items."""

    solution: CanonicalSolution
    raw: dict[str, Any]
    points: list[Any]
    issues: list[ReconciliationIssue] = dataclass_field(
        default_factory=list, init=False
    )

    def reject(self, field: str, message: str) -> None:
        self.issues.append(ReconciliationIssue(field=field, message=message))

    @cached_property
    def rubric(self) -> list[str]:
        return [_rubric_text(point) for point in self.points]

    @cached_property
    def weighted_points(self) -> list[tuple[str, Any, Any]]:
        return [
            (_rubric_text(point), point["marks"], point.get("assessment_objective"))
            for point in self.points
            if isinstance(point, dict) and point.get("marks")
        ]

    @cached_property
    def semantic_parts(self) -> list[str]:
        return [
            part
            for part in (
                *(_semantic_text(point) for point in self.points),
                _semantic_text(self.raw.get("mark_scheme")),
                _semantic_text(self.raw.get("alternatives")),
                _semantic_text(self.raw.get("partial_credit_boundaries")),
                _semantic_text(self.raw.get("follow_through_rules")),
            )
            if part
        ]

    @cached_property
    def text(self) -> str:
        return "\n".join(self.semantic_parts)

    @cached_property
    def normalised_text(self) -> str:
        return _normalise(self.text)

    @cached_property
    def segments(self) -> list[str]:
        return [
            segment.strip()
            for part in self.semantic_parts
            for segment in part.splitlines()
            if segment.strip()
        ]

    def concrete_alternatives(self) -> list[str]:
        if self.solution.credit_policy_version != CREDIT_POLICY_VERSION:
            return self.solution.alternatives
        return [
            rule.text
            for rule in self.solution.credit_rules
            if rule.kind == "alternatives"
            and rule.content_kind == "answer"
            and rule.origin != "model-advisory"
        ]

    def matches_tariff(
        self, weights: tuple[int, ...], objectives: tuple[str, ...]
    ) -> bool:
        """Truncated solution credit is a reconciliation failure, just like a wrong tariff."""
        points = self.solution.mark_points
        return len(points) == len(weights) and self.weighted_points == list(
            zip(points, weights, objectives, strict=True)
        )

    def check_programming_credit(self) -> None:
        solution = self.solution
        scope = self.solution.verified_scope
        if scope == AQA_PARTIAL_APPLICATION_SCOPE and (
            solution.solution_source != "deterministic-candidate-inputs"
            or self.rubric != solution.mark_points
        ):
            self.reject(
                "mark_points", "credit disagrees with the printed function calls"
            )

        if (
            scope in AQA_FUNCTIONAL_BANK_WORKLOADS
            and not solution.answer_slots
            and self.rubric != solution.mark_points
        ):
            self.reject(
                "mark_points",
                "credit disagrees with the verified functional-programming task",
            )

        if (analysis := ANALYSIS_SCOPES.get(scope)) and self.weighted_points != [
            (text, weight, objective)
            for text, weight, objective in zip(
                analysis.points,
                analysis.credit_weights or (1,) * len(analysis.points),
                analysis.credit_objectives
                or (analysis.objective,) * len(analysis.points),
                strict=True,
            )
            if weight
        ]:
            self.reject("mark_points", "credit disagrees with the verified analysis")

        if scope in {
            OCR_STRUCTURE_RECALL_SCOPE,
            OCR_ALGORITHM_RECALL_SCOPE,
            OCR_CONSTRUCT_EXAMPLE_SCOPE,
            OCR_SUBROUTINE_PAIR_SCOPE,
            OCR_SPECIALISATION_SCOPE,
        } and self.weighted_points != [
            (text, 1, "AO1") for text in solution.mark_points
        ]:
            self.reject(
                "mark_points",
                "credit disagrees with the facts verified from the recall stem",
            )

        if scope in {
            OCR_BOUNDARY_SCOPE,
            OCR_CYCLE_SCOPE,
            OCR_FIRST_ABOVE_SCOPE,
            OCR_MATCH_SUMMARY_SCOPE,
        }:
            if scope in {OCR_BOUNDARY_SCOPE, OCR_CYCLE_SCOPE}:
                weights = (1,) * len(solution.mark_points)
                objective = "AO2"
            else:
                weights = (
                    (2, 1, 1) if scope == OCR_FIRST_ABOVE_SCOPE else (2, 1, 1, 1, 1, 1)
                )
                objective = "AO3"
            if not self.matches_tariff(weights, (objective,) * len(weights)):
                self.reject(
                    "mark_points", "credit disagrees with the verified programming task"
                )

    def check_open_credit(self) -> None:
        solution = self.solution
        if solution.open_credit_contract:
            try:
                review_item = self.raw.get("credit_review_item", {})
                marking = review_item.get("marking", {})
                if (
                    review_item.get("authoring_context", {}).get("open_credit_contract")
                    != solution.open_credit_contract
                    or self.raw.get("mark_scheme")
                    != [*marking.get("points", []), *marking.get("levels", [])]
                    or self.raw.get("alternatives", []) != marking.get("accept", [])
                    or self.raw.get("marks") != review_item.get("marks")
                ):
                    raise ValueError(
                        "semantic credit review does not match the actual scheme"
                    )
                validate_open_credit_review(
                    review_item, self.raw.get("open_credit_review"), solution=solution
                )
            except (ValueError, TypeError, KeyError) as error:
                self.reject("open_credit_review", str(error))

    def check_economics_credit(self) -> None:
        solution = self.solution
        scope = self.solution.verified_scope
        if scope == OCR_MARKET_COST_DIAGRAM_SCOPE and not self.matches_tariff(
            (1, 1, 1, 1), ("AO1", "AO1", "AO2", "AO2")
        ):
            self.reject(
                "mark_points",
                "OCR market diagram credit conflicts with the printed cost change",
            )
        if (
            scope == OCR_ECONOMICS_IDENTIFICATION_SCOPE
            and [
                _rubric_text(point)
                for point in self.points
                if point.get("marks") == 1
                and point.get("assessment_objective") == "AO2"
            ]
            != solution.mark_points
        ):
            self.reject(
                "mark_points",
                "OCR Economics credits must match the two printed Extract 1 facts",
            )

        if scope in {
            OCR_ECONOMICS_FIGURE_RELATIONSHIP_SCOPE,
            OCR_ECONOMICS_TABLE_RELATIONSHIP_SCOPE,
        } and (
            self.rubric != solution.mark_points
            or (self.raw.get("mark_scheme") or [])[: len(solution.mark_points)]
            != solution.mark_points
            or [point.get("assessment_objective") for point in self.points]
            != ["AO1", "AO1", *(["AO2"] * (len(solution.mark_points) - 2))]
            or any(point.get("marks") != 1 for point in self.points)
        ):
            self.reject(
                "mark_points",
                "OCR Economics relationship credit disagrees with the printed figures",
            )

        if scope == OCR_ACTIVITY_COMPARISON_SCOPE and (
            self.weighted_points != [(text, 1, "AO2") for text in solution.mark_points]
            or (self.raw.get("mark_scheme") or [])[:2] != solution.mark_points
        ):
            self.reject(
                "mark_points",
                "The OCR comparison credit must match the printed indices and difference",
            )

        if scope in OCR_ECONOMICS_ESSAY_SCOPES and (
            len(solution.steps) < 4
            or not all(
                _normalise(step) in self.normalised_text for step in solution.steps
            )
        ):
            self.reject(
                "mark_points",
                "The essay scheme must credit the mechanisms and conditions in the printed proposition",
            )

    def check_numeric_contract(self) -> None:
        solution = self.solution
        scope = self.solution.verified_scope
        requires_free_entry_numeric_contract = self.raw.get(
            "kind"
        ) != "multiple_choice" and (
            _requires_numeric_contract(self.raw) or bool(solution.numeric_results)
        )
        if requires_free_entry_numeric_contract and not solution.response_slots:
            self.reject(
                "answer", "closed numeric response is missing its output contract"
            )

        if solution.numeric_checks or solution.text_checks:
            if self.raw.get("authoring_context"):
                try:
                    recomputed = IndependentSolver().solve(self.raw, [])
                    if (
                        solution.numeric_checks != recomputed.numeric_checks
                        or solution.text_checks != recomputed.text_checks
                    ):
                        self.reject(
                            "answer",
                            "numeric checks disagree with the complete candidate-input contract",
                        )
                except (ValueError, KeyError, ArithmeticError):
                    self.reject(
                        "answer",
                        "numeric candidate-input contract cannot be recomputed",
                    )
            numeric_roles = {check.role for check in solution.numeric_checks}
            required = numeric_roles | {check.role for check in solution.text_checks}
            if (
                solution.integrity_version != NUMERIC_INTEGRITY_VERSION
                or solution.solution_source != "deterministic-candidate-inputs"
                or scope != "declared-numeric-outputs-only"
                or set(solution.answer_slots) != required
                or set(solution.response_slots) != required
                or set(solution.numeric_results) != numeric_roles
            ):
                self.reject(
                    "answer", "numeric response has stale or incomplete output contract"
                )
            for check in solution.numeric_checks:
                if solution.answer_slots.get(check.role) != display(
                    Decimal(check.value), check
                ):
                    self.reject(
                        "answer", f"numeric answer disagrees at role {check.role}"
                    )
                if solution.numeric_results.get(check.role) != float(check.value):
                    self.reject(
                        "answer", f"numeric result disagrees at role {check.role}"
                    )
            self.check_numeric_alternatives()
            self.check_published_answers()

    def check_numeric_alternatives(self) -> None:
        solution = self.solution
        # Check both representations when supplied: neither a stale structured
        # scheme nor the published prose may hide behind the other.
        checked_outputs: list[CheckedNumericOutput | CheckedTextOutput] = [
            *solution.numeric_checks,
            *solution.text_checks,
        ]
        alternative_groups = [
            (checked_outputs, self.raw.get("alternatives", [])),
            (checked_outputs, self.raw.get("allow", [])),
            (checked_outputs, self.concrete_alternatives()),
        ]
        for point in self.points:
            if not isinstance(point, dict):
                continue
            associated = [
                check
                for check in checked_outputs
                if re.search(
                    check.scheme_pattern,
                    str(point.get("text", "")),
                    re.IGNORECASE | re.MULTILINE,
                )
            ]
            for field in ("alternatives", "allow"):
                alternatives = point.get(field, [])
                if (
                    associated
                    or solution.text_checks
                    or any(re.search(r"\d|[£%]", value) for value in alternatives)
                ):
                    alternative_groups.append((associated, alternatives))
        for checks, alternatives in alternative_groups:
            self.issues.extend(
                ReconciliationIssue(field="alternatives", message=message)
                for message in check_numeric_alternatives(checks, alternatives)
            )

    def check_published_answers(self) -> None:
        solution = self.solution
        texts = [self.rubric]
        if isinstance(self.raw.get("mark_scheme"), list) and self.raw.get(
            "structured_mark_scheme"
        ):
            texts.append(self.raw["mark_scheme"])
        for published in texts:
            self.issues.extend(
                ReconciliationIssue(field="answer", message=message)
                for message in check_published_outputs(
                    solution.numeric_checks, published
                )
            )
            for text_check in solution.text_checks:
                selected = [
                    statement
                    for statement in published
                    if re.search(text_check.scheme_pattern, statement, re.MULTILINE)
                ]
                matches = re.findall(
                    text_check.scheme_pattern, "\n".join(published), re.MULTILINE
                )
                complete = not text_check.whole_statement or all(
                    re.fullmatch(text_check.scheme_pattern, statement.strip())
                    for statement in selected
                )
                if (
                    not matches
                    or not complete
                    or any(value != text_check.value for value in matches)
                    or solution.answer_slots.get(text_check.role) != text_check.value
                ):
                    self.reject(
                        "answer", f"closed response disagrees at role {text_check.role}"
                    )

    def check_choice_key(self) -> None:
        solution = self.solution
        if self.raw.get("kind") == "multiple_choice":
            choices, key = self.raw.get("choices"), self.raw.get("correct_choice")
            if (
                not isinstance(choices, list)
                or type(key) is not int
                or not 0 <= key < len(choices)
                or _closed_normalise(solution.answer)
                != _closed_normalise(str(choices[key]))
            ):
                self.reject(
                    "answer", "independent answer disagrees with the keyed option"
                )
        if self.raw.get("closed_answers") and not solution.response_slots:
            self.reject(
                "answer", "closed response is missing its required slot contract"
            )

    def check_application_credit(self) -> None:
        solution = self.solution
        scope = self.solution.verified_scope
        if scope in AQA_CPU_APPLICATION_SCOPES and (
            solution.solution_source != "deterministic-candidate-inputs"
            or not cpu_application_credit_matches(scope, self.rubric)
        ):
            self.reject(
                "mark_points", "credit disagrees with the printed processor task"
            )
        if scope in AQA_MEDIA_EXPLANATION_SCOPES and (
            solution.solution_source != "deterministic-candidate-inputs"
            or not media_explanation_matches(scope, self.rubric)
        ):
            self.reject("answer", "credit disagrees with the printed media explanation")
        if scope in AQA_DATABASE_WRITTEN_SCOPES and (
            solution.solution_source != "deterministic-candidate-inputs"
            or self.rubric != solution.mark_points
        ):
            self.reject(
                "mark_points",
                "verified credit disagrees with the printed database task",
            )
        source_bound_booking = scope in AQA_SQL_BOOKING_SCOPES
        if source_bound_booking and (
            solution.solution_source != "deterministic-candidate-inputs"
            or not booking_credit_matches(
                scope,
                solution.answer_slots,
                self.rubric,
                self.raw.get("closed_answers"),
            )
        ):
            self.reject("answer", "credit disagrees with the printed booking rows")
        if scope == AQA_LOSSLESS_CONSEQUENCE_SCOPE and (
            solution.solution_source != "deterministic-candidate-inputs"
            or not aqa_lossless_credit_matches(solution.steps, self.rubric)
        ):
            self.reject(
                "mark_points",
                "lossless compression credit disagrees with the printed source type",
            )

    def check_program_answers(self) -> None:
        solution = self.solution
        scope = self.solution.verified_scope
        if scope == AQA_FUNCTIONAL_RESULT_SCOPE and (
            solution.solution_source != "deterministic-candidate-inputs"
            or self.rubric != [solution.answer_slots.get("result", "") + ";"]
            or self.raw.get("closed_answers")
            != {"result": [solution.answer_slots.get("result")]}
        ):
            self.reject(
                "answer", "result credit disagrees with the printed list calculation"
            )
        if scope == AQA_BOOLEAN_SIMPLIFICATION_SCOPE and (
            solution.solution_source != "deterministic-candidate-inputs"
            or not boolean_credit_matches(solution.steps, self.rubric)
        ):
            self.reject(
                "mark_points",
                "marking does not preserve the printed Boolean expression",
            )
        if scope == AQA_ASSEMBLY_SHIFT_SCOPE and (
            solution.solution_source != "deterministic-candidate-inputs"
            or not assembly_credit_matches(solution.steps, self.rubric)
        ):
            self.reject(
                "mark_points", "marking does not match the printed assembly program"
            )

    def check_representation_credit(self) -> None:
        solution = self.solution
        scope = self.solution.verified_scope
        source_bound_floating = scope in AQA_FLOAT_SCOPES
        if source_bound_floating and (
            solution.solution_source != "deterministic-candidate-inputs"
            or not floating_credit_matches(
                scope,
                solution.answer_slots,
                solution.numeric_results,
                self.rubric,
                self.raw.get("closed_answers"),
            )
        ):
            self.reject(
                "answer", "credit disagrees with the printed floating-point task"
            )
        source_bound_truth = scope in AQA_TRUTH_SCOPES
        if source_bound_truth and (
            solution.solution_source != "deterministic-candidate-inputs"
            or not truth_credit_matches(
                scope,
                solution.answer_slots,
                solution.numeric_results,
                self.rubric,
                self.raw.get("closed_answers"),
            )
        ):
            self.reject("answer", "credit disagrees with the printed truth table task")
        source_bound_media = scope in AQA_MEDIA_SCOPES
        if source_bound_media and (
            solution.solution_source != "deterministic-candidate-inputs"
            or not media_credit_matches(
                scope,
                solution.numeric_results,
                self.rubric,
                self.raw.get("closed_answers"),
            )
        ):
            self.reject("answer", "credit disagrees with the printed media calculation")
        source_bound_classification = scope == AQA_SOFTWARE_CLASSIFICATION_SCOPE
        if source_bound_classification and (
            solution.solution_source != "deterministic-candidate-inputs"
            or not aqa_software_classification_credit_matches(
                solution.answer_slots,
                self.raw.get("closed_answers"),
                self.rubric,
            )
        ):
            self.reject(
                "answer",
                "software classification credit disagrees with the printed figure",
            )

    def check_structure_credit(self) -> None:
        solution = self.solution
        scope = self.solution.verified_scope
        if scope == AQA_BINARY_TREE_INORDER_SCOPE and (
            solution.solution_source != "deterministic-candidate-inputs"
            or not aqa_tree_traversal_credit_matches(solution.answer_slots, self.rubric)
        ):
            self.reject(
                "answer", "printed tree traversal disagrees with the public links"
            )
        if scope in _STRUCTURE_SCOPES and (
            solution.solution_source != "deterministic-candidate-inputs"
            or not aqa_structure_credit_matches(scope, self.rubric)
        ):
            self.reject(
                "mark_points",
                "verified marking criteria disagree with the printed task",
            )
        if scope == AQA_BUBBLE_PASSES_SCOPE and (
            solution.solution_source != "deterministic-candidate-inputs"
            or self.rubric != [f"{solution.answer_slots.get('passes')} passes;"]
        ):
            self.reject(
                "mark_points",
                "bubble-sort credit disagrees with the printed list length",
            )
        if scope == AQA_PAPER_ONE_CYCLE_SCOPE and (
            solution.solution_source != "deterministic-candidate-inputs"
            or not aqa_paper_one_cycle_credit_matches(
                self.raw.get("credit_review_item", {}), self.rubric
            )
        ):
            self.reject(
                "mark_points",
                "the marking example disagrees with the printed cycle task",
            )
        if scope == AQA_PAPER_ONE_FSM_TRANSITIONS_SCOPE and (
            solution.solution_source != "deterministic-candidate-inputs"
            or self.rubric
            != [
                f"S2 with input {symbol} transitions to {solution.answer_slots.get(f'S2-input-{symbol}')};"
                for symbol in ("0", "1")
            ]
        ):
            self.reject(
                "mark_points", "transition credit disagrees with the printed diagram"
            )
        if scope in (
            AQA_CIRCULAR_DEQUEUE_SCOPE,
            AQA_CIRCULAR_REUSE_SCOPE,
            AQA_HASH_LOAD_SCOPE,
            AQA_LINEAR_PROBING_SCOPE,
        ) and (
            solution.solution_source != "deterministic-candidate-inputs"
            or not aqa_structure_credit_matches(scope, self.rubric)
        ):
            self.reject(
                "mark_points",
                (
                    "hash table credit disagrees with the printed probing strategy"
                    if scope in (AQA_HASH_LOAD_SCOPE, AQA_LINEAR_PROBING_SCOPE)
                    else "circular queue credit disagrees with the printed queue representation"
                ),
            )

    def check_graph_answers(self) -> None:
        solution = self.solution
        scope = self.solution.verified_scope
        if scope in _SOURCE_BOUND_SLOTS and (
            solution.solution_source != "deterministic-candidate-inputs"
            or solution.numeric_checks
            or solution.text_checks
        ):
            self.reject(
                "answer", "printed graph answer is not bound to the public source"
            )
        if scope == AQA_RECURSIVE_CALLS_SCOPE and (
            aqa_published_recursive_calls(self.rubric) != solution.answer_slots
        ):
            self.reject(
                "answer", "printed recursive calls disagree with the public function"
            )
        if scope == AQA_ADJACENCY_MATRIX_SCOPE:
            matrix_rows = aqa_published_adjacency_rows(self.rubric)
            if (
                solution.solution_source != "deterministic-candidate-inputs"
                or matrix_rows is None
                or set(matrix_rows) != set(solution.answer_slots)
                or any(
                    not _closed_slot_equal(slot, answer, matrix_rows[slot])
                    for slot, answer in solution.answer_slots.items()
                )
            ):
                self.reject(
                    "answer",
                    "printed adjacency matrix rows disagree with the public graph",
                )

    def check_closed_answers(self) -> None:
        solution = self.solution
        scope = self.solution.verified_scope
        if solution.answer != json.dumps(solution.answer_slots, ensure_ascii=False):
            self.reject("answer", "closed response answer contradicts its slot values")
        accepted = (
            {
                **{
                    check.role: [display(Decimal(check.value), check)]
                    for check in solution.numeric_checks
                },
                **{check.role: [check.value] for check in solution.text_checks},
            }
            if scope not in _SOURCE_BOUND_SLOTS
            and (solution.numeric_checks or solution.text_checks)
            else self.raw.get("closed_answers")
        )
        if not isinstance(accepted, dict) or set(accepted) != set(
            solution.response_slots
        ):
            self.reject("answer", "scheme lacks the complete closed response slot key")
        elif set(solution.answer_slots) != set(solution.response_slots):
            self.reject("answer", "closed response is missing required answers")
        else:
            if scope not in _SPECIALIST_SLOT_SCOPES:
                self.check_slot_values(accepted)
            if not solution.numeric_checks and not solution.text_checks:
                self.check_closed_alternatives(accepted)

    def check_slot_values(self, accepted: dict[str, Any]) -> None:
        solution = self.solution
        scope = self.solution.verified_scope
        matches_slot = (
            all
            if scope == AQA_ADJACENCY_MATRIX_SCOPE or scope in _SOURCE_BOUND_SLOTS
            else any
        )
        for slot in solution.response_slots:
            alternatives = accepted[slot]
            if scope == AQA_ADJACENCY_MATRIX_CELLS_SCOPE:
                if alternatives != [solution.answer_slots[slot]]:
                    self.reject(
                        "answer", f"printed adjacency matrix disagrees at slot {slot}"
                    )
                continue
            if (
                not isinstance(alternatives, list)
                or not alternatives
                or any(
                    not isinstance(value, str) or not value.strip()
                    for value in alternatives
                )
                or not matches_slot(
                    _closed_slot_equal(slot, solution.answer_slots[slot], value)
                    for value in alternatives
                )
            ):
                self.reject("answer", f"closed response disagrees at slot {slot}")

    def check_closed_alternatives(self, accepted: dict[str, Any]) -> None:
        solution = self.solution
        for alternative in self.concrete_alternatives():
            slot, value = (
                (solution.response_slots[0], alternative)
                if len(solution.response_slots) == 1
                else ("", alternative)
            )
            if ":" in alternative:
                slot, value = (piece.strip() for piece in alternative.split(":", 1))
            allowed = accepted.get(slot, [])
            if not isinstance(allowed, list) or not any(
                _closed_slot_equal(slot, value, str(candidate)) for candidate in allowed
            ):
                self.reject(
                    "alternatives",
                    f"unsupported or incorrect closed alternative: {alternative}",
                )

    def check_semantic_credit(self) -> None:
        solution = self.solution
        expected_numbers = [] if solution.response_slots else _numbers(solution.answer)
        if (
            expected_numbers
            and solution.mark_points_exhaustive
            and not solution.is_choice
        ):
            self.reject(
                "answer",
                "closed numeric response requires an exhaustive role/value/unit contract",
            )
        elif (
            not solution.open_credit_contract
            and not solution.response_slots
            and solution.answer
            and not solution.mark_points
            and content_similarity(solution.answer, self.text) < 0.2
        ):
            self.reject(
                "answer", "scheme does not substantively match the canonical answer"
            )

        for field, requirements in (
            ("alternatives", solution.alternatives),
            ("partial_credit_boundaries", solution.partial_credit_boundaries),
            ("follow_through_rules", solution.follow_through_rules),
        ):
            missing = [
                requirement
                for requirement in requirements
                if not _requirement_present(
                    requirement,
                    normalised_text=self.normalised_text,
                    segments=self.segments,
                    threshold=0.5,
                )
            ]
            if missing:
                self.reject(field, f"scheme omits: {missing}")

        for rule in solution.credit_rules:
            if rule.origin == "source-declared" and not declared_rule_metadata_present(
                rule, self.raw, self.points
            ):
                self.reject(
                    rule.kind,
                    f"scheme omits or changes declared score/cap/dependencies: {rule.raw}",
                )

    def check_allocation(self) -> None:
        solution = self.solution
        allocation: Counter[str] = Counter()
        total_marks = 0
        for point in self.points:
            if not isinstance(point, dict):
                continue
            marks = int(point.get("marks", 0) or 0)
            total_marks += marks
            objective = point.get("assessment_objective")
            if objective and marks:
                allocation[str(objective)] += marks
        if (
            solution.assessment_objectives
            and (
                dict(allocation)
                if total_marks
                else self.raw.get("assessment_objectives", {})
            )
            != solution.assessment_objectives
        ):
            self.reject(
                "assessment_objectives",
                (
                    f"scheme allocation {dict(allocation)} does not match "
                    f"{solution.assessment_objectives}"
                ),
            )
        declared_marks = self.raw.get("marks")
        if (
            isinstance(declared_marks, int)
            and total_marks
            and total_marks != declared_marks
        ):
            self.reject(
                "marks", f"scheme awards {total_marks} marks, expected {declared_marks}"
            )

    def check_observable_points(self) -> None:
        solution = self.solution
        for mark_point in [
            *solution.examiner_expectations,
            *(solution.mark_points if solution.mark_points_exhaustive else []),
        ]:
            if not _requirement_present(
                mark_point,
                normalised_text=self.normalised_text,
                segments=self.segments,
                threshold=0.42,
                allow_concept_coverage=True,
            ):
                self.reject(
                    "mark_points", f"scheme omits observable mark point: {mark_point}"
                )


def _requires_numeric_contract(item: dict[str, Any]) -> bool:
    if item.get("kind") == "multiple_choice":
        return False
    context = item.get("authoring_context") or {}
    form = str(context.get("expected_answer_form", "")).casefold()
    return (
        item.get("kind") in {"calculation", "trace"}
        or any(
            token in form
            for token in ("numeric", "calculation", "closed", "trace_table")
        )
        or str(item.get("command_word", "")).casefold() == "calculate"
    )


# Parse route notation without discarding vertex identity, order or count.
def _route_vertices(value: str) -> tuple[str, ...] | None:
    value = value.strip().rstrip(".;").rstrip()
    vertices: object
    if value.startswith("[") and value.endswith("]"):
        try:
            vertices = json.loads(value)
        except json.JSONDecodeError:
            vertices = re.split(r"\s*(?:,|->|→|-)\s*", value[1:-1].strip())
    else:
        vertices = re.split(r"\s*(?:,|->|→|-)\s*", value)
    if (
        not isinstance(vertices, list)
        or not vertices
        or any(
            not isinstance(vertex, str) or not re.fullmatch(r"[A-Za-z0-9_]+", vertex)
            for vertex in vertices
        )
    ):
        return None
    return tuple(vertices)


def _closed_slot_equal(slot: str, left: str, right: str) -> bool:
    if slot == "passes":

        def passes(value: str) -> re.Match[str] | None:
            return re.fullmatch(
                r"([0-9]+)(?:\s*pass(?:es)?)?[.;]?", value.strip(), re.IGNORECASE
            )

        left_count, right_count = passes(left), passes(right)
        if left_count is not None and right_count is not None:
            return left_count[1] == right_count[1]
    if slot in {"called-current-vertices-in-order", "visited-additions-in-order"}:

        def sequence(text: str) -> str:
            value = _closed_normalise(text)
            return (
                value[1:-1] if value.startswith("[") and value.endswith("]") else value
            )

        return sequence(left) == sequence(right)
    if slot == "route-in-order":
        vertices = _route_vertices(left)
        return vertices is not None and vertices == _route_vertices(right)
    if re.fullmatch(r"(?:row|column)-[A-Za-z0-9]+", slot):
        left_cells = _matrix_vector(left)
        return left_cells is not None and left_cells == _matrix_vector(right)
    if re.fullmatch(r"node--?\d+-side", slot):
        # The root is neither a left nor a right child. Both encodings describe
        # that same absence of a parent edge; other child sides stay exact.
        root_sides = {"root", "none", "no side", "neither", "n/a"}
        if (
            _closed_normalise(left) in root_sides
            and _closed_normalise(right) in root_sides
        ):
            return True
    return _closed_normalise(left) == _closed_normalise(right)


def _matrix_vector(value: str) -> tuple[str, ...] | None:
    compact = value.strip().strip("[]()").strip()
    cells = re.split(r"\s*,\s*|\s+", compact)
    if not cells or any(cell not in {"0", "1"} for cell in cells):
        return None
    return tuple(cells)


def _closed_normalise(value: str) -> str:
    # No fuzzy overlap: preserve signs, decimal points, order and logical operators.
    normalised = " ".join(value.casefold().split()).rstrip(".;")
    normalised = re.sub(r"\s*,\s*", ",", normalised)
    return re.sub(r"(?<=\d)\s+(?=[a-z%])", "", normalised)


_OPERATORS: dict[type, Callable[..., Decimal]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


# Keep both parsing and recursive evaluation bounded for imported contracts.
_MAX_CALCULATION_LENGTH = 1024
_MAX_CALCULATION_NODES = 256
_MAX_CALCULATION_DEPTH = 32
_MAX_CALCULATION_POWER = 4096


def _calculation_tree(expression: str) -> ast.Expression:
    if not isinstance(expression, str) or len(expression) > _MAX_CALCULATION_LENGTH:
        raise ValueError("calculation expression exceeds length limit")
    try:
        tree = ast.parse(expression, mode="eval")
    except (SyntaxError, RecursionError) as error:
        raise ValueError("invalid calculation expression") from error
    stack: list[tuple[ast.AST, int]] = [(tree, 0)]
    count = 0
    while stack:
        node, depth = stack.pop()
        count += 1
        if depth > _MAX_CALCULATION_DEPTH or count > _MAX_CALCULATION_NODES:
            raise ValueError("calculation expression exceeds complexity limit")
        stack.extend((child, depth + 1) for child in ast.iter_child_nodes(node))
    return tree


def _calculation_constant(expression: str, node: ast.Constant) -> Decimal:
    if type(node.value) is int:
        return Decimal(node.value)
    if type(node.value) is float and math.isfinite(node.value):
        # Recover the original digits before a rounded binary float can affect
        # a money calculation, including literals that Python parsed as zero.
        literal = ast.get_source_segment(expression, node)
        if literal is not None:
            return Decimal(literal)
    raise ValueError("calculation expression requires a finite numeric constant")


def _safe_calculate(expression: str, variables: dict[str, Any]) -> Decimal:
    tree = _calculation_tree(expression)
    numeric_variables: dict[str, Decimal] = {}
    for name, value in variables.items():
        if (
            not isinstance(name, str)
            or isinstance(value, bool)
            or not isinstance(value, (int, float, Decimal))
        ):
            raise ValueError("numeric variables must be finite numbers, not booleans")
        number = Decimal(str(value))
        if not number.is_finite():
            raise ValueError("numeric variables must be finite numbers, not booleans")
        numeric_variables[name] = number

    def evaluate(node: ast.AST) -> Decimal:
        if isinstance(node, ast.Constant):
            return _calculation_constant(expression, node)
        if isinstance(node, ast.Name) and node.id in numeric_variables:
            return numeric_variables[node.id]
        if isinstance(node, ast.BinOp) and type(node.op) in _OPERATORS:
            left, right = evaluate(node.left), evaluate(node.right)
            if (
                isinstance(node.op, ast.Pow)
                and right.copy_abs() > _MAX_CALCULATION_POWER
            ):
                raise ValueError("calculation exponent exceeds limit")
            return _OPERATORS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPERATORS:
            return _OPERATORS[type(node.op)](evaluate(node.operand))
        raise ValueError("calculation expression contains an unsupported operation")

    try:
        with localcontext() as context:
            context.traps[Underflow] = True
            result = evaluate(tree.body)
    except DecimalException as error:
        raise ValueError(
            "invalid decimal arithmetic in calculation expression"
        ) from error
    if not math.isfinite(result):
        raise ValueError("calculation expression returned a non-finite result")
    return result


def _as_mapping(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return dict(value)
    if hasattr(value, "model_dump"):
        raw = value.model_dump(mode="json")
        if isinstance(raw, dict):
            return raw
    if hasattr(value, "__dict__"):
        return dict(vars(value))
    raise TypeError("assessment value must be an object")


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, (list, tuple, set)):
        return []
    return [text for item in value if (text := _rubric_text(item))]


def _rubric_text(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        for key in ("point", "text", "condition", "rule", "description", "answer"):
            text = value.get(key)
            if isinstance(text, str) and text.strip():
                return text.strip()
    return ""


def _semantic_text(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (list, tuple, set)):
        return "\n".join(filter(None, (_semantic_text(item) for item in value)))
    if not isinstance(value, dict):
        return ""
    fields = (
        "text",
        "answer",
        "point",
        "condition",
        "rule",
        "alternatives",
        "allow",
        "notes",
        "partial_credit_boundaries",
        "follow_through_rules",
    )
    return "\n".join(text for key in fields if (text := _semantic_text(value.get(key))))


def _requirement_present(
    requirement: str,
    *,
    normalised_text: str,
    segments: list[str],
    threshold: float,
    allow_concept_coverage: bool = False,
) -> bool:
    normalised_requirement = _normalise(requirement)
    if normalised_requirement and normalised_requirement in normalised_text:
        return True
    if any(
        content_similarity(requirement, segment, width=1) >= threshold
        for segment in segments
    ):
        return True
    return allow_concept_coverage and any(
        _concept_coverage(requirement, segment) >= 0.4 for segment in segments
    )


_CONCEPT_STOP_WORDS = {
    "a",
    "an",
    "and",
    "can",
    "for",
    "from",
    "help",
    "in",
    "its",
    "may",
    "of",
    "or",
    "other",
    "per",
    "potentially",
    "the",
    "this",
    "to",
    "with",
}
_CONCEPT_ALIASES = {
    "bought": "purchase",
    "buy": "purchase",
    "buying": "purchase",
    "competed": "compete",
    "competes": "compete",
    "competition": "compete",
    "competitive": "compete",
    "customers": "customer",
    "economies": "economy",
    "encourages": "encourage",
    "improves": "improve",
    "increases": "increase",
    "orders": "order",
    "prices": "price",
    "purchased": "purchase",
    "purchases": "purchase",
    "purchasing": "purchase",
    "retains": "retain",
    "sales": "sale",
    "sold": "sale",
    "suppliers": "supplier",
}


def _concept_coverage(requirement: str, candidate: str) -> float:
    expected = _concept_tokens(requirement)
    actual = _concept_tokens(candidate)
    if not expected or not actual:
        return 0.0
    overlap = len(expected & actual)
    minimum_overlap = 1 if len(expected) == 1 else 2
    return overlap / len(expected) if overlap >= minimum_overlap else 0.0


def _concept_tokens(value: str) -> set[str]:
    value = re.sub(
        r"^\s*(?:reason|explanation|point|step)\s*\d*\s*:\s*",
        "",
        value,
        flags=re.IGNORECASE,
    )
    tokens = set(re.findall(r"[a-z]+", value.casefold())) - _CONCEPT_STOP_WORDS
    return {_CONCEPT_ALIASES.get(token, token) for token in tokens}


def _numbers(value: str) -> list[float]:
    # Match the complete currency amount so both -£20 and £-20 retain their sign.
    return [
        float(match.group().replace("£", "").replace("−", "-").replace(",", ""))
        for match in re.finditer(rf"{MONEY}|{NUMBER}", value)
    ]


def _normalise(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


def _normalise_choice_answer(answer: str, choices: list[Any]) -> str:
    options = [str(choice).strip() for choice in choices]
    if not answer or not options or any(not option for option in options):
        return answer
    normalised_answer = _closed_normalise(answer)
    exact = [
        option for option in options if _closed_normalise(option) == normalised_answer
    ]
    if len(exact) == 1:
        return exact[0]
    label = re.fullmatch(r"(?:option\s*)?([a-d])", normalised_answer)
    if label:
        index = ord(label.group(1)) - ord("a")
        if index < len(options):
            return options[index]
    # A bare number may be a wrong calculation. Never silently interpret it
    # as a position if the displayed choices are amounts, rates or numbers.
    if re.fullmatch(r"[1-9]", normalised_answer) and not any(
        numeric_choice_identity(option) for option in options
    ):
        index = int(normalised_answer) - 1
        if 0 <= index < len(options):
            return options[index]
    return answer
