"""All archived NSI selection routes enforce the same three-attempt budget."""

import json
from hashlib import sha256
from unittest.mock import Mock

import pytest

from Backend.Core.france import pipeline
from Backend.Core.france.selection_evidence import (
    SelectionSession,
    french_retry_prompt,
    save_selection,
)
from tests.test_nsi_pipeline import ControlledTwoOutageFrenchClient

SEED = 270100
# First version of each selector and the later versions that change its renderer.
ROUTES = [
    (14, 3),
    (16, 2),
    (17, 1),
    (19, 2),
    (20, 1),
    (21, 2),
    (22, 1),
    (24, 2),
    (25, 1),
    (28, 2),
    (29, 1),
    (30, 1),
    (31, 1),
]


@pytest.fixture(params=ROUTES, ids=[f"v{version}-e{part}" for version, part in ROUTES])
def route(request, tmp_path):
    version, part = request.param
    prompt_version = f"fr-nsi-written-2027-v{version}"
    task = pipeline._blueprint(prompt_version, SEED)[part - 1]
    handler = pipeline._selection_for(prompt_version, str(part))
    assert handler and handler.contract
    contract = handler.contract(SEED)
    identity = dict(
        provider="ollama",
        model_digest="a" * 64,
        implementation_sha256="b" * 64,
        prompt_version=prompt_version,
    )
    path = tmp_path / "checkpoint.json"

    def submit(client, **changes):
        return handler.author(
            client, task, contract, [], path, run_identity={**identity, **changes}
        )

    def replay(state):
        return handler.replay(task, contract, [], state, run_identity=identity)

    return path, submit, replay


class Client(ControlledTwoOutageFrenchClient):
    """Dispatch specific failures, otherwise return a valid catalogue selection."""

    def __init__(self, *failures):
        super().__init__()
        self.failures = iter(failures)
        self.calls = 0
        self.last_transport_attempts = []

    def generate_json(self, prompt):
        self.calls += 1
        self.last_transport_attempts = []
        failure = next(self.failures, None)
        if isinstance(failure, BaseException):
            raise failure
        if failure == "transport":
            for i in range(2):
                incomplete = '{"scene_id":'
                current = french_retry_prompt(prompt, i)
                self.last_transport_attempts.append(
                    dict(
                        attempt=i + 1,
                        raw_response=incomplete,
                        raw_response_sha256=sha256(incomplete.encode()).hexdigest(),
                        prompt_sha256=sha256(current.encode()).hexdigest(),
                        stop_reason="length",
                        error="truncated",
                    )
                )
            raise ValueError("truncated")
        if failure == "selection":
            return {"scene_id": "unlisted"}
        return super().generate_json(prompt)


def test_identity_checked_before_dispatch_or_filesystem_changes(route):
    path, submit, _ = route
    client = Client()
    with pytest.raises(ValueError, match="Incomplete"):
        submit(client, provider="  ")
    assert not path.exists()
    assert client.calls == 0


def test_interrupted_selection_keeps_remaining_budget(route):
    path, submit, replay = route
    client = Client("selection", "transport", InterruptedError())
    with pytest.raises(InterruptedError):
        submit(client)
    incomplete = json.loads(path.read_text())
    assert incomplete["accepted"] is None
    assert [f["attempt"] for f in incomplete["failed_attempts"]] == [1, 2]
    retry = Client()
    raw, saved = submit(retry)
    assert retry.calls == 1
    assert saved["failed_attempts"] == incomplete["failed_attempts"]
    assert len(saved["failed_attempts"][1]["transport_attempts"]) == 2
    assert saved == json.loads(path.read_text())
    assert raw == replay(saved)
    offline = Mock()
    assert submit(offline) == (raw, saved)
    offline.generate_json.assert_not_called()


def test_empty_error_has_a_replayable_diagnostic(route):
    _, submit, replay = route
    raw, saved = submit(Client(ValueError()))
    assert saved["failed_attempts"][0]["error"] == "ValueError"
    assert replay(saved) == raw


