# Run the configured generation matrix and retain per-job qualification evidence.

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import plistlib
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from xml.parsers.expat import ExpatError

# Support direct script execution as well as `python -m tools.<name>`.
if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from Backend.Core.apple_intelligence import (
    HELPER_NAME as APPLE_SYSTEM_HELPER,
)
from Backend.Core.apple_intelligence import MODEL as APPLE_SYSTEM_MODEL
from Backend.Core.events import BACKEND_VERSION
from Backend.Core.model_recommendations import default_ollama_model
from Backend.Core.qualification.manifest import (
    ArtifactEvidence,
    EvidenceRecord,
    GateState,
    ModelIdentity,
    QualificationManifest,
    VersionIdentity,
)
from tools.atomic_json import write_json_atomically
from tools.live_process import run_backend

ROOT = Path(__file__).resolve().parents[1]
REGISTRY_PATH = ROOT / "Resources" / "generator-registry.json"
PDF_ROLES = frozenset(
    {
        "question_paper",
        "mark_scheme",
        "source_booklet",
        "preliminary_material",
        "electronic_answer_document",
    }
)


@dataclass(frozen=True)
class MatrixJob:
    seed_offset: int
    family_id: str
    backend_subject: str
    paper: str
    title: str
    detail: str
    expected_roles: tuple[str, ...]
    blocked_live_providers: tuple[str, ...] = ()

    @property
    def id(self) -> str:
        return f"{self.backend_subject}:{self.paper}"


def matrix_jobs(payload: dict[str, Any]) -> list[MatrixJob]:
    if payload.get("schema_version") not in {2, 3, 4, 5}:
        raise ValueError("unsupported generator registry schema")
    jobs: list[MatrixJob] = []
    seen: set[str] = set()
    for family in payload.get("families", []):
        if not family.get("advertised"):
            continue
        subject = str(family["backend_subject"])
        outputs = family.get("outputs_by_paper", {})
        papers = family.get("papers", [])
        declared = [str(value) for value in family.get("declared_papers", [])]
        if [str(paper.get("id")) for paper in papers] != declared:
            raise ValueError(f"{family['id']} paper metadata is inconsistent")
        for paper in papers:
            paper_id = str(paper["id"])
            job = MatrixJob(
                seed_offset=len(jobs),
                family_id=str(family["id"]),
                backend_subject=subject,
                paper=paper_id,
                title=str(paper["title"]),
                detail=str(paper["detail"]),
                expected_roles=tuple(str(role) for role in outputs.get(paper_id, [])),
                blocked_live_providers=tuple(paper.get("blocked_live_providers", ())),
            )
            if not job.expected_roles:
                raise ValueError(f"{job.id} has no declared outputs")
            if job.id in seen:
                raise ValueError(f"duplicate matrix job: {job.id}")
            seen.add(job.id)
            jobs.append(job)
    if not jobs:
        raise ValueError("generator registry has no advertised papers")
    return jobs


