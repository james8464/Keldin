"""Offline MLX setup boundaries. No package installation or model import is required."""

import json
import signal
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from Backend.Core import mlx_setup as setup


@pytest.mark.parametrize(
    "location", ["project", "other", "linked", "system", "outside", "no_config"]
)
def test_only_managed_interpreter_can_install(tmp_path, monkeypatch, location):
    repo = tmp_path / "project"
    repo.mkdir()
    monkeypatch.setattr(setup, "REPO_ROOT", repo)
    env = (tmp_path / "other" if location in {"other", "linked"} else repo) / ".venv"
    env.mkdir(parents=True)
    if location == "linked":
        (repo / ".venv").symlink_to(env)
    if location != "no_config":
        (env / "pyvenv.cfg").touch()
    monkeypatch.setattr(sys, "prefix", str(env))
    monkeypatch.setattr(
        sys, "base_prefix", str(env if location == "system" else tmp_path)
    )
    executable = (tmp_path if location == "outside" else env) / "bin/python"
    monkeypatch.setattr(sys, "executable", str(executable))
    assert setup.is_managed_development_environment() is (location == "project")


def test_disk_check_uses_existing_ancestor(tmp_path, monkeypatch):
    monkeypatch.setenv("HF_HOME", str(tmp_path / "new" / "cache"))
    usage = Mock(return_value=SimpleNamespace(free=setup.MINIMUM_MLX_FREE_BYTES))
    monkeypatch.setattr(setup.shutil, "disk_usage", usage)
    setup.validate_mlx_setup_environment(machine="arm64", python_version=(3, 12))
    usage.assert_called_once_with(tmp_path)


@pytest.mark.parametrize("exited,group", [(True, True), (False, True), (False, False)])
def test_stop_installer_reaps_child_without_signalling_completed_job(
    monkeypatch, exited, group
):
    process = Mock(pid=123)
    process.poll.return_value = 0 if exited else None
    process.wait.side_effect = [subprocess.TimeoutExpired("test", 10), -9]
    killpg = Mock(side_effect=None if group else OSError)
    monkeypatch.setattr(setup.os, "killpg", killpg)
    setup._stop_installer(process)
    assert killpg.call_args_list == (
        [] if exited else [call(123, signal.SIGTERM), call(123, signal.SIGKILL)]
    )
    assert process.wait.call_args_list == ([] if exited else [call(timeout=10), call()])
    assert process.terminate.called == process.kill.called == (not group and not exited)


def test_install_spawn_error_restores_signal_handler():
    previous = signal.getsignal(signal.SIGTERM)
    assert not setup.install_mlx_runtime(process_factory=Mock(side_effect=OSError))
    assert signal.getsignal(signal.SIGTERM) is previous


def test_package_missing_and_probe_cannot_launch(monkeypatch):
    metadata = setup.importlib.metadata
    monkeypatch.setattr(
        metadata, "version", Mock(side_effect=metadata.PackageNotFoundError)
    )
    assert not setup.mlx_packages_current()
    monkeypatch.setattr(subprocess, "run", Mock(side_effect=OSError))
    assert setup.probe_mlx_runtime() is setup.MLXRuntimeStatus.UNAVAILABLE


@pytest.mark.parametrize(
    "defect",
    [
        "empty_config",
        "no_tokenizer",
        "empty_weight",
        "directory",
        "absent",
        "partial",
        "empty_index",
        "list",
        "unknown",
        "duplicate",
        "oversize",
    ],
)
def test_incomplete_snapshot_rejected_before_admission(
    mlx_snapshot, monkeypatch, defect
):
    model = mlx_snapshot
    weight = model / "model.safetensors"
    index = model / "model.safetensors.index.json"
    if defect == "empty_config":
        (model / "config.json").write_bytes(b"")
    elif defect == "no_tokenizer":
        (model / "tokenizer.json").unlink()
    elif defect == "empty_weight":
        weight.write_bytes(b"")
    elif defect in {"directory", "absent"}:
        weight.unlink()
        if defect == "directory":
            weight.mkdir()
    elif defect == "partial":
        weight.rename(model / "model-00001-of-00002.safetensors")
    elif defect == "empty_index":
        index.touch()
    elif defect == "list":
        index.write_text("[]")
    elif defect == "unknown":
        index.write_text('{"weight_map":{"a":"missing.safetensors"}}')
    elif defect == "duplicate":
        index.write_text(
            '{"weight_map":{"a":"missing.safetensors","a":"model.safetensors"}}'
        )
    else:
        with index.open("wb") as stream:
            stream.truncate(setup._MLX_WEIGHT_INDEX_LIMIT + 1)
    admit = Mock()
    monkeypatch.setattr(setup, "require_local_mlx_capacity", admit)
    with pytest.raises(setup.MLXModelSetupRequired):
        setup.ensure_mlx_memory_capacity(model)
    admit.assert_not_called()


