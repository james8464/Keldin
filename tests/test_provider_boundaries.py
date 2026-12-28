"""Offline provider contracts, including terminal failures and resource limits."""

import io
import json
import sys
import threading
from concurrent.futures import CancelledError
from unittest.mock import Mock, call
from urllib.error import HTTPError

import pytest

from Backend.Core import providers as p
from Backend.Core.generation_diagnostics import GenerationEvidenceError
from tests.test_deepseek_provider import client, mock_transport, response, typed_request


@pytest.mark.parametrize(
    "url",
    [
        "file:///tmp/model",
        "http://:11434",
        "http://localhost:0",
        "http://localhost:65536",
        "http://localhost:not-a-port",
        "http://@localhost",
        "http://localhost:",
        "http://test:private@localhost",
        "http://localhost/v1?private",
        "http://localhost/#private",
        "http://local\thost",
        "https://local host/",
        "https://localhost\\path",
        "https://localhost;private",
    ],
)
def test_ambiguous_provider_destination_is_rejected_before_use(url):
    with pytest.raises(ValueError) as exc:
        p.OllamaClient(url, "fixture")
    assert "private" not in str(exc.value)


@pytest.mark.parametrize(
    "url",
    ["http://[::1]:11434", "http://localhost:11434", "https://example.test/ollama"],
)
def test_clean_endpoint_keeps_address_and_path(url):
    assert p.OllamaClient(" " + url + "/// ", "fixture").base_url == url


@pytest.mark.parametrize("slots", ["one", False, {}, ["a", "a"], [1], [" "], [["x"]]])
def test_solver_rejects_invalid_slots_in_legacy_prompt(slots):
    prompt = "Independently solve\n" + json.dumps({"item": {"response_slots": slots}})
    with pytest.raises(ValueError, match="Invalid response slots"):
        p._ollama_json_schema(prompt)


def test_invalid_batch_metadata_cannot_invent_questions():
    assert p._prompt_batch_items("REVIEW_DATA=[malformed") == []
    assert p._edexcel_part_count("Parts: none") == 0
    assert not p._locked_mark_scheme("not a schema")
    assert p._schema_array_count({}, "answers") == 1
    assert p._schema_array_count({"properties": {"answers": False}}, "answers") == 1
    with pytest.raises(ValueError, match="owned allocations"):
        p._ollama_open_credit_fields(None, {})


@pytest.mark.parametrize(
    ("draft", "schema", "hint"),
    [
        ({}, {"required": ["private item"]}, "include all required fields"),
        (
            {"key": "private item"},
            {"properties": {"key": {"enum": ["a"]}}},
            "follow the supplied schema",
        ),
    ],
)
def test_repair_hint_omits_private_text(draft, schema, hint):
    with pytest.raises(GenerationEvidenceError) as exc:
        p._check_compact_draft(draft, schema)
    assert hint in exc.value.details["repair"]
    assert "private item" not in str(exc.value) + str(exc.value.details)


@pytest.mark.parametrize("timeout", [0, 601, True, 1.5])
def test_invalid_timeout_cannot_open_request(monkeypatch, timeout):
    monkeypatch.setattr(
        "urllib.request.urlopen", lambda *a, **kw: pytest.fail("network access")
    )
    with pytest.raises(ValueError, match="timeout"):
        p.urllib_request("https://example.test", b"", {}, timeout_seconds=timeout)


def test_cooldown_does_not_sleep_or_render_nonfinite_delay(monkeypatch):
    err = HTTPError(
        "https://example.test", 429, "busy", {"Retry-After": "9" * 400}, io.BytesIO()
    )
    request = Mock(side_effect=err)
    monkeypatch.setattr("urllib.request.urlopen", request)
    monkeypatch.setattr(p.time, "sleep", lambda _: pytest.fail("should not retry"))
    with pytest.raises(RuntimeError, match="Try again later"):
        p.urllib_request("https://example.test", b"", {})
    assert request.call_count == 1 and err.closed


def test_backoff_parses_utc_and_falls_back_on_invalid_dates(monkeypatch):
    monkeypatch.setattr(p.time, "time", lambda: 0)
    assert p._retry_delay(2, "01 Jan 1970 00:00:09") == 9
    assert p._retry_delay(2, "later") == 4


@pytest.mark.parametrize("text", ["Prefix {malformed} trailing", "[]", "1"])
def test_non_object_completion_is_refused(text):
    with pytest.raises(ValueError):
        p.parse_json_object(text)


def test_provider_response_read_has_hard_bound():
    stream = io.BytesIO(b"x" * 2_100_000)
    with pytest.raises(RuntimeError, match="2 MB"):
        p._read_json_response(stream)
    assert stream.tell() == 2_097_153


