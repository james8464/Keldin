from __future__ import annotations

import json
import plistlib
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tools.live_generation_matrix import (
    APPLE_SYSTEM_MODEL,
    REGISTRY_PATH,
    _request_identity,
    _resumable_result,
    _runtime_sha256,
    _sha256,
    main,
    matrix_jobs,
    matrix_markdown,
    run_matrix,
    verify_release_matrix,
)
from tools.live_process import BackendRun


def test_runtime_digest_ignores_review_ledger_but_tracks_runtime(tmp_path, monkeypatch):
    monkeypatch.setattr("tools.live_generation_matrix.ROOT", tmp_path)
    (tmp_path / "bridge.py").write_text("# fixture")
    (tmp_path / "requirements-build.txt").write_text("fixture")
    resources = tmp_path / "Resources"
    resources.mkdir()
    ledger = resources / "implementation-audit-coverage.json"
    ledger.write_text("{}")
    before = _runtime_sha256()
    ledger.write_text('{"fixture": true}')
    assert _runtime_sha256() == before
    (resources / "generator-registry.json").write_text("{}")
    assert _runtime_sha256() != before


@pytest.mark.parametrize(
    "defect",
    [
        None,
        "preview",
        "missing",
        "stale",
        "mixed",
        "receipt",
        "edited",
        "seed",
        "different_base",
        "workers",
        "binary",
        "endpoint",
        "float_count",
        "summary",
        "timeout",
        "missing_files",
        "failed_process",
        "errors",
        "receipt_failure",
        "receipt_seed_type",
        "float_seed",
        "float_version",
        "blank_command",
    ],
)
def test_release_requires_all_current_live_routes_and_bound_receipts(
    tmp_path, monkeypatch, defect
):
    import tools.live_generation_matrix as matrix

    jobs = matrix_jobs(json.loads(REGISTRY_PATH.read_text()))
    rows: list[dict[str, Any]] = []
    for job in jobs:
        identity = {
            "version": 3,
            "job": job.id,
            "seed": 42 + job.seed_offset,
            "preview": False,
            "model": "fixture",
            "provider": "ollama",
            "runtime_sha256": "candidate",
            "executable_sha256": "b" * 64,
            "command": ["/test/backend"],
            "local_generation_workers": 1,
            "endpoint_sha256": "c" * 64,
            "model_digest": "sha256:" + "a" * 64,
            "expected_roles": list(job.expected_roles),
        }
        rows.append(
            {
                "id": job.id,
                "family_id": job.family_id,
                "backend_subject": job.backend_subject,
                "paper": job.paper,
                "seed": identity["seed"],
                "preview": False,
                "model": "fixture",
                "provider": "ollama",
                "model_digest": identity["model_digest"],
                "request_identity": identity,
                "status": "completed",
                "return_code": 0,
                "timed_out": False,
                "missing_roles": [],
                "missing_files": [],
                "errors": [],
                "passed": True,
                "generation_passed": True,
                "reference_demand_passed": True,
                "artifact_sha256": {"fixture": job.id},
            }
        )
    report = {
        "schema_version": 1,
        "preview": defect == "preview",
        "complete": True,
        "expected_jobs": len(jobs),
        "summary": {"papers": len(jobs), "passed": len(jobs), "failed": 0},
        "excluded_jobs": [],
        "results": rows,
        "model": "fixture",
        "provider": "ollama",
    }
    if defect == "missing":
        rows.pop()
    if defect == "stale":
        rows[0]["request_identity"]["runtime_sha256"] = "old"
    if defect == "mixed":
        rows[1]["request_identity"]["model_digest"] = rows[1]["model_digest"] = "b" * 64
    if defect == "seed":
        rows[0]["request_identity"].pop("seed")

    first = rows[0]
    identity = first["request_identity"]
    if defect == "different_base":
        first["seed"] = identity["seed"] = 123
    if defect == "float_seed":
        first["seed"] = float(first["seed"])
    if defect == "float_version":
        identity["version"] = 3.0
    if defect == "blank_command":
        identity["command"] = []
    if defect == "workers":
        identity["local_generation_workers"] = 2
    if defect == "binary":
        identity["executable_sha256"] = "d" * 64
    if defect == "endpoint":
        identity["endpoint_sha256"] = "e" * 64
    if defect == "float_count":
        report["expected_jobs"] = float(len(jobs))
    if defect == "summary":
        report["summary"] = {"passed": len(jobs) - 1, "failed": 1, "papers": len(jobs)}
    if defect == "timeout":
        first["timed_out"] = True
    if defect == "missing_files":
        first["missing_files"] = ["question_paper"]
    if defect == "failed_process":
        first["return_code"] = 1
    if defect == "errors":
        first["errors"] = ["failed review"]

    def retained(_path, *, request_identity):
        if defect == "receipt":
            return None
        row = next(row for row in rows if row["id"] == request_identity["job"])
        if defect == "receipt_seed_type":
            return {**row, "seed": float(row["seed"])}
        if defect == "receipt_failure":
            return {**row, "generation_passed": False}
        return {**row, "artifact_sha256": {}} if defect == "edited" else row

    monkeypatch.setattr(matrix, "_runtime_sha256", lambda: "candidate")
    monkeypatch.setattr(matrix, "_resumable_result", retained)
    path = tmp_path / "matrix-report.json"
    path.write_text(json.dumps(report))
    if defect is None:
        assert verify_release_matrix(path) == _sha256(path)
    else:
        with pytest.raises(ValueError):
            verify_release_matrix(path)


@pytest.mark.parametrize("resume", [False, True])
def test_fresh_live_attempt_does_not_inherit_failed_run_checkpoint(
    tmp_path, monkeypatch, resume
):
    attempts: list[Path] = []

    def incomplete_run(command, **_kwargs):
        output = Path(command[command.index("--output") + 1])
        checkpoint = output / ".keldin-checkpoints" / "accepted-item.json"
        assert not checkpoint.exists(), "A fresh attempt inherited a previous question"
        checkpoint.parent.mkdir()
        checkpoint.write_text('{"fixture":"retained item"}')
        attempts.append(checkpoint)
        return BackendRun(
            1, False, '{"type":"error","message":"fixture stop"}\n', "", 1000
        )

    monkeypatch.setattr("tools.live_generation_matrix.run_backend", incomplete_run)
    options = dict(
        output_root=tmp_path,
        command_prefix=["backend"],
        model="gemma4:12b",
        provider="ollama",
        ollama_url="http://localhost:11434",
        base_seed=42,
        timeout_seconds=30,
        dry_run=False,
    )
    job = jobs()[0]
    assert run_matrix([job], **options, resume=False)["summary"]["passed"] == 0
    assert run_matrix([job], **options, resume=resume)["summary"]["passed"] == 0
    assert len(attempts) == 2 and attempts[0] != attempts[1]
    assert attempts[0].read_text() == '{"fixture":"retained item"}'


