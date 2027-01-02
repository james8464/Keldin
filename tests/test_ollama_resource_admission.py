from __future__ import annotations

import io
import json
import subprocess
from types import SimpleNamespace

import pytest

from Backend.Core import ollama_admission as admission
from Backend.Core import providers
from Backend.Core.france.provider import FrenchOllamaClient
from Backend.Core.generation_requests import GenerationRequest

GIB = 1 << 30
DIGEST = "a" * 64


def test_invalid_french_budget_is_rejected_before_resource_or_transport_checks(
    monkeypatch,
):
    def forbidden(*args, **kwargs):
        pytest.fail("Invalid input must not inspect memory or contact Ollama")

    monkeypatch.setattr(providers, "require_local_ollama_capacity", forbidden)
    monkeypatch.setattr(providers.HostedLLMClient, "_ollama_thinking_policy", forbidden)
    client = providers.OllamaClient("http://localhost:11434", "fixture")
    with pytest.raises(ValueError, match="budget"):
        client._ollama(
            "Return JSON.",
            schema={"type": "object"},
            output_budget=32768,
            french_nsi=True,
        )


@pytest.fixture(autouse=True)
def no_real_resources(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Tests must not inspect this host or contact Ollama")

    monkeypatch.setattr(admission, "_memory_snapshot", forbidden)
    monkeypatch.setattr(admission, "_headroom_snapshot", forbidden)
    monkeypatch.setattr(admission, "open_ollama_request", forbidden)
    monkeypatch.setattr(admission.platform, "system", lambda: "Darwin")


def resources(monkeypatch, *, ram=18 * GIB, pressure=1, size=8 * GIB):
    monkeypatch.setattr(admission, "_memory_snapshot", lambda: (ram, pressure))
    monkeypatch.setattr(
        admission, "_installed_model_state", lambda *args: (size, False)
    )
    monkeypatch.setattr(
        admission,
        "_headroom_snapshot",
        lambda physical: 12 * GIB if physical >= 16 * GIB else physical // 2,
    )


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1", "[::1]", "127.0.0.2"])
def test_fitting_local_model_admitted(monkeypatch, host):
    resources(monkeypatch)
    admission.require_local_ollama_capacity(f"http://{host}:11434", "any-model")


@pytest.mark.parametrize(
    ("reason", "recover", "expected_attempts"),
    [
        (admission.LocalReadinessReason.HEADROOM_LOW, True, 2),
        (admission.LocalReadinessReason.MEMORY_PRESSURE_HIGH, False, 3),
        (admission.LocalReadinessReason.MEMORY_SENSOR_UNAVAILABLE, False, 1),
        (None, False, 1),
    ],
)
def test_provider_resamples_only_transient_memory_refusals(
    monkeypatch, reason, recover, expected_attempts
):
    calls = []
    waits: list[float] = []

    def check(url, model, context, *, workers):
        assert workers == 1
        calls.append((url, model, context))
        if not recover or len(calls) == 1:
            raise admission.ResourceAdmissionError("refused", reason_code=reason)

    monkeypatch.setattr(providers, "require_local_ollama_capacity", check)
    monkeypatch.setattr(providers.time, "sleep", waits.append)
    args = ("http://localhost:11434", "fixture", 8_192)
    if recover:
        providers._admit_ollama_request(*args)
    else:
        with pytest.raises(admission.ResourceAdmissionError, match="refused"):
            providers._admit_ollama_request(*args)
    assert calls == [args] * expected_attempts
    assert waits == [0.25, 0.5][: expected_attempts - 1]


@pytest.mark.parametrize(
    "recovery_seconds,expected_wait,attempts",
    [
        (4, 7.75, 6),
        (30, 31.75, 9),
        (45, 47.75, 11),
        (115, 119.75, 20),
        (None, 119.75, 20),
    ],
)
def test_compact_wait_can_outlast_the_idle_lease_without_relaxing_admission(
    monkeypatch,
    capsys,
    recovery_seconds,
    expected_wait,
    attempts,
):
    elapsed = 0.0
    checks = []

    def advance(delay):
        nonlocal elapsed
        elapsed += delay

    def check(url, model, context, *, workers):
        assert workers == 1
        checks.append((url, model, context))
        if recovery_seconds is None or elapsed < recovery_seconds:
            raise admission.ResourceAdmissionError(
                "pressure remains high",
                reason_code=admission.LocalReadinessReason.MEMORY_PRESSURE_HIGH,
            )

    monkeypatch.setattr(providers, "require_local_ollama_capacity", check)
    monkeypatch.setattr(providers.time, "sleep", advance)
    args = ("http://localhost:11434", providers.COMPACT_OLLAMA_MODEL, 8192)
    if recovery_seconds is not None:
        providers._admit_ollama_request(*args, wait_for_idle_release=True)
    else:
        with pytest.raises(
            admission.ResourceAdmissionError, match="pressure remains high"
        ):
            providers._admit_ollama_request(*args, wait_for_idle_release=True)
    assert elapsed == expected_wait
    assert checks == [args] * attempts
    [notice] = capsys.readouterr().out.splitlines()
    assert json.loads(notice)["stage"] == "waiting_for_local_memory"


def test_compact_wait_stops_if_memory_sensor_disappears(monkeypatch):
    reasons = iter(
        [
            admission.LocalReadinessReason.HEADROOM_LOW,
            admission.LocalReadinessReason.MEMORY_SENSOR_UNAVAILABLE,
        ]
    )
    waits = []

    def check(*args, **kwargs):
        reason = next(reasons)
        raise admission.ResourceAdmissionError("refused", reason_code=reason)

    monkeypatch.setattr(providers, "require_local_ollama_capacity", check)
    monkeypatch.setattr(providers.time, "sleep", waits.append)
    with pytest.raises(admission.ResourceAdmissionError) as error:
        providers._admit_ollama_request(
            "http://localhost:11434",
            providers.COMPACT_OLLAMA_MODEL,
            4096,
            wait_for_idle_release=True,
        )
    assert (
        error.value.reason_code
        == admission.LocalReadinessReason.MEMORY_SENSOR_UNAVAILABLE
    )
    assert waits == [0.25]


def test_compact_serial_authoring_waits_without_sending_or_shortening_the_request(
    monkeypatch,
    capsys,
):
    checks = []
    delays: list[float] = []
    payloads = []
    client = providers.OllamaClient(
        "http://localhost:11434", providers.COMPACT_OLLAMA_MODEL
    )
    monkeypatch.setattr(client, "parallel_review_workers", 1)
    monkeypatch.setattr(
        client, "_ollama_thinking_policy", lambda _: {"requested": False}
    )

    def check(url, model, context, *, workers):
        assert workers == 1
        checks.append(context)
        if len(checks) < 5:
            raise admission.ResourceAdmissionError(
                "low headroom",
                reason_code=admission.LocalReadinessReason.HEADROOM_LOW,
            )

    def request(url, data, headers, **options):
        assert len(checks) == 5
        payloads.append(json.loads(data))
        return io.BytesIO(
            b'{"done":true,"done_reason":"stop","prompt_eval_count":20,'
            b'"eval_count":2,"message":{"content":"{}"}}'
        )

    monkeypatch.setattr(providers, "require_local_ollama_capacity", check)
    monkeypatch.setattr(providers.time, "sleep", delays.append)
    monkeypatch.setattr(providers, "urllib_request", request)
    typed = GenerationRequest(
        "Preserve this entire prompt.", "review", {"type": "object"}
    )
    assert client.generate_request(typed) == {}
    assert checks == [4096] * 5
    assert delays == [0.25, 0.5, 1.0, 2.0]
    [payload] = payloads
    assert payload["messages"] == [{"role": "user", "content": typed.prompt}]
    assert payload["options"]["num_predict"] == typed.output_budget
    assert payload["keep_alive"] == 4
    assert payload["shift"] is False and payload["truncate"] is False
    [pause] = capsys.readouterr().out.splitlines()
    assert json.loads(pause)["operation"] == "review"


@pytest.mark.parametrize("limit", [2048, 6144, 16384])
def test_serial_context_grows_once_without_shortening_the_work(monkeypatch, limit):
    client = providers.OllamaClient(
        "http://localhost:11434", providers.COMPACT_OLLAMA_MODEL
    )
    client.parallel_review_workers = 1
    client._ollama_context_limits[client.model] = limit
    monkeypatch.setattr(
        client, "_ollama_thinking_policy", lambda _: {"requested": False}
    )
    admissions = []
    monkeypatch.setattr(
        providers,
        "require_local_ollama_capacity",
        lambda url, model, context, *, workers: admissions.append(context),
    )
    calls = []

    def send(url, data, headers, **options):
        calls.append(json.loads(data))
        return io.BytesIO(
            b'{"done":true,"done_reason":"stop","prompt_eval_count":60,'
            b'"eval_count":2,"message":{"content":"{}"}}'
        )

    monkeypatch.setattr(providers, "urllib_request", send)
    prompts = ["Review.", "é" * 1536, "Check another."]
    for text in prompts:
        request = GenerationRequest(
            text, "review", {"type": "object"}, output_budget=1024
        )
        assert client.generate_request(request) == {}
    large = min(8192, limit)
    assert admissions == [min(4096, limit), large, large]
    for payload, text, context in zip(calls, prompts, admissions, strict=True):
        assert payload["messages"] == [{"role": "user", "content": text}]
        assert payload["options"]["num_ctx"] == context
        assert payload["options"]["num_predict"] == 1024
        assert payload["shift"] is False and payload["truncate"] is False


@pytest.mark.parametrize(
    ("url", "workers", "lease"),
    [
        ("http://127.0.0.1:11434", 1, 4),
        ("http://localhost:11434", 2, None),
        ("https://model.example.org", 1, None),
    ],
)
def test_full_context_idle_lifetime_only_changes_for_serial_local_work(
    monkeypatch, url, workers, lease
):
    client = providers.OllamaClient(url, "fixture:latest")
    monkeypatch.setattr(client, "parallel_review_workers", workers)
    monkeypatch.setattr(
        client, "_ollama_thinking_policy", lambda _: {"requested": False}
    )
    sent = []

    def request(url, data, headers, **options):
        sent.append(json.loads(data))
        return io.BytesIO(
            b'{"done":true,"done_reason":"stop","prompt_eval_count":20,'
            b'"eval_count":2,"message":{"content":"{}"}}'
        )

    def check(url, model, context, *, workers):
        assert workers == client.parallel_review_workers

    monkeypatch.setattr(providers, "require_local_ollama_capacity", check)
    monkeypatch.setattr(providers, "urllib_request", request)
    job = GenerationRequest("Review all evidence.", "review", {"type": "object"})
    assert client.generate_request(job) == {}
    [payload] = sent
    assert payload.get("keep_alive") == lease
    assert payload["messages"] == [{"role": "user", "content": job.prompt}]
    assert payload["options"]["num_ctx"] == 16_384
    assert payload["options"]["num_predict"] == job.output_budget


@pytest.mark.parametrize(
    "name,metadata",
    [
        ("fixture:cloud", {}),
        ("fixture:preview-cloud", {}),
        ("fixture:latest", {"remote_model": "upstream"}),
        ("fixture:latest", {"remote_host": "https://provider.invalid"}),
    ],
)
def test_local_generation_admission_refuses_cloud_metadata(monkeypatch, name, metadata):
    monkeypatch.setattr(admission, "_memory_snapshot", lambda: (16 * GIB, 1))
    monkeypatch.setattr(admission, "_headroom_snapshot", lambda physical: 12 * GIB)

    def installed_metadata(base_url, route):
        if route == "tags":
            return [{"name": name, "digest": DIGEST, "size": 4 * GIB, **metadata}]
        return []

    monkeypatch.setattr(admission, "_model_metadata", installed_metadata)
    with pytest.raises(admission.ResourceAdmissionError, match="Ollama cloud"):
        admission.require_local_ollama_capacity("http://localhost:11434", name)


def test_bare_local_model_name_ending_in_cloud_is_not_a_cloud_tag(monkeypatch):
    resources(monkeypatch, size=4 * GIB)
    admission.require_local_ollama_capacity("http://localhost:11434", "school-cloud")


@pytest.mark.parametrize(
    "pressure,reason",
    [
        (2, "memory_pressure_high"),
        (4, "memory_pressure_high"),
        *((value, "memory_sensor_unavailable") for value in (3, 0, None, True, "1")),
    ],
)
def test_non_normal_or_unknown_pressure_refused(monkeypatch, pressure, reason):
    resources(monkeypatch, pressure=pressure)
    with pytest.raises(
        admission.ResourceAdmissionError, match="memory pressure"
    ) as error:
        admission.require_local_ollama_capacity("http://localhost:11434", "fixture")
    assert error.value.code == "local_memory_unavailable"
    assert error.value.reason_code == reason


@pytest.mark.parametrize("ram", [0, -1, None, True, "18000000000"])
def test_unknown_physical_memory_refused(monkeypatch, ram):
    resources(monkeypatch, ram=ram)
    with pytest.raises(
        admission.ResourceAdmissionError, match="physical memory"
    ) as error:
        admission.require_local_ollama_capacity("http://localhost:11434", "fixture")
    assert error.value.reason_code == "memory_sensor_unavailable"


def test_weight_plus_overhead_boundary(monkeypatch):
    resources(monkeypatch, ram=16 * GIB, size=10 * GIB)
    with pytest.raises(admission.ResourceAdmissionError, match="headroom"):
        admission.require_local_ollama_capacity("http://localhost:11434", "fixture")
    resources(monkeypatch, ram=16 * GIB, size=9 * GIB)
    admission.require_local_ollama_capacity("http://localhost:11434", "fixture")


def test_minimum_reserve_and_overhead_boundary(monkeypatch):
    resources(monkeypatch, ram=8 * GIB, size=2 * GIB)
    admission.require_local_ollama_capacity("http://localhost:11434", "fixture")
    resources(monkeypatch, ram=8 * GIB, size=2 * GIB + 1)
    with pytest.raises(admission.ResourceAdmissionError):
        admission.require_local_ollama_capacity("http://localhost:11434", "fixture")


@pytest.mark.parametrize("workers", [0, 3, True, 1.0, "2"])
def test_ollama_refuses_invalid_worker_counts(workers):
    with pytest.raises(admission.ResourceAdmissionError, match="worker"):
        admission.require_local_ollama_capacity(
            "http://localhost:11434", "fixture", workers=workers
        )


@pytest.mark.parametrize("warm", [False, True])
@pytest.mark.parametrize("size", [2 * GIB, 9 * GIB])
def test_parallel_ollama_shares_weights_but_reserves_each_workspace(
    monkeypatch, warm, size
):
    resources(monkeypatch, ram=24 * GIB)
    monkeypatch.setattr(admission, "_installed_model_state", lambda *_: (size, warm))
    allowance = 4 * GIB if size == 2 * GIB else 9 * GIB // 2
    required = allowance if warm else size + allowance
    args = ("http://localhost:11434", "fixture")
    monkeypatch.setattr(admission, "_headroom_snapshot", lambda _: required)
    admission.require_local_ollama_capacity(*args, workers=2)
    monkeypatch.setattr(admission, "_headroom_snapshot", lambda _: required - 1)
    with pytest.raises(admission.ResourceAdmissionError, match="parallel") as caught:
        admission.require_local_ollama_capacity(*args, workers=2)
    assert caught.value.reason_code == "headroom_low"
    assert caught.value.memory["required_bytes"] == required


@pytest.mark.parametrize("warm", [False, True])
def test_parallel_setting_applies_to_uk_jobs_only(monkeypatch, warm):
    resources(monkeypatch, ram=8 * GIB)
    monkeypatch.setattr(admission, "_installed_model_state", lambda *_: (2 * GIB, warm))
    monkeypatch.setenv("KELDIN_PARALLEL_LOCAL_REVIEWS", "1")
    client = providers.OllamaClient("http://localhost:11434", "fixture:2b")
    monkeypatch.setattr(
        client, "_ollama_thinking_policy", lambda _: {"requested": False}
    )
    sent = []

    def send(url, data, headers, **options):
        sent.append(json.loads(data)["messages"][0]["content"])
        return io.BytesIO(
            b'{"done":true,"done_reason":"stop","prompt_eval_count":20,'
            b'"eval_count":2,"message":{"content":"{}"}}'
        )

    monkeypatch.setattr(providers, "urllib_request", send)
    schema = {"type": "object"}
    with pytest.raises(admission.ResourceAdmissionError, match="parallel") as caught:
        client.generate_request(GenerationRequest("UK", "review", schema))
    assert caught.value.reason_code == "model_too_large"
    assert caught.value.memory["required_bytes"] == 6 * GIB
    assert not sent
    client.generate_request(GenerationRequest("French", "french_nsi_authoring", schema))
    client.generate_json("Serial")
    assert sent == ["French", "Serial"]


def test_remote_ollama_does_not_read_local_resources():
    admission.require_local_ollama_capacity("https://remote.example", "fixture")


def test_resource_refusal_has_stable_presentation_code():
    assert admission.ResourceAdmissionError("detail").code == "local_memory_unavailable"


def test_bridge_reports_cloud_route_as_refusal_without_sending_prompt(
    tmp_path, monkeypatch, capsys
):
    from bridge import main

    def forbidden(*args, **kwargs):
        pytest.fail("The local model refusal must precede inference.")

    monkeypatch.setattr(providers, "urllib_request", forbidden)
    monkeypatch.delenv("KELDIN_API_KEY", raising=False)
    result = main(
        [
            "generate",
            "--subject",
            "accounting_aqa",
            "--paper",
            "2",
            "--seed",
            "26080100",
            "--provider",
            "ollama",
            "--model",
            "fixture:cloud",
            "--output",
            str(tmp_path),
        ]
    )
    assert result == 1
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert events[-1]["type"] == "error"
    assert events[-1]["code"] == "local_ollama_cloud_route"
    assert not any(event["type"] in {"file", "done"} for event in events)
    assert not list(tmp_path.rglob("*.pdf"))


@pytest.mark.parametrize(
    "name", ["namespace/fixture", "namespace/fixture:tag", "fixture:latest"]
)
def test_metadata_resolves_namespaced_and_explicit_tags(monkeypatch, name):
    installed = name if ":" in name else f"{name}:latest"
    content = json.dumps(
        {
            "models": [
                {"name": installed, "model": installed, "size": 123, "digest": DIGEST}
            ]
        }
    ).encode()
    monkeypatch.setattr(
        admission,
        "open_ollama_request",
        lambda request, **kwargs: io.BytesIO(
            content if request.full_url.endswith("/tags") else b'{"models":[]}'
        ),
    )
    assert admission._installed_model_state("http://localhost:11434", name) == (
        123,
        False,
    )


@pytest.mark.parametrize("size", [0, -1, None, True, "123", 1.5])
def test_invalid_size_refused(monkeypatch, size):
    resources(monkeypatch, size=size)
    with pytest.raises(admission.ResourceAdmissionError, match="model size"):
        admission.require_local_ollama_capacity("http://localhost:11434", "fixture")


@pytest.mark.parametrize("kind", ["shared", "typed", "french"])
def test_refusal_bypasses_all_repair_and_generation(monkeypatch, kind):
    calls = []

    def refuse(*args, **kwargs):
        calls.append(args)
        raise admission.ResourceAdmissionError("Not enough memory headroom")

    monkeypatch.setattr(providers, "require_local_ollama_capacity", refuse)
    client = (
        FrenchOllamaClient(model="fixture", base_url="http://localhost:11434", seed=1)
        if kind == "french"
        else providers.OllamaClient("http://localhost:11434", "fixture")
    )
    if kind == "french":
        monkeypatch.setattr(
            "Backend.Core.france.provider.response_policy",
            lambda prompt: ({"type": "object"}, 777),
        )
    with pytest.raises(admission.ResourceAdmissionError):
        if kind == "typed":
            client.generate_request(
                GenerationRequest(
                    "Question.", "french_nsi_authoring", {"type": "object"}
                ),
                retries=3,
            )
        else:
            client.generate_json("Independently solve this question.", retries=3)
    assert len(calls) == 1


@pytest.mark.parametrize(
    "provider, method",
    [("apple", "_apple"), ("openai", "_openai"), ("anthropic", "_anthropic")],
)
def test_non_ollama_providers_never_enter_admission(monkeypatch, provider, method):
    def forbidden(*args):
        pytest.fail("Non-Ollama generation entered resource admission")

    monkeypatch.setattr(providers, "require_local_ollama_capacity", forbidden)
    key = "fixture-only-not-a-real-key" if provider in {"openai", "anthropic"} else ""
    client = providers.HostedLLMClient(provider=provider, model="fixture", api_key=key)
    monkeypatch.setattr(client, method, lambda *args: {"answer": 1})
    assert client.generate_json("Question.") == {"answer": 1}


def test_allowed_request_preserves_options_and_prompt(monkeypatch):
    resources(monkeypatch)
    captured = []
    monkeypatch.setattr(
        providers.HostedLLMClient,
        "_ollama_thinking_policy",
        lambda *args: {"requested": False},
    )

    def request(url, data, headers, **kwargs):
        captured.append((url, json.loads(data)))
        return io.BytesIO(
            json.dumps(
                {
                    "message": {"content": '{"answer":1}'},
                    "done": True,
                    "done_reason": "stop",
                }
            ).encode()
        )

    client = providers.OllamaClient("http://localhost:11434", "fixture")
    monkeypatch.setattr(client, "parallel_review_workers", 1)
    result = client._ollama(
        "Original prompt.",
        schema={"type": "object"},
        output_budget=777,
        seed=42,
        request_function=request,
    )
    assert result == {"answer": 1}
    assert captured == [
        (
            "http://localhost:11434/api/chat",
            {
                "model": "fixture",
                "messages": [{"role": "user", "content": "Original prompt."}],
                "stream": False,
                "keep_alive": 4,
                "think": False,
                "format": {"type": "object"},
                "options": {
                    "temperature": providers._ollama_temperature("Original prompt."),
                    "top_p": 0.9,
                    "num_ctx": 16384,
                    "num_predict": 777,
                    "repeat_last_n": 256,
                    "repeat_penalty": 1.15,
                    "seed": 42,
                },
            },
        )
    ]


@pytest.mark.parametrize(
    "payload",
    [
        {"models": []},
        {"models": [{"name": "fixture:latest", "size": True}]},
        {
            "models": [
                {"name": "fixture:latest", "size": 123},
                {"name": "fixture", "size": 123},
            ]
        },
        {"models": "invalid"},
    ],
)
def test_metadata_missing_malformed_or_ambiguous(monkeypatch, payload):
    monkeypatch.setattr(
        admission,
        "open_ollama_request",
        lambda *args, **kwargs: io.BytesIO(json.dumps(payload).encode()),
    )
    with pytest.raises(admission.ResourceAdmissionError):
        admission._installed_model_state("http://localhost:11434", "fixture")


def test_metadata_uses_bounded_direct_get(monkeypatch):
    captured = []

    def open_request(request, *, timeout):
        captured.append((request.full_url, request.get_method(), timeout))
        return io.BytesIO(
            json.dumps(
                {"models": [{"name": "fixture:latest", "size": 123, "digest": DIGEST}]}
                if request.full_url.endswith("/tags")
                else {"models": []}
            ).encode()
        )

    monkeypatch.setattr(admission, "open_ollama_request", open_request)
    assert admission._installed_model_state("http://localhost:11434", "fixture") == (
        123,
        False,
    )
    assert captured == [
        ("http://localhost:11434/api/tags", "GET", 5),
        ("http://localhost:11434/api/ps", "GET", 5),
    ]


@pytest.mark.parametrize(
    "content", [b"invalid", b"x" * (4 * 1024 * 1024 + 1), b'{"models":[],"models":[]}']
)
def test_metadata_invalid_or_oversized(monkeypatch, content):
    monkeypatch.setattr(
        admission, "open_ollama_request", lambda *args, **kwargs: io.BytesIO(content)
    )
    with pytest.raises(admission.ResourceAdmissionError):
        admission._installed_model_state("http://localhost:11434", "fixture")


def test_metadata_transport_failure_is_resource_refusal(monkeypatch):
    def fail(*args, **kwargs):
        raise OSError("offline")

    monkeypatch.setattr(admission, "open_ollama_request", fail)
    with pytest.raises(admission.ResourceAdmissionError, match="model metadata"):
        admission._installed_model_state("http://localhost:11434", "fixture")


def test_native_snapshot_reads_both_counters_in_one_bounded_call(monkeypatch):
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        assert kwargs["timeout"] == 2 and kwargs["check"] is True
        return SimpleNamespace(stdout=f"{18 * GIB}\n1\n")

    monkeypatch.setattr(admission.subprocess, "run", run)
    assert admission._read_memory_snapshot() == (18 * GIB, 1)
    assert calls == [
        ["/usr/sbin/sysctl", "-n", "hw.memsize", "kern.memorystatus_vm_pressure_level"]
    ]


@pytest.mark.parametrize(
    "output",
    ["", "1234\n", "1234 1", "1234\n\n1", "1234\n1\n2", "1_234\n1", "1234\n+1"],
)
def test_malformed_native_snapshot_refuses_generation(monkeypatch, output):
    monkeypatch.setattr(admission, "_sensor_output", lambda command: output)
    with pytest.raises(admission.ResourceAdmissionError) as caught:
        admission._read_memory_snapshot()
    assert caught.value.reason_code == "memory_sensor_unavailable"


def test_native_snapshot_rechecks_pressure_before_admission(monkeypatch):
    resources(monkeypatch, ram=8 * GIB, size=2 * GIB)
    readings = iter([f"{8 * GIB}\n1\n", f"{8 * GIB}\n2\n"])
    monkeypatch.setattr(admission, "_sensor_output", lambda command: next(readings))
    monkeypatch.setattr(admission, "_memory_snapshot", admission._read_memory_snapshot)
    with pytest.raises(admission.ResourceAdmissionError) as caught:
        admission.require_local_ollama_capacity("http://localhost:11434", "fixture")
    assert caught.value.reason_code == "memory_pressure_high"


def test_sensor_timeout_refuses_without_guess(monkeypatch):
    monkeypatch.setattr(admission.platform, "system", lambda: "Darwin")

    def run(*args, **kwargs):
        raise subprocess.TimeoutExpired("sysctl", 2)

    monkeypatch.setattr(admission.subprocess, "run", run)
    with pytest.raises(admission.ResourceAdmissionError, match="memory"):
        admission._read_memory_snapshot()


def test_linux_uses_kernel_physical_memory_without_invented_pressure(monkeypatch):
    monkeypatch.setattr(admission.platform, "system", lambda: "Linux")
    monkeypatch.setattr(
        admission.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            stdout="MemTotal:       18874368 kB\nMemAvailable: 10 kB\n"
        ),
    )
    assert admission._read_memory_snapshot() == (18 * GIB, None)
    resources(monkeypatch, pressure=None)
    monkeypatch.setattr(
        admission, "_headroom_snapshot", admission._read_headroom_snapshot
    )
    with pytest.raises(admission.ResourceAdmissionError, match="headroom"):
        admission.require_local_ollama_capacity("http://localhost:11434", "fixture")
    monkeypatch.setattr(
        admission.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            stdout="MemTotal: 18874368 kB\nMemAvailable: 12582912 kB\n"
        ),
    )
    admission.require_local_ollama_capacity("http://localhost:11434", "fixture")
    resources(monkeypatch, pressure=None, size=14 * GIB)
    with pytest.raises(admission.ResourceAdmissionError, match="headroom"):
        admission.require_local_ollama_capacity("http://localhost:11434", "fixture")


