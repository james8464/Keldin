"""Conservative local model admission, not a runtime memory-fit guarantee."""

from __future__ import annotations

import ipaddress
import json
import platform
import re
import subprocess
from enum import StrEnum
from typing import cast
from urllib.parse import urlsplit
from urllib.request import Request

from Backend.Core.france.network import open_ollama_request

GIB = 1 << 30
METADATA_LIMIT = 4 * 1024 * 1024
PAPER_OLLAMA_CONTEXT_TOKENS = 16_384


class LocalReadinessReason(StrEnum):
    MEMORY_SENSOR_UNAVAILABLE = "memory_sensor_unavailable"
    MEMORY_PRESSURE_HIGH = "memory_pressure_high"
    HEADROOM_UNAVAILABLE = "headroom_unavailable"
    HEADROOM_LOW = "headroom_low"
    MODEL_METADATA_UNAVAILABLE = "model_metadata_unavailable"
    MODEL_TOO_LARGE = "model_too_large"
    STORAGE_UNAVAILABLE = "storage_unavailable"
    NO_MODEL_FITS = "no_model_fits"


class ResourceAdmissionError(RuntimeError):
    """Resource refusal must never enter structured-output repair retries."""

    code = "local_memory_unavailable"

    def __init__(
        self,
        message: str,
        *,
        reason_code: LocalReadinessReason | None = None,
        memory: dict[str, int | bool] | None = None,
    ) -> None:
        super().__init__(message)
        self.reason_code = reason_code
        self.memory = memory or {}
        self.operation: str | None = None
        self.context_tokens: int | None = None

    @property
    def is_transient(self) -> bool:
        return self.reason_code in {
            LocalReadinessReason.MEMORY_PRESSURE_HIGH,
            LocalReadinessReason.HEADROOM_LOW,
        }

    def diagnostic_fields(self) -> dict[str, object]:
        return {
            "memory_reason": self.reason_code,
            "operation": self.operation,
            "context_tokens": self.context_tokens,
            **self.memory,
        }


class LocalOllamaCloudRouteError(ResourceAdmissionError):
    code = "local_ollama_cloud_route"


def _is_cloud_model(name: str, metadata: object = None) -> bool:
    # A registry host's port or a bare model name is not a model tag.
    _, separator, tag = name.strip().rsplit("/", 1)[-1].rpartition(":")
    tag = tag.strip().casefold()
    return (bool(separator) and (tag == "cloud" or tag.endswith("-cloud"))) or (
        isinstance(metadata, dict)
        and any(
            metadata.get(key) not in (None, "")
            for key in ("remote_host", "remote_model")
        )
    )


def require_local_ollama_route(
    base_url: str, name: str, metadata: object = None
) -> None:
    if _is_local_endpoint(base_url) and _is_cloud_model(name, metadata):
        raise LocalOllamaCloudRouteError(
            "Ollama cloud models aren't supported by the local provider. "
            "Choose an installed local model or a hosted provider in Settings."
        )


def _is_local_endpoint(base_url: str) -> bool:
    hostname = urlsplit(base_url).hostname
    if hostname == "localhost":
        return True
    try:
        return ipaddress.ip_address(hostname or "").is_loopback
    except ValueError:
        return False


def declared_local_context(base_url: str, metadata: object) -> int:
    """Respect a bounded model preset without changing the server default."""
    if not _is_local_endpoint(base_url) or not isinstance(metadata, dict):
        return PAPER_OLLAMA_CONTEXT_TOKENS
    parameters = metadata.get("parameters")
    if not isinstance(parameters, str):
        return PAPER_OLLAMA_CONTEXT_TOKENS
    declarations = [
        line.split()
        for line in parameters.splitlines()
        if re.match(r"^\s*num_ctx(?:\s|$)", line)
    ]
    if len(declarations) != 1 or len(declarations[0]) != 2:
        return PAPER_OLLAMA_CONTEXT_TOKENS
    value = declarations[0][1]
    if not re.fullmatch(r"[1-9][0-9]{0,8}", value):
        return PAPER_OLLAMA_CONTEXT_TOKENS
    return min(int(value), PAPER_OLLAMA_CONTEXT_TOKENS)


