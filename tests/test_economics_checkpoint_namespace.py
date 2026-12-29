"""Versioned source admission must not migrate unrelated old recovery files."""

import hashlib
import importlib
import json
from argparse import Namespace
from contextlib import contextmanager
from dataclasses import replace

import pytest

from Backend.Core.ai_assessment import ASSESSMENT_REVIEW_VERSION
from Backend.Core.assessment_checkpoints import (
    AssessmentCheckpointStore,
    identity_for_blueprint,
)
from Backend.Core.generation import checkpoint_path_for_job, generator_capability
from Backend.Core.generator_registry import generator_subjects
from Backend.Core.legacy_migration import output_directory


@pytest.mark.parametrize(
    "old_version",
    [
        "assessment-review-v13-typed-numeric-evidence",
        "assessment-review-v14-single-rubric",
        "assessment-review-v32-printed-figures",
        "assessment-review-v33-review-evidence",
        "assessment-review-v34-printed-workload",
        "assessment-review-v35-source-dependent-review",
    ],
)
def test_editorial_rubric_revision_never_reuses_previous_accepted_items(
    tmp_path, monkeypatch, old_version
):
    args = request("economics_aqa")
    current_path = checkpoint_path_for_job(args, tmp_path)
    with monkeypatch.context() as older:
        older.setattr(
            "Backend.Core.generation.ASSESSMENT_REVIEW_VERSION",
            old_version,
        )
        previous_path = checkpoint_path_for_job(args, tmp_path)
    assert previous_path != current_path
    previous_path.parent.mkdir(parents=True, exist_ok=True)
    old_bytes = old_version.encode()
    previous_path.write_bytes(old_bytes)
    assert checkpoint_path_for_job(args, tmp_path) == current_path
    assert not current_path.exists()
    assert previous_path.read_bytes() == old_bytes


def test_aqa_computer_science_review_upgrade_keeps_old_checkpoint(tmp_path):
    args = request("computer_science")
    args.paper = "bank-4.2"
    original = historical_path(args, tmp_path)
    original.parent.mkdir(parents=True)
    original.write_bytes(b"old review evidence")
    current = checkpoint_path_for_job(args, tmp_path)

    assert current != original
    assert current.name.startswith("aqa-cs-weighted-trace-v3.")
    previous = current.with_name(
        current.name.replace("aqa-cs-weighted-trace-v3.", "aqa-cs-printed-source-v2.")
    )
    previous.write_bytes(b"previous source evidence")
    assert checkpoint_path_for_job(args, tmp_path) != previous
    assert previous.read_bytes() == b"previous source evidence"
    assert checkpoint_path_for_job(args, tmp_path) == current
    assert not current.exists()
    assert original.read_bytes() == b"old review evidence"


@pytest.mark.parametrize(
    "prior_version",
    [
        None,
        "aqa-economics-verified-workload-v3",
        "aqa-economics-verified-workload-v4",
        "aqa-economics-printed-choices-v5",
        "aqa-economics-section-review-v6",
        "aqa-economics-index-choices-v7",
        "aqa-economics-extract-data-v8",
        "aqa-economics-recall-v9",
        "aqa-economics-judgement-v10",
    ],
)
def test_aqa_economics_review_upgrade_keeps_old_checkpoint(tmp_path, prior_version):
    args = request("economics_aqa")
    original = historical_path(args, tmp_path, prior_version)
    if prior_version:
        original = original.with_name(f"{prior_version}.{original.name}")
    original.parent.mkdir(parents=True)
    original.write_bytes(b"old review evidence")

    current = checkpoint_path_for_job(args, tmp_path)

    assert current != original
    assert current.name.startswith("aqa-economics-diagram-review-v11.")
    assert not current.exists()
    assert original.read_bytes() == b"old review evidence"


@pytest.mark.parametrize(
    "prior_version",
    [
        None,
        "aqa-business-fiscal-review-v3",
        "aqa-business-case-credit-v4",
        "aqa-business-market-series-v5",
        "aqa-business-section-review-v6",
        "aqa-business-chart-review-v7",
        "aqa-business-recall-v8",
        "aqa-business-volume-v9",
        "aqa-business-research-v11",
    ],
)
def test_aqa_business_review_upgrade_keeps_old_checkpoint(tmp_path, prior_version):
    args = request("business_aqa")
    args.paper = "1"
    original = historical_path(args, tmp_path, prior_version)
    if prior_version:
        original = original.with_name(f"{prior_version}.{original.name}")
    original.parent.mkdir(parents=True)
    original.write_bytes(b"old review evidence")

    current = checkpoint_path_for_job(args, tmp_path)

    assert current != original
    assert current.name.startswith("aqa-business-forecast-v12.")
    assert not current.exists()
    assert original.read_bytes() == b"old review evidence"