@pytest.mark.parametrize("defect", ["nonobject", "usage", "item", "part", "array"])
def test_vendor_response_shape_is_bound_before_credit(monkeypatch, defect):
    data = response()
    if defect == "nonobject":
        data = []
    elif defect == "usage":
        data["usage"] = []
    elif defect == "item":
        data["output"].append(None)
    elif defect == "part":
        data["output"][-1]["content"] = []
    else:
        data["output"][-1]["content"][0]["text"] = "[]"
    calls = mock_transport(monkeypatch, data)
    with pytest.raises(GenerationEvidenceError):
        client().generate_request(typed_request())
    assert len(calls) == 1


def test_wrong_request_object_and_provider_never_invoke_transport(monkeypatch):
    monkeypatch.setattr(p, "offline_mode", lambda: False)
    other = p.HostedLLMClient(provider="unknown", model="test", api_key="")
    with pytest.raises(TypeError, match="GenerationRequest"):
        other.generate_request({})
    with pytest.raises(RuntimeError, match="Unsupported provider"):
        other.generate_json("test")


def test_apple_cold_load_rechecks_after_successful_probe(monkeypatch, mlx_snapshot):
    check = Mock()
    monkeypatch.setattr(p, "ensure_mlx_memory_capacity", check)
    monkeypatch.setattr(p, "resolve_local_mlx_model", lambda _: str(mlx_snapshot))
    monkeypatch.setitem(sys.modules, "mlx_lm", None)
    apple = p.hosted_client(provider="apple", model="test", dry_run=False, api_key="")
    with pytest.raises(p.MLXRuntimeError) as exc:
        apple._load_apple_model()
    assert exc.value.code == p.MLXRuntimeStatus.UNAVAILABLE.value
    assert (
        check.call_args_list
        == [call(str(mlx_snapshot), workers=apple.parallel_generation_workers)] * 2
    )


def test_serial_batch_failure_is_isolated_and_cancellation_stops_next_request(
    monkeypatch,
):
    apple = p.HostedLLMClient(provider="apple", model="test", api_key="")
    stop = threading.Event()

    def generate(prompt, _schema):
        if prompt == "first":
            raise ValueError("bad item")
        if prompt == "second":
            stop.set()
            return "ok"
        pytest.fail("decoded after cancellation")

    monkeypatch.setattr(apple, "_apple_response", generate)
    results = apple._run_apple_batch(
        [(s, {}) for s in ("first", "second", "last")], stop
    )
    assert isinstance(results[0], ValueError)
    assert results[1] == "ok"
    assert isinstance(results[2], CancelledError)


def test_missing_structured_runtime_has_setup_guidance(monkeypatch):
    monkeypatch.setitem(sys.modules, "llguidance", None)
    apple = p.HostedLLMClient(provider="apple", model="test", api_key="")
    with pytest.raises(RuntimeError, match="guided setup"):
        apple._mlx_batch_structured_responses([], threading.Event())


@pytest.mark.parametrize(
    "content", [None, "[]", "é" * 524289], ids=["missing", "array", "oversize-utf8"]
)
def test_local_structure_errors_never_echo_content(monkeypatch, content):
    client = p.OllamaClient("http://localhost:11434", "example")
    monkeypatch.setattr(p, "_admit_ollama_request", Mock())
    monkeypatch.setattr(
        client, "_ollama_thinking_policy", lambda _: {"requested": False}
    )
    monkeypatch.setattr(
        client,
        "_send_ollama_chat",
        Mock(
            return_value={
                "done": True,
                "message": {"content": content},
                "done_reason": "stop",
            }
        ),
    )
    with pytest.raises(GenerationEvidenceError) as exc:
        client._ollama("private prompt", strict_json=True)
    assert exc.value.details["kind"] == "provider_structure"
    assert "private prompt" not in str(exc.value.details)
    assert len(str(exc.value.details)) < 1024


def test_oversized_local_prompt_is_reported_as_context_failure():
    client = p.OllamaClient("http://localhost:11434", "example")
    err = HTTPError("http://localhost", 413, "size", {}, io.BytesIO())

    def refuse(*args, **kwargs):
        raise RuntimeError("input length exceeds the context length") from err

    with pytest.raises(GenerationEvidenceError) as exc:
        client._send_ollama_chat(
            b"",
            prompt="private prompt",
            request_function=refuse,
            french_nsi=False,
            checked_context=True,
            context=8192,
            budget=512,
        )
    assert exc.value.details["kind"] == "context_capacity"
    assert "private prompt" not in str(exc.value.details)