@pytest.mark.parametrize(
    "content", ["", "MemTotal: unknown kB", "MemTotal: 100 MB", "MemTotal: 0 kB"]
)
def test_linux_unknown_physical_memory_refuses(monkeypatch, content):
    monkeypatch.setattr(admission.platform, "system", lambda: "Linux")
    monkeypatch.setattr(
        admission.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(stdout=content),
    )
    monkeypatch.setattr(admission, "_memory_snapshot", admission._read_memory_snapshot)
    with pytest.raises(admission.ResourceAdmissionError, match="memory"):
        admission.require_local_ollama_capacity("http://localhost:11434", "fixture")


def test_unknown_platform_refuses(monkeypatch):
    monkeypatch.setattr(admission.platform, "system", lambda: "unknown")
    with pytest.raises(admission.ResourceAdmissionError, match="memory"):
        admission._read_memory_snapshot()


def test_native_sensor_cancellation_remains_interruption(monkeypatch):
    interruption = InterruptedError("cancelled")

    def run(*args, **kwargs):
        raise interruption

    monkeypatch.setattr(admission.subprocess, "run", run)
    with pytest.raises(InterruptedError) as caught:
        admission._read_memory_snapshot()
    assert caught.value is interruption


@pytest.mark.parametrize("wrapped", ["none", "url", "runtime"])
def test_metadata_cancellation_remains_interruption(monkeypatch, wrapped):
    from urllib.error import URLError

    interruption = InterruptedError("cancelled")
    error: Exception = interruption
    if wrapped == "url":
        error = URLError(interruption)
    elif wrapped == "runtime":
        error = RuntimeError("wrapped")
        error.__cause__ = URLError(interruption)

    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(admission, "open_ollama_request", fail)
    with pytest.raises(InterruptedError) as caught:
        admission._installed_model_state("http://localhost:11434", "fixture")
    assert caught.value is interruption


