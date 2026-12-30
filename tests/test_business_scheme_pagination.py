from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pymupdf as fitz
import pytest
from aqabizgen.cli import generate_package
from aqabizgen.configs import load_rule
from aqabizgen.generator import build_paper
from aqabizgen.paper_two_cases import verified_explanation_credit
from aqabizgen.render_pdf import render_mark_scheme
from aqabizgen.syllabus import load_syllabus

from Backend.Core.assessment_package import _extract_items
from Backend.Core.business_scheme_content import (
    BUSINESS_CASE_SOURCE_REVISION,
    BUSINESS_PAPER_THREE_SCHEME_PAGINATION,
    BUSINESS_PAPER_TWO_CASE_ANALYSIS,
    BUSINESS_PAPER_TWO_CASE_EVALUATION,
    BUSINESS_PAPER_TWO_CASE_EXPLANATION,
    BUSINESS_PAPER_TWO_MARKET_SERIES,
    BUSINESS_PAPER_TWO_VOLUME,
    BUSINESS_SCHEME_DATE,
    BUSINESS_SCHEME_MARKER,
    BUSINESS_SCHEME_PAGINATION,
    business_printed_credit_lines,
    verify_business_paper_three_scheme,
    verify_business_paper_two_scheme,
)
from Backend.Core.exam_blueprints import GeneratedPaper, MarkSchemePoint
from Backend.Core.generation_date import generation_date
from Backend.Core.layout_conformance import (
    conform_generated_documents,
    runtime_page_count_policy,
)
from Backend.Core.layout_master import LayoutConformanceError
from Backend.Core.preview_presentation import preview_presentation
from tests.support.fixtures import required

SYLLABUS = Path("Resources/business/aqa/generator/data/syllabus.json")


def test_partnership_has_three_marks_for_each_side_and_checks_the_cap():
    syllabus = load_syllabus(SYLLABUS)

    def partnership(revision):
        paper = build_paper(load_rule("2"), syllabus, 26080106, case_revision=revision)
        return next(
            (option.title, q)
            for section in paper.sections
            for option in section.options
            for q in option.questions
            if q.number == "02.2"
        )

    owner, question = partnership(BUSINESS_PAPER_TWO_VOLUME)
    scope = "aqa-business-case-partnership-v1"
    points = question.structured_mark_scheme
    assert question.assessment_objectives == {"AO1": 3, "AO2": 3}
    assert [p.marks for p in points] == [1] * 6
    assert [p.assessment_objective for p in points[:3]] == ["AO1", "AO1", "AO2"]
    assert [p.assessment_objective for p in points[3:]] == ["AO1", "AO2", "AO2"]
    assert "regional markets" in points[2].text
    assert "investment" in points[4].text
    assert "delay" in points[5].text
    printed = business_printed_credit_lines(question)
    assert printed[1:7] == [point.text for point in points]
    cap = "3 marks for the benefit (2 AO1, 1 AO2) and 3 for the drawback (1 AO1, 2 AO2)"
    assert cap in printed[0]
    assert (
        verified_explanation_credit(
            question, scope, owner, revision=BUSINESS_PAPER_TWO_VOLUME
        )
        == printed[1:7]
    )
    boundaries = question.authoring_context["partial_credit_boundaries"]
    assert cap in boundaries[-1]
    boundaries.pop()
    assert (
        verified_explanation_credit(
            question, scope, owner, revision=BUSINESS_PAPER_TWO_VOLUME
        )
        is None
    )

    _, prior = partnership(BUSINESS_PAPER_TWO_MARKET_SERIES)
    assert prior.prompt == question.prompt
    assert cap not in " ".join(prior.mark_scheme)
    assert prior.mark_scheme[2].startswith("Splitting control")


