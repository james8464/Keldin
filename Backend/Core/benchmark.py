# Measure local performance and emit benchmark events for the app.

from __future__ import annotations

import argparse
import contextlib
import hashlib
import http.client
import math
import os
import platform
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from statistics import mean

from Backend.Core.events import emit
from Backend.Core.france.network import open_ollama_request
from Backend.Core.offline import offline_mode
from Backend.Core.paths import absolute_user_path

SAMPLE_BYTES = 4 * 1024 * 1024
CPU_PROBE_SECONDS = 0.18
NETWORK_PROBE_URL = "https://www.apple.com/library/test/success.html"
NETWORK_DOWNLOAD_URL = "https://www.apple.com/"
NETWORK_TIMEOUT_SECONDS = 2
NETWORK_SAMPLE_LIMIT = 1024 * 1024
TICK_SECONDS = 1.0
BYTES_PER_MEGABYTE = 1_000_000
BYTES_PER_GIBIBYTE = 1_073_741_824

CPU_SCORE_TARGET_MB_S = 650
MEMORY_SCORE_TARGET_GB = 8
MEMORY_PRESSURE_COMFORT_PERCENT = 65
MEMORY_PRESSURE_CEILING_PERCENT = 95
SWAP_USAGE_SCORE_GB = 4
DISK_WRITE_TARGET_MB_S = 400
DISK_READ_TARGET_MB_S = 700
DISK_FREE_TARGET_GB = 20
SMALL_FILE_SCORE_MS = 22
PDF_TARGET_PAGES_PER_SECOND = 18
NETWORK_SCORE_FALLBACK = 0.72
NETWORK_LATENCY_CEILING_MS = 900
NETWORK_LATENCY_SCORE_MS = 1000
NETWORK_DOWNLOAD_TARGET_MB_S = 12
THERMAL_SCORE_FALLBACK = 0.9

CPU_SCORE_WEIGHT = 0.22
LOAD_SCORE_WEIGHT = 0.08
MEMORY_SCORE_WEIGHT = 0.15
SWAP_SCORE_WEIGHT = 0.08
DISK_SCORE_WEIGHT = 0.12
STORAGE_SCORE_WEIGHT = 0.08
NETWORK_SCORE_WEIGHT = 0.06
PDF_SCORE_WEIGHT = 0.09
THERMAL_SCORE_WEIGHT = 0.08
POWER_SCORE_WEIGHT = 0.04

READY_SCORE = 0.78
CAPABLE_SCORE = 0.60
OUTPUT_UNUSABLE_MESSAGE = (
    "The benchmark needs a writable output folder. Check the folder and try again."
)
Sample = dict[str, float | None]


def handle_benchmark(args: argparse.Namespace) -> int:
    duration = float(args.duration)
    if not math.isfinite(duration):
        emit(
            "error",
            code="invalid_benchmark_duration",
            message="Benchmark duration must be finite.",
        )
        return 1
    duration = max(1.0, duration)
    try:
        output_dir = absolute_user_path(args.output)
        output_dir.mkdir(parents=True, exist_ok=True)
        work_directory = tempfile.TemporaryDirectory(
            prefix=".keldin-benchmark-", dir=output_dir
        )
    except (OSError, RuntimeError, ValueError):
        return benchmark_output_unusable()

    try:
        # All scratch writes are confined to a private directory on the selected volume.
        with work_directory as raw_work_dir:
            samples, scoring_samples = collect_samples(duration, Path(raw_work_dir))
    except OSError:
        return benchmark_output_unusable()

    emit_final_metrics(samples, scoring_samples)
    return 0


def benchmark_output_unusable() -> int:
    emit(
        "error",
        code="benchmark_output_unusable",
        message=OUTPUT_UNUSABLE_MESSAGE,
    )
    return 1