def run_matrix(
    jobs: list[MatrixJob],
    *,
    output_root: Path,
    command_prefix: list[str],
    model: str,
    provider: str,
    ollama_url: str,
    base_seed: int,
    timeout_seconds: int,
    dry_run: bool,
    resume: bool,
) -> dict[str, Any]:
    if provider == "apple_intelligence":
        if resume or model != APPLE_SYSTEM_MODEL:
            raise ValueError(
                "Apple Intelligence requires a fresh run with the system model"
            )
        if (
            not command_prefix
            or _packaged_apple_system_helper(Path(command_prefix[0])) is None
        ):
            raise ValueError("Apple Intelligence requires an executable bundled helper")
    excluded_jobs = [
        job.id for job in jobs if not dry_run and provider in job.blocked_live_providers
    ]
    excluded = set(excluded_jobs)
    jobs = [job for job in jobs if job.id not in excluded]
    output_root = output_root.resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    started = time.time()
    _save_matrix_report(
        results,
        output_root=output_root,
        started=started,
        jobs=jobs,
        excluded_jobs=excluded_jobs,
        model=model,
        provider=provider,
        dry_run=dry_run,
        base_seed=base_seed,
        ollama_url=ollama_url,
        command_prefix=command_prefix,
    )
    for index, job in enumerate(jobs):
        run_dir = output_root / job.backend_subject / f"paper-{job.paper}"
        run_dir.mkdir(parents=True, exist_ok=True)
        result_path = run_dir / "matrix-result.json"
        seed = base_seed + job.seed_offset
        model_digest = (
            _model_digest(provider, model, ollama_url) if not dry_run else None
        )
        request_identity = _request_identity(
            job,
            seed=seed,
            model=model,
            provider=provider,
            ollama_url=ollama_url,
            dry_run=dry_run,
            command_prefix=command_prefix,
            model_digest=model_digest,
        )
        if resume:
            previous = _resumable_result(result_path, request_identity=request_identity)
            if previous is not None:
                qualification_path = _resume_qualification_manifest(
                    job, previous, run_dir, output_root
                )
                previous["qualification_manifest"] = str(qualification_path)
                previous["qualification_manifest_sha256"] = _sha256(qualification_path)
                write_json_atomically(result_path, previous)
                print(f"[{index + 1}/{len(jobs)}] {job.id}: already passed", flush=True)
                results.append(previous)
                _save_matrix_report(
                    results,
                    output_root=output_root,
                    started=started,
                    jobs=jobs,
                    excluded_jobs=excluded_jobs,
                    model=model,
                    provider=provider,
                    dry_run=dry_run,
                    base_seed=base_seed,
                    ollama_url=ollama_url,
                    command_prefix=command_prefix,
                )
                continue

        # A fresh attempt must not replace prior artifacts or inherit authoring
        # checkpoints, even if the request (or preview seed) is unchanged.
        generation_dir = Path(tempfile.mkdtemp(prefix="attempt-", dir=run_dir))
        attempt = {
            "generation_attempt": generation_dir.name,
            "run_origin": "current_run",
        }
        command = [
            *command_prefix,
            "generate",
            "--subject",
            job.backend_subject,
            "--paper",
            job.paper,
            "--output",
            str(generation_dir),
            "--seed",
            str(seed),
            "--model",
            model,
            "--provider",
            provider,
            "--ollama-url",
            ollama_url,
        ]
        if dry_run:
            command.append("--dry-run")

        print(f"[{index + 1}/{len(jobs)}] {job.id}: generating", flush=True)
        active_result = {
            "id": job.id,
            "seed": seed,
            "status": "running",
            "passed": False,
            "generation_passed": False,
            "reference_demand_passed": False,
            "request_identity": request_identity,
            "files": {},
            "model": None if dry_run else model,
            "provider": None if dry_run else provider,
            "model_digest": model_digest,
            **attempt,
        }
        write_json_atomically(
            result_path, active_result, indent=None, ensure_ascii=True
        )
        (run_dir / "events.jsonl").write_text("", encoding="utf-8")
        _write_qualification_manifest(
            job=job,
            result=active_result,
            result_path=result_path,
            run_dir=run_dir,
            output_root=output_root,
        )
        before = time.monotonic()
        try:
            completed = run_backend(
                command,
                cwd=ROOT,
                run_dir=run_dir,
                timeout_seconds=timeout_seconds,
                environment={"KELDIN_MATRIX_HOSTED_MODEL_EVIDENCE": "1"}
                if not dry_run and provider in {"openai", "anthropic"}
                else {"KELDIN_MATRIX_HOSTED_MODEL_EVIDENCE": "0"},
            )
        except (KeyboardInterrupt, SystemExit):
            active_result.update(
                status="interrupted",
                events_sha256=_sha256(run_dir / "events.jsonl"),
            )
            active_result["qualification_manifest"] = str(
                _write_qualification_manifest(
                    job=job,
                    result=active_result,
                    result_path=result_path,
                    run_dir=run_dir,
                    output_root=output_root,
                )
            )
            # Keep the last completed aggregate; this route has no verdict.
            write_json_atomically(result_path, active_result, ensure_ascii=True)
            raise
        return_code = completed.return_code
        timed_out = completed.timed_out
        stdout, stderr = completed.stdout, completed.stderr
        duration = round(time.monotonic() - before, 2)
        (run_dir / "events.jsonl").write_text(stdout, encoding="utf-8")
        (run_dir / "stderr.log").write_text(stderr, encoding="utf-8")

        events = _events(stdout)
        expected = set(job.expected_roles) | {"package_manifest"}
        file_events, artifact_error = _generation_files(
            events, generation_dir, expected
        )
        missing_roles = sorted(expected - file_events.keys())
        missing_files = sorted(
            role for role, path in file_events.items() if not path.is_file()
        )
        error_messages = [
            str(event.get("message"))
            for event in events
            if event.get("type") == "error"
        ]
        if not error_messages and return_code != 0:
            error_messages = [_process_failure_message(return_code, timed_out, stderr)]
        protocol_error = _completion_protocol_error(events)
        if return_code == 0 and protocol_error and not error_messages:
            error_messages.append(protocol_error)
        if artifact_error:
            error_messages.append(artifact_error)
        hashes = {
            role: _sha256(path)
            for role, path in sorted(file_events.items())
            if path.is_file()
        }
        generation_passed = (
            return_code == 0
            and not timed_out
            and not missing_roles
            and not missing_files
            and protocol_error is None
            and artifact_error is None
        )
        if generation_passed:
            publication_error = _publication_error(
                file_events,
                hashes,
                request_identity,
                job.family_id,
            )
            if publication_error:
                generation_passed = False
                error_messages.append(publication_error)
        current_identity = _request_identity(
            job,
            seed=seed,
            model=model,
            provider=provider,
            ollama_url=ollama_url,
            dry_run=dry_run,
            command_prefix=command_prefix,
            model_digest=_model_digest(provider, model, ollama_url)
            if not dry_run
            else None,
        )
        if current_identity != request_identity:
            generation_passed = False
            error_messages.append(
                "runtime source or model changed during generation; rerun on stable inputs"
            )
        if not dry_run and provider in {"ollama", "apple"} and not model_digest:
            generation_passed = False
            error_messages.append(
                "local model identity is unavailable; this run is not pinned acceptance evidence"
            )
        demand = _read_package_manifest(file_events.get("assessment_package")).get(
            "reference_demand"
        )
        demand_passed = isinstance(demand, dict) and demand.get("passed") is True
        if generation_passed and not demand_passed:
            checks = demand.get("failed_checks", []) if isinstance(demand, dict) else []
            error_messages.append(
                "reference-demand audit failed: "
                + (", ".join(map(str, checks)) or "missing or invalid evidence")
            )
        passed = generation_passed and demand_passed
        result = {
            "id": job.id,
            "family_id": job.family_id,
            "backend_subject": job.backend_subject,
            "paper": job.paper,
            "title": job.title,
            "detail": job.detail,
            "seed": seed,
            "model": None if dry_run else model,
            "provider": None if dry_run else provider,
            "preview": dry_run,
            "status": "completed",
            "request_identity": request_identity,
            "model_digest": model_digest,
            **attempt,
            "peak_backend_rss_bytes": completed.peak_backend_rss_bytes,
            "memory_scope": "Backend peak resident memory; separate model-server/GPU memory excluded.",
            "duration_seconds": duration,
            "return_code": return_code,
            "timed_out": timed_out,
            "passed": passed,
            "generation_passed": generation_passed,
            "reference_demand_passed": demand_passed,
            "missing_roles": missing_roles,
            "missing_files": missing_files,
            "errors": error_messages,
            "files": {role: str(path) for role, path in sorted(file_events.items())},
            "artifact_sha256": hashes,
            "events_sha256": _sha256(run_dir / "events.jsonl"),
        }
        if not dry_run and provider in {"openai", "anthropic"}:
            result["hosted_model_evidence"] = _hosted_model_evidence(
                events, provider=provider, retained=False
            )
        write_json_atomically(result_path, result)
        qualification_path = _write_qualification_manifest(
            job=job,
            result=result,
            result_path=result_path,
            run_dir=run_dir,
            output_root=output_root,
        )
        result["qualification_manifest"] = str(qualification_path)
        result["qualification_manifest_sha256"] = _sha256(qualification_path)
        write_json_atomically(result_path, result)
        results.append(result)
        verdict = "passed" if passed else "failed"
        print(
            f"[{index + 1}/{len(jobs)}] {job.id}: {verdict} in {duration:.0f}s",
            flush=True,
        )
        _save_matrix_report(
            results,
            output_root=output_root,
            started=started,
            jobs=jobs,
            excluded_jobs=excluded_jobs,
            model=model,
            provider=provider,
            dry_run=dry_run,
            base_seed=base_seed,
            ollama_url=ollama_url,
            command_prefix=command_prefix,
        )

    return _save_matrix_report(
        results,
        output_root=output_root,
        started=started,
        jobs=jobs,
        excluded_jobs=excluded_jobs,
        model=model,
        provider=provider,
        dry_run=dry_run,
        base_seed=base_seed,
        ollama_url=ollama_url,
        command_prefix=command_prefix,
    )


