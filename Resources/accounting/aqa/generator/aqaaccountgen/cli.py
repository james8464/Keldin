# Connect AQA Accounting generation to the shared backend workflow.

from __future__ import annotations

from dataclasses import replace
from functools import partial
from pathlib import Path

from aqaaccountgen.configs import load_rule
from aqaaccountgen.generator import build_paper, redundant_budget_leakage
from aqaaccountgen.render_pdf import render_mark_scheme, render_question_paper
from aqaaccountgen.syllabus import load_syllabus
from Backend.Core.family_adapter import ArtifactSpec, FamilyAdapter, run_family_adapter
from Backend.Core.family_contracts import ProgressCallback
from Backend.Core.json_client import JSONGenerationClient
from Backend.Core.model_recommendations import default_ollama_model
from Backend.Core.paper_review_contract import BoundedStagedReview


def _artifacts(generated, _context, _syllabus, paper: str) -> tuple[ArtifactSpec, ...]:
    stem = f"aqa-accounting-paper-{paper}"
    return (
        ArtifactSpec(
            "question_paper",
            f"{stem}-question-paper.pdf",
            lambda path: render_question_paper(generated, path),
            "Rendering question paper",
        ),
        ArtifactSpec(
            "mark_scheme",
            f"{stem}-mark-scheme.pdf",
            lambda path: render_mark_scheme(generated, path),
            "Rendering mark scheme",
        ),
    )


ADAPTER = FamilyAdapter(
    id="aqa/accounting",
    subject_label="AQA A-level Accounting",
    backend_subject="accounting_aqa",
    load_message="Loading AQA Accounting specification map",
    build_message="Building AQA 7127 paper blueprint",
    prompt_version="ai-assessment-v17-accounting-prime-entry",
    load_syllabus=load_syllabus,
    load_rule=load_rule,
    build=build_paper,
    artifacts=_artifacts,
    stem=lambda _rule, paper: f"aqa-accounting-paper-{paper}",
)
_LIVE_ADAPTER = replace(
    ADAPTER,
    build=partial(build_paper, live_choice_credit=True),
    prompt_version="aqa-accounting-client-decisions-v3",
    redundant_whole_paper_finding=redundant_budget_leakage,
    review_fixed_items_first=lambda rule: rule.id == "paper_2",
    staged_paper_review=lambda rule: (
        BoundedStagedReview(
            payload_bytes=5_500,
            compact_owner_ids=True,
            verify_same_item_findings=True,
            verify_cross_item_findings=True,
        )
        if rule.id == "paper_2"
        else BoundedStagedReview(
            payload_bytes=12_000,
            verify_same_item_findings=True,
            verify_cross_item_findings=True,
        )
    ),
)


def generate_package(
    *,
    paper: str,
    syllabus_path: Path,
    output_dir: Path,
    seed: int | None = None,
    model: str = default_ollama_model(),
    ollama_url: str = "http://localhost:11434",
    dry_run: bool = True,
    progress: ProgressCallback | None = None,
    client: JSONGenerationClient | None = None,
    checkpoint_path: Path | None = None,
) -> dict[str, Path]:
    return run_family_adapter(
        ADAPTER if dry_run else _LIVE_ADAPTER,
        paper=paper,
        syllabus_path=syllabus_path,
        output_dir=output_dir,
        seed=seed,
        model=model,
        ollama_url=ollama_url,
        dry_run=dry_run,
        progress=progress,
        client=client,
        checkpoint_path=checkpoint_path,
    )
