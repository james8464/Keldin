from pathlib import Path

import pymupdf
import pytest
from ocregen.configs import RULES
from ocregen.generator import build_paper
from ocregen.render_pdf import _assessment_objectives_page, render_mark_scheme
from ocregen.syllabus import load_syllabus

from Backend.Core.level_of_response import registered_level_policies
from Backend.Core.subjects.economics_contracts import (
    OCR_MACRO_INDEX_INSTRUCTION,
    ocr_economics_activity_work,
)
from Backend.Core.subjects.ocr_macro_essays import (
    DIAGRAM_CREDIT,
    DIAGRAM_INSTRUCTION,
    OCR_ESSAY_POLICY,
    build_ocr_macro_essay,
    build_ocr_micro_essay,
    ocr_economics_essay_for_prompt,
)

SYLLABUS = load_syllabus(Path(__file__).resolve().parents[1] / "data/syllabus.json")


@pytest.mark.parametrize("paper_id", ["paper_1", "paper_2"])
@pytest.mark.parametrize("live", [False, True])
def test_essay_options_share_the_printed_quantitative_demand_and_levels(paper_id, live):
    paper = build_paper(RULES[paper_id], SYLLABUS, 26080115, live=live)
    questions = [q for s in paper.sections for o in s.options for q in o.questions]
    rows = _assessment_objectives_page(paper, questions)[-1]._cellvalues
    assert rows[-3:] == [
        ["2*/3*", "6", "6", "6", "7", "25", "(8)"],
        ["4*/5*", "6", "6", "6", "7", "25", ""],
        ["TOTAL", "18", "20", "20", "22", "80", "(16)"],
    ]
    if paper_id == "paper_2":
        assert [row[-1] for row in rows[1:7]] == ["", "(1)", "(2)", "(3)", "", "(2)"]
    policy = registered_level_policies()[OCR_ESSAY_POLICY]
    assert policy.maximum_mark == 25 and len(policy.levels) == 6
    for question in questions[-4:]:
        required = question.number in {"2", "3"}
        assert (DIAGRAM_INSTRUCTION in question.prompt) == required
        assert (DIAGRAM_CREDIT in question.mark_scheme) == required
        assert question.authoring_context["level_policy_id"] == policy.id
        levels = [row for row in question.mark_scheme if row.startswith("Level ")]
        assert [line.split(": ")[1] for line in levels] == [
            band.descriptor for band in reversed(policy.levels)
        ]


def test_every_essay_has_a_distinct_diagram_route_when_printed_in_section_b():
    for topic in SYLLABUS.topics:
        build = build_ocr_micro_essay if topic.component == 1 else build_ocr_macro_essay
        for variant in range(2):
            plain = build(topic.id, variant)
            diagram = build(topic.id, variant, diagram=True)
            assert ocr_economics_essay_for_prompt(plain.prompt) == plain
            assert ocr_economics_essay_for_prompt(diagram.prompt) == diagram
            assert diagram.work[1].startswith(plain.work[1] + " ")
            assert diagram.work[2:] == plain.work[2:]


@pytest.mark.parametrize("fault", ["prompt", "credit", "analysis"])
def test_grid_refuses_unearned_marks_on_second_alternative(fault):
    paper = build_paper(RULES["paper_1"], SYLLABUS, 26080115, live=True)
    questions = [q for s in paper.sections for o in s.options for q in o.questions]
    alternative = questions[7]
    assert alternative.number == "3"
    if fault == "prompt":
        alternative.prompt = alternative.prompt.replace(f", {DIAGRAM_INSTRUCTION},", "")
    elif fault == "credit":
        alternative.mark_scheme.remove(DIAGRAM_CREDIT)
    else:
        alternative.mark_scheme.pop(1)
    with pytest.raises(ValueError, match="Essay 3 has inconsistent diagram credit"):
        _assessment_objectives_page(paper, questions)


def test_legacy_grid_requires_both_alternatives_to_use_the_old_policy():
    paper = build_paper(RULES["paper_1"], SYLLABUS, 123)
    questions = [q for s in paper.sections for o in s.options for q in o.questions]
    questions[7].authoring_context.pop("level_policy_id")
    with pytest.raises(ValueError, match="Essay 3 has inconsistent diagram credit"):
        _assessment_objectives_page(paper, questions)

    for question in questions[6:]:
        question.authoring_context.pop("level_policy_id", None)
    rows = _assessment_objectives_page(paper, questions)[-1]._cellvalues
    assert [row[-1] for row in rows[-3:]] == ["(8)", "", "(16)"]


def test_macro_index_marks_require_both_readings_and_explicit_credit():
    paper = build_paper(RULES["paper_2"], SYLLABUS, 26080116)
    questions = [q for s in paper.sections for o in s.options for q in o.questions]
    question = questions[5]
    assert question.number == "1(f)"
    assert question.prompt.endswith(OCR_MACRO_INDEX_INSTRUCTION)
    extracts = paper.sections[0].options[0].stimulus[1:]
    work = ocr_economics_activity_work(question.prompt, extracts)
    assert work is not None and work[0] in question.mark_scheme[0]
    legacy = question.prompt.removesuffix(f" {OCR_MACRO_INDEX_INSTRUCTION}")
    assert ocr_economics_activity_work(legacy, extracts) == work
    question.mark_scheme[0] = question.mark_scheme[0].split("Extract 3:")[0]
    with pytest.raises(ValueError, match="Missing AO3 credit"):
        _assessment_objectives_page(paper, questions)


@pytest.mark.parametrize(
    ("index", "question_number", "tariff", "ranges"),
    [
        (2, "33", 15, ("(11–15)", "(6–10)", "(1–5)", "(0)")),
        (5, "36", 15, ("(11–15)", "(6–10)", "(1–5)", "(0)")),
        (7, "38", 8, ("(5–8)", "(1–4)", "(0)")),
    ],
)
def test_paper_three_uses_the_same_ocr_bands_in_scheme_and_contract(
    index: int, question_number: str, tariff: int, ranges: tuple[str, ...]
) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    question = paper.sections[1].options[0].questions[index]
    assert question.number == question_number and question.marks == tariff
    printed = [
        line.split(":")[0] for line in question.mark_scheme if line.startswith("Level ")
    ]
    assert printed == [
        f"Level {level} {limits}"
        for level, limits in zip(range(len(ranges) - 1, -1, -1), ranges, strict=True)
    ]
    assert (
        question.authoring_context["level_policy_id"]
        == f"ocr-economics-themes-{tariff}-mark"
    )
    policy = registered_level_policies()[question.authoring_context["level_policy_id"]]
    assert policy.board == "ocr"
    assert policy.maximum_mark == tariff and len(policy.levels) == len(ranges)
    assert sum(question.assessment_objectives.values()) == tariff


def test_themes_pdf_does_not_print_the_generic_four_band_grid(tmp_path: Path) -> None:
    path = tmp_path / "scheme.pdf"
    render_mark_scheme(build_paper(RULES["paper_3"], SYLLABUS, 123), path)
    with pymupdf.open(path) as document:
        text = " ".join(page.get_text() for page in document)
    assert "Level 4" not in text
    assert text.count("Level 3 (11–15)") == 2
    assert "Level 2 (5–8)" in text
