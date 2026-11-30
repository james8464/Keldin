# Source-scope rules shared by item review and assessment export.

from __future__ import annotations

import re
from typing import Any

from Backend.Core.assessment_quality import numeric_tokens

_OWNED_SOURCE_KEYS = frozenset(
    {
        "candidate_source",
        "referenced_question_data",
        "source_data",
        "numeric_input_contract",
        "selected_response_contract",
        "cs_input_contract",
        "sql_answer_contract",
        "calculation_variables",
        "opening_balances",
        "transactions_at_start_of_year",
        "adjustment_source_data",
    }
)

_OPTION_SOURCE_CUE = re.compile(
    r"\b(?:appendix|appendices|cases?|charts?|extracts?|figures?|sources?|tables?)"
    r"\s+(?:\d+[a-z]?|(?-i:[A-Z]))\b"
    r"|\b(?:(?:the|this|that|these|following|provided|supplied)\s+"
    r"|(?:use|using|from|according to|based on)\s+(?:(?:the|this|that)\s+)?)"
    r"(?:appendix|appendices|cases?|charts?|data|evidence|extracts?|figures?|information|sources?|tables?)\b"
    r"(?!\s+(?:structures?|types?|protection|security|codes?|documents?|technology|of\s+(?:finance|funding|income))\b)"
    r"|\b(?:charts?|data|evidence|extracts?|figures?|information|sources?|tables?)"
    r"\s+(?:above|below|provided|supplied|shown)\b",
    flags=re.IGNORECASE,
)


def _uses_option_chart(question: dict[str, Any], option: dict[str, Any]) -> bool:
    labels, values = option.get("chart_labels"), option.get("chart_values")
    return (
        question.get("source_dependency") == "figure"
        and isinstance(labels, list)
        and isinstance(values, list)
        and len(labels) == len(values) > 0
    )


def printed_stimulus_id(references: list[str], index: int, text: str) -> str:
    heading = re.match(
        r"^\s*((?:Extract|Figure|Chart|Table|Diagram)\s+(?:[A-Z]|\d+(?:\.\d+)*))\s*[:.]",
        text,
        re.IGNORECASE,
    )
    if heading:
        label = heading.group(1)

        def normalized(value: str) -> str:
            return re.sub(r"[\s_-]+", "", value).casefold()

        return next(
            (ref for ref in references if normalized(ref) == normalized(label)),
            label,
        )
    if index <= len(references):
        reference = references[index - 1]
        if not re.match(r"^(?:figure|chart|table|diagram)\b", reference, re.IGNORECASE):
            return reference
    return f"stimulus-{index}"


def declared_context_figure_id(
    references: list[str], context: dict[str, Any]
) -> str | None:
    figure = context.get("figure")
    if not isinstance(figure, dict) or type(figure.get("number")) not in (str, int):
        return None
    if not isinstance(figure.get("series"), list) or not figure["series"]:
        return None
    identifier = f"Figure {figure['number']}"
    return identifier if identifier in references else None


def corrected_source_bindings(
    question: dict[str, Any], option: dict[str, Any]
) -> dict[str, Any] | None:
    """Only change the replay identity when the old projection differed."""
    if owns_shared_source(question, option=option) or not uses_shared_option_source(
        question, option
    ):
        return None
    references = question.get("source_references") or []
    context = question.get("authoring_context") or {}
    stimulus = option.get("stimulus") or []
    legacy_ids = [
        references[index - 1] if index <= len(references) else f"stimulus-{index}"
        for index in range(1, len(stimulus) + 1)
    ]
    ids = [
        printed_stimulus_id(references, index, text)
        for index, text in enumerate(stimulus, start=1)
    ]
    figure_id = declared_context_figure_id(references, context)
    if ids == legacy_ids and (not figure_id or figure_id in ids):
        return None
    return {"printed_stimulus_ids": ids, "declared_figure_id": figure_id}


def owns_shared_source(
    question: dict[str, Any], *, option: dict[str, Any] | None = None
) -> bool:
    owned = _OWNED_SOURCE_KEYS.intersection(question.get("authoring_context") or {})
    # Operands derived from a printed option chart are not a separate source.
    if owned == {"calculation_variables"} and option is not None:
        return not _uses_option_chart(question, option)
    return bool(owned)


# Specific material cues refer to extracts; topic nouns alone do not.
def uses_shared_option_source(question: dict[str, Any], option: dict[str, Any]) -> bool:
    if question.get("source_references") or _uses_option_chart(question, option):
        return True
    prompt = str(question.get("prompt", ""))
    if _OPTION_SOURCE_CUE.search(prompt):
        return True
    title = str(option.get("title", "")).strip()
    return (
        question.get("kind") != "multiple_choice"
        and not numeric_tokens(prompt)
        and bool(title)
        and title.casefold() in prompt.casefold()
    )


def shared_source_requires_context(
    question: dict[str, Any], option: dict[str, Any]
) -> bool:
    context = question.get("authoring_context") or {}
    explicit = question.get("contract")
    contract = explicit if explicit is not None else context.get("assessment_contract")
    evidence = contract.get("evidence", []) if isinstance(contract, dict) else []
    return bool(
        evidence
        or owns_shared_source(question, option=option)
        or uses_shared_option_source(question, option)
    )
