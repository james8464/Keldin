import io
import json
from concurrent.futures import ThreadPoolExecutor
from urllib.error import URLError

import pytest

from Backend.Core.generation_diagnostics import GenerationEvidenceError
from Backend.Core.ollama_thinking import structured_thinking_policy
from Backend.Core.providers import HostedLLMClient, urllib_request


@pytest.fixture(autouse=True)
def isolate_thinking_metadata(monkeypatch):
    monkeypatch.setattr(
        "Backend.Core.ollama_admission._memory_snapshot", lambda: (16 << 30, 1)
    )
    monkeypatch.setattr(
        "Backend.Core.ollama_admission._installed_model_state",
        lambda *args: (4 << 30, False),
    )
    monkeypatch.setattr(
        "Backend.Core.ollama_admission._headroom_snapshot", lambda physical: 12 << 30
    )


@pytest.mark.parametrize(
    "metadata, expected, status",
    [
        ({"values": [False, True], "default": True}, False, "disabled"),
        ({"values": ["low", "medium", "high"], "default": "medium"}, "low", "reduced"),
        (
            {"values": ["minimal", "deep"], "default": "deep"},
            "deep",
            "reduction_unavailable",
        ),
        ({"values": [True], "default": True}, True, "reduction_unavailable"),
    ],
)
def test_advertised_controls(metadata, expected, status):
    policy = structured_thinking_policy({"thinking": metadata})
    assert type(policy["requested"]) is type(expected)
    assert policy["requested"] == expected
    assert policy["status"] == status


@pytest.mark.parametrize("envelope", [{}, {"capabilities": ["thinking"]}, None])
def test_absent_metadata_is_explicitly_unknown(envelope):
    policy = structured_thinking_policy(envelope)
    assert policy["requested"] is False
    assert policy["status"] == "legacy_unknown"
    assert policy["metadata"] == ("unavailable" if envelope is None else "absent")


def test_local_generation_does_not_send_prompt_to_show_declared_cloud_model():
    paths = []

    def transport(url, data, headers, **settings):
        path = url.rsplit("/", 1)[-1]
        paths.append(path)
        if path == "show":
            return io.BytesIO(b'{"remote_model":"upstream"}')
        raise AssertionError("Cloud-routed model must not receive the paper prompt")

    client = HostedLLMClient(provider="ollama", model="fixture:latest", api_key="")
    with pytest.raises(RuntimeError, match="Ollama cloud"):
        client._ollama("synthetic paper question", request_function=transport)
    assert paths == ["show"]


@pytest.mark.parametrize(
    "metadata",
    [
        None,
        {},
        {"values": [], "default": False},
        {"values": [0, True], "default": True},
        {"values": [False], "default": 0},
        {"values": [False, False], "default": False},
        {"values": ["low"], "default": "high"},
        {"values": [""], "default": ""},
        {"values": [False, {}], "default": False},
        {"values": [f"level{i}" for i in range(17)], "default": "level0"},
        {"values": ["x" * 65], "default": "x" * 65},
        {"values": [" low "], "default": " low "},
        {"values": ["low", "low"], "default": "low"},
    ],
)
def test_malformed_present_metadata_is_refused(metadata):
    with pytest.raises(ValueError, match="thinking metadata"):
        structured_thinking_policy({"thinking": metadata})