@pytest.mark.parametrize("number", ["2", "3"])
def test_each_business_level_and_range_align_across_the_descriptor(tmp_path, number):
    paper = build_paper(load_rule(number), load_syllabus(SYLLABUS), 129)
    path = tmp_path / "scheme.pdf"
    render_mark_scheme(paper, path)
    questions = [
        q
        for section in paper.sections
        for option in section.options
        for q in option.questions
        if q.scheme_mode == "levels"
    ]
    with fitz.open(path) as pdf:
        pages = [page for page in pdf if "Levels-based marking" in page.get_text()]
        assert len(pages) == len(questions) == (7 if number == "2" else 6)
        for page, question in zip(pages, questions, strict=True):
            assert question.number in page.get_text()
            words = page.get_text("words")
            ranges = [w for w in words if w[0] > 495 and ("–" in w[4] or w[4] == "0")]
            if question.marks == 9:
                assert [w[4] for w in ranges] == ["7–9", "4–6", "1–3", "0"]
            if question.marks == 16:
                assert [w[4] for w in ranges] == ["13–16", "9–12", "5–8", "1–4", "0"]
            bands = [line for line in question.mark_scheme if line.startswith("Level ")]
            for band, mark in zip(bands, ranges, strict=True):
                label, descriptor = band.split(": ", 1)
                left = " ".join(
                    w[4] for w in words if w[0] < 110 and abs(w[1] - mark[1]) < 1
                )
                assert f"{left} ({mark[4]})" == label
                assert descriptor in " ".join(page.get_text().split())


def test_business_credit_conditions_are_printed_and_checked(tmp_path):
    from aqabizgen import render_pdf as renderer

    from Backend.Core.business_scheme_content import _printed_credit

    paper = build_paper(load_rule("2"), load_syllabus(SYLLABUS), 123)
    questions = [
        question
        for section in paper.sections
        for option in section.options
        for question in option.questions
    ]
    target = questions[0]
    dependency = "An earlier justified comparison of A & B."
    target.structured_mark_scheme.append(
        MarkSchemePoint(
            text="Apply the question-specific conditions.",
            marks=0,
            credit_type="guidance",
            depends_on=[dependency],
        )
    )
    path = tmp_path / "business-credit.pdf"
    render_mark_scheme(paper, path)
    with fitz.open(path) as pdf:
        text = " ".join(" ".join(page.get_text().split()) for page in pdf)
    assert text.count(f"Depends on: {dependency}") == 1
    assert (
        _printed_credit(path, questions, number_pattern=r"\d{2}\.\d")
        == sum(len(q.mark_scheme) for q in questions) + 1
    )

    altered = tmp_path / "business-missing-condition.pdf"
    target.structured_mark_scheme.pop()
    renderer.render_mark_scheme(paper, altered)
    target.structured_mark_scheme.append(
        MarkSchemePoint(
            text="Apply the question-specific conditions.",
            marks=0,
            credit_type="guidance",
            depends_on=[dependency],
        )
    )
    with pytest.raises(LayoutConformanceError, match="omits or reorders credit"):
        _printed_credit(altered, questions, number_pattern=r"\d{2}\.\d")


@pytest.mark.parametrize("seed", [20, 83, 123, 270240])
def test_business_paper_three_separates_levels_and_verifies_all_credit(tmp_path, seed):
    paths = generate_package(
        paper="3", output_dir=tmp_path, seed=seed, syllabus_path=SYLLABUS, dry_run=True
    )
    with fitz.open(paths["mark_scheme"]) as pdf:
        assert "General marking guidance" in pdf[1].get_text()
        assert "Selecting a level of response" in pdf[2].get_text()
        assert "Assessment objectives by question" in pdf[3].get_text()
        for number, first in zip(range(3, 7), range(6, 14, 2), strict=True):
            bands, content = (pdf[index].get_text() for index in (first, first + 1))
            assert (
                f"0{number} Using Extract {number}" in bands
                and f"0{number} Using Extract {number}" in content
            )
            assert "Levels-based marking" in bands
            assert "AO4, judgement:" in content

    report = conform_generated_documents("business_aqa", "3", paths)["mark_scheme"]
    assert report["policy"] == BUSINESS_PAPER_THREE_SCHEME_PAGINATION
    assert report["reference_page_count"] == 14
    assert report["actual_page_count"] == 14
    assert report["checked_parts"] == 6
    assert report["complete_printed_credit"]
    assert report["blank_padding_pages"] == 0


