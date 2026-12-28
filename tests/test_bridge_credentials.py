"""Private credential transport for the one-shot macOS helper."""

import io
import json
from types import SimpleNamespace

import pytest

from Backend.Core import cli


@pytest.fixture
def dispatch(monkeypatch):
    monkeypatch.delenv("KELDIN_OFFLINE", raising=False)
    monkeypatch.setenv("KELDIN_API_KEY", "ambient")
    received = []

    def record(args):
        received.append(args.api_key)
        return 0

    monkeypatch.setattr(cli, "handle_generate", record)

    def invoke(payload, *arguments):
        monkeypatch.setattr(
            cli.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(payload))
        )
        return cli.main(["generate", "--subject", "business_aqa", *arguments])

    return invoke, received


@pytest.mark.parametrize("ending", [b"", b"\n", b"\r\n"])
def test_pipe_precedes_environment(dispatch, capsys, ending):
    invoke, received = dispatch
    assert (
        invoke(b"fixture-key" + ending, "--provider", "openai", "--api-key-stdin") == 0
    )
    assert received == ["fixture-key"]
    assert "fixture-key" not in str(capsys.readouterr())


@pytest.mark.parametrize(
    "value",
    [b"", b"fixture key", b"fixture\nkey", b"fixture\x00", b"fixture\xff", b"x" * 4097],
)
def test_bad_input_never_falls_back_to_ambient_credentials(dispatch, capsys, value):
    invoke, received = dispatch
    assert invoke(value, "--provider", "anthropic", "--api-key-stdin") == 1
    assert not received
    output = capsys.readouterr()
    assert "fixture" not in output.out + output.err
    assert json.loads(output.out.splitlines()[-1])["code"] == "invalid_provider_key"


@pytest.mark.parametrize("options", [[], ["--provider", "openai", "--dry-run"]])
def test_never_accept_keys_on_non_hosted_runs(dispatch, options):
    invoke, received = dispatch
    assert invoke(b"fixture-key", "--api-key-stdin", *options) == 1
    assert not received


def test_preserve_cli_environment_and_explicit_key(dispatch):
    invoke, received = dispatch
    assert invoke(b"", "--provider", "openai") == 0
    assert invoke(b"", "--provider", "openai", "--api-key", "explicit") == 0
    assert received == ["ambient", "explicit"]
