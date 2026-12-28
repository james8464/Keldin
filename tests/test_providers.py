from __future__ import annotations

import builtins
import io
import json
import sys
import urllib.error
from email.message import Message
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

from Backend.Core.generation_diagnostics import GenerationEvidenceError
from Backend.Core.generation_requests import GenerationRequest
from Backend.Core.mlx_setup import (
    MLXModelSetupRequired,
    MLXRuntimeError,
    MLXRuntimeStatus,
)
from Backend.Core.ollama_thinking import structured_thinking_policy
from Backend.Core.providers import (
    HostedLLMClient,
    _mlx_decoder_schema,
    _ollama_json_schema,
    _ollama_output_budget,
    _ollama_temperature,
    hosted_client,
    urllib_request,
)


@pytest.fixture(autouse=True)
def isolate_inference_transport(monkeypatch):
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
    monkeypatch.setattr(
        HostedLLMClient,
        "_ollama_thinking_policy",
        lambda self, request_function: structured_thinking_policy({}),
    )


@pytest.mark.parametrize("provider", ["ollama", "apple", "openai", "anthropic"])
def test_parallel_local_review_setting_is_captured_and_never_enables_mlx(
    provider, monkeypatch
):
    monkeypatch.setenv("KELDIN_PARALLEL_LOCAL_REVIEWS", "1")
    client = HostedLLMClient(provider=provider, model="fixture", api_key="")
    monkeypatch.setenv("KELDIN_PARALLEL_LOCAL_REVIEWS", "0")
    assert client.parallel_review_workers == (2 if provider == "ollama" else 1)


@pytest.mark.parametrize(
    "module", ["cspapergen.ollama_client", "pastpapergen.ollama_client"]
)
def test_standalone_ollama_uses_shared_schema_and_repair(module, monkeypatch):
    from importlib import import_module

    requests = []
    replies = iter(['{"broken":', '{"answer":"repaired"}'])

    def request(url, data, headers, **kwargs):
        requests.append((url, json.loads(data)))
        return io.BytesIO(
            json.dumps(
                {
                    "message": {"content": next(replies)},
                    "done": True,
                    "done_reason": "stop",
                }
            ).encode()
        )

    monkeypatch.setattr("Backend.Core.providers.urllib_request", request)
    client = import_module(module).OllamaClient("http://localhost:11434", "test-model")
    assert client.generate_json("Independently solve this question.") == {
        "answer": "repaired"
    }
    assert len(requests) == 2
    assert all(url.endswith("/api/chat") for url, _ in requests)
    assert requests[0][1]["think"] is False
    assert isinstance(requests[0][1]["format"], dict)
    assert "REPAIR INSTRUCTION" in requests[1][1]["messages"][0]["content"]
    assert client.supports_parallel_generation is False


@pytest.mark.parametrize(
    "status",
    [
        {"done": False},
        {"done_reason": "length"},
        {},
        {"done": True, "done_reason": "unexpected"},
    ],
)
def test_ollama_rejects_incomplete_generation_even_if_json_parses(status, monkeypatch):
    calls = []

    def request(*args, **kwargs):
        calls.append(args)
        return io.BytesIO(
            json.dumps(
                {"message": {"content": '{"answer":"partial"}'}, **status}
            ).encode()
        )

    monkeypatch.setattr("Backend.Core.providers.urllib_request", request)
    client = HostedLLMClient(provider="ollama", model="test", api_key="")
    with pytest.raises(ValueError, match="incomplete"):
        client.generate_json("Solve this question.")
    assert len(calls) == 2


@pytest.mark.parametrize(
    "provider,reply",
    [
        ("openai", {"status": "incomplete", "output_text": '{"answer":"partial"}'}),
        ("openai", {"output_text": '{"answer":"partial"}'}),
        ("anthropic", {"content": [{"type": "text", "text": '{"answer":"partial"}'}]}),
        (
            "anthropic",
            {
                "stop_reason": "max_tokens",
                "content": [{"type": "text", "text": '{"answer":"partial"}'}],
            },
        ),
    ],
)
def test_hosted_providers_reject_incomplete_generation(provider, reply, monkeypatch):
    monkeypatch.setattr(
        "Backend.Core.providers.urllib_request",
        lambda *args, **kwargs: io.BytesIO(json.dumps(reply).encode()),
    )
    client = HostedLLMClient(provider=provider, model="test", api_key="private-key")
    with pytest.raises(GenerationEvidenceError, match="incomplete") as raised:
        client.generate_json("Private prompt must not be saved.")
    assert raised.value.details["provider"] == provider
    assert "Private prompt" not in json.dumps(raised.value.details)
    assert "private-key" not in json.dumps(raised.value.details)


