from __future__ import annotations

import json
from collections import Counter
from itertools import groupby
from pathlib import Path

import pymupdf as fitz
import pytest
from ocregen.cli import generate_package
from ocregen.configs import RULES
from ocregen.generator import build_paper
from ocregen.render_pdf import (
    STYLES,
    _paper_three_figure,
    _scheme_block,
    render_mark_scheme,
    render_question_paper,
)
from ocregen.syllabus import load_syllabus
from pypdf import PdfReader

from Backend.Core.ai_assessment import _validate_checkpoint_item
from Backend.Core.assessment_package import _extract_items
from Backend.Core.assessment_prompts import (
    AssessmentPromptTask,
    demand_item,
    task_source,
)
from Backend.Core.exam_blueprints import (
    MarkSchemePoint,
    resolve_question_rules,
    validate_generated_paper,
    validate_rule,
)
from Backend.Core.reference_demand import build_item_demand_target, profile_for
from Backend.Core.render_transaction import render_pdf_atomically

ROOT = Path(__file__).resolve().parents[1]
SYLLABUS = load_syllabus(ROOT / "data" / "syllabus.json")


def test_mark_scheme_body_scale_matches_reference() -> None:
    assert STYLES["scheme"].fontSize == 11


def test_mark_scheme_explains_question_specific_credit_checks(tmp_path: Path) -> None:
    paper = build_paper(RULES["paper_1"], SYLLABUS, 123)
    output = tmp_path / "mark-scheme.pdf"

    render_mark_scheme(paper, output)

    extracted = " ".join(page.extract_text() or "" for page in PdfReader(output).pages)
    text = " ".join(extracted.split())
    assert "command word and required context" in text
    assert "valid method and units" in text
    assert "best-fit level" in text


def test_all_rules_have_exact_candidate_marks() -> None:
    for rule in RULES.values():
        validate_rule(rule, SYLLABUS.topic_ids)


def test_paper_one_and_two_current_mark_sequences() -> None:
    expected = {
        "paper_1": [2, 4, 2, 2, 8, 12],
        "paper_2": [2, 1, 3, 4, 8, 12],
    }
    for paper_id, sequence in expected.items():
        rule = RULES[paper_id]
        assert [question.marks for question in rule.sections[0].questions] == sequence
        assert [
            (section.option_count, section.answer_options, section.option_marks)
            for section in rule.sections
        ] == [(1, 1, 30), (2, 1, 25), (2, 1, 25)]
    paper_one = build_paper(RULES["paper_1"], SYLLABUS, 123)
    assert [
        question.number for question in paper_one.sections[0].options[0].questions
    ] == ["1(a)", "1(b)", "1(c)(i)", "1(c)(ii)", "1(d)", "1(e)"]


def test_paper_three_exact_structure() -> None:
    rule = RULES["paper_3"]
    assert rule.sections[0].option_count == 30
    assert [question.marks for question in rule.sections[1].questions] == [
        2,
        3,
        15,
        3,
        2,
        15,
        2,
        8,
    ]


def test_ocr_figure_identification_keeps_application_not_a_causal_chain() -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    item = paper.sections[1].options[0].questions[4]
    target = build_item_demand_target(item, profile_for("ocr/economics", "3"))

    assert item.number == "35" and item.marks == 2
    assert item.command_word == "Identify"
    assert item.assessment_objectives == {"AO1": 1, "AO2": 1}
    assert target.required_cognitive_operations == ["contextualise"]
    assert target.requires_context and not target.requires_analysis_chain


@pytest.mark.parametrize(
    ("seed", "movements", "figures"),
    [
        (0, ("rose", "rose"), ("97 to 101.6", "111 to 111.6")),
        (50, ("fell", "did not change"), ("104 to 99.9", "102 to 102")),
        (70, ("did not change", "rose"), ("94 to 94", "117 to 118.8")),
        (123, ("rose", "fell"), ("89 to 94.4", "118 to 116")),
    ],
)
def test_ocr_figure_identification_keys_relationship_and_matching_evidence(
    seed: int, movements: tuple[str, str], figures: tuple[str, str]
) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed)
    item = paper.sections[1].options[0].questions[4]

    assert "Figure 2.1" in item.prompt and "2019 to 2020" in item.prompt
    assert "relationship" in item.prompt and "figures for both" in item.prompt
    relation, evidence = item.structured_mark_scheme
    assert (relation.marks, relation.assessment_objective) == (1, "AO1")
    assert (evidence.marks, evidence.assessment_objective) == (1, "AO2")
    for series, movement, values in zip(
        item.authoring_context["figure"]["series"], movements, figures, strict=True
    ):
        label = series["label"].lower()
        assert label in item.prompt
        assert f"{label} {movement}" in relation.text
        assert f"{label}, {values}" in evidence.text