def test_fresh_previews_use_distinct_attempts_and_resume_the_latest(
    tmp_path, monkeypatch
):
    job = jobs()[0]
    attempts: list[Path] = []

    def backend(command, *, run_dir, **_kwargs):
        attempt = Path(command[command.index("--output") + 1])
        assert attempt.parent == run_dir
        attempts.append(attempt)
        files = published_files(attempt, job, provider="ollama", preview=True)
        return BackendRun(0, False, file_event_stream(files), "", 1000)

    monkeypatch.setattr("tools.live_generation_matrix.run_backend", backend)
    arguments = dict(
        output_root=tmp_path,
        command_prefix=["backend"],
        model="",
        provider="ollama",
        ollama_url="http://localhost:11434",
        base_seed=42,
        timeout_seconds=30,
        dry_run=True,
    )
    first = run_matrix([job], resume=False, **arguments)["results"][0]
    second = run_matrix([job], resume=False, **arguments)["results"][0]
    assert len(attempts) == 2 and attempts[0] != attempts[1]
    for result, attempt in zip((first, second), attempts, strict=True):
        assert result["passed"]
        assert result["generation_attempt"] == attempt.name
        assert all(
            Path(path).parent == attempt
            and _sha256(Path(path)) == result["artifact_sha256"][role]
            for role, path in result["files"].items()
        )
    run_dir = attempts[0].parent
    stored = json.loads((run_dir / "matrix-result.json").read_text())
    assert stored["files"] == second["files"]
    assert _sha256(run_dir / "events.jsonl") == stored["events_sha256"]
    resumed = run_matrix([job], resume=True, **arguments)["results"][0]
    assert resumed["files"] == second["files"]
    assert resumed["run_origin"] == "retained_run"
    assert len(attempts) == 2


@pytest.mark.parametrize("drift", ["none", "request", "events", "artifact", "not_flat"])
def test_resume_verifies_legacy_flat_preview(tmp_path, drift):
    job = jobs()[0]
    request_identity = _request_identity(
        job,
        seed=42,
        model="",
        provider="ollama",
        ollama_url="http://localhost:11434",
        dry_run=True,
        command_prefix=["backend"],
        model_digest=None,
    )
    published_dir = tmp_path
    if drift == "not_flat":
        published_dir = tmp_path / "attempt-unbound"
        published_dir.mkdir()
    files = published_files(published_dir, job, provider="ollama", preview=True)
    events = tmp_path / "events.jsonl"
    events.write_text(file_event_stream(files), encoding="utf-8")
    result = {
        "passed": True,
        "family_id": job.family_id,
        "request_identity": request_identity,
        "generation_attempt": None,
        "files": files,
        "artifact_sha256": {role: _sha256(Path(path)) for role, path in files.items()},
        "events_sha256": _sha256(events),
    }
    retained = tmp_path / "matrix-result.json"
    retained.write_text(json.dumps(result), encoding="utf-8")
    if drift == "request":
        request_identity["seed"] += 1
    elif drift == "events":
        events.write_text("unrelated", encoding="utf-8")
    elif drift == "artifact":
        Path(files["question_paper"]).write_bytes(b"not the recorded file")
    resumed = _resumable_result(retained, request_identity=request_identity)
    assert (resumed is not None) == (drift == "none")


@pytest.mark.parametrize("schema_version", [2, 3])
def test_preview_matrix_receipt_keeps_fixture_and_catalogue_evidence_separate(
    tmp_path, monkeypatch, schema_version
):
    job = jobs()[0]

    def backend(command, **_kwargs):
        run_dir = Path(command[command.index("--output") + 1])
        extra = {
            "schema_version": schema_version,
            "evidence": {
                "qualification_levels"
                if schema_version == 2
                else "route_qualification": {
                    "visually_calibrated": True,
                    "empirically_calibrated": True,
                }
            },
        }
        if schema_version == 3:
            extra["evidence"]["artifact_checks"] = {
                "assessment_package": "passed",
                "live_authoring": "not_run",
            }
        files = published_files(run_dir, job, preview=True, extra=extra)
        return BackendRun(0, False, file_event_stream(files), "", 1000)

    monkeypatch.setattr("tools.live_generation_matrix.run_backend", backend)
    arguments = dict(
        output_root=tmp_path,
        command_prefix=["backend"],
        model="",
        provider="ollama",
        ollama_url="http://localhost:11434",
        base_seed=42,
        timeout_seconds=30,
        dry_run=True,
    )
    first = run_matrix([job], resume=False, **arguments)["results"][0]
    original = Path(first["qualification_manifest"]).read_bytes()
    gates = json.loads(original)["gate_results"]
    assert gates["pdf"] == "passed"
    assert gates["fixture_reference_demand"] == "passed"
    assert gates["reference_demand"] == "not_run"
    assert gates["visual"] == gates["student_calibration"] == "not_run"
    assert gates.get("live_authoring") == ("not_run" if schema_version == 3 else None)
    resumed = run_matrix([job], resume=True, **arguments)["results"][0]
    assert resumed["run_origin"] == "retained_run"
    assert Path(resumed["qualification_manifest"]).read_bytes() == original


@pytest.mark.parametrize(
    "observations, matched, missing, mismatched, state",
    [
        ([], 0, 0, 0, "missing"),
        (["matched", "missing"], 1, 1, 0, "incomplete"),
        (["matched", "mismatched"], 1, 0, 1, "mismatched"),
        (["matched", "matched"], 2, 0, 0, "matched"),
    ],
)
def test_hosted_matrix_preserves_actual_model_observations_without_qualifying(
    tmp_path, monkeypatch, observations, matched, missing, mismatched, state
):
    job = jobs()[0]
    evidence_events = [
        {
            "type": "progress",
            "stage": "provider_model_identity",
            "model_identity": {"provider": "openai", "status": status},
        }
        for status in observations
    ]

    def complete(command, **kwargs):
        assert kwargs["environment"] == {"KELDIN_MATRIX_HOSTED_MODEL_EVIDENCE": "1"}
        run_dir = Path(command[command.index("--output") + 1])
        files = published_files(run_dir, job, model="moving-alias", provider="openai")
        events = evidence_events + [
            {"type": "file", "role": role, "path": path} for role, path in files.items()
        ]
        return BackendRun(
            0, False, "\n".join(map(json.dumps, [*events, {"type": "done"}])), "", 1000
        )

    monkeypatch.setattr("tools.live_generation_matrix.run_backend", complete)
    inputs = dict(
        output_root=tmp_path,
        command_prefix=["backend"],
        model="moving-alias",
        provider="openai",
        ollama_url="http://localhost:11434",
        base_seed=42,
        timeout_seconds=30,
        dry_run=False,
    )
    result = run_matrix([job], **inputs, resume=False)["results"][0]
    assert result["passed"] is True
    expected = {
        "state": state,
        "responses_observed": len(observations),
        "responses_matched": matched,
        "responses_missing": missing,
        "responses_mismatched": mismatched,
        "origin": "current_run",
    }
    assert result["hosted_model_evidence"] == expected
    markdown = (tmp_path / "matrix-report.md").read_text()
    assert "Hosted model identity checks" in markdown
    assert "not a quality verdict" in markdown
    assert f"| {state} | current run |" in markdown

    # Resume trusts the bound event stream rather than a mutable result summary.
    result_path = Path(result["qualification_manifest"]).with_name("matrix-result.json")
    saved = json.loads(result_path.read_text())
    saved["hosted_model_evidence"] = {"state": "not-an-observation"}
    result_path.write_text(json.dumps(saved))
    monkeypatch.setattr(
        "tools.live_generation_matrix.run_backend",
        lambda *_args, **_kwargs: pytest.fail("A valid result should be reused"),
    )
    resumed = run_matrix([job], **inputs, resume=True)["results"][0]
    assert resumed["passed"] is True
    assert resumed["hosted_model_evidence"] == {**expected, "origin": "retained_run"}
    assert (
        json.loads(result_path.read_text())["hosted_model_evidence"]
        == resumed["hosted_model_evidence"]
    )