@pytest.mark.parametrize(
    "provider,reply",
    [
        ("openai", {"status": "completed", "output_text": '{"answer":"complete"}'}),
        (
            "anthropic",
            {
                "stop_reason": "end_turn",
                "content": [{"type": "text", "text": '{"answer":"complete"}'}],
            },
        ),
        (
            "ollama",
            {
                "done": True,
                "done_reason": "stop",
                "message": {"content": '{"answer":"complete"}'},
            },
        ),
    ],
)
def test_completed_provider_response_is_accepted(provider, reply, monkeypatch):
    monkeypatch.setattr(
        "Backend.Core.providers.probe_mlx_runtime", lambda: pytest.fail("probe started")
    )
    monkeypatch.setattr(
        "Backend.Core.providers.urllib_request",
        lambda *args, **kwargs: io.BytesIO(json.dumps(reply).encode()),
    )
    key = "fixture-only-not-a-real-key" if provider in {"openai", "anthropic"} else ""
    client = HostedLLMClient(provider=provider, model="test", api_key=key)
    assert client.generate_json("Return JSON.") == {"answer": "complete"}


def test_apple_provider_loads_model_once(monkeypatch, mlx_snapshot) -> None:
    calls = {"load": 0, "generate": 0, "probe": 0}
    module = ModuleType("mlx_lm")

    def load(model_name: str, *, tokenizer_config) -> tuple[object, object]:
        calls["load"] += 1
        assert model_name == str(mlx_snapshot)
        assert tokenizer_config == {
            "trust_remote_code": False,
            "local_files_only": True,
        }
        return object(), object()

    def generate(
        _model: object,
        _tokenizer: object,
        *,
        prompt: str,
        max_tokens: int,
        verbose: bool,
    ) -> str:
        calls["generate"] += 1
        assert max_tokens == 4096
        assert verbose is False
        return f'{{"prompt": "{prompt}"}}'

    module.__dict__["load"] = load
    module.__dict__["generate"] = generate
    monkeypatch.setitem(sys.modules, "mlx_lm", module)

    def probe():
        calls["probe"] += 1
        return MLXRuntimeStatus.READY

    monkeypatch.setattr("Backend.Core.providers.probe_mlx_runtime", probe)
    monkeypatch.setattr(
        "Backend.Core.providers.resolve_local_mlx_model",
        lambda _: str(mlx_snapshot),
    )
    client = HostedLLMClient(
        provider="apple",
        model="test-model",
        api_key="",
    )

    assert client.generate_json("first") == {"prompt": "first"}
    assert client.generate_json("second") == {"prompt": "second"}
    assert calls == {"load": 1, "generate": 2, "probe": 1}
    next_job = HostedLLMClient(provider="apple", model="test-model", api_key="")
    assert next_job.generate_json("next job") == {"prompt": "next job"}
    assert calls == {"load": 2, "generate": 3, "probe": 2}
    assert client.supports_parallel_generation is False


def test_solver_schema_bounds_multiple_choice_to_candidate_options():
    choices = ["Cash book", "Purchases journal", "Sales journal", "General journal"]
    schema: dict[str, Any] = _ollama_json_schema(
        "Independently solve this item.\n"
        + json.dumps(
            {"item": {"kind": "multiple_choice", "marks": 1, "choices": choices}}
        )
    )
    properties = schema["properties"]
    assert properties["answer"]["enum"] == choices
    assert properties["mark_points"]["items"]["enum"] == choices
    assert properties["mark_points"]["minItems"] == 1
    assert properties["mark_points"]["maxItems"] == 1
    assert properties["alternatives"]["maxItems"] == 0
    assert "correct_choice" not in json.dumps(schema)


def test_solver_schema_reads_compact_closed_slots_before_choice_shape():
    schema: dict[str, Any] = _ollama_json_schema(
        'Independently solve this item.\n{"item":{"kind":"multiple_choice",'
        '"choices":["A","B"],"response_slots":["row-1","row-2"]}}'
    )
    assert schema["properties"]["answer"]["required"] == ["row-1", "row-2"]


def test_apple_provider_applies_the_models_chat_template(
    monkeypatch, mlx_snapshot
) -> None:
    module = ModuleType("mlx_lm")
    calls = []

    class Tokenizer:
        has_chat_template = True

        def apply_chat_template(self, messages, **kwargs):
            calls.append((messages, kwargs))
            return "formatted conversation"

    module.__dict__["load"] = lambda _path, **kwargs: (object(), Tokenizer())

    def generate(_model, _tokenizer, *, prompt, **_kwargs):
        assert prompt == "formatted conversation"
        return '{"answer":"ready"}'

    module.__dict__["generate"] = generate
    monkeypatch.setitem(sys.modules, "mlx_lm", module)
    monkeypatch.setattr(
        "Backend.Core.providers.resolve_local_mlx_model", lambda _: str(mlx_snapshot)
    )
    client = HostedLLMClient(provider="apple", model="test-model", api_key="")
    assert client.generate_json("Return JSON.") == {"answer": "ready"}
    assert calls == [
        (
            [{"role": "user", "content": "Return JSON."}],
            {
                "tokenize": False,
                "add_generation_prompt": True,
                "enable_thinking": False,
            },
        )
    ]


