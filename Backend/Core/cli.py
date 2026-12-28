# Parse backend commands and dispatch generation, model and reference operations.

from __future__ import annotations

import argparse
import os
import signal
import sys
from collections.abc import Callable
from pathlib import Path

from Backend.Core.benchmark import handle_benchmark
from Backend.Core.events import BACKEND_VERSION, emit
from Backend.Core.generator_entry_points import load_generator_entry_point
from Backend.Core.generator_registry import generator_capabilities, generator_subjects
from Backend.Core.legacy_migration import environment_value
from Backend.Core.mlx_download_info import handle_mlx_download_info
from Backend.Core.mlx_setup import (
    MLX_RUNTIME_PROBE_COMMAND,
    handle_mlx_runtime_probe,
    handle_mlx_status,
    handle_setup_mlx,
)
from Backend.Core.model_recommendations import (
    default_ollama_model,
    handle_local_model_guidance,
)
from Backend.Core.offline import check_command, offline_mode, restrict_bridge_process
from Backend.Core.ollama import (
    OLLAMA_API,
    handle_list_models,
    handle_ollama_status,
    handle_pull_model,
)
from Backend.Core.paths import REPO_ROOT
from Backend.Core.subject_plugins import discover_subject_plugin

DEFAULT_OUTPUT_DIR = Path.home() / "Downloads"
DEFAULT_MODEL = environment_value("KELDIN_DEFAULT_MODEL", default_ollama_model())
DEFAULT_OLLAMA_URL = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
DEFAULT_BENCHMARK_DURATION_SECONDS = 30.0


def handle_generate(args: argparse.Namespace) -> int:
    # Polling local models and checking memory must not import the paper
    # renderer or authoring engine alongside an already running job.
    from Backend.Core.generation import handle_generate as generate

    return generate(args)


def _credential_options(parser: argparse.ArgumentParser) -> None:
    credentials = parser.add_mutually_exclusive_group()
    credentials.add_argument(
        "--api-key", default=environment_value("KELDIN_API_KEY", "")
    )
    credentials.add_argument(
        "--api-key-stdin",
        action="store_true",
        help="Read one hosted provider key from standard input instead of the environment.",
    )