def test_ocr_figure_identification_prints_exact_paired_readings(tmp_path: Path) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    path = tmp_path / "paper.pdf"
    render_question_paper(paper, path)

    with fitz.open(path) as document:
        page = " ".join(document[19].get_text().split())
    _, heading, readings = page.partition("Figure 2.1 data (index points)")
    assert heading
    assert "2019 2020 2021 2022 2023" in readings
    assert "Export volume index 89 94.4" in readings
    assert "Freight cost index 118 116" in readings


def test_multi_seed_validity_and_uniqueness() -> None:
    for rule in RULES.values():
        first = build_paper(rule, SYLLABUS, 123)
        same = build_paper(rule, SYLLABUS, 123)
        different = build_paper(rule, SYLLABUS, 456)
        validate_generated_paper(first, rule, SYLLABUS.topic_ids)
        assert first.model_dump() == same.model_dump()
        assert first.model_dump() != different.model_dump()


def test_mcq_choices_are_distinct_and_contextual() -> None:
    for seed in (123, 26090101, 26090103):
        paper = build_paper(RULES["paper_3"], SYLLABUS, seed)
        questions = [option.questions[0] for option in paper.sections[0].options]
        assert all(len(set(question.choices)) == 4 for question in questions)
        assert all(
            "estimated costs and benefits by" not in question.prompt
            for question in questions
        )
        numeric = [
            question
            for index, question in enumerate(questions, start=1)
            if index % 5 == 0
        ]
        assert numeric
        assert all("selected_response_contract" in q.authoring_context for q in numeric)


def test_paper_three_assigns_varied_answer_positions_without_long_runs() -> None:
    sequences = set()
    for seed in (*range(128), 123456):
        paper = build_paper(RULES["paper_3"], SYLLABUS, seed)
        choices = [
            option.questions[0].correct_choice for option in paper.sections[0].options
        ]
        assert sorted(Counter(choices).values()) == [7, 7, 8, 8]
        assert all(sum(1 for _ in run) <= 3 for _, run in groupby(choices))
        sequences.add(tuple(choices))
    assert len(sequences) == 129


def test_paper_three_prints_the_verified_letter_for_semantic_choice_credit(
    tmp_path: Path,
) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    question = paper.sections[0].options[0].questions[0]
    position = question.correct_choice
    assert position is not None
    answer = question.choices[position]
    # Live marking points use answer text instead of hard-coding a letter.
    question.mark_scheme = [answer]
    question.structured_mark_scheme = [MarkSchemePoint(text=answer, marks=1)]
    destination = tmp_path / "scheme.pdf"

    render_mark_scheme(paper, destination)

    with fitz.open(destination) as document:
        rendered = " ".join(
            word for page in document for word in page.get_text().split()
        )
    assert f"Option {'ABCD'[position]}: {answer}" in rendered


def test_paper_three_can_resume_a_verified_seeded_semantic_choice() -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    option = paper.sections[0].options[0]
    question = option.questions[0]
    resumed = question.model_copy(update={"provenance": "verified-seeded-fallback"})
    task = AssessmentPromptTask((0, 0, 0), question, option, None, paper.paper_code)

    _validate_checkpoint_item(task, resumed)


def test_paper_three_declines_to_print_contradictory_choice_credit() -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    question = paper.sections[0].options[0].questions[0]
    question.mark_scheme.append("Option A: This has not been verified.")

    with pytest.raises(ValueError, match="does not match structured choice credit"):
        _scheme_block(question)