def collect_samples(
    duration: float, work_dir: Path
) -> tuple[list[Sample], list[Sample]]:
    emit_static_metrics()

    samples: list[Sample] = []
    scoring_samples: list[Sample] = []
    payload = os.urandom(SAMPLE_BYTES)
    started = time.perf_counter()
    probe_network = not offline_mode()
    last_network_ms: float | None = None
    last_network_download: float | None = None

    while True:
        elapsed = time.perf_counter() - started
        if elapsed >= duration:
            break

        cpu_mb_s = cpu_probe(payload)
        disk_write, disk_read, disk_free, small_file_ms = disk_probe(work_dir, payload)
        memory_available, memory_pressure, swap_used = memory_snapshot()
        cpu_load = cpu_load_percent()
        network_ms = network_download = None
        if probe_network and len(samples) % 5 == 0:
            network_ms, network_download = network_probe()
            last_network_ms, last_network_download = network_ms, network_download

        sample = {
            "elapsed": min(duration, time.perf_counter() - started),
            "cpu_load": cpu_load,
            "memory_available_gb": memory_available,
            "memory_pressure_percent": memory_pressure,
            "swap_used_gb": swap_used,
            "disk_write_mb_s": disk_write,
            "disk_read_mb_s": disk_read,
            "disk_free_gb": disk_free,
            "small_file_ms": small_file_ms,
            "network_latency_ms": network_ms,
            "network_download_mb_s": network_download,
            "ollama_latency_ms": ollama_latency_ms(),
            "cpu_mb_s": cpu_mb_s,
            "thermal_speed_limit_percent": thermal_speed_limit_percent(),
            "pdf_pages_per_s": pdf_probe(work_dir),
        }
        samples.append(sample)
        scoring_samples.append(
            scoring_sample(sample, last_network_ms, last_network_download)
        )
        emit("benchmark_sample", **sample)

        remaining_tick = TICK_SECONDS - ((time.perf_counter() - started) % TICK_SECONDS)
        time.sleep(
            min(remaining_tick, max(0, duration - (time.perf_counter() - started)))
        )

    return samples, scoring_samples


def scoring_sample(
    sample: Sample, network_ms: float | None, network_download: float | None
) -> Sample:
    # Keep the original estimate formulas and cached network weighting for scoring.
    # None of these substitutes is a measurement for the UI or the sample event.
    available = sample["memory_available_gb"]
    pressure = sample["memory_pressure_percent"]
    if available is None or pressure is None:
        total = total_memory_gb()
        if available is None:
            available = max(0.0, total * 0.35)
        if pressure is None:
            pressure = 0.0 if total <= 0 else clamp((total - available) / total) * 100
    return {
        **sample,
        "memory_available_gb": available,
        "memory_pressure_percent": pressure,
        "cpu_load": sample["cpu_load"] or 0.0,
        "swap_used_gb": sample["swap_used_gb"] or 0.0,
        "pdf_pages_per_s": sample["pdf_pages_per_s"] or 0.0,
        "network_latency_ms": network_ms,
        "network_download_mb_s": network_download,
    }


def emit_static_metrics() -> None:
    emit("benchmark_metric", name="Device", detail=platform.platform())
    emit("benchmark_metric", name="Architecture", detail=platform.machine())
    emit("benchmark_metric", name="Processor", detail=cpu_brand())
    emit("benchmark_metric", name="CPU Cores", value=os.cpu_count() or 1, unit="cores")
    emit("benchmark_metric", name="Memory", value=total_memory_gb(), unit="GB")
    emit("benchmark_metric", name="Python Runtime", detail=platform.python_version())
    performance_cores, efficiency_cores = apple_cpu_core_split()
    if performance_cores is not None:
        emit(
            "benchmark_metric",
            name="Performance Cores",
            value=performance_cores,
            unit="cores",
        )
    if efficiency_cores is not None:
        emit(
            "benchmark_metric",
            name="Efficiency Cores",
            value=efficiency_cores,
            unit="cores",
        )


def _emit_optional_metric(
    name: str, unit: str, value: float | None, score: float, unavailable: str
) -> None:
    if value is None:
        emit(
            "benchmark_metric",
            name=name,
            unit=unit,
            detail=unavailable,
            score=score,
            used_fallback=True,
        )
    else:
        emit("benchmark_metric", name=name, unit=unit, value=value, score=score)


def _emit_connectivity_metrics(
    samples: list[Sample],
    *,
    latency: float | None,
    download: float | None,
    latency_score: float,
    download_score: float,
    ollama_latency: float | None,
) -> None:
    # Score the steady-state window but report the complete run, including warmup.
    unavailable = "Unavailable during benchmark"
    _emit_optional_metric(
        "Network Latency",
        "ms",
        optional_mean(samples, "network_latency_ms") if latency is not None else None,
        latency_score,
        unavailable,
    )
    _emit_optional_metric(
        "Network Download",
        "MB/s",
        optional_mean(samples, "network_download_mb_s")
        if download is not None
        else None,
        download_score,
        unavailable,
    )
    if ollama_latency is None:
        emit(
            "benchmark_metric",
            name="Ollama Response",
            detail="Ollama was not reachable during benchmark",
        )
    else:
        emit(
            "benchmark_metric",
            name="Ollama Response",
            value=ollama_latency,
            unit="ms",
            score=clamp(1.0 - min(ollama_latency, 1000) / 1000),
        )