def test_metadata_once_and_reasoning_not_retained():
    calls = []

    def send(url, data, headers, **settings):
        calls.append((url, json.loads(data), settings))
        if url.endswith("/show"):
            return io.BytesIO(
                json.dumps(
                    {"thinking": {"values": [False, True], "default": True}}
                ).encode()
            )
        return io.BytesIO(
            json.dumps(
                {
                    "done": True,
                    "done_reason": "length",
                    "eval_count": 8192,
                    "message": {"content": "", "thinking": "private reasoning"},
                }
            ).encode()
        )

    client = HostedLLMClient(provider="ollama", model="owned", api_key="")
    for _ in range(2):
        with pytest.raises(ValueError) as caught:
            client._ollama("owned", request_function=send)
        assert isinstance(caught.value, GenerationEvidenceError)
        evidence = caught.value.details
        assert evidence["thinking_policy"]["requested"] is False
        assert evidence["thinking_present"] is True
        assert evidence["thinking_characters"] == 17
        assert "private reasoning" not in json.dumps(evidence)
    assert [url.rsplit("/", 1)[-1] for url, _, _ in calls] == ["show", "chat", "chat"]
    assert calls[0][2]["attempts"] == 1
    assert calls[0][2]["timeout_seconds"] <= 5
    assert calls[1][1]["think"] is False


def test_malformed_metadata_never_reaches_inference_or_repair(monkeypatch):
    calls = []

    def send(url, data, headers, **settings):
        calls.append(url)
        assert url.endswith("/show")
        return io.BytesIO(b'{"thinking":{"values":[0],"default":0}}')

    monkeypatch.setattr("Backend.Core.providers.urllib_request", send)
    client = HostedLLMClient(provider="ollama", model="owned", api_key="")
    for _ in range(2):
        with pytest.raises(ValueError, match="thinking metadata"):
            client.generate_json("owned", retries=3)
    assert len(calls) == 1


@pytest.mark.parametrize(
    "failure",
    [
        RuntimeError("private server detail"),
        OSError("offline"),
        URLError(OSError("offline")),
        RuntimeError("InterruptedError mentioned in server text"),
    ],
)
def test_unavailable_metadata_cached_without_leaking_transport_error(failure):
    calls = []

    def send(url, data, headers, **settings):
        calls.append(url)
        if url.endswith("/show"):
            raise failure
        payload = json.loads(data)
        assert payload["think"] is False
        return io.BytesIO(b'{"done":true,"message":{"content":"{}"}}')

    client = HostedLLMClient(provider="ollama", model="owned", api_key="")
    assert client._ollama("owned", request_function=send) == {}
    assert client._ollama("owned", request_function=send) == {}
    assert len(calls) == 3
    policy = client._ollama_policies["owned"]
    assert isinstance(policy, dict)
    assert policy["metadata"] == "unavailable"


@pytest.mark.parametrize("phase", ["open", "read"])
@pytest.mark.parametrize("wrapper", ["direct", "url", "runtime"])
def test_cancelled_metadata_never_starts_inference_caches_or_repairs(
    monkeypatch, phase, wrapper
):
    calls = []
    interruption = InterruptedError("owned cancellation")

    def cancelled():
        if wrapper == "direct":
            raise interruption
        transport = URLError(interruption)
        if wrapper == "url":
            raise transport
        raise RuntimeError("provider unavailable") from transport

    class Response(io.BytesIO):
        def read(self, *args):
            cancelled()

    def send(url, data, headers, **settings):
        calls.append(url)
        if url.endswith("/show"):
            if phase == "open":
                cancelled()
            return Response()
        return io.BytesIO(b'{"done":true,"message":{"content":"{}"}}')

    monkeypatch.setattr("Backend.Core.providers.urllib_request", send)
    client = HostedLLMClient(provider="ollama", model="owned", api_key="")
    with pytest.raises(InterruptedError) as failure:
        client.generate_json("owned", retries=3)
    assert failure.value is interruption
    assert [url.rsplit("/", 1)[-1] for url in calls] == ["show"]
    assert client._ollama_policies == {}