@pytest.mark.parametrize("provider,dry_run", [("ollama", False), ("openai", True)])
def test_non_hosted_evidence_is_removed_when_resuming(
    tmp_path, monkeypatch, provider, dry_run
):
    job = jobs()[0]

    def complete(command, **kwargs):
        assert kwargs["environment"] == {"KELDIN_MATRIX_HOSTED_MODEL_EVIDENCE": "0"}
        run_dir = Path(command[command.index("--output") + 1])
        files = published_files(run_dir, job, provider=provider, preview=dry_run)
        events = [
            {"type": "file", "role": role, "path": path} for role, path in files.items()
        ]
        return BackendRun(
            0, False, "\n".join(map(json.dumps, [*events, {"type": "done"}])), "", 1000
        )

    monkeypatch.setattr("tools.live_generation_matrix.run_backend", complete)
    arguments = dict(
        output_root=tmp_path,
        command_prefix=["backend"],
        model="gemma4:12b",
        provider=provider,
        ollama_url="http://localhost:11434",
        base_seed=42,
        timeout_seconds=30,
        dry_run=dry_run,
    )
    result = run_matrix([job], **arguments, resume=False)["results"][0]
    assert result["passed"] is True
    result_path = Path(result["qualification_manifest"]).with_name("matrix-result.json")
    result["hosted_model_evidence"] = {"state": "not-an-observation"}
    result_path.write_text(json.dumps(result))
    monkeypatch.setattr(
        "tools.live_generation_matrix.run_backend",
        lambda *_args, **_kwargs: pytest.fail("A valid result should be reused"),
    )
    resumed = run_matrix([job], **arguments, resume=True)["results"][0]
    assert resumed["passed"] is True
    assert "hosted_model_evidence" not in resumed
    assert "hosted_model_evidence" not in json.loads(result_path.read_text())
    assert (
        "Hosted model identity checks"
        not in (tmp_path / "matrix-report.md").read_text()
    )


@pytest.mark.parametrize(
    "terminal_events, expected",
    [
        ([{"type": "done"}], True),
        ([{"type": "progress"}, {"type": "done"}], True),
        ([{"type": "error", "message": "failed"}, {"type": "done"}], False),
        ([{"type": "done"}, {"type": "error", "message": "failed"}], False),
        ([{"type": "done"}, {"type": "progress"}], False),
        ([{"type": "done"}, {"type": "done"}], False),
        ([], False),
    ],
)
def test_matrix_requires_an_error_free_terminal_event_stream(
    tmp_path, monkeypatch, terminal_events, expected
):
    job = jobs()[0]

    def complete(command, **_kwargs):
        run_dir = Path(command[command.index("--output") + 1])
        files = published_files(run_dir, job)
        events = [
            {"type": "file", "role": role, "path": path} for role, path in files.items()
        ]
        return BackendRun(
            0, False, "\n".join(map(json.dumps, events + terminal_events)), "", 1000
        )

    monkeypatch.setattr("tools.live_generation_matrix.run_backend", complete)
    report = run_matrix(
        [job],
        output_root=tmp_path,
        command_prefix=["backend"],
        model="gemma4:12b",
        provider="ollama",
        ollama_url="http://localhost:11434",
        base_seed=42,
        timeout_seconds=30,
        dry_run=False,
        resume=False,
    )
    result = report["results"][0]
    assert result["passed"] is expected
    assert result["generation_passed"] is expected
    manifest = json.loads(Path(result["qualification_manifest"]).read_text())
    assert manifest["gate_results"]["generation"] == (
        "passed" if expected else "failed"
    )
    if not expected:
        assert result["errors"]

    # Old writers may have saved the contradictory stream as passing. Hashes alone
    # must not let that retained result bypass the current protocol checks.
    result["passed"] = True
    result["generation_passed"] = True
    result["errors"] = []
    path = tmp_path / job.backend_subject / f"paper-{job.paper}" / "matrix-result.json"
    path.write_text(json.dumps(result))
    resumed = _resumable_result(path, request_identity=result["request_identity"])
    assert (resumed is not None) is expected
    if expected:
        identity = result["request_identity"]
        for change in (
            {"generation_passed": False},
            {"reference_demand_passed": False},
            {"request_identity": {**identity, "seed": float(identity["seed"])}},
        ):
            path.write_text(json.dumps({**result, **change}))
            assert _resumable_result(path, request_identity=identity) is None


@pytest.fixture(autouse=True)
def model_identity(monkeypatch):
    monkeypatch.setattr(
        "tools.live_generation_matrix._model_digest", lambda *args: "model-digest"
    )


def request_identity(job, *, seed=42, model="gemma4:12b", preview=False):
    return _request_identity(
        job,
        seed=seed,
        model=model,
        provider="ollama",
        ollama_url="http://localhost:11434",
        dry_run=preview,
        command_prefix=["backend"],
        model_digest=None if preview else "model-digest",
    )


def jobs():
    return matrix_jobs(json.loads(REGISTRY_PATH.read_text(encoding="utf-8")))


@pytest.mark.parametrize("restricted_job", ["business_aqa:3", "computer_science_ocr:2"])
@pytest.mark.parametrize(
    ("provider", "dry_run", "expect_blocked"),
    [
        ("apple_intelligence", False, True),
        ("apple_intelligence", True, False),
        ("ollama", False, False),
    ],
)
def test_matrix_reports_unavailable_provider_routes_without_dispatch(
    tmp_path, monkeypatch, provider, dry_run, expect_blocked, restricted_job
):
    by_id = {job.id: job for job in jobs()}
    selected = [by_id[restricted_job], by_id["economics_aqa:2"]]
    commands = []

    def simulate(command, **_kwargs):
        commands.append(command)
        return BackendRun(1, False, "", "", 10)

    monkeypatch.setattr("tools.live_generation_matrix.run_backend", simulate)
    helper = tmp_path / "helper"
    helper.write_bytes(b"system helper fixture")
    monkeypatch.setattr(
        "tools.live_generation_matrix._packaged_apple_system_helper",
        lambda _path: helper,
    )

    report = run_matrix(
        selected,
        output_root=tmp_path,
        command_prefix=["backend"],
        model=APPLE_SYSTEM_MODEL if provider == "apple_intelligence" else "local-model",
        provider=provider,
        ollama_url="http://localhost:11434",
        base_seed=42,
        timeout_seconds=30,
        dry_run=dry_run,
        resume=False,
    )
    assert [
        (command[command.index("--subject") + 1], command[command.index("--paper") + 1])
        for command in commands
    ] == (
        []
        if expect_blocked
        else [tuple(restricted_job.split(":")), ("economics_aqa", "2")]
    )
    if commands:
        assert commands[-1][commands[-1].index("--seed") + 1] == str(
            42 + selected[-1].seed_offset
        )
    assert report["expected_jobs"] == (0 if expect_blocked else 2)
    assert report["excluded_jobs"] == (
        [restricted_job, "economics_aqa:2"] if expect_blocked else []
    )
    manifest = json.loads((tmp_path / "qualification-run-manifest.json").read_text())
    assert manifest["excluded_jobs"] == report["excluded_jobs"]
    assert manifest["complete"] is (not expect_blocked)
    assert report["complete"] is (not expect_blocked)
    assert report["summary"]["failed"] == report["expected_jobs"]
    if expect_blocked:
        subject, paper = restricted_job.split(":")
        assert restricted_job in matrix_markdown(report)
        assert not (tmp_path / subject / f"paper-{paper}").exists()
        assert not (tmp_path / "economics_aqa" / "paper-2").exists()