def test_legacy_business_paper_three_keeps_its_measured_layout(tmp_path):
    paths = generate_package(
        paper="3", output_dir=tmp_path, seed=123, syllabus_path=SYLLABUS, dry_run=True
    )

    previous = build_paper(
        load_rule("3"), load_syllabus(SYLLABUS), 123, legacy_paper_three=True
    )
    with preview_presentation(True):
        render_mark_scheme(previous, paths["mark_scheme"])

    def remove_markers(package):
        for question in previous.sections[0].options[0].questions:
            del question.authoring_context[BUSINESS_SCHEME_MARKER]
        package["blueprint"] = previous.model_dump(mode="json")
        package["items"] = _extract_items(
            package["blueprint"], subject="business_aqa", paper_number="3"
        )

    package = _rewrite_package(paths, remove_markers)
    with pytest.raises(LayoutConformanceError, match="expected 14"):
        conform_generated_documents("business_aqa", "3", paths)
    with preview_presentation(True):
        render_mark_scheme(
            GeneratedPaper.model_validate(package["blueprint"]), paths["mark_scheme"]
        )
    with fitz.open(paths["mark_scheme"]) as pdf:
        assert len(pdf) == 14
        assert "Section A" in pdf[4].get_text()
    assert "mark_scheme" not in conform_generated_documents("business_aqa", "3", paths)


@pytest.mark.parametrize("mutation", ["mixed-policy", "missing-credit", "blank-page"])
def test_business_paper_three_refuses_incomplete_credit_and_policy(tmp_path, mutation):
    paths = generate_package(
        paper="3", output_dir=tmp_path, seed=123, syllabus_path=SYLLABUS, dry_run=True
    )
    pdf_path = paths["mark_scheme"]
    if mutation == "mixed-policy":

        def mix_markers(package):
            question = package["blueprint"]["sections"][0]["options"][0]["questions"][0]
            question["authoring_context"][BUSINESS_SCHEME_MARKER] = (
                BUSINESS_SCHEME_PAGINATION
            )

        _rewrite_package(paths, mix_markers)
    else:
        with fitz.open(pdf_path) as pdf:
            if mutation == "blank-page":
                pdf.new_page(width=595.32, height=841.92)
            else:
                page = pdf[4]
                match = page.search_for("No creditworthy material.")[0]
                page.add_redact_annot(match)
                page.apply_redactions()
            pdf.saveIncr()

    with pytest.raises(
        LayoutConformanceError,
        match={
            "mixed-policy": "partial or unknown",
            "missing-credit": "omits or reorders credit",
            "blank-page": "body-empty page",
        }[mutation],
    ):
        verify_business_paper_three_scheme(pdf_path, paths["assessment_package"], 14)


@pytest.fixture(scope="module")
def original(tmp_path_factory):
    return generate_package(
        paper="2",
        output_dir=tmp_path_factory.mktemp("business-policy"),
        seed=123,
        syllabus_path=SYLLABUS,
        dry_run=True,
    )


@pytest.fixture
def paths(original, tmp_path):
    result = {}
    for role, source in original.items():
        target = tmp_path / source.name
        shutil.copy2(source, target)
        result[role] = target
    return result


def test_business_scheme_reads_marking_content_before_printed_footer(original):
    with fitz.open(original["mark_scheme"]) as pdf:
        page = pdf[4]
        blocks = page.get_text("blocks")
        heading = next(i for i, block in enumerate(blocks) if "01.1 Using" in block[4])
        footer = next(
            i
            for i, block in enumerate(blocks)
            if block[4].strip() == "5" and 795 < block[1] < 799
        )
        assert heading < footer == len(blocks) - 1
        # The 7132/2 scheme alternates page numbers on the outside edge.
        assert blocks[footer][0] == pytest.approx(548.46, abs=1)
        even_page = pdf[3].get_text("blocks")
        assert even_page[-1][4].strip() == "4"
        assert even_page[-1][0] == pytest.approx(42.54, abs=1)


def _rewrite_package(paths, mutate, *, refresh_items=False):
    path = paths["assessment_package"]
    package = json.loads(path.read_text())
    mutate(package)
    if refresh_items:
        package["items"] = _extract_items(
            package["blueprint"], subject="business_aqa", paper_number="2"
        )
    path.write_text(json.dumps(package))
    return package


