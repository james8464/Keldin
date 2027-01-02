"""Offline boundary tests for worker concurrency and resource estimates."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from Backend.Core import model_recommendations as models
from Backend.Core import ollama_admission as admission
from Backend.Core import review_workers as workers
from Backend.Core.json_io import read_json

LOCAL = "http://127.0.0.1:11434"
RAM = 16 * admission.GIB


@pytest.mark.parametrize("provider", ["apple", "ollama"])
@pytest.mark.parametrize("count", [True, 0, 3])
def test_invalid_worker_counts(provider, count):
    with pytest.raises(ValueError, match="one or two"):
        workers.local_generation_workers(
            SimpleNamespace(provider=provider, parallel_generation_workers=count)
        )


def test_sequential_progress_follows_result_acceptance():
    observed = []
    result = workers.map_reviews(
        [2, 3],
        lambda n: n * n,
        workers=1,
        on_result=lambda i, r: observed.append(("accept", i, r)),
        progress=lambda i, n: observed.append(("progress", i, n)),
    )
    assert result == [4, 9]
    assert observed == [
        ("accept", 0, 4),
        ("progress", 0, 1),
        ("accept", 1, 9),
        ("progress", 1, 2),
    ]
    assert workers.map_reviews([], lambda x: x, workers=2) == []


def test_transient_empty_results_do_not_drop_a_review(monkeypatch):
    original = workers.Queue.get
    waits = []

    def poll(queue, *args, **kwargs):
        if kwargs.get("timeout") == 0.1 and not waits:
            waits.append(True)
            raise workers.Empty
        return original(queue, *args, **kwargs)

    monkeypatch.setattr(workers.Queue, "get", poll)
    assert workers.map_reviews([1, 2], str, workers=2) == ["1", "2"]
    assert waits


@pytest.fixture
def config():
    return read_json(models.MODEL_RECOMMENDATIONS_PATH)


@pytest.mark.parametrize(
    "change,error",
    [
        ({"tiers": []}, "at least one tier"),
        ({"tiers": [None]}, "must be an object"),
        ({"default_model": " "}, "non-empty text"),
    ],
)
def test_missing_recommendations(config, change, error):
    with pytest.raises(ValueError, match=error):
        models.parse_model_recommendations({**config, **change})


@pytest.mark.parametrize(
    "field,value,error",
    [
        ("minimum_memory_gb", -1, "non-negative"),
        ("minimum_memory_gb", 1, "begin at zero"),
        ("minimum_memory_gb", 10**400, "finite number"),
        ("maximum_memory_gb", 0, "greater than"),
        ("download_size_gb", -1, "download_size"),
        ("download_size_gb", True, "download_size"),
        ("download_size_gb", float("nan"), "download_size"),
        ("download_size_gb", 0, "download_size"),
    ],
)
def test_unusable_recommendation_boundaries(config, field, value, error):
    config["tiers"][0][field] = value
    with pytest.raises(ValueError, match=error):
        models.parse_model_recommendations(config)


def test_open_ended_final_tier(config):
    config["tiers"][-1]["maximum_memory_gb"] = 1024
    with pytest.raises(ValueError, match="no upper bound"):
        models.parse_model_recommendations(config)


@pytest.mark.parametrize(
    "problem,error",
    [
        ("missing", "cache volume"),
        ("file", "not a directory"),
        ("negative", "Invalid free space"),
        ("home", "locate the default"),
    ],
)
def test_cache_volume_must_be_verifiable(tmp_path, monkeypatch, problem, error):
    home = tmp_path / "home"
    if problem == "file":
        folder = home / ".ollama"
        folder.mkdir(parents=True)
        (folder / "models").touch()
    elif problem == "negative":
        home.mkdir()
    monkeypatch.setattr(
        Path,
        "home",
        Mock(side_effect=RuntimeError()) if problem == "home" else lambda: home,
    )
    monkeypatch.setattr(models.shutil, "disk_usage", lambda _: SimpleNamespace(free=-1))
    with pytest.raises(OSError, match=error):
        models._default_cache_free_bytes()


def test_disk_probe_interruption_is_not_an_estimate(monkeypatch):
    monkeypatch.setattr(admission, "_checked_physical_memory", lambda: RAM)
    monkeypatch.setattr(admission, "_checked_headroom", lambda _: RAM // 2)
    monkeypatch.setattr(admission, "local_ollama_cached_sizes", lambda: {})
    monkeypatch.setattr(
        models, "_default_cache_free_bytes", Mock(side_effect=InterruptedError)
    )
    with pytest.raises(InterruptedError):
        models.handle_local_model_guidance(None)


@pytest.mark.parametrize(
    "parameters", ["num_ctx", "num_ctx 12\nnum_ctx 20", "num_ctx 0", "num_ctx -1"]
)
def test_ambiguous_context_does_not_reduce_estimate(parameters):
    assert (
        admission.declared_local_context(LOCAL, {"parameters": parameters})
        == admission.PAPER_OLLAMA_CONTEXT_TOKENS
    )


def test_invalid_capacity_refused_before_metadata_lookup(monkeypatch):
    metadata = Mock()
    monkeypatch.setattr(admission, "_model_metadata", metadata)
    with pytest.raises(admission.ResourceAdmissionError, match="context"):
        admission.require_local_ollama_capacity(LOCAL, "test", True)
    with pytest.raises(admission.ResourceAdmissionError, match="requirements"):
        admission.require_local_mlx_capacity(1, workers=True)
    metadata.assert_not_called()


@pytest.mark.parametrize("mlx", [True, False])
def test_memory_change_between_probes_rejects_admission(mlx, monkeypatch):
    monkeypatch.setattr(
        admission, "_checked_physical_memory", Mock(side_effect=[RAM, RAM // 2])
    )
    monkeypatch.setattr(
        admission, "_installed_model_state", lambda *_: (admission.GIB, True)
    )
    monkeypatch.setattr(admission, "_checked_headroom", lambda _: RAM // 2)
    with pytest.raises(admission.ResourceAdmissionError, match="memory changed"):
        if mlx:
            admission.require_local_mlx_capacity(admission.GIB)
        else:
            admission.require_local_ollama_capacity(LOCAL, "test")


def test_parallel_mlx_allowance_preserves_memory_reserve(monkeypatch):
    monkeypatch.setattr(admission, "_checked_physical_memory", lambda *_: RAM)
    monkeypatch.setattr(admission, "_checked_headroom", lambda _: RAM)
    admission.require_local_mlx_capacity(9 * admission.GIB)
    with pytest.raises(admission.ResourceAdmissionError, match="headroom limit"):
        admission.require_local_mlx_capacity(9 * admission.GIB, workers=2)


def test_malformed_cache_entries_do_not_gain_credit(monkeypatch):
    monkeypatch.setattr(
        admission,
        "_model_metadata",
        lambda *_: [None, {"name": "valid", "digest": "a" * 64, "size": 23}],
    )
    assert admission.local_ollama_cached_sizes() == {"valid:latest": 23}


def test_oversized_sensor_output(monkeypatch):
    monkeypatch.setattr(
        admission.subprocess,
        "run",
        Mock(return_value=SimpleNamespace(stdout="0" * 65537)),
    )
    with pytest.raises(ValueError, match="Oversized"):
        admission._sensor_output(["fixture"])


@pytest.mark.parametrize("platform", ["unsupported", "Darwin"])
def test_invalid_headroom_source(monkeypatch, platform):
    monkeypatch.setattr(admission.platform, "system", lambda: platform)
    monkeypatch.setattr(
        admission,
        "_sensor_output",
        lambda _: "Mach Virtual Memory Statistics: (page size of 123 bytes)",
    )
    with pytest.raises(admission.ResourceAdmissionError) as error:
        admission._read_headroom_snapshot(RAM)
    assert (
        error.value.reason_code == admission.LocalReadinessReason.HEADROOM_UNAVAILABLE
    )
