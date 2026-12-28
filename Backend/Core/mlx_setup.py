# Prepare local MLX models and report setup failures the app can act on.

from __future__ import annotations

import argparse
import hashlib
import importlib
import importlib.metadata
import json
import os
import platform
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from Backend.Core.events import emit, emit_progress
from Backend.Core.json_io import decode_evidence
from Backend.Core.ollama_admission import (
    ResourceAdmissionError,
    require_local_mlx_capacity,
)
from Backend.Core.paths import REPO_ROOT

MLX_PACKAGE_SPECS = (
    "mlx-lm==0.32.2",
    "mlx==0.33.0",
    "mlx-metal==0.33.0",
    "outlines==1.3.3",
    "llguidance==1.9.1",
)
# Only model data may be downloaded. Architecture and tokenizer implementation
# must come from the packaged runtime, never from a model repository's Python.
MLX_MODEL_PATTERNS = [
    "*.json",
    "model*.safetensors",
    "tokenizer.model",
    "*.tiktoken",
    "tiktoken.model",
    "*.txt",
    "*.jsonl",
    "*.jinja",
]
MINIMUM_MLX_FREE_BYTES = 8 * 1024**3
SUPPORTED_PYTHON_MIN = (3, 11)
SUPPORTED_PYTHON_MAX = (3, 13)
MLX_RUNTIME_PROBE_COMMAND = "mlx-runtime-probe"
_MLX_PROBE_TIMEOUT_SECONDS = 15
_MLX_PROBE_MISSING_PACKAGES = 10
_MLX_PROBE_UNAVAILABLE = 11
_MLX_WEIGHT_INDEX_LIMIT = 4 * 1024**2
_MLX_NUMBERED_SHARD = re.compile(r"model-([0-9]{5})-of-([0-9]{5})\.safetensors\Z")
_APPROVED_REVISION = re.compile(r"[0-9a-f]{40,64}\Z")
_MODEL_ID = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}/[A-Za-z0-9][A-Za-z0-9._-]{0,95}\Z"
)


# A recoverable Apple MLX setup failure suitable for the app UI.
class MLXSetupError(RuntimeError):
    pass


# Apple MLX setup was cancelled by the user.
class MLXSetupCancelled(MLXSetupError):
    pass


# The selected model no longer has a complete local snapshot.
class MLXModelSetupRequired(MLXSetupError):
    code = "mlx_setup_required"


class MLXRuntimeStatus(Enum):
    READY = "ready"
    MISSING = "mlx_runtime_missing"
    UNAVAILABLE = "mlx_runtime_unavailable"
    TIMEOUT = "mlx_runtime_timeout"
    CRASHED = "mlx_runtime_crashed"

    @property
    def message(self) -> str:
        return {
            self.READY: "Apple MLX support is available.",
            self.MISSING: (
                "Apple MLX support is missing or out of date. Update or reinstall "
                "Keldin, or choose another provider in Settings."
            ),
            self.UNAVAILABLE: (
                "Apple MLX couldn’t start in this session. Check that Metal is "
                "available on a Mac with Apple silicon, update Keldin, or choose "
                "another provider in Settings."
            ),
            self.TIMEOUT: (
                "The Apple MLX startup check timed out. Try again or choose another "
                "provider in Settings."
            ),
            self.CRASHED: (
                "Apple MLX stopped during startup. Relaunch Keldin or choose another "
                "provider in Settings."
            ),
        }[self]


class MLXRuntimeError(MLXSetupError):
    def __init__(self, status: MLXRuntimeStatus, message: str | None = None):
        super().__init__(message or status.message)
        self.code = status.value


@dataclass(frozen=True)
class MLXSetupResult:
    installed_runtime: bool
    model_ready: bool


