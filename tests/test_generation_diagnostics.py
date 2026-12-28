from __future__ import annotations

import json
import stat
from argparse import Namespace
from dataclasses import replace

import pytest

from Backend.Core.generation import (
    _validate_request,
    _write_package_manifest,
    handle_generate,
)
from Backend.Core.generation_diagnostics import ProviderServiceUnavailable
from Backend.Core.generator_registry import generator_capability
from Backend.Core.independent_solver import (
    CanonicalSolution,
    require_solution_matches_scheme,
)
from tests.support.fixtures import OfflineAssessmentClient

RESTRICTED_APPLE_PAPERS = (
    ("accounting_aqa", "1"),
    ("accounting_aqa", "2"),
    ("business_aqa", "1"),
    ("business_aqa", "2"),
    ("business_aqa", "3"),
    ("computer_science", "1"),
    ("computer_science", "2"),
    ("computer_science", "bank-4.2"),
    ("computer_science", "bank-4.10"),
    ("computer_science", "bank-4.12"),
    ("computer_science_ocr", "1"),
    ("computer_science_ocr", "2"),
    ("economics_aqa", "1"),
    ("economics_aqa", "2"),
    ("economics_aqa", "3"),
    ("economics_ocr", "1"),
    ("economics_ocr", "2"),
    ("economics_ocr", "3"),
    ("economics", "1"),
    ("economics", "2"),
    ("economics", "3"),
)


@pytest.mark.parametrize("preview", [True, False])
def test_package_manifest_names_a_provider_only_for_live_output(tmp_path, preview):
    capability = generator_capability("business_aqa")
    request = Namespace(
        subject="business_aqa",
        paper="3",
        provider="ollama",
        model="fixture",
        seed=270135,
        dry_run=preview,
    )
    manifest = _write_package_manifest(
        args=request,
        capability=capability,
        paper=capability.paper_for("3"),
        staging_dir=tmp_path,
        paths={},
        pdf_validation={},
        assessment_validation={},
        novelty_validation={},
    )
    recorded = json.loads(manifest.read_text())["request"]
    assert recorded["preview_mode"] is preview
    assert (recorded["provider"], recorded["model"]) == (
        (None, None) if preview else ("ollama", "fixture")
    )


@pytest.mark.parametrize(("subject", "paper"), RESTRICTED_APPLE_PAPERS)
def test_blocked_live_papers_refuse_before_staging(
    subject, paper, tmp_path, monkeypatch, capsys
):
    def unexpected_provider(*args, **kwargs):
        pytest.fail("A blocked live route reached the generator")

    monkeypatch.setattr("Backend.Core.generation._invoke_plugin", unexpected_provider)
    request = Namespace(
        output=str(tmp_path),
        api_key="",
        model="apple-system-on-device",
        subject=subject,
        paper=paper,
        provider="apple_intelligence",
        dry_run=False,
        seed=270102,
    )
    assert handle_generate(request) == 2
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [(event["type"], event["code"]) for event in events] == [
        ("error", "invalid_request")
    ]
    assert "preview" in events[0]["message"].lower()
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    ("subject", "paper", "provider", "dry_run"),
    [
        ("computer_science", "2", "apple_intelligence", True),
        ("computer_science", "1", "apple_intelligence", True),
        ("computer_science", "1", "apple", False),
        ("computer_science", "2", "apple", False),
        ("computer_science", "2", "ollama", False),
        ("accounting_aqa", "1", "apple_intelligence", True),
        ("accounting_aqa", "2", "apple_intelligence", True),
        ("accounting_aqa", "1", "apple", False),
        ("accounting_aqa", "2", "ollama", False),
        ("accounting_aqa", "2", "openai", False),
    ],
)
def test_paper_provider_limit_does_not_change_other_routes(
    subject, paper, provider, dry_run
):
    request = Namespace(
        subject=subject,
        paper=paper,
        provider=provider,
        dry_run=dry_run,
        model="fixture",
        api_key="fixture",
    )
    assert _validate_request(request, generator_capability(subject)) is None