@pytest.mark.parametrize(
    "status",
    [
        MLXRuntimeStatus.MISSING,
        MLXRuntimeStatus.UNAVAILABLE,
        MLXRuntimeStatus.TIMEOUT,
        MLXRuntimeStatus.CRASHED,
    ],
)
def test_apple_provider_failed_probe_does_not_import_or_retry(
    monkeypatch, mlx_snapshot, status
) -> None:
    real_import = builtins.__import__

    def import_trap(name, *args, **kwargs):
        if name == "mlx_lm" or name.startswith("mlx."):
            pytest.fail("MLX imported after a failed startup probe")
        return real_import(name, *args, **kwargs)

    probes = []
    monkeypatch.setattr(builtins, "__import__", import_trap)

    def record_probes():
        probes.append(status)
        return status

    monkeypatch.setattr(
        "Backend.Core.providers.probe_mlx_runtime",
        record_probes,
    )
    client = HostedLLMClient(provider="apple", model=str(mlx_snapshot), api_key="")

    with pytest.raises(MLXRuntimeError) as error:
        client.generate_json("question", retries=3)

    message = str(error.value)
    assert error.value.code == status.value
    assert probes == [status]
    assert "Settings" in message
    assert "pip" not in message.lower()


@pytest.mark.parametrize(
    "defect", ["missing", "no-config", "no-weights", "partial-shards"]
)
def test_apple_provider_checks_local_model_before_any_runtime_import(
    monkeypatch, mlx_snapshot, defect
):
    real_import = builtins.__import__

    def import_trap(name, *args, **kwargs):
        if name == "mlx_lm" or name.startswith("mlx."):
            pytest.fail("MLX imported before model completeness was verified")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", import_trap)
    monkeypatch.setattr(
        "Backend.Core.providers.probe_mlx_runtime", lambda: pytest.fail("probe started")
    )
    if defect == "missing":
        from Backend.Core.mlx_setup import resolve_local_mlx_model

        def absent(**kwargs):
            assert kwargs["local_files_only"] is True
            raise FileNotFoundError("missing fixture")

        monkeypatch.setattr(
            "Backend.Core.providers.resolve_local_mlx_model",
            lambda name: resolve_local_mlx_model(name, snapshot_resolver=absent),
        )
        model = "fixture/missing"
    else:
        model = str(mlx_snapshot)
        if defect == "no-config":
            (mlx_snapshot / "config.json").unlink()
        if defect == "no-weights":
            (mlx_snapshot / "model.safetensors").unlink()
        if defect == "partial-shards":
            (mlx_snapshot / "model.safetensors").rename(
                mlx_snapshot / "model-00001-of-00002.safetensors"
            )
    client = HostedLLMClient(provider="apple", model=model, api_key="")
    with pytest.raises(MLXModelSetupRequired) as error:
        client.generate_json("question")
    assert error.value.code == "mlx_setup_required"


def test_preview_never_constructs_mlx_client_or_probes(monkeypatch):
    monkeypatch.setattr(
        "Backend.Core.providers.probe_mlx_runtime", lambda: pytest.fail("probe started")
    )
    assert (
        hosted_client(provider="apple", dry_run=True, model="test", api_key="") is None
    )


def test_apple_batch_format_and_identifier_repair(monkeypatch, mlx_snapshot):
    module = ModuleType("mlx_lm")
    prompts = []
    replies = iter(
        [
            '{"questions":[{"id":"1/0/0"}]}',
            '{"questions":[{"id":"0/0/0"}]}',
        ]
    )
    module.__dict__["load"] = lambda _, **kwargs: (object(), object())

    def generate(_model, _tokenizer, *, prompt, **kwargs):
        prompts.append(prompt)
        return next(replies)

    module.__dict__["generate"] = generate
    monkeypatch.setattr(
        HostedLLMClient,
        "_mlx_structured_response",
        lambda self, prompt, schema: generate(None, None, prompt=prompt),
    )
    monkeypatch.setitem(sys.modules, "mlx_lm", module)
    monkeypatch.setattr(
        "Backend.Core.providers.resolve_local_mlx_model", lambda _: str(mlx_snapshot)
    )
    client = HostedLLMClient(provider="apple", model="test", api_key="")
    prompt = (
        "Return one JSON object with a `questions` array. BLUEPRINT_DATA="
        '[{"id":"0/0/0","prompt_numeric_contract":{"required_exact_tokens":[]}}]'
    )
    assert client.generate_json(prompt)["questions"] == [{"id": "0/0/0"}]
    assert len(prompts) == 2
    assert "OUTPUT_SCHEMA=" in prompts[0]
    assert '"enum": ["0/0/0"]' in prompts[0]
    assert "question identifiers or count did not match" in prompts[1]


