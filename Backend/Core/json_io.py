# Read JSON evidence with one consistent decoding policy.

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any


def read_json(path: Path) -> Any:
    """Read one UTF-8 JSON document.

    Decoding errors propagate as `json.JSONDecodeError` so callers keep their
    existing failure handling. Shape validation stays with the caller unless it
    uses `read_json_object`.
    """
    return json.loads(path.read_text(encoding="utf-8"))


def read_json_object(path: Path) -> dict[str, Any]:
    """Read one JSON object, rejecting arrays and scalar documents."""
    value = read_json(path)
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return value


def _unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate JSON field in saved evidence")
    return fields


def _finite_number(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("Non-finite JSON number in saved evidence")
    return value


def decode_evidence(data: str | bytes) -> Any:
    """Preserve a single interpretation of stored model and assessment evidence."""
    return json.loads(
        data,
        object_pairs_hook=_unique_fields,
        parse_constant=_finite_number,
        parse_float=_finite_number,
    )


def same_json(left: object, right: object) -> bool:
    """Compare stored and regenerated JSON without equating booleans with numbers.

    Object key order is immaterial. Array order and integer versus floating-point
    representations are significant. Non-finite values are invalid evidence.
    """
    return json.dumps(left, sort_keys=True, allow_nan=False) == json.dumps(
        right, sort_keys=True, allow_nan=False
    )
