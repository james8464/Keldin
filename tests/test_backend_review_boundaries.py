"""Exercise malformed provider envelopes, review contracts and benchmark events."""

import io
import json
import urllib.error
import urllib.request

import pytest

from Backend.Core import model_review, providers
from Backend.Core.generation_requests import OutputContract


@pytest.mark.parametrize("text", [None, False, {}, [{}], 42])
def test_provider_rejects_non_text_before_json_parsing(text):
    with pytest.raises(ValueError, match="provider text"):
        providers._openai_output_text({"output_text": text})
    for kind in ("text", "output_text"):
        with pytest.raises(ValueError, match="provider text"):
            providers._provider_text_blocks([{"type": kind, "text": text}], kind)


@pytest.mark.parametrize("blocks", [None, {}, [None], [], [{"type": "refusal"}]])
def test_missing_text_blocks_are_invalid(blocks):
    with pytest.raises(ValueError):
        providers._provider_text_blocks(blocks, "text")


def test_only_one_assistant_message_can_supply_output():
    answer = {
        "type": "message",
        "role": "assistant",
        "content": [
            {"type": "output_text", "text": '{"answer":'},
            {"type": "output_text", "text": "2}"},
        ],
    }
    assert (
        providers._openai_output_text({"output": [{"type": "reasoning"}, answer]})
        == '{"answer":2}'
    )
    for invalid in (
        None,
        {},
        [None],
        [],
        [answer, answer],
        [dict(answer, role="user")],
    ):
        with pytest.raises(ValueError):
            providers._openai_output_text({"output": invalid})


def test_duplicate_key_does_not_leak_provider_content():
    with pytest.raises(ValueError, match="duplicate JSON field") as caught:
        providers.parse_json_object('{"private draft":1,"private draft":2}')
    assert "private draft" not in str(caught.value)


def test_mlx_rejects_external_schema_before_loading_model():
    client = providers.HostedLLMClient(provider="apple", model="test", api_key="")
    with pytest.raises(ValueError, match="remain local"):
        client._apple(
            "test",
            schema={"properties": {"field": {"$ref": "https://example.invalid/input"}}},
        )


def test_http_error_response_is_closed(monkeypatch):
    body = io.BytesIO(b"unavailable")

    def fail(*args, **kwargs):
        raise urllib.error.HTTPError(
            "https://example.invalid", 400, "error", None, body
        )

    monkeypatch.setattr(urllib.request, "urlopen", fail)
    with pytest.raises(RuntimeError, match="HTTP 400"):
        providers.urllib_request("https://example.invalid", b"{}", {}, attempts=1)
    assert body.closed


@pytest.mark.parametrize("locked,expected", [(True, 768), (False, 3072)])
def test_heterogeneous_question_budgets_respect_lock(locked, expected):
    ids = ("0/0/0", "0/0/1")
    contract = OutputContract(
        "authoring",
        identifiers=ids,
        mark_schemes_locked=locked,
        authoring_shapes=(
            (ids[0], "multiple_choice"),
            (ids[1], "constructed_response"),
        ),
    )
    schema = providers._ollama_json_schema("", contract=contract)
    assert providers._ollama_output_budget(schema) == expected


@pytest.mark.parametrize("prefix", ["A developed route", "A developed counter-route"])
def test_strategy_review_requires_opposing_routes(prefix):
    result = model_review.review_business_strategy(
        None, marking=[prefix + " A", prefix + " B"], expected_outcome="market_share"
    )
    assert not result.approved


def test_stem_only_review_rejects_boolean_for_numeric_credit():
    with pytest.raises(ValueError, match="other than the stem"):
        model_review.independent_review(
            None,
            item_id="item",
            subject="test",
            blueprint={"stem": "old", "credit": [1]},
            candidate={"stem": "new", "credit": [True]},
            specification={},
            candidate_stem_only=True,
        )


@pytest.mark.parametrize("value", [True, -1, 0, float("nan"), float("inf"), "2.4"])
def test_edexcel_workload_rejects_invalid_minutes(monkeypatch, value):
    monkeypatch.setattr(
        model_review, "solve_economics_contract", lambda _: {"steps": ["calculate"]}
    )
    with pytest.raises(ValueError, match="minutes"):
        model_review._edexcel_workload({"marks": 2, "expected_minutes": value})


def test_chart_evidence_cannot_be_shadowed_by_another_record():
    chart = {"title": "Visible"}
    record = {"id": "a:chart", "text": json.dumps(chart)}
    assert model_review._chart_evidence_matches([record], chart)
    assert not model_review._chart_evidence_matches(
        [record, dict(record, text="{}")], chart
    )
    assert not model_review._chart_evidence_matches([record, record], chart)