def _candidate_objectives(paper_id: str) -> dict[str, int]:
    totals = {f"AO{index}": 0 for index in range(1, 5)}
    rule = RULES[paper_id]
    for section in rule.sections:
        for option_index in range(1, section.answer_options + 1):
            for question in resolve_question_rules(section, option_index):
                for objective, marks in question.assessment_objectives.items():
                    totals[objective] += marks
    return totals


def test_clean_ocr_objective_anchors_follow_actual_tasks() -> None:
    assert _candidate_objectives("paper_1") == {
        "AO1": 18,
        "AO2": 20,
        "AO3": 20,
        "AO4": 22,
    }
    assert _candidate_objectives("paper_2") == {
        "AO1": 18,
        "AO2": 20,
        "AO3": 20,
        "AO4": 22,
    }
    assert _candidate_objectives("paper_3") == {
        "AO1": 24,
        "AO2": 22,
        "AO3": 18,
        "AO4": 16,
    }
    mcq = RULES["paper_3"].sections[0]
    totals = {f"AO{index}": 0 for index in range(1, 5)}
    operations = []
    for option_index in range(1, 31):
        question = resolve_question_rules(mcq, option_index)[0]
        operations.append(question.task_operation)
        for objective, marks in question.assessment_objectives.items():
            totals[objective] += marks
    assert totals == {"AO1": 15, "AO2": 7, "AO3": 8, "AO4": 0}
    assert operations.count("transform") == 6


def test_source_calculation_keeps_verified_figures_and_mark_scheme() -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    calculation = paper.sections[1].options[0].questions[0]
    source_items = [
        question
        for section in paper.sections
        for option in section.options
        for question in option.questions
        if question.source_references
    ]

    assert calculation.rule_id == "extract_1_calc"
    assert source_items
    assert all(
        question.authoring_context["preserve_prompt"] is True
        and question.authoring_context["preserve_mark_scheme"] is True
        for question in source_items
    )


def test_written_references_match_rendered_figure() -> None:
    paper = build_paper(RULES["paper_2"], SYLLABUS, 123)
    prompts = [question.prompt for question in paper.sections[0].options[0].questions]
    assert "Figure 1" in prompts[1] and "Figure 1" in prompts[2]
    assert [index for index, prompt in enumerate(prompts) if "Table 1" in prompt] == [3]


def test_paper_one_comparison_uses_the_same_named_figure_as_its_scheme() -> None:
    paper = build_paper(RULES["paper_1"], SYLLABUS, 26092855)
    option = paper.sections[0].options[0]
    calculation = next(item for item in option.questions if item.number == "1(c)(i)")
    question = next(item for item in option.questions if item.number == "1(c)(ii)")

    assert option.chart_title.startswith("Figure 1:")
    assert "Figure 1" in calculation.prompt
    assert "extract" not in calculation.prompt.casefold()
    assert all(
        str(value) in " ".join(calculation.mark_scheme)
        for value in (option.chart_values[0], option.chart_values[-1])
    )
    assert "Figure 1" in question.prompt
    assert option.chart_labels[0] in question.prompt
    assert option.chart_labels[-1] in question.prompt
    assert "extract" not in question.prompt.casefold()
    assert len(question.authoring_context["observable_mark_points"]) == question.marks
    assert all(
        str(value) in " ".join(question.mark_scheme)
        for value in (option.chart_values[0], option.chart_values[-1])
    )


def test_paper_three_comparisons_bind_named_series_extract_and_credit() -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 26092857)
    option = paper.sections[1].options[0]

    for question in (
        item
        for item in option.questions
        if item.rule_id in {"extract_2_compare", "extract_3_compare"}
    ):
        figure = question.authoring_context["figure"]
        primary, comparison = figure["series"]
        extract_text = question.authoring_context["extract_text"]
        scheme = " ".join(question.mark_scheme)

        assert primary["label"].casefold() in question.prompt.casefold()
        assert comparison["label"].casefold() in question.prompt.casefold()
        assert primary["label"].casefold() in extract_text.casefold()
        assert comparison["label"].casefold() in extract_text.casefold()
        assert primary["label"].casefold() in scheme.casefold()
        assert comparison["label"].casefold() in scheme.casefold()
        assert "relate them" not in question.prompt.casefold()
        assert "accurate knowledge of the global context" not in scheme.casefold()
        assert (
            len(question.authoring_context["observable_mark_points"]) == question.marks
        )