# Fail before download when the local MLX environment cannot succeed.
def validate_mlx_setup_environment(
    *,
    python_version: tuple[int, int] | None = None,
    machine: str | None = None,
    free_bytes: int | None = None,
    require_download_space: bool = True,
) -> None:

    version = python_version or (sys.version_info.major, sys.version_info.minor)
    architecture = (machine or platform.machine()).lower()
    if architecture not in {"arm64", "aarch64"}:
        raise MLXRuntimeError(
            MLXRuntimeStatus.UNAVAILABLE,
            "Apple MLX requires a Mac with Apple silicon. Choose Ollama or a "
            "hosted provider on this Mac.",
        )
    if not SUPPORTED_PYTHON_MIN <= version <= SUPPORTED_PYTHON_MAX:
        raise MLXSetupError(
            "Apple MLX setup requires Python 3.11 through 3.13 in Keldin's "
            "managed environment. Reinstall or update the app, then try again."
        )
    if not require_download_space:
        return
    available = free_bytes if free_bytes is not None else _available_cache_bytes()
    if available < MINIMUM_MLX_FREE_BYTES:
        available_gb = max(0, int(available / 1024**3))
        raise MLXSetupError(
            "Apple MLX setup needs at least 8 GB of free storage. "
            f"This Mac currently has about {available_gb} GB available in the model location."
        )


def _available_cache_bytes() -> int:
    cache = Path(os.environ.get("HF_HOME", "~/.cache/huggingface")).expanduser()
    probe = cache
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    return shutil.disk_usage(probe).free


def mlx_packages_current() -> bool:
    """Check all runtime pins without importing MLX or its adapters."""
    try:
        return all(
            importlib.metadata.version(package) == expected
            for package, _, expected in (
                spec.partition("==") for spec in MLX_PACKAGE_SPECS
            )
        )
    except importlib.metadata.PackageNotFoundError:
        return False


def handle_mlx_runtime_probe(args: argparse.Namespace) -> int:
    """Only the disposable CLI child imports MLX to perform this check."""
    if not mlx_packages_current():
        return _MLX_PROBE_MISSING_PACKAGES
    if getattr(args, "metadata_only", False):
        return 0
    try:
        import mlx.core as mx
        from llguidance import grammar_from
        from mlx_lm import generate, load
        from outlines import from_mlxlm

        if not all(
            callable(function)
            for function in (load, generate, from_mlxlm, grammar_from)
        ):
            return _MLX_PROBE_UNAVAILABLE
        if not mx.metal.is_available():
            return _MLX_PROBE_UNAVAILABLE
        value = mx.add(mx.array([1]), 1, stream=mx.Device(mx.gpu))
        mx.eval(value)
        return 0 if value[0].item() == 2 else _MLX_PROBE_UNAVAILABLE
    except Exception:
        # Native signal exits are classified by the parent instead.
        return _MLX_PROBE_UNAVAILABLE


def _mlx_probe_command() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, MLX_RUNTIME_PROBE_COMMAND]
    return [sys.executable, str(REPO_ROOT / "bridge.py"), MLX_RUNTIME_PROBE_COMMAND]