def _save_matrix_report(
    results: list[dict[str, Any]],
    *,
    output_root: Path,
    started: float,
    jobs: list[MatrixJob],
    excluded_jobs: list[str],
    model: str,
    provider: str,
    dry_run: bool,
    base_seed: int,
    ollama_url: str,
    command_prefix: list[str],
) -> dict[str, Any]:
    model_digest = _model_digest(provider, model, ollama_url) if not dry_run else None
    runtime_sha256 = _runtime_sha256()
    by_id = {job.id: job for job in jobs}
    for result in results:
        if result.get("passed") is not True:
            continue
        job = by_id[result["id"]]
        expected = _request_identity(
            job,
            seed=base_seed + job.seed_offset,
            model=model,
            provider=provider,
            ollama_url=ollama_url,
            dry_run=dry_run,
            command_prefix=command_prefix,
            model_digest=model_digest,
            runtime_sha256=runtime_sha256,
        )
        run_dir = output_root / job.backend_subject / f"paper-{job.paper}"
        result_path = run_dir / "matrix-result.json"
        if _resumable_result(result_path, request_identity=expected) is None:
            result["passed"] = result["generation_passed"] = False
            result["errors"].append(
                "qualification evidence is stale, incomplete or unverifiable; rerun this route"
            )
        # Later jobs must not cause an edited record to enter the final
        # aggregate. Preserve earlier evidence even if a new check fails.
        manifest_path = _resume_qualification_manifest(
            job, result, run_dir, output_root
        )
        manifest = str(manifest_path)
        digest = _sha256(manifest_path)
        if (
            not result["passed"]
            or result.get("qualification_manifest") != manifest
            or result.get("qualification_manifest_sha256") != digest
        ):
            result["qualification_manifest"] = manifest
            result["qualification_manifest_sha256"] = digest
            write_json_atomically(result_path, result, ensure_ascii=True)
    passed_count = sum(bool(result["passed"]) for result in results)
    report = {
        "schema_version": 1,
        "complete": bool(jobs) and not excluded_jobs and len(results) == len(jobs),
        "expected_jobs": len(jobs),
        "excluded_jobs": excluded_jobs,
        "generated_at_unix": round(time.time()),
        "duration_seconds": round(time.time() - started, 2),
        "model": None if dry_run else model,
        "provider": None if dry_run else provider,
        "preview": dry_run,
        "summary": {
            "papers": len(results),
            "passed": passed_count,
            "failed": len(results) - passed_count,
        },
        "results": results,
    }
    write_json_atomically(output_root / "matrix-report.json", report)
    (output_root / "matrix-report.md").write_text(
        matrix_markdown(report),
        encoding="utf-8",
    )
    _write_run_qualification_manifest(
        output_root=output_root,
        report=report,
        model=None if dry_run else model,
        provider=None if dry_run else provider,
        base_seed=base_seed,
    )
    return report


def matrix_markdown(report: dict[str, Any]) -> str:
    # Older reports counted only dispatchable jobs when deciding completeness.
    excluded = report.get("excluded_jobs", [])
    completed = len(report["results"])
    requested = report.get("expected_jobs", completed) + len(excluded)
    complete = (
        completed > 0
        and completed == requested
        and not excluded
        and report.get("complete", True)
    )
    rows = [
        "# Live generation matrix",
        "",
        f"Model: `{report['model'] or 'preview mode'}`",
        f"{completed}/{requested} requested routes completed. "
        + ("Complete run." if complete else "INCOMPLETE run."),
    ]
    if excluded:
        rows.extend(
            [
                "",
                "Unavailable for the selected live provider (not run): "
                + ", ".join(f"`{job_id}`" for job_id in excluded),
            ]
        )
    if not completed:
        return "\n".join([*rows, "", "**No papers ran.**", ""])
    rows.extend(
        ["", "| Generator | Paper | Result | Time | Error |", "|---|---:|---|---:|---|"]
    )
    for result in report["results"]:
        error = "; ".join(result["errors"]) or "—"
        rows.append(
            f"| {result['family_id']} | {result['paper']} | "
            f"{'Passed' if result['passed'] else 'Failed'} | "
            f"{result['duration_seconds']:.0f}s | {error} |"
        )
    summary = report["summary"]
    rows.extend(
        [
            "",
            f"**{summary['passed']}/{requested} papers passed.**",
            "",
        ]
    )
    hosted = [
        (result["id"], result["hosted_model_evidence"])
        for result in report["results"]
        if "hosted_model_evidence" in result
    ]
    if hosted:
        rows.extend(
            [
                "## Hosted model identity checks",
                "",
                "A match means the parsed response reported the requested model ID. "
                "It is not a quality verdict or proof the ID names a fixed revision.",
                "",
                "| Route | Matched responses | Observation | Origin |",
                "|---|---:|---|---|",
            ]
        )
        for route, evidence in hosted:
            matched = (
                f"{evidence['responses_matched']}/{evidence['responses_observed']}"
            )
            origin = evidence["origin"].replace("_", " ")
            rows.append(f"| {route} | {matched} | {evidence['state']} | {origin} |")
        rows.append("")
    return "\n".join(rows)


