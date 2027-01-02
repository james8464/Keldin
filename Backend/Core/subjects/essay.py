# Check essay-item provenance through the shared subject interface.

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from Backend.Core.subject_contracts import SubjectValidation, has_text

_EVIDENCE_FIELDS = {
    "psychology": ("study",),
    "geography": ("case_study", "source_extract"),
    "sociology": ("theorist", "source_extract"),
    "history": ("interpretation", "source_extract"),
    "english-literature": ("extract", "quotation"),
}


@dataclass(frozen=True)
class EssaySubjectPlugin:
    id: str

    def validate_item(self, item: Any) -> SubjectValidation:
        if not isinstance(item, dict):
            return SubjectValidation(False, ("item must be an object",))
        diagnostics: list[str] = []
        if not has_text(item.get("question")):
            diagnostics.append("question text is required")
        marks = item.get("marks")
        if not isinstance(marks, int) or isinstance(marks, bool) or marks <= 0:
            diagnostics.append("marks must be a positive integer")

        evidence_present = any(
            item.get(field) not in (None, "")
            for field in _EVIDENCE_FIELDS.get(self.id, ())
        )
        if evidence_present:
            diagnostics.extend(_validate_provenance(item.get("source_provenance")))

        if not has_text(item.get("answer")):
            diagnostics.append("indicative content is required")
        if (
            type(marks) is int
            and marks >= 12
            and not has_text(item.get("level_policy_id"))
        ):
            diagnostics.append("extended responses require a level policy ID")
        if self.id == "english-literature" and not has_text(item.get("option_route")):
            diagnostics.append("English Literature items require an option route")
        if self.id == "history":
            chronology = item.get("chronology")
            if chronology is not None and not _chronological(chronology):
                diagnostics.append("history chronology must be in chronological order")
        return SubjectValidation(not diagnostics, tuple(diagnostics))

    def solve(self, item: Any) -> Any:
        validation = self.validate_item(item)
        if not validation.passed:
            raise ValueError("; ".join(validation.diagnostics))
        return item["answer"]

    def render_visual(self, specification: Any) -> Any:
        allowed = {
            "psychology": {"data-table", "distribution", "study-design"},
            "geography": {"chart", "cross-section", "map", "transect"},
            "sociology": {"data-table", "source-panel"},
            "history": {"source-panel", "timeline"},
            "english-literature": {"extract-panel", "text-comparison"},
        }
        kind = specification.get("kind") if isinstance(specification, dict) else None
        if not isinstance(kind, str) or kind not in allowed.get(self.id, set()):
            raise ValueError(f"unsupported {self.id} visual kind")
        return specification

    def validate_scheme(self, item: Any, scheme: Any) -> SubjectValidation:
        if not isinstance(scheme, dict):
            return SubjectValidation(False, ("mark scheme must be an object",))
        diagnostics: list[str] = []
        content = scheme.get("indicative_content")
        if not has_text(content) and not (
            isinstance(content, list)
            and content
            and all(has_text(point) for point in content)
        ):
            diagnostics.append("mark scheme requires indicative content")
        marks = item.get("marks") if isinstance(item, dict) else None
        if type(marks) is not int or marks <= 0:
            diagnostics.append("marks must be a positive integer")
        elif marks >= 12:
            if not has_text(item.get("level_policy_id")) or scheme.get(
                "level_policy_id"
            ) != item.get("level_policy_id"):
                diagnostics.append("mark scheme level policy does not match the item")
            if not _has_descriptors(scheme.get("levels")):
                diagnostics.append(
                    "extended response scheme requires level descriptors"
                )
        return SubjectValidation(not diagnostics, tuple(diagnostics))

    def calibration_features(self, item: Any) -> dict[str, float | str]:
        payload = item if isinstance(item, dict) else {}
        return {
            "subject": self.id,
            "marks": float(payload.get("marks", 0)),
            "command": str(payload.get("command", "unknown")),
            "level_policy": str(payload.get("level_policy_id", "none")),
        }


def _chronological(entries: Any) -> bool:
    if not isinstance(entries, list):
        return False
    if all(type(entry) is int for entry in entries):
        return entries == sorted(entries)
    if not all(has_text(entry) for entry in entries):
        return False
    # Compare year strings numerically, preserving lexical ordering for ISO dates.
    if all(entry.strip().removeprefix("-").isdecimal() for entry in entries):
        years = [Decimal(entry) for entry in entries]
        return years == sorted(years)
    return entries == sorted(entries)


def _has_descriptors(levels: Any) -> bool:
    if isinstance(levels, dict):
        levels = [levels] if "descriptor" in levels else list(levels.values())
    if not isinstance(levels, (list, tuple)):
        return has_text(levels)
    return bool(levels) and all(
        has_text(
            level.get("descriptor")
            if isinstance(level, dict)
            else getattr(level, "descriptor", level)
        )
        for level in levels
    )


def _validate_provenance(value: Any) -> list[str]:
    if not isinstance(value, dict):
        return ["quoted, study, case, or source evidence requires provenance"]
    required = ("source_id", "rights_basis", "verification_hash")
    missing = [field for field in required if not has_text(value.get(field))]
    if missing:
        return [f"source provenance is missing {', '.join(missing)}"]
    if value["rights_basis"] not in {"licensed", "public-domain", "user-supplied"}:
        return ["source provenance has an unsupported rights basis"]
    return []
