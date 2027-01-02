# Dispatch generation jobs and validate their outputs before reporting completion.

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import signal
import subprocess
import sys
import tempfile
import tomllib
import traceback
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from Backend.Core.ai_assessment import ASSESSMENT_REVIEW_VERSION
from Backend.Core.assessment_checkpoints import (
    CheckpointBusy,
    checkpoint_job_lease,
    checkpoint_receipt,
    retire_checkpoint,
)
from Backend.Core.assessment_package import validate_assessment_package
from Backend.Core.assessment_quality import validate_package_novelty
from Backend.Core.document_publication import GenerationCancelled as GenerationCancelled
from Backend.Core.document_publication import (
    OutputPublicationError,
    publish_new_document_set,
)
from Backend.Core.events import (
    BACKEND_VERSION,
    PROTOCOL_VERSION,
    emit,
    emit_progress,
    progress_emitter,
)
from Backend.Core.generation_diagnostics import (
    GenerationEvidenceError,
    ProviderServiceUnavailable,
    save_failure_diagnostic,
)
from Backend.Core.generation_requests import RequestMetrics
from Backend.Core.generator_entry_points import (
    FamilyGenerationRequest,
    bind_generator_entry_point,
    load_generator_entry_point,
)
from Backend.Core.generator_registry import (
    GeneratorCapability,
    PaperContract,
    generator_capability,
)
from Backend.Core.legacy_migration import environment_value, output_directory
from Backend.Core.mlx_setup import MLXModelSetupRequired, MLXRuntimeError
from Backend.Core.numeric_integrity import NUMERIC_INTEGRITY_VERSION
from Backend.Core.ollama_admission import LocalReadinessReason, ResourceAdmissionError
from Backend.Core.paths import REPO_ROOT, absolute_user_path
from Backend.Core.preview_presentation import validate_preview_pdf
from Backend.Core.providers import hosted_client
from Backend.Core.qualification.manifest import GateState


def conform_generated_documents(
    subject: str, paper: str, paths: dict[str, Path]
) -> dict[str, Any]:
    from Backend.Core.layout_conformance import conform_generated_documents as conform

    return conform(subject, paper, paths)


def validate_pdf_for_release(
    path: Path,
    *,
    subject: str,
    paper_number: str | None = None,
    role: str | None = None,
) -> dict[str, Any]:
    from Backend.Core.pdf_validation import validate_pdf_for_release as validate

    return validate(path, subject=subject, paper_number=paper_number, role=role)


def _cancel_generation(_signal_number: int, _frame: Any) -> None:
    raise GenerationCancelled


