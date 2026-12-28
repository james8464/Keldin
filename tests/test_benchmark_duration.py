"""Duration admission must precede benchmark side effects; no real probes run."""

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from Backend.Core import benchmark
from Backend.Core.cli import build_parser


def assert_output_error(events):
    errors = [event for event in events if event["type"] == "error"]
    assert len(errors) == 1
    assert events[-1] is errors[0]
    assert errors[0]["code"] == "benchmark_output_unusable"
    assert errors[0]["message"] == (
        "The benchmark needs a writable output folder. Check the folder and try again."
    )
    assert not any(event["type"] == "benchmark_done" for event in events)


def test_public_cli_emits_output_error_and_preserves_existing_file(tmp_path):
    output = tmp_path / "existing-file"
    output.write_bytes(b"untouched")
    bridge = Path(__file__).resolve().parents[1] / "bridge.py"
    result = subprocess.run(
        [
            sys.executable,
            str(bridge),
            "benchmark",
            "--duration=1",
            "--output",
            str(output),
        ],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert result.returncode == 1
    assert result.stderr == ""
    events = [json.loads(line) for line in result.stdout.splitlines()]
    assert_output_error(events)
    assert all(event["type"] in ("hello", "error") for event in events)
    assert output.read_bytes() == b"untouched"


@pytest.mark.parametrize("kind", ["file", "unwritable", "not-a-directory"])
def test_unusable_output_is_rejected_before_sampling(
    monkeypatch, tmp_path, capsys, kind
):
    output = tmp_path / "output"
    original = b"existing output that must survive"
    sentinel = output
    if kind == "unwritable":
        output.mkdir()
        sentinel = output / "user-file"

        def denied(*_args, **_kwargs):
            raise PermissionError("fixture cannot create a temporary probe directory")

        monkeypatch.setattr(benchmark.tempfile, "TemporaryDirectory", denied)
    sentinel.write_bytes(original)
    if kind == "not-a-directory":
        output /= "nested"

    def unexpected(*_args, **_kwargs):
        pytest.fail("The benchmark sampled an unusable output path")

    monkeypatch.setattr(benchmark, "emit_static_metrics", unexpected)
    monkeypatch.setattr(benchmark, "cpu_probe", unexpected)
    args = build_parser().parse_args(["benchmark", "--output", str(output)])
    assert args.handler(args) == 1
    captured = capsys.readouterr()
    events = [json.loads(line) for line in captured.out.splitlines()]
    assert len(events) == 1
    assert_output_error(events)
    assert captured.err == ""
    assert sentinel.read_bytes() == original


@pytest.mark.parametrize("failed_probe", ["disk_probe", "pdf_probe"])
def test_storage_failure_during_sampling_cleans_only_its_work_directory(
    monkeypatch, tmp_path, capsys, failed_probe
):
    sentinel = tmp_path / f".past-paper-small-{benchmark.os.getpid()}-0.tmp"
    sentinel.write_bytes(b"existing file")

    def probe_failure(work_dir, *_args):
        assert work_dir.parent == tmp_path
        assert work_dir != tmp_path
        assert work_dir.name.startswith(".keldin-benchmark-")
        (work_dir / "partial").write_bytes(b"owned scratch")
        raise OSError("filesystem failed during probe")

    monkeypatch.setattr(benchmark, "cpu_probe", lambda _payload: 1)
    monkeypatch.setattr(benchmark, "disk_probe", lambda *_args: (1, 1, 1, 1))
    monkeypatch.setattr(benchmark, "memory_snapshot", lambda: (1, 1, 1))
    monkeypatch.setattr(benchmark, "cpu_load_percent", lambda: 1)
    monkeypatch.setattr(benchmark, "network_probe", lambda: (None, None))
    monkeypatch.setattr(benchmark, "ollama_latency_ms", lambda: None)
    monkeypatch.setattr(benchmark, "thermal_speed_limit_percent", lambda: None)
    monkeypatch.setattr(benchmark, failed_probe, probe_failure)
    args = build_parser().parse_args(["benchmark", "--output", str(tmp_path)])
    assert args.handler(args) == 1
    captured = capsys.readouterr()
    events = [json.loads(line) for line in captured.out.splitlines()]
    assert_output_error(events)
    assert not any(event["type"] == "benchmark_sample" for event in events)
    assert captured.err == ""
    assert list(tmp_path.iterdir()) == [sentinel]
    assert sentinel.read_bytes() == b"existing file"


@pytest.mark.parametrize("duration", ["nan", "inf", "-inf", "1e309"])
def test_nonfinite_duration_refuses_before_output_or_probe_work(
    monkeypatch, tmp_path, capsys, duration
):
    output = tmp_path / "must-not-exist"
    args = build_parser().parse_args(
        ["benchmark", f"--duration={duration}", "--output", str(output)]
    )

    def unexpected(*_args, **_kwargs):
        pytest.fail("Invalid duration reached output resolution or benchmark work")

    # The old implementation safely fails here, never entering its infinite
    # loop or touching hardware, the filesystem, network or model services.
    monkeypatch.setattr(benchmark, "absolute_user_path", unexpected)
    monkeypatch.setattr(benchmark, "emit_static_metrics", unexpected)
    monkeypatch.setattr(benchmark.os, "urandom", unexpected)
    for name in ("cpu_probe", "disk_probe", "network_probe", "pdf_probe"):
        monkeypatch.setattr(benchmark, name, unexpected)

    assert args.handler(args) == 1
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert len(events) == 1
    assert events[0]["type"] == "error"
    assert events[0]["code"] == "invalid_benchmark_duration"
    assert events[0]["message"] == "Benchmark duration must be finite."
    assert not output.exists()


@pytest.mark.parametrize(
    "duration,expected",
    [(None, 30.0), ("-2", 1.0), ("0", 1.0), ("0.25", 1.0), ("1.5", 1.5)],
)
def test_finite_duration_preserves_default_minimum_and_fractional_timing(
    monkeypatch, tmp_path, capsys, duration, expected
):
    values = ["benchmark", "--output", str(tmp_path / "owned-output")]
    if duration is not None:
        values.append(f"--duration={duration}")
    args = build_parser().parse_args(values)
    clock = SimpleNamespace(now=0.0, sleeps=[], probes=0)

    def sleep(seconds):
        assert 0 <= seconds <= 1
        clock.sleeps.append(seconds)
        clock.now += seconds

    def cpu_probe(payload):
        assert payload == b"owned-fixture"
        clock.probes += 1
        assert clock.probes <= 31, "Fake benchmark must remain bounded"
        clock.now += 0.25
        return 650.0

    monkeypatch.setattr(
        benchmark, "time", SimpleNamespace(perf_counter=lambda: clock.now, sleep=sleep)
    )
    monkeypatch.setattr(benchmark, "emit_static_metrics", lambda: None)
    monkeypatch.setattr(benchmark.os, "urandom", lambda _size: b"owned-fixture")
    monkeypatch.setattr(benchmark, "cpu_probe", cpu_probe)
    monkeypatch.setattr(benchmark, "disk_probe", lambda *_: (400, 700, 20, 0))
    monkeypatch.setattr(benchmark, "memory_snapshot", lambda: (8, 0, 0))
    monkeypatch.setattr(benchmark, "cpu_load_percent", lambda: 0)
    monkeypatch.setattr(benchmark, "network_probe", lambda: (0, 12))
    monkeypatch.setattr(benchmark, "ollama_latency_ms", lambda: None)
    monkeypatch.setattr(benchmark, "thermal_speed_limit_percent", lambda: 100)
    monkeypatch.setattr(benchmark, "pdf_probe", lambda _output: 18)
    monkeypatch.setattr(benchmark, "power_status", lambda: ("AC Power", None, 1))

    assert args.handler(args) == 0
    assert clock.now == expected
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    samples = [event for event in events if event["type"] == "benchmark_sample"]
    assert len(samples) == clock.probes
    assert all(0 < sample["elapsed"] <= expected for sample in samples)
    assert samples[0]["network_latency_ms"] == 0
    assert all(sample["network_latency_ms"] is None for sample in samples[1:5])
    assert all(sample["thermal_speed_limit_percent"] == 100 for sample in samples)
    assert events[-1]["type"] == "benchmark_done"
    assert events[-1]["score"] == 1.0
    assert list((tmp_path / "owned-output").iterdir()) == []


def test_fallback_scores_are_reported_without_replacing_measurements(
    monkeypatch, capsys
):
    monkeypatch.setattr(benchmark, "total_memory_gb", lambda: 16)
    monkeypatch.setattr(benchmark, "power_status", lambda: ("Unknown", None, 0.9))
    sample = {
        "cpu_mb_s": 650,
        "cpu_load": 0.0,
        "memory_available_gb": 8,
        "memory_pressure_percent": 0.0,
        "swap_used_gb": 0.0,
        "disk_write_mb_s": 400,
        "disk_read_mb_s": 700,
        "disk_free_gb": 20,
        "small_file_ms": 0.0,
        "pdf_pages_per_s": 18,
        "thermal_speed_limit_percent": None,
        "network_latency_ms": None,
        "network_download_mb_s": 0.0,
        "ollama_latency_ms": None,
    }
    gap = {
        **sample,
        **dict.fromkeys(
            (
                "cpu_load",
                "memory_available_gb",
                "memory_pressure_percent",
                "swap_used_gb",
                "pdf_pages_per_s",
                "network_download_mb_s",
            )
        ),
    }
    samples = [sample, gap]
    score_samples = [
        benchmark.scoring_sample(reading, None, 0.0) for reading in samples
    ]
    benchmark.emit_final_metrics(samples, score_samples)
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    metrics = {event["name"]: event for event in events[:-1]}
    assert {name for name, row in metrics.items() if row.get("used_fallback")} == {
        "Average CPU Load",
        "Free Memory",
        "Memory Pressure",
        "Swap Used",
        "PDF Render",
        "Network Latency",
        "Thermal Speed Limit",
        "Power Source",
    }
    assert metrics["Average CPU Load"]["value"] == 0
    assert metrics["Free Memory"]["value"] == 8
    assert metrics["Memory Pressure"]["value"] == 0
    assert metrics["Network Download"]["value"] == 0
    assert metrics["PDF Render"]["value"] == 18
    assert metrics["Thermal Speed Limit"].get("value") is None
    assert metrics["Thermal Speed Limit"]["score"] == 0.9
    assert events[-1]["type"] == "benchmark_done"
    assert events[-1]["score"] == 0.893


def test_system_probes_use_bounded_macos_utilities(monkeypatch):
    seen = set()

    def timeout(command, **options):
        assert options["timeout"] == 1.0
        seen.add(command[0])
        raise subprocess.TimeoutExpired(command, options["timeout"])

    monkeypatch.setattr(benchmark.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(benchmark.platform, "processor", lambda: "Fallback")
    monkeypatch.setattr(benchmark.subprocess, "check_output", timeout)
    assert benchmark.memory_snapshot() == (None, None, None)
    assert benchmark.thermal_speed_limit_percent() is None
    assert benchmark.power_status() == ("Unknown", None, 0.9)
    assert benchmark.cpu_brand() == "Fallback"
    assert benchmark.apple_cpu_core_split() == (None, None)
    assert benchmark.total_memory_gb() >= 0
    assert seen == {
        "/usr/bin/memory_pressure",
        "/usr/bin/vm_stat",
        "/usr/bin/pmset",
        "/usr/sbin/sysctl",
    }