def test_weight_index_counts_physical_shards_once(mlx_snapshot, monkeypatch):
    (mlx_snapshot / "model.safetensors").unlink()
    names = [f"model-{n:05d}-of-00002.safetensors" for n in (1, 2)]
    for n, name in enumerate(names, 1):
        (mlx_snapshot / name).write_bytes(b"x" * n)
    (mlx_snapshot / "model.safetensors.index.json").write_text(
        json.dumps({"weight_map": {"a": names[0], "b": names[0], "c": names[1]}})
    )
    admit = Mock()
    monkeypatch.setattr(setup, "require_local_mlx_capacity", admit)
    setup.ensure_mlx_memory_capacity(mlx_snapshot, workers=2)
    admit.assert_called_once_with(3, workers=2)


@pytest.mark.parametrize("value", ["null", '"old","revision":"' + "a" * 40 + '"'])
def test_approval_cannot_have_null_or_conflicting_revisions(
    tmp_path, monkeypatch, value
):
    monkeypatch.setenv("HF_HOME", str(tmp_path))
    path = setup._approval_path("owner/model")
    path.parent.mkdir()
    path.write_text(
        '{"schema_version":1,"model":"owner/model","revision":' + value + "}"
    )
    with pytest.raises(setup.MLXModelSetupRequired):
        setup._approved_revision("owner/model")


def test_local_setup_cannot_use_truthy_string_or_linked_approval(tmp_path, monkeypatch):
    monkeypatch.setenv("HF_HOME", str(tmp_path))
    with pytest.raises(setup.MLXSetupError, match="Boolean"):
        setup._validate_setup_binding(None, "false")
    with pytest.raises(setup.MLXSetupError, match="ID"):
        setup._save_approved_revision("../model", "a" * 40)
    path = setup._approval_path("owner/model")
    path.parent.symlink_to(tmp_path)
    with pytest.raises(setup.MLXSetupError, match="location"):
        setup._save_approved_revision("owner/model", "a" * 40)