@pytest.mark.parametrize("suffix_kind", ["matching", "different", "missing"])
def test_mlx_does_not_repeat_matching_terminal_schema(monkeypatch, suffix_kind):
    schema: dict[str, Any] = {
        "type": "object",
        "properties": {"réponse": {"type": "string"}},
        "required": ["réponse"],
    }
    prompt = "Unchanged French task"
    if suffix_kind != "missing":
        suffix = schema if suffix_kind == "matching" else {"type": "object"}
        prompt += "\nOUTPUT_SCHEMA=" + json.dumps(suffix, ensure_ascii=False)
    captured = []

    def respond(self, text, actual_schema, budget):
        captured.append(text)
        assert actual_schema == schema
        return '{"réponse":"oui"}'

    monkeypatch.setenv("KELDIN_PARALLEL_MLX_GENERATION", "0")
    monkeypatch.setattr(HostedLLMClient, "_apple_response", respond)
    client = HostedLLMClient(provider="apple", model="fixture", api_key="")
    assert client.generate_request(
        GenerationRequest(prompt, "french_nsi_authoring", schema)
    ) == {"réponse": "oui"}
    assert captured[0].startswith(prompt)
    assert json.loads(captured[0].rsplit("\nOUTPUT_SCHEMA=", 1)[1]) == schema
    if suffix_kind == "matching":
        assert captured == [prompt]


@pytest.mark.parametrize(
    "items",
    [[], [{"id": "0/0/0"}, {"id": "0/0/0"}], [{"id": []}], [{}], "not an array"],
)
@pytest.mark.parametrize(
    "field,prompt",
    [
        (
            "questions",
            "Return one JSON object with a `questions` array. BLUEPRINT_DATA=",
        ),
        (
            "reviews",
            "Return JSON only: `reviews` must contain one object per id. REVIEW_DATA=",
        ),
    ],
)
def test_apple_rejects_missing_or_extra_batch_items(
    monkeypatch, mlx_snapshot, items, field, prompt
):
    module = ModuleType("mlx_lm")
    module.__dict__["load"] = lambda _, **kwargs: (object(), object())
    module.__dict__["generate"] = lambda *args, **kwargs: json.dumps({field: items})
    monkeypatch.setattr(
        HostedLLMClient,
        "_mlx_structured_response",
        lambda self, prompt, schema: json.dumps({field: items}),
    )
    monkeypatch.setitem(sys.modules, "mlx_lm", module)
    monkeypatch.setattr(
        "Backend.Core.providers.resolve_local_mlx_model", lambda _: str(mlx_snapshot)
    )
    client = HostedLLMClient(provider="apple", model="test", api_key="")
    with pytest.raises(ValueError, match="identifiers or count did not match"):
        client.generate_json(
            prompt + '[{"id":"0/0/0"}]',
            retries=1,
        )


