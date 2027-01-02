# Write, migrate and validate assessment packages independently of PDF rendering.

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from collections.abc import Iterable
from itertools import pairwise
from pathlib import Path
from typing import Any

from Backend.Core.assessment_objectives import objective_policy_for
from Backend.Core.assessment_prompts import (
    AssessmentPromptTask,
    task_source,
    with_task_review_source,
)
from Backend.Core.assessment_quality import (
    assert_distinct_items,
    item_fingerprint,
    validate_keyed_choice_not_disclosed,
)
from Backend.Core.candidate_identity import (
    DifficultyCandidateProjection,
    difficulty_candidate_projection,
    edexcel_difficulty_candidate_projection,
    shared_difficulty_candidate_projection,
)
from Backend.Core.computer_science_audit import audit_computer_science_blueprint
from Backend.Core.computer_science_authoring import (
    aqa_cs_difficulty_candidate,
    validate_aqa_cs_reviews,
)
from Backend.Core.exam_blueprints import GeneratedOption, GeneratedQuestion
from Backend.Core.generator_registry import generator_capability
from Backend.Core.json_io import decode_evidence, same_json
from Backend.Core.level_of_response import (
    BoardLevelPolicy,
    LevelOfResponseEngine,
    scale_level_policy,
)
from Backend.Core.level_of_response import (
    registered_level_policies as _level_policies,
)
from Backend.Core.mark_scheme_quality import validate_mark_scheme_item
from Backend.Core.open_credit import printed_credit_points
from Backend.Core.reference_demand import (
    assessment_objectives_for_item,
    audit_form_demand,
    profile_for_verified_context,
    verified_reference_profile,
)
from Backend.Core.response_simulation import ResponseSimulator
from Backend.Core.shared_source_scope import (
    bound_extract_scope,
    shared_source_requires_context,
)
from Backend.Core.subjects.accounting import (
    ACCOUNTING_COSTING_ASSESSMENT_SCOPE,
    ACCOUNTING_PARTNERSHIP_ASSESSMENT_SCOPE,
    ACCOUNTING_SHAREHOLDER_ASSESSMENT_SCOPE,
    ACCOUNTING_SYSTEM_ASSESSMENT_SCOPE,
    accounting_partnership_source,
    verify_accounting_employee_dependency,
    verify_accounting_variance_dependency,
    verify_linked_accounting_assessment,
)
from Backend.Core.subjects.accounting_selected_response import (
    accounting_choice_requires_unit_cost_calculation,
    accounting_standalone_transaction,
)
from Backend.Core.subjects.sql_contracts import (
    SQLSourceContract,
    render_sql_schema,
    sql_source_intent_sha256,
)
from Backend.Core.whole_paper_review import (
    WHOLE_PAPER_REVIEW_V1,
    ReviewedPaper,
    ReviewItem,
)

_CANONICAL_WHOLE_PAPER_REVIEW = "whole-paper-review-v2"
_AQA_CS_PAPER_ONE_REVIEW = "aqa-cs-paper-one-printed-credit-review-v1"
_AQA_CS_PAPER_TWO_REVIEW = "aqa-cs-paper-two-printed-credit-review-v1"
_ACCOUNTING_PAPER_ONE_REVIEW = "accounting-paper-one-printed-source-review-v1"
_ACCOUNTING_PAPER_TWO_REVIEW = "accounting-paper-two-printed-source-review-v1"
_EDEXCEL_PAPERS_ONE_TWO_REVIEW = (
    "edexcel-economics-papers-one-two-printed-source-review-v1"
)
_EDEXCEL_PAPER_THREE_REVIEW = "edexcel-economics-paper-three-printed-source-review-v1"
_BUSINESS_PAPER_ONE_REVIEW = "business-paper-one-printed-source-review-v1"
_BUSINESS_CASE_REVIEW = "business-papers-two-three-printed-source-review-v1"
_OCR_THEMES_REVIEW = "ocr-economics-themes-evidence-role-review-v1"
_OCR_MACRO_REVIEW = "ocr-economics-macro-printed-data-review-v1"


# The package cannot be upgraded safely by this application version.
class AssessmentPackageCompatibilityError(ValueError):
    pass


def load_assessment_package(path: Path) -> dict[str, Any]:
    document = decode_evidence(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise AssessmentPackageCompatibilityError(
            "Assessment package must contain a JSON object."
        )
    version = document.get("schema_version", 0)
    if type(version) is not int:
        raise AssessmentPackageCompatibilityError(
            "Assessment package schema version must be an integer."
        )
    if version in (0, 1):
        if type(document.get("preview")) is not bool:
            raise AssessmentPackageCompatibilityError(
                "Assessment package preview must be boolean."
            )
        items = document.get("items")
        if isinstance(items, list):
            _check_item_marks(items)
    if version == 2:
        from Backend.Core.france.pipeline import validate_package

        validate_package(document)
        return document
    if version == 1:
        objective_policy_for(str(document.get("subject", ""))).validate(document)
        return document
    if version == 0:
        return _migrate_schema_zero(document)
    raise AssessmentPackageCompatibilityError(
        f"Assessment package schema version {version} is not supported; "
        "update Keldin and try again."
    )


def _check_item_marks(items: Iterable[object]) -> None:
    for item in items:
        if isinstance(item, dict) and (
            type(item.get("marks")) is not int or item["marks"] <= 0
        ):
            raise ValueError(f"assessment item {item.get('id')} has invalid marks")


def _migrate_schema_zero(document: dict[str, Any]) -> dict[str, Any]:
    required = {"subject", "paper", "preview", "items", "blueprint"}
    if required - set(document):
        raise AssessmentPackageCompatibilityError(
            "Legacy assessment package is incomplete and cannot be upgraded."
        )
    raw_items = document.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        raise AssessmentPackageCompatibilityError(
            "Legacy assessment package has no items to upgrade."
        )
    items: list[dict[str, Any]] = []
    for raw in raw_items:
        if not isinstance(raw, dict) or not str(raw.get("prompt", "")).strip():
            raise AssessmentPackageCompatibilityError(
                "Legacy assessment package contains an invalid item."
            )
        item = dict(raw)
        item["fingerprint"] = item_fingerprint(str(item["prompt"]).strip())
        items.append(item)
    subject = str(document["subject"])
    paper = str(document["paper"])
    migrated = dict(document)
    migrated.update(
        {
            "schema_version": 1,
            "subject": subject,
            "paper": paper,
            "items": items,
            "form_id": _form_id(
                subject=subject,
                paper_number=paper,
                items=items,
            ),
        }
    )
    return migrated


# Write the renderer-independent item record used by release validation.
def write_assessment_package(
    paper: Any,
    path: Path,
    *,
    subject: str,
    paper_number: str,
    preview: bool,
    provider: str | None,
    model: str | None,
    whole_paper_review: ReviewedPaper | None = None,
) -> Path:

    if type(preview) is not bool:
        raise ValueError("Assessment package preview must be boolean.")
    payload = _serialise(paper)
    validate_aqa_cs_reviews(payload, required=not preview)
    objective_policy_for(subject).validate(payload)
    items = _extract_items(
        payload,
        subject=subject,
        paper_number=paper_number,
    )
    _check_item_marks(items)
    if not preview:
        _validate_published_choice_stems(items)
        assert_distinct_items(items)
    form_id = _form_id(
        subject=subject,
        paper_number=paper_number,
        items=items,
    )
    reference_demand = _reference_demand_audit(
        subject=subject,
        paper_number=paper_number,
        items=items,
        preview=preview,
        blueprint=payload,
    )
    document = {
        "schema_version": 1,
        "source_scope_version": 1,
        "form_id": form_id,
        "subject": subject,
        "paper": paper_number,
        "seed": payload.get("seed"),
        "preview": preview,
        "provider": None if preview else provider,
        "model": None if preview else model,
        "items": items,
        "blueprint": payload,
    }
    if whole_paper_review is not None:
        if preview or whole_paper_review.items != whole_paper_review_items(
            paper, subject=subject, paper_number=paper_number
        ):
            raise ValueError("Whole-paper review evidence does not match the export")
        document["whole_paper_review"] = whole_paper_review.receipt(
            policy=_whole_paper_review_policy(subject, paper_number)
        )
    if reference_demand is not None:
        document["reference_demand"] = reference_demand
    if objective_policy_for(subject).computational:
        document["assessment_policy"] = audit_computer_science_blueprint(payload)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            document, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False
        )
        + "\n",
        encoding="utf-8",
    )
    return path