def test_relationship_questions_align_knowledge_and_application_marks() -> None:
    paper = build_paper(RULES["paper_2"], SYLLABUS, 26080120)
    questions = {
        question.number: question
        for section in paper.sections
        for option in section.options
        for question in option.questions
    }

    three_mark = questions["1(c)"]
    awarded_three = [
        point for point in three_mark.structured_mark_scheme if point.marks
    ]
    assert [point.assessment_objective for point in awarded_three] == [
        "AO1",
        "AO1",
        "AO2",
    ]
    assert "opposite directions" in awarded_three[0].text.casefold()
    assert "real incomes" in awarded_three[1].text.casefold()
    assert "output moves from 130 to 173.1" in awarded_three[2].text
    assert "consumption moves from" in awarded_three[2].text.casefold()

    four_mark = questions["1(d)"]
    awarded_four = [point for point in four_mark.structured_mark_scheme if point.marks]
    assert [point.assessment_objective for point in awarded_four] == [
        "AO1",
        "AO1",
        "AO2",
        "AO2",
    ]
    assert all(
        "limits of the comparison" not in point.text.casefold()
        for point in awarded_four
    )


def test_all_packages_render_reference_page_geometry(tmp_path: Path) -> None:
    for paper, expected_pages in (("1", 20), ("2", 20), ("3", 28)):
        paths = generate_package(
            paper=paper,
            syllabus_path=ROOT / "data" / "syllabus.json",
            output_dir=tmp_path / paper,
            seed=123,
        )
        assert paths.keys() == {
            "question_paper",
            "mark_scheme",
            "assessment_package",
        }
        assert len(PdfReader(paths["question_paper"]).pages) == expected_pages
        cover = PdfReader(paths["question_paper"]).pages[0].extract_text() or ""
        assert "A Level Economics" in cover
        if paper in {"1", "2"}:
            question_pages = PdfReader(paths["question_paper"]).pages
            assert ("Figure 2" if paper == "1" else "Table 1") in (
                question_pages[2].extract_text() or ""
            )
            if paper == "1":
                assert "Section B starts on the next page" in (
                    question_pages[8].extract_text() or ""
                )
                assert "Section B:" in (question_pages[9].extract_text() or "")
                assert "Section C starts on the next page" in (
                    question_pages[12].extract_text() or ""
                )
                assert "Section C:" in (question_pages[13].extract_text() or "")
                assert "END OF QUESTION PAPER" in (
                    question_pages[16].extract_text() or ""
                )
                assert "EXTRA ANSWER SPACE" in (question_pages[17].extract_text() or "")
            else:
                assert "Section B:" in (question_pages[8].extract_text() or "")
                assert "Section C starts on the next page" in (
                    question_pages[11].extract_text() or ""
                )
                assert "Section C:" in (question_pages[12].extract_text() or "")
                assert "END OF QUESTION PAPER" in (
                    question_pages[15].extract_text() or ""
                )
                assert "EXTRA ANSWER SPACE" in (question_pages[16].extract_text() or "")
                assert "BLANK PAGE" in (question_pages[17].extract_text() or "")
        scheme = PdfReader(paths["mark_scheme"])
        assert len(scheme.pages) > 10
        assert scheme.pages[0].mediabox.height > scheme.pages[0].mediabox.width
        assert scheme.pages[2].mediabox.width > scheme.pages[2].mediabox.height
        assert scheme.pages[-1].mediabox.height > scheme.pages[-1].mediabox.width
        assert "continued" in (scheme.pages[3].extract_text() or "").casefold()
        page_six = scheme.pages[5].extract_text() or ""
        assert "ANNOTATION CONVENTIONS" in page_six
        assert "BLANK PAGE" not in page_six