def _read_provider_key() -> str:
    # The app closes its private pipe before launching this single-command helper.
    # A CLI caller may also supply a single line ending, as with a password manager.
    raw = sys.stdin.buffer.read(4099).removesuffix(b"\n").removesuffix(b"\r")
    if not 1 <= len(raw) <= 4096 or not all(33 <= byte <= 126 for byte in raw):
        raise ValueError("Invalid provider key")
    return raw.decode("ascii")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="JSON-lines bridge for Keldin.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    custom_sources = subparsers.add_parser("inspect-custom-assessment")
    custom_sources.add_argument(
        "--source", action="append", nargs=2, metavar=("ROLE", "PDF"), required=True
    )
    custom_sources.set_defaults(handler=handle_custom_assessment_sources)

    custom_page = subparsers.add_parser(
        "inspect-custom-page-layout",
        help="Analyze one selected PDF page with local Ollama",
    )
    custom_page.add_argument(
        "--source", nargs=2, metavar=("ROLE", "PDF"), required=True
    )
    custom_page.add_argument("--sha256", required=True)
    custom_page.add_argument("--page", type=int, required=True)
    custom_page.add_argument("--model", required=True)
    custom_page.set_defaults(handler=handle_custom_page_layout)

    guidance = subparsers.add_parser("local-model-guidance")
    guidance.set_defaults(handler=handle_local_model_guidance)

    status = subparsers.add_parser("ollama-status")
    status.add_argument("--ollama-url", default=OLLAMA_API)
    status.add_argument("--allow-remote", action="store_true")
    status.set_defaults(handler=handle_ollama_status)

    bundle_check = subparsers.add_parser(
        "bundle-check",
        help=argparse.SUPPRESS,
    )
    bundle_check.set_defaults(handler=handle_bundle_check)

    models = subparsers.add_parser("list-models")
    models.add_argument("--ollama-url", default=OLLAMA_API)
    models.add_argument("--allow-remote", action="store_true")
    models.set_defaults(handler=handle_list_models)

    pull = subparsers.add_parser("pull-model")
    pull.add_argument("--model", required=True)
    pull.add_argument("--ollama-url", default=OLLAMA_API)
    pull.set_defaults(handler=handle_pull_model)

    mlx_setup = subparsers.add_parser("setup-mlx")
    mlx_setup.add_argument("--model", required=True)
    mlx_setup.add_argument("--revision")
    mlx_setup.add_argument("--local-only", action="store_true")
    mlx_setup.set_defaults(handler=handle_setup_mlx)

    mlx_status = subparsers.add_parser("mlx-status")
    mlx_status.set_defaults(handler=handle_mlx_status)

    mlx_probe = subparsers.add_parser(MLX_RUNTIME_PROBE_COMMAND, help=argparse.SUPPRESS)
    mlx_probe.add_argument(
        "--metadata-only", action="store_true", help=argparse.SUPPRESS
    )
    mlx_probe.set_defaults(handler=handle_mlx_runtime_probe)

    mlx_info = subparsers.add_parser("mlx-download-info")
    mlx_info.add_argument("--model", required=True)
    mlx_info.set_defaults(handler=handle_mlx_download_info)

    benchmark = subparsers.add_parser("benchmark")
    benchmark.add_argument(
        "--duration", type=float, default=DEFAULT_BENCHMARK_DURATION_SECONDS
    )
    benchmark.add_argument("--output", default=str(DEFAULT_OUTPUT_DIR))
    benchmark.set_defaults(handler=handle_benchmark)

    generate = subparsers.add_parser("generate")
    generate.add_argument(
        "--subject",
        choices=generator_subjects(),
        required=True,
    )
    generate.add_argument("--paper", default="1")
    generate.add_argument("--output", default=str(DEFAULT_OUTPUT_DIR))
    generate.add_argument(
        "--checkpoint-root",
        help="Private parent folder for offline recovery checkpoints",
    )
    generate.add_argument("--seed", type=int, default=None)
    generate.add_argument("--model", default=DEFAULT_MODEL)
    generate.add_argument(
        "--provider",
        choices=["ollama", "openai", "anthropic", "apple", "apple_intelligence"],
        default="ollama",
    )
    _credential_options(generate)
    generate.add_argument("--ollama-url", default=DEFAULT_OLLAMA_URL)
    generate.add_argument("--dry-run", action="store_true")
    generate.add_argument("--notes", default="")
    generate.set_defaults(handler=handle_generate)

    if getattr(sys, "frozen", False):
        return parser

    assessment = subparsers.add_parser(
        "generate-assessment", help="Generate a national-framework practice assessment"
    )
    assessment.add_argument("--assessment", required=True)
    assessment.add_argument("--reference-index", type=Path, required=True)
    assessment.add_argument("--output", default=str(DEFAULT_OUTPUT_DIR))
    assessment.add_argument("--seed", type=int, required=True)
    assessment.add_argument("--model", default=DEFAULT_MODEL)
    assessment.add_argument(
        "--provider",
        choices=[
            "ollama",
            "apple",
            "apple_intelligence",
            "openai",
            "anthropic",
            "deepseek",
            "application-owned",
        ],
        default="ollama",
        help="Model provider; application-owned is reserved for historical catalogue replay",
    )
    assessment.add_argument(
        "--authoring-version", choices=["v36", "v32"], default="v36"
    )
    _credential_options(assessment)
    assessment.add_argument("--ollama-url", default=DEFAULT_OLLAMA_URL)
    assessment.add_argument("--large-print", action="store_true")
    assessment.add_argument(
        "--repeat-practice",
        action="store_true",
        help="Use saved family exclusions to prefer unused families, then allow repetition without cross-history comparison",
    )
    assessment.add_argument(
        "--exclude-family",
        type=int,
        choices=range(5),
        action="append",
        default=[],
        help="Exclude a French practice family already saved in the app library",
    )
    assessment.add_argument("--allow-remote", action="store_true")
    assessment.set_defaults(handler=handle_framework_generate)
    references = subparsers.add_parser(
        "prepare-french-references",
        help="Download the registered official French reference PDFs",
    )
    references.add_argument("--output", type=Path, required=True)
    references.set_defaults(handler=handle_french_references)
    review = subparsers.add_parser(
        "review-french-assessment",
        help="Record a hash-bound human review of a French assessment bundle",
    )
    review.add_argument("--manifest", type=Path, required=True)
    review.add_argument("--reviewer", required=True)
    review.add_argument(
        "--decision", choices=["approved", "revise", "rejected"], required=True
    )
    review.add_argument("--scores-json", required=True)
    review.add_argument("--notes", required=True)
    review.set_defaults(handler=handle_french_review)
    return parser