def validate_assessment_package(
    path: Path,
    *,
    subject: str,
    paper_number: str,
    preview: bool,
    provider: str | None,
    model: str | None,
    require_whole_paper_review: bool = False,
) -> dict[str, Any]:
    if type(preview) is not bool:
        raise ValueError("Assessment package preview must be boolean.")
    if type(require_whole_paper_review) is not bool:
        raise ValueError("Whole-paper review requirement must be boolean.")
    document = load_assessment_package(path)
    validate_aqa_cs_reviews(document.get("blueprint", {}), required=not preview)
    objective_policy_for(subject).validate(document)
    expected = (subject, paper_number, preview)
    actual = (
        document.get("subject"),
        document.get("paper"),
        document.get("preview"),
    )
    if actual != expected:
        raise ValueError(
            f"assessment package identity {actual} does not match request {expected}"
        )
    if not preview and (
        document.get("provider") != provider or document.get("model") != model
    ):
        raise ValueError(
            "assessment package provider/model does not match the generation request"
        )
    items = document.get("items")
    if not isinstance(items, list) or not items:
        raise ValueError("assessment package has no items")
    source_scope_version = document.get("source_scope_version", 0)
    if type(source_scope_version) is not int or source_scope_version not in {0, 1}:
        raise AssessmentPackageCompatibilityError(
            "Unsupported assessment source-scope version"
        )
    expected_items = _extract_items(
        document["blueprint"],
        subject=subject,
        paper_number=paper_number,
        scoped_shared_sources=source_scope_version == 1,
    )
    if not same_json(items, expected_items):
        raise ValueError("assessment package exported items differ from the blueprint")
    review_receipt = document.get("whole_paper_review")
    if "whole_paper_review" in document:
        current_policy = _whole_paper_review_policy(subject, paper_number)
        review_policy = (
            review_receipt.get("policy") if isinstance(review_receipt, dict) else None
        )
        if (
            preview
            or source_scope_version != 1
            or not isinstance(review_receipt, dict)
            or not isinstance(review_policy, str)
            or review_policy not in _readable_review_policies(current_policy)
            or (require_whole_paper_review and review_policy != current_policy)
            or type(review_receipt.get("reviewed_items")) is not int
            or not isinstance(review_receipt.get("repaired_ids"), list)
            or not all(
                isinstance(item_id, str) for item_id in review_receipt["repaired_ids"]
            )
            or review_receipt
            != ReviewedPaper(
                whole_paper_review_items(
                    document["blueprint"],
                    subject=subject,
                    paper_number=paper_number,
                    policy=review_policy,
                ),
                tuple(review_receipt["repaired_ids"]),
            ).receipt(policy=review_policy)
        ):
            raise ValueError(
                "Whole-paper review evidence does not match the assessment"
            )
    elif require_whole_paper_review and not preview:
        raise ValueError("Required whole-paper review evidence is absent")
    if require_whole_paper_review and not preview:
        _validate_published_choice_stems(items)
    mark_scheme_reports = []
    if objective_policy_for(subject).computational:
        audit = audit_computer_science_blueprint(document.get("blueprint", {}))
        if not same_json(document.get("assessment_policy"), audit):
            raise ValueError("CS assessment policy evidence is stale or inconsistent")
    response_simulation_reports = []
    for item in items:
        if not isinstance(item, dict):
            raise TypeError("assessment package contains an invalid item")
        prompt = str(item.get("prompt", "")).strip()
        if not prompt or item.get("fingerprint") != item_fingerprint(prompt):
            raise ValueError(
                f"assessment item {item.get('id')} has an invalid fingerprint"
            )
        scheme = item.get("mark_scheme")
        if not isinstance(scheme, list) or not any(
            str(point).strip() for point in scheme
        ):
            raise ValueError(
                f"assessment item {item.get('id')} has no usable mark scheme"
            )
        mark_scheme_reports.append(validate_mark_scheme_item(item))
        simulation = _validate_response_bands(item)
        if simulation:
            response_simulation_reports.append(simulation)
    cross_paper_quality = validate_cross_paper_quality(items)
    reference_demand = _reference_demand_audit(
        subject=subject,
        paper_number=paper_number,
        items=items,
        preview=preview,
        blueprint=document["blueprint"],
    )
    if reference_demand is not None:
        if not same_json(document.get("reference_demand"), reference_demand):
            raise ValueError("assessment package reference-demand evidence is invalid")
        if not preview and not reference_demand.get(
            "build_eligible", reference_demand["passed"]
        ):
            failed = ", ".join(reference_demand["failed_checks"])
            raise ValueError(
                "assessment form is outside its reference-demand tolerance: " + failed
            )
    if not preview:
        assert_distinct_items(items)
    expected_form_id = _form_id(
        subject=subject,
        paper_number=paper_number,
        items=items,
    )
    if document.get("form_id") != expected_form_id:
        raise ValueError("assessment package form identity is invalid")
    return {
        "schema_version": document["schema_version"],
        "form_id": expected_form_id,
        "item_count": len(items),
        "fingerprints_verified": True,
        "authoring_provenance": _authoring_provenance(items),
        "mark_schemes_present": True,
        "mark_scheme_quality": {
            "items_verified": len(mark_scheme_reports),
            "items_with_working": sum(
                report.has_working for report in mark_scheme_reports
            ),
            "items_with_alternatives": sum(
                report.has_alternatives for report in mark_scheme_reports
            ),
            "items_with_credit_limits": sum(
                report.has_credit_limits for report in mark_scheme_reports
            ),
            "items_with_levels": sum(
                report.has_levels for report in mark_scheme_reports
            ),
            "evidence_bindings_verified": sum(
                report.has_evidence_binding for report in mark_scheme_reports
            ),
        },
        "cross_paper_quality": cross_paper_quality,
        "whole_paper_review": review_receipt,
        "reference_demand": reference_demand,
        "path_evidence": reference_demand.get("path_evidence")
        if reference_demand
        else None,
        "response_simulation": {
            "items_verified": len(response_simulation_reports),
            "results": response_simulation_reports,
        },
    }


def _authoring_provenance(items: list[dict[str, Any]]) -> dict[str, Any]:
    values = [str(item.get("provenance", "")).strip() for item in items]
    counts = dict(sorted(Counter(values).items()))
    reviewed_fixed = sum(
        value in {"reviewed-fixed", "reviewed-deterministic-contract"}
        or value == "verified-contract-reviewed"
        or value.startswith("reviewed-seeded-fallback:")
        for value in values
    )
    ai_authored_stem = sum(
        value == "ai-authored-stem-reviewed-contract" for value in values
    )
    ai_authored = sum(
        value == "ai-authored" or value.startswith("ai:") for value in values
    )
    unreviewed = sum(
        value
        in {
            "built-in",
            "deterministic-contract",
            "generator-specific",
            "verified-contract",
        }
        for value in values
    )
    classified = reviewed_fixed + ai_authored_stem + ai_authored + unreviewed
    return {
        "schema_version": 1,
        "items": len(items),
        "counts": counts,
        "reviewed_fixed_items": reviewed_fixed,
        "ai_authored_items": ai_authored,
        "ai_authored_stem_items": ai_authored_stem,
        "unreviewed_or_builtin_items": unreviewed,
        "unknown_items": len(items) - classified,
    }


