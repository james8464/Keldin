"""Network selection retries must replay against their original paper contracts."""

import json
from hashlib import sha256
from unittest.mock import Mock

import pytest

from Backend.Core.france import pipeline
from tests import test_french_network_depth_authoring as depth
from tests import test_french_network_incident_authoring as incident
from tests import test_french_network_reasoning_authoring as reasoning

SEED = 270100


@pytest.fixture(
    params=[
        (15, depth._selection),
        (18, reasoning._selection),
        (23, incident._selection),
    ],
    ids=["depth", "reasoning", "incident"],
)
def network(request, tmp_path):
    version, selection = request.param
    prompt_version = f"fr-nsi-written-2027-v{version}"
    task = pipeline._blueprint(prompt_version, SEED)[2]
    handler = pipeline._network_selection(prompt_version)
    assert handler.contract
    contract = handler.contract(SEED)
    path = tmp_path / "network.json"

    def submit(client, **identity):
        return handler.author(
            client,
            task,
            contract,
            [],
            path,
            run_identity={**depth._identity(), **identity},
        )

    def replay(evidence):
        return handler.replay(
            task, contract, [], evidence, run_identity=depth._identity()
        )

    return path, submit, replay, selection()


def _client(*returns):
    client = Mock(last_transport_attempts=[])
    client.generate_json.side_effect = returns
    return client


@pytest.mark.parametrize(
    "identity",
    [{"provider": None}, {"model_digest": ""}, {"implementation_sha256": "   "}],
)
def test_network_checks_run_identity_before_authoring(network, identity):
    path, submit, _, _ = network
    client = _client()
    with pytest.raises(ValueError, match="Incomplete network"):
        submit(client, **identity)
    client.generate_json.assert_not_called()
    assert not path.exists()


@pytest.mark.parametrize(
    "damage",
    ["malformed", "order", "digest", "valid_response", "too_many", "candidate"],
)
def test_network_replay_does_not_trust_rewritten_failure_history(network, damage):
    _, submit, replay, selection = network
    raw, saved = submit(_client({}, selection))
    assert replay(saved) == raw
    first = saved["failed_attempts"][0]
    if damage == "malformed":
        saved["failed_attempts"] = None
    elif damage == "order":
        first["attempt"] = True
    elif damage == "digest":
        first["response"] = {"modified": True}
    elif damage == "valid_response":
        first.update(
            response=selection, response_sha256=saved["accepted"]["response_sha256"]
        )
    elif damage == "too_many":
        saved["failed_attempts"].extend(dict(first, attempt=n) for n in (2, 3))
    else:
        saved["accepted"]["candidate_sha256"] = "0" * 64
    with pytest.raises(
        ValueError,
        match=r"failure evidence|failed response hash|contains valid response|candidate hash",
    ):
        replay(saved)


@pytest.mark.parametrize("interrupted", [KeyboardInterrupt, InterruptedError])
def test_interrupted_selection_resumes_without_repeating_work(network, interrupted):
    path, submit, replay, selection = network
    client = _client({}, interrupted())
    with pytest.raises(interrupted):
        submit(client)
    state = json.loads(path.read_text())
    assert state["accepted"] is None
    assert [failure["attempt"] for failure in state["failed_attempts"]] == [1]
    retry = _client(selection)
    raw, evidence = submit(retry)
    retry.generate_json.assert_called_once()
    assert replay(evidence) == raw
    assert evidence["failed_attempts"] == state["failed_attempts"]
    offline = _client()
    assert submit(offline) == (raw, evidence)
    offline.generate_json.assert_not_called()


def test_network_retries_cannot_reset_exhausted_budget(network):
    path, submit, _, _ = network
    client = _client({}, {}, {})
    for _ in range(2):
        with pytest.raises(ValueError, match="after three attempts"):
            submit(client)
    assert client.generate_json.call_count == 3
    assert len(json.loads(path.read_text())["failed_attempts"]) == 3


def test_network_rejects_non_object_checkpoint_before_dispatch(network):
    path, submit, _, _ = network
    path.write_text("null")
    client = _client()
    with pytest.raises(ValueError, match="identity changed"):
        submit(client)
    client.generate_json.assert_not_called()
    assert path.read_text() == "null"


def test_empty_transport_error_still_produces_replayable_failure(network):
    _, submit, replay, selection = network
    raw, saved = submit(_client(ValueError(), selection))
    assert saved["failed_attempts"][0]["error"]
    assert replay(saved) == raw


def test_transport_records_bound_to_prompt_and_raw_response(network):
    _, submit, replay, selection = network
    client = _client()

    def respond(prompt):
        if client.generate_json.call_count == 1:
            client.last_transport_attempts = [
                {
                    "attempt": 1,
                    "prompt_sha256": sha256(prompt.encode()).hexdigest(),
                    "raw_response": "{",
                    "raw_response_sha256": sha256(b"{").hexdigest(),
                    "stop_reason": "length",
                    "error": "incomplete",
                }
            ]
            raise ValueError("incomplete")
        return selection

    client.generate_json.side_effect = respond
    raw, saved = submit(client)
    transport = saved["failed_attempts"][0]["transport_attempts"][0]
    assert transport["raw_response"] == "{"
    assert replay(saved) == raw
    transport["raw_response"] = "changed"
    with pytest.raises(ValueError, match=r"response hash|transport"):
        replay(saved)
