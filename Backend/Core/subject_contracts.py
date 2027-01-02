# Shared subject interfaces, independent of plugin implementations and discovery.

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Protocol, TypeGuard, runtime_checkable


@dataclass(frozen=True)
class SubjectValidation:
    passed: bool
    diagnostics: tuple[str, ...] = ()


@runtime_checkable
class SubjectPlugin(Protocol):
    @property
    def id(self) -> str: ...

    def validate_item(self, item: Any) -> SubjectValidation: ...

    def solve(self, item: Any) -> Any: ...

    def render_visual(self, specification: Any) -> Any: ...

    def validate_scheme(self, item: Any, scheme: Any) -> SubjectValidation: ...

    def calibration_features(self, item: Any) -> dict[str, float | str]: ...


def has_text(value: object) -> TypeGuard[str]:
    """Validate a required text field without stringifying JSON null or containers."""
    return isinstance(value, str) and bool(value.strip())


def has_answer(value: object) -> bool:
    """A numeric zero is a valid answer, even though it is false in a truth test."""
    if isinstance(value, Decimal):
        return value.is_finite()
    if isinstance(value, float):
        return math.isfinite(value)
    return type(value) is int or has_text(value)


def has_mark_points(scheme: object) -> bool:
    if not isinstance(scheme, dict):
        return False
    points = scheme.get("mark_points")
    return (
        isinstance(points, list)
        and bool(points)
        and all(has_text(point) for point in points)
    )