def file_event_stream(files: dict[str, str]) -> str:
    events = [
        {"type": "file", "role": role, "path": path} for role, path in files.items()
    ]
    return "\n".join(map(json.dumps, [*events, {"type": "done"}])) + "\n"


def published_files(
    run_dir,
    job,
    *,
    seed=42,
    model="gemma4:12b",
    provider="ollama",
    preview=False,
    demand=True,
    extra=None,
):
    import pymupdf

    files = {}
    outputs = {}
    for role in job.expected_roles:
        if role == "assessment_package":
            path = run_dir / f"{role}.json"
            assessment = (
                {}
                if demand is None
                else {
                    "reference_demand": {
                        "passed": demand,
                        "failed_checks": []
                        if demand
                        else ["mark_weighted_demand_distribution"],
                    }
                }
            )
            path.write_text(json.dumps(assessment), encoding="utf-8")
            pdf_validation = None
        else:
            path = run_dir / f"{role}.pdf"
            with pymupdf.open() as doc:
                doc.new_page().insert_text((70, 70), f"Practice {role}")
                doc.save(path)
            pdf_validation = {"pages": 1}
        files[role] = str(path)
        outputs[role] = dict(
            filename=path.name,
            bytes=path.stat().st_size,
            sha256=_sha256(path),
            pdf_validation=pdf_validation,
        )
    manifest = run_dir / "package.json"
    payload: dict[str, Any] = {
        "schema_version": 2,
        "generator": {"id": job.family_id, "version": "1.2.3"},
        "request": {
            "subject": job.backend_subject,
            "paper": job.paper,
            "seed": seed,
            "preview_mode": preview,
            "model": model,
            "provider": provider,
        },
        "outputs": outputs,
    }
    payload.update(extra or {})
    manifest.write_text(json.dumps(payload), encoding="utf-8")
    files["package_manifest"] = str(manifest)
    return files


@pytest.mark.parametrize(
    "defect", ["none", "seed", "preview", "digest", "not_pdf", "invalid_utf8"]
)
def test_matrix_qualifies_only_the_bound_published_pdfs(tmp_path, monkeypatch, defect):
    job = jobs()[0]

    def backend(command, **_kwargs):
        run_dir = Path(command[command.index("--output") + 1])
        files = published_files(run_dir, job)
        manifest = Path(files["package_manifest"])
        packet = json.loads(manifest.read_text())
        paper = Path(files["question_paper"])
        if defect == "seed":
            packet["request"]["seed"] = 43
        elif defect == "preview":
            packet["request"]["preview_mode"] = True
        elif defect == "digest":
            packet["outputs"]["question_paper"]["sha256"] = "0" * 64
        elif defect == "not_pdf":
            paper.write_text("Not a document.")
            packet["outputs"]["question_paper"].update(
                bytes=paper.stat().st_size, sha256=_sha256(paper)
            )
        if defect == "invalid_utf8":
            manifest.write_bytes(b"\xff")
        else:
            manifest.write_text(json.dumps(packet), encoding="utf-8")
        return BackendRun(0, False, file_event_stream(files), "", 1000)

    monkeypatch.setattr("tools.live_generation_matrix.run_backend", backend)
    report = run_matrix(
        [job],
        output_root=tmp_path,
        command_prefix=["backend"],
        model="gemma4:12b",
        provider="ollama",
        ollama_url="http://localhost:11434",
        base_seed=42,
        timeout_seconds=30,
        dry_run=False,
        resume=False,
    )
    result = report["results"][0]
    assert result["passed"] == (defect == "none")
    qualification = json.loads(Path(result["qualification_manifest"]).read_text())
    assert qualification["gate_results"]["pdf"] == (
        "passed" if defect == "none" else "failed"
    )
    # A retained result with the same file hashes still cannot promote a
    # mismatched publication manifest simply by calling itself passed.
    result.update(passed=True, generation_passed=True, errors=[])
    retained = Path(result["qualification_manifest"]).with_name("matrix-result.json")
    retained.write_text(json.dumps(result), encoding="utf-8")
    assert (
        _resumable_result(retained, request_identity=result["request_identity"])
        is not None
    ) is (defect == "none")


@pytest.mark.parametrize(
    "wrong_evidence",
    [
        "duplicate_role",
        "outside_job",
        "previous_attempt",
        "shared_file",
        "external_symlink",
    ],
)
def test_matrix_refuses_file_events_not_owned_by_this_job(
    tmp_path, monkeypatch, wrong_evidence
):
    job = jobs()[0]

    def complete(command, **_kwargs):
        run_dir = Path(command[command.index("--output") + 1])
        files = {}
        for role in (*job.expected_roles, "package_manifest"):
            path = run_dir / f"{role}.json"
            path.write_text(json.dumps({"reference_demand": {"passed": True}}))
            files[role] = str(path)
        if wrong_evidence == "duplicate_role":
            events = file_event_stream(files)
            return BackendRun(
                0, False, events.splitlines()[0] + "\n" + events, "", 1000
            )
        if wrong_evidence in {"outside_job", "previous_attempt", "external_symlink"}:
            if wrong_evidence == "previous_attempt":
                previous = run_dir.parent / "attempt-prior"
                previous.mkdir()
                other_paper = previous / "past-paper.json"
            else:
                other_paper = tmp_path / "past-paper.json"
            other_paper.write_text("{}", encoding="utf-8")
            if wrong_evidence == "external_symlink":
                alias = run_dir / "paper-alias.json"
                alias.symlink_to(other_paper)
                files["question_paper"] = str(alias)
            else:
                files["question_paper"] = str(other_paper)
        else:
            files["question_paper"] = files["mark_scheme"]
        return BackendRun(0, False, file_event_stream(files), "", 1000)

    monkeypatch.setattr("tools.live_generation_matrix.run_backend", complete)
    report = run_matrix(
        [job],
        output_root=tmp_path,
        command_prefix=["backend"],
        model="gemma4:12b",
        provider="ollama",
        ollama_url="http://localhost:11434",
        base_seed=42,
        timeout_seconds=30,
        dry_run=False,
        resume=False,
    )
    (result,) = report["results"]
    assert not result["generation_passed"]
    assert not result["passed"]
    assert result["errors"]