def handle_custom_assessment_sources(args: argparse.Namespace) -> int:
    from Backend.Core.custom_assessment_evidence import inspect_custom_files

    try:
        evidence = inspect_custom_files(
            [(role, Path(filename)) for role, filename in args.source]
        )
    except ValueError as error:
        emit("error", code="custom_source_rejected", message=str(error))
        return 1
    emit(
        "custom_assessment_sources",
        sources=[
            {
                "role": doc.role,
                "sha256": doc.sha256,
                "page_count": len(doc.pages),
                "pages_without_text": [
                    page.number for page in doc.pages if not page.text
                ],
            }
            for doc in evidence
        ],
    )
    return 0


def handle_framework_generate(args: argparse.Namespace) -> int:
    from Backend.Core.france.runtime import handle_generate_assessment

    return handle_generate_assessment(args)


def handle_custom_page_layout(args: argparse.Namespace) -> int:
    from hashlib import sha256

    from Backend.Core.custom_assessment_evidence import read_custom_source
    from Backend.Core.custom_assessment_vision import analyze_custom_source_page
    from Backend.Core.ollama_admission import ResourceAdmissionError

    role, filename = args.source
    try:
        source = read_custom_source(role, Path(filename))
        if sha256(source.content).hexdigest() != args.sha256:
            raise ValueError("The source has changed. Inspect the PDF again.")
        observation = analyze_custom_source_page(source, args.page, model=args.model)
    except ResourceAdmissionError as error:
        emit("error", code=error.code, message=str(error))
        return 1
    except ValueError as error:
        emit("error", code="custom_layout_rejected", message=str(error))
        return 1
    emit(
        "custom_page_layout",
        role=observation.role,
        sha256=observation.document_sha256,
        page=observation.page,
        model=observation.model,
        layout=observation.layout,
    )
    return 0


def handle_french_references(args: argparse.Namespace) -> int:
    from Backend.Core.france.corpus import ingest

    try:
        report = ingest(
            REPO_ROOT / "Resources/france/nsi/source-register.json", args.output
        )
        if report["failures"]:
            emit(
                "error",
                code="french_sources_incomplete",
                message="Téléchargement incomplet : "
                + "; ".join(item["error"] for item in report["failures"]),
            )
            return 1
        emit(
            "done",
            message="Sources initiales préparées. L'archive complète reste en cours de vérification.",
        )
        return 0
    except Exception as error:
        emit("error", message=str(error), code="french_sources_failed")
        return 1


def handle_french_review(args: argparse.Namespace) -> int:
    from Backend.Core.france.teacher_review import handle_record_review

    return handle_record_review(args)