def _events(stdout: str) -> list[dict[str, Any]]:
    result = []
    for line in stdout.splitlines():
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            result.append(value)
    return result


def _completion_protocol_error(events: list[dict[str, Any]]) -> str | None:
    if any(event.get("type") == "error" for event in events):
        return "backend reported an error event"
    if sum(event.get("type") == "done" for event in events) != 1:
        return "backend must emit exactly one completion event"
    if events[-1].get("type") != "done":
        return "backend emitted events after completion"
    return None


def _hosted_model_evidence(
    events: list[dict[str, Any]], *, provider: str, retained: bool
) -> dict[str, Any]:
    """Summarise parsed responses, not physical calls or model qualification."""
    matched = mismatched = missing = 0
    for event in events:
        if (
            event.get("type") != "progress"
            or event.get("stage") != "provider_model_identity"
        ):
            continue
        identity = event.get("model_identity")
        status = None
        if isinstance(identity, dict) and identity.get("provider") == provider:
            status = identity.get("status")
        if status == "matched":
            matched += 1
        elif status == "mismatched":
            mismatched += 1
        else:
            missing += 1
    observed = matched + mismatched + missing
    if mismatched:
        state = "mismatched"
    elif not observed:
        state = "missing"
    elif missing:
        state = "incomplete"
    else:
        state = "matched"
    return {
        "state": state,
        "responses_observed": observed,
        "responses_matched": matched,
        "responses_missing": missing,
        "responses_mismatched": mismatched,
        "origin": "retained_run" if retained else "current_run",
    }


def _generation_files(
    events: list[dict[str, Any]], run_dir: Path, expected: set[str]
) -> tuple[dict[str, Path], str | None]:
    """Collect only unique, declared files belonging to the current paper run."""
    files: dict[str, Path] = {}
    resolved_paths: set[Path] = set()
    try:
        directory = run_dir.resolve(strict=True)
        for event in events:
            if event.get("type") != "file":
                continue
            role, value = event.get("role"), event.get("path")
            if not isinstance(role, str) or role not in expected or role in files:
                return {}, "backend emitted an unexpected or repeated artifact role"
            if not isinstance(value, str) or not Path(value).is_absolute():
                return {}, "backend emitted an invalid artifact location"
            path = Path(value)
            resolved = path.resolve()
            if not resolved.is_relative_to(directory) or resolved == directory:
                return {}, "backend emitted an artifact outside this paper run"
            if resolved in resolved_paths:
                return {}, "backend reused an artifact for more than one role"
            files[role] = path
            resolved_paths.add(resolved)
    except (OSError, RuntimeError, ValueError):
        return {}, "backend artifact locations could not be verified"
    return files, None


def _publication_error(
    files: dict[str, Path],
    hashes: dict[str, str],
    identity: dict[str, Any],
    family_id: str | None,
) -> str | None:
    """Confirm the receipt describes this invocation and these actual bytes."""
    from Backend.Core import pdf as pdf_engine

    manifest = _read_package_manifest(files["package_manifest"])
    request = manifest.get("request")
    generator = manifest.get("generator")
    outputs = manifest.get("outputs")
    job_id = identity.get("job")
    if not isinstance(job_id, str) or ":" not in job_id or not family_id:
        return "matrix request identity is incomplete"
    subject, paper = job_id.rsplit(":", 1)
    if (
        type(manifest.get("schema_version")) is not int
        or manifest["schema_version"] not in {2, 3}
        or not isinstance(request, dict)
        or not isinstance(generator, dict)
        or generator.get("id") != family_id
        or request.get("subject") != subject
        or request.get("paper") != paper
        or type(request.get("seed")) is not int
        or request["seed"] != identity["seed"]
        or request.get("preview_mode") is not identity["preview"]
        or (
            not identity["preview"]
            and (request.get("model"), request.get("provider"))
            != (identity["model"], identity["provider"])
        )
    ):
        return "backend publication manifest does not identify this matrix request"
    if not isinstance(outputs, dict) or outputs.keys() != files.keys() - {
        "package_manifest"
    }:
        return "backend publication manifest has missing or unexpected output roles"
    try:
        if files["package_manifest"].is_symlink():
            return "backend publication manifest is not a regular job file"
        for role, metadata in outputs.items():
            path = files[role]
            if (
                not isinstance(metadata, dict)
                or path.is_symlink()
                or metadata.get("filename") != path.name
                or metadata.get("sha256") != hashes[role]
                or type(metadata.get("bytes")) is not int
                or metadata["bytes"] <= 0
                or metadata["bytes"] != path.stat().st_size
            ):
                return f"backend publication manifest does not match {role}"
            if role in PDF_ROLES or path.suffix.lower() == ".pdf":
                validation = metadata.get("pdf_validation")
                if (
                    path.suffix.lower() != ".pdf"
                    or not isinstance(validation, dict)
                    or type(validation.get("pages")) is not int
                    or validation["pages"] < 1
                ):
                    return (
                        f"backend publication manifest has no PDF evidence for {role}"
                    )
                with pdf_engine.open(path) as pdf:
                    if (
                        not pdf.is_pdf
                        or pdf.is_repaired
                        or pdf.needs_pass
                        or pdf.page_count != validation["pages"]
                    ):
                        return f"published {role} is not the validated PDF"
    except (OSError, RuntimeError, ValueError, KeyError):
        return "published artifacts could not be verified against their manifest"
    return None