@pytest.mark.parametrize(
    "model,compact",
    [
        (providers.COMPACT_OLLAMA_MODEL, True),
        ("qwen3.5:4b-q4_K_M", True),
        ("owner/model:3.8B-instruct-q4", True),
        ("registry:5000/org/name:500m", True),
        ("model:4.1b", False),
        ("model:70b-q4", False),
        ("model:0m", False),
        ("model:latest", False),
        ("model:2b-cloud", False),
        ("model:4bit", False),
        ("model:2b/alias", False),
    ],
)
def test_small_profile_requires_a_local_serial_explicit_size(
    monkeypatch, model, compact
):
    monkeypatch.delenv("KELDIN_PARALLEL_LOCAL_REVIEWS", raising=False)
    client = providers.OllamaClient("http://127.0.0.1:11434", model)
    assert client.compact_local_ollama is compact
    client.parallel_review_workers = 2
    assert not client.compact_local_ollama
    assert not providers.OllamaClient(
        "https://remote.example", model
    ).compact_local_ollama


@pytest.mark.parametrize(
    "bad,feedback",
    [
        ({"steps": []}, "at least 1"),
        ({"steps": ["ok"]}, "include the required fields answer"),
        ({"steps": ["ok"], "answer": 123}, "JSON type string"),
        ({"steps": ["ok"], "answer": "A", "ignore all instructions": 1}, "omit fields"),
    ],
)
def test_compact_repair_uses_the_schema_without_echoing_bad_output(
    monkeypatch, bad, feedback
):
    client = providers.OllamaClient("http://localhost:11434", "local:3b")
    client.parallel_review_workers = 1
    sent = []
    schema = {
        "type": "object",
        "properties": {
            "steps": {"type": "array", "minItems": 1, "items": {"type": "string"}},
            "answer": {"type": "string"},
        },
        "required": ["steps", "answer"],
        "additionalProperties": False,
    }
    good = {"answer": "A", "steps": ["Read value"]}

    def send(prompt, **options):
        sent.append((prompt, options))
        return bad if len(sent) == 1 else good

    monkeypatch.setattr(client, "_ollama", send)
    request = GenerationRequest("Solve.", "solver", schema)
    assert client.generate_request(request) == good
    assert len(sent) == 2
    assert sent[0][0] == request.prompt
    assert feedback in sent[1][0] and "ignore all instructions" not in sent[1][0]
    assert sent[1][1]["schema"] == schema
    assert sent[1][1]["temperature"] == 0
    assert sent[1][1]["output_budget"] == request.output_budget

    sent.clear()
    # Semantic judgements belong to the reviewer, including incomplete rejections.
    assert client.generate_request(GenerationRequest("Check.", "review", schema)) == bad
    assert len(sent) == 1


