# Validate biology items through the shared subject-contract interface.

from __future__ import annotations

from typing import Any

from Backend.Core.subject_contracts import (
    SubjectValidation,
    has_answer,
    has_mark_points,
    has_text,
)


class BiologyPlugin:
    id = "biology"

    def validate_item(self, item: Any) -> SubjectValidation:
        if not isinstance(item, dict):
            return SubjectValidation(False, ("item must be an object",))
        diagnostics: list[str] = []
        if not has_text(item.get("question")):
            diagnostics.append("question text is required")
        marks = item.get("marks")
        if not isinstance(marks, int) or isinstance(marks, bool) or marks <= 0:
            diagnostics.append("marks must be a positive integer")
        if not has_answer(item.get("answer")):
            diagnostics.append("a canonical biological answer is required")
        if item.get("item_kind") == "required-practical":
            if not has_text(item.get("required_practical_id")):
                diagnostics.append("required-practical items need a practical ID")
            if item.get("data") is not None and not has_text(
                item.get("data_provenance")
            ):
                diagnostics.append("practical data needs deterministic provenance")
        if item.get("item_kind") == "magnification":
            for field in ("image_size", "actual_size", "unit"):
                check = has_text if field == "unit" else has_answer
                if not check(item.get(field)):
                    diagnostics.append(f"magnification items require {field}")
        return SubjectValidation(not diagnostics, tuple(diagnostics))

    def solve(self, item: Any) -> Any:
        validation = self.validate_item(item)
        if not validation.passed:
            raise ValueError("; ".join(validation.diagnostics))
        return item["answer"]

    def render_visual(self, specification: Any) -> Any:
        if not isinstance(specification, dict) or specification.get("kind") not in (
            "biological-drawing",
            "data-table",
            "graph",
            "microscope-field",
            "pedigree",
        ):
            raise ValueError("unsupported biology visual kind")
        return specification

    def validate_scheme(self, item: Any, scheme: Any) -> SubjectValidation:
        if not has_mark_points(scheme):
            return SubjectValidation(False, ("mark scheme requires mark points",))
        marks = item.get("marks") if isinstance(item, dict) else None
        if type(marks) is not int or marks <= 0:
            return SubjectValidation(False, ("marks must be a positive integer",))
        if len(scheme["mark_points"]) < marks:
            return SubjectValidation(
                False, ("mark scheme has too few observable points",)
            )
        return SubjectValidation(True)

    def calibration_features(self, item: Any) -> dict[str, float | str]:
        payload = item if isinstance(item, dict) else {}
        return {
            "subject": self.id,
            "marks": float(payload.get("marks", 0)),
            "topic": str(payload.get("topic", "unknown")),
            "practical": str(payload.get("required_practical_id", "none")),
        }
