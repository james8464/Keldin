# Read and validate the configured recommendations for local Ollama models.

from __future__ import annotations

import math
import shutil
import stat
from dataclasses import dataclass
from functools import lru_cache
from itertools import pairwise
from pathlib import Path
from typing import Any

from Backend.Core.json_io import read_json
from Backend.Core.paths import REPO_ROOT

MODEL_RECOMMENDATIONS_PATH = (
    REPO_ROOT / "Resources" / "ollama-model-recommendations.json"
)


@dataclass(frozen=True)
class OllamaModelTier:
    id: str
    minimum_memory_gb: float
    maximum_memory_gb: float | None
    model: str
    download_bytes: int
    validated_for_full_matrix: bool


@dataclass(frozen=True)
class OllamaModelRecommendations:
    default_model: str
    other_model_warning: str
    tiers: tuple[OllamaModelTier, ...]


@lru_cache(maxsize=1)
def model_recommendations() -> OllamaModelRecommendations:
    payload = read_json(MODEL_RECOMMENDATIONS_PATH)
    return parse_model_recommendations(payload)


def parse_model_recommendations(
    payload: dict[str, Any],
) -> OllamaModelRecommendations:
    version = payload.get("schema_version")
    if type(version) is not int or version != 1:
        raise ValueError("unsupported Ollama model recommendation schema")
    default_model = _required_text(payload, "default_model")
    warning = _required_text(payload, "other_model_warning")
    raw_tiers = payload.get("tiers")
    if not isinstance(raw_tiers, list) or not raw_tiers:
        raise ValueError("Ollama model recommendations require at least one tier")

    tiers: list[OllamaModelTier] = []
    for raw in raw_tiers:
        if not isinstance(raw, dict):
            raise ValueError("each Ollama model tier must be an object")
        minimum = _memory_boundary(raw.get("minimum_memory_gb"), "minimum_memory_gb")
        raw_maximum = raw.get("maximum_memory_gb")
        maximum = (
            _memory_boundary(raw_maximum, "maximum_memory_gb")
            if raw_maximum is not None
            else None
        )
        if minimum < 0:
            raise ValueError("minimum_memory_gb must be non-negative")
        if maximum is not None and maximum <= minimum:
            raise ValueError("maximum_memory_gb must be greater than its minimum")
        download = _memory_boundary(raw.get("download_size_gb"), "download_size_gb")
        if download <= 0 or not math.isfinite(download * 10**9):
            raise ValueError("download_size_gb must describe a positive finite size")
        qualified = raw.get("validated_for_full_matrix")
        if type(qualified) is not bool:
            raise ValueError("validated_for_full_matrix must be a boolean")
        tiers.append(
            OllamaModelTier(
                id=_required_text(raw, "id"),
                minimum_memory_gb=minimum,
                maximum_memory_gb=maximum,
                model=_required_text(raw, "model"),
                download_bytes=math.ceil(download * 10**9),
                validated_for_full_matrix=qualified,
            )
        )

    tiers.sort(key=lambda tier: tier.minimum_memory_gb)
    if tiers[0].minimum_memory_gb != 0:
        raise ValueError("Ollama model tiers must begin at zero GB")
    for left, right in pairwise(tiers):
        if left.maximum_memory_gb != right.minimum_memory_gb:
            raise ValueError(
                "Ollama model tiers must be contiguous and non-overlapping"
            )
    if tiers[-1].maximum_memory_gb is not None:
        raise ValueError("the final Ollama model tier must have no upper bound")
    if default_model not in {tier.model for tier in tiers}:
        raise ValueError("default_model must appear in an Ollama model tier")
    return OllamaModelRecommendations(
        default_model=default_model,
        other_model_warning=warning,
        tiers=tuple(tiers),
    )


def default_ollama_model() -> str:
    return model_recommendations().default_model


def handle_local_model_guidance(args: Any) -> int:
    """Report current cold-load estimates without downloading or starting a model."""
    from Backend.Core.events import emit
    from Backend.Core.ollama_admission import (
        LocalReadinessReason,
        ResourceAdmissionError,
        _checked_headroom,
        _checked_physical_memory,
        local_ollama_cached_sizes,
    )

    def unverified(reason: LocalReadinessReason) -> int:
        emit(
            "model_guidance",
            prefer_cloud=True,
            conditions_verified=False,
            recommendations=[],
            reason_code=reason,
        )
        return 0

    try:
        physical = _checked_physical_memory()
    except ResourceAdmissionError as error:
        return unverified(
            error.reason_code or LocalReadinessReason.MEMORY_SENSOR_UNAVAILABLE
        )
    cached_sizes = local_ollama_cached_sizes()
    try:
        available = _checked_headroom(physical)
    except ResourceAdmissionError as error:
        return unverified(
            error.reason_code or LocalReadinessReason.HEADROOM_UNAVAILABLE
        )
    try:
        disk = _default_cache_free_bytes()
    except InterruptedError:
        raise
    except OSError:
        return unverified(LocalReadinessReason.STORAGE_UNAVAILABLE)

    gib = 1 << 30
    budget = min(available, physical - max(4 * gib, (physical + 3) // 4))
    rows = []
    for tier in reversed(model_recommendations().tiers):
        model, download_estimate = tier.model, tier.download_bytes
        cached_size = cached_sizes.get(model)
        size = cached_size if cached_size is not None else download_estimate
        download_bytes = download_estimate if cached_size is None else 0
        required = size + max(2 * gib, (size + 3) // 4)
        rows.append(
            {
                "model": model,
                "estimated_download_bytes": download_bytes,
                "estimated_required_memory_bytes": required,
                "estimated_fit_now": required <= budget
                and (cached_size is not None or download_bytes + gib <= disk),
                "quality_verified": False,
            }
        )
    fits = any(row["estimated_fit_now"] for row in rows)
    reason_fields = {} if fits else {"reason_code": LocalReadinessReason.NO_MODEL_FITS}
    emit(
        "model_guidance",
        prefer_cloud=not fits,
        conditions_verified=True,
        physical_memory_bytes=physical,
        available_memory_bytes=available,
        free_disk_bytes=disk,
        recommendations=rows,
        **reason_fields,
    )
    return 0


def _default_cache_free_bytes() -> int:
    # The bundle and the default Ollama cache can be on different volumes.
    try:
        home = Path.home()
    except RuntimeError as error:
        raise OSError("Could not locate the default Ollama cache.") from error
    cache = home / ".ollama" / "models"
    for path in (cache, cache.parent, home):
        try:
            mode = path.stat().st_mode
        except FileNotFoundError as error:
            # Only a genuinely absent directory can inherit its parent's volume.
            # An inaccessible path or a dangling link does not establish that volume.
            try:
                path.lstat()
            except FileNotFoundError:
                continue
            raise OSError(
                "Could not resolve the default Ollama cache directory."
            ) from error
        if not stat.S_ISDIR(mode):
            raise NotADirectoryError(
                "The default Ollama cache path is not a directory."
            )
        free = shutil.disk_usage(path).free
        if type(free) is not int or free < 0:
            raise OSError("Invalid free space on the default Ollama cache volume.")
        return free
    raise FileNotFoundError("Could not locate the default Ollama cache volume.")


def _memory_boundary(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    try:
        boundary = float(value)
    except OverflowError as error:
        raise ValueError(f"{name} must be a finite number") from error
    if not math.isfinite(boundary):
        raise ValueError(f"{name} must be a finite number")
    return boundary


def _required_text(payload: dict[str, Any], name: str) -> str:
    value = payload.get(name)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be non-empty text")
    return value.strip()