def test_paper_three_finishes_on_the_reference_page_roles(tmp_path: Path) -> None:
    paths = generate_package(
        paper="3",
        syllabus_path=ROOT / "data" / "syllabus.json",
        output_dir=tmp_path,
        seed=123,
    )

    pages = PdfReader(paths["question_paper"]).pages
    assert "Section B" in (pages[15].extract_text() or "")
    assert "Fig. 1.1" in (pages[15].extract_text() or "")
    assert all(number in (pages[16].extract_text() or "") for number in ("31", "32"))
    assert "Extract 2" in (pages[19].extract_text() or "")
    assert "Fig. 2.1" in (pages[19].extract_text() or "")
    assert "Question 34" not in (pages[19].extract_text() or "")
    assert "34" in (pages[20].extract_text() or "")
    assert "35" in (pages[20].extract_text() or "")
    assert "36*" in (pages[21].extract_text() or "")
    assert "Question 36 continued" in (pages[22].extract_text() or "")
    assert "Extract 3" in (pages[23].extract_text() or "")
    assert "Fig. 3.1" in (pages[23].extract_text() or "")
    assert "37" in (pages[23].extract_text() or "")
    assert "38" in (pages[24].extract_text() or "")
    assert "END OF QUESTION PAPER" in (pages[24].extract_text() or "")
    assert "EXTRA ANSWER SPACE" in (pages[25].extract_text() or "")
    assert "EXTRA ANSWER SPACE" not in (pages[26].extract_text() or "")
    assert "DO NOT WRITE ON THIS PAGE" in (pages[27].extract_text() or "")

    rendered = fitz.open(paths["question_paper"])
    assert all(
        len(rendered[page_index].get_drawings()) >= 12 for page_index in (15, 19, 23)
    )


def test_paper_three_numeric_mcq_reserves_a_clear_tariff_gutter(tmp_path: Path) -> None:
    paths = generate_package(
        paper="3",
        syllabus_path=ROOT / "data" / "syllabus.json",
        output_dir=tmp_path,
        seed=26090108,
    )

    with fitz.open(paths["question_paper"]) as document:
        page = next(
            page
            for page in document
            if "The consumer price index was" in page.get_text()
        )
        blocks = page.get_text("blocks")
        stem = next(block for block in blocks if block[4].startswith("5 The consumer"))
        tariff = next(
            block
            for block in blocks
            if block[4].strip() == "[1]" and abs(block[1] - stem[1]) < 2
        )
        assert tariff[0] - stem[2] >= 15 * 72 / 25.4


def test_extra_answer_page_uses_open_ocr_rule_grammar(tmp_path: Path) -> None:
    paths = generate_package(
        paper="1",
        syllabus_path=ROOT / "data" / "syllabus.json",
        output_dir=tmp_path,
        seed=123,
    )

    document = fitz.open(paths["question_paper"])
    try:
        page = document[17]
        rules = [
            span
            for block in page.get_text("dict")["blocks"]
            for line in block.get("lines", [])
            for span in line.get("spans", [])
            if span.get("text", "").strip().startswith("...")
        ]
        assert len(rules) == 25
        assert any(
            drawing["rect"].width <= 1 and drawing["rect"].height > 490
            for drawing in page.get_drawings()
        )
    finally:
        document.close()


def test_section_transition_blank_matches_ocr_message_baselines(
    tmp_path: Path,
) -> None:
    paths = generate_package(
        paper="1",
        syllabus_path=ROOT / "data" / "syllabus.json",
        output_dir=tmp_path,
        seed=123,
    )

    document = fitz.open(paths["question_paper"])
    try:
        page = document[8]
        assert page.search_for("BLANK PAGE")[0].y0 == pytest.approx(62, abs=3)
        assert page.search_for("DO NOT WRITE ON THIS PAGE")[0].y0 == (
            pytest.approx(397, abs=3)
        )
        assert page.search_for("Section B starts on the next page")[0].y0 == (
            pytest.approx(436, abs=3)
        )
        for text in ("9", "Turn over"):
            box = page.search_for(text)[0] + (-2, -2, 2, 2)
            pixels = page.get_pixmap(
                matrix=fitz.Matrix(2, 2),
                colorspace=fitz.csGRAY,
                clip=box,
                alpha=False,
            )
            assert min(pixels.samples) < 100
    finally:
        document.close()


