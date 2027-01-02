"""Opt-in, source-bound pagination checks for generated Business marking credit."""

from __future__ import annotations

import hashlib
import html
import json
import re
import unicodedata
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from Backend.Core import pdf as pdf_engine

from Backend.Core.exam_blueprints import GeneratedPaper, GeneratedQuestion
from Backend.Core.json_io import read_json
from Backend.Core.layout_master import LayoutConformanceError
from Backend.Core.paths import REPO_ROOT
from Backend.Core.preview_presentation import preview_presentation

BUSINESS_SCHEME_PAGINATION = "generated-aqa-business-paper2-mark-scheme-content-v1"
BUSINESS_CASE_SOURCE_REVISION = "business_case_source_revision"
BUSINESS_PAPER_TWO_CASE_ANALYSIS = "business-paper2-case-analysis-v2"
BUSINESS_PAPER_TWO_CASE_EVALUATION = "business-paper2-case-evaluation-v3"
BUSINESS_PAPER_TWO_CASE_EXPLANATION = "business-paper2-case-explanation-v4"
BUSINESS_PAPER_TWO_CASE_MARKING = "business-paper2-case-marking-v5"
BUSINESS_PAPER_TWO_WRITTEN_CREDIT = "business-paper2-case-marking-v6"
BUSINESS_PAPER_TWO_GRID = "business-paper2-case-marking-v7"
BUSINESS_PAPER_TWO_DISTINCT_CASES = "business-paper2-case-marking-v8"
BUSINESS_PAPER_TWO_MARKET_SERIES = "business-paper2-market-series-v9"
BUSINESS_PAPER_TWO_VOLUME = "business-paper2-volume-v10"
BUSINESS_PAPER_TWO_APPLIED_REVISIONS = (
    BUSINESS_PAPER_TWO_DISTINCT_CASES,
    BUSINESS_PAPER_TWO_MARKET_SERIES,
    BUSINESS_PAPER_TWO_VOLUME,
)
BUSINESS_PAPER_TWO_FULL_MARKING = (
    BUSINESS_PAPER_TWO_CASE_MARKING,
    BUSINESS_PAPER_TWO_WRITTEN_CREDIT,
    BUSINESS_PAPER_TWO_GRID,
    *BUSINESS_PAPER_TWO_APPLIED_REVISIONS,
)
BUSINESS_PAPER_TWO_BOUND_CASE_REVISIONS = (
    BUSINESS_PAPER_TWO_CASE_EXPLANATION,
    *BUSINESS_PAPER_TWO_FULL_MARKING,
)
BUSINESS_PAPER_TWO_CASE_REVISIONS = (
    BUSINESS_PAPER_TWO_CASE_ANALYSIS,
    BUSINESS_PAPER_TWO_CASE_EVALUATION,
    *BUSINESS_PAPER_TWO_BOUND_CASE_REVISIONS,
)
BUSINESS_PAPER_THREE_SCHEME_PAGINATION = (
    "generated-aqa-business-paper3-mark-scheme-content-v1"
)
BUSINESS_PAPER_THREE_CASE_SOURCE = "business-paper3-synoptic-case-v1"
BUSINESS_PAPER_THREE_CASE_MARKING = "business-paper3-synoptic-marking-v2"
BUSINESS_PAPER_THREE_REGISTERED_MARKING = "business-paper3-synoptic-marking-v3"
BUSINESS_PAPER_THREE_WRITTEN_CREDIT = "business-paper3-synoptic-marking-v4"
BUSINESS_PAPER_THREE_GRID = "business-paper3-synoptic-marking-v5"
BUSINESS_PAPER_THREE_RESEARCH = "business-paper3-research-v6"
BUSINESS_PAPER_THREE_FORECAST = "business-paper3-forecast-v7"
BUSINESS_PAPER_THREE_RESEARCH_REVISIONS = (
    BUSINESS_PAPER_THREE_RESEARCH,
    BUSINESS_PAPER_THREE_FORECAST,
)
BUSINESS_GRID_REVISIONS = (
    BUSINESS_PAPER_TWO_GRID,
    *BUSINESS_PAPER_TWO_APPLIED_REVISIONS,
    BUSINESS_PAPER_THREE_GRID,
    *BUSINESS_PAPER_THREE_RESEARCH_REVISIONS,
)
BUSINESS_PAPER_THREE_FULL_MARKING = (
    BUSINESS_PAPER_THREE_CASE_MARKING,
    BUSINESS_PAPER_THREE_REGISTERED_MARKING,
    BUSINESS_PAPER_THREE_WRITTEN_CREDIT,
    BUSINESS_PAPER_THREE_GRID,
    *BUSINESS_PAPER_THREE_RESEARCH_REVISIONS,
)
BUSINESS_PAPER_THREE_CASE_REVISIONS = (
    BUSINESS_PAPER_THREE_CASE_SOURCE,
    *BUSINESS_PAPER_THREE_FULL_MARKING,
)
BUSINESS_SCHEME_POLICIES = {
    "paper_2": BUSINESS_SCHEME_PAGINATION,
    "paper_3": BUSINESS_PAPER_THREE_SCHEME_PAGINATION,
}
BUSINESS_SCHEME_MARKER = "business_mark_scheme_pagination"
BUSINESS_SCHEME_DATE = "business_mark_scheme_generated_on"
_MAX_PACKAGE_BYTES = 8 * 1024 * 1024
_MAX_PDF_BYTES = 32 * 1024 * 1024
_MAX_RENDERED_CHARACTERS = 100_000
_MAX_PAGES = 128


