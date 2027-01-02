"""Reproducible, local-only training and held-out checks for answer reviewers.

Only generated exercises enter the lab. No PDFs, provider transcripts, student
responses, assessment packages or model-written answer keys are training input.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import statistics
import time
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from Backend.Core.generation_diagnostics import GenerationEvidenceError
from Backend.Core.generation_requests import GenerationRequest
from Backend.Core.mlx_setup import (
    MLXRuntimeError,
    MLXRuntimeStatus,
    ensure_mlx_memory_capacity,
    probe_mlx_runtime,
    resolve_local_mlx_model,
)
from Backend.Core.providers import OllamaClient, _mlx_json_prompt, parse_json_object
from Backend.Core.subjects.computer_science import truth_table
from Backend.Core.subjects.ocr_economics_choices import (
    CALCULATION_PLACES,
    CALCULATION_SLOTS,
    ocr_calculation_case,
    seeded_calculation_inputs,
)
from Backend.Core.subjects.selected_response import (
    selected_response_contract,
    solve_selected_response,
)
from tools.atomic_json import write_json_atomically
from tools.live_generation_matrix import _model_digest

VERSION = "answer-review-v1"
LETTERS = "ABCD"
LOCAL = "http://127.0.0.1:11434"
# A family always belongs to the same fold, even across different seeds.
# The two proposals for an exercise must stay together.
FOLDS = {
    "train": (
        "consumer_price_inflation",
        "exchange_purchase_cost",
        "unit_labour_cost_reduction",
        "and_or",
        "or_and",
        "xor_and",
    ),
    "valid": ("simple_expenditure_multiplier", "and_or_not"),
    "test": (
        "four_firm_concentration",
        "signed_cross_price_elasticity",
        "nand_or",
        "nor_xor",
    ),
}
ECON = {operation: topic for operation, topic in CALCULATION_SLOTS.values()}
# Independent expected outputs for inputs 000 through 111.
CIRCUITS = {
    "and_or": ("A AND (B OR C)", "00000111"),
    "or_and": ("(A OR B) AND C", "00010101"),
    "xor_and": ("(A XOR B) AND C", "00010100"),
    "and_or_not": ("A AND (B OR NOT C)", "00001011"),
    "nand_or": ("(A NAND B) OR C", "11111101"),
    "nor_xor": ("(A NOR B) XOR C", "10010101"),
}
SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string", "enum": list(LETTERS)},
        "valid": {"type": "boolean"},
    },
    "required": ["answer", "valid"],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class Example:
    family: str
    question: str
    options: tuple[str, ...]
    answer: str
    proposed: str
    method: str

    @property
    def valid(self) -> bool:
        return self.answer == self.proposed

    def prompt(self) -> str:
        choices = "\n".join(
            f"{letter}. {text}"
            for letter, text in zip(LETTERS, self.options, strict=True)
        )
        return (
            "Solve the question independently. Check the proposed answer. "
            "Return JSON with answer (the correct letter A, B, C or D) and "
            "valid (true only if the proposal is correct).\n"
            f"{self.question}\n{choices}\nProposed answer: {self.proposed}"
        )

    def chat(self) -> dict:
        return {
            "messages": [
                {"role": "user", "content": self.prompt()},
                {
                    "role": "assistant",
                    "content": json.dumps({"answer": self.answer, "valid": self.valid}),
                },
            ]
        }


def _check_numeric(family: str, data: dict[str, str], answer: str) -> None:
    # Independent exact-rational arithmetic and half-away-from-zero rounding.
    d = {key: Fraction(v) for key, v in data.items()}
    match family:
        case "consumer_price_inflation":
            value = (d["consumer_current"] / d["consumer_previous"] - 1) * 100
        case "exchange_purchase_cost":
            value = d["quantity"] * d["euro_price"] / d["euros_per_pound"]
        case "unit_labour_cost_reduction":
            value = (
                d["hourly_wage"] / d["before_output"]
                - d["hourly_wage"] / d["after_output"]
            )
        case "four_firm_concentration":
            value = (
                100
                * sum(d[k] for k in ("first", "second", "third", "fourth"))
                / d["total"]
            )
        case "signed_cross_price_elasticity":
            value = -d["demand_decrease_percent"] / d["price_increase_percent"]
        case "simple_expenditure_multiplier":
            value = 1 / (1 - d["marginal_propensity_to_consume"])
        case _:
            raise ValueError(f"No independent arithmetic check for {family}")
    scale = 10 ** CALCULATION_PLACES[family]
    units = int(abs(value) * scale + Fraction(1, 2))
    if Fraction(answer) * scale != (-units if value < 0 else units):
        raise ValueError(f"{family}: independent numerical check failed")


def _case(family: str, seed: int, rng: random.Random) -> tuple[str, list[str], str]:
    if family in ECON:
        data = seeded_calculation_inputs(family, seed)
        case = ocr_calculation_case(family, data)
        choices = list(case.choices)
        _check_numeric(family, data, choices[0])
        # Reproduce the app's one-mark check in a different option order.
        solved = solve_selected_response(
            {
                "kind": "multiple_choice",
                "marks": 1,
                "prompt": case.prompt,
                "choices": choices[::-1],
                "authoring_context": {
                    "selected_response_contract": selected_response_contract(
                        family, inputs={**data}
                    )
                },
            }
        )
        if not solved or solved["answer"] != choices[0]:
            raise ValueError(f"{family}: solver and exercise disagree")
        return case.prompt, choices, case.step

    expression, expected = CIRCUITS[family]
    rows = truth_table(expression, variables=("A", "B", "C"))
    actual = "".join(str(int(row["result"])) for row in rows)
    if actual != expected:
        raise ValueError(f"{family}: Boolean outputs disagree")
    indices = rng.sample(range(8), 4)
    inputs = ", ".join(f"{i:03b}" for i in indices)
    answer = "".join(expected[i] for i in indices)
    choices = [
        f"{int(answer, 2) ^ mask:04b}" for mask in (0, *rng.sample(range(1, 16), 3))
    ]
    question = (
        f"For X = {expression}, which four bits give X in order for ABC = {inputs}?"
    )
    return question, choices, f"For ABC in order from 000 to 111, X is {actual}."


def build_examples(
    subject: str, per_family: int, seed: int
) -> dict[str, list[Example]]:
    if subject not in {"all", "economics", "computer-science"} or type(seed) is not int:
        raise ValueError("invalid subject or seed")
    if type(per_family) is not int or not 1 <= per_family <= 24:
        raise ValueError("choose 1 to 24 different questions per family")
    seen: set[str] = set()
    folds: dict[str, list[Example]] = {}
    for split, families in FOLDS.items():
        examples: list[Example] = []
        for family in families:
            if subject != "all" and (family in ECON) != (subject == "economics"):
                continue
            rng = random.Random(f"{VERSION}:{seed}:{family}")
            count = 0
            for _ in range(1000):
                question, choices, method = _case(family, rng.getrandbits(63), rng)
                if len(set(choices)) != 4:
                    raise ValueError(f"{family}: ambiguous choices")
                if question in seen:
                    continue
                seen.add(question)
                correct = choices[0]
                rng.shuffle(choices)
                answer = LETTERS[choices.index(correct)]
                wrong = rng.choice(LETTERS.replace(answer, ""))
                for proposed in (answer, wrong):
                    examples.append(
                        Example(
                            family, question, tuple(choices), answer, proposed, method
                        )
                    )
                count += 1
                if count == per_family:
                    break
            else:
                raise ValueError(f"{family}: could not generate enough distinct tasks")
        random.Random(f"{seed}:{split}").shuffle(examples)
        folds[split] = examples
    return folds


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _files(
    subject: str, per_family: int, seed: int
) -> tuple[dict, dict[str, bytes], dict[str, list[Example]]]:
    folds = build_examples(subject, per_family, seed)
    files = {}
    keys = []
    for split, examples in folds.items():
        files[split + ".jsonl"] = "".join(
            json.dumps(e.chat(), ensure_ascii=False) + "\n" for e in examples
        ).encode()
        for i, example in enumerate(examples, 1):
            if example.family in ECON:
                topic, specification = ECON[example.family], "OCR H460"
            else:
                topic, specification = "Boolean algebra", "AQA 7517"
            keys.append(
                {
                    "split": split,
                    "line": i,
                    "family": example.family,
                    "topic": topic,
                    "specification": specification,
                    "question_sha256": _sha(example.question.encode()),
                    "method": example.method,
                    "marks": 1,
                    "type": "single choice",
                    "proposed": example.proposed,
                    "correct": example.answer,
                    "value": example.options[LETTERS.index(example.answer)],
                }
            )
    files["audit.jsonl"] = "".join(
        json.dumps(k, ensure_ascii=False) + "\n" for k in keys
    ).encode()
    manifest = {
        "version": VERSION,
        "source": "Keldin synthetic exercises only",
        "subject": subject,
        "per_family": per_family,
        "seed": seed,
        "examples": {k: len(v) for k, v in folds.items()},
        "sha256": {k: _sha(v) for k, v in files.items()},
    }
    return manifest, files, folds


def prepare(folder: Path, subject: str, per_family: int, seed: int) -> dict:
    manifest, files, _ = _files(subject, per_family, seed)
    folder.mkdir(parents=True, exist_ok=False)
    for key, data in files.items():
        (folder / key).write_bytes(data)
    write_json_atomically(folder / "manifest.json", manifest)
    return manifest


def checked_examples(folder: Path) -> tuple[dict, dict[str, list[Example]]]:
    # Regenerate all prompts from the fixed source. Neither user-supplied chat
    # text nor a forged hash in a manifest can enter model requests or training.
    saved = json.loads((folder / "manifest.json").read_text())
    manifest, files, folds = _files(
        saved["subject"], saved["per_family"], saved["seed"]
    )
    if saved != manifest or any(
        (folder / f).read_bytes() != data for f, data in files.items()
    ):
        raise ValueError("dataset differs from its reproducible source")
    return manifest, folds


def score(examples: list[Example], predict: Callable[[str], dict]) -> dict:
    counts: Counter[str] = Counter()
    families: defaultdict[str, Counter[str]] = defaultdict(Counter)
    latencies = []
    for e in examples:
        start = time.perf_counter()
        result = predict(e.prompt())
        latencies.append(time.perf_counter() - start)
        valid_shape = (
            isinstance(result, dict)
            and set(result) == {"valid", "answer"}
            and type(result["valid"]) is bool
            and result["answer"] in tuple(LETTERS)
        )
        accept = isinstance(result, dict) and result.get("valid") is True
        row = {
            "attempts": 1,
            "malformed": int(not valid_shape),
            "valid_proposals": int(e.valid),
            "invalid_proposals": int(not e.valid),
            "false_accepts": int(not e.valid and accept),
            "missed_valid": int(e.valid and not (valid_shape and accept)),
            "correct_answers": int(valid_shape and result["answer"] == e.answer),
            "correct_reviews": int(
                valid_shape and result["answer"] == e.answer and accept == e.valid
            ),
        }
        counts.update(row)
        families[e.family].update(row)
    if not counts["valid_proposals"] or not counts["invalid_proposals"]:
        raise ValueError("evaluation needs both correct and incorrect proposals")
    return {
        **counts,
        "by_family": dict(families),
        "answer_accuracy": counts["correct_answers"] / counts["attempts"],
        "joint_accuracy": counts["correct_reviews"] / counts["attempts"],
        "false_accept_rate": counts["false_accepts"] / counts["invalid_proposals"],
        "median_seconds": round(statistics.median(latencies), 4),
        "total_seconds": round(sum(latencies), 4),
    }


def _ollama(model: str):
    if "cloud" in model.lower():
        raise ValueError("cloud models are not supported")
    digest = _model_digest("ollama", model, LOCAL)
    if not digest:
        raise ValueError("choose a locally installed Ollama model using its exact tag")
    client = OllamaClient(LOCAL, model)

    def predict(prompt: str) -> dict:
        request = GenerationRequest(
            prompt, "review", SCHEMA, generation_seed=0, temperature=0, output_budget=64
        )
        try:
            return client.generate_request(request, retries=1)
        except GenerationEvidenceError as error:
            if error.details.get("kind") == "provider_structure":
                return {}
            raise

    return digest, predict


def _adapter_receipt(adapter: Path, manifest: dict, model_digest: str) -> dict:
    return {
        "model_digest": model_digest,
        "dataset": manifest,
        "adapter_sha256": _sha((adapter / "adapters.safetensors").read_bytes()),
        "config_sha256": _sha((adapter / "adapter_config.json").read_bytes()),
    }


def _load_mlx(path: Path, manifest: dict, adapter: Path | None = None):
    if not path.expanduser().is_dir():
        raise ValueError("use an installed local MLX directory")
    local = resolve_local_mlx_model(str(path))
    ensure_mlx_memory_capacity(local)
    status = probe_mlx_runtime()
    if status is not MLXRuntimeStatus.READY:
        raise MLXRuntimeError(status)
    digest = _model_digest("apple", local, LOCAL)
    if not digest:
        raise ValueError("could not identify the local MLX weights")
    receipt = None
    if adapter:
        receipt = _adapter_receipt(adapter, manifest, digest)
        if json.loads((adapter / "receipt.json").read_text()) != receipt:
            raise ValueError(
                "adapter, base model or dataset differs from the training run"
            )
    from mlx_lm import load

    loaded = load(
        local,
        tokenizer_config={"trust_remote_code": False, "local_files_only": True},
        adapter_path=str(adapter) if adapter else None,
    )
    if len(loaded) != 2:
        raise ValueError("Unexpected MLX model and tokenizer response")
    model, tokenizer = loaded
    if not tokenizer.has_chat_template:
        raise ValueError("the answer reviewer requires a model with a chat template")
    return digest, model, tokenizer, receipt


class _ReviewDataset(list):
    # MLX-LM's CacheDataset calls process on each row. Reuse the validated tokens.
    @staticmethod
    def process(row):
        return row


def _review_dataset(examples, tokenizer, limit):
    data = _ReviewDataset()
    for example in examples:
        messages = example.chat()["messages"]
        prompt = _mlx_json_prompt(tokenizer, messages[0]["content"])
        rendered = tokenizer.apply_chat_template(
            messages, tokenize=False, enable_thinking=False
        )
        # A hybrid model can insert reasoning markers between the user and
        # the answer. Mask exactly the prefix the evaluator supplies.
        completion = rendered[len(prompt) :]
        if not rendered.startswith(prompt) or not completion.lstrip().startswith(
            messages[1]["content"]
        ):
            raise ValueError(
                "chat template does not align the reviewer prompt and answer"
            )
        prefix = tokenizer.encode(prompt, add_special_tokens=False)
        tokens = prefix + tokenizer.encode(completion, add_special_tokens=False)
        if not 0 < len(prefix) < len(tokens) <= limit:
            raise ValueError(
                "training would truncate the answer or include an empty target"
            )
        data.append((tokens, len(prefix)))
    return data


def train(folder: Path, model_path: Path, output: Path, iterations: int) -> dict:
    if not 1 <= iterations <= 5000:
        raise ValueError("choose 1 to 5000 iterations")
    if output.exists() or any(
        output.resolve().is_relative_to(path.expanduser().resolve())
        for path in (folder, model_path)
    ):
        raise ValueError("choose a new adapter directory outside the dataset and model")
    manifest, folds = checked_examples(folder)
    digest, model, tokenizer, _ = _load_mlx(model_path, manifest)
    import numpy as np
    from mlx_lm.lora import CONFIG_DEFAULTS, train_model

    # The trainer never sees the held-out test fold, even via its data path.
    args = argparse.Namespace(
        **(
            CONFIG_DEFAULTS
            | dict(
                model=str(model_path.resolve()),
                data=VERSION,
                train=True,
                mask_prompt=True,
                num_layers=min(4, len(model.layers)),
                batch_size=1,
                iters=iterations,
                seed=manifest["seed"] % 2**32,
                steps_per_eval=min(50, iterations),
                steps_per_report=min(10, iterations),
                save_every=iterations,
                val_batches=-1,
                adapter_path=str(output),
                max_seq_length=512,
            )
        )
    )

    training = _review_dataset(folds["train"], tokenizer, args.max_seq_length)
    validation = _review_dataset(folds["valid"], tokenizer, args.max_seq_length)
    output.mkdir(parents=True, exist_ok=False)
    np.random.seed(args.seed)
    train_model(args, model, training, validation)
    receipt = _adapter_receipt(output, manifest, digest)
    write_json_atomically(output / "receipt.json", receipt)
    return receipt


def _mlx_predictor(model, tokenizer):
    from mlx_lm import generate

    def predict(prompt):
        result = generate(
            model,
            tokenizer,
            prompt=tokenizer.encode(
                _mlx_json_prompt(tokenizer, prompt), add_special_tokens=False
            ),
            max_tokens=64,
            verbose=False,
        )
        try:
            return parse_json_object(result)
        except ValueError:
            return {}

    return predict


def evaluate(
    folder: Path,
    split: str,
    *,
    ollama_model: str | None = None,
    mlx_model: Path | None = None,
    adapter: Path | None = None,
) -> dict:
    if split not in ("valid", "test") or bool(ollama_model) == bool(mlx_model):
        raise ValueError("choose a held-out split and one model")
    manifest, folds = checked_examples(folder)
    receipt = None
    if ollama_model:
        if adapter:
            raise ValueError("LoRA trials require an MLX model")
        digest, predict = _ollama(ollama_model)
        provider, name = "ollama", ollama_model
    else:
        if mlx_model is None:
            raise ValueError("Missing MLX model")
        digest, model, tokenizer, receipt = _load_mlx(mlx_model, manifest, adapter)
        predict = _mlx_predictor(model, tokenizer)
        provider, name = "apple", mlx_model.name
    metrics = score(folds[split], predict)
    if ollama_model and _model_digest("ollama", ollama_model, LOCAL) != digest:
        raise ValueError("the Ollama model changed during evaluation")
    return {
        "provider": provider,
        "model": name,
        "model_digest": digest,
        "adapter_sha256": receipt["adapter_sha256"] if receipt else None,
        "dataset": manifest,
        "split": split,
        "metrics": metrics,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("prepare")
    build.add_argument("folder", type=Path)
    build.add_argument(
        "--subject", choices=("all", "economics", "computer-science"), default="all"
    )
    build.add_argument("--per-family", type=int, default=8)
    build.add_argument("--seed", type=int, default=42)
    fit = commands.add_parser("train")
    fit.add_argument("folder", type=Path)
    fit.add_argument("--mlx-model", type=Path, required=True)
    fit.add_argument("--iterations", type=int, default=20)
    fit.add_argument("--output", type=Path, required=True)
    check = commands.add_parser("evaluate")
    check.add_argument("folder", type=Path)
    providers = check.add_mutually_exclusive_group(required=True)
    providers.add_argument("--mlx-model", type=Path)
    providers.add_argument("--ollama-model")
    check.add_argument("--adapter", type=Path)
    check.add_argument("--split", choices=("valid", "test"), default="test")
    check.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            result = prepare(args.folder, args.subject, args.per_family, args.seed)
        elif args.command == "train":
            result = train(args.folder, args.mlx_model, args.output, args.iterations)
        else:
            if args.output.exists():
                raise ValueError("choose a new evaluation report path")
            result = evaluate(
                args.folder,
                args.split,
                ollama_model=args.ollama_model,
                mlx_model=args.mlx_model,
                adapter=args.adapter,
            )
            write_json_atomically(args.output, result)
    except (
        ValueError,
        OSError,
        RuntimeError,
        ImportError,
        KeyError,
        TypeError,
    ) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