@pytest.mark.parametrize("outcome", ["valid", "invalid", "decoder_error"])
@pytest.mark.parametrize("chat", [False, True])
@pytest.mark.parametrize("budget", [None, 14000])
def test_apple_structured_decoder_caches_adapter_not_generation_state(
    monkeypatch, outcome, chat, budget
):
    calls: list[tuple] = []
    adapters = []
    templates = []
    cache_clears = []
    mlx = ModuleType("mlx")
    core = ModuleType("mlx.core")
    core.__dict__["clear_cache"] = lambda: cache_clears.append(True)
    mlx.__dict__["core"] = core
    monkeypatch.setitem(sys.modules, "mlx", mlx)
    monkeypatch.setitem(sys.modules, "mlx.core", core)

    class Tokenizer:
        has_chat_template = chat

        def apply_chat_template(self, messages, **kwargs):
            templates.append((messages, kwargs))
            assert kwargs == {
                "tokenize": False,
                "add_generation_prompt": True,
                "enable_thinking": False,
            }
            return "formatted conversation"

    outlines = ModuleType("outlines")
    types = ModuleType("outlines.types")
    types.__dict__["JsonSchema"] = lambda schema: {"schema": schema}

    def adapter(model, tokenizer):
        adapters.append((model, tokenizer))

        def generate(prompt, output_type, **kwargs):
            assert type_adapter.has_chat_template is False
            calls.append((prompt, output_type, kwargs))
            if outcome == "decoder_error":
                raise RuntimeError("decoder failed")
            if outcome == "invalid":
                return '{"answer":["ready","ready"]}'
            return '{"answer":"ready"}'

        type_adapter = SimpleNamespace(has_chat_template=True)
        generate.__dict__["type_adapter"] = type_adapter
        return generate

    outlines.__dict__["from_mlxlm"] = adapter
    monkeypatch.setitem(sys.modules, "outlines", outlines)
    monkeypatch.setitem(sys.modules, "outlines.types", types)
    llguidance = ModuleType("llguidance")
    llguidance.__dict__["grammar_from"] = lambda format, text: text

    class Matcher:
        @staticmethod
        def validate_grammar(grammar):
            assert "uniqueItems" not in grammar
            return ""

    llguidance.__dict__["LLMatcher"] = Matcher
    monkeypatch.setitem(sys.modules, "llguidance", llguidance)
    client = HostedLLMClient(provider="apple", model="test", api_key="")
    client._apple_model = object()
    client._apple_tokenizer = Tokenizer()
    schema: dict[str, Any] = {"type": "object", "required": ["answer"]}
    if outcome == "decoder_error":
        with pytest.raises(RuntimeError, match="decoder failed"):
            client._mlx_structured_response("prompt", schema, budget)
        assert cache_clears == [True]
        return
    if outcome == "invalid":
        schema["properties"] = {"answer": {"type": "array", "uniqueItems": True}}
        with pytest.raises(ValueError, match="required output schema"):
            client._mlx_structured_response("prompt", schema, budget)
        assert cache_clears == [True]
        return
    for _ in range(2):
        assert (
            client._mlx_structured_response("unformatted prompt", schema, budget)
            == '{"answer":"ready"}'
        )
    assert len(adapters) == 1
    assert len(calls) == 2
    assert cache_clears == [True, True]
    assert len(templates) == (2 if chat else 0)
    assert calls[0] == (
        "formatted conversation" if chat else "unformatted prompt",
        {"schema": schema},
        {
            "backend": "llguidance",
            "max_tokens": budget or 4096,
            "prefill_step_size": 512,
            "verbose": False,
        },
    )


def test_mlx_decoder_schema_preserves_property_names_and_original_contract():
    schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "uniqueItems": {"type": "boolean"},
            "values": {"type": "array", "uniqueItems": True, "maxItems": 3},
        },
    }
    adapted = _mlx_decoder_schema(schema)
    assert adapted["properties"]["uniqueItems"] == {"type": "boolean"}
    assert adapted["properties"]["values"] == {"type": "array", "maxItems": 3}
    assert schema["properties"]["values"]["uniqueItems"] is True


def test_apple_structured_decoder_missing_dependency_is_actionable(monkeypatch):
    mlx = ModuleType("mlx")
    core = ModuleType("mlx.core")
    mlx.__dict__["core"] = core
    monkeypatch.setitem(sys.modules, "mlx", mlx)
    monkeypatch.setitem(sys.modules, "mlx.core", core)
    monkeypatch.setitem(sys.modules, "llguidance", ModuleType("llguidance"))
    monkeypatch.setitem(sys.modules, "outlines", None)
    client = HostedLLMClient(provider="apple", model="test", api_key="")
    with pytest.raises(RuntimeError, match="guided setup"):
        client._mlx_structured_response("prompt", {"required": ["answer"]})


@pytest.mark.parametrize(
    "response",
    [
        '{"answer":"partial"',
        '{"answer":"first","answer":"second"}',
        'Commentary {"answer":"complete"}',
        '[{"answer":"complete"}]',
    ],
)
def test_apple_constrained_output_is_not_salvaged(monkeypatch, mlx_snapshot, response):
    module = ModuleType("mlx_lm")
    module.__dict__["load"] = lambda _, **kwargs: (object(), object())
    module.__dict__["generate"] = lambda *args, **kwargs: pytest.fail(
        "unconstrained generation"
    )
    monkeypatch.setitem(sys.modules, "mlx_lm", module)
    monkeypatch.setattr(
        "Backend.Core.providers.resolve_local_mlx_model", lambda _: str(mlx_snapshot)
    )
    monkeypatch.setattr(
        HostedLLMClient,
        "_mlx_structured_response",
        lambda self, prompt, schema: response,
    )
    client = HostedLLMClient(provider="apple", model="test", api_key="")
    with pytest.raises(ValueError):
        client.generate_json("Independently solve this question.", retries=1)