def test_live_matrix_is_derived_from_every_advertised_registry_paper() -> None:
    value = jobs()

    assert len(value) == 21
    assert [job.seed_offset for job in value] == list(range(21))
    assert len({job.id for job in value}) == 21
    assert {job.backend_subject for job in value} == {
        "accounting_aqa",
        "business_aqa",
        "computer_science",
        "computer_science_ocr",
        "economics",
        "economics_aqa",
        "economics_ocr",
    }
    assert all("assessment_package" in job.expected_roles for job in value)


@pytest.mark.parametrize("partial", [False, True])
def test_apple_system_matrix_uses_packaged_backend_and_system_model(
    tmp_path, monkeypatch, partial
):
    captured = {}

    def capture(jobs, **kwargs):
        captured.update(kwargs)
        assert len(jobs) == 21
        count = 10 if partial else len(jobs)
        return {
            "complete": not partial,
            "expected_jobs": count,
            "excluded_jobs": [job.id for job in jobs[count:]],
            "summary": {"papers": count, "passed": count, "failed": 0},
        }

    monkeypatch.setattr("tools.live_generation_matrix.run_matrix", capture)
    executable = apple_system_fixture(tmp_path)
    assert main(
        [
            "--output",
            str(tmp_path / "results"),
            "--provider",
            "apple_intelligence",
            "--backend-executable",
            str(executable),
        ]
    ) == (1 if partial else 0)
    assert captured["provider"] == "apple_intelligence"
    assert captured["model"] == "apple-system-on-device"
    assert captured["command_prefix"] == [str(executable.resolve())]
    assert not captured["resume"]


def apple_system_fixture(root):
    contents = root / "Keldin.app" / "Contents"
    backend = contents / "Resources" / "KeldinBackend" / "KeldinBackend"
    helper = contents / "Helpers" / "KeldinAppleIntelligence"
    for executable in (backend, helper):
        executable.parent.mkdir(parents=True)
        executable.touch()
        executable.chmod(0o700)
    return backend


def test_all_excluded_matrix_returns_failure_without_claiming_pass(
    tmp_path, monkeypatch
):
    def unexpected_dispatch(*args, **kwargs):
        pytest.fail("Excluded route reached generation")

    monkeypatch.setattr("tools.live_generation_matrix.run_backend", unexpected_dispatch)
    executable = apple_system_fixture(tmp_path)
    output = tmp_path / "results"
    assert (
        main(
            [
                "--output",
                str(output),
                "--provider",
                "apple_intelligence",
                "--backend-executable",
                str(executable),
                "--only",
                "business_aqa:3",
            ]
        )
        == 1
    )
    report = json.loads((output / "matrix-report.json").read_text())
    assert report["expected_jobs"] == 0
    assert report["excluded_jobs"] == ["business_aqa:3"]
    assert report["results"] == []
    assert report["complete"] is False
    manifest = json.loads((output / "qualification-run-manifest.json").read_text())
    assert manifest["complete"] is False
    markdown = (output / "matrix-report.md").read_text()
    assert "0/1 requested routes completed" in markdown
    assert "0/0" not in markdown
    assert "No papers ran" in markdown


def test_apple_system_identity_changes_when_bundled_helper_changes(tmp_path):
    backend = apple_system_fixture(tmp_path)
    helper = backend.parents[2] / "Helpers" / "KeldinAppleIntelligence"

    def identity():
        return _request_identity(
            jobs()[0],
            seed=42,
            model="apple-system-on-device",
            provider="apple_intelligence",
            ollama_url="http://localhost:11434",
            dry_run=False,
            command_prefix=[str(backend)],
            model_digest=None,
            runtime_sha256="source-fixture",
        )

    before = identity()
    assert before["apple_system_helper_sha256"] == _sha256(helper)
    assert before["model_digest"] is None
    helper.write_bytes(b"changed helper")
    assert identity() != before


@pytest.mark.parametrize(
    "reason", ["no_backend", "not_packaged", "no_helper", "wrong_model", "resume"]
)
def test_apple_system_matrix_rejects_invalid_requests_before_launch(
    tmp_path, monkeypatch, reason
):
    backend = apple_system_fixture(tmp_path)
    args = ["--output", str(tmp_path / "results"), "--provider", "apple_intelligence"]
    if reason == "not_packaged":
        backend = tmp_path / "KeldinBackend"
        backend.touch()
        backend.chmod(0o700)
    if reason != "no_backend":
        args.extend(["--backend-executable", str(backend)])
    if reason == "no_helper":
        (backend.parents[2] / "Helpers" / "KeldinAppleIntelligence").unlink()
    if reason == "wrong_model":
        args.extend(["--model", "different-model"])
    if reason == "resume":
        args.append("--resume")
    monkeypatch.setattr(
        "tools.live_generation_matrix.run_matrix",
        lambda *a, **kw: pytest.fail("must not launch"),
    )
    with pytest.raises(SystemExit) as error:
        main(args)
    assert error.value.code == 2
    assert not (tmp_path / "results").exists()


def test_matrix_refuses_to_launch_store_helper_outside_its_app(
    tmp_path, monkeypatch, capsys
):
    helper = apple_system_fixture(tmp_path)
    destination = tmp_path / "results"
    entitlements = plistlib.dumps(
        {"com.apple.security.app-sandbox": True, "com.apple.security.inherit": True}
    )

    def inspect(command, **kwargs):
        assert command == [
            "/usr/bin/codesign",
            "-d",
            "--entitlements",
            ":-",
            str(helper),
        ]
        return subprocess.CompletedProcess(command, 0, stdout=entitlements, stderr=b"")

    monkeypatch.setattr("tools.live_generation_matrix.sys.platform", "darwin")
    monkeypatch.setattr(subprocess, "run", inspect)
    monkeypatch.setattr(
        "tools.live_generation_matrix.run_matrix",
        lambda *a, **kw: pytest.fail("must not launch a Store helper directly"),
    )

    with pytest.raises(SystemExit) as error:
        main(
            [
                "--output",
                str(destination),
                "--dry-run",
                "--backend-executable",
                str(helper),
            ]
        )
    assert error.value.code == 2
    assert "Use a Direct-build backend" in capsys.readouterr().err
    assert not destination.exists()


def test_live_matrix_markdown_reports_failures_without_false_success() -> None:
    report = {
        "model": "test:model",
        "summary": {"papers": 1, "passed": 0, "failed": 1},
        "results": [
            {
                "family_id": "test/family",
                "paper": "1",
                "passed": False,
                "duration_seconds": 12.2,
                "errors": ["model rejected the schema"],
            }
        ],
    }

    rendered = matrix_markdown(report)
    assert "0/1 papers passed" in rendered
    assert "model rejected the schema" in rendered