def handle_generate(args: argparse.Namespace) -> int:
    try:
        output_dir = absolute_user_path(args.output)
        output_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=output_dir):
            pass
    except OSError as error:
        emit(
            "error",
            message=f"Could not use output folder: {error}",
            code="output_unusable",
        )
        return 2

    args.api_key = args.api_key.strip()
    args.model = args.model.strip()

    def public_message(message: str) -> str:
        # Plugin exceptions and chained tracebacks can contain transport details.
        return message.replace(args.api_key, "[redacted]") if args.api_key else message

    capability = generator_capability(args.subject)
    validation_error = _validate_request(args, capability)
    if validation_error:
        emit("error", message=validation_error, code="invalid_request")
        return 2

    # Keep incomplete artifacts out of the destination until final checks pass.
    try:
        staging_dir = Path(
            tempfile.mkdtemp(
                prefix=f".keldin-{args.subject}-{args.paper}-",
                dir=output_dir,
            )
        )
    except OSError as error:
        emit(
            "error",
            message=f"Could not stage files in the output folder: {error}",
            code="output_unusable",
        )
        return 2
    previous_signal_handler = signal.getsignal(signal.SIGTERM)
    signal.signal(signal.SIGTERM, _cancel_generation)
    try:
        if not capability.uses_ai:
            emit_progress(
                "Using the built-in constrained generator",
                stage="provider",
                progress=0.04,
            )
        checkpoint_path = checkpoint_path_for_job(
            args, output_dir, capability=capability
        )
        with checkpoint_job_lease(checkpoint_path):
            generated = _invoke_plugin(
                capability,
                args,
                staging_dir,
                checkpoint_path=checkpoint_path,
            )
            checkpoint_used = capability.uses_ai and not args.dry_run
            receipt_available = False
            receipt = None
            if checkpoint_used:
                try:
                    receipt = checkpoint_receipt(checkpoint_path)
                    receipt_available = True
                except OSError:
                    pass
            emit_progress(
                "Checking documents before saving",
                stage="checking_documents",
                progress=0.97,
            )
            published = finalize_generated_documents(
                args=args,
                capability=capability,
                staging_dir=staging_dir,
                output_dir=output_dir,
                paths=generated,
            )
            # Publication has committed. Maintenance cannot turn that successful
            # run into an error or delete accepted work written after our receipt.
            if checkpoint_used:
                try:
                    retired = receipt_available and retire_checkpoint(
                        checkpoint_path, receipt
                    )
                except (OSError, GenerationCancelled):
                    retired = False
                if not retired:
                    emit_progress(
                        "The paper was saved. Recovery checkpoint cleanup could not be confirmed.",
                        stage="checkpoint_cleanup",
                    )
            # The terminal done event follows every maintenance notice so native
            # clients cannot replace completion with a later progress update.
            emit_generated_files(published)
        return 0
    except CheckpointBusy as error:
        emit("error", message=public_message(str(error)), code="checkpoint_busy")
        return 1
    except OutputPublicationError as error:
        emit("error", message=public_message(str(error)), code=error.code)
        return 1
    except GenerationCancelled:
        emit_progress("Creation cancelled", stage="cancel", progress=0.0)
        return 130
    except ResourceAdmissionError as error:
        code = (
            "local_memory_sensor_unavailable"
            if error.reason_code is LocalReadinessReason.MEMORY_SENSOR_UNAVAILABLE
            else error.code
        )
        private_root = getattr(args, "checkpoint_root", None)
        if error.is_transient and private_root:
            code = "local_memory_paused"
        fields = error.diagnostic_fields()
        if private_root and args.provider == "ollama":
            # Keep telemetry in app-private storage (not in the exported paper).
            # This contains no prompt, endpoint, model response or credential.
            report = save_failure_diagnostic(
                absolute_user_path(private_root),
                GenerationEvidenceError(
                    "Local memory admission blocked a request.",
                    details={"kind": "local_memory_admission", **fields},
                ),
                context={
                    "subject": args.subject,
                    "paper": args.paper,
                    "seed": args.seed,
                },
            )
            if report is not None:
                fields["diagnostic_path"] = str(report)
        emit("error", message=public_message(str(error)), code=code, **fields)
        return 1
    except (
        MLXModelSetupRequired,
        MLXRuntimeError,
        ProviderServiceUnavailable,
    ) as error:
        emit("error", message=public_message(str(error)), code=error.code)
        return 1
    except Exception as error:
        diagnostic_path = save_failure_diagnostic(
            output_dir,
            error,
            secrets=(args.api_key,),
            context={
                "subject": args.subject,
                "paper": args.paper,
                "seed": args.seed,
                "provider": args.provider,
                "model": args.model,
            },
        )
        diagnostic_fields = (
            {"diagnostic_path": str(diagnostic_path)} if diagnostic_path else {}
        )
        message = str(error)
        if diagnostic_path:
            message += f"\nA private diagnostic report was saved to {diagnostic_path}"
        if environment_value("KELDIN_DEBUG") == "1":
            message += f"\n{traceback.format_exc()}"
        emit(
            "error",
            message=public_message(message),
            code="generation_failed",
            **diagnostic_fields,
        )
        return 1
    finally:
        # Restore process signal handling even when generation is interrupted.
        signal.signal(signal.SIGTERM, previous_signal_handler)
        shutil.rmtree(staging_dir, ignore_errors=True)


def _validate_request(
    args: argparse.Namespace,
    capability: GeneratorCapability,
) -> str | None:
    if args.paper not in capability.paper_contracts:
        return f"{args.subject} does not support paper {args.paper}."
    if capability.uses_ai and args.provider not in capability.supported_providers:
        return f"{args.provider} is not supported by {capability.id}."
    if (
        not args.dry_run
        and args.provider in capability.paper_for(args.paper).blocked_live_providers
    ):
        return (
            f"{args.provider} is temporarily unavailable for {capability.id} "
            f"paper {args.paper}. Choose another provider or use preview mode."
        )
    if capability.uses_ai and not args.dry_run and not args.model:
        return "Choose a model or run in preview mode."
    if (
        capability.uses_ai
        and args.provider in {"openai", "anthropic"}
        and not args.api_key
        and not args.dry_run
    ):
        name = "OpenAI" if args.provider == "openai" else "Anthropic"
        return f"Enter an {name} API key or use preview mode."
    return None