@pytest.mark.parametrize(
    "prior_version",
    [
        None,
        "ocr-economics-extract-review-v5",
        "ocr-economics-percentage-review-v6",
        "ocr-economics-printed-choices-v7",
        "ocr-economics-section-review-v8",
        "ocr-economics-extract-text-v9",
        "ocr-economics-recall-v10",
    ],
)
def test_ocr_economics_review_upgrade_keeps_old_checkpoint(tmp_path, prior_version):
    args = request("economics_ocr")
    original = historical_path(args, tmp_path, prior_version)
    if prior_version:
        original = original.with_name(f"{prior_version}.{original.name}")
    original.parent.mkdir(parents=True)
    original.write_bytes(b"old review evidence")
    current = checkpoint_path_for_job(args, tmp_path)
    assert current != original and not current.exists()
    assert current.name.startswith("ocr-economics-diagram-credit-v11.")
    assert original.read_bytes() == b"old review evidence"


@pytest.mark.parametrize(
    "prior_version",
    [
        None,
        "aqa-accounting-verified-choice-v1",
        "aqa-accounting-distinct-choices-v2",
        "aqa-accounting-client-decisions-v3",
        "aqa-accounting-workload-v4",
        "aqa-accounting-amounts-v5",
    ],
)
def test_aqa_accounting_review_upgrade_keeps_old_checkpoint(tmp_path, prior_version):
    args = request("accounting_aqa")
    original = historical_path(args, tmp_path, prior_version)
    if prior_version:
        original = original.with_name(f"{prior_version}.{original.name}")
    original.parent.mkdir(parents=True)
    original.write_bytes(b"old review evidence")
    current = checkpoint_path_for_job(args, tmp_path)

    assert current != original
    assert current.name.startswith("aqa-accounting-citations-v6.")
    assert not current.exists()
    assert original.read_bytes() == b"old review evidence"


def test_ocr_recall_upgrade_keeps_the_original_checkpoint(tmp_path):
    args = request("computer_science_ocr")
    original = historical_path(args, tmp_path)
    original.parent.mkdir(parents=True)
    original.write_bytes(b"prior recall evidence")

    current = checkpoint_path_for_job(args, tmp_path)

    assert current.name.startswith("ocr-cs-recall-v9.")
    assert not current.exists()
    assert original.read_bytes() == b"prior recall evidence"


def request(subject="economics"):
    return Namespace(
        subject=subject,
        paper="2",
        seed=270100,
        provider="ollama",
        model="owned-no-model",
    )