def test_unheaded_extra_leaf_uses_continuation_rule_count(tmp_path: Path) -> None:
    paths = generate_package(
        paper="1",
        syllabus_path=ROOT / "data" / "syllabus.json",
        output_dir=tmp_path,
        seed=123,
    )

    document = fitz.open(paths["question_paper"])
    try:
        page = document[18]
        rules = [
            span
            for block in page.get_text("dict")["blocks"]
            for line in block.get("lines", [])
            for span in line.get("spans", [])
            if span.get("text", "").strip().startswith("...")
        ]
        assert len(rules) == 27
        assert "write the question numbers clearly" not in page.get_text()
    finally:
        document.close()


def test_full_response_leaves_use_reference_dot_text_grammar(tmp_path: Path) -> None:
    paths = generate_package(
        paper="1",
        syllabus_path=ROOT / "data" / "syllabus.json",
        output_dir=tmp_path,
        seed=123,
    )

    with fitz.open(paths["question_paper"]) as document:
        for page_index in (10, 11, 14, 15):
            page = document[page_index]
            rules = [
                span
                for block in page.get_text("dict")["blocks"]
                for line in block.get("lines", [])
                for span in line.get("spans", [])
                if span.get("text", "").strip().startswith("...")
            ]
            assert len(rules) == 27
            assert all(len(rule["text"]) == 155 for rule in rules)


def test_paper_three_questions_share_bound_extract_and_figure_data() -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 26080100)
    option = paper.sections[1].options[0]

    for question in option.questions:
        context = question.authoring_context
        assert context["extract_text"]
        figure = context["figure"]
        extract_number = int(figure["number"].split(".")[0])
        assert context["extract_text"] == option.stimulus[extract_number - 1]
        assert f"Figure {figure['number']}" in context["extract_text"]
        assert f"Extract {figure['number'].split('.')[0]}" in question.source_references


def test_paper_three_evaluation_credit_stays_with_its_extract() -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    evaluation = next(
        question
        for section in paper.sections
        for option in section.options
        for question in option.questions
        if question.number == "36"
    )
    guidance = "\n".join(evaluation.mark_scheme)
    primary = next(
        line for line in evaluation.mark_scheme if line.startswith("AO3, one analysis")
    )

    assert "export consolidation hub" in primary
    assert "foreign demand responds" in primary
    assert "part-empty freight units" in guidance
    assert "off-peak fare cap" not in guidance
    assert "reserved berth window" not in guidance
    assert evaluation.assessment_objectives == {"AO1": 2, "AO2": 3, "AO3": 4, "AO4": 6}


@pytest.mark.parametrize(
    ("number", "extract_id", "figure_id"),
    [
        ("31", "Extract 1", "Figure 1.1"),
        ("33", "Extract 1", "Figure 1.1"),
        ("35", "Extract 2", "Figure 2.1"),
        ("36", "Extract 2", "Figure 2.1"),
        ("37", "Extract 3", "Figure 3.1"),
        ("38", "Extract 3", "Figure 3.1"),
    ],
)
def test_paper_three_review_uses_only_bound_extract_and_complete_figure(
    number: str, extract_id: str, figure_id: str
) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    option = paper.sections[1].options[0]
    index = next(
        i for i, question in enumerate(option.questions) if question.number == number
    )
    question = option.questions[index]
    topic = next(topic for topic in SYLLABUS.topics if topic.id == question.topic_id)
    review_source = task_source(
        AssessmentPromptTask((1, 0, index), question, option, topic, paper.paper_code)
    )

    evidence = {row["id"]: row["text"] for row in review_source["evidence"]}
    assert set(evidence) == {extract_id, figure_id}
    assert evidence[extract_id] == question.authoring_context["extract_text"]
    assert "chart_values" not in review_source
    assert "chart_labels" not in review_source
    if number == "38":
        assert '"values": [108.0,' in evidence[figure_id]
        assert '"label": "Sailing frequency index"' in evidence[figure_id]
        assert '"values": [94.0,' in evidence[figure_id]
        assert '"values": [88.0,' not in evidence[figure_id]


