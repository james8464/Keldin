"""Exercise the local system-model transport without starting inference."""

import json
import subprocess
from unittest.mock import Mock

import pytest

from Backend.Core import apple_intelligence as service
from Backend.Core.generation_diagnostics import GenerationEvidenceError
from Backend.Core.generation_requests import OutputContract, make_request
from tests.test_apple_intelligence_provider import reply


def test_explicit_development_path_only_outside_bundle(monkeypatch, tmp_path):
    monkeypatch.setattr(service.sys, "executable", str(tmp_path / "python"))
    monkeypatch.delenv("KELDIN_APPLE_INTELLIGENCE_HELPER", raising=False)
    with pytest.raises(RuntimeError, match="not bundled"):
        service.helper_path()
    candidate = tmp_path / service.HELPER_NAME
    candidate.touch(mode=0o700)
    monkeypatch.setenv("KELDIN_APPLE_INTELLIGENCE_HELPER", str(candidate))
    assert service.helper_path() == candidate
    monkeypatch.setattr(service.sys, "executable", str(tmp_path / "Contents/MacOS/app"))
    with pytest.raises(RuntimeError, match="missing"):
        service.helper_path()


def test_oversized_utf8_data_cannot_launch_helper(monkeypatch):
    launch = Mock()
    monkeypatch.setattr(service, "_launch_helper", launch)
    with pytest.raises(GenerationEvidenceError) as e:
        service.roundtrip({"prompt": "é" * 132000})
    assert e.value.details["kind"] == "context_capacity"
    launch.assert_not_called()
    with pytest.raises(ValueError, match="limit"):
        service.strict_object("é" * 525000)


@pytest.mark.parametrize(
    "schema",
    [
        {"type": "number", "minimum": 2**53 + 1},
        {"type": "number", "maximum": False},
        {"type": "string", "description": "é" * 1001},
        {
            "type": "object",
            "properties": {"bad": None},
            "required": [],
            "additionalProperties": False,
        },
    ],
)
def test_unsupported_guide_uses_structured_text(schema):
    assert service.solver_schema_mode("solver", schema) == "structured_text"


def test_termination_deferred_until_helper_is_owned(monkeypatch):
    signal = service.signal
    previous = Mock()
    handlers = [previous]

    def install(sig, handler):
        assert sig == signal.SIGTERM
        handlers.append(handler)
        return handlers[-2]

    raised = Mock()
    monkeypatch.setattr(signal, "getsignal", lambda sig: previous)
    monkeypatch.setattr(signal, "signal", install)
    monkeypatch.setattr(signal, "raise_signal", raised)
    with service._defer_cancellation():
        handlers[-1](signal.SIGTERM, None)
        raised.assert_not_called()
    assert handlers[-1] is previous
    raised.assert_called_once_with(signal.SIGTERM)


def test_unresponsive_helper_is_reaped_and_pipes_closed():
    process = Mock()
    process.poll.return_value = None
    process.wait.side_effect = [subprocess.TimeoutExpired("helper", 0.25), -9]
    service._close_helper(process)
    process.terminate.assert_called_once()
    process.kill.assert_called_once()
    assert process.wait.call_count == 2
    for stream in (process.stdin, process.stdout, process.stderr):
        stream.close.assert_called_once()


@pytest.mark.parametrize("status", [0, 1])
def test_failed_helper_is_closed_even_if_it_returned_json(monkeypatch, status):
    payload = {"request_id": "test"}
    response = {
        **reply(payload),
        "status": "error",
        "error": {"code": "context_capacity"},
    }
    process = Mock(returncode=status)
    process.communicate.return_value = (json.dumps(response).encode(), b"")
    monkeypatch.setattr(service, "_launch_helper", lambda: process)
    if status:
        with pytest.raises(RuntimeError, match="exited"):
            service.roundtrip(payload)
    else:
        with pytest.raises(GenerationEvidenceError) as e:
            service.roundtrip(payload)
        assert e.value.details["context_window"] == 8192
        assert e.value.details["input_tokens"] == 100
        assert e.value.details["kind"] == "context_capacity"
    process.stdout.close.assert_called_once()


@pytest.mark.parametrize(
    ("mode", "budget"),
    [
        (service._WRITTEN_AUTHORING_MODE, 1),
        ("unsupported", 1),
        ("structured_text", True),
        ("structured_text", 8193),
    ],
)
def test_bad_generation_request_never_reaches_transport(monkeypatch, mode, budget):
    transport = Mock()
    monkeypatch.setattr(service, "roundtrip", transport)
    with pytest.raises(ValueError):
        service.generate(
            "Question",
            {},
            budget=budget,
            temperature=0,
            locale="en_GB",
            schema_mode=mode,
        )
    transport.assert_not_called()


def test_authoring_owns_one_schema_and_requires_guided_output(monkeypatch):
    request = make_request(
        "Write an item.",
        OutputContract(
            "authoring",
            identifiers=("1/1/1",),
            authoring_shapes=(("1/1/1", "constructed_response"),),
        ),
    )

    def transport(payload):
        assert payload["prompt"].count("OUTPUT_SCHEMA=") == 1
        assert (
            json.loads(payload["prompt"].split("OUTPUT_SCHEMA=")[1])
            == payload["schema"]
        )
        return {**reply(payload), "generation_mode": "guided_with_postvalidation"}

    monkeypatch.setattr(service, "roundtrip", transport)
    with pytest.raises(GenerationEvidenceError):
        service.generate(
            service.complete_prompt(request.prompt, request.schema),
            request.schema,
            budget=128,
            temperature=0,
            locale="en_GB",
            schema_mode=service._WRITTEN_AUTHORING_MODE,
        )