def emit_final_metrics(
    samples: list[Sample], scoring_samples: list[Sample] | None = None
) -> None:
    if not samples:
        emit(
            "benchmark_done",
            score=0.0,
            verdict="Benchmark failed",
            detail="No samples were collected.",
        )
        return

    scored = samples if scoring_samples is None else scoring_samples
    cpu = avg(samples, "cpu_mb_s")
    cpu_load = avg(scored, "cpu_load")
    free_memory = avg(scored, "memory_available_gb")
    memory_pressure = avg(scored, "memory_pressure_percent")
    swap_used = avg(scored, "swap_used_gb")
    disk_write = avg(samples, "disk_write_mb_s")
    disk_read = avg(samples, "disk_read_mb_s")
    disk_free = latest(samples, "disk_free_gb")
    small_file_ms = avg(samples, "small_file_ms")
    pdf_pages_per_s = avg(scored, "pdf_pages_per_s")
    thermal_limit = optional_mean(samples, "thermal_speed_limit_percent")
    latency = optional_mean(scored, "network_latency_ms")
    download = optional_mean(scored, "network_download_mb_s")
    ollama_latency = optional_mean(samples, "ollama_latency_ms")
    power_source, battery_percent, power_score = power_status()

    cpu_score = clamp(cpu / CPU_SCORE_TARGET_MB_S)
    load_score = clamp(1.0 - (cpu_load / 100) * 0.7)
    memory_score = clamp(free_memory / MEMORY_SCORE_TARGET_GB)
    memory_pressure_score = memory_pressure_score_for(memory_pressure)
    swap_score = clamp(1.0 - swap_used / SWAP_USAGE_SCORE_GB)
    storage_score = clamp(disk_free / DISK_FREE_TARGET_GB)
    small_file_score = clamp(
        1.0 - min(small_file_ms, SMALL_FILE_SCORE_MS) / SMALL_FILE_SCORE_MS
    )
    disk_score = (
        clamp(disk_write / DISK_WRITE_TARGET_MB_S)
        + clamp(disk_read / DISK_READ_TARGET_MB_S)
        + small_file_score
    ) / 3
    latency_score = (
        NETWORK_SCORE_FALLBACK
        if latency is None
        else clamp(
            1.0 - min(latency, NETWORK_LATENCY_CEILING_MS) / NETWORK_LATENCY_SCORE_MS
        )
    )
    download_score = (
        NETWORK_SCORE_FALLBACK
        if download is None
        else clamp(download / NETWORK_DOWNLOAD_TARGET_MB_S)
    )
    network_score = (latency_score + download_score) / 2
    pdf_score = clamp(pdf_pages_per_s / PDF_TARGET_PAGES_PER_SECOND)
    thermal_score = (
        THERMAL_SCORE_FALLBACK if thermal_limit is None else clamp(thermal_limit / 100)
    )
    score = (
        cpu_score * CPU_SCORE_WEIGHT
        + load_score * LOAD_SCORE_WEIGHT
        + ((memory_score + memory_pressure_score) / 2) * MEMORY_SCORE_WEIGHT
        + swap_score * SWAP_SCORE_WEIGHT
        + disk_score * DISK_SCORE_WEIGHT
        + storage_score * STORAGE_SCORE_WEIGHT
        + network_score * NETWORK_SCORE_WEIGHT
        + pdf_score * PDF_SCORE_WEIGHT
        + thermal_score * THERMAL_SCORE_WEIGHT
        + power_score * POWER_SCORE_WEIGHT
    )

    emit(
        "benchmark_metric",
        name="CPU Throughput",
        value=cpu,
        unit="MB/s",
        score=cpu_score,
        detail="Hashing workload used as a local model proxy.",
    )
    emit(
        "benchmark_metric",
        name="Average CPU Load",
        value=optional_mean(samples, "cpu_load"),
        unit="%",
        score=load_score,
        used_fallback=any(sample["cpu_load"] is None for sample in samples),
    )
    emit(
        "benchmark_metric",
        name="Free Memory",
        value=optional_mean(samples, "memory_available_gb"),
        unit="GB",
        score=memory_score,
        used_fallback=any(sample["memory_available_gb"] is None for sample in samples),
    )
    emit(
        "benchmark_metric",
        name="Memory Pressure",
        value=optional_mean(samples, "memory_pressure_percent"),
        unit="%",
        score=memory_pressure_score,
        used_fallback=any(
            sample["memory_pressure_percent"] is None for sample in samples
        ),
    )
    emit(
        "benchmark_metric",
        name="Swap Used",
        value=optional_mean(samples, "swap_used_gb"),
        unit="GB",
        score=swap_score,
        used_fallback=any(sample["swap_used_gb"] is None for sample in samples),
    )
    emit(
        "benchmark_metric",
        name="Disk Write",
        value=disk_write,
        unit="MB/s",
        score=clamp(disk_write / DISK_WRITE_TARGET_MB_S),
    )
    emit(
        "benchmark_metric",
        name="Disk Read",
        value=disk_read,
        unit="MB/s",
        score=clamp(disk_read / DISK_READ_TARGET_MB_S),
    )
    emit(
        "benchmark_metric",
        name="Small-file Latency",
        value=small_file_ms,
        unit="ms",
        score=small_file_score,
        detail="Proxy for many small PDF and image writes.",
    )
    emit(
        "benchmark_metric",
        name="Output Free Space",
        value=disk_free,
        unit="GB",
        score=storage_score,
    )
    emit(
        "benchmark_metric",
        name="PDF Render",
        value=optional_mean(samples, "pdf_pages_per_s"),
        unit="pages/s",
        score=pdf_score,
        used_fallback=any(sample["pdf_pages_per_s"] is None for sample in samples),
    )
    _emit_connectivity_metrics(
        samples,
        latency=latency,
        download=download,
        latency_score=latency_score,
        download_score=download_score,
        ollama_latency=ollama_latency,
    )
    _emit_optional_metric(
        "Thermal Speed Limit",
        "%",
        thermal_limit,
        thermal_score,
        "Unavailable on this Mac",
    )
    power_fallback = power_source == "Unknown" or (
        power_source == "Battery Power" and battery_percent is None
    )
    emit(
        "benchmark_metric",
        name="Power Source",
        detail=power_source,
        score=power_score,
        used_fallback=power_fallback,
    )
    if battery_percent is not None:
        emit(
            "benchmark_metric",
            name="Battery Level",
            value=battery_percent,
            unit="%",
            score=power_score,
            used_fallback=power_fallback,
        )

    if score >= READY_SCORE:
        verdict = "Hardware check passed"
        detail = "This checks the Mac's hardware, not the selected model's speed or paper quality."
    elif score >= CAPABLE_SCORE:
        verdict = "Capable with slower local models"
        detail = "Generation should work, but large Ollama models may take noticeably longer."
    else:
        verdict = "Use smaller models or hosted AI"
        detail = "The diagnostic found limited headroom for local generation."

    emit("benchmark_done", score=round(score, 3), verdict=verdict, detail=detail)


