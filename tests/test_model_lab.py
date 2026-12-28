from __future__ import annotations

import hashlib
import json
import sys
from collections import Counter
from types import SimpleNamespace

import pytest

from Backend.Core.generation_diagnostics import GenerationEvidenceError
from tools import model_lab as lab


@pytest.mark.parametrize(
    "subject,families", [("economics", 6), ("computer-science", 6), ("all", 12)]
)
def test_verified_examples_disjoint_and_balanced(tmp_path, subject, families):
    path = tmp_path / "exercises"
    manifest = lab.prepare(path, subject, 24, 42)
    assert sum(manifest["examples"].values()) == families * 24 * 2
    saved, folds = lab.checked_examples(path)
    assert saved == manifest
    assert folds == lab.build_examples(subject, 24, 42)
    seen: set[str] = set()
    for split, rows in folds.items():
        questions = Counter(e.question for e in rows)
        assert set(questions.values()) == {2}
        assert not seen.intersection(questions)
        seen.update(questions)
        assert {e.family for e in rows} <= set(lab.FOLDS[split])
        assert sum(e.valid for e in rows) == len(questions)
        assert len({e.prompt() for e in rows}) == len(rows)
        assert all(len(set(e.options)) == 4 for e in rows)
    other = lab.build_examples(subject, 1, 1993)
    held_out = {e.family for fold in ("valid", "test") for e in folds[fold]}
    assert not held_out.intersection(e.family for e in other["train"])


def test_refuse_new_hash_for_edited_dataset(tmp_path):
    folder = tmp_path / "data"
    manifest = lab.prepare(folder, "all", 1, 22)
    file = folder / "train.jsonl"
    file.write_bytes(file.read_bytes() + (folder / "test.jsonl").read_bytes())
    manifest["sha256"][file.name] = hashlib.sha256(file.read_bytes()).hexdigest()
    (folder / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="reproducible source"):
        lab.checked_examples(folder)
    with pytest.raises(FileExistsError):
        lab.prepare(folder, "all", 1, 22)


def test_check_independent_answers_and_generation_limits(monkeypatch):
    with pytest.raises(ValueError, match="independent numerical"):
        lab._check_numeric(
            "simple_expenditure_multiplier",
            {"marginal_propensity_to_consume": "0.8"},
            "0.2",
        )
    monkeypatch.setitem(lab.CIRCUITS, "nand_or", ("(A NAND B) OR C", "00000000"))
    with pytest.raises(ValueError, match="Boolean"):
        lab.build_examples("all", 1, 123)
    with pytest.raises(ValueError, match="1 to 24"):
        lab.build_examples("all", 25, 123)


def test_reviewer_reports_acceptance_separately_from_solving():
    examples = lab.build_examples("all", 2, 4)["test"]
    correct = {e.prompt(): {"answer": e.answer, "valid": e.valid} for e in examples}
    perfect = lab.score(examples, correct.__getitem__)
    assert perfect["answer_accuracy"] == perfect["joint_accuracy"] == 1
    assert perfect["false_accept_rate"] == 0
    assert perfect["invalid_proposals"] == 8
    trusting = lab.score(examples, lambda prompt: {**correct[prompt], "valid": True})
    assert trusting["answer_accuracy"] == 1
    assert trusting["joint_accuracy"] == 0.5
    assert trusting["false_accept_rate"] == 1
    malformed = lab.score(examples, lambda prompt: {"valid": True, "answer": 1})
    assert malformed["malformed"] == len(examples)
    assert malformed["joint_accuracy"] == 0
    assert malformed["false_accept_rate"] == 1


def test_provider_failures_are_not_treated_as_answers(monkeypatch):
    monkeypatch.setattr(lab, "_model_digest", lambda *args: "f" * 64)

    def unavailable(self, request, retries):
        raise GenerationEvidenceError(
            "insufficient context", details={"kind": "context_capacity"}
        )

    monkeypatch.setattr(lab.OllamaClient, "generate_request", unavailable)
    _, predict = lab._ollama("local:latest")
    with pytest.raises(GenerationEvidenceError):
        lab.score(lab.build_examples("all", 1, 42)["test"], predict)
    with pytest.raises(ValueError, match="cloud"):
        lab._ollama("example:cloud")


def test_evaluate_keeps_raw_outputs_private_and_checks_model_tag(monkeypatch, tmp_path):
    folder = tmp_path / "exercises"
    lab.prepare(folder, "all", 1, 42)
    monkeypatch.setattr(lab, "_model_digest", lambda *args: "f" * 64)

    def response(self, request, retries):
        assert request.output_budget == 64 and retries == 1
        return {"private": "raw output", "valid": True}

    monkeypatch.setattr(lab.OllamaClient, "generate_request", response)
    result = lab.evaluate(folder, "valid", ollama_model="local:latest")
    assert result["metrics"]["malformed"] == 4
    assert "raw output" not in json.dumps(result)
    with pytest.raises(ValueError, match="held-out"):
        lab.evaluate(folder, "train", ollama_model="local:latest")
    digests = iter(["a" * 64, "b" * 64])
    monkeypatch.setattr(lab, "_model_digest", lambda *args: next(digests))
    with pytest.raises(ValueError, match="changed during"):
        lab.evaluate(folder, "test", ollama_model="local:latest")