@pytest.mark.parametrize(("subject", "paper"), RESTRICTED_APPLE_PAPERS)
@pytest.mark.parametrize(
    ("provider", "dry_run"),
    [
        ("apple_intelligence", True),
        ("apple", False),
        ("ollama", False),
        ("openai", False),
        ("anthropic", False),
    ],
)
def test_apple_live_limit_preserves_previews_and_other_providers(
    subject, paper, provider, dry_run
):
    request = Namespace(
        subject=subject,
        paper=paper,
        provider=provider,
        dry_run=dry_run,
        model="fixture",
        api_key="fixture",
    )
    assert _validate_request(request, generator_capability(subject)) is None


@pytest.mark.parametrize(
    "code", ["apple_intelligence_rate_limited", "apple_intelligence_unavailable"]
)
def test_system_service_interruption_is_terminal_without_published_files(
    tmp_path, monkeypatch, capsys, code
):
    calls = []

    def refuse(*args, **kwargs):
        calls.append(True)
        raise ProviderServiceUnavailable(
            "System model temporarily unavailable.", code=code
        )

    monkeypatch.setattr("Backend.Core.generation._invoke_plugin", refuse)
    # Exercise the handler for a future qualified route, independent of the
    # current registry's temporary Apple Intelligence restrictions.
    capability = generator_capability("economics_aqa")
    qualified = replace(
        capability,
        paper_contracts={
            **capability.paper_contracts,
            "2": replace(capability.paper_for("2"), blocked_live_providers=()),
        },
    )
    monkeypatch.setattr(
        "Backend.Core.generation.generator_capability", lambda _: qualified
    )
    request = Namespace(
        subject="economics_aqa",
        paper="2",
        provider="apple_intelligence",
        model="apple-system-on-device",
        dry_run=False,
        output=str(tmp_path),
        api_key="",
        seed=270135,
    )
    assert handle_generate(request) == 1
    assert calls == [True]
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [(event["type"], event.get("code")) for event in events] == [("error", code)]
    assert all(
        path.parent == tmp_path / ".keldin-checkpoints" and path.suffix == ".lock"
        for path in tmp_path.rglob("*")
        if path.is_file()
    )


@pytest.mark.parametrize("sensor_unavailable", [False, True])
def test_local_memory_refusal_has_a_distinct_terminal_code(
    tmp_path, monkeypatch, capsys, sensor_unavailable
):
    from Backend.Core.ollama_admission import (
        LocalReadinessReason,
        ResourceAdmissionError,
    )

    def refuse(*args, **kwargs):
        raise ResourceAdmissionError(
            "Local memory preflight refused the request.",
            reason_code=LocalReadinessReason.MEMORY_SENSOR_UNAVAILABLE
            if sensor_unavailable
            else None,
        )

    monkeypatch.setattr("Backend.Core.generation._invoke_plugin", refuse)
    request = Namespace(
        output=str(tmp_path),
        api_key="",
        model="fixture",
        subject="economics",
        paper="1",
        provider="ollama",
        dry_run=False,
        seed=7,
    )
    assert handle_generate(request) == 1
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert events[-1]["type"] == "error"
    assert events[-1]["code"] == (
        "local_memory_sensor_unavailable"
        if sensor_unavailable
        else "local_memory_unavailable"
    )
    assert not any(event["type"] in {"done", "file"} for event in events)


def rejected_solution():
    solution = CanonicalSolution(
        item_id="graph-2",
        answer="A-B-F",
        steps=["Use the adjacency list."],
        response_slots=["route-in-order"],
        answer_slots={"route-in-order": "A-B-F"},
    )
    from Backend.Core.generation_diagnostics import GenerationEvidenceError

    with pytest.raises(GenerationEvidenceError) as raised:
        require_solution_matches_scheme(
            solution, {"closed_answers": {"route-in-order": ["A-C-F"]}}
        )
    return raised.value


