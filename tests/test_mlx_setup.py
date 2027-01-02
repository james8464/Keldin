from __future__ import annotations

import builtins
import json
import os
import signal
import subprocess
import sys
from argparse import Namespace
from functools import partial
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from Backend.Core import mlx_setup
from Backend.Core.cli import build_parser, main
from Backend.Core.mlx_setup import (
    MLXModelSetupRequired,
    MLXRuntimeStatus,
    MLXSetupCancelled,
    MLXSetupError,
    ensure_mlx_ready,
    handle_mlx_status,
    handle_setup_mlx,
    install_mlx_runtime,
    load_mlx_model,
    resolve_local_mlx_model,
    validate_mlx_setup_environment,
)


@pytest.fixture
def supported_mlx_environment(monkeypatch):
    # Handler behavior must not depend on the CI host's CPU, Python or disk.
    # Keep the real validation, with explicit supported environment inputs.
    monkeypatch.setattr(
        "Backend.Core.mlx_setup.validate_mlx_setup_environment",
        partial(
            validate_mlx_setup_environment,
            python_version=(3, 12),
            machine="arm64",
            free_bytes=20 * 1024**3,
        ),
    )


def test_missing_direct_runtime_is_installed_before_model_is_prepared() -> None:
    actions: list[str] = []

    def record_actions():
        actions.append("install")
        return True

    result = ensure_mlx_ready(
        "mlx-community/test-model",
        runtime_probe=iter((MLXRuntimeStatus.MISSING, MLXRuntimeStatus.READY)).__next__,
        install_runtime=record_actions,
        load_model=lambda model: actions.append(f"load:{model}"),
        frozen=False,
        managed_environment=lambda: True,
    )

    assert actions == ["install", "load:mlx-community/test-model"]
    assert result.installed_runtime is True
    assert result.model_ready is True


def test_frozen_build_never_downloads_executable_runtime() -> None:
    install_attempted = False

    def install_runtime() -> bool:
        nonlocal install_attempted
        install_attempted = True
        return True

    with pytest.raises(MLXSetupError, match="reinstall"):
        ensure_mlx_ready(
            "mlx-community/test-model",
            runtime_probe=lambda: MLXRuntimeStatus.MISSING,
            install_runtime=install_runtime,
            load_model=lambda _model: None,
            frozen=True,
        )

    assert install_attempted is False


def test_failed_runtime_install_does_not_start_model_download() -> None:
    model_loaded = False

    def load_model(_model: str) -> None:
        nonlocal model_loaded
        model_loaded = True

    with pytest.raises(MLXSetupError, match="could not be installed"):
        ensure_mlx_ready(
            "mlx-community/test-model",
            runtime_probe=lambda: MLXRuntimeStatus.MISSING,
            install_runtime=lambda: False,
            load_model=load_model,
            frozen=False,
            managed_environment=lambda: True,
        )

    assert model_loaded is False


def test_empty_model_is_rejected_before_any_setup_work() -> None:
    with pytest.raises(MLXSetupError, match="Choose an Apple MLX model"):
        ensure_mlx_ready(
            "  ",
            runtime_probe=lambda: MLXRuntimeStatus.READY,
            install_runtime=lambda: True,
            load_model=lambda _model: None,
            frozen=False,
        )


def test_missing_runtime_never_modifies_an_unmanaged_python() -> None:
    install_attempted = False

    def install_runtime() -> bool:
        nonlocal install_attempted
        install_attempted = True
        return True

    with pytest.raises(MLXSetupError, match="managed development environment"):
        ensure_mlx_ready(
            "mlx-community/test-model",
            runtime_probe=lambda: MLXRuntimeStatus.MISSING,
            install_runtime=install_runtime,
            load_model=lambda _model: None,
            frozen=False,
            managed_environment=lambda: False,
        )

    assert install_attempted is False


def test_local_model_resolution_never_enables_network_download(tmp_path: Path) -> None:
    calls: list[dict[str, object]] = []
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir()

    def record_calls(**kwargs):
        calls.append(kwargs)
        return str(snapshot)

    resolved = resolve_local_mlx_model(
        "mlx-community/test-model",
        snapshot_resolver=record_calls,
    )

    assert resolved == str(snapshot)
    assert calls == [
        {
            "repo_id": "mlx-community/test-model",
            "local_files_only": True,
            "allow_patterns": [
                "*.json",
                "model*.safetensors",
                "tokenizer.model",
                "*.tiktoken",
                "tiktoken.model",
                "*.txt",
                "*.jsonl",
                "*.jinja",
            ],
        }
    ]