@pytest.mark.parametrize(
    "mutation", ["seed", "missing_seed", "period", "provider", "prompt", "substitution"]
)
def test_sales_period_is_bound_to_the_question_and_credit(paths, mutation):
    def change(package):
        q = package["blueprint"]["sections"][1]["options"][0]["questions"][0]
        if mutation == "seed":
            package["seed"] += 1
        elif mutation == "missing_seed":
            del package["seed"]
        elif mutation in {"period", "provider"}:
            q["authoring_context"]["sales_period"] = "2022 to 2024"
            if mutation == "provider":
                package.update(preview=False, provider="openai")
        elif mutation == "prompt":
            q["prompt"] = q["prompt"].replace("2021", "2022")
        else:
            q["structured_mark_scheme"][1]["text"] = "Substitute different readings."

    _rewrite_package(paths, change, refresh_items=True)
    with pytest.raises(
        LayoutConformanceError, match=r"case seed|live Ollama|printed sales series"
    ):
        verify_business_paper_two_scheme(
            paths["mark_scheme"], paths["assessment_package"], 20
        )


def test_saved_market_series_rejects_revised_numeric_credit(paths):
    paper = build_paper(
        load_rule("2"),
        load_syllabus(SYLLABUS),
        123,
        case_revision=BUSINESS_PAPER_TWO_MARKET_SERIES,
    )

    def change(package):
        package["seed"] = paper.seed
        package["blueprint"] = paper.model_dump(mode="json")
        first = package["blueprint"]["sections"][0]["options"][0]["questions"][0]
        first["mark_scheme"][0] = "Accept a different result."

    _rewrite_package(paths, change, refresh_items=True)
    with pytest.raises(LayoutConformanceError, match="immutable numeric credit"):
        verify_business_paper_two_scheme(
            paths["mark_scheme"], paths["assessment_package"], 20
        )


def test_business_public_policy_preserves_reference_and_all_printed_credit(paths):
    package = json.loads(paths["assessment_package"].read_text())
    dates = {
        q["authoring_context"][BUSINESS_SCHEME_DATE]
        for s in package["blueprint"]["sections"]
        for o in s["options"]
        for q in o["questions"]
    }
    assert dates == {generation_date().isoformat()}
    result = conform_generated_documents("business_aqa", "2", paths)["mark_scheme"]
    assert result["policy"] == BUSINESS_SCHEME_PAGINATION
    assert result["reference_page_count"] == 20
    assert result["actual_page_count"] == 20
    assert result["checked_parts"] == 11
    assert result["complete_printed_credit"]
    assert result["blank_padding_pages"] == 0


def test_business_case_marking_starts_each_question_on_its_own_page(paths):
    package = json.loads(paths["assessment_package"].read_text())
    questions = [
        question
        for section in package["blueprint"]["sections"]
        for option in section["options"]
        for question in option["questions"]
    ]
    with fitz.open(paths["mark_scheme"]) as pdf:
        for page, question in zip(list(pdf)[4:15], questions, strict=True):
            text = " ".join(page.get_text().split())
            assert f"{question['number']} {question['prompt']}" in text
    with fitz.open(paths["question_paper"]) as pdf:
        for index, direction in (
            (8, "Turn over for the next question"),
            (14, "Turn over for the next question"),
            (21, "Additional answer space is on the next two pages"),
        ):
            assert direction in pdf[index].get_text()
            assert "DO NOT WRITE ON THIS PAGE" in pdf[index].get_text()
        assert "Turn over" not in pdf[21].get_text()
        for index in (22, 23):
            assert "Additional page, if required" in pdf[index].get_text()


def test_business_retained_marked_cover_date_does_not_follow_later_environment(
    paths, monkeypatch
):
    package = json.loads(paths["assessment_package"].read_text())
    recorded = package["blueprint"]["sections"][0]["options"][0]["questions"][0][
        "authoring_context"
    ][BUSINESS_SCHEME_DATE]
    monkeypatch.setenv("KELDIN_GENERATED_ON", "2040-02-03")
    assert recorded != "2040-02-03"
    assert required(
        verify_business_paper_two_scheme(
            paths["mark_scheme"], paths["assessment_package"], 20
        )
    )["complete_printed_credit"]


