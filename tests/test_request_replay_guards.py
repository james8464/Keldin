"""Owned request shapes and strict checkpoint replay across providers."""

import json
from argparse import Namespace

import pytest

from Backend.Core import offline
from Backend.Core.assessment_checkpoints import (
    AssessmentCheckpointStore,
    CheckpointCorrupt,
    identity_for_blueprint,
)
from Backend.Core.generation_requests import (
    GenerationRequest,
    OutputContract,
    make_request,
)
from tests.test_assessment_checkpoints import identity


@pytest.mark.parametrize(
    "operation,field", [("authoring", "questions"), ("batch_review", "reviews")]
)
@pytest.mark.parametrize(
    "fault",
    [
        "optional_array",
        "wrong_type",
        "optional_id",
        "wrong_id",
        "empty",
        "scalar",
        "multiple",
        "optional_variant",
    ],
)
def test_batches_require_identified_objects(operation, field, fault):
    ids = ("0/0/0",)
    schema = make_request("prompt", OutputContract(operation, identifiers=ids)).schema
    array = schema["properties"][field]
    item = array["items"]
    if fault == "optional_array":
        schema["required"] = field
    elif fault == "wrong_type":
        array["type"] = "object"
    elif fault == "optional_id":
        item["required"].remove("id")
    elif fault == "wrong_id":
        item["properties"]["id"]["type"] = "integer"
    elif fault == "empty":
        array["items"] = {"anyOf": []}
    elif fault == "scalar":
        array["items"] = {"anyOf": [True]}
    else:
        array["items"] = {"anyOf": [item]}
        if fault == "multiple":
            item["properties"]["id"]["enum"].append("1/1/1")
        else:
            item["required"] = []
    with pytest.raises(ValueError, match="batch schema"):
        GenerationRequest("prompt", operation, schema, expected_ids=ids)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"authoring_shapes": []},
        {"authoring_shapes": (("0/0/0", "unknown"),)},
        {"authoring_shapes": (("1/0/0", "multiple_choice"),)},
        {"scenario_only": 1},
        {"immutable_marking": True},
        {"credit_allocations": []},
        {"credit_allocations": (("x", 0, 1),)},
    ],
)
def test_invalid_authoring_metadata(kwargs):
    with pytest.raises(ValueError):
        OutputContract("authoring", identifiers=("0/0/0",), **kwargs)


@pytest.mark.parametrize(
    "args", [("", "review", {}), ("prompt", "solver", {"type": "array"})]
)
def test_incomplete_request(args):
    with pytest.raises(ValueError):
        GenerationRequest(*args)


def test_overlarge_temperature_is_a_validation_error():
    with pytest.raises(ValueError, match="temperature"):
        GenerationRequest("prompt", "review", {"type": "object"}, temperature=10**500)


@pytest.mark.parametrize(
    "blueprint,exception",
    [(42, TypeError), ({"paper_id": 42}, ValueError), ({"id": " "}, ValueError)],
)
def test_blueprint_requires_text_identifier(blueprint, exception):
    with pytest.raises(exception):
        identity_for_blueprint(
            blueprint, provider="local", model="test", prompt_version="v1"
        )


def test_bad_save_does_not_destroy_saved_data(tmp_path):
    path = tmp_path / "state.json"
    store = AssessmentCheckpointStore(path, identity())
    store.save_payload("question", {"note": "unfinished"})
    saved = path.read_bytes()
    with pytest.raises(ValueError):
        store.save_payload("question", {"value": float("nan")})
    assert path.read_bytes() == saved
    with pytest.raises(CheckpointCorrupt, match="question schema"):
        store.load_item("question")
    assert store.load_payload("question") == {"note": "unfinished"}


@pytest.mark.parametrize(
    "replacement", ['"seed": 0, "seed": 123', '"seed": NaN', '"seed": 1e999']
)
def test_checkpoint_rejects_ambiguous_json(tmp_path, replacement):
    path = tmp_path / "state.json"
    store = AssessmentCheckpointStore(path, identity())
    store.save_payload("x", {})
    raw = path.read_text().replace('"seed": 123', replacement)
    path.write_text(raw)
    with pytest.raises(CheckpointCorrupt):
        store.load_payload("x")
    assert path.read_text() == raw


def test_bad_item_cannot_be_replayed_or_migrated(tmp_path):
    path = tmp_path / "state.json"
    store = AssessmentCheckpointStore(path, identity())
    store.save_payload("x", {})
    doc = json.loads(path.read_text())
    doc["items"]["x"] = None
    raw = json.dumps(doc)
    path.write_text(raw)
    with pytest.raises(CheckpointCorrupt, match="not an object"):
        store.load_payload("x")
    revised = identity().model_copy(update={"blueprint_sha256": "b" * 64})
    with pytest.raises(CheckpointCorrupt, match="not an object"):
        AssessmentCheckpointStore(path, revised)
    assert path.read_text() == raw
    doc["items"] = []
    path.write_text(json.dumps(doc))
    with pytest.raises(CheckpointCorrupt, match="missing"):
        store.load_payload("x")


def test_offline_bridge_removes_keys_and_installs_socket_filter(monkeypatch):
    env = {"test_api_key": "dummy", "HF_TOKEN": "dummy", "LANG": "C"}
    hooks = []
    monkeypatch.setattr(offline.os, "environ", env)
    monkeypatch.setattr(offline.sys, "addaudithook", hooks.append)
    offline.restrict_bridge_process()
    assert "test_api_key" not in env and "HF_TOKEN" not in env
    assert env["LANG"] == "C"
    assert env["HF_HUB_OFFLINE"] == env["TRANSFORMERS_OFFLINE"] == "1"
    assert env["no_proxy"] == env["NO_PROXY"] == "*"
    assert hooks == [offline._local_sockets_only]


def test_offline_commands_check_local_models():
    offline.check_command(Namespace(command="setup-mlx", local_only=True))
    offline.check_command(Namespace(command="inspect-custom-page-layout", model="test"))
    with pytest.raises(ValueError):
        offline.check_command(
            Namespace(command="inspect-custom-page-layout", model="test:cloud")
        )


@pytest.mark.parametrize(
    "operation,kw",
    [
        ("batch_review", {"identifiers": ("other",)}),
        ("solver", {"identifiers": ("0/0/1",)}),
        ("edexcel", {"part_count": 7}),
        ("solver", {"kind": True}),
        ("difficulty", {"response_slots": ("value",)}),
        ("open_credit", {"credit_allocations": (("a", 0, 1),)}),
        ("open_credit", {"credit_allocations": (("a", 0, 1), ("", 1, 2))}),
    ],
)
def test_operation_metadata_is_scoped(operation, kw):
    with pytest.raises(ValueError):
        OutputContract(operation, **kw)


def test_non_batch_request_cannot_claim_question_ids():
    with pytest.raises(ValueError, match="batch"):
        GenerationRequest(
            "prompt", "review", {"type": "object"}, expected_ids=("1/1/1",)
        )