def _reference_demand_audit(
    *,
    subject: str,
    paper_number: str,
    items: list[dict[str, Any]],
    preview: bool,
    blueprint: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    try:
        capability = generator_capability(subject)
    except ValueError:
        return None
    profile = verified_reference_profile(capability.id, paper_number)
    evidence_context = profile_for_verified_context(profile)
    report = audit_form_demand(items, profile, require_item_evidence=not preview)
    if blueprint is None:
        return report
    from Backend.Core.candidate_paths import (
        audit_candidate_paths,
        topology_from_blueprint,
    )
    from Backend.Core.topic_reference_evidence import audit_topic_bank

    topology = topology_from_blueprint(blueprint, items, capability.id)
    paths = audit_candidate_paths(
        items,
        topology,
        profile,
        evidence_context=evidence_context,
    )
    # Whole printed-item review is separate from candidate selection. Never
    # remove a failed/unreviewed alternative from the review denominator.
    review_failed = [
        name for name in report["failed_checks"] if name.startswith("item_")
    ]
    report["printed_inventory_proxy"] = {
        key: report[key] for key in ("passed", "observed", "distances", "failed_checks")
    }
    report["path_evidence"] = paths
    metric_names = report["observed"].keys()
    report["observed"] = {
        name: {
            key: round(
                sum(row["observed"][name].get(key, 0) for row in paths["paths"])
                / len(paths["paths"]),
                6,
            )
            for key in sorted(
                {key for row in paths["paths"] for key in row["observed"][name]}
            )
        }
        for name in metric_names
    }
    report["observed_weighting_basis"] = (
        "equal-legal-path-descriptive-not-choice-frequency"
    )
    report["gated_distances"] = paths["worst_deviations"]
    report["profile_fit_passed"] = paths["passed"]
    report["evidence_state"] = paths["evidence_state"]
    report["failed_checks"] = review_failed + (
        ["candidate_paths"] if not paths["passed"] else []
    )
    report["passed"] = paths["passed"] and not review_failed
    report["build_eligible"] = not preview and report["passed"]
    if profile.assessment_kind == "question-bank":
        topic = audit_topic_bank(
            items, profile.paper_id.removeprefix("bank-"), profile.topic_records
        )
        report["topic_evidence"] = topic
        report["evidence_state"] = topic["evidence_state"]
        report["profile_fit_passed"] = topic["passed"]
        paths["evidence_state"] = topic["evidence_state"]
        # Insufficient calibration evidence cannot count as a pass. Structural,
        # source/content, correctness and review checks still apply.
        structural_failures = [
            failure
            for row in paths["paths"]
            for failure in row["failed_checks"]
            if failure.startswith(("allocated_", "objective_", "section_"))
        ]
        report["failed_checks"] = list(
            dict.fromkeys(
                [
                    *review_failed,
                    *structural_failures,
                    *(
                        []
                        if topic["passed"]
                        else ["topic_reference_evidence_insufficient"]
                    ),
                ]
            )
        )
        report["passed"] = (
            topic["passed"]
            and not report["failed_checks"]
            and paths["evidence_validation_passed"]
        )
        paths["passed"] = report["passed"]
        report["build_eligible"] = not preview and report["passed"]
        report["build_gate_basis"] = (
            "Reviewed generated-item source support plus structure/correctness/source-content identity/item review; not whole-topic or learner calibration."
        )
    return report


def _validate_published_choice_stems(items: list[dict[str, Any]]) -> None:
    for item in items:
        validate_keyed_choice_not_disclosed(
            item["prompt"], item["choices"], item["correct_choice"], item_id=item["id"]
        )


def _whole_paper_review_policy(subject: str, paper_number: str) -> str:
    if (subject, paper_number) == ("computer_science", "1"):
        return _AQA_CS_PAPER_ONE_REVIEW
    if (subject, paper_number) == ("computer_science", "2"):
        return _AQA_CS_PAPER_TWO_REVIEW
    if (subject, paper_number) == ("accounting_aqa", "1"):
        return _ACCOUNTING_PAPER_ONE_REVIEW
    if (subject, paper_number) == ("accounting_aqa", "2"):
        return _ACCOUNTING_PAPER_TWO_REVIEW
    if subject == "economics" and paper_number in ("1", "2"):
        return _EDEXCEL_PAPERS_ONE_TWO_REVIEW
    if (subject, paper_number) == ("economics", "3"):
        return _EDEXCEL_PAPER_THREE_REVIEW
    if (subject, paper_number) == ("business_aqa", "1"):
        return _BUSINESS_PAPER_ONE_REVIEW
    if subject == "business_aqa" and paper_number in ("2", "3"):
        return _BUSINESS_CASE_REVIEW
    if (subject, paper_number) == ("economics_ocr", "2"):
        return _OCR_MACRO_REVIEW
    if (subject, paper_number) == ("economics_ocr", "3"):
        return _OCR_THEMES_REVIEW
    return _CANONICAL_WHOLE_PAPER_REVIEW


def _readable_review_policies(current_policy: str) -> tuple[str, ...]:
    return (WHOLE_PAPER_REVIEW_V1, _CANONICAL_WHOLE_PAPER_REVIEW, current_policy)


def _business_paper_one_review_context(
    item_path: str, question: dict[str, Any]
) -> tuple[str, ...]:
    from Backend.Core.subjects.selected_response import (
        SelectedResponseContract,
        business_selected_response_printed_table,
    )

    components = item_path.split(".")
    if not (
        len(components) == 6
        and components[:3] == ["sections", "0", "options"]
        and components[-2:] == ["questions", "0"]
    ):
        return ()
    context = question.get("authoring_context") or {}
    raw = context.get("selected_response_contract")
    number = str(question.get("number", ""))
    if not isinstance(raw, dict) or not (number.isascii() and number.isdecimal()):
        return ()
    contract = SelectedResponseContract.model_validate(raw)
    if int(number) == 6:
        from aqabizgen.source_figures import BreakEvenFigure

        return BreakEvenFigure.from_contract(contract).review_context()
    return tuple(
        " | ".join(row)
        for row in business_selected_response_printed_table(int(number), contract)
    )


def _edexcel_section_a_review_context(
    blueprint: dict[str, Any], item_path: str
) -> tuple[str, ...]:
    from Backend.Core.subjects.economics_contracts import EconomicsSource

    components = item_path.split(".")
    if components[0] != "questions" or len(components) < 2:
        return ()
    question = blueprint["questions"][int(components[1])]
    # These are the data/figure pages rendered inline in Papers 1 and 2.
    # A first-part drawing task replaces the supplied figure with text.
    parts = question.get("parts") or ()
    raw = question.get("source_instance")
    if (
        question.get("section") != "A"
        or not isinstance(raw, dict)
        or question.get("stimulus_kind") != raw.get("kind")
        or (parts and parts[0].get("command_word") == "draw")
    ):
        return ()
    source = EconomicsSource.model_validate(raw)
    if not (source.rows or source.values):
        from pastpapergen.models import GraphParams
        from pastpapergen.stimulus_diagrams import printed_diagram_review_context

        diagram = printed_diagram_review_context(
            source.kind,
            GraphParams.from_dict(question.get("graph_params") or {}).to_dict(),
        )
        return (source.context, *diagram) if diagram and source.context else diagram
    content = tuple(sorted(source.printed_givens()))
    if source.context:
        content = (source.context, *content)
    if source.rows:
        return (*content, *(" | ".join(row) for row in source.printed_rows()))
    return (
        *content,
        *(title for title in (source.y_label, source.x_label) if title),
        *(f"{label}: {value}" for label, value in source.printed_points()),
    )


def _edexcel_section_b_review_context(
    blueprint: dict[str, Any], item_path: str
) -> tuple[str, ...] | None:
    from Backend.Core.subjects.economics_contracts import section_b_extract_indices

    path = item_path.split(".")
    if len(path) < 2 or path[0] != "questions":
        return None
    questions = blueprint["questions"]
    question = questions[int(path[1])]
    if question.get("section") != "B":
        return None
    section = [row for row in questions if row.get("section") == "B"]
    reference = question.get("source_reference")
    return tuple(
        f"{label}: {section[index]['source_text']}"
        for position, index in enumerate(section_b_extract_indices(len(section)))
        if (label := f"Extract {chr(65 + position)}") == reference or not reference
    )


def _edexcel_paper_three_review_context(
    blueprint: dict[str, Any], item_path: str
) -> tuple[str, ...] | None:
    from Backend.Core.subjects.economics_contracts import (
        EconomicsSource,
        case_figure_title,
        paper_three_extracts,
    )

    path = item_path.split(".")
    if len(path) < 2 or path[0] != "questions":
        return None
    questions = blueprint["questions"]
    question = questions[int(path[1])]
    section = question.get("section")
    reference = question.get("source_reference", "")
    section_questions = [row for row in questions if row.get("section") == section]
    if section not in {"A", "B"} or len(section_questions) != 5 or not reference:
        return None
    extracts = paper_three_extracts(
        section, [row["source_text"] for row in section_questions]
    )
    figure_owners = (
        {"Figure 1": 0, "Figure 2": 1} if section == "A" else {"Figure 3": 0}
    )
    content = []
    for name in dict.fromkeys(
        re.findall(r"\b(?:Figure [123]|Extract [A-F])\b", reference)
    ):
        if name in extracts:
            content.append(f"{name}: {extracts[name]}")
        elif name in figure_owners:
            raw = section_questions[figure_owners[name]].get("source_instance")
            if raw is None:
                continue
            source = EconomicsSource.model_validate(raw)
            content.append(case_figure_title(int(name[-1])))
            if source.rows:
                content.extend(" | ".join(row) for row in source.printed_case_rows())
            else:
                content.append(source.context)
    return tuple(filter(None, content)) or None


def _business_paper_one_section_b_context(
    blueprint: dict[str, Any], item_path: str
) -> tuple[str, ...] | None:
    prefix = "sections.1.options.0.questions."
    if not item_path.startswith(prefix):
        return None
    position = item_path.removeprefix(prefix)
    # Paper 1 prints two case tables, not the option's generic bookkeeping
    # extracts. Q19 and Q20 are standalone even though they share the option.
    if position not in {"0", "1", "2"}:
        return ()
    from aqabizgen.financials import FinancialPosition, restructuring_printed_rows

    option = blueprint["sections"][1]["options"][0]
    chart_values = option["chart_values"]
    rows = (
        FinancialPosition.from_chart_values(chart_values).printed_rows(option["title"])
        if position in {"0", "1"}
        else restructuring_printed_rows(chart_values)
    )
    return tuple(" | ".join(cell for cell in row if cell) for row in rows if any(row))


def _business_case_figure_context(
    blueprint: dict[str, Any], item_path: str, paper_number: str
) -> tuple[tuple[str, ...], ...]:
    """Group the printed case material by source before comparing tasks."""
    from aqabizgen.source_figures import (
        chart_values,
        printed_index_chart,
        printed_points,
        source_chart_title,
        source_table_rows,
    )

    from Backend.Core.exam_blueprints import GeneratedOption

    parts = item_path.split(".")
    if len(parts) != 6 or parts[::2] != ["sections", "options", "questions"]:
        return ()
    section_index, option_index = int(parts[1]), int(parts[3])
    if option_index != 0 or (paper_number == "3" and section_index != 0):
        return ()
    option = GeneratedOption.model_validate(
        blueprint["sections"][section_index]["options"][option_index]
    )
    if paper_number == "2":
        points = printed_points(option, chart_values(option))
        if section_index == 0:
            chart = printed_index_chart(option, grouped=True)
            return (
                (
                    chart["title"],
                    "Business sales index (labelled), market value index (unlabelled bars)",
                    *(f"{label}: {value}" for label, value in points),
                    *(
                        f"{label} market bar height represents {value:.1f} (not a printed label)"
                        for (label, _), value in zip(
                            points, chart["series"][0]["values"], strict=True
                        )
                    ),
                ),
            )
        return (
            (option.chart_title, *(f"{label}: {value}" for label, value in points)),
        )
    return tuple(
        (
            text,
            f"Extract {extract} figures",
            *(" | ".join(row) for row in source_table_rows(option, extract)),
            source_chart_title(option, extract),
            *(
                f"{label}: {value}"
                for label, value in printed_points(
                    option, chart_values(option, extract)
                )
            ),
        )
        for extract, text in enumerate(option.stimulus, 1)
    )


def _accounting_paper_one_review_context(
    blueprint: dict[str, Any], item_path: str, raw: dict[str, Any]
) -> tuple[str, ...]:
    # Resolve each owned question to the same typed source used by its
    # candidate render route. No arbitrary authoring metadata is public.
    identity = (raw.get("number"), raw.get("rule_id"))
    if item_path.startswith("sections.0.options.0.questions."):
        from aqaaccountgen.case_data import NonCurrentAssetCase, SalesLedgerCase

        if identity == ("12", "statement_extract"):
            model = NonCurrentAssetCase
        elif identity in (
            ("13.1", "ledger_calculation"),
            ("13.2", "accounting_concept"),
        ):
            model = SalesLedgerCase
        else:
            return ()
        option = blueprint["sections"][0]["options"][0]
    elif item_path.startswith("sections.1.options.0.questions."):
        from aqaaccountgen.case_data import IncomeStatementCase

        option = blueprint["sections"][1]["options"][0]
        if identity in (("14.1", "company_statement"), ("14.2", "company_adjustment")):
            model = IncomeStatementCase
        elif identity in (
            ("15.1", "partnership_1"),
            ("15.2", "partnership_2"),
            ("15.3", "partnership_3"),
        ):
            return accounting_partnership_source(
                option, include_appropriation=identity[1] != "partnership_1"
            )
        else:
            return ()
    else:
        return _accounting_decision_review_context(item_path, raw) or ()
    return model.from_chart_values(
        option["title"], option["chart_values"]
    ).candidate_context()


def _accounting_decision_review_context(
    item_path: str, raw: dict[str, Any]
) -> tuple[str, ...] | None:
    identity = (raw.get("number"), raw.get("rule_id"))
    if not item_path.startswith("sections.2.options.0.questions.") or identity not in (
        ("16", "decision_1"),
        ("17", "decision_2"),
    ):
        return None
    from aqaaccountgen.case_data import AccountingSystemCase, ShareholderCase

    source = (raw.get("authoring_context") or {}).get("candidate_source")
    if not isinstance(source, dict):
        raise ValueError("Accounting decision question requires its printed source")
    case = (
        AccountingSystemCase.from_candidate_source(source)
        if identity == ("16", "decision_1")
        else ShareholderCase.from_candidate_source(source)
    )
    return case.review_context(source)


def _accounting_paper_two_review_context(
    blueprint: dict[str, Any],
    item_path: str,
    raw: dict[str, Any],
    context: tuple[str, ...],
) -> tuple[str, ...]:
    printed_decision = _accounting_decision_review_context(item_path, raw)
    if printed_decision is not None:
        return printed_decision
    if (
        raw.get("kind") == "multiple_choice"
        and (raw.get("authoring_context") or {}).get("selected_response_contract")
        and not raw.get("source_references")
    ):
        # These choices carry their own printed facts. Ownership does not make
        # a neighbouring option extract part of the question.
        return ()
    if context:
        for section in (0, 1):
            if item_path.startswith(f"sections.{section}.options.0.questions."):
                # The renderer prints only the first extract in these sections.
                stimulus = blueprint["sections"][section]["options"][0]["stimulus"]
                return tuple(stimulus[:1])
    return context


def _ocr_macro_review_context(
    blueprint: dict[str, Any], item_path: str, raw: dict[str, Any]
) -> tuple[str, ...] | None:
    match item_path, raw.get("rule_id"):
        case "sections.0.options.0.questions.1", "calculation":
            reference = "Figure 1"
            source_index = 2
        case "sections.0.options.0.questions.2", "relationship_3":
            reference = "Figure 1"
            source_index = 2
        case "sections.0.options.0.questions.3", "relationship_4":
            reference = "Table 1"
            source_index = 3
        case _:
            return None
    option = blueprint["sections"][0]["options"][0]
    source = option["questions"][source_index]
    context = source.get("authoring_context") or {}
    figure = context.get("figure") or {}
    current_source = (
        len(figure.get("series", [])) == 2
        if reference == "Figure 1"
        else isinstance(context.get("table"), dict)
    )
    if not current_source:
        # Older blueprints predate the two-series figure and productivity table.
        return None
    if source.get("source_references") != [reference]:
        raise ValueError(f"OCR Macroeconomics is missing source reference {reference}")
    if (
        reference == "Figure 1"
        and (raw.get("authoring_context") or {}).get("figure") != figure
    ):
        raise ValueError("OCR Macroeconomics questions disagree on Figure 1")
    task = _shared_review_task(
        f"sections.0.options.0.questions.{source_index}", source, option, "H460/02"
    )
    evidence = task_source(task).get("evidence", [])
    for record in evidence:
        if record["id"] == reference:
            return (f"{reference}: {record['text']}",)
    raise ValueError(f"OCR Macroeconomics is missing printed evidence for {reference}")


def whole_paper_review_items(
    paper: Any, *, subject: str, paper_number: str, policy: str | None = None
) -> tuple[ReviewItem, ...]:
    """Use the same marked items and source scope as the export package."""
    blueprint = _serialise(paper)
    current_policy = _whole_paper_review_policy(subject, paper_number)
    policy = current_policy if policy is None else policy
    if policy not in _readable_review_policies(current_policy):
        raise AssessmentPackageCompatibilityError(
            "Unsupported whole-paper review policy"
        )
    result = []
    cases: dict[str, tuple[tuple[str, ...], ...]] = {}
    for item in _extract_items(blueprint, subject=subject, paper_number=paper_number):
        raw: Any = blueprint
        item_path = item["id"].rsplit("@", 1)[1]
        for component in item_path.split("."):
            if component:
                raw = raw[int(component)] if isinstance(raw, list) else raw[component]
        options = tuple(
            f"{entry['label']}. {entry['text']}" for entry in item["options"]
        ) or tuple(
            f"{chr(65 + index)}. {choice}"
            for index, choice in enumerate(item["choices"])
        )
        answers = (
            _aqa_cs_printed_credit(raw)
            if policy in {_AQA_CS_PAPER_ONE_REVIEW, _AQA_CS_PAPER_TWO_REVIEW}
            else _whole_paper_answer_evidence(
                _ocr_themes_answer_item(item, raw, blueprint)
                if policy == _OCR_THEMES_REVIEW
                else item,
                canonical=policy != WHOLE_PAPER_REVIEW_V1,
            )
        )
        key = item["correct_choice"]
        if type(key) is int and 0 <= key < len(options):
            answers.append(f"Correct option: {options[key]}")
        elif raw.get("correct_option"):
            label = raw["correct_option"]
            keyed = next(
                (text for text in options if text.startswith(f"{label}. ")), None
            )
            if keyed is None:
                raise ValueError(
                    f"whole-paper review could not resolve the key at {item['id']}"
                )
            answers.append(f"Correct option: {keyed}")
        context = tuple(item["context"])
        demand_source: tuple[str, ...] = ()
        if policy == _ACCOUNTING_PAPER_ONE_REVIEW:
            context += _accounting_paper_one_review_context(blueprint, item_path, raw)
        elif policy == _ACCOUNTING_PAPER_TWO_REVIEW:
            context = _accounting_paper_two_review_context(
                blueprint, item_path, raw, context
            )
        elif policy == _EDEXCEL_PAPERS_ONE_TWO_REVIEW:
            case = _edexcel_section_b_review_context(blueprint, item_path)
            if case is None:
                printed_section = _edexcel_section_a_review_context(
                    blueprint, item_path
                )
                context = tuple(dict.fromkeys((*context, *printed_section)))
            else:
                context = case
        elif policy == _EDEXCEL_PAPER_THREE_REVIEW:
            printed = _edexcel_paper_three_review_context(blueprint, item_path)
            if printed is not None:
                context = printed
        elif policy == _BUSINESS_PAPER_ONE_REVIEW:
            case_source = _business_paper_one_section_b_context(blueprint, item_path)
            context = (
                context + _business_paper_one_review_context(item_path, raw)
                if case_source is None
                else case_source
            )
        elif policy == _BUSINESS_CASE_REVIEW:
            case_path = item_path.rpartition(".questions.")[0]
            if case_path not in cases:
                cases[case_path] = _business_case_figure_context(
                    blueprint, item_path, paper_number
                )
            sources = cases[case_path]
            if paper_number == "2" and sources:
                context += sources[0]
            elif paper_number == "3":
                # The booklet text already appears in context. Keep every figure
                # for leakage checks, but compare the tasks on their own inputs.
                context += tuple(line for source in sources for line in source[1:])
                for number, source in enumerate(sources, 1):
                    reference = f"Extract {number}"
                    if item["prompt"].startswith(f"Using {reference},") and source[
                        0
                    ].startswith(f"{reference}. "):
                        demand_source = source
                        break
        elif policy == _OCR_MACRO_REVIEW:
            printed = _ocr_macro_review_context(blueprint, item_path, raw)
            if printed is not None:
                context = printed
        result.append(
            ReviewItem(
                id=item["id"],
                prompt=item["prompt"],
                mark_scheme="\n".join(answers),
                context=context,
                demand_source=demand_source,
                options=options,
                marks=item["marks"],
                printed_label=(
                    _aqa_cs_printed_review_label(blueprint, item_path, raw)
                    if subject == "computer_science"
                    else None
                ),
                accounting_transaction=(
                    accounting_standalone_transaction(
                        raw["authoring_context"].get("selected_response_contract"),
                        item["prompt"],
                    )
                    if policy == _ACCOUNTING_PAPER_ONE_REVIEW
                    and raw.get("kind") == "multiple_choice"
                    and raw.get("source_dependency") == "stem"
                    and not raw.get("source_references")
                    and not context
                    and isinstance(raw.get("authoring_context"), dict)
                    else None
                ),
            )
        )
    return tuple(result)


def _aqa_cs_printed_review_label(
    blueprint: dict[str, Any], path: str, part: dict[str, Any]
) -> str | None:
    match = re.fullmatch(r"questions\.([0-9]+)\.parts\.[0-9]+", path)
    if match is None:
        return None
    question = blueprint["questions"][int(match[1])]
    number, part_label = question.get("number"), part.get("label")
    if type(number) is not int or not isinstance(part_label, str):
        return None
    label = f"{number:02d}"
    return f"{label}.{part_label}" if len(question["parts"]) > 1 else label


def _aqa_cs_printed_credit(part: dict[str, Any]) -> list[str]:
    marking = part["marking"]
    # A part's total marks are already in ReviewItem. Unallocated point rows do
    # not carry individual marks in the rendered scheme.
    return [
        f"All marks {marking['ao']}",
        *printed_credit_points(marking),
        *(f"A. {entry}" for entry in marking.get("accept", ())),
        *(f"R. {entry}" for entry in marking.get("reject", ())),
        *marking.get("levels", ()),
    ]


def _ocr_themes_answer_item(
    item: dict[str, Any], raw: dict[str, Any], blueprint: dict[str, Any]
) -> dict[str, Any]:
    """Keep the supplied case sentence in context, not in the assessed answer."""
    context = raw.get("authoring_context") or {}
    if not (
        context.get("case_specific_evaluation") is True
        and context.get("preserve_prompt") is True
        and context.get("preserve_mark_scheme") is True
        and raw.get("task_operation") == "judge"
        and raw.get("number") in ("33", "36", "38")
    ):
        return item
    path = item["id"].split("@")[-1].split(".")
    if path[:5] != ["sections", "1", "options", "0", "questions"]:
        return item
    option = blueprint["sections"][1]["options"][0]
    bound = bound_extract_scope(raw, option)
    if bound is None:
        return item
    _, ending, paragraph = bound.extract_text.partition(". ")
    if not ending or not any(
        bound.extract_text == printed for printed in item["context"]
    ):
        return item

    prefix = f"AO2 ({bound.extract_id}): "
    points = item["structured_mark_scheme"]
    for point in points:
        text = point.get("text", "")
        if not (
            text.startswith(prefix)
            and point.get("credit_type") == "guidance"
            and point.get("marks") == 0
        ):
            continue
        fact = text.removeprefix(prefix)
        if fact.endswith(".") and ". " not in fact and paragraph.startswith(f"{fact} "):
            return {
                **item,
                "mark_scheme": [row for row in item["mark_scheme"] if row != text],
                "structured_mark_scheme": [row for row in points if row is not point],
            }
    return item


def _whole_paper_answer_evidence(item: dict[str, Any], *, canonical: bool) -> list[str]:
    points = item["structured_mark_scheme"]
    # Keep plain copies whose JSON encoding would obscure a verbatim citation.
    literal_points = {
        text
        for point in points
        if isinstance(text := point.get("text"), str)
        and json.dumps(text, ensure_ascii=False)[1:-1] == text
    }
    answers = [text for text in item["mark_scheme"] if text not in literal_points]
    if points:
        compact = [
            {
                field: value
                for field, value in point.items()
                if value not in (None, "", [], {})
            }
            for point in points
        ]
        # Package JSON is saved with sorted keys. Hash the same reviewer text
        # before and after storage, regardless of the input mapping order.
        answers.append(
            json.dumps(
                compact,
                ensure_ascii=False,
                sort_keys=canonical,
                separators=(",", ":"),
            )
        )
    return answers


def _serialise(value: Any) -> dict[str, Any]:
    if hasattr(value, "model_dump"):
        raw = value.model_dump(mode="json")
    elif isinstance(value, dict):
        raw = value
    else:
        raise TypeError("assessment package requires a Pydantic model or mapping")
    if not isinstance(raw, dict):
        raise TypeError("assessment package blueprint must serialise to an object")
    return raw


_DiscoveredItem = tuple[str, dict[str, Any], list[str], str, dict[str, Any] | None]


def _discover_assessment_items(blueprint: dict[str, Any]) -> list[_DiscoveredItem]:
    discovered: list[_DiscoveredItem] = []

    def walk(
        value: Any,
        path: list[str],
        inherited_stems: list[str],
        inherited_kind: str = "",
        inherited_provenance: str = "generator-specific",
        inherited_sql_contract: dict[str, Any] | None = None,
        inherited_candidate_parent: dict[str, Any] | None = None,
    ) -> None:
        if isinstance(value, dict):
            provenance = value.get("provenance", inherited_provenance)
            kind = str(
                value.get("kind")
                or value.get("style_id")
                or value.get("stimulus_kind")
                or inherited_kind
            )
            stems = inherited_stems
            stem = value.get("stem")
            if isinstance(stem, str) and stem.strip():
                stems = [*inherited_stems, stem.strip()]
            source_text = value.get("source_text")
            if isinstance(source_text, str) and source_text.strip():
                stems = [*stems, source_text.strip()]
            stimulus = value.get("stimulus")
            if isinstance(stimulus, dict):
                sql_contract = stimulus.get("sql_contract")
                if isinstance(sql_contract, dict):
                    inherited_sql_contract = sql_contract
                stimulus_code = (
                    render_sql_schema(
                        SQLSourceContract.model_validate(sql_contract, strict=True)
                    )
                    if isinstance(sql_contract, dict)
                    else stimulus.get("code", "")
                )
                source_parts = [
                    *stimulus.get("lines", []),
                    *(cell for row in stimulus.get("rows", []) for cell in row),
                    stimulus_code,
                ]
                stems = [
                    *stems,
                    *(str(part).strip() for part in source_parts if str(part).strip()),
                ]
            if isinstance(stimulus, list):
                stimulus_text = " ".join(
                    str(item).strip() for item in stimulus if str(item).strip()
                )
                if stimulus_text:
                    stems = [*stems, stimulus_text]
            prompt = value.get("prompt")
            marks = value.get("marks")
            parts = value.get("parts")
            has_marked_parts = isinstance(parts, list) and any(
                isinstance(part, dict)
                and isinstance(part.get("prompt"), str)
                and bool(part["prompt"].strip())
                and isinstance(part.get("marks"), int)
                for part in parts
            )
            if (
                isinstance(prompt, str)
                and prompt.strip()
                and isinstance(marks, int)
                and not has_marked_parts
            ):
                discovered_value = {**value, "provenance": provenance}
                intent_id = str(value.get("sql_intent_id", ""))
                if inherited_sql_contract is not None:
                    contract = SQLSourceContract.model_validate(
                        inherited_sql_contract, strict=True
                    )
                    discovered_value["_candidate_source_contract"] = (
                        contract.model_dump(mode="json")
                    )
                    if intent_id:
                        try:
                            intent = contract.intents[intent_id]
                        except KeyError as error:
                            raise ValueError(
                                "exported SQL part refers to an unknown intent"
                            ) from error
                        discovered_value.update(
                            {
                                "_answer_intent": intent.model_dump(mode="json"),
                                "_source_intent_sha256": sql_source_intent_sha256(
                                    contract, intent_id
                                ),
                            }
                        )
                discovered.append(
                    (
                        ".".join(path),
                        discovered_value,
                        stems,
                        kind,
                        inherited_candidate_parent,
                    )
                )
            child_stems = (
                [*stems, prompt.strip()]
                if has_marked_parts and isinstance(prompt, str) and prompt.strip()
                else stems
            )
            for key, child in value.items():
                child_candidate_parent = (
                    value
                    if key in {"parts", "questions"}
                    else inherited_candidate_parent
                )
                walk(
                    child,
                    [*path, str(key)],
                    child_stems,
                    kind,
                    provenance,
                    inherited_sql_contract,
                    child_candidate_parent,
                )
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk(
                    child,
                    [*path, str(index)],
                    inherited_stems,
                    inherited_kind,
                    inherited_provenance,
                    inherited_sql_contract,
                    inherited_candidate_parent,
                )

    walk(blueprint, [], [])
    return discovered


def _extract_items(
    blueprint: dict[str, Any],
    *,
    subject: str,
    paper_number: str,
    scoped_shared_sources: bool = True,
) -> list[dict[str, Any]]:
    discovered = _discover_assessment_items(blueprint)
    items: list[dict[str, Any]] = []
    for index, (path, raw, stems, kind, candidate_parent) in enumerate(
        discovered, start=1
    ):
        prompt = str(raw["prompt"]).strip()
        item_id = str(
            raw.get("number")
            or raw.get("label")
            or raw.get("rule_id")
            or f"item-{index}"
        )
        scheme = _scheme_text(raw)
        if subject == "accounting_aqa":
            from Backend.Core.accounting_levels import (
                validate_accounting_level_contract,
            )

            if candidate_parent is not None:
                verify_accounting_employee_dependency(raw, candidate_parent)
                verify_accounting_variance_dependency(raw, candidate_parent)
                context = raw.get("authoring_context") or {}
                receipt = raw.get("difficulty_evidence") or context.get(
                    "difficulty_evidence"
                )
                if isinstance(receipt, dict) and (
                    receipt.get("public_task_operation_evidence") or {}
                ).get("source") in {
                    ACCOUNTING_COSTING_ASSESSMENT_SCOPE,
                    ACCOUNTING_PARTNERSHIP_ASSESSMENT_SCOPE,
                    ACCOUNTING_SHAREHOLDER_ASSESSMENT_SCOPE,
                    ACCOUNTING_SYSTEM_ASSESSMENT_SCOPE,
                }:
                    verify_linked_accounting_assessment(raw, candidate_parent)
            accounting_contract = _assessment_contract(raw)
            validate_accounting_level_contract(raw, accounting_contract)
            if "grouped_level_policy" in accounting_contract or (
                raw.get("scheme_mode") == "levels"
                and accounting_contract.get("accounting_marking_policy")
                == "aqa-accounting-explicit-credit-v1"
            ):
                # Grouped ownership is not a standalone-policy waiver. Apply
                # the same existing grouped checks before exporting the item.
                _validate_response_bands(
                    {
                        **raw,
                        "id": item_id,
                        "subject": subject,
                        "paper": paper_number,
                        "assessment_contract": accounting_contract,
                    }
                )
        item = {
            "id": f"{item_id}@{path}",
            "subject": subject,
            "paper": paper_number,
            "topic_id": raw.get("topic_id") or (candidate_parent or {}).get("topic_id"),
            "marks": raw["marks"],
            "command_word": raw.get("command_word"),
            "intended_demand": raw.get("intended_demand"),
            "expected_minutes": raw.get("expected_minutes"),
            "task_operation": raw.get("task_operation")
            or (raw.get("authoring_context") or {}).get("task_operation")
            or (
                "transform"
                if accounting_choice_requires_unit_cost_calculation(
                    (raw.get("authoring_context") or {}).get(
                        "selected_response_contract"
                    )
                )
                else None
            ),
            "source_dependency": raw.get("source_dependency")
            or (raw.get("authoring_context") or {}).get("source_dependency"),
            "reference_source_dependency": raw.get("reference_source_dependency"),
            "kind": kind,
            "prompt": prompt,
            "context": stems,
            "mark_scheme": scheme,
            "assessment_objectives": assessment_objectives_for_item(raw),
            "scheme_mode": raw.get("scheme_mode") or "points",
            "structured_mark_scheme": _structured_scheme(raw),
            "evidence_ids": _evidence_ids(raw),
            "assessment_contract": _assessment_contract(raw),
            "reference_task_contract": raw.get("reference_task_contract"),
            "fingerprint": item_fingerprint(prompt),
            "provenance": raw.get("provenance", "generator-specific"),
            "choices": raw.get("choices") or [],
            "options": raw.get("options") or [],
            "response_slots": raw.get("response_slots") or [],
            "correct_choice": raw.get("correct_choice"),
            "chart_values": raw.get("chart_values") or [],
            "difficulty_evidence": (
                raw.get("difficulty_evidence")
                if isinstance(raw.get("difficulty_evidence"), dict)
                else (
                    raw.get("authoring_context", {}).get("difficulty_evidence", {})
                    if isinstance(raw.get("authoring_context"), dict)
                    else {}
                )
            ),
        }
        if raw.get("_candidate_source_contract"):
            item["candidate_source_contract"] = raw["_candidate_source_contract"]
        # Unrelated option extracts must not add context demand at export.
        # Keep the complete parent in the immutable candidate identity.
        if (
            scoped_shared_sources
            and isinstance(candidate_parent, dict)
            and isinstance(candidate_parent.get("questions"), list)
            and not shared_source_requires_context(raw, candidate_parent)
        ):
            item["context"] = []
        scoped_task = None
        if bound_extract_scope(raw, candidate_parent or {}) is not None:
            scoped_task = _shared_review_task(
                path, raw, candidate_parent or {}, include_questions=True
            )
            source_evidence = task_source(scoped_task).get("evidence")
            if not isinstance(source_evidence, list):
                raise ValueError("Bound extract requires printed review evidence")
            item["context"] = [record["text"] for record in source_evidence]
            item["evidence_ids"] = [record["id"] for record in source_evidence]
        if raw.get("_answer_intent"):
            item["answer_intent"] = raw["_answer_intent"]
            item["source_intent_sha256"] = raw["_source_intent_sha256"]
        item["difficulty_candidate_projection"] = (
            _export_difficulty_candidate_projection(
                raw=raw,
                parent=candidate_parent,
                item=item,
                subject=subject,
                paper_number=paper_number,
                path=path,
                scoped_task=scoped_task,
            ).model_dump(mode="json")
        )
        items.append(item)
    if not items:
        raise ValueError("assessment blueprint contains no marked question items")
    return items


def _shared_review_task(
    path: str,
    raw: dict[str, Any],
    parent: dict[str, Any],
    paper_code: str = "",
    *,
    include_questions: bool = False,
) -> AssessmentPromptTask:
    _, section_index, _, option_index, _, question_index = path.split(".")
    return AssessmentPromptTask(
        key=(int(section_index), int(option_index), int(question_index)),
        question=GeneratedQuestion.model_validate(raw),
        option=GeneratedOption.model_validate(
            parent if include_questions else {**parent, "questions": []}
        ),
        topic=None,
        paper_code=paper_code,
    )


def _export_difficulty_candidate_projection(
    *,
    raw: dict[str, Any],
    parent: dict[str, Any] | None,
    item: dict[str, Any],
    subject: str,
    paper_number: str,
    path: str,
    scoped_task: AssessmentPromptTask | None = None,
) -> DifficultyCandidateProjection:
    if isinstance(parent, dict) and parent.get("style_id") and parent.get("parts"):
        return aqa_cs_difficulty_candidate(parent, raw)
    edexcel_parent = (
        parent
        if isinstance(parent, dict) and "section" in parent
        else raw
        if "section" in raw
        else None
    )
    if isinstance(edexcel_parent, dict) and (
        "source_instance" in edexcel_parent or "source_reference" in edexcel_parent
    ):
        review_content = item
        receipt = item.get("difficulty_evidence") or {}
        if (receipt.get("public_task_operation_evidence") or {}).get(
            "schema_version"
        ) == 4:
            from pastpapergen.models import QuestionBlueprint, QuestionPart
            from pastpapergen.ollama_client import _question_solver_projection

            question = QuestionBlueprint.model_validate(edexcel_parent)
            part = (
                QuestionPart.model_validate(raw)
                if edexcel_parent is not raw
                else question
            )
            review_content = _question_solver_projection(question, part).item
        return edexcel_difficulty_candidate_projection(
            question=edexcel_parent,
            part=raw,
            review_content=review_content,
        )
    if isinstance(parent, dict) and isinstance(parent.get("questions"), list):
        projection = shared_difficulty_candidate_projection(
            question=raw,
            option=parent,
        )
        if scoped_task is not None:
            return with_task_review_source(projection, scoped_task)
        if (
            (subject, paper_number) == ("business_aqa", "1")
            and path.startswith("sections.1.options.0.questions.")
            and raw.get("rule_id")
            in {"current_ratio", "roce_calculation", "analysis_1"}
        ):
            return with_task_review_source(
                projection, _shared_review_task(path, raw, parent, "7132/1")
            )
        difficulty = item["difficulty_evidence"]
        operation_evidence = (
            difficulty.get("public_task_operation_evidence")
            if isinstance(difficulty, dict)
            else None
        )
        if (
            subject == "economics_ocr"
            and paper_number in {"1", "2"}
            and path.startswith("sections.0.options.0.questions.")
            and raw.get("rule_id")
            in {
                "identification",
                "calculation",
                "comparison",
                "diagram",
                "relationship_3",
                "relationship_4",
                "evaluation_8",
                "evaluation_12",
            }
            and isinstance(operation_evidence, dict)
            and operation_evidence.get("schema_version") == 4
        ):
            return with_task_review_source(
                projection,
                _shared_review_task(path, raw, parent, f"H460/0{paper_number}"),
            )
        if (
            subject == "business_aqa"
            and paper_number in {"2", "3"}
            and isinstance(operation_evidence, dict)
            and (
                operation_evidence.get("schema_version") == 4
                or (
                    paper_number == "2"
                    and operation_evidence.get("schema_version") == 2
                )
            )
        ):
            return with_task_review_source(
                projection,
                _shared_review_task(
                    path,
                    raw,
                    parent,
                    f"7132/{paper_number}",
                    include_questions=paper_number == "2",
                ),
            )
        return projection
    return difficulty_candidate_projection(
        route=f"export-{subject.casefold().replace(' ', '-')}",
        review_content=item,
        identity_content=raw,
    )


def _scheme_text(raw: dict[str, Any]) -> list[str]:
    result: list[str] = []
    for key in ("mark_scheme", "indicative_content"):
        value = raw.get(key)
        if isinstance(value, list):
            result.extend(
                str(item).strip()
                for item in value
                if item is not None and str(item).strip()
            )
    if result:
        return list(dict.fromkeys(result))
    marking = raw.get("marking")
    if isinstance(marking, dict):
        for key in ("points", "accept", "reject", "levels"):
            value = marking.get(key)
            if isinstance(value, list):
                result.extend(
                    str(item).strip()
                    for item in value
                    if item is not None and str(item).strip()
                )
        if result:
            return result
    breakdown = str(raw.get("mark_breakdown") or "").strip()
    return [breakdown] if breakdown else []


def _structured_scheme(raw: dict[str, Any]) -> list[dict[str, Any]]:
    structured = raw.get("structured_mark_scheme")
    if isinstance(structured, list):
        return [point for point in structured if isinstance(point, dict)]
    marking = raw.get("marking")
    if not isinstance(marking, dict):
        return []
    objective = str(marking.get("ao", "")).upper() or None
    accepts = [str(value) for value in marking.get("accept", [])]
    rejects = [str(value) for value in marking.get("reject", [])]
    levels = [str(value) for value in marking.get("levels", [])]
    points = [str(value) for value in marking.get("points", [])]
    result = [
        {
            "text": point,
            "marks": 0,
            "credit_type": "point",
            "assessment_objective": objective,
            "alternatives": accepts,
            "do_not_accept": rejects,
        }
        for point in points
    ]
    result.extend(
        {
            "text": level,
            "marks": 0,
            "credit_type": "level",
            "assessment_objective": objective,
        }
        for level in levels
    )
    return result


def _evidence_ids(raw: dict[str, Any]) -> list[str]:
    values: list[str] = []
    references = raw.get("source_references")
    if isinstance(references, list):
        values.extend(str(value).strip() for value in references)
    reference = str(raw.get("source_reference", "")).strip()
    if reference:
        values.append(reference)
    contract = raw.get("contract")
    if isinstance(contract, dict):
        allowed = contract.get("allowed_evidence_ids")
        if isinstance(allowed, list):
            values.extend(str(value).strip() for value in allowed)
    return list(dict.fromkeys(value for value in values if value))


def _assessment_contract(raw: dict[str, Any]) -> dict[str, Any]:
    context = raw.get("authoring_context")
    grouped = {
        field: context[field]
        for field in ("grouped_level_policy", "accounting_marking_policy")
        if isinstance(context, dict) and field in context
    }
    instance_contract = raw.get("assessment_contract")
    if isinstance(instance_contract, dict) and instance_contract:
        return {**instance_contract, **grouped}
    contract = raw.get("contract")
    if isinstance(contract, dict):
        return {**contract, **grouped}
    if not isinstance(context, dict):
        return {}
    fields = (
        "expected_answer_form",
        "completion_time_minutes",
        "prerequisite_knowledge",
        "misconception_targets",
        "observable_mark_points",
        "valid_alternatives",
        "partial_credit_boundaries",
        "common_errors",
        "follow_through_rules",
        "level_policy_id",
        "grouped_level_policy",
        "accounting_marking_policy",
    )
    return {field: context[field] for field in fields if field in context}


def _validate_response_bands(item: dict[str, Any]) -> dict[str, Any] | None:
    contract = item.get("assessment_contract")
    if isinstance(contract, dict) and "grouped_level_policy" in contract:
        return _validate_grouped_reason_bands(item, contract)
    if (
        isinstance(contract, dict)
        and contract.get("accounting_marking_policy")
        == "aqa-accounting-explicit-credit-v1"
        and item.get("scheme_mode") == "levels"
    ):
        raise ValueError(
            f"assessment item {item.get('id')} grouped level policy is missing"
        )
    if item.get("subject") == "accounting_aqa":
        from Backend.Core.accounting_levels import validate_accounting_level_contract

        validate_accounting_level_contract(item, contract or {})
    if item.get("scheme_mode") != "levels":
        return None
    if not isinstance(contract, dict):
        return None
    policy_id = contract.get("level_policy_id")
    if not isinstance(policy_id, str) or not policy_id:
        return None
    try:
        policy = _level_policies()[policy_id]
    except KeyError as error:
        raise ValueError(
            f"assessment item {item.get('id')} uses unknown level policy {policy_id}"
        ) from error
    points = contract.get("observable_mark_points")
    if not isinstance(points, list) or not points:
        points = [
            str(point.get("text", "")).strip()
            for point in item.get("structured_mark_scheme", [])
            if isinstance(point, dict)
            and int(point.get("marks", 0) or 0) > 0
            and str(point.get("text", "")).strip()
        ]
    if not points:
        raise ValueError(
            f"assessment item {item.get('id')} cannot simulate level responses "
            "without observable mark points"
        )
    simulated_item = {
        "id": item.get("id"),
        "prompt": item.get("prompt"),
        "authoring_context": {
            "observable_mark_points": points,
            "misconception_targets": contract.get("misconception_targets", []),
        },
    }
    responses = ResponseSimulator().responses(simulated_item)
    scaled = scale_level_policy(policy, int(item["marks"]))
    decisions = [
        LevelOfResponseEngine().mark(response, scaled) for response in responses
    ]
    marks = [decision.mark for decision in decisions]
    if any(left >= right for left, right in pairwise(marks)):
        raise ValueError(
            f"assessment item {item.get('id')} level scheme cannot distinguish "
            f"weak, average and excellent responses: {marks}"
        )
    if any(
        len(decision.annotations) != scaled.maximum_mark
        or any(not annotation.reason for annotation in decision.annotations)
        for decision in decisions
    ):
        raise ValueError(
            f"assessment item {item.get('id')} has incomplete mark annotations"
        )
    return {
        "item_id": item.get("id"),
        "policy_id": policy_id,
        "bands": [response.band for response in responses],
        "marks": marks,
        "monotonic": True,
        "annotations_complete": True,
    }


def _validate_grouped_reason_bands(
    item: dict[str, Any], contract: dict[str, Any]
) -> dict[str, Any]:
    def invalid(detail: str) -> ValueError:
        return ValueError(
            f"assessment item {item.get('id')} grouped level policy {detail}"
        )

    declared = contract["grouped_level_policy"]
    if (
        not isinstance(declared, dict)
        or set(declared)
        != {"id", "schema_version", "distinct_reasons_required", "groups", "levels"}
        or declared.get("id") != "aqa-accounting-two-reasons-v1"
        or type(declared.get("schema_version")) is not int
        or declared["schema_version"] != 1
        or declared.get("distinct_reasons_required") is not True
        or item.get("subject") not in {"accounting_aqa", "accounting"}
        or str(item.get("paper")) != "1"
        or type(item.get("marks")) is not int
        or item["marks"] != 6
        or item.get("scheme_mode") != "levels"
        or str(item.get("command_word", "")).casefold() != "explain"
    ):
        raise invalid("is missing, malformed or outside its supported Accounting task")
    groups = declared["groups"]
    if not isinstance(groups, list) or len(groups) != 2:
        raise invalid("requires two distinct three-mark reason groups")
    seen_features: set[str] = set()
    for group, expected_id in zip(
        groups, ("first_reason", "second_reason"), strict=True
    ):
        if (
            not isinstance(group, dict)
            or set(group)
            != {"id", "maximum_mark", "assessment_objective", "observable_mark_points"}
            or group.get("id") != expected_id
            or type(group.get("maximum_mark")) is not int
            or group["maximum_mark"] != 3
            or group.get("assessment_objective") != "AO1"
        ):
            raise invalid("has invalid reason identities, caps or objectives")
        features = group["observable_mark_points"]
        if (
            not isinstance(features, list)
            or len(features) != 3
            or any(not isinstance(text, str) or not text.strip() for text in features)
        ):
            raise invalid(
                "requires identification, development and business-benefit features"
            )
        normalised = {" ".join(text.casefold().split()) for text in features}
        if len(normalised) != 3 or seen_features.intersection(normalised):
            raise invalid("repeats a reason or its credit features")
        seen_features.update(normalised)
    levels = declared["levels"]
    if not isinstance(levels, list) or len(levels) != 4:
        raise invalid("requires the complete per-reason zero-to-three grid")
    for level, coverage, row in zip(
        range(4), (0.0, 0.01, 0.5, 0.75), levels, strict=True
    ):
        if (
            not isinstance(row, dict)
            or set(row)
            != {
                "level",
                "minimum_mark",
                "maximum_mark",
                "minimum_coverage",
                "descriptor",
            }
            or any(
                type(row.get(key)) is not int or row[key] != level
                for key in ("level", "minimum_mark", "maximum_mark")
            )
            or type(row.get("minimum_coverage")) not in {int, float}
            or row["minimum_coverage"] != coverage
            or not isinstance(row.get("descriptor"), str)
            or not row["descriptor"].strip()
        ):
            raise invalid("has an invalid per-reason level descriptor")
    points = item.get("structured_mark_scheme")
    if not isinstance(points, list) or any(
        not isinstance(point, dict) for point in points
    ):
        raise invalid("has no structured reason budgets")
    awarded = [point for point in points if point.get("marks", 0)]
    if len(awarded) != 2 or any(
        type(point.get("marks")) is not int
        or point["marks"] != 3
        or point.get("credit_type") != "level"
        or point.get("assessment_objective") != "AO1"
        for point in awarded
    ):
        raise invalid("does not match two distinct three-mark structured budgets")
    policy = BoardLevelPolicy(
        id=declared["id"],
        board="aqa",
        maximum_mark=3,
        levels=levels,
        misconception_cap_level=1,
    )
    reports = []
    totals = [0, 0, 0]
    for group in groups:
        responses = ResponseSimulator().responses(
            {
                "id": f"{item.get('id')}:{group['id']}",
                "prompt": item.get("prompt"),
                "authoring_context": {
                    "observable_mark_points": group["observable_mark_points"],
                    "misconception_targets": contract.get("misconception_targets", []),
                },
            }
        )
        decisions = [
            LevelOfResponseEngine().mark(response, policy) for response in responses
        ]
        marks = [decision.mark for decision in decisions]
        if marks != [1, 2, 3] or any(
            len(decision.annotations) != 3
            or any(not note.reason for note in decision.annotations)
            for decision in decisions
        ):
            raise invalid(
                "cannot distinguish its synthetic response bands with complete annotations"
            )
        totals = [total + mark for total, mark in zip(totals, marks, strict=True)]
        reports.append({"id": group["id"], "maximum_mark": 3, "marks": marks})
    return {
        "item_id": item.get("id"),
        "policy_id": declared["id"],
        "simulation_kind": "synthetic-grouped-reasons",
        "groups": reports,
        "bands": ["weak", "average", "excellent"],
        "marks": totals,
        "monotonic": True,
        "annotations_complete": True,
    }


# Validate cross-item clues and return the paper's assessment balance.
def validate_cross_paper_quality(items: list[dict[str, Any]]) -> dict[str, Any]:

    topics: Counter[str] = Counter()
    objectives: Counter[str] = Counter()
    commands: Counter[str] = Counter()
    demand: Counter[str] = Counter()
    fingerprints: set[tuple[str, str]] = set()
    total_marks = 0
    for item in items:
        item_id = str(item.get("id", "unknown"))
        prompt = str(item.get("prompt", "")).strip()
        normalised = " ".join(prompt.casefold().split())
        context = item.get("context")
        context_key = (
            " ".join(" ".join(str(value).casefold().split()) for value in context)
            if isinstance(context, list)
            else ""
        )
        fingerprint = (normalised, context_key)
        if fingerprint in fingerprints:
            raise ValueError(f"cross-paper duplication at item {item_id}")
        fingerprints.add(fingerprint)
        if re.search(
            r"\b(?:the\s+)?correct answer\s+is\b|\banswer\s*:", prompt, re.IGNORECASE
        ):
            raise ValueError(f"assessment item {item_id} contains answer leakage")
        if re.match(
            r"^(?:it|they|this|these|those)\s+"
            r"(?:is|are|was|were|causes?|means?|shows?|suggests?)\b",
            prompt,
            re.IGNORECASE,
        ) and not (
            isinstance(context, list) and any(str(value).strip() for value in context)
        ):
            raise ValueError(
                f"assessment item {item_id} has an ambiguous opening pronoun"
            )
        if _contains_non_finite(item):
            raise ValueError(f"assessment item {item_id} contains non-finite data")
        marks = int(item.get("marks", 0) or 0)
        total_marks += marks
        topic = str(item.get("topic_id", "") or "unclassified")
        command = str(item.get("command_word", "") or "unclassified")
        band = str(item.get("intended_demand", "") or "unclassified")
        topics[topic] += marks
        commands[command] += 1
        demand[band] += 1
        for objective, allocated in dict(
            item.get("assessment_objectives") or {}
        ).items():
            objectives[str(objective)] += int(allocated)
    return {
        "items": len(items),
        "total_marks": total_marks,
        "topics_by_mark": dict(sorted(topics.items())),
        "assessment_objectives": dict(sorted(objectives.items())),
        "command_words": dict(sorted(commands.items())),
        "demand": dict(sorted(demand.items())),
        "duplicates": 0,
        "answer_leakage": 0,
        "ambiguous_opening_pronouns": 0,
        "non_finite_data": 0,
    }


def _contains_non_finite(value: Any) -> bool:
    if isinstance(value, float):
        return not math.isfinite(value)
    if isinstance(value, dict):
        return any(_contains_non_finite(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return any(_contains_non_finite(item) for item in value)
    return False


def _form_id(
    *,
    subject: str,
    paper_number: str,
    items: list[dict[str, Any]],
) -> str:
    identity = {
        "subject": subject,
        "paper": paper_number,
        "items": [
            {
                "id": item.get("id"),
                "marks": item.get("marks"),
                "fingerprint": item.get("fingerprint"),
                "mark_scheme": item.get("mark_scheme"),
            }
            for item in items
        ],
    }
    digest = hashlib.sha256(
        json.dumps(
            identity,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("utf-8")
    ).hexdigest()
    return f"{subject}-{paper_number}-{digest[:20]}"