def test_business_cover_date_metadata_does_not_change_story_rng_or_credit(monkeypatch):
    from aqabizgen.configs import load_rule
    from aqabizgen.generator import build_paper
    from aqabizgen.syllabus import load_syllabus

    syllabus = load_syllabus(SYLLABUS)
    blueprints = []
    for generated_on in ("2026-11-07", "2040-02-03"):
        monkeypatch.setenv("KELDIN_GENERATED_ON", generated_on)
        blueprint = build_paper(load_rule("2"), syllabus, 20).model_dump(mode="json")
        for section in blueprint["sections"]:
            for option in section["options"]:
                for question in option["questions"]:
                    context = question["authoring_context"]
                    assert context[BUSINESS_SCHEME_MARKER] == BUSINESS_SCHEME_PAGINATION
                    assert context.pop(BUSINESS_SCHEME_DATE) == generated_on
        # Normalize only the asserted date field. Every pre-existing source,
        # prompt, random value and marking statement must remain identical.
        blueprints.append(blueprint)
    assert blueprints[0] == blueprints[1]


@pytest.mark.parametrize("seed", [20, 83])
def test_business_content_policy_also_verifies_bounded_other_seed_cases(tmp_path, seed):
    paths = generate_package(
        paper="2", output_dir=tmp_path, seed=seed, syllabus_path=SYLLABUS, dry_run=True
    )
    result = verify_business_paper_two_scheme(
        paths["mark_scheme"], paths["assessment_package"], 20
    )
    assert result is not None
    assert result["complete_printed_credit"]
    assert result["checked_parts"] == 11


@pytest.mark.parametrize(
    "mutation", ["missing", "malformed", "inconsistent", "compact-iso"]
)
def test_business_cover_date_is_complete_consistent_canonical_iso(paths, mutation):
    def mutate(package):
        question = package["blueprint"]["sections"][0]["options"][0]["questions"][0]
        context = question["authoring_context"]
        if mutation == "missing":
            del context[BUSINESS_SCHEME_DATE]
        elif mutation in {"malformed", "compact-iso"}:
            for section in package["blueprint"]["sections"]:
                for option in section["options"]:
                    for item in option["questions"]:
                        item["authoring_context"][BUSINESS_SCHEME_DATE] = (
                            "not-a-date" if mutation == "malformed" else "20261107"
                        )
        else:
            context[BUSINESS_SCHEME_DATE] = "2040-02-03"

    _rewrite_package(paths, mutate, refresh_items=True)
    with pytest.raises(LayoutConformanceError, match="generated-on"):
        verify_business_paper_two_scheme(
            paths["mark_scheme"], paths["assessment_package"], 20
        )


@pytest.mark.parametrize(
    "mutation", ["missing-credit", "duplicate-page", "blank-page", "wrong-mode"]
)
def test_business_policy_rejects_invalid_printed_bodies(paths, mutation):
    path = paths["mark_scheme"]
    if mutation == "wrong-mode":
        _rewrite_package(paths, lambda package: package.update(preview=False))
    else:
        with fitz.open(path) as document:
            if mutation == "missing-credit":
                rectangle = document[4].search_for("Award method credit")[0]
                document[4].add_redact_annot(rectangle)
                document[4].apply_redactions()
            elif mutation == "duplicate-page":
                document.fullcopy_page(4, 5)
            else:
                document.new_page(pno=5, width=595.32, height=841.92)
            document.saveIncr()
    with pytest.raises(LayoutConformanceError):
        verify_business_paper_two_scheme(path, paths["assessment_package"], 20)


@pytest.mark.parametrize(
    "mutation",
    [
        "missing-item",
        "duplicate-item",
        "forged-number",
        "numeric-source",
        "chart-source",
        "unknown-marker",
        "partial-marker",
        "wrong-package",
        "budget",
    ],
)
def test_business_policy_rejects_invalid_package(paths, mutation):
    def mutate(package):
        question = package["blueprint"]["sections"][0]["options"][0]["questions"][0]
        if mutation == "missing-item":
            package["items"].pop()
        elif mutation == "duplicate-item":
            package["items"].append(package["items"][0])
        elif mutation == "forged-number":
            question["number"] = "99.1"
        elif mutation == "numeric-source":
            question["authoring_context"]["calculation_variables"]["start"] += 1
        elif mutation == "chart-source":
            package["blueprint"]["sections"][0]["options"][0]["chart_values"][0] += 1
        elif mutation == "unknown-marker":
            question["authoring_context"][BUSINESS_SCHEME_MARKER] = "future-version"
        elif mutation == "partial-marker":
            del question["authoring_context"][BUSINESS_SCHEME_MARKER]
        elif mutation == "wrong-package":
            package["paper"] = "1"
        else:
            question["prompt"] = "x" * 100_001

    _rewrite_package(
        paths, mutate, refresh_items=mutation not in {"missing-item", "duplicate-item"}
    )
    with pytest.raises(LayoutConformanceError):
        verify_business_paper_two_scheme(
            paths["mark_scheme"], paths["assessment_package"], 20
        )