def business_ao_summary(question: GeneratedQuestion) -> str:
    parts = [
        f"{objective} = {marks}"
        for objective, marks in question.assessment_objectives.items()
        if marks
    ]
    if not parts:
        raise ValueError(
            "Business question requires an assessment objective allocation"
        )
    if len(parts) > 1:
        allocation = ", ".join(parts[:-1]) + f" and {parts[-1]}"
    else:
        allocation = parts[0]
    return f"Marks for this question: {allocation}"


def uses_written_business_credit(question: GeneratedQuestion) -> bool:
    # Preserve the wording and credit contracts of previously saved case papers.
    context = question.authoring_context
    return question.kind != "calculation" and (
        BUSINESS_SCHEME_MARKER not in context
        or context.get(BUSINESS_CASE_SOURCE_REVISION)
        in (
            BUSINESS_PAPER_TWO_WRITTEN_CREDIT,
            BUSINESS_PAPER_THREE_WRITTEN_CREDIT,
            *BUSINESS_GRID_REVISIONS,
        )
    )


def business_printed_credit_lines(question: GeneratedQuestion) -> list[str]:
    """Keep the rubric text plus explicitly authored marking conditions."""
    lines = list(question.mark_scheme)
    revision = question.authoring_context.get(BUSINESS_CASE_SOURCE_REVISION)
    if revision in BUSINESS_GRID_REVISIONS:
        # Stable order within the allocation, descriptors and indicative credit.
        lines.sort(
            key=lambda line: (
                0
                if line.startswith("Marks for this question:")
                else 1
                if is_business_level_line(line)
                else 2
            )
        )
    elif revision in BUSINESS_PAPER_THREE_FULL_MARKING:
        bands = [line for line in lines if is_business_level_line(line)]
        lines = bands + [line for line in lines if not is_business_level_line(line)]
    existing = {_compact(line) for line in lines}
    for point in question.structured_mark_scheme:
        for label, entries in (
            ("Accept", point.alternatives),
            ("Allow", point.allow),
            ("Do not accept", point.do_not_accept),
            ("Ignore", point.ignore),
            ("Depends on", point.depends_on),
        ):
            for entry in entries:
                line = f"{label}: {entry}"
                key = _compact(line)
                if key not in existing:
                    lines.append(line)
                    existing.add(key)
    return lines


def is_business_level_line(line: str) -> bool:
    return line == "Levels-based marking" or line.startswith("Level ")


def business_level_cells(line: str) -> tuple[str, str, str] | None:
    """Project the declared band into the three columns of a printed AQA grid."""
    if line == "Levels-based marking":
        return "Level", line, "Marks"
    match = re.fullmatch(r"(Level \d+) \((\d+(?:–\d+)?)\): (.+)", line)
    if match:
        level, marks, descriptor = match.groups()
        return level, descriptor, marks
    return None