def test_live_matrix_reports_backend_signal_exit_without_event_error(
    tmp_path: Path,
    monkeypatch,
) -> None:
    job = jobs()[0]

    def trapped(command, **_kwargs):
        return BackendRun(-5, False, "", "", 1000)

    monkeypatch.setattr("tools.live_generation_matrix.run_backend", trapped)

    report = run_matrix(
        [job],
        output_root=tmp_path,
        command_prefix=["backend"],
        model="gemma4:12b",
        provider="ollama",
        ollama_url="http://localhost:11434",
        base_seed=42,
        timeout_seconds=30,
        dry_run=False,
        resume=False,
    )

    errors = report["results"][0]["errors"]
    assert errors == ["backend terminated by signal SIGTRAP (5)"]
    assert "SIGTRAP" in (tmp_path / "matrix-report.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("demand_passed", [True, False, None])
def test_live_matrix_writes_per_paper_and_aggregate_qualification_manifests(
    tmp_path: Path,
    monkeypatch,
    demand_passed,
) -> None:
    job = jobs()[0]

    def complete(command, **_kwargs):
        run_dir = Path(command[command.index("--output") + 1])
        files = published_files(
            run_dir,
            job,
            demand=demand_passed,
            extra={
                "inputs": {
                    "assessment_schema": "assessment:v3",
                    "assessment_package_schema": 1,
                    "syllabus_sha256": "b" * 64,
                    "layout_profile_sha256": "c" * 64,
                }
            },
        )
        return BackendRun(0, False, file_event_stream(files), "", 1000)

    monkeypatch.setattr("tools.live_generation_matrix.run_backend", complete)

    report = run_matrix(
        [job],
        output_root=tmp_path,
        command_prefix=["backend"],
        model="gemma4:12b",
        provider="ollama",
        ollama_url="http://localhost:11434",
        base_seed=42,
        timeout_seconds=30,
        dry_run=False,
        resume=False,
    )

    result = report["results"][0]
    manifest_path = Path(result["qualification_manifest"])
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    aggregate = json.loads(
        (tmp_path / "qualification-run-manifest.json").read_text(encoding="utf-8")
    )

    assert manifest["generator_id"] == job.family_id
    assert manifest["paper_id"] == job.paper
    assert manifest["seed"] == 42
    assert manifest["model"]["name"] == "gemma4:12b"
    assert manifest["gate_results"]["generation"] == "passed"
    assert manifest["gate_results"]["reference_demand"] == (
        "passed" if demand_passed else "failed"
    )
    assert manifest["gate_results"]["visual"] == "not_run"
    assert {artifact["role"] for artifact in manifest["artifacts"]} == (
        set(job.expected_roles) | {"package_manifest"}
    )
    assert aggregate["paper_manifests"][0]["sha256"]
    assert aggregate["summary"] == {
        "papers": 1,
        "passed": int(bool(demand_passed)),
        "failed": int(not demand_passed),
    }
    if not demand_passed:
        assert result["errors"]


def test_resume_backfills_qualification_evidence_without_regenerating(
    tmp_path: Path,
    monkeypatch,
) -> None:
    job = jobs()[0]
    run_dir = tmp_path / job.backend_subject / f"paper-{job.paper}"
    run_dir.mkdir(parents=True)
    attempt = run_dir / "attempt-retained"
    attempt.mkdir()
    files = published_files(attempt, job, seed=99)
    (run_dir / "events.jsonl").write_text(file_event_stream(files), encoding="utf-8")
    previous = {
        "id": job.id,
        "family_id": job.family_id,
        "backend_subject": job.backend_subject,
        "paper": job.paper,
        "title": job.title,
        "detail": job.detail,
        "seed": 99,
        "model": "gemma4:12b",
        "provider": "ollama",
        "preview": False,
        "generation_attempt": attempt.name,
        "duration_seconds": 10,
        "return_code": 0,
        "timed_out": False,
        "passed": True,
        "missing_roles": [],
        "missing_files": [],
        "errors": [],
        "files": files,
        "request_identity": request_identity(job, seed=99),
        "artifact_sha256": {role: _sha256(Path(path)) for role, path in files.items()},
        "events_sha256": _sha256(run_dir / "events.jsonl"),
    }
    result_path = run_dir / "matrix-result.json"
    result_path.write_text(json.dumps(previous), encoding="utf-8")

    def unexpected_call(*_args, **_kwargs):
        raise AssertionError("resume regenerated an already passing paper")

    monkeypatch.setattr("tools.live_generation_matrix.run_backend", unexpected_call)

    report = run_matrix(
        [job],
        output_root=tmp_path,
        command_prefix=["backend"],
        model="gemma4:12b",
        provider="ollama",
        ollama_url="http://localhost:11434",
        base_seed=99,
        timeout_seconds=30,
        dry_run=False,
        resume=True,
    )

    manifest = Path(report["results"][0]["qualification_manifest"])
    assert manifest.is_file()
    assert report["results"][0]["run_origin"] == "retained_run"
    assert (tmp_path / "qualification-run-manifest.json").is_file()
    current_identity = previous["request_identity"].copy()
    previous["request_identity"]["version"] = 2
    result_path.write_text(json.dumps(previous), encoding="utf-8")
    assert _resumable_result(result_path, request_identity=current_identity) is None
    previous["request_identity"] = current_identity
    substituted = run_dir / "substituted.json"
    substituted.write_text("{}", encoding="utf-8")
    previous["files"]["question_paper"] = str(substituted)
    previous["artifact_sha256"]["question_paper"] = _sha256(substituted)
    result_path.write_text(json.dumps(previous), encoding="utf-8")
    assert (
        _resumable_result(result_path, request_identity=previous["request_identity"])
        is None
    )


@pytest.mark.parametrize(
    "change", ["none", "wrong_artifact", "manual_gate", "outside", "symlink"]
)
def test_resume_only_aggregates_current_automation_evidence(
    tmp_path, monkeypatch, change
):
    job = jobs()[0]
    output = tmp_path / "run"

    def backend(command, **_kwargs):
        run_dir = Path(command[command.index("--output") + 1])
        files = published_files(run_dir, job)
        return BackendRun(0, False, file_event_stream(files), "", 1000)

    monkeypatch.setattr("tools.live_generation_matrix.run_backend", backend)
    arguments = dict(
        output_root=output,
        command_prefix=["backend"],
        model="gemma4:12b",
        provider="ollama",
        ollama_url="http://localhost:11434",
        base_seed=42,
        timeout_seconds=30,
        dry_run=False,
    )
    first = run_matrix([job], resume=False, **arguments)["results"][0]
    assert first["passed"]
    manifest = Path(first["qualification_manifest"])
    original = manifest.read_bytes()
    payload = json.loads(original)
    if change == "wrong_artifact":
        payload["artifacts"][0]["sha256"] = "0" * 64
        manifest.write_text(json.dumps(payload))
    elif change == "manual_gate":
        payload["gate_results"]["visual"] = "passed"
        manifest.write_text(json.dumps(payload))
    elif change in {"outside", "symlink"}:
        unrelated = tmp_path / "unrelated.json"
        unrelated.write_bytes(original)
        if change == "outside":
            result_path = manifest.with_name("matrix-result.json")
            result = json.loads(result_path.read_bytes())
            result["qualification_manifest"] = str(unrelated)
            result_path.write_text(json.dumps(result))
        else:
            manifest.unlink()
            manifest.symlink_to(unrelated)
    old_evidence = manifest.read_bytes()

    def no_inference(*_args, **_kwargs):
        pytest.fail("verified paper should not regenerate because of stale evidence")

    monkeypatch.setattr("tools.live_generation_matrix.run_backend", no_inference)
    resumed = run_matrix([job], resume=True, **arguments)["results"][0]
    assert resumed["passed"]
    used = Path(resumed["qualification_manifest"])
    assert used.is_relative_to(manifest.parent)
    current = json.loads(used.read_bytes())
    original_payload = json.loads(original)
    assert current["artifacts"] == original_payload["artifacts"]
    assert current["gate_results"] == original_payload["gate_results"]
    assert current["evidence"] == original_payload["evidence"]
    aggregate = json.loads((output / "qualification-run-manifest.json").read_bytes())
    record = aggregate["paper_manifests"][0]
    assert output / record["path"] == used
    assert record["sha256"] == _sha256(used)
    if change in {"wrong_artifact", "manual_gate"}:
        assert any(
            path.read_bytes() == old_evidence
            for path in manifest.parent.glob("qualification-manifest*.json")
        ), "external review or stale evidence should remain recoverable"
    elif change in {"none", "outside"}:
        assert used.read_bytes() == original
    if change in {"outside", "symlink"}:
        assert unrelated.read_bytes() == original
    if change == "symlink":
        assert manifest.is_symlink() and used != manifest


def test_final_aggregate_does_not_reissue_an_edited_earlier_review(
    tmp_path, monkeypatch
):
    selected = jobs()[:2]
    earliest = (
        tmp_path
        / selected[0].backend_subject
        / f"paper-{selected[0].paper}"
        / "qualification-manifest.json"
    )

    def backend(command, **_kwargs):
        run_dir = Path(command[command.index("--output") + 1])
        paper = command[command.index("--paper") + 1]
        job = next(job for job in selected if job.paper == paper)
        if job is selected[1]:
            payload = json.loads(earliest.read_bytes())
            payload["gate_results"]["visual"] = "passed"
            earliest.write_text(json.dumps(payload))
        files = published_files(run_dir, job, seed=42 + job.seed_offset)
        return BackendRun(0, False, file_event_stream(files), "", 1000)

    monkeypatch.setattr("tools.live_generation_matrix.run_backend", backend)
    report = run_matrix(
        selected,
        output_root=tmp_path,
        command_prefix=["backend"],
        model="gemma4:12b",
        provider="ollama",
        ollama_url="http://localhost:11434",
        base_seed=42,
        timeout_seconds=30,
        dry_run=False,
        resume=False,
    )
    assert report["summary"]["passed"] == 2
    fresh = Path(report["results"][0]["qualification_manifest"])
    assert fresh.parent == earliest.parent and fresh != earliest
    assert json.loads(fresh.read_bytes())["gate_results"]["visual"] == "not_run"
    assert json.loads(earliest.read_bytes())["gate_results"]["visual"] == "passed"


@pytest.mark.parametrize("edited", [False, True])
def test_aggregate_only_indexes_the_original_failed_route_receipt(
    tmp_path, monkeypatch, edited
):
    first, second = jobs()[:2]
    original = (
        tmp_path
        / first.backend_subject
        / f"paper-{first.paper}"
        / "qualification-manifest.json"
    )

    def backend(command, **_kwargs):
        second_paper = command[command.index("--paper") + 1] == second.paper
        job = second if second_paper else first
        output = Path(command[command.index("--output") + 1])
        if second_paper and edited:
            receipt = json.loads(original.read_text())
            receipt["gate_results"]["visual"] = "passed"
            original.write_text(json.dumps(receipt))
        files = published_files(
            output, job, seed=42 + job.seed_offset, demand=second_paper
        )
        return BackendRun(0, False, file_event_stream(files), "", 1000)

    monkeypatch.setattr("tools.live_generation_matrix.run_backend", backend)
    report = run_matrix(
        [first, second],
        output_root=tmp_path,
        command_prefix=["backend"],
        model="gemma4:12b",
        provider="ollama",
        ollama_url="http://localhost:11434",
        base_seed=42,
        timeout_seconds=30,
        dry_run=False,
        resume=False,
    )
    assert report["summary"] == {"papers": 2, "passed": 1, "failed": 1}
    aggregate = json.loads((tmp_path / "qualification-run-manifest.json").read_text())
    indexed = {
        record["id"]: record["sha256"] for record in aggregate["paper_manifests"]
    }
    assert second.id in indexed
    expected = "passed" if edited else "not_run"
    assert json.loads(original.read_text())["gate_results"]["visual"] == expected
    if edited:
        assert first.id not in indexed
        assert aggregate["omitted_paper_manifests"] == [first.id]
    else:
        assert indexed[first.id] == _sha256(original)
        assert aggregate.get("omitted_paper_manifests", []) == []


@pytest.mark.parametrize(
    "changed", ["model", "seed", "preview", "runtime", "artifact", "role", "events"]
)
def test_resume_never_reuses_a_different_generation_request(
    tmp_path, monkeypatch, changed
):
    job = jobs()[0]
    run_dir = tmp_path / job.backend_subject / f"paper-{job.paper}"
    run_dir.mkdir(parents=True)
    attempt = run_dir / "attempt-retained"
    attempt.mkdir()
    files = published_files(attempt, job)
    events = run_dir / "events.jsonl"
    events.write_text(file_event_stream(files), encoding="utf-8")
    identity = request_identity(job)
    previous = {
        "id": job.id,
        "family_id": job.family_id,
        "paper": job.paper,
        "seed": 42,
        "model": "gemma4:12b",
        "provider": "ollama",
        "preview": False,
        "passed": True,
        "generation_attempt": attempt.name,
        "request_identity": identity,
        "files": files,
        "artifact_sha256": {role: _sha256(Path(path)) for role, path in files.items()},
        "events_sha256": _sha256(events),
        "errors": [],
        "duration_seconds": 1,
    }
    receipt = run_dir / "matrix-result.json"
    receipt.write_text(json.dumps(previous))
    assert _resumable_result(receipt, request_identity=identity) is not None

    if changed == "runtime":
        identity["runtime_sha256"] = "stale-source"
    elif changed == "artifact":
        Path(files["question_paper"]).write_text("modified after qualification")
    elif changed == "role":
        files.pop("question_paper")
    elif changed == "events":
        events.write_text('{"type":"progress"}\n')
    receipt.write_text(json.dumps(previous))
    monkeypatch.setattr(
        "tools.live_generation_matrix.run_backend",
        lambda command, **kwargs: BackendRun(1, False, "", "fresh attempt", 1000),
    )
    report = run_matrix(
        [job],
        output_root=tmp_path,
        command_prefix=["backend"],
        model="different:model" if changed == "model" else "gemma4:12b",
        provider="ollama",
        ollama_url="http://localhost:11434",
        base_seed=100 if changed == "seed" else 42,
        timeout_seconds=30,
        dry_run=changed == "preview",
        resume=True,
    )
    assert report["results"][0]["passed"] is False
    assert "fresh attempt" in report["results"][0]["errors"][0]


def test_matrix_persists_completed_routes_before_starting_the_next(
    tmp_path, monkeypatch
):
    selected = jobs()[:2]

    def fail(command, **kwargs):
        if command[command.index("--paper") + 1] == selected[1].paper:
            report = json.loads((tmp_path / "matrix-report.json").read_text())
            assert report["complete"] is False
            assert [item["id"] for item in report["results"]] == [selected[0].id]
        return BackendRun(1, False, "", "intentional fixture failure", 1000)

    monkeypatch.setattr("tools.live_generation_matrix.run_backend", fail)
    report = run_matrix(
        selected,
        output_root=tmp_path,
        command_prefix=["backend"],
        model="gemma4:12b",
        provider="ollama",
        ollama_url="http://localhost:11434",
        base_seed=42,
        timeout_seconds=30,
        dry_run=False,
        resume=False,
    )
    assert report["complete"] is True
    assert report["summary"]["failed"] == 2


def test_starting_a_retry_invalidates_old_success_before_launch(tmp_path, monkeypatch):
    job = jobs()[0]
    run_dir = tmp_path / job.backend_subject / f"paper-{job.paper}"
    run_dir.mkdir(parents=True)
    result_path = run_dir / "matrix-result.json"
    result_path.write_text(json.dumps({"passed": True}))
    report_path = tmp_path / "matrix-report.json"
    report_path.write_text(
        json.dumps({"complete": True, "results": [{"passed": True}]})
    )

    def check_state(command, **kwargs):
        assert json.loads(result_path.read_text())["passed"] is False
        assert json.loads(result_path.read_text())["status"] == "running"
        assert json.loads(report_path.read_text())["complete"] is False
        assert json.loads(report_path.read_text())["results"] == []
        return BackendRun(1, False, "", "fixture", 1000)

    monkeypatch.setattr("tools.live_generation_matrix.run_backend", check_state)
    run_matrix(
        [job],
        output_root=tmp_path,
        command_prefix=["backend"],
        model="gemma4:12b",
        provider="ollama",
        ollama_url="http://localhost:11434",
        base_seed=42,
        timeout_seconds=30,
        dry_run=False,
        resume=False,
    )


@pytest.mark.parametrize("interruption", [KeyboardInterrupt, SystemExit])
def test_interrupted_route_keeps_evidence_without_counting_a_verdict(
    tmp_path, monkeypatch, interruption
):
    selected = jobs()[:2]
    event = '{"type":"progress","stage":"authoring"}\n'

    def run(command, *, run_dir, **_kwargs):
        if command[command.index("--paper") + 1] == selected[0].paper:
            return BackendRun(1, False, "", "fixture failure", 1000)
        (run_dir / "events.jsonl").write_text(event)
        raise interruption(143)

    monkeypatch.setattr("tools.live_generation_matrix.run_backend", run)
    with pytest.raises(interruption):
        run_matrix(
            selected,
            output_root=tmp_path,
            command_prefix=["backend"],
            model="fixture",
            provider="ollama",
            ollama_url="http://127.0.0.1:1",
            base_seed=42,
            timeout_seconds=30,
            dry_run=True,
            resume=False,
        )

    job = selected[1]
    folder = tmp_path / job.backend_subject / f"paper-{job.paper}"
    result = json.loads((folder / "matrix-result.json").read_text())
    assert result["status"] == "interrupted"
    assert result["passed"] is False
    assert result["files"] == {}
    assert (folder / "events.jsonl").read_text() == event
    assert result["events_sha256"] == _sha256(folder / "events.jsonl")
    manifest = json.loads(Path(result["qualification_manifest"]).read_text())
    assert manifest["gate_results"]["generation"] == "not_run"
    assert manifest["evidence"][0]["sha256"] == result["events_sha256"]
    report = json.loads((tmp_path / "matrix-report.json").read_text())
    assert report["complete"] is False
    assert report["summary"] == {"papers": 1, "passed": 0, "failed": 1}


@pytest.mark.parametrize("drift", ["model", "runtime", "artifact", "unknown_model"])
def test_final_matrix_rechecks_earlier_evidence(tmp_path, monkeypatch, drift):
    selected = jobs()[:2]
    current = {
        "model": None if drift == "unknown_model" else "original-model",
        "runtime": "original-source",
    }
    first_question = []
    monkeypatch.setattr(
        "tools.live_generation_matrix._model_digest", lambda *args: current["model"]
    )
    monkeypatch.setattr(
        "tools.live_generation_matrix._runtime_sha256",
        lambda: current["runtime"],
        raising=False,
    )

    def complete(command, **kwargs):
        run_dir = Path(command[command.index("--output") + 1])
        paper = command[command.index("--paper") + 1]
        job = next(item for item in selected if item.paper == paper)
        files = published_files(run_dir, job, seed=42 + job.seed_offset)
        if job == selected[0]:
            first_question.append(Path(files["question_paper"]))
        if job == selected[1]:
            if drift == "model":
                current["model"] = "replacement-model"
            elif drift == "runtime":
                current["runtime"] = "changed-source"
            elif drift == "artifact":
                first_question[0].write_text("tampered")
        return BackendRun(0, False, file_event_stream(files), "", 1000)

    monkeypatch.setattr("tools.live_generation_matrix.run_backend", complete)
    report = run_matrix(
        selected,
        output_root=tmp_path,
        command_prefix=["backend"],
        model="gemma4:12b",
        provider="ollama",
        ollama_url="http://localhost:11434",
        base_seed=42,
        timeout_seconds=30,
        dry_run=False,
        resume=False,
    )
    assert report["complete"] is True
    assert report["results"][0]["passed"] is False
    assert report["results"][0]["errors"]


def test_mixed_provider_scope_cannot_display_a_complete_run():
    report = {
        "model": "fixture",
        "complete": True,
        "expected_jobs": 1,
        "excluded_jobs": ["subject:2"],
        "summary": {"papers": 1, "passed": 1, "failed": 0},
        "results": [
            {
                "family_id": "subject",
                "paper": "1",
                "passed": True,
                "duration_seconds": 1,
                "errors": [],
            }
        ],
    }
    rendered = matrix_markdown(report)
    assert "1/2 requested routes completed" in rendered
    assert "INCOMPLETE" in rendered
    assert "1/1 papers passed" not in rendered
    assert "subject:2" in rendered


def test_excluded_route_prevents_success_even_when_all_eligible_papers_pass(
    tmp_path, monkeypatch
):
    from dataclasses import replace

    eligible, other = jobs()[:2]
    blocked = replace(other, blocked_live_providers=("ollama",))
    monkeypatch.setattr(
        "tools.live_generation_matrix.matrix_jobs", lambda _: [eligible, blocked]
    )

    def backend(command, **_kwargs):
        assert command[command.index("--paper") + 1] == eligible.paper
        run_dir = Path(command[command.index("--output") + 1])
        return BackendRun(
            0, False, file_event_stream(published_files(run_dir, eligible)), "", 1000
        )

    monkeypatch.setattr("tools.live_generation_matrix.run_backend", backend)
    assert (
        main(["--output", str(tmp_path), "--model", "gemma4:12b", "--seed", "42"]) == 1
    )
    for name in ("matrix-report.json", "qualification-run-manifest.json"):
        run = json.loads((tmp_path / name).read_text())
        assert run["summary"] == {"papers": 1, "passed": 1, "failed": 0}
        assert run["excluded_jobs"] == [blocked.id]
        assert run["complete"] is False
    assert (
        "1/2 requested routes completed" in (tmp_path / "matrix-report.md").read_text()
    )
