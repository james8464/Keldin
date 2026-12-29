# Run subject-family hooks through shared authoring, validation and rendering steps.

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Protocol, cast
from unicodedata import normalize

from Backend.Core.ai_assessment import (
    ASSESSMENT_REVIEW_VERSION,
    AssessmentLLMClient,
    GenerationPolicy,
    generate_unique_paper,
    regenerate_generic_paper_item,
)
from Backend.Core.assessment_checkpoints import (
    AssessmentCheckpointStore,
    identity_for_blueprint,
)
from Backend.Core.assessment_package import (
    whole_paper_review_items,
    write_assessment_package,
)
from Backend.Core.document_publication import publish_document_set
from Backend.Core.exam_blueprints import GeneratedPaper, PaperRule
from Backend.Core.family_contracts import ArtifactSpec as ArtifactSpec
from Backend.Core.family_contracts import BuildResult as BuildResult
from Backend.Core.family_contracts import FamilyAdapter as FamilyAdapter
from Backend.Core.family_contracts import ProgressCallback as ProgressCallback
from Backend.Core.item_stage_checkpoints import (
    checkpoint_stage,
    discard_stages,
    whole_paper_repair_stage,
)
from Backend.Core.json_client import JSONGenerationClient
from Backend.Core.model_recommendations import default_ollama_model
from Backend.Core.numeric_integrity import NUMERIC_INTEGRITY_VERSION
from Backend.Core.preview_presentation import preview_presentation, validate_preview_pdf
from Backend.Core.providers import HostedLLMClient
from Backend.Core.reference_demand import ReferenceDemandProfile, profile_for
from Backend.Core.render_transaction import render_pdf_atomically
from Backend.Core.whole_paper_review import (
    PaperFinding,
    PaperRepairRejected,
    ReviewedPaper,
    ReviewItem,
    multipart_review_owner,
    review_and_repair_paper,
)


class _TopicSyllabus(Protocol):
    @property
    def topics(self) -> Iterable[object]: ...
    @property
    def topic_ids(self) -> Iterable[str]: ...


class _OutputNames:
    """Reserve the whole document set's names, including on case-folded volumes."""

    def __init__(self) -> None:
        self._roles: set[str] = set()
        self._filenames: set[str] = set()

    def add(self, role: str, filename: str) -> None:
        if not filename or filename == ".." or Path(filename).name != filename:
            raise ValueError("Artifact filenames must be direct children")
        if role in self._roles:
            raise ValueError("Family output roles must be distinct")
        key = normalize("NFD", normalize("NFD", filename).casefold())
        if key in self._filenames:
            raise ValueError("Family output filenames must be distinct")
        self._roles.add(role)
        self._filenames.add(key)


def _check_staged_files(paths: dict[str, Path], directory: Path) -> None:
    parent = directory.resolve()
    if any(
        path.is_symlink() or not path.is_file() or path.resolve().parent != parent
        for path in paths.values()
    ):
        raise ValueError("Family outputs must be files inside their staging directory")