def test_failed_attempts_are_not_reset_on_a_new_process(route):
    path, submit, _ = route
    client = Client("selection", "selection", "selection")
    with pytest.raises(ValueError, match="after three attempts"):
        submit(client)
    assert client.calls == 3
    before = path.read_bytes()
    fresh = Client()
    with pytest.raises(ValueError, match="after three attempts"):
        submit(fresh)
    assert path.read_bytes() == before
    assert fresh.calls == 0


@pytest.mark.parametrize(
    "damage,reason",
    [
        ("candidate", "candidate hash"),
        ("valid_failure", "contains valid response"),
        ("limit", "failure evidence"),
        ("raw", "failed response"),
        ("retry_prompt", "failed response"),
        ("attempt", "failed response"),
        ("accepted", "accepted response"),
        ("extra", "identity"),
    ],
)
def test_replay_and_resume_refuse_forged_history(route, damage, reason):
    path, submit, replay = route
    _, saved = submit(Client("selection", "transport"))
    first, second = saved["failed_attempts"]
    accepted = saved["accepted"]
    if damage == "candidate":
        accepted["candidate_sha256"] = "0" * 64
    elif damage == "valid_failure":
        first.update(
            response=accepted["response"], response_sha256=accepted["response_sha256"]
        )
    elif damage == "limit":
        saved["failed_attempts"].append(dict(first, attempt=3))
    elif damage == "raw":
        second["transport_attempts"][1]["raw_response"] = "modified"
    elif damage == "retry_prompt":
        second["transport_attempts"][1]["prompt_sha256"] = second["transport_attempts"][
            0
        ]["prompt_sha256"]
    elif damage == "attempt":
        first["attempt"] = True
    elif damage == "accepted":
        accepted["response_sha256"] = "0" * 64
    elif damage == "extra":
        saved["unverified"] = True
    with pytest.raises(ValueError, match=reason):
        replay(saved)
    if damage in {"raw", "valid_failure", "retry_prompt", "attempt"}:
        saved["accepted"] = None
    path.write_text(json.dumps(saved))
    before = path.read_bytes()
    client = Client()
    with pytest.raises(ValueError, match=reason):
        submit(client)
    assert client.calls == 0
    assert path.read_bytes() == before


def test_non_object_checkpoint_is_refused_before_generation(route):
    path, submit, _ = route
    path.write_text("null")
    client = Client()
    with pytest.raises(ValueError, match="identity"):
        submit(client)
    assert client.calls == 0
    assert path.read_text() == "null"


@pytest.mark.parametrize("value", [True, 1.0])
def test_selection_identity_preserves_nested_number_types(tmp_path, value):
    path = tmp_path / "selection.json"
    session = SelectionSession("Test", {"task": {"version": 1}}, "Select", dict)
    client = Mock()
    client.generate_json.return_value = {"scene": "valid"}
    _, saved = session.author(client, path)
    saved["task"]["version"] = value
    save_selection(path, saved)
    with pytest.raises(ValueError, match="identity mismatch"):
        session.replay(saved)
    with pytest.raises(ValueError, match="identity changed"):
        session.author(client, path)
    client.generate_json.assert_called_once()


@pytest.mark.parametrize(
    ("entry", "reason"),
    [
        ('"accepted":{}', "Duplicate"),
        ('"unexpected":NaN', "Non-finite"),
        ('"unexpected":1e1000', "Non-finite"),
    ],
)
def test_resume_refuses_ambiguous_json_before_dispatch(tmp_path, entry, reason):
    path = tmp_path / "selection.json"
    text = "{" + entry + ',"accepted":null,"failed_attempts":[]}'
    path.write_text(text)
    client = Mock()
    with pytest.raises(ValueError, match=reason):
        SelectionSession("Test", {}, "Select", dict).author(client, path)
    client.generate_json.assert_not_called()
    assert path.read_text() == text


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_nonfinite_values_cannot_replace_previous_selection(tmp_path, value):
    path = tmp_path / "selection.json"
    save_selection(path, {"version": 1})
    with pytest.raises(ValueError):
        save_selection(path, {"version": value})
    assert json.loads(path.read_text()) == {"version": 1}
    assert list(tmp_path.iterdir()) == [path]