def cpu_probe(payload: bytes) -> float:
    started = time.perf_counter()
    processed = 0
    while time.perf_counter() - started < CPU_PROBE_SECONDS:
        hashlib.sha256(payload).digest()
        processed += len(payload)
    elapsed = max(0.001, time.perf_counter() - started)
    return processed / elapsed / BYTES_PER_MEGABYTE


def disk_probe(output_dir: Path, payload: bytes) -> tuple[float, float, float, float]:
    fd, raw_path = tempfile.mkstemp(
        prefix="past-paper-benchmark-", suffix=".bin", dir=output_dir
    )
    path = Path(raw_path)
    try:
        with os.fdopen(fd, "wb", closefd=True) as handle:
            started = time.perf_counter()
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
            write_elapsed = max(0.001, time.perf_counter() - started)

        started = time.perf_counter()
        _ = path.read_bytes()
        read_elapsed = max(0.001, time.perf_counter() - started)
        size_mb = len(payload) / BYTES_PER_MEGABYTE
        small_file_ms = small_file_latency_ms(output_dir)
        disk_free = shutil.disk_usage(output_dir).free / BYTES_PER_GIBIBYTE
        return size_mb / write_elapsed, size_mb / read_elapsed, disk_free, small_file_ms
    finally:
        with contextlib.suppress(OSError):
            path.unlink()


