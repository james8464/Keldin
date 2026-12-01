import io
import json

import pytest

from Backend.Core.generation_requests import GenerationRequest
from Backend.Core.providers import HostedLLMClient


@pytest.mark.parametrize(
    "provider,key", [("openai", "max_output_tokens"), ("anthropic", "max_tokens")]
)
def test_typed_hosted_requests_honor_budgets_without_new_schema_modes(
    monkeypatch, provider, key
):
    payloads = []

    def transport(url, data, headers, **kwargs):
        assert kwargs == {"fixed_host": f"api.{provider}.com", "secrets": ("private",)}
        payloads.append(json.loads(data))
        reply = (
            {"status": "completed", "output_text": '{"answer":"ready"}'}
            if provider == "openai"
            else {
                "stop_reason": "end_turn",
                "content": [{"type": "text", "text": '{"answer":"ready"}'}],
            }
        )
        return io.BytesIO(json.dumps(reply).encode())

    monkeypatch.setattr("Backend.Core.providers.urllib_request", transport)
    client = HostedLLMClient(provider=provider, model="fixture", api_key="private")
    for budget in [14000, 6000]:
        request = GenerationRequest(
            "Solve this.", "solver", {"type": "object"}, output_budget=budget
        )
        assert client.generate_request(request) == {"answer": "ready"}
    assert [payload[key] for payload in payloads] == [14000, 6000]
    if provider == "openai":
        assert all(
            payload["text"] == {"format": {"type": "json_object"}}
            for payload in payloads
        )
        assert all(payload["store"] is False for payload in payloads)
    else:
        assert all(
            "output_config" not in payload and "response_format" not in payload
            for payload in payloads
        )


@pytest.mark.parametrize("provider", ["openai", "anthropic"])
@pytest.mark.parametrize(
    "reported,status",
    [
        ("public-test-snapshot", "matched"),
        (None, "missing"),
        ({"id": "not-a-model-id"}, "missing"),
        ("token-fixture-key", "mismatched"),
        ("unrelated-private-label", "mismatched"),
    ],
)
def test_hosted_answer_only_records_match_without_provider_text(
    monkeypatch, capsys, provider, reported, status
):
    reply = (
        {"status": "completed", "output_text": '{"answer":"ready"}'}
        if provider == "openai"
        else {
            "stop_reason": "end_turn",
            "content": [{"type": "text", "text": '{"answer":"ready"}'}],
        }
    )
    if reported is not None:
        reply["model"] = reported
    monkeypatch.setattr(
        "Backend.Core.providers.urllib_request",
        lambda *args, **kwargs: io.BytesIO(json.dumps(reply).encode()),
    )
    client = HostedLLMClient(
        provider=provider, model="public-test-snapshot", api_key="fixture-key"
    )

    monkeypatch.delenv("KELDIN_MATRIX_HOSTED_MODEL_EVIDENCE", raising=False)
    assert client.generate_json("Private prompt.") == {"answer": "ready"}
    assert capsys.readouterr().out == ""

    monkeypatch.setenv("KELDIN_MATRIX_HOSTED_MODEL_EVIDENCE", "1")
    assert client.generate_json("Private prompt.") == {"answer": "ready"}

    output = capsys.readouterr().out
    assert "fixture-key" not in output
    assert "Private prompt." not in output
    if isinstance(reported, str):
        assert reported not in output
    events = [json.loads(line) for line in output.splitlines()]
    evidence = [
        event["model_identity"]
        for event in events
        if event.get("stage") == "provider_model_identity"
    ]
    assert evidence == [{"provider": provider, "status": status}]


@pytest.mark.parametrize(
    "provider,budget",
    [
        ("openai", 15),
        ("openai", True),
        ("openai", 16385),
        ("anthropic", 0),
        ("anthropic", True),
        ("anthropic", 16385),
    ],
)
def test_invalid_hosted_budget_refuses_before_network(monkeypatch, provider, budget):
    monkeypatch.setattr(
        "Backend.Core.providers.urllib_request",
        lambda *args, **kwargs: pytest.fail("made request"),
    )
    client = HostedLLMClient(provider=provider, model="fixture", api_key="private")
    with pytest.raises(ValueError, match="budget"):
        getattr(client, "_" + provider)("prompt", output_budget=budget)