def test_business_policy_independent_credit_check_catches_shared_renderer_omission(
    paths, monkeypatch
):
    import aqabizgen.render_pdf as renderer

    original_block = renderer._scheme_block

    def omit_method(question):
        if question.number == "01.1":
            question = question.model_copy(
                update={"mark_scheme": question.mark_scheme[1:]}
            )
        return original_block(question)

    monkeypatch.setattr(renderer, "_scheme_block", omit_method)
    package = json.loads(paths["assessment_package"].read_text())
    with preview_presentation(True):
        renderer.render_mark_scheme(
            GeneratedPaper.model_validate(package["blueprint"]), paths["mark_scheme"]
        )
    with pytest.raises(LayoutConformanceError, match=r"credit for 01\.1"):
        verify_business_paper_two_scheme(
            paths["mark_scheme"], paths["assessment_package"], 20
        )


@pytest.mark.parametrize("mutation", ["wrong-owner", "duplicate-credit"])
def test_business_independent_projection_rejects_shared_renderer_extra_credit(
    paths, monkeypatch, mutation
):
    import aqabizgen.render_pdf as renderer

    original_block = renderer._scheme_block
    package = json.loads(paths["assessment_package"].read_text())
    paper = GeneratedPaper.model_validate(package["blueprint"])
    moved = paper.sections[0].options[0].questions[0].mark_scheme[-1]

    def corrupt(question):
        points = list(question.mark_scheme)
        if mutation == "duplicate-credit" and question.number == "01.1":
            points.append(points[-1])
        elif mutation == "wrong-owner" and question.number == "01.1":
            points.pop()
        elif mutation == "wrong-owner" and question.number == "01.2":
            points.append(moved)
        return original_block(question.model_copy(update={"mark_scheme": points}))

    monkeypatch.setattr(renderer, "_scheme_block", corrupt)
    with preview_presentation(True):
        renderer.render_mark_scheme(paper, paths["mark_scheme"])
    with pytest.raises(LayoutConformanceError, match=r"credit for 01\.1"):
        verify_business_paper_two_scheme(
            paths["mark_scheme"], paths["assessment_package"], 20
        )


@pytest.mark.parametrize("preview,enlarged_table", [(False, False), (True, True)])
def test_business_content_policy_preserves_mode_and_content_driven_size(
    paths, monkeypatch, preview, enlarged_table
):
    import aqabizgen.render_pdf as renderer
    from reportlab.lib.styles import ParagraphStyle

    package = _rewrite_package(paths, lambda package: package.update(preview=preview))
    with fitz.open(paths["mark_scheme"]) as reference:
        normal_page_count = len(reference)
    if enlarged_table:
        # A bounded renderer-layout fixture, not a new public large-print mode.
        style = ParagraphStyle(
            "expanded-credit-fixture",
            parent=renderer.STYLES["scheme_full"],
            fontSize=11,
            leading=36,
        )
        monkeypatch.setitem(renderer.STYLES, "scheme_full", style)
    with preview_presentation(preview):
        renderer.render_mark_scheme(
            GeneratedPaper.model_validate(package["blueprint"]), paths["mark_scheme"]
        )
    result = verify_business_paper_two_scheme(
        paths["mark_scheme"], paths["assessment_package"], 20
    )
    assert result is not None
    assert result["complete_printed_credit"]
    if enlarged_table:
        assert result["actual_page_count"] > normal_page_count


def test_business_policy_canonical_render_failure_propagates(paths, monkeypatch):
    seen = {}

    def fail(_paper, path):
        seen["directory"] = path.parent
        raise RuntimeError("owned renderer failed")

    monkeypatch.setattr("aqabizgen.render_pdf.render_mark_scheme", fail)
    with pytest.raises(RuntimeError, match="owned renderer failed"):
        verify_business_paper_two_scheme(
            paths["mark_scheme"], paths["assessment_package"], 20
        )
    assert not seen["directory"].exists()