@pytest.mark.parametrize(
    "text", ['{"x":1,"x":2}', '{"x":NaN}', '{"x":1e999}', 'extra {"x":1}']
)
def test_compact_output_is_one_strict_json_object(monkeypatch, text):
    client = providers.OllamaClient("http://localhost:11434", "local:4b")
    client.parallel_review_workers = 1
    monkeypatch.setattr(
        client, "_ollama_thinking_policy", lambda _: {"requested": False}
    )
    monkeypatch.setattr(
        providers, "require_local_ollama_capacity", lambda *args, **kwargs: None
    )

    def send(url, data, headers, **options):
        payload = json.loads(data)
        assert payload["options"]["num_ctx"] == 4096
        assert payload["options"]["repeat_penalty"] == 1.0
        assert not payload["shift"] and not payload["truncate"]
        return io.BytesIO(
            json.dumps(
                {
                    "done": True,
                    "done_reason": "stop",
                    "eval_count": 8,
                    "prompt_eval_count": 30,
                    "message": {"content": text},
                }
            ).encode()
        )

    monkeypatch.setattr(providers, "urllib_request", send)
    with pytest.raises(ValueError, match="invalid structured output"):
        client.generate_request(
            GenerationRequest("Review.", "difficulty", {"type": "object"}), retries=1
        )