def _request_identity(
    job: MatrixJob,
    *,
    seed: int,
    model: str,
    provider: str,
    ollama_url: str,
    dry_run: bool,
    command_prefix: list[str],
    model_digest: str | None,
    runtime_sha256: str | None = None,
) -> dict[str, Any]:
    identity: dict[str, Any] = {
        "version": 2 if dry_run else 3,
        "job": job.id,
        "seed": seed,
        "preview": dry_run,
        "model": None if dry_run else model,
        "provider": None if dry_run else provider,
        "model_digest": model_digest,
        "local_generation_workers": (
            2
            if os.environ.get(
                "KELDIN_PARALLEL_LOCAL_REVIEWS"
                if provider == "ollama"
                else "KELDIN_PARALLEL_MLX_GENERATION"
            )
            == "1"
            else 1
        )
        if not dry_run and provider in {"ollama", "apple"}
        else None,
        "endpoint_sha256": hashlib.sha256(ollama_url.rstrip("/").encode()).hexdigest(),
        "runtime_sha256": runtime_sha256
        if runtime_sha256 is not None
        else _runtime_sha256(),
        "command": command_prefix,
        "executable_sha256": _sha256(Path(command_prefix[0]))
        if Path(command_prefix[0]).is_file()
        else None,
        "expected_roles": list(job.expected_roles),
    }
    if not dry_run and provider == "apple_intelligence":
        helper = _packaged_apple_system_helper(Path(command_prefix[0]))
        identity["apple_system_helper_sha256"] = _sha256(helper) if helper else None
    return identity


def _packaged_apple_system_helper(path: Path) -> Path | None:
    backend = path.resolve()
    if (
        backend.parts[-4:]
        != ("Contents", "Resources", "KeldinBackend", "KeldinBackend")
        or backend.parents[3].suffix != ".app"
        or not backend.is_file()
        or not os.access(backend, os.X_OK)
    ):
        return None
    helper = backend.parents[2] / "Helpers" / APPLE_SYSTEM_HELPER
    if helper.is_symlink() or not helper.is_file() or not os.access(helper, os.X_OK):
        return None
    return helper


def _runtime_sha256() -> str:
    runtime_files = [ROOT / "bridge.py", ROOT / "requirements-build.txt"]
    for folder in (ROOT / "Backend", ROOT / "Resources"):
        runtime_files.extend(
            path
            for path in folder.rglob("*")
            if path.is_file()
            and "tests" not in path.parts
            and path.suffix.casefold() in {".py", ".json", ".toml", ".ttf", ".otf"}
            # Review ledgers change independently of the generation runtime.
            and path.name
            not in {"repository-inventory.json", "implementation-audit-coverage.json"}
        )
    digest = hashlib.sha256()
    for path in sorted(runtime_files):
        digest.update(str(path.relative_to(ROOT)).encode())
        digest.update(_sha256(path).encode())
    return digest.hexdigest()


def _model_digest(provider: str, model: str, ollama_url: str) -> str | None:
    if provider == "apple":
        return _mlx_model_digest(model)
    if provider != "ollama":
        return None
    from Backend.Core.france.network import validate_endpoint
    from Backend.Core.ollama_admission import _model_metadata

    try:
        validate_endpoint(ollama_url, allow_remote=True)
        for entry in _model_metadata(ollama_url, "tags"):
            if not isinstance(entry, dict):
                continue
            if entry.get("name") == model or entry.get("model") == model:
                value = entry.get("digest")
                return value if isinstance(value, str) else None
    except (OSError, ValueError, RuntimeError):
        pass
    return None


def _mlx_model_digest(model: str) -> str | None:
    # Pin actual cached data, not just a mutable model name or cache path.
    # Resolving is local-only and never initiates setup or a download.
    from Backend.Core.mlx_setup import MLX_MODEL_PATTERNS, resolve_local_mlx_model

    try:
        root = Path(resolve_local_mlx_model(model))
        if not (root / "config.json").is_file():
            return None
        files = sorted(
            path
            for path in root.rglob("*")
            if path.is_file()
            and any(
                fnmatch.fnmatch(path.name, pattern) for pattern in MLX_MODEL_PATTERNS
            )
        )
        if not any(
            path.name.startswith("model") and path.suffix == ".safetensors"
            for path in files
        ):
            return None
        digest = hashlib.sha256()
        for path in files:
            digest.update(path.relative_to(root).as_posix().encode("utf-8"))
            digest.update(b"\0")
            digest.update(_sha256(path).encode("ascii"))
        return digest.hexdigest()
    except (OSError, RuntimeError, ValueError, ImportError):
        return None


def _resumable_result(
    path: Path, *, request_identity: dict[str, Any]
) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        result = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(result, dict) or result.get("passed") is not True:
        return None
    if (
        result.get("errors")
        or result.get("generation_passed", True) is not True
        or result.get("reference_demand_passed", True) is not True
        or result.get("return_code", 0) != 0
        or result.get("timed_out")
    ):
        return None
    # Python equality equates booleans with integers and integers with floats.
    if json.dumps(result.get("request_identity"), sort_keys=True) != json.dumps(
        request_identity, sort_keys=True
    ):
        return None
    generation_dir = path.parent
    attempt = result.get("generation_attempt")
    if attempt is None:
        # Before previews had isolated attempts, their files were directly in
        # the route directory. They still need to pass the same checks below.
        if not request_identity["preview"]:
            return None
    else:
        if (
            not isinstance(attempt, str)
            or not attempt.startswith("attempt-")
            or attempt == "attempt-"
            or Path(attempt).name != attempt
        ):
            return None
        generation_dir /= attempt
        if generation_dir.is_symlink() or not generation_dir.is_dir():
            return None
    if (
        request_identity["provider"] in {"ollama", "apple"}
        and not request_identity["model_digest"]
    ):
        return None
    if request_identity[
        "provider"
    ] == "apple_intelligence" and not request_identity.get(
        "apple_system_helper_sha256"
    ):
        return None
    files = result.get("files")
    expected = set(request_identity["expected_roles"]) | {"package_manifest"}
    hashes = result.get("artifact_sha256")
    if (
        not isinstance(files, dict)
        or set(files) != expected
        or not isinstance(hashes, dict)
        or set(hashes) != expected
    ):
        return None
    events_path = path.parent / "events.jsonl"
    try:
        event_data = events_path.read_bytes()
        if hashlib.sha256(event_data).hexdigest() != result.get("events_sha256"):
            return None
        events = _events(event_data.decode("utf-8"))
        if _completion_protocol_error(events):
            return None
        event_files, error = _generation_files(events, generation_dir, expected)
        if error or {role: str(value) for role, value in event_files.items()} != files:
            return None
        if attempt is None and any(
            value.parent != generation_dir for value in event_files.values()
        ):
            return None
        if any(
            not value.is_file() or _sha256(value) != hashes[role]
            for role, value in event_files.items()
        ):
            return None
        if _publication_error(
            event_files, hashes, request_identity, result.get("family_id")
        ):
            return None
    except (OSError, ValueError):
        return None
    demand = _read_package_manifest(files.get("assessment_package")).get(
        "reference_demand"
    )
    if not isinstance(demand, dict) or demand.get("passed") is not True:
        return None
    result.pop("hosted_model_evidence", None)
    if request_identity["provider"] in {"openai", "anthropic"}:
        result["hosted_model_evidence"] = _hosted_model_evidence(
            events, provider=request_identity["provider"], retained=True
        )
    result["run_origin"] = "retained_run"
    result.setdefault("generation_passed", True)
    result.setdefault("reference_demand_passed", True)
    return result