def test_real_transport_preserves_wrapped_metadata_cancellation(monkeypatch):
    from Backend.Core.france import network

    calls = []
    interruption = InterruptedError("owned cancellation")

    def open_request(request, *, timeout):
        calls.append(request.full_url)
        raise URLError(interruption)

    monkeypatch.setattr(network, "open_ollama_request", open_request)
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda *args, **kwargs: pytest.fail(
            "cancelled metadata reached chat transport"
        ),
    )
    client = HostedLLMClient(provider="ollama", model="owned", api_key="")
    with pytest.raises(InterruptedError) as failure:
        client.generate_json("owned", retries=3)
    assert failure.value is interruption
    assert len(calls) == 1 and calls[0].endswith("/show")
    assert client._ollama_policies == {}


def test_cyclic_metadata_failure_remains_bounded_and_unavailable():
    failure = RuntimeError("offline")
    failure.__cause__ = failure
    calls = []

    def send(url, data, headers, **settings):
        calls.append(url)
        if url.endswith("/show"):
            raise failure
        return io.BytesIO(b'{"done":true,"message":{"content":"{}"}}')

    client = HostedLLMClient(provider="ollama", model="owned", api_key="")
    assert client._ollama("owned", request_function=send) == {}
    assert len(calls) == 2
    policy = client._ollama_policies["owned"]
    assert isinstance(policy, dict)
    assert policy["metadata"] == "unavailable"


@pytest.mark.parametrize("direct", [False, True])
def test_shared_transport_never_retries_wrapped_cancellation(monkeypatch, direct):
    calls, progress = [], []
    sleeps: list[float] = []
    interruption = InterruptedError("owned cancellation")

    def open_request(*args, **kwargs):
        calls.append(1)
        raise URLError(interruption)

    target = (
        "Backend.Core.france.network.open_ollama_request"
        if direct
        else "urllib.request.urlopen"
    )
    monkeypatch.setattr(target, open_request)
    monkeypatch.setattr(
        "Backend.Core.providers.emit_progress", lambda *a, **k: progress.append(1)
    )
    monkeypatch.setattr("Backend.Core.providers.time.sleep", sleeps.append)
    with pytest.raises(InterruptedError) as failure:
        urllib_request(
            "http://localhost:11434/api/chat",
            b"{}",
            {},
            attempts=3,
            direct_ollama=direct,
        )
    assert failure.value is interruption
    assert calls == [1]
    assert progress == sleeps == []


@pytest.mark.parametrize("direct", [False, True])
def test_shared_transport_keeps_ordinary_network_retries(monkeypatch, direct):
    calls, progress = [], []
    sleeps: list[float] = []

    def open_request(*args, **kwargs):
        calls.append(1)
        if len(calls) < 3:
            raise URLError(OSError("offline"))
        return io.BytesIO(b"{}")

    target = (
        "Backend.Core.france.network.open_ollama_request"
        if direct
        else "urllib.request.urlopen"
    )
    monkeypatch.setattr(target, open_request)
    monkeypatch.setattr(
        "Backend.Core.providers.emit_progress", lambda *a, **k: progress.append(1)
    )
    monkeypatch.setattr("Backend.Core.providers.time.sleep", sleeps.append)
    with urllib_request(
        "http://localhost:11434/api/chat", b"{}", {}, attempts=3, direct_ollama=direct
    ) as response:
        assert response.read() == b"{}"
    assert len(calls) == 3 and len(progress) == 2
    assert sleeps == [1.0, 2.0]