@pytest.mark.parametrize("historical", [True, False])
def test_business_policy_authored_credit_cannot_change_source_owned_credit(
    paths, historical
):
    def author(package):
        if historical:
            package["blueprint"] = build_paper(
                load_rule("2"),
                load_syllabus(SYLLABUS),
                package["seed"],
                case_revision=BUSINESS_PAPER_TWO_CASE_EVALUATION,
            ).model_dump(mode="json")
        question = package["blueprint"]["sections"][0]["options"][0]["questions"][1]
        old = question["mark_scheme"][0]
        text = "01.1 supplies the context; a developed chain connects this business decision to customer demand."
        question["mark_scheme"][0] = text
        for point in question["structured_mark_scheme"]:
            if point["text"] == old:
                point["text"] = text

    package = _rewrite_package(paths, author, refresh_items=True)
    with preview_presentation(True):
        render_mark_scheme(
            GeneratedPaper.model_validate(package["blueprint"]), paths["mark_scheme"]
        )
    if historical:
        assert required(
            verify_business_paper_two_scheme(
                paths["mark_scheme"], paths["assessment_package"], 20
            )
        )["complete_printed_credit"]
    else:
        with pytest.raises(
            LayoutConformanceError, match="case explanation differs from the owned case"
        ):
            verify_business_paper_two_scheme(
                paths["mark_scheme"], paths["assessment_package"], 20
            )


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        ("partial", "partial or unknown Business case source revision"),
        ("unknown", "partial or unknown Business case source revision"),
        ("mixed", "partial or unknown Business case source revision"),
        ("removed", "Business source/chart facts differ"),
        ("downgraded", "Business source/chart facts differ"),
        ("missing-layout", "requires a scheme marker"),
        ("credit", "case analysis differs from the owned case"),
        ("structured-credit", "case analysis differs from the owned case"),
        ("observable-credit", "case analysis differs from the owned case"),
        ("evaluation-credit", "case evaluation differs from the owned case"),
        ("prompt", "case analysis differs from the owned case"),
    ],
)
def test_business_case_revision_rejects_resealed_drift(paths, mutation, message):
    def alter(package):
        questions = [
            q
            for section in package["blueprint"]["sections"]
            for option in section["options"]
            for q in option["questions"]
        ]
        context = questions[0]["authoring_context"]
        if mutation == "partial":
            del context[BUSINESS_CASE_SOURCE_REVISION]
        elif mutation == "unknown":
            context[BUSINESS_CASE_SOURCE_REVISION] = "unknown"
        elif mutation == "mixed":
            context[BUSINESS_CASE_SOURCE_REVISION] = BUSINESS_PAPER_TWO_CASE_ANALYSIS
        elif mutation == "downgraded":
            for question in questions:
                question["authoring_context"][BUSINESS_CASE_SOURCE_REVISION] = (
                    BUSINESS_PAPER_TWO_CASE_ANALYSIS
                )
        elif mutation == "removed":
            for question in questions:
                del question["authoring_context"][BUSINESS_CASE_SOURCE_REVISION]
        elif mutation == "missing-layout":
            for question in questions:
                del question["authoring_context"][BUSINESS_SCHEME_MARKER]
        elif mutation == "credit":
            questions[2]["mark_scheme"][0] = "Reward an unrelated claim."
        elif mutation == "structured-credit":
            questions[2]["structured_mark_scheme"][1]["text"] = (
                "Credit an unrelated change to wages as the only applied fact."
            )
        elif mutation == "observable-credit":
            questions[2]["authoring_context"]["observable_mark_points"][1] = (
                "Credit an unrelated change to wages as the only applied fact."
            )
        elif mutation == "evaluation-credit":
            questions[3]["structured_mark_scheme"][1]["text"] = (
                "Credit an unrelated change to wages as the only applied fact."
            )
        else:
            questions[2]["prompt"] = "Analyse an unrelated claim."

    package = _rewrite_package(paths, alter, refresh_items=True)
    with preview_presentation(True):
        render_mark_scheme(
            GeneratedPaper.model_validate(package["blueprint"]), paths["mark_scheme"]
        )
    with pytest.raises(LayoutConformanceError, match=message):
        verify_business_paper_two_scheme(
            paths["mark_scheme"], paths["assessment_package"], 20
        )