def test_legacy_apple_request_reports_original_and_bounded_budgets(monkeypatch):
    from Backend.Core import apple_intelligence

    generate = Mock(return_value=({"ok": True}, {}))
    monkeypatch.setattr(apple_intelligence, "generate", generate)
    monkeypatch.setattr(p, "_ollama_output_budget", lambda _: 6000)
    client = p.HostedLLMClient(
        provider="apple_intelligence", model=apple_intelligence.MODEL, api_key=""
    )
    assert client._apple_intelligence("test") == {"ok": True}
    assert generate.call_args.kwargs["budget"] == 4096
    assert client.usage_records[-1]["requested_output_budget"] == 6000


@pytest.mark.parametrize("mode", ["batch", "individual", "overflow"])
def test_structured_apple_grammar_error_and_cleanup(monkeypatch, mode):
    from types import SimpleNamespace

    model = Mock(return_value="é" * 524289)
    model.type_adapter.has_chat_template = True
    core = SimpleNamespace(clear_cache=Mock())
    grammar = SimpleNamespace(
        grammar_from=Mock(),
        LLMatcher=SimpleNamespace(
            validate_grammar=lambda _: "" if mode == "overflow" else "bad grammar"
        ),
    )
    for name, module in {
        "mlx": SimpleNamespace(core=core),
        "mlx.core": core,
        "llguidance": grammar,
        "outlines": SimpleNamespace(from_mlxlm=Mock(return_value=model)),
        "outlines.types": SimpleNamespace(JsonSchema=Mock()),
        "outlines.backends.llguidance": SimpleNamespace(LLGuidanceBackend=Mock()),
    }.items():
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.setattr(p, "_mlx_json_prompt", lambda tokenizer, prompt: prompt)
    apple = p.HostedLLMClient(provider="apple", model="test", api_key="")
    apple._apple_model = apple._apple_tokenizer = object()
    schema = {
        "type": "object",
        "required": ["field"],
        "properties": {"field": {"type": "string"}},
    }
    if mode == "batch":
        with pytest.raises(p.BatchUnavailable, match="individual"):
            apple._mlx_batch_structured_responses(
                [("a", schema), ("b", schema)], threading.Event()
            )
    else:
        with pytest.raises(
            ValueError, match="1 MB" if mode == "overflow" else "bad grammar"
        ):
            apple._mlx_structured_response("a", schema)
    assert model.type_adapter.has_chat_template is False
    assert core.clear_cache.call_count == model.call_count == int(mode == "overflow")


def test_malformed_completion_metadata_is_not_copied_into_diagnostics(monkeypatch):
    client = p.OllamaClient("http://localhost:11434", "example")
    monkeypatch.setattr(p, "_admit_ollama_request", Mock())
    monkeypatch.setattr(
        client, "_ollama_thinking_policy", lambda _: {"requested": False}
    )
    client._ollama_context_limits[client.model] = 8192
    envelope = dict(
        done="private",
        done_reason=["private"],
        eval_count="private",
        prompt_eval_count="private",
        message={"content": "private", "thinking": "private"},
    )
    monkeypatch.setattr(client, "_send_ollama_chat", Mock(return_value=envelope))
    with pytest.raises(GenerationEvidenceError) as exc:
        client._ollama("private", output_budget=200)
    details = exc.value.details
    assert "private" not in json.dumps(details)
    assert "raw_response" not in details and len(details["raw_response_sha256"]) == 64
    assert (
        details["input_tokens"] is details["output_tokens"] is details["done"] is None
    )


@pytest.mark.parametrize("attempts", [1, 2, 3])
@pytest.mark.parametrize("failure", [ValueError, TimeoutError])
def test_retry_releases_previous_exception_before_next_request(
    monkeypatch, attempts, failure
):
    import gc
    import weakref

    class Response:
        pass

    references = []

    def fail(*args, **kwargs):
        gc.collect()
        assert all(ref() is None for ref in references)
        response = Response()
        references.append(weakref.ref(response))
        raise failure(f"attempt {len(references)}")

    if failure is ValueError:
        local = p.OllamaClient("http://localhost:11434", "fixture")
        monkeypatch.setattr(local, "_ollama", fail)
        with pytest.raises(ValueError, match=f"attempt {attempts}"):
            local.generate_json("prompt", retries=attempts)
    else:
        monkeypatch.setattr("urllib.request.urlopen", fail)
        monkeypatch.setattr("time.sleep", lambda delay: None)
        with pytest.raises(RuntimeError, match="timed out") as exc:
            p.urllib_request("https://example.invalid", b"", {}, attempts=attempts)
        assert isinstance(exc.value.__cause__, TimeoutError)
        assert str(exc.value.__cause__) == f"attempt {attempts}"
    assert len(references) == attempts
