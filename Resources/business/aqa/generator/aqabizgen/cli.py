# Connect AQA Business generation to the shared backend workflow.

from __future__ import annotations

from pathlib import Path

from aqabizgen.configs import load_rule
from aqabizgen.generator import build_paper, sales_periods, validate_paper
from aqabizgen.render_pdf import (
    render_mark_scheme,
    render_question_paper,
    render_source_booklet,
)
from aqabizgen.syllabus import Syllabus, load_syllabus
from Backend.Core.exam_blueprints import GeneratedPaper, PaperRule
from Backend.Core.family_adapter import ArtifactSpec, FamilyAdapter, run_family_adapter
from Backend.Core.family_contracts import ProgressCallback
from Backend.Core.generation_requests import GenerationRequest, request_json
from Backend.Core.generator_entry_points import FamilyGenerationRequest
from Backend.Core.json_client import JSONGenerationClient
from Backend.Core.model_recommendations import default_ollama_model
from Backend.Core.paper_review_contract import BoundedStagedReview


def _artifacts(generated, _context, _syllabus, paper: str) -> tuple[ArtifactSpec, ...]:
    stem = f"aqa-business-paper-{paper}"
    values = [
        ArtifactSpec(
            "question_paper",
            f"{stem}-question-paper.pdf",
            lambda path: render_question_paper(generated, path),
            "Rendering question paper",
        )
    ]
    if paper == "3":
        values.append(
            ArtifactSpec(
                "source_booklet",
                f"{stem}-source-booklet.pdf",
                lambda path: render_source_booklet(generated, path),
                "Rendering source booklet",
            )
        )
    values.append(
        ArtifactSpec(
            "mark_scheme",
            f"{stem}-mark-scheme.pdf",
            lambda path: render_mark_scheme(generated, path),
            "Rendering mark scheme",
        )
    )
    return tuple(values)


def _select_sales_period(
    paper: GeneratedPaper,
    rule: PaperRule,
    syllabus: Syllabus,
    client: JSONGenerationClient,
) -> GeneratedPaper:
    if paper.paper_id != "paper_2":
        return paper
    case = paper.sections[1].options[0]
    periods = sales_periods(case.chart_values)
    if len(periods) < 2:
        return paper
    readings = ", ".join(
        f"{year} = {value}"
        for year, value in zip(case.chart_labels, case.chart_values, strict=True)
    )
    choice = request_json(
        client,
        GenerationRequest(
            "Design a three-mark percentage change calculation. Pick a period "
            "that illustrates a change in sales volume. Use one of the listed "
            "periods. Do not solve it.\n"
            f"{case.chart_title}: {readings}\nPeriods: {', '.join(periods)}",
            "authoring_component",
            {
                "type": "object",
                "properties": {"period": {"type": "string", "enum": list(periods)}},
                "required": ["period"],
                "additionalProperties": False,
            },
            generation_seed=paper.seed,
            output_budget=32,
        ),
    )
    period = choice.get("period")
    if (
        choice.keys() != {"period"}
        or not isinstance(period, str)
        or period not in periods
    ):
        raise ValueError("Choose a listed sales period for Business question 02.1")
    return build_paper(rule, syllabus, paper.seed, sales_period=period)


ADAPTER = FamilyAdapter(
    id="aqa/business",
    subject_label="AQA A-level Business",
    backend_subject="business_aqa",
    load_message="Loading AQA Business specification map",
    build_message="Building AQA 7132 paper blueprint",
    prompt_version="aqa-business-forecast-v12",
    load_syllabus=load_syllabus,
    load_rule=load_rule,
    build=lambda rule, syllabus, seed: build_paper(rule, syllabus, seed),
    validate=validate_paper,
    select_variant=_select_sales_period,
    artifacts=_artifacts,
    stem=lambda _rule, paper: f"aqa-business-paper-{paper}",
    staged_paper_review=lambda _rule: BoundedStagedReview(
        payload_bytes=12_000,
        compact_owner_ids=True,
        verify_same_item_findings=True,
        verify_cross_item_findings=True,
    ),
)


def generate_package(
    *,
    paper: str,
    syllabus_path: Path,
    output_dir: Path,
    seed: int | None,
    model: str = default_ollama_model(),
    ollama_url: str = "http://localhost:11434",
    dry_run: bool = True,
    progress: ProgressCallback | None = None,
    client: JSONGenerationClient | None = None,
    checkpoint_path: Path | None = None,
) -> dict[str, Path]:
    return generate_request(
        FamilyGenerationRequest(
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
    )


def generate_request(request: FamilyGenerationRequest) -> dict[str, Path]:
    return run_family_adapter(
        ADAPTER,
        paper=request.paper,
        syllabus_path=request.syllabus_path,
        output_dir=request.output_dir,
        seed=request.seed,
        model=request.model,
        ollama_url=request.ollama_url,
        dry_run=request.dry_run,
        progress=request.progress,
        client=request.client,
        checkpoint_path=request.checkpoint_path,
    )