def registered_business_level_rows(question: GeneratedQuestion) -> list[str]:
    """Keep the bands already attached to Business drafts by the source builder."""
    if (
        question.scheme_mode != "levels"
        or question.authoring_context.get(BUSINESS_SCHEME_MARKER)
        not in BUSINESS_SCHEME_POLICIES.values()
        or "Levels-based marking" not in question.mark_scheme
    ):
        return []
    return [row for row in question.mark_scheme if row.startswith("Level ")]


def validate_business_level_projection(
    original: GeneratedQuestion, candidate: GeneratedQuestion
) -> None:
    rows = registered_business_level_rows(original)
    if rows and (
        candidate.mark_scheme.count("Levels-based marking") != 1
        or [row for row in candidate.mark_scheme if row.casefold().startswith("level ")]
        != rows
        or [
            row.text
            for row in candidate.structured_mark_scheme
            if row.credit_type == "level"
            and row.marks == 0
            and row.text != "Levels-based marking"
        ]
        != rows
    ):
        raise ValueError(
            f"Business question {original.number} has incorrect marking bands"
        )


def uses_business_scheme_policy(paper: GeneratedPaper) -> bool:
    policy = BUSINESS_SCHEME_POLICIES.get(paper.paper_id)
    questions = [q for s in paper.sections for o in s.options for q in o.questions]
    return (
        policy is not None
        and bool(questions)
        and all(
            q.authoring_context.get(BUSINESS_SCHEME_MARKER) == policy for q in questions
        )
    )


def uses_business_paper_two_case_marking(paper: GeneratedPaper) -> bool:
    return paper.paper_id == "paper_2" and all(
        question.authoring_context.get(BUSINESS_CASE_SOURCE_REVISION)
        in BUSINESS_PAPER_TWO_FULL_MARKING
        for section in paper.sections
        for option in section.options
        for question in option.questions
    )


def business_scheme_generation_series(paper: GeneratedPaper) -> str | None:
    if not uses_business_scheme_policy(paper):
        return None
    dates = [
        q.authoring_context.get(BUSINESS_SCHEME_DATE)
        for s in paper.sections
        for o in s.options
        for q in o.questions
    ]
    if any(type(value) is not str for value in dates) or len(set(dates)) != 1:
        raise LayoutConformanceError(
            "Business scheme generated-on dates are missing or inconsistent"
        )
    try:
        value = date.fromisoformat(str(dates[0]))
        if value.isoformat() != dates[0]:
            raise ValueError("noncanonical ISO date")
    except ValueError as error:
        raise LayoutConformanceError(
            "Business scheme generated-on date is malformed"
        ) from error
    return value.strftime("%B %Y")