def test_paper_three_export_uses_the_same_bound_reviewer_evidence() -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    option = paper.sections[1].options[0]
    question = option.questions[-1]
    item = _extract_items(
        paper.model_dump(mode="json"), subject="economics_ocr", paper_number="3"
    )[-1]
    extract, figure = item["context"]
    assert extract == option.stimulus[2]
    assert json.loads(figure)["series"][1]["label"] == "Sailing frequency index"
    expected_source = task_source(
        AssessmentPromptTask((1, 0, 7), question, option, None, paper.paper_code)
    )
    expected_ids = ["Extract 3", "Figure 3.1"]
    assert item["evidence_ids"] == expected_ids
    assert (
        demand_item(AssessmentPromptTask((1, 0, 7), question, option, None))[
            "evidence_ids"
        ]
        == expected_ids
    )
    projection = item["difficulty_candidate_projection"]
    assert projection["review_content"]["parent_source"] == expected_source
    assert projection["identity_content"]["source_bindings"] == {
        "printed_stimulus_ids": ["Extract 3"],
        "declared_figure_id": "Figure 3.1",
    }


def test_paper_three_rejects_mismatched_printed_extract() -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    option = paper.sections[1].options[0]
    question = option.questions[-1]
    changed = option.model_copy(
        update={"stimulus": [*option.stimulus[:2], "Extract 3: Incorrect source."]}
    )
    with pytest.raises(ValueError, match="does not match the printed source"):
        task_source(AssessmentPromptTask((1, 0, 7), question, changed, None))


@pytest.mark.parametrize("index", [6, 7])
@pytest.mark.parametrize("change", ["drop-series", "change-value", "renumber"])
def test_paper_three_rejects_item_figure_that_disagrees_with_printed_figure(
    index: int,
    change: str,
) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    option = paper.sections[1].options[0]
    changed = option.questions[index].model_copy(deep=True)
    figure = changed.authoring_context["figure"]
    if change == "drop-series":
        figure["series"].pop()
    elif change == "change-value":
        figure["series"][0]["values"][0] = 999.0
    else:
        figure["number"] = "3.2"
    option.questions[index] = changed

    with pytest.raises(ValueError, match="does not match the printed figure"):
        task_source(AssessmentPromptTask((1, 0, index), changed, option, None))
    with pytest.raises(ValueError, match="does not match the printed figure"):
        _extract_items(
            paper.model_dump(mode="json"), subject="economics_ocr", paper_number="3"
        )


def test_paper_three_rejects_reordered_printed_extract_slots() -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    option = paper.sections[1].options[0]
    option.stimulus.reverse()

    with pytest.raises(ValueError, match="does not match the printed source"):
        task_source(AssessmentPromptTask((1, 0, 7), option.questions[7], option, None))
    with pytest.raises(ValueError, match="does not match the printed source"):
        _extract_items(
            paper.model_dump(mode="json"), subject="economics_ocr", paper_number="3"
        )


@pytest.mark.parametrize("change", ["missing-labels", "incomplete-series"])
def test_paper_three_bound_figure_cannot_fall_back_to_another_extract(
    change: str,
) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    option = paper.sections[1].options[0]
    for index in (6, 7):
        question = option.questions[index].model_copy(deep=True)
        figure = question.authoring_context["figure"]
        if change == "missing-labels":
            figure["labels"] = []
        else:
            figure["series"][1]["values"].pop()
        option.questions[index] = question

    with pytest.raises(ValueError, match="does not match the printed figure"):
        _paper_three_figure(option, 3)


@pytest.mark.parametrize("change", ["remove-binding", "rebind-to-another-extract"])
def test_paper_three_requires_each_question_to_keep_its_layout_binding(
    change: str,
) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    option = paper.sections[1].options[0]
    question = option.questions[7]
    if change == "remove-binding":
        question.authoring_context.pop("bound_extract_id")
    else:
        question.authoring_context = option.questions[5].authoring_context.copy()
        question.source_references = ["Extract 2"]

    with pytest.raises(ValueError, match="Invalid question-owned extract"):
        task_source(AssessmentPromptTask((1, 0, 7), question, option, None))
    with pytest.raises(ValueError, match="Invalid question-owned extract"):
        _extract_items(
            paper.model_dump(mode="json"), subject="economics_ocr", paper_number="3"
        )