def small_file_latency_ms(output_dir: Path) -> float:
    payload = b"x" * 8192
    count = 12
    started = time.perf_counter()
    for index in range(count):
        path = output_dir / f".past-paper-small-{os.getpid()}-{index}.tmp"
        try:
            path.write_bytes(payload)
            _ = path.read_bytes()
        finally:
            with contextlib.suppress(OSError):
                path.unlink()
    return (time.perf_counter() - started) * 1000 / count


def network_probe() -> tuple[float | None, float | None]:
    return network_latency_ms(), network_download_mb_s()


class _NoProbeRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _web_sample(url: str, limit: int) -> tuple[int, float] | None:
    request = urllib.request.Request(url, headers={"User-Agent": "KeldinBenchmark/1.0"})
    opener = urllib.request.build_opener(_NoProbeRedirects())
    started = time.perf_counter()
    try:
        with opener.open(request, timeout=NETWORK_TIMEOUT_SECONDS) as response:
            if response.status != 200:
                return None
            total = 0
            while total < limit:
                if time.perf_counter() - started >= NETWORK_TIMEOUT_SECONDS:
                    return None
                chunk = response.read1(min(64 * 1024, limit - total))
                if not chunk:
                    break
                total += len(chunk)
    except urllib.error.HTTPError as error:
        error.close()
        return None
    except (OSError, ValueError, http.client.HTTPException):
        return None
    return (total, time.perf_counter() - started) if total else None


def network_latency_ms() -> float | None:
    sample = _web_sample(NETWORK_PROBE_URL, 128)
    return sample[1] * 1000 if sample else None


def network_download_mb_s() -> float | None:
    sample = _web_sample(NETWORK_DOWNLOAD_URL, NETWORK_SAMPLE_LIMIT)
    if not sample:
        return None
    size, elapsed = sample
    return size / max(0.001, elapsed) / BYTES_PER_MEGABYTE


def ollama_latency_ms() -> float | None:
    request = urllib.request.Request(
        "http://127.0.0.1:11434/api/tags",
        headers={"User-Agent": "KeldinBenchmark/1.0"},
    )
    started = time.perf_counter()
    try:
        with open_ollama_request(request, timeout=0.8) as response:
            if response.status != 200 or not response.read1(128):
                return None
    except urllib.error.HTTPError as error:
        error.close()
        return None
    except (OSError, ValueError, http.client.HTTPException):
        return None
    return (time.perf_counter() - started) * 1000


def cpu_load_percent() -> float | None:
    try:
        load = os.getloadavg()[0]
        cores = max(1, os.cpu_count() or 1)
        return clamp(load / cores, upper=2.0) * 50
    except OSError:
        return None


def memory_snapshot() -> tuple[float | None, float | None, float | None]:
    return available_memory_gb(), system_memory_pressure_percent(), swap_used_gb()


def _system_output(command: list[str]) -> str:
    """Bound each optional system probe even when a utility stalls."""
    return subprocess.check_output(
        command, text=True, stderr=subprocess.DEVNULL, timeout=1.0
    )


def system_memory_pressure_percent() -> float | None:
    if platform.system() != "Darwin":
        return None
    try:
        output = _system_output(["/usr/bin/memory_pressure", "-Q"])
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"free percentage:\s*(\d+)%", output)
    if not match:
        return None
    return 100.0 - float(match.group(1))


def available_memory_gb() -> float | None:
    if platform.system() == "Darwin":
        try:
            output = _system_output(["/usr/bin/vm_stat"])
            page_size = 4096
            free_pages = []
            for raw_line in output.splitlines():
                line = raw_line.strip()
                if "page size of" in line:
                    page_size = int(
                        line.split("page size of", 1)[1].split("bytes", 1)[0].strip()
                    )
                elif line.startswith(
                    ("Pages free", "Pages inactive", "Pages speculative")
                ):
                    free_pages.append(
                        int(line.split(":", 1)[1].strip().rstrip(".").replace(".", ""))
                    )
            if free_pages:
                return sum(free_pages) * page_size / BYTES_PER_GIBIBYTE
        except (OSError, subprocess.SubprocessError, ValueError, IndexError):
            pass
    return None


def swap_used_gb() -> float | None:
    if platform.system() == "Darwin":
        try:
            raw = _system_output(["/usr/sbin/sysctl", "-n", "vm.swapusage"])
            match = re.search(r"used\s*=\s*([0-9.]+)([MGT])", raw)
            if match:
                value = float(match.group(1))
                unit = match.group(2)
                if unit == "G":
                    return value
                if unit == "M":
                    return value / 1024
                if unit == "T":
                    return value * 1024
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
    return None