@pytest.mark.parametrize("french", [False, True])
@pytest.mark.parametrize(
    "values, default, expected",
    [
        ([False, True], True, False),
        (["low", "medium", "high"], "medium", "low"),
    ],
)
def test_policy_changes_only_control_not_schema_or_token_limits(
    french, values, default, expected
):
    sent = []
    schema = {"type": "object", "properties": {"owned": {"type": "boolean"}}}

    def send(url, data, headers, **settings):
        payload = json.loads(data)
        if url.endswith("/show"):
            return io.BytesIO(
                json.dumps(
                    {"thinking": {"values": values, "default": default}}
                ).encode()
            )
        sent.append(payload)
        return io.BytesIO(
            b'{"done":true,"done_reason":"stop","prompt_eval_count":100,"eval_count":20,"message":{"content":"{}"}}'
        )

    client = HostedLLMClient(provider="ollama", model="owned", api_key="")
    assert (
        client._ollama(
            "unchanged prompt",
            schema=schema,
            output_budget=8192,
            seed=123,
            french_nsi=french,
            request_function=send,
        )
        == {}
    )
    assert len(sent) == 1
    assert type(sent[0]["think"]) is type(expected)
    assert sent[0]["think"] == expected
    assert sent[0]["format"] == schema
    assert sent[0]["messages"] == [{"role": "user", "content": "unchanged prompt"}]
    assert sent[0]["options"]["num_predict"] == 8192
    assert sent[0]["options"]["num_ctx"] == 16384
    assert sent[0]["options"]["seed"] == 123
    if french:
        assert sent[0]["truncate"] is sent[0]["shift"] is False


@pytest.mark.parametrize(
    "input_tokens, output_tokens, budget, success",
    [
        (7000, 12, 1192, True),
        (7001, 12, 1192, False),
        (None, 12, 1192, False),
        (7000, 0, 1192, False),
    ],
)
@pytest.mark.parametrize("french_nsi", [False, True])
def test_smaller_local_context_controls_admission_and_wire_budget(
    monkeypatch, input_tokens, output_tokens, budget, success, french_nsi
):
    admissions = []
    chats = []
    prompt = "Solve using both fully supplied tables."
    monkeypatch.setattr(
        "Backend.Core.providers.require_local_ollama_capacity",
        lambda *request, workers: admissions.append(request),
    )

    def send(url, data, headers, **settings):
        if url.endswith("/show"):
            return io.BytesIO(
                json.dumps({"parameters": "num_ctx 8192\nnum_predict 1000"}).encode()
            )
        chats.append(json.loads(data))
        return io.BytesIO(
            json.dumps(
                {
                    "done": True,
                    "done_reason": "stop",
                    "prompt_eval_count": input_tokens,
                    "eval_count": output_tokens,
                    "message": {"content": "{}"},
                }
            ).encode()
        )

    client = HostedLLMClient(provider="ollama", model="owned", api_key="")

    def generate():
        return client._ollama(
            prompt, output_budget=budget, request_function=send, french_nsi=french_nsi
        )

    if success:
        assert generate() == {}
    else:
        with pytest.raises(ValueError, match="context"):
            generate()
    assert admissions == [("http://localhost:11434", "owned", 8192)]
    assert len(chats) == 1
    transmitted = chats[0]
    assert transmitted["messages"] == [{"role": "user", "content": prompt}]
    assert transmitted["options"]["num_ctx"] == 8192
    assert transmitted["options"]["num_predict"] == budget
    assert transmitted["truncate"] is transmitted["shift"] is False


@pytest.mark.parametrize("french_nsi", [False, True])
def test_reduced_context_cannot_spend_whole_window_on_output(monkeypatch, french_nsi):
    monkeypatch.setattr(
        "Backend.Core.providers.require_local_ollama_capacity",
        lambda *args, **kwargs: None,
    )

    def send(url, data, headers, **settings):
        assert url.endswith("/show"), "an impossible budget must not start inference"
        return io.BytesIO(b'{"parameters":"num_ctx 8192"}')

    client = HostedLLMClient(provider="ollama", model="owned", api_key="")
    with pytest.raises(ValueError, match="context"):
        client._ollama(
            "Full owned input.",
            output_budget=8192,
            request_function=send,
            french_nsi=french_nsi,
        )


def test_duplicate_metadata_cannot_hide_a_cloud_route():
    def send(url, *_args, **_kwargs):
        assert url.endswith("/show"), "ambiguous model metadata must stop inference"
        return io.BytesIO(
            b'{"remote_model":"upstream","parameters":"num_ctx 16384",'
            b'"parameters":"num_ctx 8192"}'
        )

    client = HostedLLMClient(provider="ollama", model="owned", api_key="")
    with pytest.raises(RuntimeError, match="invalid JSON response envelope"):
        client._ollama("Full prompt.", output_budget=200, request_function=send)