def test_mark_scheme_uses_dense_ocr_tables_and_guidance_pages(tmp_path: Path) -> None:
    paths = generate_package(
        paper="1",
        syllabus_path=ROOT / "data" / "syllabus.json",
        output_dir=tmp_path,
        seed=123,
    )

    pages = PdfReader(paths["mark_scheme"]).pages
    assert "PREPARATION FOR MARKING" in (pages[2].extract_text() or "")
    assert "LEVELS OF RESPONSE" in (pages[9].extract_text() or "")
    question_page = pages[10].extract_text() or ""
    assert all(
        heading in question_page
        for heading in ("Question", "Answer", "Mark", "Guidance")
    )
    all_text = "\n".join(page.extract_text() or "" for page in pages)
    assert "Question 1(b) diagram guidance" in all_text
    data_page = all_text
    assert "x 100 =" in data_page
    assert "index points" in data_page
    assert "Worked calculation" not in data_page
    objectives_page = pages[-2].extract_text() or ""
    assert all(
        heading in objectives_page for heading in ("AO1", "AO2", "AO3", "AO4", "TOTAL")
    )

    rendered = fitz.open(paths["mark_scheme"])
    assert any(
        abs(drawing["rect"].width - 726.96) < 1
        for drawing in rendered[10].get_drawings()
    )
    diagram = next(
        page
        for page in rendered
        if "diagram guidance" in page.get_text() and "contestability" in page.get_text()
    )
    diagram_text = diagram.get_text().casefold()
    assert "diagram guidance" in diagram_text
    assert "contestability" in diagram_text
    assert "labour" not in diagram_text
    assert "entry increases competitive supply" in diagram_text
    assert diagram_text.splitlines().count("d") == 2
    assert diagram_text.splitlines().count("s") == 2
    assert "s1" in diagram_text.splitlines()
    # This is a two-panel appendix; it no longer shares the short item's table.
    # The thirteen graph lines and the page header must all be present.
    assert len(diagram.get_drawings()) >= 14


def test_business_objectives_use_cost_and_revenue_diagrams(tmp_path: Path) -> None:
    paths = generate_package(
        paper="1",
        syllabus_path=ROOT / "data" / "syllabus.json",
        output_dir=tmp_path,
        seed=1,
    )

    diagram_page = next(
        page.extract_text() or ""
        for page in PdfReader(paths["mark_scheme"]).pages
        if "Profit maximisation: MC = MR" in (page.extract_text() or "")
    )
    assert "Profit maximisation: MC = MR" in diagram_page
    assert "Revenue maximisation: MR = 0" in diagram_page
    assert "Entry increases competitive supply" not in diagram_page


def test_long_short_answer_scheme_terminates_without_losing_points(
    tmp_path: Path,
) -> None:
    paper = build_paper(RULES["paper_1"], SYLLABUS, 123)
    section = paper.sections[0]
    option = section.options[0]
    questions = list(option.questions)
    target = questions[2]
    marking_points = [
        f"Overflow evidence point {index:02d}: credit this distinct valid reason."
        for index in range(1, 19)
    ]
    questions[2] = target.model_copy(update={"mark_scheme": marking_points})
    option = option.model_copy(update={"questions": questions})
    section = section.model_copy(update={"options": [option]})
    paper = paper.model_copy(update={"sections": [section, *paper.sections[1:]]})
    output = tmp_path / "long-mark-scheme.pdf"

    result = render_pdf_atomically(
        output,
        lambda temporary: render_mark_scheme(paper, temporary),
        role="mark scheme",
        timeout_seconds=5,
    )

    text = "\n".join(page.extract_text() or "" for page in PdfReader(output).pages)
    assert result.elapsed_seconds < 5
    assert result.pages > 10
    assert all(point in text for point in marking_points)


def test_credit_table_terminates_when_generated_points_are_exhausted() -> None:
    paper = build_paper(RULES["paper_1"], SYLLABUS, 123)
    question = paper.sections[0].options[0].questions[4]
    question = question.model_copy(
        update={"mark_scheme": ["One concise valid indicative point."]}
    )

    flowables = _scheme_block(question)

    assert flowables