def test_local_folder_precedes_offline_cache_and_cannot_claim_pinned_revision(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    model = "owner/model"
    path = tmp_path / model
    path.mkdir(parents=True)
    assert setup.resolve_local_mlx_model(model) == str(path.resolve())
    with pytest.raises(setup.MLXSetupError, match="local model folder"):
        setup.load_mlx_model(model, revision="a" * 40)


def test_cached_lookup_never_requests_download_and_reports_missing_loader(
    mlx_snapshot, monkeypatch
):
    monkeypatch.setenv("HF_HOME", str(mlx_snapshot))
    download = Mock(return_value=str(mlx_snapshot))
    monkeypatch.setitem(
        sys.modules, "huggingface_hub", SimpleNamespace(snapshot_download=download)
    )
    monkeypatch.setitem(sys.modules, "mlx_lm", None)
    model = "owner/synthetic"
    setup._save_approved_revision(model, "f" * 40)
    assert setup.resolve_local_mlx_model(model) == str(mlx_snapshot)
    with pytest.raises(setup.MLXRuntimeError) as failure:
        setup.load_mlx_model(model, local_only=True)
    assert failure.value.code == setup.MLXRuntimeStatus.UNAVAILABLE.value
    expected = call(
        repo_id=model,
        revision="f" * 40,
        allow_patterns=setup.MLX_MODEL_PATTERNS,
        local_files_only=True,
    )
    assert download.call_args_list == [expected, expected]


def test_approval_is_a_file(tmp_path, monkeypatch):
    monkeypatch.setenv("HF_HOME", str(tmp_path))
    setup._approval_path("owner/model").mkdir(parents=True)
    with pytest.raises(setup.MLXModelSetupRequired):
        setup._approved_revision("owner/model")


def test_index_growth_during_read_cannot_bypass_limit(mlx_snapshot, monkeypatch):
    index = mlx_snapshot / "model.safetensors.index.json"
    index.write_bytes(b"{}")
    size = setup._regular_size

    def checked_size(path):
        result = size(path)
        if path == index:
            with index.open("wb") as stream:
                stream.truncate(setup._MLX_WEIGHT_INDEX_LIMIT + 1)
        return result

    monkeypatch.setattr(setup, "_regular_size", checked_size)
    with pytest.raises(ValueError, match="Invalid MLX weight index"):
        setup._local_mlx_weight_bytes(mlx_snapshot)


def test_shard_scan_stops_before_reading_an_unbounded_directory(
    mlx_snapshot, monkeypatch
):
    original = type(mlx_snapshot).glob

    def entries(path, pattern):
        if path == mlx_snapshot and pattern == "model*.safetensors":
            for _ in range(1025):
                yield mlx_snapshot / "model.safetensors"
            pytest.fail("read beyond shard limit")
        else:
            yield from original(path, pattern)

    monkeypatch.setattr(type(mlx_snapshot), "glob", entries)
    with pytest.raises(ValueError, match="Too many"):
        setup._local_mlx_weight_bytes(mlx_snapshot)


def test_error_waiting_for_install_still_stops_the_process(monkeypatch):
    stop = Mock()
    monkeypatch.setattr(setup, "_stop_installer", stop)
    process = Mock()
    process.poll.return_value = None
    process.wait.side_effect = OSError
    assert not setup.install_mlx_runtime(process_factory=Mock(return_value=process))
    stop.assert_called_once_with(process)


def test_probe_rejects_incomplete_adapter(monkeypatch):
    monkeypatch.setattr(setup, "mlx_packages_current", lambda: True)
    core = SimpleNamespace()
    for name, value in {
        "mlx": SimpleNamespace(core=core),
        "mlx.core": core,
        "llguidance": SimpleNamespace(grammar_from=Mock()),
        "outlines": SimpleNamespace(from_mlxlm=None),
        "mlx_lm": SimpleNamespace(load=Mock(), generate=Mock()),
    }.items():
        monkeypatch.setitem(sys.modules, name, value)
    assert (
        setup.handle_mlx_runtime_probe(SimpleNamespace())
        == setup._MLX_PROBE_UNAVAILABLE
    )


def test_cached_setup_rechecks_install_space_and_probes_again_after_install(
    monkeypatch, tmp_path
):
    repo = tmp_path.resolve()
    prefix = repo / ".venv"
    prefix.mkdir()
    (prefix / "pyvenv.cfg").touch()
    monkeypatch.setattr(setup, "REPO_ROOT", repo)
    monkeypatch.setattr(sys, "prefix", str(prefix))
    monkeypatch.setattr(sys, "executable", str(prefix / "bin/python"))
    space = Mock()
    install = Mock(return_value=True)
    status = setup.MLXRuntimeStatus
    probe = Mock(side_effect=[status.MISSING, status.CRASHED])
    monkeypatch.setattr(setup, "validate_mlx_setup_environment", space)
    monkeypatch.setattr(setup, "install_mlx_runtime", install)
    monkeypatch.setattr(setup, "probe_mlx_runtime", probe)
    monkeypatch.setattr(
        setup, "load_mlx_model", lambda *a, **k: pytest.fail("loader after crash")
    )
    assert (
        setup.handle_setup_mlx(SimpleNamespace(model="owner/model", local_only=True))
        == 1
    )
    assert space.call_args_list == [call(require_download_space=False), call()]
    install.assert_called_once_with()
    assert probe.call_count == 2