def run_family_adapter[Syllabus, Rule, Assessment, Context](
    adapter: FamilyAdapter[Syllabus, Rule, Assessment, Context],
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
    emit = progress or (lambda _message: None)
    emit(adapter.load_message)
    syllabus = adapter.load_syllabus(syllabus_path)
    rule = adapter.load_rule(paper)
    effective_seed = adapter.resolve_seed(seed) if adapter.resolve_seed else seed
    if adapter.seed_message is not None:
        emit(adapter.seed_message(effective_seed))
    emit(adapter.build_message)
    built = adapter.build(rule, syllabus, effective_seed)
    if isinstance(built, BuildResult):
        assessment, context = built.assessment, built.context
    else:
        assessment, context = built, None
    original = assessment

    # Specialised papers do not enter the shared fixed-item preflight. Use
    # their existing blueprint validator before either authoring or checkpoint
    # setup, and keep the separate validation of the generated assessment.
    if not dry_run and adapter.improve is not None and adapter.validate is not None:
        emit("Checking the paper blueprint before generation")
        adapter.validate(original, rule, syllabus)

    # Preview uses the seeded blueprint and makes no authoring requests.
    question_client = client
    demand_profile = None
    generation_policy = GenerationPolicy(
        require_independent_solution=True,
        require_difficulty_review=True,
        review_fixed_items_first=(
            adapter.review_fixed_items_first(rule)
            if adapter.review_fixed_items_first is not None
            else False
        ),
    )
    if dry_run:
        emit(adapter.preview_message)
    else:
        emit(f"Generating and independently reviewing questions with {model}")
        factory = adapter.client_factory or _hosted_client
        question_client = question_client or factory(model, ollama_url)
        # Resumed items must match the family blueprint, provider and review versions.
        identity_payload = (
            adapter.checkpoint_identity(assessment, rule, paper)
            if adapter.checkpoint_identity
            else assessment
        )
        checkpoint_store = (
            AssessmentCheckpointStore(
                checkpoint_path,
                identity_for_blueprint(
                    identity_payload,
                    provider=str(getattr(question_client, "provider", "ollama")),
                    model=str(getattr(question_client, "model", model)),
                    prompt_version=(
                        f"{adapter.prompt_version}:{NUMERIC_INTEGRITY_VERSION}:"
                        f"{ASSESSMENT_REVIEW_VERSION}"
                    ),
                ),
            )
            if checkpoint_path is not None
            else None
        )
        if adapter.improve is not None:
            if adapter.calibrate_difficulty is None:
                raise ValueError(
                    f"{adapter.id} has a custom AI pipeline without a "
                    "reference-demand reviewer"
                )
            assessment = adapter.improve(
                assessment,
                syllabus,
                rule,
                question_client,
                progress,
                checkpoint_store,
            )
            assessment = adapter.calibrate_difficulty(
                assessment,
                syllabus,
                rule,
                question_client,
                progress,
                checkpoint_store,
            )
        else:
            select = adapter.select_variant
            if (
                select is not None
                and getattr(question_client, "compact_local_ollama", False) is True
            ):
                # Freeze the selected source inputs before preflight. Resuming a
                # paper replays the choice through the same blueprint checks.
                original = assessment = checkpoint_stage(
                    checkpoint_store,
                    "blueprint",
                    "authoring",
                    lambda: select(assessment, rule, syllabus, question_client),
                )
            demand_profile = profile_for(adapter.id, paper)
            assessment = cast(
                Assessment,
                generate_unique_paper(
                    cast(GeneratedPaper, assessment),
                    rule=cast(PaperRule, rule),
                    syllabus_topics=cast(_TopicSyllabus, syllabus).topics,
                    syllabus_topic_ids=cast(_TopicSyllabus, syllabus).topic_ids,
                    client=cast(AssessmentLLMClient, question_client),
                    subject=adapter.subject_label,
                    progress=progress,
                    checkpoint_store=checkpoint_store,
                    policy=generation_policy,
                    demand_profile=demand_profile,
                ),
            )

    if adapter.validate is not None:
        emit(adapter.validation_message)
        adapter.validate(assessment, rule, syllabus)

    reviewed = None
    if not dry_run and question_client is not None:
        assessment, reviewed = _review_family_paper(
            adapter,
            paper=paper,
            original=original,
            assessment=assessment,
            rule=rule,
            syllabus=syllabus,
            question_client=question_client,
            progress=progress,
            generation_policy=generation_policy,
            demand_profile=demand_profile,
            checkpoint_store=checkpoint_store,
        )

    return _publish_family_paper(
        adapter,
        paper=paper,
        rule=rule,
        assessment=assessment,
        context=context,
        syllabus=syllabus,
        output_dir=output_dir,
        dry_run=dry_run,
        emit=emit,
        question_client=question_client,
        model=model,
        reviewed=reviewed,
    )


def _review_family_paper[Syllabus, Rule, Assessment, Context](
    adapter: FamilyAdapter[Syllabus, Rule, Assessment, Context],
    *,
    paper: str,
    original: Assessment,
    assessment: Assessment,
    rule: Rule,
    syllabus: Syllabus,
    question_client: JSONGenerationClient,
    progress: ProgressCallback | None,
    generation_policy: GenerationPolicy,
    demand_profile: ReferenceDemandProfile | None,
    checkpoint_store: AssessmentCheckpointStore | None,
) -> tuple[Assessment, ReviewedPaper]:
    emit = progress or (lambda _message: None)
    emit("Reviewing the assembled question paper and mark scheme")

    def project(value: Assessment) -> tuple[ReviewItem, ...]:
        return whole_paper_review_items(
            value, subject=adapter.backend_subject, paper_number=paper
        )

    repair_route = adapter.repair_whole_paper_item
    check_route = adapter.check_whole_paper_finding
    redundant_route = adapter.redundant_whole_paper_finding
    owner = multipart_review_owner if repair_route is not None else None
    repair_stages: list[str] = []

    def check_finding(finding: PaperFinding) -> None:
        if check_route is not None:
            check_route(original, rule, finding)

    def review_progress(round_number: int, completed: int, total: int) -> None:
        phase = (
            "Reviewing the paper" if round_number == 1 else "Checking the revised paper"
        )
        emit(f"{phase}: {completed} of {total} checks complete")

    def redundant_finding(finding: PaperFinding) -> bool:
        return redundant_route is not None and redundant_route(
            assessment, rule, finding
        )

    def repair(
        item: ReviewItem, findings: tuple[PaperFinding, ...]
    ) -> tuple[ReviewItem, ...]:
        nonlocal assessment
        prior = project(assessment)
        if repair_route is not None:
            assessment = repair_route(
                original,
                assessment,
                syllabus,
                rule,
                question_client,
                progress,
                item.id,
                findings,
            )
        elif adapter.improve is not None:
            raise ValueError(
                f"whole-paper review found an unresolved issue at {item.id}"
            )
        else:
            if checkpoint_store is not None:
                repair_stages.append(whole_paper_repair_stage(item.id))
            assessment = cast(
                Assessment,
                regenerate_generic_paper_item(
                    cast(GeneratedPaper, original),
                    cast(GeneratedPaper, assessment),
                    item_id=item.id,
                    findings=findings,
                    rule=cast(PaperRule, rule),
                    syllabus_topics=cast(_TopicSyllabus, syllabus).topics,
                    syllabus_topic_ids=cast(_TopicSyllabus, syllabus).topic_ids,
                    client=cast(AssessmentLLMClient, question_client),
                    subject=adapter.subject_label,
                    policy=generation_policy,
                    demand_profile=demand_profile,
                    progress=progress,
                    stage_store=checkpoint_store,
                ),
            )
        after = project(assessment)
        owned_ids = {
            view.id
            for view in prior
            if (
                owner(view.id) == owner(item.id)
                if owner is not None
                else view.id == item.id
            )
        }
        if tuple(view for view in after if view.id not in owned_ids) != tuple(
            view for view in prior if view.id not in owned_ids
        ):
            raise ValueError("whole-paper repair changed an unrelated item")
        return tuple(view for view in after if view.id in owned_ids)

    try:
        reviewed = review_and_repair_paper(
            project(assessment),
            question_client,
            repair=repair,
            owner=owner,
            staged_evidence=(
                adapter.staged_paper_review(rule)
                if adapter.staged_paper_review is not None
                else False
            ),
            window_checkpoint=checkpoint_store,
            check_finding=check_finding if check_route is not None else None,
            redundant_finding=redundant_finding if redundant_route else None,
            review_progress=review_progress,
        )
    except PaperRepairRejected:
        # Preserve original items and verified review windows. Only the
        # rejected repair transaction needs fresh model responses.
        if checkpoint_store is not None:
            for stage in repair_stages:
                discard_stages(checkpoint_store, stage)
        raise
    if project(assessment) != reviewed.items:
        raise ValueError("whole-paper review does not match the rendered assessment")
    if reviewed.repaired_ids and adapter.validate is not None:
        adapter.validate(assessment, rule, syllabus)
    return assessment, reviewed


def _publish_family_paper[Syllabus, Rule, Assessment, Context](
    adapter: FamilyAdapter[Syllabus, Rule, Assessment, Context],
    *,
    paper: str,
    rule: Rule,
    assessment: Assessment,
    context: Context | None,
    syllabus: Syllabus,
    output_dir: Path,
    dry_run: bool,
    emit: ProgressCallback,
    question_client: JSONGenerationClient | None,
    model: str,
    reviewed: ReviewedPaper | None,
) -> dict[str, Path]:
    assessment_name = f"{adapter.stem(rule, paper)}-assessment.json"
    artifacts = tuple(adapter.artifacts(assessment, context, syllabus, paper))
    names = _OutputNames()
    names.add("assessment_package", assessment_name)
    for artifact in artifacts:
        names.add(artifact.role, artifact.filename)

    output_dir.mkdir(parents=True, exist_ok=True)
    # Direct family CLIs do not have the bridge's outer output transaction.
    # Keep every role private until rendering, support and packaging all succeed.
    with TemporaryDirectory(prefix=".keldin-family-", dir=output_dir) as temporary:
        staging_dir = Path(temporary)
        paths: dict[str, Path] = {}
        # Scope includes supporting PDFs; disabled scopes override outer previews.
        with preview_presentation(dry_run):
            for artifact in artifacts:
                destination = staging_dir / artifact.filename
                emit(artifact.progress_message)

                render_pdf_atomically(
                    destination,
                    artifact.renderer,
                    role=artifact.role.replace("_", " "),
                )
                paths[artifact.role] = destination

            if adapter.supporting_artifacts is not None:
                # Support writers cannot overwrite a primary file by reusing its
                # basename. Validate the returned names before combining the sets.
                with TemporaryDirectory(prefix=".support-", dir=staging_dir) as support:
                    support_dir = Path(support)
                    supporting = dict(
                        adapter.supporting_artifacts(
                            assessment,
                            context,
                            syllabus,
                            paper,
                            support_dir,
                            emit,
                        )
                    )
                    _check_staged_files(supporting, support_dir)
                    for role, path in supporting.items():
                        names.add(role, path.name)
                    for role, path in supporting.items():
                        destination = staging_dir / path.name
                        path.replace(destination)
                        paths[role] = destination
            if dry_run:
                # Check the final tagged PDFs, including those from support hooks.
                for path in paths.values():
                    if path.suffix.casefold() == ".pdf":
                        validate_preview_pdf(path)

        if adapter.output_order:
            paths = {
                role: paths[role] for role in adapter.output_order if role in paths
            } | {
                role: path
                for role, path in paths.items()
                if role not in adapter.output_order
            }

        assessment_path = staging_dir / assessment_name
        write_assessment_package(
            assessment,
            assessment_path,
            subject=adapter.backend_subject,
            paper_number=paper,
            preview=dry_run,
            provider=(
                getattr(question_client, "provider", "ollama") if not dry_run else None
            ),
            model=getattr(question_client, "model", model) if not dry_run else None,
            whole_paper_review=reviewed,
        )
        paths["assessment_package"] = assessment_path
        _check_staged_files(paths, staging_dir)
        # The bridge may still need to validate and publish these files itself.
        paths = publish_document_set(paths, output_dir, final_publication=False)
    emit("Done")
    return paths


def _hosted_client(model: str, ollama_url: str) -> JSONGenerationClient:
    return HostedLLMClient(
        provider="ollama",
        model=model,
        api_key="",
        base_url=ollama_url,
    )