def test_guided_setup_downloads_data_only_and_never_trusts_remote_code(
    monkeypatch, mlx_snapshot
):
    snapshot = mlx_snapshot
    downloads = []
    loads = []
    module = ModuleType("mlx_lm")
    module.__dict__["load"] = lambda path, **kwargs: loads.append((path, kwargs))
    monkeypatch.setitem(sys.modules, "mlx_lm", module)
    monkeypatch.setattr(
        "Backend.Core.mlx_setup.resolve_local_mlx_model", lambda model: str(snapshot)
    )

    def record_downloads(**kwargs):
        downloads.append(kwargs)
        return str(snapshot)

    load_mlx_model(
        "mlx-community/test",
        snapshot_resolver=record_downloads,
    )
    assert downloads[0]["repo_id"] == "mlx-community/test"
    assert downloads[0]["local_files_only"] is False
    assert "*.py" not in downloads[0]["allow_patterns"]
    assert loads == [
        (
            str(snapshot),
            {
                "tokenizer_config": {
                    "trust_remote_code": False,
                    "local_files_only": True,
                }
            },
        )
    ]


def test_cached_setup_does_not_report_a_download(monkeypatch, mlx_snapshot):
    messages = []
    module = ModuleType("mlx_lm")
    module.__dict__["load"] = lambda *_args, **_kwargs: None
    monkeypatch.setitem(sys.modules, "mlx_lm", module)
    monkeypatch.setattr(
        "Backend.Core.mlx_setup.emit_progress",
        lambda message, **fields: messages.append((message, fields["stage"])),
    )
    requests = []

    def record_requests(**kwargs):
        requests.append(kwargs)
        return str(mlx_snapshot)

    load_mlx_model(
        "mlx-community/test",
        local_only=True,
        snapshot_resolver=record_requests,
    )
    assert requests[0]["local_files_only"] is True
    assert messages == [("Keldin is preparing the selected local model.", "mlx-model")]


def test_missing_local_model_requests_setup_again() -> None:
    def missing_snapshot(**_kwargs) -> str:
        raise FileNotFoundError

    with pytest.raises(MLXModelSetupRequired, match="Approve setup again"):
        resolve_local_mlx_model(
            "mlx-community/test-model",
            snapshot_resolver=missing_snapshot,
        )


def test_cli_accepts_guided_mlx_setup_command() -> None:
    args = build_parser().parse_args(
        ["setup-mlx", "--model", "mlx-community/test-model"]
    )

    assert args.model == "mlx-community/test-model"
    assert args.handler is handle_setup_mlx


def test_setup_handler_reports_success_without_terminal_instructions(
    monkeypatch,
    capsys,
    supported_mlx_environment,
) -> None:
    monkeypatch.setattr(mlx_setup, "probe_mlx_runtime", lambda: MLXRuntimeStatus.READY)
    monkeypatch.setattr("Backend.Core.mlx_setup.load_mlx_model", lambda _model: None)

    code = handle_setup_mlx(Namespace(model="mlx-community/test-model"))

    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert code == 0
    assert events[-1]["type"] == "done"
    assert events[-1]["message"] == "Apple MLX is ready."
    assert all("pip" not in event.get("message", "").lower() for event in events)


def test_setup_handler_reports_plain_recovery_error(
    monkeypatch, capsys, supported_mlx_environment
) -> None:
    def fail_to_load(_model: str) -> None:
        raise MLXSetupError("The model could not be prepared. Try Setup Again.")

    monkeypatch.setattr(mlx_setup, "probe_mlx_runtime", lambda: MLXRuntimeStatus.READY)
    monkeypatch.setattr("Backend.Core.mlx_setup.load_mlx_model", fail_to_load)

    code = handle_setup_mlx(Namespace(model="mlx-community/test-model"))

    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert code == 1
    assert events[-1]["type"] == "error"
    assert events[-1]["message"] == "The model could not be prepared. Try Setup Again."


def test_mlx_status_reports_whether_runtime_is_packaged(monkeypatch, capsys) -> None:
    monkeypatch.setattr(
        mlx_setup, "probe_mlx_runtime", lambda: MLXRuntimeStatus.MISSING
    )

    code = handle_mlx_status(Namespace())

    event = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert code == 1
    assert event["type"] == "mlx_status"
    assert event["runtime_installed"] is False
    assert event["code"] == "mlx_runtime_missing"