def require_local_ollama_capacity(
    base_url: str,
    model: str,
    context_tokens: int = PAPER_OLLAMA_CONTEXT_TOKENS,
    *,
    workers: int = 1,
) -> None:
    """Reserve the model weights once and a separate workspace per worker."""
    if not _is_local_endpoint(base_url):
        return
    require_local_ollama_route(base_url, model)
    if type(context_tokens) is not int or context_tokens <= 0:
        raise ResourceAdmissionError("Could not verify the requested Ollama context.")
    if type(workers) is not int or workers not in (1, 2):
        raise ResourceAdmissionError("Could not verify the Ollama worker count.")
    physical = _checked_physical_memory()
    size, resident = _installed_model_state(base_url, model, context_tokens)
    if type(size) is not int or size <= 0 or type(resident) is not bool:
        raise ResourceAdmissionError("Could not verify installed model size/residency.")
    reserve = max(4 * GIB, (physical + 3) // 4)
    overhead = workers * max(2 * GIB, (size + 3) // 4)
    advice = (
        " Turn off parallel Ollama generation and try again." if workers == 2 else ""
    )
    if size + overhead > physical - reserve:
        raise ResourceAdmissionError(
            "This local Ollama model exceeds the conservative memory headroom limit. "
            "Choose a smaller installed model or another provider. "
            "Model download size does not include all generation memory." + advice,
            reason_code=LocalReadinessReason.MODEL_TOO_LARGE,
            memory={
                "model_bytes": size,
                "required_bytes": size + overhead,
                "capacity_bytes": physical - reserve,
                "runner_reusable": resident,
            },
        )
    # Sample after bounded metadata reads, never cache available/resident state.
    headroom = _checked_headroom(physical)
    if _checked_physical_memory() != physical:
        raise ResourceAdmissionError("System memory changed during admission.")
    required = overhead if resident else size + overhead
    if required > min(physical - reserve, headroom):
        raise ResourceAdmissionError(
            "Local Ollama has insufficient estimated memory headroom. "
            "The model request was not sent." + advice,
            reason_code=LocalReadinessReason.HEADROOM_LOW,
            memory={
                "model_bytes": size,
                "required_bytes": required,
                "headroom_bytes": min(physical - reserve, headroom),
                "runner_reusable": resident,
            },
        )


def require_local_mlx_capacity(weight_bytes: int, *, workers: int = 1) -> None:
    """Check a cold MLX load using cached weights and a per-worker allowance."""
    if (
        type(weight_bytes) is not int
        or weight_bytes <= 0
        or type(workers) is not int
        or workers not in {1, 2}
    ):
        raise ResourceAdmissionError("Could not verify Apple MLX memory requirements.")
    physical = _checked_physical_memory("Apple MLX")
    reserve = max(4 * GIB, (physical + 3) // 4)
    required = weight_bytes + workers * max(2 * GIB, (weight_bytes + 3) // 4)
    if required > physical - reserve:
        raise ResourceAdmissionError(
            "This Apple MLX model exceeds the estimated memory headroom limit. "
            "Choose a smaller model or lower parallel generation."
        )
    headroom = _checked_headroom(physical)
    if _checked_physical_memory("Apple MLX") != physical:
        raise ResourceAdmissionError("System memory changed during admission.")
    if required > headroom:
        raise ResourceAdmissionError(
            "Apple MLX has insufficient estimated memory headroom. "
            "The model was not loaded."
        )


def _checked_physical_memory(provider: str = "Ollama") -> int:
    physical, pressure = _memory_snapshot()
    if type(physical) is not int or physical <= 0:
        raise ResourceAdmissionError(
            f"Could not verify physical memory for local {provider}. "
            "Restart this Mac and try again, or choose another provider.",
            reason_code=LocalReadinessReason.MEMORY_SENSOR_UNAVAILABLE,
        )
    # Linux has no equivalent categorical macOS pressure sensor. Its physical
    # memory bound still applies; do not invent a pressure level from free pages.
    if platform.system() != "Linux":
        if type(pressure) is not int or pressure not in {1, 2, 4}:
            raise ResourceAdmissionError(
                f"Could not verify memory pressure for local {provider}. "
                "Restart this Mac and try again, or choose another provider.",
                reason_code=LocalReadinessReason.MEMORY_SENSOR_UNAVAILABLE,
            )
        if pressure != 1:
            raise ResourceAdmissionError(
                f"Local {provider} requires normal system memory pressure. "
                "Close memory-heavy apps and try again.",
                reason_code=LocalReadinessReason.MEMORY_PRESSURE_HIGH,
                memory={"pressure_level": pressure},
            )
    return physical


def _checked_headroom(physical: int) -> int:
    headroom = _headroom_snapshot(physical)
    if type(headroom) is not int or not 0 <= headroom <= physical:
        raise ResourceAdmissionError(
            "Could not verify current memory headroom. "
            "Try again or choose another provider.",
            reason_code=LocalReadinessReason.HEADROOM_UNAVAILABLE,
        )
    return headroom


def _unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate metadata field")
        result[key] = value
    return result


def _model_metadata(base_url: str, route: str) -> list[object]:
    try:
        with open_ollama_request(
            Request(f"{base_url.rstrip('/')}/api/{route}"), timeout=5
        ) as response:
            content = response.read(METADATA_LIMIT + 1)
        if len(content) > METADATA_LIMIT:
            raise ValueError("Oversized model metadata")
        payload = json.loads(content, object_pairs_hook=_unique_fields)
        if not isinstance(payload, dict) or not isinstance(payload.get("models"), list):
            raise ValueError("Invalid model metadata")
        return cast(list[object], payload["models"])
    except (OSError, ValueError, TypeError, RuntimeError) as error:
        # Preserve the existing wrapper-aware cancellation identity.
        from Backend.Core.providers import _transport_interruption

        interruption = _transport_interruption(error)
        if interruption is error:
            raise
        if interruption is not None:
            raise interruption from error
        raise ResourceAdmissionError(
            "Could not verify local Ollama model metadata.",
            reason_code=LocalReadinessReason.MODEL_METADATA_UNAVAILABLE,
        ) from error


def _names(item: dict[str, object]) -> set[str]:
    names = [item[key] for key in ("name", "model") if key in item]
    if not names or any(
        type(name) is not str or not name or any(c.isspace() for c in name)
        for name in names
    ):
        raise ValueError("Invalid model name")
    validated_names = cast(list[str], names)
    normalized = {
        name if ":" in name.rsplit("/", 1)[-1] else f"{name}:latest"
        for name in validated_names
    }
    if len(normalized) != 1:
        raise ValueError("Conflicting model aliases")
    return normalized


def _digest(item: dict[str, object]) -> str:
    digest = item.get("digest")
    if type(digest) is not str or re.fullmatch("[0-9a-f]{64}", digest) is None:
        raise ValueError("Invalid model digest")
    return digest


def local_ollama_cached_sizes() -> dict[str, int]:
    """Read verified local sizes in one metadata request; never pull or load."""
    try:
        entries = _model_metadata("http://127.0.0.1:11434", "tags")
    except ResourceAdmissionError:
        return {}
    sizes: dict[str, int] = {}
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        try:
            (name,) = _names(entry)
        except ValueError:
            # A conflicting alias can refer to an otherwise valid model.
            return {}
        if name in seen:
            sizes.pop(name, None)
            continue
        seen.add(name)
        if _is_cloud_model(name, entry):
            continue
        size = entry.get("size")
        if type(size) is not int or size <= 0:
            continue
        try:
            _digest(entry)
        except ValueError:
            continue
        sizes[name] = size
    return sizes


def _installed_model_state(
    base_url: str, model: str, context_tokens: int = PAPER_OLLAMA_CONTEXT_TOKENS
) -> tuple[int, bool]:
    try:
        candidates = _names({"name": model})
        matches = [
            item
            for item in _model_metadata(base_url, "tags")
            if isinstance(item, dict) and candidates.intersection(_names(item))
        ]
        if len(matches) != 1:
            raise ValueError("Missing or ambiguous installed model")
        require_local_ollama_route(base_url, model, matches[0])
        size = matches[0].get("size")
        if type(size) is not int or size <= 0:
            raise ValueError("Invalid installed model size")
        digest = _digest(matches[0])
        seen_names: set[str] = set()
        seen_digests: set[str] = set()
        reusable = False
        for item in _model_metadata(base_url, "ps"):
            if not isinstance(item, dict):
                raise ValueError("Invalid resident model")
            names, loaded_digest = _names(item), _digest(item)
            if seen_names.intersection(names) or loaded_digest in seen_digests:
                raise ValueError("Ambiguous resident models")
            if candidates.intersection(names) and loaded_digest != digest:
                raise ValueError("Resident model digest changed")
            if loaded_digest == digest:
                # A different num_ctx can reload the runner. Missing or
                # differently typed context metadata earns no warm credit.
                loaded_context = item.get("context_length")
                reusable = (
                    type(loaded_context) is int and loaded_context == context_tokens
                )
            seen_names.update(names)
            seen_digests.add(loaded_digest)
        return size, reusable
    except (ValueError, TypeError) as error:
        raise ResourceAdmissionError(
            "Could not verify installed model size/residency.",
            reason_code=LocalReadinessReason.MODEL_METADATA_UNAVAILABLE,
        ) from error


def _sensor_output(command: list[str]) -> str:
    result = subprocess.run(
        command, check=True, capture_output=True, text=True, timeout=2
    )
    content = result.stdout
    if type(content) is not str or len(content) > 65536:
        raise ValueError("Oversized memory sensor")
    return content


def _linux_memory_value(name: str) -> int:
    # A bounded child also gives the kernel-file probe an explicit time limit.
    content = _sensor_output(["/bin/cat", "/proc/meminfo"])
    lines = [line for line in content.splitlines() if line.startswith(f"{name}:")]
    if len(lines) != 1 or not (
        match := re.fullmatch(rf"{name}:\s*([0-9]+)\s+kB", lines[0])
    ):
        raise ValueError("Missing memory sensor")
    return int(match[1]) * 1024


def _read_headroom_snapshot(physical: int) -> int:
    try:
        if platform.system() == "Linux":
            value = _linux_memory_value("MemAvailable")
            if not 0 <= value <= physical:
                raise ValueError("Impossible available memory")
            return value
        if platform.system() != "Darwin":
            raise ValueError("Unsupported headroom sensor platform")
        lines = _sensor_output(["/usr/bin/vm_stat"]).splitlines()
        header = re.fullmatch(
            r"Mach Virtual Memory Statistics: \(page size of ([0-9]+) bytes\)", lines[0]
        )
        if header is None or int(header[1]) <= 0:
            raise ValueError("Missing native page size")
        page_size = int(header[1])
        if page_size & (page_size - 1) or physical % page_size:
            raise ValueError("Invalid native page size")
        counts = []
        for label in ("free", "inactive"):
            matches = [
                re.fullmatch(rf"Pages {label}:\s*([0-9]+)\.", line)
                for line in lines
                if line.startswith(f"Pages {label}:")
            ]
            if len(matches) != 1 or matches[0] is None:
                raise ValueError("Missing native page count")
            counts.append(int(matches[0][1]))
        # Approximate reclaimability, not exact available RAM or Ollama's formula.
        # Speculative is already in free_count; no overlapping categories added.
        value = sum(counts) * page_size
        if not 0 <= value <= physical:
            raise ValueError("Impossible native memory counters")
        return value
    except InterruptedError:
        raise
    except (OSError, ValueError, IndexError, subprocess.SubprocessError) as error:
        raise ResourceAdmissionError(
            "Could not verify current memory headroom. "
            "Try again or choose another provider.",
            reason_code=LocalReadinessReason.HEADROOM_UNAVAILABLE,
        ) from error


def _read_memory_snapshot() -> tuple[int, int | None]:
    try:
        system = platform.system()
        if system == "Darwin":
            sample = _sensor_output(
                [
                    "/usr/sbin/sysctl",
                    "-n",
                    "hw.memsize",
                    "kern.memorystatus_vm_pressure_level",
                ]
            )
            counters = re.fullmatch(r"([0-9]+)\n([0-9]+)\n?", sample)
            if counters is None:
                raise ValueError("Malformed memory snapshot")
            return int(counters[1]), int(counters[2])
        if system == "Linux":
            # Kernel-reported physical memory, not guessed free/reclaimable RAM.
            return _linux_memory_value("MemTotal"), None
        raise ValueError("Unsupported memory sensor platform")
    except InterruptedError:
        raise
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise ResourceAdmissionError(
            "Could not verify system memory. Local generation was not started. "
            "Try again or choose another provider.",
            reason_code=LocalReadinessReason.MEMORY_SENSOR_UNAVAILABLE,
        ) from error


_memory_snapshot = _read_memory_snapshot
_headroom_snapshot = _read_headroom_snapshot