def test_duplicate_reduced_context_telemetry_cannot_prove_complete_reply():
    def send(url, *_args, **_kwargs):
        if url.endswith("/show"):
            return io.BytesIO(b'{"parameters":"num_ctx 8192"}')
        return io.BytesIO(
            b'{"done":true,"done_reason":"stop","prompt_eval_count":100,'
            b'"eval_count":0,"eval_count":10,"message":{"content":"{}"}}'
        )

    client = HostedLLMClient(provider="ollama", model="owned", api_key="")
    with pytest.raises(RuntimeError, match="invalid JSON response envelope"):
        client._ollama("Full prompt.", output_budget=200, request_function=send)


def test_parallel_lookup_is_once_per_model_and_returns_copies():
    calls = []

    def send(url, data, headers, **settings):
        calls.append(json.loads(data)["model"])
        return io.BytesIO(b'{"thinking":{"values":[false,true],"default":true}}')

    client = HostedLLMClient(provider="ollama", model="owned", api_key="")
    with ThreadPoolExecutor(max_workers=8) as pool:
        policies = list(
            pool.map(lambda _: client._ollama_thinking_policy(send), range(16))
        )
    assert calls == ["owned"]
    policies[0]["values"].append("mutated")
    assert client._ollama_thinking_policy(send)["values"] == [False, True]
    client.model = "second-owned"
    assert client._ollama_thinking_policy(send)["requested"] is False
    assert calls == ["owned", "second-owned"]


def test_historical_french_adapter_bounds_lookup_preserves_inference_timeout(
    monkeypatch,
):
    from Backend.Core.france import network

    seen = []

    def open_request(request, *, timeout):
        seen.append((request.full_url, timeout))
        if request.full_url.endswith("/show"):
            return io.BytesIO(b'{"thinking":{"values":[false,true],"default":true}}')
        return io.BytesIO(b'{"done":true,"message":{"content":"{}"}}')

    monkeypatch.setattr(network, "open_ollama_request", open_request)
    client = HostedLLMClient(provider="ollama", model="owned", api_key="")
    assert client._ollama("owned", request_function=network.ollama_request) == {}
    assert [timeout for _, timeout in seen] == [5, 900]


@pytest.mark.parametrize("timeout", [0, -1, 901, True, 5.0, "5", None])
def test_historical_adapter_rejects_invalid_timeout_before_transport(
    monkeypatch, timeout
):
    from Backend.Core.france import network

    monkeypatch.setattr(
        network,
        "open_ollama_request",
        lambda *args, **kwargs: pytest.fail("invalid timeout reached transport"),
    )
    with pytest.raises(ValueError, match="timeout"):
        network.ollama_request(
            "http://localhost:11434/api/show",
            b"{}",
            {},
            attempts=1,
            timeout_seconds=timeout,
        )


def test_standard_context_uses_direct_transport_and_refuses_duplicate_fields(
    monkeypatch,
):
    from Backend.Core.france import network

    routes = []

    def direct(request, *, timeout):
        routes.append(request.full_url.rsplit("/", 1)[-1])
        if routes[-1] == "show":
            return io.BytesIO(b"{}")
        return io.BytesIO(b'{"done":false,"done":true,"message":{"content":"{}"}}')

    monkeypatch.setattr(network, "open_ollama_request", direct)
    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda *_a, **_kw: pytest.fail("unexpected proxy transport"),
    )
    client = HostedLLMClient(provider="ollama", model="owned", api_key="")
    with pytest.raises(RuntimeError, match="invalid JSON response envelope"):
        client._ollama("Local fixture")
    assert routes == ["show", "chat"]
