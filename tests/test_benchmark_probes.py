"""Measure real scratch I/O, with controlled responses for host and network probes."""

import io
import urllib.error
from types import SimpleNamespace

import pytest
from reportlab.pdfgen import canvas

from Backend.Core import benchmark as bench


@pytest.mark.parametrize("units,gb", [("512M", 0.5), ("3G", 3), ("0.5T", 512)])
def test_mac_memory_units(monkeypatch, units, gb):
    monkeypatch.setattr(bench.platform, "system", lambda: "Darwin")

    def output(command):
        return {
            "vm.swapusage": f"used = {units}",
            "-Q": "System-wide memory free percentage: 24%",
            "/usr/bin/vm_stat": "Mach Virtual Memory Statistics: (page size of 16384 bytes)\nPages free: 65536.\nPages speculative: 32768.\nPages wired down: 500.",
        }[command[-1]]

    monkeypatch.setattr(bench, "_system_output", output)
    assert bench.memory_snapshot() == (1.5, 76, gb)
    assert bench.memory_pressure_score_for(80) == pytest.approx(0.5)
    assert bench.memory_pressure_score_for(100) == 0


@pytest.mark.parametrize(
    "text,expected",
    [
        ("AC Power; 90%", ("AC Power", 90, 1)),
        ("Battery Power; 50%", ("Battery Power", 50, 0.9)),
        ("Battery Power; 20%", ("Battery Power", 20, 0.7)),
        ("Battery Power; 19%", ("Battery Power", 19, 0.4)),
        ("", ("Unknown", None, 1)),
    ],
)
def test_mac_power_and_thermal_probes(monkeypatch, text, expected):
    monkeypatch.setattr(bench.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(
        bench, "_system_output", lambda _: text + "\nCPU_Speed_Limit = 84"
    )
    assert bench.power_status() == expected
    assert bench.thermal_speed_limit_percent() == 84
    assert bench.system_memory_pressure_percent() is None


def test_portable_probe_fallbacks(monkeypatch):
    def unavailable(*args):
        raise OSError("unavailable")

    monkeypatch.setattr(bench.platform, "system", lambda: "Linux")
    monkeypatch.setattr(bench.os, "sysconf", unavailable, raising=False)
    monkeypatch.setattr(bench.os, "getloadavg", unavailable)
    assert bench.total_memory_gb() == 0
    assert bench.cpu_load_percent() is None
    assert bench.apple_cpu_core_split() == (None, None)
    assert bench.thermal_speed_limit_percent() is None
    assert bench.system_memory_pressure_percent() is None
    assert bench.power_status() == ("Unknown", None, 0.9)
    monkeypatch.setattr(bench.os, "getloadavg", lambda: (2, 0, 0))
    monkeypatch.setattr(bench.os, "cpu_count", lambda: 4)
    assert bench.cpu_load_percent() == 25
    assert bench.latest([{"load": None}], "load") == 0


def test_probe_files_are_cleaned_up(tmp_path, monkeypatch):
    assert all(value >= 0 for value in bench.disk_probe(tmp_path, b"probe" * 4096))
    assert bench.pdf_probe(tmp_path) > 0
    assert not list(tmp_path.iterdir())

    def fail(*args, **kwargs):
        raise ValueError("format error")

    monkeypatch.setattr(canvas, "Canvas", fail)
    assert bench.pdf_probe(tmp_path) is None

    def storage_failure(*args, **kwargs):
        raise OSError("full")

    monkeypatch.setattr(canvas, "Canvas", storage_failure)
    with pytest.raises(OSError, match="full"):
        bench.pdf_probe(tmp_path)
    assert not list(tmp_path.iterdir())


def test_cpu_throughput_uses_processed_bytes(monkeypatch):
    ticks = iter((0, 0.01, 0.2, 0.25))
    monkeypatch.setattr(
        bench, "time", SimpleNamespace(perf_counter=lambda: next(ticks))
    )
    assert bench.cpu_probe(b"x" * 1000) == pytest.approx(0.004)


@pytest.mark.parametrize("status", [200, 404, "http", "io", "empty"])
def test_network_probes_use_optional_results(monkeypatch, status):
    responses = []

    def request(req, timeout):
        if status == "io":
            raise OSError("unavailable")
        data = io.BytesIO(b"" if status == "empty" else b"ok")
        responses.append(data)
        if status == "http":
            raise urllib.error.HTTPError(req.full_url, 400, "failure", None, data)
        data.status = status
        return data

    monkeypatch.setattr(
        bench.urllib.request, "build_opener", lambda *_: SimpleNamespace(open=request)
    )
    monkeypatch.setattr(bench, "open_ollama_request", request)
    latency, speed = bench.network_probe()
    local = bench.ollama_latency_ms()
    if status == 200:
        assert latency >= 0 and speed > 0 and local >= 0
    else:
        assert latency is speed is local is None
    assert all(response.closed for response in responses)


def test_download_timed_out_before_first_read(monkeypatch):
    response = io.BytesIO(b"slow")
    response.status = 200
    ticks = iter((0, bench.NETWORK_TIMEOUT_SECONDS))
    monkeypatch.setattr(
        bench, "time", SimpleNamespace(perf_counter=lambda: next(ticks))
    )
    monkeypatch.setattr(
        bench.urllib.request,
        "build_opener",
        lambda *_: SimpleNamespace(open=lambda *a, **k: response),
    )
    assert bench.network_download_mb_s() is None
    assert response.closed


def test_verdict_includes_fallbacks_without_inventing_values(monkeypatch):
    events = []
    monkeypatch.setattr(
        bench, "emit", lambda kind, **fields: events.append((kind, fields))
    )
    monkeypatch.setattr(bench, "power_status", lambda: ("Battery Power", 60, 0.9))
    bench.emit_final_metrics([])
    assert events[-1][1]["verdict"] == "Benchmark failed"
    sample = dict(
        cpu_load=50,
        memory_available_gb=2,
        memory_pressure_percent=90,
        swap_used_gb=2,
        pdf_pages_per_s=1,
        ollama_latency_ms=80,
    )
    bench.emit_final_metrics([sample])
    assert events[-1][1]["verdict"] == "Use smaller models or hosted AI"
    metrics = {
        fields["name"]: fields for kind, fields in events if kind == "benchmark_metric"
    }
    assert metrics["Network Download"]["used_fallback"]
    assert "value" not in metrics["Network Download"]
    assert metrics["Ollama Response"]["value"] == 80
    assert metrics["Battery Level"]["value"] == 60
    sample.update(
        cpu_mb_s=650,
        memory_available_gb=8,
        memory_pressure_percent=30,
        pdf_pages_per_s=18,
    )
    bench.emit_final_metrics([sample])
    assert events[-1][1]["verdict"] == "Capable with slower local models"