def _invoke_plugin(
    capability: GeneratorCapability,
    args: argparse.Namespace,
    output_dir: Path,
    *,
    checkpoint_path: Path,
) -> dict[str, Path]:
    generator_root = REPO_ROOT / "Resources" / capability.python_path
    entry_point = load_generator_entry_point(generator_root, capability.entry_point)
    client = (
        hosted_client(
            provider=args.provider,
            dry_run=args.dry_run,
            model=args.model,
            api_key=args.api_key,
            ollama_url=args.ollama_url,
        )
        if capability.uses_ai
        else None
    )
    request = FamilyGenerationRequest(
        paper=args.paper,
        syllabus_path=REPO_ROOT / "Resources" / capability.syllabus_path,
        output_dir=output_dir,
        seed=args.seed,
        model=args.model,
        ollama_url=args.ollama_url,
        dry_run=args.dry_run,
        progress=progress_emitter(),
        checkpoint_path=checkpoint_path,
        notes_source=Path(args.notes).expanduser() if args.notes else None,
        client=client,
    )

    generate = bind_generator_entry_point(
        entry_point,
        request,
        contract=capability.entry_point_contract,
        family_id=capability.id,
        uses_ai=capability.uses_ai,
    )
    emit_progress(
        f"Creating {capability.id} paper {args.paper}",
        stage="start",
        progress=0.02,
    )
    metrics = None
    if client is not None and environment_value("KELDIN_REQUEST_METRICS") == "1":
        metrics = RequestMetrics()
        client.request_metrics = metrics
    try:
        result = generate()
    finally:
        if metrics is not None:
            emit(
                "progress",
                stage="request_metrics",
                message="Collected model request totals",
                request_metrics=metrics.snapshot(),
            )
    if not isinstance(result, dict):
        raise TypeError(f"{capability.id} entry point did not return document paths")
    return {str(role): Path(path) for role, path in result.items()}