def test_mlx_refuses_unavailable_resources_before_hashing(monkeypatch, mlx_snapshot):
    from Backend.Core import ollama_admission

    monkeypatch.setattr(lab, "_model_digest", lambda *_: pytest.fail("hashed model"))
    monkeypatch.setattr(lab, "probe_mlx_runtime", lambda: lab.MLXRuntimeStatus.CRASHED)
    with pytest.raises(lab.MLXRuntimeError, match="stopped during startup"):
        lab._load_mlx(mlx_snapshot, {})
    monkeypatch.setattr(lab, "probe_mlx_runtime", lambda: pytest.fail("started MLX"))
    monkeypatch.setattr(ollama_admission, "_headroom_snapshot", lambda _: 0)
    with pytest.raises(ollama_admission.ResourceAdmissionError, match="headroom"):
        lab._load_mlx(mlx_snapshot, {})


class ReasoningTokenizer:
    has_chat_template = True

    @staticmethod
    def apply_chat_template(
        messages, *, tokenize, enable_thinking=True, add_generation_prompt=False
    ):
        assert not tokenize
        prefix = messages[0]["content"] + "<assistant>"
        if add_generation_prompt:
            return prefix if enable_thinking else prefix + "<think></think>"
        return prefix + "<think></think>" + messages[1]["content"] + "<end>"

    @staticmethod
    def encode(text, *, add_special_tokens):
        assert not add_special_tokens
        return list(text.encode())


def test_mlx_masks_exact_evaluation_prefix_and_rejects_truncation(monkeypatch):
    example = lab.build_examples("all", 1, 42)["train"][0]
    tokenizer = ReasoningTokenizer()
    data = lab._review_dataset([example], tokenizer, 512)
    tokens, offset = data.process(data[0])
    assert (
        bytes(tokens[offset:]).decode()
        == example.chat()["messages"][1]["content"] + "<end>"
    )

    def generate(_, __, *, prompt, **kwargs):
        assert prompt == tokens[:offset]
        return '{"answer": "A", "valid": true}'

    monkeypatch.setitem(sys.modules, "mlx_lm", SimpleNamespace(generate=generate))
    predict = lab._mlx_predictor(None, tokenizer)
    assert predict(example.prompt()) == {"answer": "A", "valid": True}
    with pytest.raises(ValueError, match="truncate"):
        lab._review_dataset([example], tokenizer, len(tokens) - 1)
    monkeypatch.setattr(lab, "_mlx_json_prompt", lambda *_: "different prefix")
    with pytest.raises(ValueError, match="does not align"):
        lab._review_dataset([example], tokenizer, 512)


def test_optional_trainer_never_receives_test_examples(monkeypatch, tmp_path):
    folder = tmp_path / "dataset"
    manifest = lab.prepare(folder, "economics", 2, 31)
    adapter = tmp_path / "trial"
    model = tmp_path / "model"
    model.mkdir()
    _, folds = lab.checked_examples(folder)

    def fit(args, _, training, validation):
        assert args.num_layers == 4 and args.iters == 2 and args.mask_prompt
        for data, split in [(training, "train"), (validation, "valid")]:
            assert [bytes(tokens).decode() for tokens, _ in data] == [
                ReasoningTokenizer.apply_chat_template(
                    e.chat()["messages"], tokenize=False
                )
                for e in folds[split]
            ]
        assert args.data == lab.VERSION
        (adapter / "adapters.safetensors").write_bytes(b"fixture")
        (adapter / "adapter_config.json").write_text("{}")

    monkeypatch.setitem(
        sys.modules, "mlx_lm.lora", SimpleNamespace(CONFIG_DEFAULTS={}, train_model=fit)
    )
    monkeypatch.setitem(
        sys.modules,
        "numpy",
        SimpleNamespace(random=SimpleNamespace(seed=lambda _: None)),
    )
    with monkeypatch.context() as scoped:
        scoped.setattr(
            lab,
            "_load_mlx",
            lambda *_: (
                "b" * 64,
                SimpleNamespace(layers=range(5)),
                ReasoningTokenizer(),
                None,
            ),
        )
        receipt = lab.train(folder, model, adapter, 2)
    assert receipt["dataset"] == manifest
    assert receipt["model_digest"] == "b" * 64
    monkeypatch.setattr(lab, "_model_digest", lambda *_: "b" * 64)
    monkeypatch.setattr(lab, "ensure_mlx_memory_capacity", lambda _: None)
    monkeypatch.setattr(lab, "probe_mlx_runtime", lambda: lab.MLXRuntimeStatus.READY)
    (adapter / "adapters.safetensors").write_bytes(b"changed")
    with pytest.raises(ValueError, match="differs"):
        lab._load_mlx(model, manifest, adapter)
    with pytest.raises(ValueError, match="outside"):
        lab.train(folder, model, model / "unsafe", 1)