def _clean_completion(row: dict[str, Any]) -> bool:
    return (
        row.get("status") == "completed"
        and row.get("passed") is True
        and row.get("generation_passed") is True
        and row.get("reference_demand_passed") is True
        and type(row.get("return_code")) is int
        and row["return_code"] == 0
        and row.get("timed_out") is False
        and all(
            row.get(key) == [] for key in ("errors", "missing_files", "missing_roles")
        )
    )


def _release_configuration(job: MatrixJob, identity: dict[str, Any]) -> tuple[Any, ...]:
    """Reconstruct settings that must be common to all rows, including resumed jobs."""
    workers = identity.get("local_generation_workers")
    command = identity.get("command")
    if (
        type(workers) is not int
        or workers not in (1, 2)
        or not isinstance(command, list)
        or not command
        or not all(isinstance(arg, str) for arg in command)
        or not command[0].strip()
    ):
        raise ValueError(f"{job.id}: invalid backend command or worker count")
    for key in ("endpoint_sha256", "executable_sha256"):
        digest = identity.get(key)
        if (
            not isinstance(digest, str)
            or len(digest) != 64
            or any(c not in "0123456789abcdef" for c in digest)
        ):
            raise ValueError(f"{job.id}: invalid {key}")
    return (
        identity["seed"] - job.seed_offset,
        workers,
        tuple(command),
        identity["endpoint_sha256"],
        identity["executable_sha256"],
    )


def verify_release_matrix(path: Path) -> str:
    """Verify all current routes and retained receipts for a pinned local run."""
    data = path.read_bytes()
    report = json.loads(data)
    if (
        not isinstance(report, dict)
        or type(report.get("schema_version")) is not int
        or report["schema_version"] != 1
        or report.get("preview") is not False
    ):
        raise ValueError("release qualification requires a live generation matrix")
    provider, model = report.get("provider"), report.get("model")
    if (
        provider not in ("ollama", "apple")
        or not isinstance(model, str)
        or not model.strip()
    ):
        raise ValueError("release qualification requires a pinned local model matrix")
    jobs = matrix_jobs(json.loads(REGISTRY_PATH.read_text(encoding="utf-8")))
    results = report.get("results")
    summary = report.get("summary")
    if (
        not jobs
        or report.get("complete") is not True
        or type(report.get("expected_jobs")) is not int
        or report.get("expected_jobs") != len(jobs)
        or report.get("excluded_jobs") != []
        or not isinstance(results, list)
        or len(results) != len(jobs)
    ):
        raise ValueError("release qualification requires every advertised route")
    if summary != {"papers": len(jobs), "passed": len(jobs), "failed": 0} or any(
        type(count) is not int for count in summary.values()
    ):
        raise ValueError("release matrix must report a pass for every route")
    runtime = _runtime_sha256()
    configuration = None
    pinned_digest = None
    for job, row in zip(jobs, results, strict=True):
        if not isinstance(row, dict) or row.get("id") != job.id:
            raise ValueError("release matrix has unexpected or out-of-order routes")
        identity = row.get("request_identity")
        if not isinstance(identity, dict):
            raise ValueError(f"{job.id}: missing live request identity")
        model_digest = identity.get("model_digest")
        digest_hex = (
            model_digest.removeprefix("sha256:")
            if isinstance(model_digest, str)
            else ""
        )
        if (
            identity.get("job") != job.id
            or type(identity.get("version")) is not int
            or identity.get("version") != 3
            or type(row.get("seed")) is not int
            or type(identity.get("seed")) is not int
            or row.get("seed") != identity["seed"]
            or row.get("preview") is not False
            or identity.get("preview") is not False
            or row.get("family_id") != job.family_id
            or row.get("backend_subject") != job.backend_subject
            or row.get("paper") != job.paper
            or not _clean_completion(row)
            or row.get("provider") != provider
            or row.get("model") != model
            or identity.get("provider") != provider
            or identity.get("model") != model
            or identity.get("expected_roles") != list(job.expected_roles)
        ):
            raise ValueError(f"{job.id}: invalid or failed live generation result")
        if identity.get("runtime_sha256") != runtime:
            raise ValueError(f"{job.id}: runtime sources changed; rerun the matrix")
        if (
            row.get("model_digest") != model_digest
            or len(digest_hex) != 64
            or any(letter not in "0123456789abcdef" for letter in digest_hex)
            or (pinned_digest is not None and pinned_digest != digest_hex)
        ):
            raise ValueError(f"{job.id}: missing or changed local model pin")
        pinned_digest = digest_hex
        current = _release_configuration(job, identity)
        if configuration is not None and configuration != current:
            raise ValueError(
                f"{job.id}: seed sequence or backend configuration changed"
            )
        configuration = current
        result_path = (
            path.parent
            / job.backend_subject
            / f"paper-{job.paper}"
            / "matrix-result.json"
        )
        retained = _resumable_result(result_path, request_identity=identity)
        if (
            retained is None
            or not _clean_completion(retained)
            or any(
                type(retained.get(key)) is not type(row.get(key))
                or retained.get(key) != row.get(key)
                for key in (
                    "id",
                    "family_id",
                    "backend_subject",
                    "paper",
                    "seed",
                    "preview",
                    "model",
                    "provider",
                    "model_digest",
                    "files",
                    "artifact_sha256",
                    "events_sha256",
                    "generation_attempt",
                )
            )
        ):
            raise ValueError(
                f"{job.id}: the retained generation receipt could not be verified"
            )
    return hashlib.sha256(data).hexdigest()