def test_business_historical_unmarked_policy_retains_exact_twenty_pages(paths):
    def body_fingerprints(path):
        with fitz.open(path) as document:
            result = []
            for page in document:
                body = fitz.Rect(
                    0,
                    25 * 72 / 25.4,
                    page.rect.width,
                    page.rect.height - 18 * 72 / 25.4,
                )
                if page.get_text(clip=body).strip():
                    raster = page.get_pixmap(
                        clip=body, dpi=72, colorspace=fitz.csGRAY, alpha=False
                    )
                    result.append(hashlib.sha256(raster.samples).digest())
            return result

    previous = build_paper(
        load_rule("2"),
        load_syllabus(SYLLABUS),
        123,
        case_revision=BUSINESS_PAPER_TWO_CASE_EXPLANATION,
    )
    with preview_presentation(True):
        render_mark_scheme(previous, paths["mark_scheme"])
    with fitz.open(paths["mark_scheme"]) as document:
        previous_page_count = len(document)
    legacy = build_paper(
        load_rule("2"), load_syllabus(SYLLABUS), 123, legacy_paper_two=True
    )
    with preview_presentation(True):
        marked = paths["mark_scheme"].with_name("historical-marked.pdf")
        render_mark_scheme(legacy, marked)
    legacy_bodies = body_fingerprints(marked)

    def unmark(package):
        package["blueprint"] = legacy.model_dump(mode="json")
        for section in package["blueprint"]["sections"]:
            for option in section["options"]:
                for question in option["questions"]:
                    del question["authoring_context"][BUSINESS_SCHEME_MARKER]

    package = _rewrite_package(paths, unmark, refresh_items=True)
    assert (
        verify_business_paper_two_scheme(
            paths["mark_scheme"], paths["assessment_package"], 20
        )
        is None
    )
    with pytest.raises(
        LayoutConformanceError, match=f"{previous_page_count} pages; expected 20"
    ):
        conform_generated_documents("business_aqa", "2", paths)
    with preview_presentation(True):
        render_mark_scheme(
            GeneratedPaper.model_validate(package["blueprint"]), paths["mark_scheme"]
        )
    with fitz.open(paths["mark_scheme"]) as document:
        assert len(document) == 20
    assert body_fingerprints(paths["mark_scheme"]) == legacy_bodies
    assert "mark_scheme" not in conform_generated_documents("business_aqa", "2", paths)


@pytest.mark.parametrize(
    "subject,paper,role",
    [
        ("business_aqa", "1", "mark_scheme"),
        ("economics", "2", "mark_scheme"),
        ("business_aqa", "2", "question_paper"),
    ],
)
def test_business_policy_cannot_be_misrouted(
    paths, monkeypatch, tmp_path, subject, paper, role
):
    import Backend.Core.layout_conformance as conformance

    registry = {
        "papers": {
            f"{subject}:{paper}": {
                "family": "aqa-business",
                role.replace("_", "-"): {
                    "page_count": 20,
                    "page_count_policy": {"kind": BUSINESS_SCHEME_PAGINATION},
                },
            }
        }
    }
    registry_path = tmp_path / "registry.json"
    registry_path.write_text(json.dumps(registry))
    monkeypatch.setattr(conformance, "REGISTRY_PATH", registry_path)
    with pytest.raises(LayoutConformanceError, match="cannot apply"):
        conform_generated_documents(subject, paper, paths)


def test_business_policy_requires_package_and_selects_only_the_bound_scheme(paths):
    with pytest.raises(LayoutConformanceError, match="assessment package"):
        verify_business_paper_two_scheme(paths["mark_scheme"], None, 20)
    assert runtime_page_count_policy("aqa-business", "mark-scheme", 20, paper="2") == {
        "kind": BUSINESS_SCHEME_PAGINATION
    }
    assert runtime_page_count_policy("aqa-business", "mark-scheme", 14, paper="3") == {
        "kind": BUSINESS_PAPER_THREE_SCHEME_PAGINATION
    }
    assert runtime_page_count_policy("aqa-business", "mark-scheme", 20, paper="1") == {
        "kind": "exact",
        "minimum": 20,
        "maximum": 20,
    }
    for paper in ("2", "3"):
        assert (
            runtime_page_count_policy(
                "aqa-business", "question-paper", 24, paper=paper
            )["kind"]
            == "exact"
        )