def test_failed_solution_survives_staging_cleanup(tmp_path, monkeypatch, capsys):
    error = rejected_solution()

    def crash(*args, **kwargs):
        raise RuntimeError("Generation rejected") from error

    monkeypatch.setattr("Backend.Core.generation._invoke_plugin", crash)
    request = Namespace(
        output=str(tmp_path),
        api_key="private-api-key",
        model="test-model",
        subject="economics",
        paper="1",
        provider="ollama",
        dry_run=False,
        seed=7,
    )
    assert handle_generate(request) == 1
    event = json.loads(capsys.readouterr().out.splitlines()[-1])
    from pathlib import Path

    path = Path(event["diagnostic_path"])
    record = json.loads(path.read_text())
    assert record["details"]["answer_slots"] == {"route-in-order": "A-B-F"}
    assert record["details"]["item_id"] == "graph-2"
    assert record["details"]["issues"]
    assert "private-api-key" not in path.read_text()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert set(tmp_path.iterdir()) == {path.parent, tmp_path / ".keldin-checkpoints"}
    assert {entry.suffix for entry in (tmp_path / ".keldin-checkpoints").iterdir()} == {
        ".lock"
    }


def test_diagnostics_are_bounded_redacted_and_do_not_follow_symlinks(tmp_path):
    from Backend.Core.generation_diagnostics import (
        GenerationEvidenceError,
        save_failure_diagnostic,
    )

    error = GenerationEvidenceError(
        "not serialized", details={"answer": "secret" + "x" * 100_000}
    )
    for _ in range(23):
        path = save_failure_diagnostic(tmp_path, error, secrets=("secret",))
    assert path is not None
    assert path.stat().st_size < 32_768
    assert "secret" not in path.read_text()
    assert len(list(path.parent.glob("failure-*.json"))) == 20
    other = tmp_path / "other"
    other.mkdir()
    (other / ".keldin-diagnostics").symlink_to(path.parent, target_is_directory=True)
    assert save_failure_diagnostic(other, error) is None


def test_reconciliation_evidence_does_not_retain_open_text():
    solution = CanonicalSolution(
        item_id="open",
        answer="private source text",
        steps=["private source text"],
        mark_points=["private source text"],
    )
    from Backend.Core.generation_diagnostics import GenerationEvidenceError

    with pytest.raises(GenerationEvidenceError) as raised:
        require_solution_matches_scheme(solution, {})
    details = raised.value.details
    assert "private source text" not in json.dumps(details)
    assert len(details["answer_sha256"]) == 64


def test_tree_diagnostics_keep_only_finite_structural_values():
    from Backend.Core.independent_solver import solution_failure_evidence

    solution = CanonicalSolution(
        item_id="tree",
        answer="private explanation",
        answer_slots={
            "node-40-parent": "none",
            "node-40-side": "left",
            "node-20-parent": "40",
            "node-20-side": "private explanation",
        },
    )
    evidence = solution_failure_evidence(solution, [])
    assert evidence["answer_slots"] == {
        "node-40-parent": "none",
        "node-40-side": "left",
        "node-20-parent": "40",
    }
    assert "private explanation" not in json.dumps(evidence)


def test_exhausted_item_retries_preserve_original_evidence(monkeypatch):
    from Backend.Core.ai_assessment import GenerationPolicy, _generate_item_transaction
    from Backend.Core.generation_diagnostics import GenerationEvidenceError

    error = GenerationEvidenceError(
        "incomplete output", details={"kind": "provider_structure"}
    )

    class Client(OfflineAssessmentClient):
        provider = "ollama"

        def generate_json(self, prompt):
            raise error

    monkeypatch.setattr(
        "Backend.Core.ai_assessment._generation_prompt",
        lambda *args, **kwargs: "prompt",
    )
    from Backend.Core.assessment_prompts import AssessmentPromptTask
    from tests.test_assessment_checkpoints import paper_fixture

    paper, _, topics = paper_fixture()
    option = paper.sections[0].options[0]
    question = option.questions[0].model_copy(
        update={"number": "7", "kind": "explain", "authoring_context": {}}
    )
    task = AssessmentPromptTask((1, 1, 1), question, option, topics[0])
    with pytest.raises(RuntimeError) as raised:
        _generate_item_transaction(
            task,
            client=Client(),
            subject="Economics",
            seed=7,
            policy=GenerationPolicy(attempts=2),
            progress=None,
            accepted_prompts=[],
        )
    assert raised.value.__cause__ is error
