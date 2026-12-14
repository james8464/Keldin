"""Offline behavior at command, provider, benchmark and private-source boundaries."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from Backend.Core import benchmark, offline
from Backend.Core.cli import build_parser
from Backend.Core.providers import HostedLLMClient


def _bridge(*arguments):
    return subprocess.run(
        [
            sys.executable,
            str(Path(__file__).resolve().parents[1] / "bridge.py"),
            *arguments,
        ],
        env=os.environ | {"KELDIN_OFFLINE": "1", "KELDIN_API_KEY": "fixture-secret"},
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


@pytest.mark.parametrize(
    "arguments",
    [
        ["generate", "--subject", "economics", "--provider", "openai"],
        ["generate", "--subject", "economics", "--provider", "anthropic"],
        ["generate", "--subject", "economics", "--provider", "apple_intelligence"],
        ["generate", "--subject", "economics", "--model", "example:cloud"],
        [
            "generate",
            "--subject",
            "economics",
            "--ollama-url",
            "https://example.invalid",
        ],
        ["ollama-status", "--ollama-url", "https://example.invalid"],
        ["list-models", "--allow-remote"],
        ["setup-mlx", "--model", "owner/model"],
        ["mlx-download-info", "--model", "owner/model"],
        ["pull-model", "--model", "example:tiny"],
        ["prepare-french-references", "--output", "unused"],
    ],
)
def test_offline_policy_refuses_network_operations(arguments):
    with pytest.raises(ValueError, match=r"(?i)offline mode"):
        offline.check_command(build_parser().parse_args(arguments))


def test_public_bridge_blocks_before_publication_or_secret_handling(tmp_path):
    result = _bridge(
        "generate",
        "--subject",
        "economics",
        "--provider",
        "openai",
        "--output",
        str(tmp_path),
    )
    assert result.returncode == 1
    assert "fixture-secret" not in result.stdout + result.stderr
    assert not result.stderr
    assert json.loads(result.stdout.splitlines()[-1])["code"] == "offline_mode"
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "arguments",
    [
        ["--provider", "openai", "--dry-run"],
        ["--provider", "ollama", "--ollama-url", "http://127.0.0.1:11434"],
        ["--provider", "ollama", "--ollama-url", "http://[::1]:11434"],
        ["--provider", "apple"],
    ],
)
def test_offline_local_generation_and_previews_drop_secrets(arguments):
    args = build_parser().parse_args(
        ["generate", "--subject", "economics", "--api-key", "fixture", *arguments]
    )
    offline.check_command(args)
    assert args.api_key == ""


def test_direct_hosted_client_cannot_bypass_offline_mode(monkeypatch):
    monkeypatch.setenv("KELDIN_OFFLINE", "1")
    client = HostedLLMClient(provider="openai", model="fixture", api_key="fixture")
    with pytest.raises(ValueError, match="Offline mode"):
        client.generate_json("private fixture")


def test_offline_process_rejects_nonlocal_destinations_without_connecting():
    offline._local_sockets_only("socket.getaddrinfo", ("localhost", 11434))
    offline._local_sockets_only("socket.connect", (None, ("::1", 11434)))
    offline._local_sockets_only("socket.connect", (None, "/tmp/test.socket"))
    with pytest.raises(PermissionError):
        offline._local_sockets_only("socket.getaddrinfo", ("example.invalid", 443))
    with pytest.raises(PermissionError):
        offline._local_sockets_only("socket.connect", (None, ("192.0.2.1", 443)))


def test_benchmark_skips_internet_probes_offline(tmp_path, monkeypatch):
    monkeypatch.setenv("KELDIN_OFFLINE", "1")
    monkeypatch.setattr(
        benchmark, "network_probe", lambda: pytest.fail("internet probe")
    )
    monkeypatch.setattr(benchmark, "ollama_latency_ms", lambda: 5)
    monkeypatch.setattr(benchmark, "pdf_probe", lambda _: 10)
    monkeypatch.setattr(benchmark, "emit_static_metrics", lambda: None)
    monkeypatch.setattr(benchmark, "cpu_probe", lambda _: 1)
    monkeypatch.setattr(benchmark, "disk_probe", lambda *_: (1, 2, 3, 4))
    monkeypatch.setattr(benchmark, "memory_snapshot", lambda: (1, 2, 3))
    monkeypatch.setattr(benchmark, "cpu_load_percent", lambda: 0)
    monkeypatch.setattr(benchmark, "thermal_speed_limit_percent", lambda: 100)
    samples, _ = benchmark.collect_samples(0.1, tmp_path)
    assert samples[0]["network_latency_ms"] is None
    assert samples[0]["network_download_mb_s"] is None
    assert samples[0]["ollama_latency_ms"] == 5


def test_private_import_does_not_process_embedded_files():
    import pymupdf

    from Backend.Core.custom_assessment_evidence import (
        LocalSource,
        build_custom_evidence,
    )
    from Backend.Core.custom_assessment_visual import render_custom_source_page

    papers = []
    for index in range(3):
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((50, 50), f"Private paper {index}")
            if index == 2:
                pdf.embfile_add("notes.txt", b"private fixture")
            papers.append(LocalSource("question-paper", pdf.tobytes()))
    with pytest.raises(ValueError, match="embedded files"):
        build_custom_evidence(papers)
    with pytest.raises(ValueError, match="embedded files"):
        render_custom_source_page(papers[2], 1)


def test_offline_in_process_calls_leave_the_host_environment_unchanged(
    monkeypatch, capsys
):
    from Backend.Core.cli import main

    monkeypatch.setenv("KELDIN_OFFLINE", "1")
    monkeypatch.setenv("HF_HUB_OFFLINE", "0")
    monkeypatch.setenv("KELDIN_API_KEY", "fixture")
    assert main(["pull-model", "--model", "example:tiny"]) == 1
    assert "offline_mode" in capsys.readouterr().out
    assert os.environ["KELDIN_API_KEY"] == "fixture"
    assert os.environ["HF_HUB_OFFLINE"] == "0"