def _compact(value: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", html.unescape(value)))


def _body(page: pdf_engine.Page) -> pdf_engine.Rect:
    from Backend.Core import pdf as pdf_engine

    # Renderer-owned frame limits. Exclude only chrome above/below the body;
    # the cover and every guidance/appendix page still undergo comparison.
    return pdf_engine.Rect(
        0, 25 * 72 / 25.4, page.rect.width, page.rect.height - 18 * 72 / 25.4
    )


def _fingerprints(path: Path) -> list[tuple[float, float, bytes]]:
    from Backend.Core import pdf as pdf_engine

    with pdf_engine.open(path) as document:
        if not 1 <= len(document) <= _MAX_PAGES:
            raise LayoutConformanceError("Business scheme exceeds its render budget")
        result = []
        for page in document:
            if abs(page.rect.width - 595.32) > 1 or abs(page.rect.height - 841.92) > 1:
                raise LayoutConformanceError(
                    "Business scheme must retain its A4 portrait geometry"
                )
            bounds = _body(page)
            if not page.get_text(clip=bounds).strip():
                raise LayoutConformanceError(
                    "Business scheme contains a body-empty page"
                )
            raster = page.get_pixmap(
                clip=bounds, dpi=72, colorspace=pdf_engine.csGRAY, alpha=False
            )
            page.release_layout()
            result.append(
                (
                    page.rect.width,
                    page.rect.height,
                    hashlib.sha256(raster.samples).digest(),
                )
            )
        return result


def _printed_credit(
    pdf_path: Path, questions: list[GeneratedQuestion], *, number_pattern: str
) -> int:
    """Independently read table owners/credit, not the canonical PDF's text."""
    from Backend.Core import pdf as pdf_engine

    expected = {question.number: question for question in questions}
    by_question: dict[str, list[str]] = {number: [] for number in expected}
    owners: list[str] = []
    current = None
    appendix_started = False
    with pdf_engine.open(pdf_path) as document:
        for page in document:
            body = page.get_text(clip=_body(page))
            if (
                re.search(
                    rf"Question\s+{number_pattern}\s+application and judgement", body
                )
                or "Assessment objectives grid" in body
            ):
                appendix_started = True
            if appendix_started:
                page.release_layout()
                continue  # Appendices may repeat prompts, never substitute credit.
            words = page.get_text("words", clip=_body(page), sort=False)
            page.release_layout()
            anchors = sorted(
                (
                    word
                    for word in words
                    if word[0] < 90
                    and re.fullmatch(number_pattern, word[4])
                    and any(
                        tariff[0] >= 496
                        and abs(tariff[1] - word[1]) < 6
                        and tariff[4].isdigit()
                        for tariff in words
                    )
                ),
                key=lambda word: word[1],
            )
            if not anchors:
                continue  # Front matter is independently bound by body rasters.
            for index, anchor in enumerate(anchors):
                number = anchor[4]
                if number not in expected:
                    raise LayoutConformanceError(
                        "Business scheme has a forged question owner"
                    )
                if current != number:
                    owners.append(number)
                    current = number
                bottom = (
                    anchors[index + 1][1] - 1
                    if index + 1 < len(anchors)
                    else _body(page).y1
                )
                lines: dict[tuple, list[str]] = {}
                for word in words:
                    if not anchor[1] - 2 <= word[1] < bottom:
                        continue
                    # The new full-width descriptor rows also occupy the space
                    # below the tariff. Only the heading itself owns a mark cell.
                    if word[0] < 496 or (
                        expected[number].authoring_context.get(
                            BUSINESS_CASE_SOURCE_REVISION
                        )
                        in BUSINESS_GRID_REVISIONS
                        and word[1] >= anchor[1] + 6
                    ):
                        lines.setdefault(word[5:7], []).append(word[4])
                text = "\n".join(" ".join(line) for line in lines.values())
                # Repeated table headers cannot satisfy an answer/credit point.
                text = _compact(text).replace(
                    _compact(f"{number} {expected[number].prompt}"), ""
                )
                by_question[number].append(text)
                if not any(
                    word[0] >= 496
                    and abs(word[1] - anchor[1]) < 6
                    and word[4] == str(expected[number].marks)
                    for word in words
                ):
                    raise LayoutConformanceError(
                        f"Business scheme omits the printed marks for {number}"
                    )
    if owners != list(expected):
        raise LayoutConformanceError(
            "Business scheme has missing, duplicated or reordered question tables"
        )
    checked = 0
    for number, question in expected.items():
        text = "".join(by_question[number])
        cursor = 0
        expected_lines = business_printed_credit_lines(question)
        if (
            question.authoring_context.get(BUSINESS_CASE_SOURCE_REVISION)
            in BUSINESS_GRID_REVISIONS
        ):
            expected_lines = [
                " ".join(business_level_cells(line) or (line,))
                for line in expected_lines
            ]
        for point in expected_lines:
            value = _compact(point)
            found = text.find(value, cursor)
            if not value or found < 0:
                raise LayoutConformanceError(
                    f"Business scheme omits or reorders credit for {number}: {point}"
                )
            cursor = found + len(value)
        if text.replace("•", "") != "".join(
            _compact(point) for point in expected_lines
        ):
            raise LayoutConformanceError(
                f"Business scheme has extra or duplicate credit for {number}"
            )
        checked += len(expected_lines)
    return checked


def verify_business_paper_two_scheme(
    pdf_path: Path, assessment_path: Path | None, reference_count: int
) -> dict | None:
    return _verify_business_scheme(
        pdf_path, assessment_path, reference_count, paper_number="2"
    )


def verify_business_paper_three_scheme(
    pdf_path: Path, assessment_path: Path | None, reference_count: int
) -> dict | None:
    return _verify_business_scheme(
        pdf_path, assessment_path, reference_count, paper_number="3"
    )


def _owned_case_content(question: GeneratedQuestion) -> dict:
    # Dates and difficulty receipts belong to the run, not the case source.
    return question.model_dump(
        exclude={
            "provenance": True,
            "authoring_context": {BUSINESS_SCHEME_DATE, "difficulty_evidence"},
        }
    )


def _verify_business_scheme(
    pdf_path: Path,
    assessment_path: Path | None,
    reference_count: int,
    *,
    paper_number: str,
) -> dict | None:
    """Historical unmarked packages retain the exact measured reference count."""
    policy = BUSINESS_SCHEME_POLICIES[f"paper_{paper_number}"]
    if assessment_path is None:
        raise LayoutConformanceError(
            "Business scheme policy requires its assessment package"
        )
    if (
        assessment_path.stat().st_size > _MAX_PACKAGE_BYTES
        or pdf_path.stat().st_size > _MAX_PDF_BYTES
    ):
        raise LayoutConformanceError("Business scheme exceeds its input budget")
    from aqabizgen.configs import load_rule
    from aqabizgen.generator import build_paper, validate_paper
    from aqabizgen.paper_three_cases import SYNOPTIC_QUESTIONS
    from aqabizgen.paper_two_cases import (
        CASE_ANALYSES,
        CASE_EVALUATIONS,
        CASE_EXPLANATIONS,
    )
    from aqabizgen.render_pdf import render_mark_scheme
    from aqabizgen.syllabus import load_syllabus

    from Backend.Core.assessment_package import _extract_items

    try:
        package = read_json(assessment_path)
        raw = package.get("blueprint") or {}
        questions_raw = [
            q
            for s in raw.get("sections", [])
            for o in s.get("options", [])
            for q in o.get("questions", [])
        ]
        markers = [
            q.get("authoring_context", {}).get(BUSINESS_SCHEME_MARKER)
            for q in questions_raw
        ]
        revisions = [
            q.get("authoring_context", {}).get(BUSINESS_CASE_SOURCE_REVISION)
            for q in questions_raw
        ]
        legacy_case = all(revision is None for revision in revisions)
        case_revision = None if legacy_case else revisions[0]
        allowed_revisions = (
            BUSINESS_PAPER_TWO_CASE_REVISIONS
            if paper_number == "2"
            else BUSINESS_PAPER_THREE_CASE_REVISIONS
        )
        if not legacy_case and (
            case_revision not in allowed_revisions
            or any(revision != case_revision for revision in revisions)
        ):
            raise ValueError("partial or unknown Business case source revision")
        if (
            package.get("subject") != "business_aqa"
            or str(package.get("paper")) != paper_number
            or type(package.get("preview")) is not bool
        ):
            raise ValueError("Business scheme package identity or mode differs")
        if markers and all(marker is None for marker in markers):
            if not legacy_case:
                raise ValueError(
                    "Business case source revision requires a scheme marker"
                )
            return None
        if not markers or any(marker != policy for marker in markers):
            raise ValueError("missing, partial or unknown Business scheme marker")
        items = _extract_items(raw, subject="business_aqa", paper_number=paper_number)
        if not items or items != package.get("items"):
            raise ValueError(
                "Business scheme requires complete matching assessed items"
            )
        paper = GeneratedPaper.model_validate(raw)
        business_scheme_generation_series(paper)
        syllabus = load_syllabus(
            REPO_ROOT / "Resources/business/aqa/generator/data/syllabus.json"
        )
        rule = load_rule(paper_number)
        validate_paper(paper, rule, syllabus)
        # Early unversioned exports stored their seed only in the blueprint.
        if ("schema_version" in package or "seed" in package) and (
            type(package.get("seed")) is not int or package["seed"] != paper.seed
        ):
            raise ValueError("Business case seed differs from the assessment package")
        sales_period = None
        if case_revision == BUSINESS_PAPER_TWO_VOLUME:
            calculation = paper.sections[1].options[0].questions[0]
            sales_period = calculation.authoring_context.get("sales_period")
            if sales_period is not None and (
                package.get("preview") is not False
                or package.get("provider") != "ollama"
            ):
                raise ValueError("A chosen sales period requires a live Ollama paper")
        owned = build_paper(
            rule,
            syllabus,
            paper.seed,
            legacy_paper_two=legacy_case,
            legacy_paper_three=legacy_case,
            case_revision=case_revision,
            sales_period=sales_period,
        )
        owned_slots: set[str] = set()
        if not legacy_case:
            owned_slots.update(
                CASE_ANALYSES if paper_number == "2" else SYNOPTIC_QUESTIONS
            )
        if case_revision in (
            BUSINESS_PAPER_TWO_CASE_EVALUATION,
            *BUSINESS_PAPER_TWO_BOUND_CASE_REVISIONS,
        ):
            owned_slots.update(CASE_EVALUATIONS)
        if case_revision in BUSINESS_PAPER_TWO_BOUND_CASE_REVISIONS:
            owned_slots.update(CASE_EXPLANATIONS)
        questions = []
        for section, baseline_section in zip(
            paper.sections, owned.sections, strict=True
        ):
            for option, baseline in zip(
                section.options, baseline_section.options, strict=True
            ):
                if option.model_dump(exclude={"questions"}) != baseline.model_dump(
                    exclude={"questions"}
                ):
                    raise ValueError(
                        "Business source/chart facts differ from the owned case"
                    )
                for question, original in zip(
                    option.questions, baseline.questions, strict=True
                ):
                    if (question.number, question.topic_id) != (
                        original.number,
                        original.topic_id,
                    ):
                        raise ValueError(
                            "Business scheme has forged question identifiers or source owners"
                        )
                    validate_business_level_projection(original, question)
                    if original.number in owned_slots and _owned_case_content(
                        question
                    ) != _owned_case_content(original):
                        raise ValueError(
                            "Business synoptic question differs from the owned case"
                            if paper_number == "3"
                            else "Business case analysis differs from the owned case"
                            if original.number in CASE_ANALYSES
                            else "Business case explanation differs from the owned case"
                            if original.number in CASE_EXPLANATIONS
                            else "Business case evaluation differs from the owned case"
                        )
                    if question.kind == "calculation":
                        if case_revision == BUSINESS_PAPER_TWO_VOLUME and (
                            _owned_case_content(question)
                            != _owned_case_content(original)
                        ):
                            raise ValueError(
                                "Business calculation differs from the printed sales series"
                            )
                        keys = {
                            key
                            for key in original.authoring_context
                            if key.startswith("calculation_")
                            or key in {"source_data", "verified_answers"}
                        }
                        if question.mark_scheme != original.mark_scheme or any(
                            question.authoring_context.get(key)
                            != original.authoring_context[key]
                            for key in keys
                        ):
                            raise ValueError(
                                "Business immutable numeric credit or source contract differs"
                            )
                    questions.append(question)
        if len(questions) != (11 if paper_number == "2" else 6):
            raise ValueError(
                f"Business Paper {paper_number} requires its complete assessed question set"
            )
        public_text = [
            (
                q.prompt,
                business_printed_credit_lines(q),
                q.authoring_context.get("task_context"),
            )
            for q in questions
        ]
        if len(json.dumps(public_text)) > _MAX_RENDERED_CHARACTERS:
            raise ValueError("Business scheme exceeds its public-content render budget")
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise LayoutConformanceError(str(error)) from error
    actual = _fingerprints(pdf_path)
    checked_credit = _printed_credit(
        pdf_path,
        questions,
        number_pattern=r"\d{2}\.\d" if paper_number == "2" else r"\d{2}",
    )
    with TemporaryDirectory(prefix="keldin-business-scheme-") as temporary:
        canonical = Path(temporary) / "scheme.pdf"
        with preview_presentation(package["preview"]):
            render_mark_scheme(paper, canonical)
        if actual != _fingerprints(canonical):
            raise LayoutConformanceError(
                "Business scheme bodies differ from the complete published blueprint"
            )
    return {
        "policy": policy,
        "reference_page_count": reference_count,
        "actual_page_count": len(actual),
        "checked_parts": len(questions),
        "checked_credit_statements": checked_credit,
        "complete_printed_credit": True,
        "blank_padding_pages": 0,
    }
