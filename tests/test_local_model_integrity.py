"""Offline contracts for MLX inference, cache inspection and Ollama discovery."""

import sys
from concurrent.futures import CancelledError, ThreadPoolExecutor
from io import BytesIO
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from Backend.Core import mlx_batching as batch
from Backend.Core import mlx_download_info as info
from Backend.Core import ollama


@pytest.mark.parametrize("wait", [-1, float("inf"), float("nan")])
def test_bad_wait_cannot_strand_batch_requests(wait):
    with pytest.raises(ValueError, match="wait"):
        batch.CoalescingRunner(Mock(), wait_seconds=wait)


def test_cancel_returns_while_decoder_is_blocked():
    started = Event()
    release = Event()

    def decode(values, cancelled):
        started.set()
        release.wait(5)
        return values

    runner = batch.CoalescingRunner(decode, wait_seconds=0)
    with ThreadPoolExecutor(max_workers=1) as pool:
        result = pool.submit(runner.call, "prompt")
        try:
            assert started.wait(2)
            runner.close()
            with pytest.raises(CancelledError):
                result.result(timeout=2)
        finally:
            release.set()
            runner.close()


def test_close_releases_queued_request():
    runner = batch.CoalescingRunner(Mock())
    pending = batch._Pending("prompt")
    runner._pending.put(pending)
    runner.close()
    assert pending.done.is_set()
    assert isinstance(pending.result, CancelledError)


def test_cancellation_while_collecting_second_request_skips_inference(monkeypatch):
    decode = Mock()
    runner = batch.CoalescingRunner(decode)
    first = batch._Pending("first")
    second = batch._Pending("second")

    def collect(timeout):
        if timeout == runner._wait_seconds:
            runner._cancelled.set()
            return second
        return first

    monkeypatch.setattr(runner._pending, "get", collect)
    runner._work()
    decode.assert_not_called()
    for request in [first, second]:
        assert request.done.is_set() and isinstance(request.result, CancelledError)


def test_wrong_response_count_is_propagated():
    runner = batch.CoalescingRunner(lambda *_: [], wait_seconds=0)
    try:
        with pytest.raises(ValueError, match="wrong result count"):
            runner.call("prompt")
    finally:
        runner.close()


@pytest.fixture
def inputs():
    tokenizer = Mock(bos_token=None, eos_token_ids=[0])
    tokenizer.encode.return_value = [1]
    tokenizer.decode.side_effect = lambda tokens: bytes(tokens).decode()
    return dict(
        model=object(),
        tokenizer=tokenizer,
        prompts=["one", "two"],
        processors=[object(), object()],
        cancelled=Event(),
    )


def test_pair_size_is_checked_before_encoding(inputs):
    inputs["prompts"].pop()
    with pytest.raises(ValueError, match="two independent"):
        batch.generate_batch(**inputs, generator_factory=Mock())
    inputs["tokenizer"].encode.assert_not_called()


def test_cancelled_pair_skips_tokenization(inputs):
    inputs["cancelled"].set()
    with pytest.raises(CancelledError):
        batch.generate_batch(**inputs, generator_factory=Mock())
    inputs["tokenizer"].encode.assert_not_called()


@pytest.mark.parametrize(
    "failure",
    [
        None,
        "does not yet support batching",
        "RotatingKVCache with keep tokens is not supported",
    ],
)
def test_unavailable_batch_backend_requests_serial_retry(monkeypatch, inputs, failure):
    generator = Mock()
    generator.insert.side_effect = ValueError(failure)
    module = (
        SimpleNamespace(BatchGenerator=Mock(return_value=generator))
        if failure
        else None
    )
    monkeypatch.setitem(sys.modules, "mlx_lm.generate", module)
    with pytest.raises(batch.BatchUnavailable, match="serial decoding"):
        batch.generate_batch(**inputs)
    if failure:
        generator.close.assert_called_once()


def response(uid, token=0, finish_reason="stop"):
    return SimpleNamespace(uid=uid, token=token, finish_reason=finish_reason)


@pytest.mark.parametrize("uid,reason", [(True, "identifier"), (1, "budget")])
def test_untrusted_decoder_cannot_overrun_or_alias_a_request(inputs, uid, reason):
    generator = Mock()
    generator.insert.return_value = [1, 2]
    generator.next_generated.side_effect = [
        [response(uid, 65, None)],
        [response(uid, 66, None)],
        [response(1), response(2)],
        [],
    ]
    with pytest.raises(ValueError, match=reason):
        batch.generate_batch(
            **inputs,
            generator_factory=Mock(return_value=generator),
            output_budgets=[1, 2],
        )
    generator.close.assert_called_once()


def test_eos_after_last_permitted_token_does_not_overrun(inputs):
    inputs["tokenizer"].bos_token = "<s>"
    inputs["prompts"][0] = "<s>one"
    generator = Mock()
    generator.insert.return_value = [2, 1]
    generator.next_generated.side_effect = [
        [response(2, 65, None), response(1, 66, None)],
        [response(2), response(1, 67, None)],
        [response(1)],
        [],
    ]
    assert batch.generate_batch(
        **inputs, generator_factory=Mock(return_value=generator), output_budgets=[1, 2]
    ) == ["A", "BC"]
    assert [
        call.kwargs["add_special_tokens"]
        for call in inputs["tokenizer"].encode.call_args_list
    ] == [False, True]
    generator.close.assert_called_once()