def test_batch_schema_ignores_nested_candidate_identifiers():
    schema: dict[str, Any] = _ollama_json_schema(
        'Return one JSON object with a `questions` array. BLUEPRINT_DATA=[{"id":"0/0/0",'
        '"candidate":{"id":"9/9/9"}}] REPAIR_DATA={"id":"8/8/8"}'
    )
    items = schema["properties"]["questions"]
    assert items["minItems"] == items["maxItems"] == 1
    assert items["items"]["properties"]["id"]["enum"] == ["0/0/0"]


def test_review_schema_ignores_a_blueprint_marker_inside_candidate_text():
    data = [{"id": "0/0/0", "candidate": {"prompt": 'BLUEPRINT_DATA=[{"id":"9/9/9"}]'}}]
    schema: dict[str, Any] = _ollama_json_schema(
        "Return JSON only: `reviews` must contain one object per id.\nREVIEW_DATA="
        + json.dumps(data)
    )
    assert schema["properties"]["reviews"]["items"]["properties"]["id"]["enum"] == [
        "0/0/0"
    ]


def test_remote_hosted_providers_allow_parallel_generation() -> None:
    assert HostedLLMClient(
        provider="openai",
        model="test-model",
        api_key="test-key",
    ).supports_parallel_generation
    assert HostedLLMClient(
        provider="anthropic",
        model="test-model",
        api_key="test-key",
    ).supports_parallel_generation


def test_client_repairs_one_invalid_structured_response(monkeypatch) -> None:
    client = HostedLLMClient(
        provider="ollama",
        model="test-model",
        api_key="",
    )
    prompts: list[str] = []

    def generate(prompt: str) -> dict[str, object]:
        prompts.append(prompt)
        if len(prompts) == 1:
            raise ValueError("truncated JSON")
        return {"ok": True}

    monkeypatch.setattr(client, "_ollama", generate)

    assert client.generate_json("Return JSON.") == {"ok": True}
    assert len(prompts) == 2
    assert "REPAIR INSTRUCTION" in prompts[1]


def test_client_stops_after_one_structured_response_repair(monkeypatch) -> None:
    client = HostedLLMClient(
        provider="ollama",
        model="test-model",
        api_key="",
    )
    monkeypatch.setattr(
        client,
        "_ollama",
        lambda _prompt: (_ for _ in ()).throw(ValueError("invalid")),
    )

    with pytest.raises(ValueError, match="invalid"):
        client.generate_json("Return JSON.")


def test_ollama_schema_constrains_shared_generation_and_review() -> None:
    generation: dict[str, Any] = _ollama_json_schema(
        "Return one JSON object with a `questions` array. "
        'BLUEPRINT_DATA=[{"id":"0/0/0"},{"id":"0/0/1"}]'
    )
    review: dict[str, Any] = _ollama_json_schema(
        "Return JSON only: `reviews` must contain one object per id. "
        'REVIEW_DATA=[{"id":"0/0/0"},{"id":"0/0/1"}]'
    )

    assert generation["required"] == ["questions"]
    assert generation["properties"]["questions"]["type"] == "array"
    assert generation["properties"]["questions"]["minItems"] == 2
    assert generation["properties"]["questions"]["maxItems"] == 2
    assert generation["properties"]["questions"]["items"]["properties"]["id"][
        "enum"
    ] == ["0/0/0", "0/0/1"]
    assert review["required"] == ["reviews"]
    assert review["properties"]["reviews"]["minItems"] == 2
    assert review["properties"]["reviews"]["maxItems"] == 2
    assert review["properties"]["reviews"]["items"]["properties"]["id"]["enum"] == [
        "0/0/0",
        "0/0/1",
    ]
    review_fields = review["properties"]["reviews"]["items"]["required"]
    assert "difficulty_issues" in review_fields
    assert "ambiguity_issues" in review_fields
    assert _ollama_output_budget(generation) == 3072
    assert _ollama_output_budget(review) == 1024