def _process_failure_message(
    return_code: int,
    timed_out: bool,
    stderr: str,
) -> str:
    if timed_out:
        return "backend timed out"
    if return_code < 0:
        signal_number = -return_code
        try:
            signal_name = signal.Signals(signal_number).name
        except ValueError:
            signal_name = "unknown signal"
        return f"backend terminated by signal {signal_name} ({signal_number})"
    detail = next(
        (line.strip() for line in reversed(stderr.splitlines()) if line.strip()), ""
    )
    if detail:
        return f"backend exited with status {return_code}: {detail}"
    return f"backend exited with status {return_code}"


def _qualification_manifest(
    *,
    job: MatrixJob,
    result: dict[str, Any],
    run_dir: Path,
    output_root: Path,
    verified_artifacts: bool = False,
) -> QualificationManifest:
    package = _read_package_manifest(result.get("files", {}).get("package_manifest"))
    inputs = package.get("inputs")
    generator = package.get("generator")
    backend = package.get("backend")
    inputs = inputs if isinstance(inputs, dict) else {}
    generator = generator if isinstance(generator, dict) else {}
    backend = backend if isinstance(backend, dict) else {}
    unfinished = result.get("status") in {"running", "interrupted"}
    generation_passed = result.get("generation_passed", result["passed"]) is True
    demand_passed = result.get("reference_demand_passed") is True
    artifacts = []
    for role, value in result.get("files", {}).items():
        path = Path(value)
        if not path.is_file():
            continue
        # The resumed result was checked against both the event paths and file
        # hashes. Do not reread the same PDFs merely to build another receipt.
        artifact = (
            ArtifactEvidence(
                role=role,
                filename=path.name,
                sha256=result["artifact_sha256"][role],
                bytes=path.stat().st_size,
            )
            if verified_artifacts
            else ArtifactEvidence.from_path(role, path)
        )
        artifacts.append(artifact)
    events_path = run_dir / "events.jsonl"
    evidence = [
        EvidenceRecord(
            gate="generation",
            path=str(events_path.relative_to(output_root)),
            sha256=_sha256(events_path),
            reviewer_identity_class="automation",
        )
    ]
    unavailable = "not-recorded"
    identity = result["request_identity"]
    package_evidence = package.get("evidence")
    checks = (
        package_evidence.get("artifact_checks")
        if generation_passed
        and not unfinished
        and package.get("schema_version") == 3
        and isinstance(package_evidence, dict)
        else None
    )
    saved_checks = {}
    if isinstance(checks, dict):
        for gate in (
            "assessment_package",
            "live_authoring",
            "within_paper_duplicates",
            "originality_against_history",
        ):
            state = checks.get(gate)
            if not isinstance(state, str):
                continue
            try:
                saved_checks[gate] = GateState(state)
            except ValueError:
                continue
    # A fixture-profile comparison is not evidence that a live form matches
    # reference demand, or that difficulty was calibrated with learners.
    demand_gate = (
        "fixture_reference_demand" if identity["preview"] else "reference_demand"
    )
    return QualificationManifest(
        generator_id=job.family_id,
        paper_id=job.paper,
        seed=identity["seed"],
        model=ModelIdentity(
            provider=identity["provider"],
            name=identity["model"],
            digest=identity["model_digest"],
        ),
        versions=VersionIdentity(
            contract=str(inputs.get("assessment_schema", unavailable)),
            blueprint=str(
                inputs.get(
                    "blueprint_version",
                    f"{job.family_id}:paper-{job.paper}:{generator.get('version') or unavailable}",
                )
            ),
            prompt=str(inputs.get("prompt_version", unavailable)),
            syllabus=str(inputs.get("syllabus_sha256", unavailable)),
            renderer=str(inputs.get("layout_profile_sha256", unavailable)),
        ),
        artifacts=artifacts,
        gate_results={
            **saved_checks,
            "reference_demand": GateState.NOT_RUN,
            "generation": GateState.NOT_RUN
            if unfinished
            else GateState.PASSED
            if generation_passed
            else GateState.FAILED,
            "pdf": GateState.NOT_RUN
            if unfinished
            else GateState.PASSED
            if generation_passed
            else GateState.FAILED,
            demand_gate: (
                GateState.NOT_RUN
                if unfinished or not generation_passed
                else GateState.PASSED
                if demand_passed
                else GateState.FAILED
            ),
            "visual": GateState.NOT_RUN,
            "expert_review": GateState.NOT_RUN,
            "student_calibration": GateState.NOT_RUN,
        },
        evidence=evidence,
        reviewer_identity_class="automation",
        tool_versions={
            "live-generation-matrix": "3" if identity["preview"] else "4",
            "keldin-backend": str(backend.get("version", BACKEND_VERSION)),
        },
        created_at=datetime.now(UTC),
    )


def _write_qualification_manifest(
    *,
    job: MatrixJob,
    result: dict[str, Any],
    result_path: Path,
    run_dir: Path,
    output_root: Path,
) -> Path:
    manifest = _qualification_manifest(
        job=job, result=result, run_dir=run_dir, output_root=output_root
    )
    path = result_path.with_name("qualification-manifest.json")
    manifest.save(path)
    return path