def checkpoint_path_for_job(
    args: argparse.Namespace,
    output_dir: Path,
    *,
    capability: GeneratorCapability | None = None,
) -> Path:
    namespace = (capability or generator_capability(args.subject)).checkpoint_namespace
    identity = {
        "assessment_review_version": ASSESSMENT_REVIEW_VERSION,
        "subject": args.subject,
        "paper": args.paper,
        "seed": args.seed,
        "provider": args.provider,
        "model": args.model,
    }
    if namespace is not None:
        identity[namespace.identity_key] = namespace.version
    checkpoint_root = getattr(args, "checkpoint_root", None)
    if checkpoint_root:
        # A new command has a fresh staging directory. Keep accepted work in
        # app-private storage, keyed to the same job inputs and Ollama endpoint.
        output_dir = absolute_user_path(checkpoint_root)
        identity["ollama_endpoint"] = getattr(args, "ollama_url", "")
        identity["notes"] = getattr(args, "notes", "")
        identity["parallel_local_reviews"] = environment_value(
            "KELDIN_PARALLEL_LOCAL_REVIEWS", ""
        )
    digest = hashlib.sha256(
        json.dumps(identity, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()[:20]
    path = (
        output_directory(output_dir, ".keldin-checkpoints")
        / f"{args.subject}-paper-{args.paper}-{digest}.json"
    )
    return namespace.apply(path) if namespace is not None else path


def finalize_generated_documents(
    *,
    args: argparse.Namespace,
    capability: GeneratorCapability,
    staging_dir: Path,
    output_dir: Path,
    paths: dict[str, Path],
) -> dict[str, Path]:
    paper = capability.paper_for(args.paper)
    expected = set(paper.output_roles)
    actual = set(paths)
    if actual != expected:
        raise RuntimeError(
            f"{args.subject} paper {args.paper} produced roles {sorted(actual)}; "
            f"expected {sorted(expected)}"
        )
    outside_staging = [
        str(path)
        for path in paths.values()
        if path.parent.absolute() != staging_dir.absolute() or path.is_symlink()
    ]
    if outside_staging:
        raise RuntimeError(
            "generator wrote outside its transaction directory: "
            + ", ".join(outside_staging)
        )
    missing = [str(path) for path in paths.values() if not path.is_file()]
    if missing:
        raise RuntimeError(
            "generator reported files that do not exist: " + ", ".join(missing)
        )

    assessment_path = paths.get("assessment_package")
    if assessment_path is None:
        raise RuntimeError("generator did not return an assessment package")
    assessment_validation = validate_assessment_package(
        assessment_path,
        subject=args.subject,
        paper_number=args.paper,
        preview=bool(args.dry_run),
        provider=None if args.dry_run else args.provider,
        model=None if args.dry_run else args.model,
        require_whole_paper_review=capability.uses_ai,
    )
    novelty_validation = (
        {
            "algorithm": "weighted-token-shingle-jaccard-v1",
            "threshold": 0.84,
            "historic_comparisons": 0,
            "nearest_match": None,
            "passed": None,
            "preview_skipped_history": True,
        }
        if args.dry_run
        else validate_package_novelty(
            assessment_path,
            history_root=output_dir,
            cross_generation_policy="repeat-practice-v1",
        )
    )

    pagination_validation = (
        conform_generated_documents(args.subject, args.paper, paths) or {}
    )
    presentation = (
        {
            role: validate_preview_pdf(path)
            for role, path in paths.items()
            if path.suffix.casefold() == ".pdf"
        }
        if args.dry_run
        else {}
    )
    pdf_validation = {
        role: validate_pdf_for_release(
            path,
            subject=args.subject,
            paper_number=args.paper,
            role=role,
        )
        for role, path in paths.items()
        if path.suffix.casefold() == ".pdf"
    }
    for role, pagination in pagination_validation.items():
        pdf_validation[role]["pagination_policy"] = pagination
    for role, evidence in presentation.items():
        pdf_validation[role]["presentation"] = evidence
    manifest_path = _write_package_manifest(
        args=args,
        capability=capability,
        paper=paper,
        staging_dir=staging_dir,
        paths=paths,
        pdf_validation=pdf_validation,
        assessment_validation=assessment_validation,
        novelty_validation=novelty_validation,
    )
    return publish_new_document_set(
        paths | {"package_manifest": manifest_path}, output_dir
    )


def _write_package_manifest(
    *,
    args: argparse.Namespace,
    capability: GeneratorCapability,
    paper: PaperContract,
    staging_dir: Path,
    paths: dict[str, Path],
    pdf_validation: dict[str, dict[str, Any]],
    assessment_validation: dict[str, Any],
    novelty_validation: dict[str, Any],
) -> Path:
    repository_commit = _repository_commit()
    gate_results = dict(paper.gates)
    qualification = paper.qualification
    uses_model = capability.uses_ai and not args.dry_run
    manifest = {
        "schema_version": 3,
        "created_at": datetime.now(UTC).isoformat(),
        "job_id": environment_value("KELDIN_JOB_ID", ""),
        "protocol_version": PROTOCOL_VERSION,
        "app": {
            "version": environment_value("KELDIN_APP_VERSION", None),
            "build": environment_value("KELDIN_APP_BUILD", None),
        },
        "backend": {
            "version": BACKEND_VERSION,
            "repository_commit": repository_commit,
        },
        "generator": {
            "id": capability.id,
            "manifest_version": capability.manifest_version,
            "entry_point": capability.entry_point,
            "content_mode": capability.content_mode,
            "subject_plugin": capability.subject_plugin,
            "board_profile": capability.board_profile,
            "specification_version": capability.specification_version,
            "blueprint_version": capability.blueprint_version,
            "version": _generator_version(capability),
            "repository_commit": repository_commit,
        },
        "request": {
            "subject": args.subject,
            "paper": args.paper,
            "seed": args.seed,
            "preview_mode": bool(args.dry_run),
            "provider": args.provider if uses_model else None,
            "model": args.model if uses_model else None,
        },
        "evidence": {
            "route_qualification": {
                "engineering_validated": qualification.engineering_validated,
                "visually_calibrated": qualification.visually_calibrated,
                "empirically_calibrated": qualification.empirically_calibrated,
                "gates": gate_results,
            },
            "artifact_checks": _saved_artifact_checks(
                preview=bool(args.dry_run),
                uses_model=uses_model,
                paths=paths,
                pdf_validation=pdf_validation,
                assessment_validation=assessment_validation,
                novelty_validation=novelty_validation,
            ),
            "reference_demand": assessment_validation.get("reference_demand"),
            "warning": (
                "Reference-demand checks describe this preview fixture, not "
                "live authoring or student-response validation."
                if args.dry_run
                else (
                    "Each item and the complete form are checked against aggregate "
                    "reference-paper demand patterns; equivalent difficulty is not "
                    "claimed without student-response calibration."
                )
            ),
            "assessment_validation": assessment_validation,
            "novelty_validation": novelty_validation,
        },
        "inputs": {
            "syllabus": capability.syllabus_path,
            "syllabus_sha256": _sha256(
                REPO_ROOT / "Resources" / capability.syllabus_path
            ),
            "generator_registry_sha256": _sha256(
                REPO_ROOT / "Resources" / "generator-registry.json"
            ),
            "layout_profile_sha256": _sha256(
                REPO_ROOT / "Resources" / "layout-master-runtime.json"
            ),
            "reference_demand_profile_sha256": _sha256(
                REPO_ROOT / "Resources" / capability.reference_demand_profile
            ),
            "assessment_schema": "Backend.Core.exam_blueprints:v3",
            "assessment_package_schema": 1,
            "blueprint_version": capability.blueprint_version,
            "prompt_version": f"Backend.Core.ai_assessment:v15-{NUMERIC_INTEGRITY_VERSION}:{ASSESSMENT_REVIEW_VERSION}",
            "validator": "Backend.Core.pdf_validation:v2",
        },
        "outputs": {
            role: {
                "filename": path.name,
                "sha256": _sha256(path),
                "bytes": path.stat().st_size,
                "pdf_validation": pdf_validation.get(role),
            }
            for role, path in paths.items()
        },
    }
    manifest_path = staging_dir / (
        f"{args.subject.replace('_', '-')}-paper-{args.paper}-package.json"
    )
    # Each job stages in a fresh directory. Never overwrite a plugin output
    # or follow a symlink at the reserved manifest name.
    with manifest_path.open("x", encoding="utf-8") as stream:
        json.dump(manifest, stream, indent=2, sort_keys=True)
        stream.write("\n")
    return manifest_path


def _saved_artifact_checks(
    *,
    preview: bool,
    uses_model: bool,
    paths: dict[str, Path],
    pdf_validation: dict[str, dict[str, Any]],
    assessment_validation: dict[str, Any],
    novelty_validation: dict[str, Any],
) -> dict[str, GateState]:
    def check(value: Any) -> GateState:
        if value is True:
            return GateState.PASSED
        if value is False:
            return GateState.FAILED
        return GateState.NOT_RUN

    pdf_roles = {
        role for role, path in paths.items() if path.suffix.casefold() == ".pdf"
    }
    authoring = assessment_validation.get("authoring_provenance") or {}
    has_model_authored_items = uses_model and any(
        authoring.get(key, 0) > 0
        for key in ("ai_authored_items", "ai_authored_stem_items")
    )
    reference_demand = assessment_validation.get("reference_demand") or {}
    demand_passed = (
        False
        if reference_demand.get("evidence_state") == "insufficient"
        else reference_demand.get("passed")
    )
    compared_history = (
        not preview and novelty_validation.get("historic_comparisons", 0) > 0
    )
    return {
        "assessment_package": check(assessment_validation.get("fingerprints_verified")),
        "pdf": GateState.PASSED
        if pdf_roles and pdf_roles <= pdf_validation.keys()
        else GateState.NOT_RUN,
        "live_authoring": GateState.PASSED
        if has_model_authored_items
        else GateState.NOT_RUN,
        "within_paper_duplicates": check(novelty_validation.get("within_paper_passed"))
        if not preview
        else GateState.NOT_RUN,
        "originality_against_history": check(novelty_validation.get("passed"))
        if compared_history
        else GateState.NOT_RUN,
        "fixture_reference_demand": check(demand_passed)
        if preview
        else GateState.NOT_RUN,
        "reference_demand": check(demand_passed) if not preview else GateState.NOT_RUN,
        "visual": GateState.NOT_RUN,
        "expert_review": GateState.NOT_RUN,
        "student_calibration": GateState.NOT_RUN,
    }


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _repository_commit() -> str | None:
    # A packaged build has no checkout. Never probe its parent directories
    # or launch a developer tool from inside the application sandbox.
    if getattr(sys, "frozen", False) or not (REPO_ROOT / ".git").exists():
        return None
    try:
        result = subprocess.run(
            [
                "/usr/bin/git" if sys.platform == "darwin" else "git",
                "rev-parse",
                "HEAD",
            ],
            cwd=REPO_ROOT,
            check=True,
            capture_output=True,
            text=True,
            timeout=2,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() or None


def _generator_version(capability: GeneratorCapability) -> str | None:
    pyproject = REPO_ROOT / "Resources" / capability.python_path / "pyproject.toml"
    try:
        value = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        return str(value["project"]["version"])
    except (OSError, KeyError, tomllib.TOMLDecodeError):
        return None


def emit_generated_files(paths: dict[str, Path]) -> None:
    for role, path in paths.items():
        emit("file", role=role, path=str(path))
    emit_progress("Creation complete", stage="done", progress=1.0)
    emit("done", message="Creation complete.")