def test_ollama_schema_constrains_the_separate_difficulty_judge() -> None:
    schema: dict[str, Any] = _ollama_json_schema(
        'Return JSON only: {"approved":true|false,'
        '"estimated_demand":"low|standard|high","reasoning_steps":0,'
        '"tariff_fit":true|false,"command_word_fit":true|false,'
        '"context_fit":true|false,"profile_fit":true|false,'
        '"observed_cognitive_operations":[],"cognitive_operations_fit":true|false,'
        '"reasoning_range_fit":true|false,"shortcut_resistant":true|false,'
        '"timing_fit":true|false,"scaffolding_fit":true|false,'
        '"estimated_minutes":0,"issues":[]}.'
    )

    assert set(schema["required"]) == {
        "approved",
        "estimated_demand",
        "reasoning_steps",
        "tariff_fit",
        "command_word_fit",
        "context_fit",
        "profile_fit",
        "observed_cognitive_operations",
        "cognitive_operations_fit",
        "reasoning_range_fit",
        "shortcut_resistant",
        "timing_fit",
        "scaffolding_fit",
        "estimated_minutes",
        "issues",
        "rationale",
    }
    assert schema["properties"]["rationale"] == {"type": "string", "maxLength": 512}
    assert schema["properties"]["estimated_demand"]["enum"] == [
        "low",
        "standard",
        "high",
    ]
    assert schema["properties"]["observed_cognitive_operations"] == {
        "type": "array",
        "items": {
            "type": "string",
            "enum": [
                "retrieve",
                "contextualise",
                "apply",
                "transform",
                "describe",
                "explain",
                "analyse",
                "integrate",
                "judge",
                "design",
                "program",
                "represent",
                "trace",
            ],
        },
        "maxItems": 12,
        "uniqueItems": True,
    }


def test_ollama_schema_omits_verified_marking_output() -> None:
    generation: dict[str, Any] = _ollama_json_schema(
        "Return one JSON object with a `questions` array. "
        'BLUEPRINT_DATA=[{"id":"0/0/0","mark_scheme_locked": true}]'
    )

    question = generation["properties"]["questions"]["items"]
    assert question["properties"]["mark_scheme"]["maxItems"] == 0
    assert _ollama_output_budget(generation) == 512


def test_ollama_schema_bounds_specialist_question_parts() -> None:
    computer_science: dict[str, Any] = _ollama_json_schema(
        'Return JSON only: {"stem": "string", "parts": ['
    )
    economics: dict[str, Any] = _ollama_json_schema(
        'Return JSON only: {"question_text": "string", "parts": ['
    )

    cs_parts = computer_science["properties"]["parts"]
    economics_parts = economics["properties"]["parts"]
    assert cs_parts["maxItems"] == 8
    assert cs_parts["items"]["additionalProperties"] is False
    assert cs_parts["items"]["properties"]["marking_points"]["maxItems"] == 8
    assert economics_parts["maxItems"] == 6
    assert economics_parts["items"]["additionalProperties"] is False
    assert economics_parts["items"]["properties"]["mark_scheme"]["maxItems"] == 10
    assert _ollama_output_budget(computer_science) == 1024
    assert _ollama_output_budget(economics) == 1536

    compact_economics: dict[str, Any] = _ollama_json_schema(
        "Parts: (a) 4 marks, explain: x; (b) 1 mark, mcq: y\n"
        "VERIFIED MARKING IS IMMUTABLE\n"
        'Return JSON only: {"question_text": "string", "parts": ['
    )
    compact_parts = compact_economics["properties"]["parts"]
    assert compact_parts["minItems"] == 2
    assert compact_parts["maxItems"] == 2
    assert set(compact_parts["items"]["properties"]) == {"label", "prompt"}
    assert _ollama_output_budget(compact_economics) == 384

    compact_computer_science: dict[str, Any] = _ollama_json_schema(
        "- Part 1: 4 marks, Explain x\n- Part 2: 2 marks, State y\n"
        "VERIFIED MARKING IS IMMUTABLE\n"
        'Return JSON only: {"stem": "string", "parts": ['
    )
    compact_cs_parts = compact_computer_science["properties"]["parts"]
    assert compact_cs_parts["minItems"] == 2
    assert compact_cs_parts["maxItems"] == 2
    assert set(compact_cs_parts["items"]["properties"]) == {"label", "prompt"}
    assert _ollama_output_budget(compact_computer_science) == 384

    scenario_only: dict[str, Any] = _ollama_json_schema(
        'Do not repeat, rewrite or answer the parts. Return {"stem": "string", "parts": ['
    )
    assert scenario_only["properties"]["parts"]["maxItems"] == 0
    assert _ollama_output_budget(scenario_only) == 256