def test_pinned_metadata_check_does_not_import_runtime(monkeypatch, capsys):
    imports = builtins.__import__

    def reject_runtime(name, *args, **kwargs):
        if name.split(".")[0] in {"mlx", "mlx_lm", "outlines", "llguidance"}:
            pytest.fail("metadata check initialized MLX")
        return imports(name, *args, **kwargs)

    pins = dict(spec.split("==") for spec in mlx_setup.MLX_PACKAGE_SPECS)
    monkeypatch.setattr(builtins, "__import__", reject_runtime)
    monkeypatch.setattr(mlx_setup.importlib.metadata, "version", pins.__getitem__)
    assert main(["mlx-runtime-probe", "--metadata-only"]) == 0
    pins["mlx-metal"] = "0.0.0"
    assert main(["mlx-runtime-probe", "--metadata-only"]) == 10
    assert capsys.readouterr().out == ""


def test_probe_child_reports_failed_import_without_decoder_or_model_load(
    monkeypatch, capsys
):
    imports = builtins.__import__

    def missing_runtime(name, *args, **kwargs):
        if name == "mlx.core":
            raise ImportError("private native library path")
        if name in {"mlx_lm", "outlines", "llguidance"}:
            pytest.fail("probe continued after failing its first import")
        return imports(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", missing_runtime)
    monkeypatch.setattr(mlx_setup, "mlx_packages_current", lambda: True)
    assert main(["mlx-runtime-probe"]) == 11
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("metal_available", [True, False])
def test_probe_child_executes_only_a_tiny_gpu_operation(monkeypatch, metal_available):
    mlx = ModuleType("mlx")
    core = ModuleType("mlx.core")
    mlx.__dict__["core"] = core
    gpu = object()
    device = object()
    calls = []

    def add(left, right, *, stream):
        assert left == [1] and right == 1 and stream is device
        calls.append("add")
        return [SimpleNamespace(item=lambda: 2)]

    core.__dict__["metal"] = SimpleNamespace(is_available=lambda: metal_available)
    core.__dict__["gpu"] = gpu
    core.__dict__["Device"] = lambda value: device if value is gpu else None
    core.__dict__["array"] = lambda value: value
    core.__dict__["add"] = add
    core.__dict__["eval"] = lambda value: calls.append("eval")
    monkeypatch.setitem(sys.modules, "mlx", mlx)
    monkeypatch.setitem(sys.modules, "mlx.core", core)

    def must_not_call(*_args):
        pytest.fail("the runtime check must not load a model")

    for name, callbacks in (
        ("mlx_lm", ("load", "generate")),
        ("outlines", ("from_mlxlm",)),
        ("llguidance", ("grammar_from",)),
    ):
        module = ModuleType(name)
        for callback in callbacks:
            setattr(module, callback, must_not_call)
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.setattr(mlx_setup, "mlx_packages_current", lambda: True)
    assert main(["mlx-runtime-probe"]) == (0 if metal_available else 11)
    assert calls == (["add", "eval"] if metal_available else [])


@pytest.mark.parametrize(
    ("exit_code", "status"),
    [
        (0, MLXRuntimeStatus.READY),
        (10, MLXRuntimeStatus.MISSING),
        (11, MLXRuntimeStatus.UNAVAILABLE),
        (-signal.SIGABRT, MLXRuntimeStatus.CRASHED),
        (2, MLXRuntimeStatus.CRASHED),
        (None, MLXRuntimeStatus.TIMEOUT),
    ],
)
def test_parent_maps_probe_status_without_forwarding_native_output(
    monkeypatch, capsys, exit_code, status
):
    def run(command, **kwargs):
        assert kwargs["stdout"] == kwargs["stderr"] == subprocess.DEVNULL
        assert kwargs["stdin"] == subprocess.DEVNULL
        timeout = kwargs["timeout"]
        assert 0 < timeout <= 20
        if exit_code is None:
            raise subprocess.TimeoutExpired(
                command, timeout, stderr=b"private native error"
            )
        return subprocess.CompletedProcess(
            command, exit_code, stderr=b"private native error"
        )

    monkeypatch.setattr(mlx_setup.subprocess, "run", run)
    assert handle_mlx_status(Namespace()) == (
        0 if status is MLXRuntimeStatus.READY else 1
    )
    captured = capsys.readouterr()
    event = json.loads(captured.out)
    assert event["code"] == status.value
    assert event["runtime_installed"] is (status is MLXRuntimeStatus.READY)
    assert "private native error" not in captured.out
    assert not captured.err


@pytest.mark.parametrize("frozen", [False, True])
def test_probe_uses_source_or_frozen_launcher(monkeypatch, frozen):
    monkeypatch.setattr(sys, "frozen", frozen, raising=False)
    monkeypatch.setattr(sys, "executable", "/fixture/owned-executable")

    def run(command, **kwargs):
        expected = [sys.executable]
        if not frozen:
            expected.append(str(mlx_setup.REPO_ROOT / "bridge.py"))
        expected.append("mlx-runtime-probe")
        assert command == expected
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(mlx_setup.subprocess, "run", run)
    assert mlx_setup.probe_mlx_runtime() is MLXRuntimeStatus.READY


@pytest.mark.parametrize(
    "status",
    [MLXRuntimeStatus.UNAVAILABLE, MLXRuntimeStatus.TIMEOUT, MLXRuntimeStatus.CRASHED],
)
def test_setup_does_not_install_or_download_if_runtime_cannot_start(
    monkeypatch, capsys, supported_mlx_environment, status
):
    monkeypatch.setattr(mlx_setup, "probe_mlx_runtime", lambda: status)
    monkeypatch.setattr(
        mlx_setup, "install_mlx_runtime", lambda: pytest.fail("installed runtime")
    )
    monkeypatch.setattr(
        mlx_setup,
        "load_mlx_model",
        lambda *args, **kwargs: pytest.fail("prepared model"),
    )
    assert handle_setup_mlx(Namespace(model="owner/approved", revision="a" * 40)) == 1
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["code"] == status.value


def test_setup_cancellation_interrupts_probe(
    monkeypatch, capsys, supported_mlx_environment
):
    previous_handler = signal.getsignal(signal.SIGTERM)
    monkeypatch.setattr(
        mlx_setup, "probe_mlx_runtime", lambda: os.kill(os.getpid(), signal.SIGTERM)
    )
    monkeypatch.setattr(
        mlx_setup,
        "load_mlx_model",
        lambda *args, **kwargs: pytest.fail("prepared model"),
    )
    assert handle_setup_mlx(Namespace(model="owner/approved", revision="a" * 40)) == 130
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["stage"] == "cancel"
    assert signal.getsignal(signal.SIGTERM) == previous_handler


def test_runtime_installer_keeps_package_manager_output_out_of_the_ui(capsys) -> None:
    class FailedProcess:
        pid = 123

        def wait(self, **_kwargs) -> int:
            return 1

        def poll(self) -> int:
            return 1

    def process_factory(*_args, **_kwargs) -> FailedProcess:
        return FailedProcess()

    assert install_mlx_runtime(process_factory=process_factory) is False
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [event["message"] for event in events] == [
        "Installing Apple MLX support in Keldin’s managed environment…"
    ]


def test_runtime_installer_terminates_its_child_when_setup_is_cancelled() -> None:
    previous_handler = signal.getsignal(signal.SIGTERM)

    class RunningProcess:
        pid = 999_999_999
        return_code: int | None = None
        terminated = False

        def wait(self, timeout=None) -> int:
            if timeout is not None:
                return self.return_code or 143
            os.kill(os.getpid(), signal.SIGTERM)
            return 143

        def poll(self) -> int | None:
            return self.return_code

        def terminate(self) -> None:
            self.terminated = True
            self.return_code = 143

        def kill(self) -> None:
            self.return_code = 137

    process = RunningProcess()

    with pytest.raises(MLXSetupCancelled):
        install_mlx_runtime(process_factory=lambda *_args, **_kwargs: process)

    assert process.terminated is True
    assert signal.getsignal(signal.SIGTERM) == previous_handler


def test_mlx_setup_rejects_unsupported_python_with_plain_diagnostic() -> None:
    with pytest.raises(MLXSetupError, match=r"Python 3.11 through 3.13"):
        validate_mlx_setup_environment(
            python_version=(3, 14),
            machine="arm64",
            free_bytes=20 * 1024**3,
        )


def test_mlx_setup_rejects_insufficient_storage_before_installing() -> None:
    with pytest.raises(MLXSetupError, match="at least 8 GB"):
        validate_mlx_setup_environment(
            python_version=(3, 12),
            machine="arm64",
            free_bytes=2 * 1024**3,
        )


def test_mlx_setup_rejects_non_apple_silicon_without_package_manager_copy() -> None:
    with pytest.raises(MLXSetupError, match="Apple silicon"):
        validate_mlx_setup_environment(
            python_version=(3, 12),
            machine="x86_64",
            free_bytes=20 * 1024**3,
        )