def _resume_qualification_manifest(
    job: MatrixJob, result: dict[str, Any], run_dir: Path, output_root: Path
) -> Path:
    """Recover automation evidence without discarding an existing review."""
    expected = _qualification_manifest(
        job=job,
        result=result,
        run_dir=run_dir,
        output_root=output_root,
        verified_artifacts=result["passed"] is True,
    )
    canonical = run_dir / "qualification-manifest.json"
    value = result.get("qualification_manifest")
    recorded = Path(value) if isinstance(value, str) else canonical
    for candidate in dict.fromkeys((recorded, canonical)):
        if (
            candidate.parent != run_dir
            or not candidate.name.startswith("qualification-manifest")
            or candidate.suffix != ".json"
            or candidate.is_symlink()
        ):
            continue
        try:
            observed = QualificationManifest.load(candidate)
        except (OSError, ValueError):
            continue
        if observed.model_dump(exclude={"created_at"}) == expected.model_dump(
            exclude={"created_at"}
        ):
            return candidate
    if not canonical.exists() and not canonical.is_symlink():
        expected.save(canonical)
        return canonical
    descriptor, name = tempfile.mkstemp(
        prefix="qualification-manifest-recovered-", suffix=".json", dir=run_dir
    )
    os.close(descriptor)
    recovered = Path(name)
    try:
        expected.save(recovered)
    except BaseException:
        recovered.unlink(missing_ok=True)
        raise
    return recovered


def _write_run_qualification_manifest(
    *,
    output_root: Path,
    report: dict[str, Any],
    model: str | None,
    provider: str | None,
    base_seed: int,
) -> Path:
    paper_manifests = []
    omitted = []
    for result in report["results"]:
        value = result.get("qualification_manifest")
        expected = result.get("qualification_manifest_sha256")
        path = Path(value) if isinstance(value, str) else None
        # Do not adopt a review edit merely because the file still exists.
        try:
            if (
                path is not None
                and isinstance(expected, str)
                and path.is_relative_to(output_root)
                and not path.is_symlink()
                and path.resolve().is_relative_to(output_root)
                and path.is_file()
                and _sha256(path) == expected
            ):
                paper_manifests.append(
                    {
                        "id": result["id"],
                        "path": str(path.relative_to(output_root)),
                        "sha256": expected,
                    }
                )
                continue
        except (OSError, RuntimeError):
            pass
        omitted.append(result["id"])
    payload = {
        "schema_version": 1,
        "created_at": datetime.now(UTC).isoformat(),
        "base_seed": base_seed,
        "model": model,
        "provider": provider,
        "summary": report["summary"],
        "complete": report["complete"],
        "expected_jobs": report["expected_jobs"],
        "excluded_jobs": report.get("excluded_jobs", []),
        "paper_manifests": paper_manifests,
        "omitted_paper_manifests": omitted,
    }
    path = output_root / "qualification-run-manifest.json"
    write_json_atomically(path, payload, sort_keys=True)
    return path


def _read_package_manifest(value: Any) -> dict[str, Any]:
    if not value:
        return {}
    try:
        payload = json.loads(Path(str(value)).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _inherits_app_sandbox(executable: Path) -> bool:
    if sys.platform != "darwin":
        return False
    result = subprocess.run(
        ["/usr/bin/codesign", "-d", "--entitlements", ":-", str(executable.resolve())],
        capture_output=True,
        check=False,
        timeout=5,
    )
    if result.returncode or not result.stdout:
        # Source wrappers and unsigned tools can still run directly.
        return False
    entitlements = plistlib.loads(result.stdout)
    if not isinstance(entitlements, dict):
        raise ValueError("the backend entitlement list is not a dictionary")
    return entitlements.get("com.apple.security.inherit") is True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate every advertised paper through the app backend."
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model")
    parser.add_argument(
        "--provider",
        choices=("ollama", "openai", "anthropic", "apple", "apple_intelligence"),
        default="ollama",
    )
    parser.add_argument("--ollama-url", default="http://localhost:11434")
    parser.add_argument("--seed", type=int, default=26_080_100)
    parser.add_argument("--timeout-seconds", type=int, default=3_600)
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Reuse verified completed results; every fresh attempt uses its own directory.",
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--backend-executable",
        type=Path,
        help="Use a Direct-build KeldinBackend instead of bridge.py.",
    )
    parser.add_argument(
        "--only",
        action="append",
        default=[],
        metavar="SUBJECT:PAPER",
        help="Run only a specific registry job; may be repeated.",
    )
    args = parser.parse_args(argv)
    if args.backend_executable is not None:
        try:
            inherits_sandbox = _inherits_app_sandbox(args.backend_executable)
        except (OSError, ValueError, ExpatError, subprocess.TimeoutExpired) as error:
            parser.error(f"Cannot inspect backend entitlements: {error}")
        if inherits_sandbox:
            parser.error(
                "The App Store backend inherits its parent app's sandbox. "
                "Use a Direct-build backend for the command-line matrix."
            )
    if args.provider == "apple_intelligence":
        if args.backend_executable is None:
            parser.error(
                "Apple Intelligence requires --backend-executable from a packaged app"
            )
        if _packaged_apple_system_helper(args.backend_executable) is None:
            parser.error(
                "Apple Intelligence requires a packaged backend and executable bundled helper"
            )
        if args.model not in {None, APPLE_SYSTEM_MODEL}:
            parser.error(f"Apple Intelligence uses only {APPLE_SYSTEM_MODEL}")
        if args.resume:
            parser.error(
                "Apple Intelligence requires a fresh run; the system model revision cannot be pinned"
            )
        model = APPLE_SYSTEM_MODEL
    else:
        model = args.model if args.model is not None else default_ollama_model()
    registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    jobs = matrix_jobs(registry)
    if args.only:
        selected = set(args.only)
        jobs = [job for job in jobs if job.id in selected]
        unknown = selected - {job.id for job in jobs}
        if unknown:
            parser.error("unknown matrix job(s): " + ", ".join(sorted(unknown)))
    command_prefix = (
        [str(args.backend_executable.resolve())]
        if args.backend_executable
        else [sys.executable, str(ROOT / "bridge.py")]
    )
    report = run_matrix(
        jobs,
        output_root=args.output.resolve(),
        command_prefix=command_prefix,
        model=model,
        provider=args.provider,
        ollama_url=args.ollama_url,
        base_seed=args.seed,
        timeout_seconds=args.timeout_seconds,
        dry_run=args.dry_run,
        resume=args.resume,
    )
    return (
        0
        if (
            report["complete"]
            and not report["excluded_jobs"]
            and report["summary"]["passed"] == len(jobs)
            and report["summary"]["failed"] == 0
        )
        else 1
    )


if __name__ == "__main__":
    raise SystemExit(main())