def historical_path(args, output, source_version=None):
    identity = {
        "assessment_review_version": ASSESSMENT_REVIEW_VERSION,
        "subject": args.subject,
        "paper": args.paper,
        "seed": args.seed,
        "provider": args.provider,
        "model": args.model,
    }
    if source_version is not None:
        key = {
            "accounting_aqa": "aqa_accounting_source_binding_version",
            "business_aqa": "aqa_business_source_binding_version",
            "economics_aqa": "aqa_economics_source_binding_version",
            "economics_ocr": "ocr_economics_extract_source_binding_version",
        }.get(args.subject, "economics_source_binding_version")
        identity[key] = source_version
    digest = hashlib.sha256(
        json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()[:20]
    return (
        output_directory(output, ".keldin-checkpoints")
        / f"{args.subject}-paper-{args.paper}-{digest}.json"
    )


@pytest.mark.parametrize(
    "prior_version",
    [
        None,
        "edexcel-instance-v2",
        "edexcel-declared-inputs-v1",
        "edexcel-contrast-order-v2",
        "edexcel-case-figures-v3",
        "edexcel-source-retries-v4",
        "edexcel-compact-credit-v5",
        "edexcel-open-effects-v6",
        "edexcel-neutral-effects-v7",
        "edexcel-source-paragraphs-v8",
        "edexcel-chart-tasks-v9",
    ],
)
def test_new_economics_namespace_preserves_old_bytes_and_explicit_replay(
    tmp_path, prior_version
):
    args = request()
    old_path, new_path = (
        historical_path(args, tmp_path, source_version=prior_version),
        checkpoint_path_for_job(args, tmp_path),
    )
    assert new_path != old_path
    if prior_version is not None:
        old_path = old_path.with_name(f"{prior_version}.{old_path.name}")
    current_version = "edexcel-source-checks-v10"
    marked = historical_path(args, tmp_path, source_version=current_version)
    assert new_path == marked.with_name(f"{current_version}.{marked.name}")
    options = {
        "provider": args.provider,
        "model": args.model,
        "prompt_version": "owned-stable-policy",
    }
    old = identity_for_blueprint(
        {
            "paper_id": "paper_2",
            "seed": args.seed,
            "recovery_namespace": prior_version or "unversioned",
        },
        **options,
    )
    new = identity_for_blueprint(
        {
            "paper_id": "paper_2",
            "seed": args.seed,
            "recovery_namespace": current_version,
        },
        **options,
    )
    AssessmentCheckpointStore(old_path, old).save_payload(
        "owned-accepted", {"sentinel": "preserved"}
    )
    before = old_path.read_bytes()
    current = AssessmentCheckpointStore(new_path, new)
    assert current.load_payload("owned-accepted") is None
    current.save_payload("new-owned", {"source_version": "v2"})
    assert old_path.read_bytes() == before
    retained = AssessmentCheckpointStore(old_path, old)
    assert retained.load_payload("owned-accepted") == {"sentinel": "preserved"}
    assert old_path.read_bytes() == before


@pytest.mark.parametrize("subject", generator_subjects())
def test_unversioned_checkpoint_paths_are_byte_identical(subject, tmp_path):
    legacy = replace(generator_capability(subject), checkpoint_namespace=None)
    for provider, model in [("ollama", "owned-local"), ("openai", "owned-hosted")]:
        for paper in ["1", "2", "3"]:
            args = request(subject)
            args.provider, args.model, args.paper = provider, model, paper
            original = historical_path(args, tmp_path)
            assert (
                checkpoint_path_for_job(args, tmp_path, capability=legacy) == original
            )
            current = checkpoint_path_for_job(args, tmp_path)
            assert (current == original) is (
                generator_capability(subject).checkpoint_namespace is None
            )


@pytest.mark.parametrize("module_name", ["pastpapergen.cli", "keldin_edexcel.cli"])
@pytest.mark.parametrize("already_namespaced", [False, True])
@pytest.mark.parametrize("outcome", ["success", "failure", "cancel"])
@pytest.mark.parametrize("filename", ["retained.json", "no-extension"])
def test_explicit_package_checkpoint_path_is_versioned_once(
    module_name, already_namespaced, outcome, filename, tmp_path, monkeypatch
):
    from Backend.Core.document_publication import GenerationCancelled

    implementation = importlib.import_module("pastpapergen.cli")
    facade = importlib.import_module(module_name)
    received = []

    def run(*_args, **kwargs):
        received.append(kwargs)
        if outcome == "failure":
            raise RuntimeError("owned failure")
        if outcome == "cancel":
            raise GenerationCancelled
        return {}

    monkeypatch.setattr(implementation, "run_family_adapter", run)
    old_path = tmp_path / filename
    current_path = tmp_path / ("edexcel-source-checks-v10." + filename)
    supplied = current_path if already_namespaced else old_path
    old_path.write_bytes(b"owned legacy recovery sentinel")

    def invoke():
        return facade.generate_package(
            paper="2",
            syllabus_path=tmp_path / "owned.json",
            output_dir=tmp_path,
            seed=270100,
            model="owned-no-model",
            ollama_url="http://invalid.example",
            dry_run=False,
            checkpoint_path=supplied,
        )

    if outcome == "success":
        invoke()
    else:
        with pytest.raises(
            RuntimeError if outcome == "failure" else GenerationCancelled
        ):
            invoke()
    assert received[0]["checkpoint_path"] == current_path
    assert old_path.read_bytes() == b"owned legacy recovery sentinel"


@pytest.mark.parametrize("module_name", ["pastpapergen.cli", "keldin_edexcel.cli"])
def test_cli_default_uses_no_checkpoint_file(module_name, tmp_path, monkeypatch):
    implementation = importlib.import_module("pastpapergen.cli")
    facade = importlib.import_module(module_name)
    received = []

    def record_received(*_args, **kwargs):
        received.append(kwargs)
        return {
            "question_paper": tmp_path / "qp.pdf",
            "source_booklet": tmp_path / "source.pdf",
            "mark_scheme": tmp_path / "ms.pdf",
        }

    monkeypatch.setattr(
        implementation,
        "run_family_adapter",
        record_received,
    )
    assert (
        facade.main(
            ["--paper", "2", "--seed", "270100", "--out", str(tmp_path), "--dry-run"]
        )
        == 0
    )
    assert received[0]["checkpoint_path"] is None


def test_bridge_lease_plugin_receipt_and_retirement_share_final_namespace(
    tmp_path, monkeypatch
):
    from Backend.Core import generation

    args = request()
    args.output, args.api_key, args.dry_run = str(tmp_path), "", False
    expected = checkpoint_path_for_job(args, tmp_path)
    seen = []

    @contextmanager
    def lease(path):
        seen.append(("lease", path))
        yield

    def invoke(*_args, checkpoint_path):
        seen.append(("plugin", checkpoint_path))
        return {}

    def receipt(path):
        seen.append(("receipt", path))
        return "owned-receipt"

    def retire(path, value):
        assert value == "owned-receipt"
        seen.append(("retire", path))
        return True

    monkeypatch.setattr(generation, "checkpoint_job_lease", lease)
    monkeypatch.setattr(generation, "_invoke_plugin", invoke)
    monkeypatch.setattr(
        generation, "finalize_generated_documents", lambda **_kwargs: {}
    )
    monkeypatch.setattr(generation, "checkpoint_receipt", receipt)
    monkeypatch.setattr(generation, "retire_checkpoint", retire)
    assert generation.handle_generate(args) == 0
    assert seen == [
        (name, expected) for name in ("lease", "plugin", "receipt", "retire")
    ]