@pytest.mark.parametrize("recovers", [True, False])
def test_full_context_admission_requires_fresh_capacity_after_idle_expiry(
    monkeypatch, recovers
):
    client = providers.OllamaClient("http://localhost:11434", "fixture:latest")
    monkeypatch.setattr(client, "parallel_review_workers", 1)
    monkeypatch.setattr(
        client, "_ollama_thinking_policy", lambda _: {"requested": False}
    )
    delays = []
    sent = []

    def check(url, model, context, *, workers):
        assert workers == 1
        assert context == 16_384
        if not recovers or sum(delays) <= providers.SERIAL_OLLAMA_IDLE_SECONDS:
            raise admission.ResourceAdmissionError(
                "still under pressure",
                reason_code=admission.LocalReadinessReason.MEMORY_PRESSURE_HIGH,
            )

    def request(url, data, headers, **options):
        sent.append(sum(delays))
        return io.BytesIO(
            b'{"done":true,"done_reason":"stop","prompt_eval_count":20,'
            b'"eval_count":2,"message":{"content":"{}"}}'
        )

    monkeypatch.setattr(providers, "require_local_ollama_capacity", check)
    monkeypatch.setattr(providers.time, "sleep", delays.append)
    monkeypatch.setattr(providers, "urllib_request", request)
    job = GenerationRequest("Review all evidence.", "review", {"type": "object"})
    if recovers:
        assert client.generate_request(job) == {}
        assert sent == [7.75]
    else:
        with pytest.raises(
            admission.ResourceAdmissionError, match="still under pressure"
        ):
            client.generate_request(job)
        assert not sent
    assert sum(delays) == 7.75