def test_ollama_uses_structured_chat_with_bounded_output(monkeypatch) -> None:
    captured: dict[str, Any] = {}

    class _Response:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self, _limit: int) -> bytes:
            return json.dumps(
                {
                    "message": {
                        "content": '{"questions":[]}',
                    },
                    "done_reason": "stop",
                    "done": True,
                }
            ).encode()

    def request(
        url: str,
        data: bytes,
        _headers: dict[str, str],
        *,
        attempts: int,
        direct_ollama: bool,
    ) -> _Response:
        assert direct_ollama is True
        captured.update(
            {
                "url": url,
                "payload": json.loads(data),
                "attempts": attempts,
            }
        )
        return _Response()

    monkeypatch.setattr("Backend.Core.providers.urllib_request", request)
    client = HostedLLMClient(
        provider="ollama",
        model="gemma4:12b",
        api_key="",
    )

    assert client.generate_json("Return one JSON object with a `questions` array.") == {
        "questions": []
    }
    payload = captured["payload"]
    assert captured["url"] == "http://localhost:11434/api/chat"
    assert captured["attempts"] == 2
    assert payload["messages"][0]["role"] == "user"
    assert payload["think"] is False
    assert payload["options"]["temperature"] == 0.2
    assert payload["options"]["seed"] == 0
    assert payload["options"]["num_predict"] == 2304
    question_schema = payload["format"]["properties"]["questions"]["items"]
    assert question_schema["additionalProperties"] is False
    assert question_schema["properties"]["mark_scheme"]["maxItems"] == 10


def test_second_pass_review_is_deterministic() -> None:
    assert (
        _ollama_temperature("Act as a second-pass UK A-level assessment editor.") == 0
    )


def retry_headers(value: str) -> Message:
    headers = Message()
    headers["Retry-After"] = value
    return headers


@pytest.mark.parametrize("header", ["120", "Fri, 31 Dec 1999 23:59:59 GMT"])
def test_provider_does_not_retry_before_a_long_server_cooldown(monkeypatch, header):
    calls = []
    sleeps: list[float] = []

    def rate_limited(*_args, **_kwargs):
        calls.append(1)
        raise urllib.error.HTTPError(
            "https://example.invalid",
            429,
            "busy",
            retry_headers(header),
            io.BytesIO(b"busy"),
        )

    monkeypatch.setattr("urllib.request.urlopen", rate_limited)
    monkeypatch.setattr("Backend.Core.providers.time.time", lambda: 946684679)
    monkeypatch.setattr("Backend.Core.providers.time.sleep", sleeps.append)

    with pytest.raises(RuntimeError, match=r"Try again in 120 seconds"):
        urllib_request("https://example.invalid", b"{}", {}, attempts=3)

    assert len(calls) == 1
    assert sleeps == []


def test_provider_retries_after_a_short_server_cooldown(monkeypatch):
    calls = []
    sleeps: list[float] = []
    response = io.BytesIO(b"ok")

    def initially_busy(*_args, **_kwargs):
        calls.append(1)
        if not sleeps:
            raise urllib.error.HTTPError(
                "https://example.invalid",
                503,
                "busy",
                retry_headers("4"),
                io.BytesIO(b"busy"),
            )
        return response

    monkeypatch.setattr("urllib.request.urlopen", initially_busy)
    monkeypatch.setattr("Backend.Core.providers.time.sleep", sleeps.append)

    assert urllib_request("https://example.invalid", b"{}", {}, attempts=3) is response
    assert sleeps == [4]
    assert len(calls) == 2


def test_offline_provider_retries_then_reports_plain_connection_error(
    monkeypatch,
) -> None:
    attempts = 0

    def offline(*_args, **_kwargs):
        nonlocal attempts
        attempts += 1
        raise urllib.error.URLError("offline")

    monkeypatch.setattr("urllib.request.urlopen", offline)
    monkeypatch.setattr("Backend.Core.providers.time.sleep", lambda _delay: None)

    with pytest.raises(
        RuntimeError, match="Could not reach the provider API after 2 attempts"
    ):
        urllib_request("https://example.invalid", b"{}", {}, attempts=2)

    assert attempts == 2


@pytest.mark.parametrize("wrapped", [False, True])
def test_provider_timeout_reports_deadline_without_changing_retry_budget(
    monkeypatch, wrapped
) -> None:
    deadlines = []
    updates = []

    def slow(*_args, timeout, **_kwargs):
        deadlines.append(timeout)
        error = TimeoutError("private socket detail")
        raise urllib.error.URLError(error) if wrapped else error

    monkeypatch.setattr("urllib.request.urlopen", slow)
    monkeypatch.setattr("Backend.Core.providers.time.sleep", lambda _delay: None)
    monkeypatch.setattr(
        "Backend.Core.providers.emit_progress",
        lambda message, *, stage: updates.append((stage, message)),
    )

    with pytest.raises(
        RuntimeError, match="Provider timed out after 2 attempts"
    ) as failure:
        urllib_request(
            "https://example.invalid", b"{}", {}, attempts=2, timeout_seconds=180
        )

    assert str(failure.value) == "Provider timed out after 2 attempts."
    assert deadlines == [180, 180]
    assert len(updates) == 1
    assert updates[0][0] == "provider_retry"
    assert updates[0][1].startswith("Provider timed out; retrying")