# Check the shipped UK generators. Source runs also probe the research archive.
def handle_bundle_check(_args: argparse.Namespace) -> int:
    loaded: list[str] = []
    errors: list[str] = []
    try:
        from Backend.Core.level_of_response import load_level_policies

        load_level_policies(REPO_ROOT / "Resources" / "level-of-response-policies.json")
    except Exception as error:
        errors.append(f"UK marking policy: {error}")
    for capability in generator_capabilities().values():
        generator_root = REPO_ROOT / "Resources" / capability.python_path
        try:
            discover_subject_plugin(capability.subject_plugin)
            load_generator_entry_point(generator_root, capability.entry_point)
            syllabus = REPO_ROOT / "Resources" / capability.syllabus_path
            if not syllabus.is_file():
                raise FileNotFoundError(f"missing syllabus {capability.syllabus_path}")
            loaded.append(capability.backend_subject)
        except Exception as error:
            errors.append(f"{capability.backend_subject}: {error}")
    french_families = 0
    french_version = None
    if not getattr(sys, "frozen", False):
        try:
            french_families, french_version = _check_archived_french_catalogue()
        except Exception as error:
            errors.append(f"French NSI: {error}")
    emit(
        "bundle_status",
        healthy=not errors,
        generators=loaded,
        french_case_families=french_families,
        french_prompt_version=french_version,
        errors=errors,
        message=(
            f"Loaded {len(loaded)} generator families."
            if not errors
            else "Generator bundle validation failed."
        ),
    )
    return 0 if not errors else 1


def _check_archived_french_catalogue() -> tuple[int, str]:
    french_families = 0
    from Backend.Core.france.database_case_authoring import (
        catalogue_digest as database_digest,
    )
    from Backend.Core.france.database_case_prose import render_case
    from Backend.Core.france.system_case_authoring import (
        catalogue_digest as system_digest,
    )
    from Backend.Core.france.system_case_prose import render_case as render_system
    from Backend.Core.france.tree_case_authoring import (
        catalogue_digest as tree_digest,
    )
    from Backend.Core.france.tree_case_prose import render_case as render_tree

    # Import success alone cannot detect missing correction source in a
    # frozen helper. Render all three families without touching user data.
    for seed in range(270100, 270103):
        render_tree(seed)
        render_case(seed)
        render_system(seed)
    for catalogue in (tree_digest, database_digest, system_digest):
        catalogue()
    from Backend.Core.france import expanded_pipeline
    from Backend.Core.france.nsi import NSIExercise

    # Keep historical probes above, then check every currently public family.
    # This also exercises inspected correction code and byte-bound sources.
    french_version = expanded_pipeline.VERSION
    for seed in range(270100, 270100 + expanded_pipeline.FAMILY_COUNT):
        _, _, exercises = expanded_pipeline._source(seed)
        for exercise in exercises:
            NSIExercise.model_validate(exercise)
        french_families += 1
    expanded_pipeline._catalogue()
    return french_families, french_version


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    # A bridge process serves one command. Library callers using main(argv)
    # must not inherit permanent audit hooks or changes to their environment.
    if argv is None and (
        offline_mode()
        or args.command in {"inspect-custom-assessment", "inspect-custom-page-layout"}
    ):
        restrict_bridge_process()
    if args.handler is handle_mlx_runtime_probe:
        return handle_mlx_runtime_probe(args)
    emit(
        "hello",
        backend_version=BACKEND_VERSION,
        capabilities=["cancel", "eta", "manifest", "transactional-output"],
        message="Backend ready",
    )
    handler: Callable[[argparse.Namespace], int] = args.handler
    if offline_mode():
        try:
            check_command(args)
        except ValueError as error:
            emit("error", code="offline_mode", message=str(error))
            return 1
    if getattr(args, "api_key_stdin", False):
        if (
            offline_mode()
            or getattr(args, "dry_run", False)
            or args.provider not in {"openai", "anthropic", "deepseek"}
        ):
            emit(
                "error",
                code="invalid_credential_source",
                message="A key is only needed for live hosted generation.",
            )
            return 1
        try:
            args.api_key = _read_provider_key()
        except (AttributeError, OSError, ValueError):
            emit(
                "error",
                code="invalid_provider_key",
                message="Check the provider API key and try again.",
            )
            return 1
    try:
        return handler(args)
    except KeyboardInterrupt:
        emit("error", message="Backend operation cancelled.")
        return 128 + signal.SIGINT


if __name__ == "__main__":
    raise SystemExit(main())