@pytest.fixture
def cache(tmp_path):
    directory = tmp_path / ("a" * 40)
    directory.mkdir()
    for name in ("config.json", "tokenizer.json", "model.safetensors"):
        (directory / name).write_bytes(b"{}")
    return directory


def test_explicit_cache_and_snapshot_revision(cache):
    local = info.model_download_info(str(cache))
    assert local["cached"] and local["download_bytes"] == 0
    assert local["model_data_bytes"] == 6 and local["revision"] is None
    result = info.model_download_info(
        "example/model",
        local_resolver=lambda _: str(cache),
        metadata_loader=Mock(side_effect=AssertionError),
    )
    assert result["revision"] == cache.name


def test_unreadable_index_and_inaccessible_cache(cache, monkeypatch):
    (cache / "model.safetensors.index.json").write_text("{")
    assert not info._complete_cache(cache)[0]
    monkeypatch.setattr(info, "_complete_cache", Mock(side_effect=PermissionError()))
    with pytest.raises(info.MLXSetupError, match="permissions"):
        info.model_download_info(str(cache))


@pytest.mark.parametrize(
    "revision,siblings",
    [
        ("main", []),
        ("a" * 40, []),
        ("a" * 40, [SimpleNamespace(rfilename="config.json", size=5)]),
    ],
)
def test_metadata_rejection_never_uses_saved_credentials(
    tmp_path, monkeypatch, revision, siblings
):
    api = Mock()
    api.return_value.model_info.return_value = SimpleNamespace(
        sha=revision, siblings=siblings
    )
    monkeypatch.setitem(sys.modules, "huggingface_hub", SimpleNamespace(HfApi=api))
    with pytest.raises(info.MLXSetupError, match="download size"):
        info.model_download_info(
            "example/model", local_resolver=lambda _: str(tmp_path / "missing")
        )
    api.assert_called_once_with(token=False)
    api.return_value.model_info.assert_called_once_with(
        repo_id="example/model", files_metadata=True, timeout=15
    )


def test_metadata_handler_reports_invalid_id(monkeypatch):
    emit = Mock()
    monkeypatch.setattr(info, "emit", emit)
    assert info.handle_mlx_download_info(SimpleNamespace(model="")) == 1
    assert emit.call_args.kwargs["code"] == "mlx_download_info_failed"


@pytest.mark.parametrize(
    "payload",
    [
        lambda: b" " * ((4 << 20) + 1),
        lambda: b"[" * 3000 + b"]" * 3000,
        lambda: b"9" * 10000,
    ],
    ids=["oversized-response", "nested-json", "huge-integer"],
)
def test_malformed_or_oversized_ollama_replies_are_unavailable(monkeypatch, payload):
    monkeypatch.setattr(
        ollama, "open_ollama_request", Mock(return_value=BytesIO(payload()))
    )
    assert ollama.api_models() is None


def test_ollama_discovery_prefers_path_then_fallback(tmp_path, monkeypatch):
    command = tmp_path / "ollama"
    monkeypatch.setattr(ollama, "OLLAMA_FALLBACK_COMMANDS", (str(command),))
    monkeypatch.setattr(ollama.shutil, "which", lambda _: None)
    assert ollama.ollama_command() is None
    command.touch()
    assert ollama.ollama_command() == str(command)
    monkeypatch.setattr(ollama.shutil, "which", lambda _: "preferred")
    assert ollama.ollama_command() == "preferred"


@pytest.mark.parametrize(
    "command,error", [(None, None), ("ollama", OSError("offline"))]
)
def test_offline_status_and_cli_fallback(monkeypatch, command, error):
    monkeypatch.setattr(ollama, "api_models", lambda *a, **kw: None)
    monkeypatch.setattr(ollama, "ollama_command", lambda: command)
    monkeypatch.setattr(ollama.subprocess, "run", Mock(side_effect=error))
    emit = Mock()
    monkeypatch.setattr(ollama, "emit", emit)
    args = SimpleNamespace(model="test")
    assert ollama.handle_ollama_status(args) == 0
    assert emit.call_args.kwargs["installed"] == bool(command)
    assert emit.call_args.kwargs["running"] is False
    assert ollama.handle_list_models(args) == int(bool(command))
    pull = Mock(return_value=7)
    monkeypatch.setattr(ollama, "run_subprocess_json", pull)
    assert ollama.handle_pull_model(args) == (7 if command else 1)
    assert emit.call_args.args[0] == "error"
    if command:
        assert pull.call_args.kwargs["environment"]["OLLAMA_HOST"] == ollama.OLLAMA_API
    else:
        pull.assert_not_called()


def test_cancellation_during_encoding_cannot_start_generator(inputs):
    def encode(*args, **kwargs):
        inputs["cancelled"].set()
        return [1]

    inputs["tokenizer"].encode.side_effect = encode
    factory = Mock()
    with pytest.raises(CancelledError):
        batch.generate_batch(**inputs, generator_factory=factory)
    factory.assert_not_called()


def test_unreachable_ollama_catalogue(monkeypatch):
    monkeypatch.setattr(ollama, "open_ollama_request", Mock(side_effect=OSError()))
    assert ollama.api_models() is None