def total_memory_gb() -> float:
    if platform.system() == "Darwin":
        try:
            raw = _system_output(["/usr/sbin/sysctl", "-n", "hw.memsize"])
            return int(raw.strip()) / BYTES_PER_GIBIBYTE
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
    if hasattr(os, "sysconf"):
        try:
            pages = os.sysconf("SC_PHYS_PAGES")
            page_size = os.sysconf("SC_PAGE_SIZE")
            return pages * page_size / BYTES_PER_GIBIBYTE
        except (OSError, ValueError):
            pass
    return 0


def thermal_speed_limit_percent() -> float | None:
    if platform.system() != "Darwin":
        return None
    try:
        output = _system_output(["/usr/bin/pmset", "-g", "therm"])
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"CPU_Speed_Limit\s*=\s*(\d+)", output)
    return float(match.group(1)) if match else None


def power_status() -> tuple[str, float | None, float]:
    if platform.system() != "Darwin":
        return "Unknown", None, 0.9
    try:
        output = _system_output(["/usr/bin/pmset", "-g", "batt"])
    except (OSError, subprocess.SubprocessError):
        return "Unknown", None, 0.9

    source = (
        "AC Power"
        if "AC Power" in output
        else "Battery Power"
        if "Battery Power" in output
        else "Unknown"
    )
    match = re.search(r"(\d+)%", output)
    battery = float(match.group(1)) if match else None
    if source == "AC Power" or battery is None:
        return source, battery, 1.0
    if battery >= 50:
        return source, battery, 0.9
    if battery >= 20:
        return source, battery, 0.7
    return source, battery, 0.4


def pdf_probe(output_dir: Path) -> float | None:
    fd, raw_path = tempfile.mkstemp(
        prefix="past-paper-pdf-benchmark-", suffix=".pdf", dir=output_dir
    )
    os.close(fd)
    path = Path(raw_path)
    pages = 4
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas

        started = time.perf_counter()
        pdf = canvas.Canvas(str(path), pagesize=A4)
        for page in range(pages):
            pdf.setFont("Helvetica", 11)
            pdf.drawString(72, 780, f"Keldin diagnostic page {page + 1}")
            for line in range(36):
                y = 744 - line * 18
                pdf.line(72, y, 520, y)
            pdf.showPage()
        pdf.save()
        elapsed = max(0.001, time.perf_counter() - started)
        return pages / elapsed
    except OSError:
        raise
    except Exception:
        return None
    finally:
        with contextlib.suppress(OSError):
            path.unlink()


def apple_cpu_core_split() -> tuple[float | None, float | None]:
    if platform.system() != "Darwin":
        return None, None
    performance = sysctl_float("hw.perflevel0.physicalcpu")
    efficiency = sysctl_float("hw.perflevel1.physicalcpu")
    return performance, efficiency


def cpu_brand() -> str:
    if platform.system() == "Darwin":
        try:
            return _system_output(
                ["/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string"]
            ).strip()
        except (OSError, subprocess.SubprocessError):
            pass
    return platform.processor() or platform.machine()


def sysctl_float(name: str) -> float | None:
    try:
        raw = _system_output(["/usr/sbin/sysctl", "-n", name])
        return float(raw.strip())
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def avg(samples: list[Sample], key: str) -> float:
    values = [
        float(value) for sample in samples if (value := sample.get(key)) is not None
    ]
    return mean(values) if values else 0


def optional_mean(samples: list[Sample], key: str) -> float | None:
    values = [
        float(value) for sample in samples if (value := sample.get(key)) is not None
    ]
    return mean(values) if values else None


def latest(samples: list[Sample], key: str) -> float:
    for sample in reversed(samples):
        value = sample.get(key)
        if value is not None:
            return float(value)
    return 0.0


def memory_pressure_score_for(percent: float) -> float:
    if percent <= MEMORY_PRESSURE_COMFORT_PERCENT:
        return 1.0
    span = MEMORY_PRESSURE_CEILING_PERCENT - MEMORY_PRESSURE_COMFORT_PERCENT
    return clamp(1.0 - (percent - MEMORY_PRESSURE_COMFORT_PERCENT) / span)


def clamp(value: float, upper: float = 1.0) -> float:
    return max(0.0, min(upper, value))