def probe_mlx_runtime() -> MLXRuntimeStatus:
    """Bound startup and keep native stderr, including crashes, out of JSONL."""
    try:
        probe = subprocess.run(
            _mlx_probe_command(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=_MLX_PROBE_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return MLXRuntimeStatus.TIMEOUT
    except OSError:
        return MLXRuntimeStatus.UNAVAILABLE
    return {
        0: MLXRuntimeStatus.READY,
        _MLX_PROBE_MISSING_PACKAGES: MLXRuntimeStatus.MISSING,
        _MLX_PROBE_UNAVAILABLE: MLXRuntimeStatus.UNAVAILABLE,
    }.get(probe.returncode, MLXRuntimeStatus.CRASHED)


# Only permit package installation inside the repository-owned virtualenv.
def is_managed_development_environment() -> bool:

    prefix = Path(sys.prefix).resolve()
    executable = Path(sys.executable).absolute()
    return (
        sys.prefix != sys.base_prefix
        and prefix == REPO_ROOT / ".venv"
        and (prefix / "pyvenv.cfg").is_file()
        and executable.is_relative_to(prefix)
    )


def _stop_installer(process: Any) -> None:
    if process.poll() is not None:
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except (AttributeError, OSError, ProcessLookupError):
        process.terminate()
    try:
        process.wait(timeout=10)
    except (subprocess.TimeoutExpired, TypeError):
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (AttributeError, OSError, ProcessLookupError):
            process.kill()
        process.wait()


def install_mlx_runtime(
    *,
    process_factory: Callable[..., Any] = subprocess.Popen,
) -> bool:
    emit_progress(
        "Installing Apple MLX support in Keldin’s managed environment…",
        stage="mlx-runtime",
        progress=0.15,
    )
    process: Any | None = None
    previous_handler = signal.getsignal(signal.SIGTERM)

    def cancel_install(_signal_number: int, _frame: Any) -> None:
        if process is not None:
            _stop_installer(process)
        raise MLXSetupCancelled("Apple MLX setup was cancelled.")

    signal.signal(signal.SIGTERM, cancel_install)
    try:
        process = process_factory(
            [sys.executable, "-m", "pip", "install", *MLX_PACKAGE_SPECS],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return_code = process.wait()
    except MLXSetupCancelled:
        raise
    except OSError:
        return False
    finally:
        if process is not None and process.poll() is None:
            _stop_installer(process)
        signal.signal(signal.SIGTERM, previous_handler)

    importlib.invalidate_caches()
    return return_code == 0


def _validate_setup_binding(revision: str | None, local_only: bool) -> None:
    if revision is not None and (
        not isinstance(revision, str) or not _APPROVED_REVISION.fullmatch(revision)
    ):
        raise MLXSetupError(
            "The approved model revision is invalid. Check the download size again."
        )
    if type(local_only) is not bool:
        raise MLXSetupError("The local-only setup policy must be a Boolean.")


def _approval_path(model: str) -> Path:
    cache = Path(os.environ.get("HF_HOME", "~/.cache/huggingface")).expanduser()
    name = hashlib.sha256(model.encode("utf-8")).hexdigest() + ".json"
    return cache / "keldin-model-approvals" / name


def _approved_revision(model: str) -> str | None:
    path = _approval_path(model)
    try:
        if path.is_symlink() or path.parent.is_symlink():
            raise ValueError("linked approval record")
        if not path.exists():
            return None
        if not path.is_file():
            raise ValueError("invalid approval location")
        with path.open("rb") as stream:
            data = stream.read(1025)
        if len(data) > 1024:
            raise ValueError("oversized approval record")
        raw = decode_evidence(data)
        if (
            not isinstance(raw, dict)
            or set(raw) != {"schema_version", "model", "revision"}
            or type(raw["schema_version"]) is not int
            or raw["schema_version"] != 1
            or raw["model"] != model
        ):
            raise ValueError("invalid approval record")
        revision = raw["revision"]
        _validate_setup_binding(revision, True)
        if revision is None:
            raise ValueError("missing approved revision")
        return str(revision)
    except (OSError, ValueError, MLXSetupError) as error:
        raise MLXModelSetupRequired(
            "The saved model approval could not be verified. Check the download size and approve setup again."
        ) from error


def _save_approved_revision(model: str, revision: str) -> None:
    _validate_setup_binding(revision, True)
    if not _MODEL_ID.fullmatch(model) or ".." in model or "--" in model:
        raise MLXSetupError("The approved model ID is invalid.")
    path = _approval_path(model)
    if path.is_symlink() or path.parent.is_symlink():
        raise MLXSetupError("The model approval location is invalid.")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=".approval-",
            delete=False,
        ) as stream:
            temporary = Path(stream.name)
            json.dump(
                {"schema_version": 1, "model": model, "revision": revision}, stream
            )
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


# Resolve the selected model without allowing a network download. The caller
# checks completeness and capacity before initializing the runtime.
def _default_snapshot_resolver() -> Callable[..., str]:
    from huggingface_hub import snapshot_download

    return snapshot_download


def resolve_local_mlx_model(
    model: str,
    *,
    snapshot_resolver: Callable[..., str] | None = None,
) -> str:

    local_path = Path(model).expanduser()
    if local_path.exists():
        return str(local_path.resolve())

    try:
        if snapshot_resolver is None:
            snapshot_resolver = _default_snapshot_resolver()
        approved = _approved_revision(model)
        binding = {"revision": approved} if approved is not None else {}
        return str(
            snapshot_resolver(
                repo_id=model,
                local_files_only=True,
                allow_patterns=MLX_MODEL_PATTERNS,
                **binding,
            )
        )
    except Exception as error:
        raise MLXModelSetupRequired(
            "The selected Apple MLX model is no longer stored on this Mac. "
            "Approve setup again to restore it."
        ) from error


def _regular_size(path: Path) -> int:
    metadata = path.stat()
    if not stat.S_ISREG(metadata.st_mode):
        raise OSError("Invalid MLX model file")
    return metadata.st_size


def _local_mlx_weight_bytes(path: Path) -> int:
    """Verify local model prerequisites and count the loader's weight shards."""
    if not _regular_size(path / "config.json"):
        raise ValueError("Empty MLX configuration")
    tokenizer_present = any(
        candidate.is_file() and _regular_size(candidate) > 0
        for candidate in (
            *(
                path / name
                for name in ("tokenizer.json", "tokenizer.model", "tiktoken.model")
            ),
            *path.glob("*.tiktoken"),
        )
    )
    vocab, merges = path / "vocab.json", path / "merges.txt"
    if not tokenizer_present and not (
        vocab.is_file() and _regular_size(vocab) > 0 and merges.is_file()
    ):
        raise ValueError("Missing MLX tokenizer")

    sizes: dict[str, int] = {}
    numbered: list[tuple[int, int]] = []
    for index, shard in enumerate(path.glob("model*.safetensors"), 1):
        if index > 1024:
            raise ValueError("Too many MLX weight shards")
        size = _regular_size(shard)
        if size <= 0:
            raise ValueError("Empty MLX weight shard")
        sizes[shard.name] = size
        match = _MLX_NUMBERED_SHARD.fullmatch(shard.name)
        if match:
            numbered.append((int(match[1]), int(match[2])))
    if not sizes:
        raise ValueError("Missing MLX weights")
    if numbered:
        total = numbered[0][1]
        if total != len(numbered) or sorted(numbered) != [
            (index, total) for index in range(1, total + 1)
        ]:
            raise ValueError("Missing or inconsistent numbered MLX weight shards")

    weight_index = path / "model.safetensors.index.json"
    if weight_index.is_symlink() or weight_index.exists():
        if not 0 < _regular_size(weight_index) <= _MLX_WEIGHT_INDEX_LIMIT:
            raise ValueError("Invalid MLX weight index")
        with weight_index.open("rb") as stream:
            data = stream.read(_MLX_WEIGHT_INDEX_LIMIT + 1)
        if len(data) > _MLX_WEIGHT_INDEX_LIMIT:
            raise ValueError("Invalid MLX weight index")
        index_record = decode_evidence(data)
        weight_map = (
            index_record.get("weight_map") if isinstance(index_record, dict) else None
        )
        if (
            not isinstance(weight_map, dict)
            or not weight_map
            or any(
                not isinstance(name, str) or name not in sizes
                for name in weight_map.values()
            )
        ):
            raise ValueError("Missing weights declared in the MLX weight index")
    return sum(sizes.values())


def ensure_mlx_memory_capacity(model_path: str | Path, *, workers: int = 1) -> None:
    try:
        weight_bytes = _local_mlx_weight_bytes(Path(model_path))
    except (OSError, ValueError, RecursionError) as error:
        raise MLXModelSetupRequired(
            "The selected Apple MLX model is incomplete. Check its setup and try again."
        ) from error
    require_local_mlx_capacity(weight_bytes, workers=workers)


def load_mlx_model(
    model: str,
    *,
    snapshot_resolver: Callable[..., str] | None = None,
    revision: str | None = None,
    local_only: bool = False,
) -> None:
    """Prepare model data after the setup job has verified the runtime."""
    _validate_setup_binding(revision, local_only)
    if revision is not None and (
        not _MODEL_ID.fullmatch(model) or ".." in model or "--" in model
    ):
        raise MLXSetupError("The approved model ID is invalid.")
    emit_progress(
        "Keldin is preparing the selected local model."
        if local_only
        else "Preparing the selected model. The first download may take several minutes…",
        stage="mlx-model",
        progress=0.55,
    )
    try:
        path = Path(model).expanduser()
        if path.exists() and revision is not None:
            raise MLXSetupError(
                "A local model folder cannot be bound to a repository revision. Check its setup again."
            )
        if not path.exists():
            if snapshot_resolver is None:
                snapshot_resolver = _default_snapshot_resolver()
            if local_only and revision is None:
                path = Path(
                    resolve_local_mlx_model(model, snapshot_resolver=snapshot_resolver)
                )
            else:
                binding = {"revision": revision} if revision is not None else {}
                path = Path(
                    snapshot_resolver(
                        repo_id=model,
                        local_files_only=local_only,
                        allow_patterns=MLX_MODEL_PATTERNS,
                        **binding,
                    )
                )
        path = path.resolve()
        ensure_mlx_memory_capacity(path)
        try:
            from mlx_lm import load
        except (ImportError, OSError):
            raise MLXRuntimeError(MLXRuntimeStatus.UNAVAILABLE) from None
        load(
            str(path),
            tokenizer_config={
                "trust_remote_code": False,
                "local_files_only": True,
            },
        )
        if revision is not None:
            _save_approved_revision(model, revision)
    except (MLXSetupError, ResourceAdmissionError):
        raise
    except Exception as error:
        if local_only:
            raise MLXModelSetupRequired(
                "The approved local model could not be prepared. Check its download size and approve setup again. No model data was downloaded."
            ) from error
        raise MLXSetupError(
            "The Apple MLX model could not be prepared. Check your internet "
            "connection and available storage, then try Setup Again."
        ) from error


# Install a development runtime if needed, then prepare the chosen model.
def ensure_mlx_ready(
    model: str,
    *,
    runtime_probe: Callable[[], MLXRuntimeStatus],
    install_runtime: Callable[[], bool],
    load_model: Callable[[str], None],
    frozen: bool,
    managed_environment: Callable[[], bool] = is_managed_development_environment,
) -> MLXSetupResult:

    model = model.strip()
    if not model:
        raise MLXSetupError("Choose an Apple MLX model in Settings, then try again.")

    installed_runtime = False
    status = runtime_probe()
    if status is not MLXRuntimeStatus.READY:
        # A device or startup failure is not repaired by running pip.
        if status is not MLXRuntimeStatus.MISSING:
            raise MLXRuntimeError(status)
        if frozen:
            raise MLXRuntimeError(status)
        if not managed_environment():
            raise MLXRuntimeError(
                status,
                "Keldin’s managed development environment is incomplete. "
                "Recreate the project environment, then try Setup Again.",
            )
        if not install_runtime():
            raise MLXRuntimeError(
                status,
                "Apple MLX support could not be installed. Check your internet "
                "connection and available storage, then try Setup Again.",
            )
        status = runtime_probe()
        if status is not MLXRuntimeStatus.READY:
            raise MLXRuntimeError(status)
        installed_runtime = True

    load_model(model)
    return MLXSetupResult(installed_runtime=installed_runtime, model_ready=True)


def handle_setup_mlx(args: argparse.Namespace) -> int:
    emit_progress("Checking Apple MLX support…", stage="mlx-check", progress=0.05)
    previous_handler = signal.getsignal(signal.SIGTERM)

    def cancel_setup(_signal_number: int, _frame: Any) -> None:
        raise MLXSetupCancelled("Apple MLX setup was cancelled.")

    try:
        signal.signal(signal.SIGTERM, cancel_setup)
        revision = getattr(args, "revision", None)
        local_only = getattr(args, "local_only", False)
        _validate_setup_binding(revision, local_only)
        validate_mlx_setup_environment(require_download_space=not local_only)

        def installer() -> bool:
            if local_only:
                # Only a development runtime install needs additional space
                # for cached setup. An unusable Metal session does not.
                validate_mlx_setup_environment()
            return install_mlx_runtime()

        def loader(model: str) -> None:
            if revision is None and not local_only:
                load_mlx_model(model)
            else:
                load_mlx_model(model, revision=revision, local_only=local_only)

        ensure_mlx_ready(
            args.model,
            runtime_probe=probe_mlx_runtime,
            install_runtime=installer,
            load_model=loader,
            frozen=bool(getattr(sys, "frozen", False)),
        )
    except MLXSetupCancelled:
        emit_progress("Apple MLX setup cancelled", stage="cancel", progress=0.0)
        return 130
    except (MLXModelSetupRequired, MLXRuntimeError, ResourceAdmissionError) as error:
        emit("error", message=str(error), code=error.code)
        return 1
    except MLXSetupError as error:
        emit("error", message=str(error))
        return 1
    finally:
        signal.signal(signal.SIGTERM, previous_handler)

    emit("done", message="Apple MLX is ready.")
    return 0


def handle_mlx_status(_args: argparse.Namespace) -> int:
    status = probe_mlx_runtime()
    ready = status is MLXRuntimeStatus.READY
    emit(
        "mlx_status",
        runtime_installed=ready,
        code=status.value,
        message=status.message,
    )
    return 0 if ready else 1
