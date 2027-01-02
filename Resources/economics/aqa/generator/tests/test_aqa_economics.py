from __future__ import annotations

import json
import random
import re
from copy import deepcopy
from decimal import Decimal
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace

import pymupdf as fitz
import pytest
from aqaecongen import generator as aqa_generator
from aqaecongen import render_pdf
from aqaecongen.cli import generate_package
from aqaecongen.configs import PAPER3_VISUAL_QUESTION_NUMBERS, RULES
from aqaecongen.generator import build_paper
from aqaecongen.level_policy import level_guidance, level_rows
from aqaecongen.render_pdf import _visible_scheme_points, render_question_paper
from aqaecongen.syllabus import load_syllabus
from aqaecongen.written_tasks import PROFILES
from pypdf import PdfReader
from reportlab.graphics.shapes import Drawing

from Backend.Core.ai_assessment import GenerationPolicy, _candidate_question, _Task
from Backend.Core.assessment_contracts import EvidenceRecord
from Backend.Core.assessment_package import _extract_items
from Backend.Core.assessment_prompts import task_source
from Backend.Core.assessment_quality import assert_distinct_items
from Backend.Core.exam_blueprints import (
    GeneratedQuestion,
    MarkSchemePoint,
    resolve_question_rules,
    validate_generated_paper,
    validate_rule,
)
from Backend.Core.independent_solver import IndependentSolver
from Backend.Core.model_review import (
    review_economics_diagram,
    review_economics_extract_explanation,
)
from Backend.Core.pdf_validation import extract_pdf_evidence
from Backend.Core.subjects.economics_contracts import (
    AQA_ECONOMICS_DIAGRAM_SCOPE,
    AQA_ECONOMICS_DISCUSSION_SCOPE,
    AQA_ECONOMICS_EVALUATION_SCOPE,
    AQA_ECONOMICS_EXTRACT_SCOPE,
    AQA_ECONOMICS_THEORY_SCOPE,
    aqa_economics_diagram,
    aqa_economics_extract_fact,
    verify_aqa_economics_diagram_credit,
)
from Backend.Core.subjects.selected_response import solve_selected_response
from tests.generator_fixtures import OfflineClient, json_array, required

ROOT = Path(__file__).resolve().parents[1]
SYLLABUS = load_syllabus(ROOT / "data" / "syllabus.json")


def test_all_paper_rules_have_exact_candidate_marks_and_syllabus_scope() -> None:
    for rule in RULES.values():
        validate_rule(rule, SYLLABUS.topic_ids)


def test_paper_three_cover_counts_all_compulsory_mcqs(tmp_path):
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=270127)
    profile = render_pdf._cover_profile(paper)
    assert profile.mark_rows == (("A", 30), ("B", 50))
    assert sum(marks for _section, marks in profile.mark_rows) == paper.total_marks
    output = tmp_path / "paper-three.pdf"
    render_question_paper(paper, output)
    with fitz.open(output) as document:
        cover = document[0]
        text = cover.get_text()
        assert "For Examiner's Use" in text
        assert "A\nB\nTOTAL" in text
        assert "The maximum mark for this paper is 80." in text
        assert "Use the separate source insert to answer Section B." in text
        assert "separate answer booklet" not in text
        assert "additional answer pages" in text
        assert "Check your answers if you have time" not in text
        scoring_note = cover.search_for(
            "Incorrect multiple-choice answers do not lose marks."
        )
        assert len(scoring_note) == 1
        assert scoring_note[0].y1 < 770
        assert "PRACTICE/7136/3" not in text
        assert "PRACTICE/7136/3" in document[1].get_text()


def test_paper_one_and_two_have_exact_aqa_choice_structure() -> None:
    for paper_id in ("paper_1", "paper_2"):
        rule = RULES[paper_id]
        assert [
            (s.option_count, s.answer_options, s.option_marks) for s in rule.sections
        ] == [
            (2, 1, 40),
            (3, 1, 40),
        ]
        assert [
            (q.kind, q.marks, q.command_word) for q in rule.sections[0].questions
        ] == [
            ("calculation", 2, "Calculate"),
            ("data_response", 4, "Explain"),
            ("diagram_analysis", 9, "Explain"),
            ("extended_response", 25, "Discuss"),
        ]
        assert [q.marks for q in rule.sections[1].questions] == [15, 25]


@pytest.mark.parametrize(
    ("paper_id", "seed", "topic_id", "theory", "source_fact", "inference"),
    [
        (
            "paper_2",
            3,
            "4.2.1",
            ("recorded goods", "purchasing power"),
            "real gdp has risen faster than population",
            "real gdp grew faster than population",
        ),
        (
            "paper_2",
            123,
            "4.2.4",
            ("borrowing", "repayments"),
            "a high share of household spending and business investment is credit-financed",
            "high reliance on credit",
        ),
        (
            "paper_2",
            72,
            "4.2.6",
            ("foreign-currency", "volumes"),
            "export and import demand become more price responsive after existing contracts expire",
            "contract",
        ),
        (
            "paper_1",
            0,
            "4.1.5",
            ("entry", "pricing"),
            "entry costs have fallen after a common distribution platform opened",
            "distribution platform",
        ),
    ],
)
def test_four_mark_explanation_credits_distinct_theory_and_applied_causal_steps(
    paper_id, seed, topic_id, theory, source_fact, inference
) -> None:
    paper = build_paper(RULES[paper_id], SYLLABUS, seed=seed)
    option = next(
        o for o in paper.sections[0].options if o.questions[1].topic_id == topic_id
    )
    question = option.questions[1]
    points = question.structured_mark_scheme
    assert [(p.assessment_objective, p.marks) for p in points] == [
        ("AO1", 1),
        ("AO1", 1),
        ("AO2", 1),
        ("AO2", 1),
    ]
    assert question.assessment_objectives == {"AO1": 2, "AO2": 2}
    for point, step in zip(points[:2], theory, strict=True):
        assert step in point.text.casefold()
        assert not point.text.casefold().startswith("define ")
    assert source_fact in option.stimulus[0].casefold()
    assert source_fact in points[2].text.casefold()
    assert "quotation" in " ".join(points[2].do_not_accept).casefold()
    assert "index" in " ".join(points[2].do_not_accept).casefold()
    assert inference in points[3].text.casefold()
    assert "general mechanism" in " ".join(points[3].do_not_accept).casefold()


def test_live_explanation_binds_extract_a_without_locking_stem_wording() -> None:
    paper = build_paper(RULES["paper_2"], SYLLABUS, seed=123)
    option = paper.sections[0].options[0]
    question = option.questions[1]
    topic = next(topic for topic in SYLLABUS.topics if topic.id == question.topic_id)
    task = _Task((0, 0, 1), question, option, topic, paper.paper_code)
    valid_prompt = (
        "Explain how higher interest rates can curb credit-financed consumption "
        "and investment in Borealis. Use Extract A."
    )

    def candidate(prompt):
        return _candidate_question(
            task,
            {"prompt": prompt, "mark_scheme": []},
            client=SimpleNamespace(),
            policy=GenerationPolicy(),
        )

    with pytest.raises(ValueError, match="required source"):
        candidate(valid_prompt.replace("Extract A", "the unnumbered extracts"))
    authored = candidate(valid_prompt)
    assert authored.prompt == valid_prompt != question.prompt
    assert authored.structured_mark_scheme == question.structured_mark_scheme
    assert question.source_references == ["Extract A"]
    assert {"id": "Extract A", "text": option.stimulus[0]} in json_array(
        task_source(task)["evidence"]
    )


def test_rail_freight_external_cost_is_solved_from_printed_exhibit():
    paper = build_paper(RULES["paper_1"], SYLLABUS, seed=26094602)
    option = paper.sections[0].options[1]
    question = next(q for q in option.questions if q.number == "6")
    public = question.model_dump(
        include={"prompt", "marks", "kind", "assessment_objectives"}
    )
    public["subject"] = "economics_aqa"
    extract = EvidenceRecord(id="Extract A", text=option.stimulus[0])
    solver = IndependentSolver()
    solution = solver.solve_if_deterministic(public, [extract])
    assert solution is not None
    assert solution.verified_scope == AQA_ECONOMICS_EXTRACT_SCOPE
    assert solution.evidence_ids == ["Extract A"]
    assert "marginal social cost" in solution.answer
    assert "above the socially efficient quantity" in solution.answer

    charged = extract.model_copy(
        update={"text": extract.text.replace("not included", "included")}
    )
    assert solver.solve_if_deterministic(public, [charged]) is None

    class Editor:
        outcome = "above"

        def generate_json(self, prompt):
            assert "socially efficient quantity" in prompt
            assert "social optimum" in prompt
            return {"outcome": self.outcome}

    editor = Editor()
    arguments = dict(
        stem=question.prompt,
        extract=aqa_economics_extract_fact(extract.text),
        answer=solution.answer,
        marking=[
            point.text for point in question.structured_mark_scheme if point.marks
        ],
        verified_causal_trace=True,
    )
    assert review_economics_extract_explanation(editor, **arguments).approved
    editor.outcome = "below"
    assert not review_economics_extract_explanation(editor, **arguments).approved


def test_rail_freight_diagram_keeps_market_output_and_reduces_efficient_output():
    paper = build_paper(RULES["paper_1"], SYLLABUS, seed=26094602)
    option = paper.sections[0].options[1]
    question = next(q for q in option.questions if q.number == "7")
    public = question.model_dump(
        include={"prompt", "marks", "kind", "assessment_objectives"}
    )
    public["subject"] = "economics_aqa"
    extract = EvidenceRecord(id="Extract A", text=option.stimulus[0])
    solution = IndependentSolver().solve_if_deterministic(public, [extract])
    assert solution is not None
    assert solution.verified_scope == AQA_ECONOMICS_DIAGRAM_SCOPE
    assert "does not change market output" in solution.answer
    assert "socially efficient output falls" in solution.answer
    model, _steps = required(
        aqa_economics_diagram(question.prompt, aqa_economics_extract_fact(extract.text))
    )
    verify_aqa_economics_diagram_credit(question.model_dump(mode="json"), model)

    class Editor:
        market_direction = "unchanged"

        def generate_json(self, prompt):
            if prompt.startswith(
                "According to this mark criterion, does market output"
            ):
                assert "stay unchanged" in prompt
                assert "market output Qm stays unchanged" in prompt
                assert "socially efficient output" not in prompt
                return {"direction": self.market_direction}
            return {"direction": "fall"}

    editor = Editor()

    axes = (("socially efficient output", "fall"), ("market output", "unchanged"))
    marking = [point for point in question.mark_scheme if "market output Qm" in point]

    assert review_economics_diagram(editor, axes=axes, marking=marking).approved
    assert not review_economics_diagram(
        editor,
        axes=axes,
        marking=["Show socially efficient output falling."],
    ).approved
    editor.market_direction = "fall"
    assert not review_economics_diagram(editor, axes=axes, marking=marking).approved


def test_rail_freight_tax_discussion_requires_both_printed_sources():
    paper = build_paper(RULES["paper_1"], SYLLABUS, seed=26094602)
    option = paper.sections[0].options[1]
    question = next(q for q in option.questions if q.number == "8")
    public = question.model_dump(
        include={"prompt", "marks", "kind", "assessment_objectives"}
    )
    public["subject"] = "economics_aqa"
    case = EvidenceRecord(id="Extract A", text=option.stimulus[0])
    policy = EvidenceRecord(id="Extract C", text=option.stimulus[2])
    solver = IndependentSolver()
    solution = solver.solve_if_deterministic(public, [case, policy])
    assert solution is not None
    assert solution.verified_scope == AQA_ECONOMICS_DISCUSSION_SCOPE
    assert solution.evidence_ids == ["Extract A", "Extract C"]
    assert "marginal external cost" in solution.answer
    assert "an enforceable standard" in solution.answer
    assert "depends on" in solution.steps[-1]
    omitted_policy = policy.model_copy(
        update={"text": "Extract C. No policy proposed."}
    )
    assert solver.solve_if_deterministic(public, [case, omitted_policy]) is None


@pytest.mark.parametrize(
    ("number", "scope", "expected"),
    [
        ("9", AQA_ECONOMICS_THEORY_SCOPE, "labour cost per unit"),
        ("10", AQA_ECONOMICS_EVALUATION_SCOPE, "installation"),
    ],
)
def test_productivity_and_technology_questions_have_independent_reasoning(
    number, scope, expected
):
    paper = build_paper(RULES["paper_1"], SYLLABUS, seed=26094602)
    question = next(
        q
        for option in paper.sections[1].options
        for q in option.questions
        if q.number == number
    )
    public = question.model_dump(
        include={"prompt", "marks", "kind", "assessment_objectives"}
    )
    public["subject"] = "economics_aqa"
    solution = IndependentSolver().solve_if_deterministic(public, [])
    assert solution is not None
    assert solution.verified_scope == scope
    assert expected in solution.answer.casefold()
    assert "demand" in solution.answer
    assert solution.evidence_ids == []


@pytest.mark.parametrize(
    ("number", "scope", "result"),
    [
        ("2", AQA_ECONOMICS_EXTRACT_SCOPE, "potential output"),
        ("3", AQA_ECONOMICS_DIAGRAM_SCOPE, "long-run aggregate supply"),
        ("4", AQA_ECONOMICS_DISCUSSION_SCOPE, "free-market reform"),
    ],
)
def test_supply_side_investment_is_bound_to_the_printed_policy(number, scope, result):
    paper = build_paper(RULES["paper_2"], SYLLABUS, seed=26094603)
    option = paper.sections[0].options[0]
    question = next(q for q in option.questions if q.number == number)
    public = question.model_dump(
        include={"prompt", "marks", "kind", "assessment_objectives"}
    )
    public["subject"] = "economics_aqa"
    extract = EvidenceRecord(id="Extract A", text=option.stimulus[0])
    policy = (
        [EvidenceRecord(id="Extract C", text=option.stimulus[2])]
        if number == "4"
        else []
    )
    solver = IndependentSolver()
    solution = solver.solve_if_deterministic(public, [extract, *policy])
    assert solution is not None
    assert solution.verified_scope == scope
    assert solution.evidence_ids == ["Extract A", *(source.id for source in policy)]
    assert result in solution.answer.casefold()

    changed = extract.model_copy(
        update={"text": extract.text.replace("are expected", "are not expected", 1)}
    )
    assert solver.solve_if_deterministic(public, [changed, *policy]) is None


def test_printed_four_mark_explanation_awards_one_mark_per_criterion(tmp_path) -> None:
    paper = build_paper(RULES["paper_2"], SYLLABUS, seed=123)
    question = paper.sections[0].options[0].questions[1]
    path = tmp_path / "mark-scheme.pdf"
    render_pdf.render_mark_scheme(paper, path)
    with fitz.open(path) as document:
        matching_pages = [
            text
            for page in document
            if question.prompt in (text := " ".join(page.get_text().split()))
        ]

    assert len(matching_pages) == 1
    for point in question.structured_mark_scheme:
        assert f"1 mark: {point.text}" in matching_pages[0]


def test_aqa_economics_level_policy_matches_published_tariff_bands() -> None:
    assert [row.mark_range for row in level_rows(9)] == ["7–9", "4–6", "1–3", "0"]
    assert [row.mark_range for row in level_rows(15)] == [
        "11–15",
        "6–10",
        "1–5",
        "0",
    ]
    assert [row.mark_range for row in level_rows(25)] == [
        "21–25",
        "16–20",
        "11–15",
        "6–10",
        "1–5",
        "0",
    ]

    fifteen_mark_guidance = " ".join(level_guidance(15)).casefold()
    assert "analysis" in fifteen_mark_guidance
    assert "evaluation" not in fifteen_mark_guidance
    assert "judgement" not in fifteen_mark_guidance


def test_generated_written_questions_keep_the_tariff_specific_level_policy() -> None:
    expected_ranges = {
        9: {"7–9", "4–6", "1–3"},
        10: {"8–10", "4–7", "1–3"},
        15: {"11–15", "6–10", "1–5"},
        25: {"21–25", "16–20", "11–15", "6–10", "1–5"},
    }
    for rule in RULES.values():
        paper = build_paper(rule, SYLLABUS, seed=26092842)
        for section in paper.sections:
            for option in section.options:
                for question in option.questions:
                    if question.marks not in expected_ranges:
                        continue
                    assert question.authoring_context["level_policy_id"] == (
                        f"aqa-economics-{question.marks}-mark"
                    )
                    guidance = " ".join(question.mark_scheme)
                    assert expected_ranges[question.marks] <= {
                        row.mark_range for row in level_rows(question.marks)
                    }
                    assert all(
                        mark_range in guidance
                        for mark_range in expected_ranges[question.marks]
                    )
                    if question.marks == 15:
                        assert "evaluation" not in guidance.casefold()
                        assert "judgement" not in guidance.casefold()


def test_written_tasks_are_topic_specific_and_do_not_use_vague_outcome_stems() -> None:
    forbidden = (
        "outcomes associated with",
        "most effective way to improve outcomes",
        "could affect firms, households and wider economic outcomes",
    )
    for paper_id, seed in (("paper_1", 26092842), ("paper_2", 26092843)):
        paper = build_paper(RULES[paper_id], SYLLABUS, seed=seed)
        questions = [
            question
            for section in paper.sections
            for option in section.options
            for question in option.questions
        ]
        combined = " ".join(question.prompt for question in questions).casefold()
        assert all(phrase not in combined for phrase in forbidden)
        for question in questions:
            if question.marks < 4:
                continue
            focus_terms = question.authoring_context.get("task_focus_terms")
            assert isinstance(focus_terms, list) and focus_terms
            assert any(
                term.casefold() in question.prompt.casefold() for term in focus_terms
            )
            assert question.authoring_context.get("item_specific_mark_scheme") is True
            scheme = " ".join(question.mark_scheme).casefold()
            assert "demonstrate precise knowledge of" not in scheme
            assert "where it is relevant to the question" not in scheme


def test_distribution_contexts_are_economies_not_unrelated_industries() -> None:
    paper = build_paper(RULES["paper_1"], SYLLABUS, seed=26092842)
    distribution_option = next(
        option
        for section in paper.sections
        for option in section.options
        if option.questions[0].topic_id == "4.1.7"
    )
    combined = " ".join(
        [distribution_option.title, *distribution_option.stimulus]
        + [question.prompt for question in distribution_option.questions]
    ).casefold()
    assert all(industry not in combined for industry in aqa_generator.INDUSTRIES)
    diagram_question = next(
        question
        for question in distribution_option.questions
        if question.kind == "diagram_analysis"
    )
    assert "distribution of disposable income" in diagram_question.prompt.casefold()


@pytest.mark.parametrize(
    "paper_id,seed",
    [
        ("paper_1", 26080102),
        ("paper_2", 26080103),
        ("paper_2", 1),
        ("paper_3", 26080104),
    ],
)
def test_written_cases_add_distinct_evidence_across_the_paper(paper_id, seed):
    paper = build_paper(RULES[paper_id], SYLLABUS, seed=seed)
    section = paper.sections[1 if paper_id == "paper_3" else 0]
    sentences = [
        sentence
        for case in section.options
        for paragraph in case.stimulus
        for sentence in re.split(r"(?<=\.) ", paragraph)
    ]
    assert len(sentences) == len(set(sentences))


def test_unrecognised_extract_cannot_borrow_evidence_from_another_case():
    with pytest.raises(ValueError, match="Unknown economics extract"):
        aqa_generator._evidence_depth(random.Random(1), "E", expanded=False)


def test_each_written_source_is_built_around_its_topic_specific_case() -> None:
    for topic in SYLLABUS.topics:
        profile = PROFILES[topic.id]
        extracts = aqa_generator._stimulus(
            topic,
            "Testland",
            1234,
            [100.0, 102.0, 99.0, 104.0, 106.0],
            random.Random(42),
            task_profile=profile,
        )
        combined = " ".join(extracts)
        assert profile.source_evidence in combined
        assert profile.data_mechanism in combined
        assert profile.recommendation in combined
        assert "largest participants account" not in combined.casefold()
        assert "explains the observed outcome" not in combined.casefold()


def test_written_diagram_contract_binds_prompt_scheme_and_renderer(monkeypatch) -> None:
    captured: list[dict[str, object]] = []

    def capture(
        topic_id: str,
        number: str,
        visual: dict[str, object] | None = None,
    ) -> Drawing:
        captured.append(dict(visual or {}))
        return Drawing(100, 50)

    monkeypatch.setattr(render_pdf, "_economic_diagram", capture)
    for paper_id, seed in (("paper_1", 26092842), ("paper_2", 26092843)):
        paper = build_paper(RULES[paper_id], SYLLABUS, seed=seed)
        diagrams = [
            question
            for section in paper.sections
            for option in section.options
            for question in option.questions
            if question.kind == "diagram_analysis"
        ]
        assert diagrams
        for question in diagrams:
            contract = question.authoring_context["written_diagram_contract"]
            assert contract["cause"].casefold() in question.prompt.casefold()
            assert (
                contract["effect"].casefold()
                in " ".join(question.mark_scheme).casefold()
            )
            before = len(captured)
            render_pdf._scheme_question_page(
                question,
                segment=2,
                segment_count=2,
            )
            assert captured[before] == contract


def test_written_diagram_renderer_prints_the_declared_economic_structure() -> None:
    required_by_kind = {
        "ppf_shift": {"PPF1", "PPF2"},
        "lorenz_shift": {"Line of equality", "Lorenz 1", "Lorenz 2"},
        "externality": {"MSC1", "MSC2", "MPC", "MSB", "Qm", "Qs1", "Qs2"},
        "market_shift": {"E1", "E2"},
        "labour_market_shift": {"DL1", "DL2", "SL", "E1", "E2"},
        "aggregate_shift": {"E1", "E2"},
    }
    for topic_id, profile in PROFILES.items():
        contract = profile.diagram_contract
        drawing = render_pdf._economic_diagram(topic_id, "3", contract)
        labels = {
            item.text
            for item in drawing.contents
            if hasattr(item, "text") and isinstance(item.text, str)
        }
        assert contract["x_axis"] in labels
        assert contract["y_axis"] in labels
        assert required_by_kind[contract["visual_kind"]] <= labels


def test_item_specific_schemes_do_not_duplicate_text_as_ao_labels() -> None:
    for rule in RULES.values():
        paper = build_paper(rule, SYLLABUS, seed=26092842)
        for section in paper.sections:
            for option in section.options:
                for question in option.questions:
                    if not question.authoring_context.get("item_specific_mark_scheme"):
                        continue
                    awarded = [
                        point
                        for point in question.structured_mark_scheme
                        if point.marks > 0
                    ]
                    assert len({point.text for point in awarded}) == len(awarded)
                    assert all("[AO" not in point.text for point in awarded)
                    assert {
                        objective: sum(
                            point.marks
                            for point in awarded
                            if point.assessment_objective == objective
                        )
                        for objective in question.assessment_objectives
                    } == question.assessment_objectives
                    assert question.authoring_context["observable_mark_points"] == [
                        point.text for point in awarded
                    ]


def test_paper_three_has_thirty_mcqs_and_fifty_mark_case_study() -> None:
    rule = RULES["paper_3"]
    assert rule.sections[0].option_count == 30
    assert rule.sections[0].candidate_marks == 30
    assert [(q.kind, q.marks, q.command_word) for q in rule.sections[1].questions] == [
        ("data_interpretation", 10, "Assess"),
        ("essay", 15, "Explain"),
        ("extended_response", 25, "Recommend"),
    ]


def test_paper_three_visual_questions_have_data_bound_diagrams() -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=123)
    questions = {
        int(option.questions[0].number): option.questions[0]
        for option in paper.sections[0].options
    }

    for number in PAPER3_VISUAL_QUESTION_NUMBERS:
        question = questions[number]
        context = question.authoring_context
        assert question.source_references == [f"Figure {number}"]
        assert context["visual_kind"] == "economic_shift_diagram"
        assert "correct_effect" not in context
        contract = context["selected_response_contract"]
        assert contract["operation"] == "economic_shift"
        assert contract["inputs"]["curve"] in {"D", "S", "AD", "SRAS", "LRAS"}
        assert contract["inputs"]["direction"] in {"left", "right"}
        assert context["preserve_prompt"] is True
        assert context["preserve_mark_scheme"] is True
        assert set(context) == {
            "visual_kind",
            "selected_response_contract",
            "preserve_prompt",
            "preserve_mark_scheme",
        }
        assert (
            f"{contract['inputs']['curve']} curve".casefold()
            not in question.prompt.casefold()
        )
        assert (
            f"to the {contract['inputs']['direction']}"
            not in question.prompt.casefold()
        )

        changed = deepcopy(question.model_dump(mode="json"))
        changed_inputs = changed["authoring_context"]["selected_response_contract"][
            "inputs"
        ]
        changed_inputs["direction"] = (
            "left" if changed_inputs["direction"] == "right" else "right"
        )
        changed_solution = solve_selected_response(changed)
        assert changed_solution is not None
        assert changed_solution["answer"] != question.choices[question.correct_choice]


def test_paper_three_visual_questions_have_distinct_candidate_visible_stems() -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=123)
    visual_questions = [
        option.questions[0]
        for option in paper.sections[0].options
        if int(option.questions[0].number) in PAPER3_VISUAL_QUESTION_NUMBERS
    ]

    assert_distinct_items(
        [
            {"id": question.number, "prompt": question.prompt}
            for question in visual_questions
        ],
        threshold=0.84,
        context="paper three visual MCQs",
    )


def test_visual_renderer_consumes_only_the_public_selected_response_contract(
    monkeypatch,
) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=123)
    question = next(
        option.questions[0]
        for option in paper.sections[0].options
        if int(option.questions[0].number) in PAPER3_VISUAL_QUESTION_NUMBERS
    )
    captured: dict[str, object] = {}

    def capture(topic_id: str, number: str, visual: dict[str, object] | None = None):
        captured.update(visual or {})
        return object()

    monkeypatch.setattr(render_pdf, "_economic_diagram", capture)
    render_pdf._mcq_visual(question)
    assert (
        captured == question.authoring_context["selected_response_contract"]["inputs"]
    )


def test_visual_key_is_derived_from_public_shift_not_private_choice() -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=123)
    question = next(
        option.questions[0]
        for option in paper.sections[0].options
        if int(option.questions[0].number) in PAPER3_VISUAL_QUESTION_NUMBERS
    )
    raw = question.model_dump(mode="json")
    raw["correct_choice"] = (question.correct_choice + 1) % 4
    solution = IndependentSolver().solve(raw, [])
    assert solution.answer == question.choices[question.correct_choice]
    assert solution.solution_source == "deterministic-candidate-inputs"


def test_generated_validation_rejects_private_key_drift_from_public_contract() -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=123)
    question = next(
        option.questions[0]
        for option in paper.sections[0].options
        if option.questions[0].authoring_context.get("selected_response_contract")
    )
    question.correct_choice = (question.correct_choice + 1) % 4
    question.mark_scheme = [
        f"Option {'ABCD'[question.correct_choice]}: {question.choices[question.correct_choice]}."
    ]
    with pytest.raises(ValueError, match="selected-response key"):
        validate_generated_paper(paper, RULES["paper_3"], SYLLABUS.topic_ids)


def _candidate_objectives(paper_id: str) -> dict[str, int]:
    totals = {f"AO{index}": 0 for index in range(1, 5)}
    rule = RULES[paper_id]
    for section in rule.sections:
        for option_index in range(1, section.answer_options + 1):
            for question in resolve_question_rules(section, option_index):
                for objective, marks in question.assessment_objectives.items():
                    totals[objective] += marks
    return totals


def test_actual_tasks_have_explicit_candidate_objective_vectors() -> None:
    assert _candidate_objectives("paper_1") == {
        "AO1": 15,
        "AO2": 22,
        "AO3": 25,
        "AO4": 18,
    }
    assert _candidate_objectives("paper_2") == {
        "AO1": 15,
        "AO2": 22,
        "AO3": 25,
        "AO4": 18,
    }
    assert _candidate_objectives("paper_3") == {
        "AO1": 22,
        "AO2": 24,
        "AO3": 19,
        "AO4": 15,
    }

    mcq = RULES["paper_3"].sections[0]
    mcq_totals = {f"AO{index}": 0 for index in range(1, 5)}
    operations = []
    for option_index in range(1, 31):
        question = resolve_question_rules(mcq, option_index)[0]
        operations.append(question.task_operation)
        for objective, marks in question.assessment_objectives.items():
            mcq_totals[objective] += marks
    assert mcq_totals == {"AO1": 12, "AO2": 14, "AO3": 4, "AO4": 0}
    assert operations.count("transform") == 6
    assert operations.count("analyse") == 12

    exact_operations = {
        number: resolve_question_rules(mcq, number)[0].task_operation
        for number in (1, 3, 7, 11, 17)
    }
    assert exact_operations == {
        1: "transform",
        3: "transform",
        7: "analyse",
        11: "analyse",
        17: "transform",
    }

    generated = build_paper(RULES["paper_3"], SYLLABUS, seed=26090101)
    exported = {
        int(item["id"].split("@", 1)[0]): item["task_operation"]
        for item in _extract_items(
            generated.model_dump(mode="json"), subject="Economics", paper_number="3"
        )
        if int(item["id"].split("@", 1)[0]) in exact_operations
    }
    assert exported == exact_operations


@pytest.mark.parametrize("number", [5, 15, 30])
def test_index_choices_cannot_be_solved_by_sorting(number: int) -> None:
    ranks = set()
    answers = set()
    for base in range(55, 181):
        for change in (5, 8, 10, 12, 15, 20):
            prompt, answer, choices, context = aqa_generator._index_mcq(
                number, base, change
            )
            values = [Decimal(choice.removesuffix("%")) for choice in choices]
            assert len(set(values)) == 4
            assert min(values) > 0
            item = {
                "kind": "multiple_choice",
                "marks": 1,
                "prompt": prompt,
                "choices": choices[::-1],
                "authoring_context": context,
            }
            assert required(solve_selected_response(item))["answer"] == answer
            value = Decimal(answer.removesuffix("%"))
            if number == 30:
                exact = Decimal(100 * change) / base
            else:
                exact = (
                    Decimal(base) * (100 + (-change if number == 15 else change)) / 100
                )
            assert [v for v in values if abs(v - exact) <= Decimal("0.05")] == [value]
            answers.add(value)
            ranks.add(sorted(values).index(value))
    assert len(ranks) >= 3
    assert len(answers) > 100


def test_index_mcqs_have_public_numeric_contract_and_semantically_unique_choices() -> (
    None
):
    for seed in (100, 26083134, 26090101):
        paper = build_paper(RULES["paper_3"], SYLLABUS, seed=seed)
        questions = [option.questions[0] for option in paper.sections[0].options]
        numeric = [
            question
            for question in questions
            if question.authoring_context.get("selected_response_contract", {}).get(
                "operation"
            )
            in {
                "index_percentage_increase",
                "index_percentage_decrease",
                "index_percentage_change",
            }
        ]
        assert len(numeric) == 3
        assert {
            question.authoring_context["selected_response_contract"]["operation"]
            for question in numeric
        } == {
            "index_percentage_increase",
            "index_percentage_decrease",
            "index_percentage_change",
        }
        for question in numeric:
            assert len(set(question.choices)) == 4
            operation = question.authoring_context["selected_response_contract"][
                "operation"
            ]
            if operation == "index_percentage_change":
                assert all(choice.endswith("%") for choice in question.choices)
                malformed = question.model_dump(mode="json")
                malformed["choices"][0] = malformed["choices"][0].removesuffix("%")
                with pytest.raises(ValueError, match="percent units"):
                    solve_selected_response(malformed)
                wrong_unit = question.model_dump(mode="json")
                wrong_unit["authoring_context"]["selected_response_contract"][
                    "unit"
                ] = "index"
                with pytest.raises(ValueError, match="format policy"):
                    solve_selected_response(wrong_unit)


@pytest.mark.parametrize("number", ["5", "15", "30"])
def test_index_mcq_authoring_cannot_invert_the_source_change(number: str) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=26080104)
    (option,) = [
        option
        for option in paper.sections[0].options
        if option.questions[0].number == number
    ]
    (question,) = option.questions
    inputs = question.authoring_context["selected_response_contract"]["inputs"]
    if number == "30":
        inverted = (
            f"The activity index initially stood at {inputs['final']} and later "
            f"fell to {Decimal(inputs['initial']):.1f}. Determine its percentage change."
        )
    else:
        direction = "reduction" if number == "5" else "rise"
        inverted = (
            f"A survey recorded {inputs['base']} on its index. Following a "
            f"{direction} of {inputs['rate_percent']}%, calculate the resulting index reading."
        )
    authored = _candidate_question(
        _Task(key=(0, 0, 0), question=question, option=option, topic=object()),
        {"prompt": inverted},
        client=SimpleNamespace(provider="test", model="synthetic"),
        policy=GenerationPolicy(),
    )
    assert authored.prompt == question.prompt
    assert authored.choices == question.choices
    assert authored.correct_choice == question.correct_choice


@pytest.mark.parametrize(
    ("number", "contradiction"),
    [
        (
            "3",
            "A retailer first charges £12 for 88 sales, then charges £10 for 100 sales. How does total expenditure change?",
        ),
        (
            "7",
            "In a survey, the poorest group moves from 25% of income to 20%, and the richest moves from 38% to 45%. Determine the impact on inequality.",
        ),
        (
            "11",
            "Policy borrowing rates decline from 6% to 4%. Credit finances 60% of expenditure by households and firms. Identify the likely effect.",
        ),
        (
            "17",
            "Suppose a currency appreciates. With export demand elasticity 0.9 and import demand elasticity 0.6, determine how the trade balance changes.",
        ),
    ],
)
def test_applied_mcq_keeps_the_question_tied_to_its_source(
    number: str, contradiction: str
) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=26080104)
    (option,) = [
        option
        for option in paper.sections[0].options
        if option.questions[0].number == number
    ]
    (question,) = option.questions
    result = _candidate_question(
        _Task(key=(0, 0, 0), question=question, option=option, topic=object()),
        {"prompt": contradiction},
        client=SimpleNamespace(provider="test", model="synthetic"),
        policy=GenerationPolicy(),
    )
    assert result.prompt == question.prompt
    assert result.choices == question.choices
    assert result.correct_choice == question.correct_choice


@pytest.mark.parametrize("number", sorted(PAPER3_VISUAL_QUESTION_NUMBERS))
def test_visual_mcq_separates_the_figures_scope_from_the_single_shock(number):
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=123)
    (question,) = paper.sections[0].options[number - 1].questions
    before_assumption, assumption, task = question.prompt.partition(
        " Assume nothing else changes. "
    )
    assert assumption
    figure, shock = before_assumption.split(". ", 1)
    assert figure.startswith(f"Figure {number} shows ")
    assert shock[0].isupper() and shock.endswith(".")
    assert "initial to the new equilibrium" in task
    assert question.source_references == [f"Figure {number}"]
    if number == 9:
        assert (
            figure
            == "Figure 9 shows demand and supply in the market for specialist food retailing"
        )
        assert shock == "Suppose a productivity improvement lowers firms' unit costs."
        assert question.choices[question.correct_choice] == (
            "Equilibrium price falls and equilibrium quantity rises"
        )


@pytest.mark.parametrize("number", sorted(PAPER3_VISUAL_QUESTION_NUMBERS))
def test_visual_mcq_keeps_the_source_figure(number: int) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=26080104)
    (option,) = [
        option
        for option in paper.sections[0].options
        if option.questions[0].number == str(number)
    ]
    (question,) = option.questions
    wrong_figure = 4 if number == 2 else 2
    revised = _candidate_question(
        _Task(key=(0, 0, 0), question=question, option=option, topic=object()),
        {
            "prompt": (
                f"Figure {wrong_figure} illustrates a market change. Use the chart "
                "to select the effect on both variables in equilibrium."
            )
        },
        client=SimpleNamespace(provider="test", model="synthetic"),
        policy=GenerationPolicy(),
    )
    assert revised.prompt == question.prompt
    assert revised.source_references == [f"Figure {number}"]
    assert revised.choices == question.choices
    assert revised.correct_choice == question.correct_choice


@pytest.mark.parametrize("number", ["24", "25"])
def test_long_run_aggregate_supply_labels_clear_the_figure_caption(number):
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=123)
    (question,) = paper.sections[0].options[int(number) - 1].questions
    drawing = render_pdf._mcq_visual(question)
    text_bounds = {
        shape.text: shape.getBounds()
        for shape in drawing.contents
        if hasattr(shape, "text")
    }
    caption_bottom, caption_top = text_bounds[f"Figure {number}"][1::2]
    assert caption_top <= drawing.height
    assert all(
        caption_bottom > text_bounds[label][3] + 2 for label in ("LRAS1", "LRAS2")
    )


@pytest.mark.parametrize(
    "rewrite",
    [
        "Figure 2 illustrates weaker consumer confidence reducing spending in the market for battery recycling. Based on the diagram, identify how equilibrium price and quantity change.",
        "Figure 2 shows the market for battery recycling after a change. From the diagram, identify whether the original equilibrium price was higher or lower than the new price.",
    ],
)
def test_visual_mcq_keeps_source_premise_and_task(rewrite: str) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=26080104)
    option = paper.sections[0].options[1]
    (question,) = option.questions
    assert question.number == "2"
    revised = _candidate_question(
        _Task(key=(0, 1, 0), question=question, option=option, topic=object()),
        {"prompt": rewrite},
        client=SimpleNamespace(provider="test", model="synthetic"),
        policy=GenerationPolicy(),
    )
    assert revised.prompt == question.prompt


def test_applied_mcqs_project_one_typed_source_into_prompt_key_and_solver() -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=26090101)
    questions = {
        int(option.questions[0].number): option.questions[0]
        for option in paper.sections[0].options
    }
    mutations = {
        1: ("secondary_after", "60", "20 units of product Y"),
        3: ("quantity_after", "75", "Total expenditure falls"),
        7: ("poorest_share_after", "10", "Income inequality rises"),
        11: (
            "interest_rate_after",
            "2",
            "Credit-financed consumption and investment strengthen",
        ),
        17: (
            "export_elasticity",
            "0.1",
            "The trade balance is more likely to worsen",
        ),
    }

    for number, (field, value, expected) in mutations.items():
        question = questions[number]
        raw = question.model_dump(mode="json")
        contract = raw["authoring_context"]["selected_response_contract"]
        assert question.source_dependency == "stem"
        assert all(
            str(source_value) in question.prompt
            for source_value in contract["inputs"].values()
        )

        source = aqa_generator.APPLIED_SOURCE_BY_NUMBER[number]
        changed_source = source.model_copy(update={field: Decimal(value)})
        projection = aqa_generator.project_applied_mcq(changed_source)
        changed = {
            **raw,
            "prompt": projection.prompt,
            "choices": projection.choices,
            "correct_choice": projection.correct_choice,
            "authoring_context": projection.authoring_context,
        }
        changed_solution = solve_selected_response(changed)
        assert changed_solution is not None
        assert changed_solution["answer"] == expected
        assert projection.choices[projection.correct_choice] == expected
        assert projection.prompt != question.prompt
        assert str(value) in projection.prompt


def test_applied_source_mutation_reaches_rendered_candidate_text_and_key(
    monkeypatch, tmp_path: Path
) -> None:
    source = aqa_generator.APPLIED_SOURCE_BY_NUMBER[1]
    changed = source.model_copy(update={"secondary_after": Decimal("60")})
    monkeypatch.setitem(aqa_generator.APPLIED_SOURCE_BY_NUMBER, 1, changed)

    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=26090101)
    question = paper.sections[0].options[0].questions[0]
    assert "falls from 80 to 60 units" in question.prompt
    assert question.choices[question.correct_choice] == "20 units of product Y"
    assert required(solve_selected_response(question.model_dump(mode="json")))[
        "answer"
    ] == ("20 units of product Y")

    output = tmp_path / "mutated-applied-source.pdf"
    render_question_paper(paper, output)
    with fitz.open(output) as document:
        text = " ".join(page.get_text() for page in document)
    assert "falls from 80 to 60 units" in text
    assert "falls from 80 to 68 units" not in text


@pytest.mark.parametrize(
    "primary,secondary",
    [
        ("Product A", "Product B"),
        ("product X", "product Z"),
        ("product Xylophone", "product Yard"),
        ("", ""),
    ],
)
def test_opportunity_cost_rejects_stem_labels_inconsistent_with_options(
    primary, secondary
):
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=26092844)
    item = paper.sections[0].options[0].questions[0].model_dump(mode="json")
    assert required(solve_selected_response(item))["answer"] == "12 units of product Y"
    item["prompt"] = (
        item["prompt"].replace("product X", primary).replace("product Y", secondary)
    )
    with pytest.raises(ValueError, match="product labels"):
        solve_selected_response(item)


def test_opportunity_cost_accepts_case_and_whitespace_variants_of_public_labels():
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=26092844)
    item = paper.sections[0].options[0].questions[0].model_dump(mode="json")
    item["prompt"] = (
        item["prompt"]
        .replace("product X", "PRODUCT  X")
        .replace("product Y", "Product\nY")
    )
    assert required(solve_selected_response(item))["answer"] == "12 units of product Y"


@pytest.mark.parametrize(
    "primary,secondary,error",
    [
        ("Product A", "Product B", "required source or visual term"),
        ("Product Xylophone", "Product Yard", "product labels"),
    ],
)
def test_ai_parser_rejects_product_rename_before_model_review(
    primary, secondary, error
):
    from types import SimpleNamespace

    from Backend.Core.ai_assessment import GenerationPolicy, _candidate_question, _tasks

    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=26092844)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[0]
    raw = {
        "prompt": (
            f"A production switch increases {primary} output from 20 to 30 units, "
            f"while {secondary} falls from 80 to 68 units. Which option gives the "
            "output forgone for the extra 10 units?"
        )
    }
    with pytest.raises(ValueError, match=error):
        _candidate_question(
            task,
            raw,
            client=SimpleNamespace(provider="test", model="test"),
            policy=GenerationPolicy(),
        )


def test_independent_validation_rejects_product_rename_without_calling_model():
    from Backend.Core.ai_assessment import _independently_validate_candidate, _tasks

    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=26092844)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[0]
    candidate = task.question.model_copy(
        update={
            "prompt": task.question.prompt.replace("product X", "Product A").replace(
                "product Y", "Product B"
            )
        }
    )
    with pytest.raises(ValueError, match="product labels"):
        _independently_validate_candidate(task, candidate, client=OfflineClient())


def test_checkpoint_replay_rejects_product_rename():
    from Backend.Core.ai_assessment import _tasks, _validate_checkpoint_item

    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=26092844)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[0]
    _validate_checkpoint_item(task, task.question)
    candidate = task.question.model_copy(
        update={
            "prompt": task.question.prompt.replace("product X", "Product A").replace(
                "product Y", "Product B"
            )
        }
    )
    with pytest.raises(ValueError, match="product labels"):
        _validate_checkpoint_item(task, candidate)


@pytest.mark.parametrize("entrypoint", ["solver", "parser", "checkpoint"])
@pytest.mark.parametrize(
    "prompt",
    [
        "A factory reallocates resources: product Y increases from 20 to 30 units; product X decreases from 80 to 68 units. Select the quantity sacrificed to expand product Y by 10 units.",
        "A factory reallocates resources: product X increases from 30 to 20 units; product Y decreases from 68 to 80 units. Select the quantity sacrificed to expand product X by 10 units.",
        "A factory reallocates resources: product X increases from 20 to 30 units; product Y decreases from 80 to 68 units. Select the opportunity cost per unit of the extra 10 units of product X.",
        "A factory reallocates resources: product X increases from 20 to 30 units; product Y decreases from 80 to 68 units. Select the opportunity cost of the extra 10 units of product Y.",
        "A factory reallocates resources: product X increases from 20 to 30 units; product Y decreases from 80 to 68 units. What is the opportunity cost of the extra 10 units of product X? Y output actually rises.",
        "A factory reallocates resources: product X increases from 20 to 30 units; product Y decreases from 80 to 68 units. What is the opportunity cost of the extra 10 units of product X when output is reducing?",
        "A factory reallocates resources: product X increases from 20 to 30 units; product Y decreases from 80 to 68 units. What is the opportunity cost of the extra 10 units of product X? Assume there is no sacrifice.",
        "The stated changes are false: product X increases from 20 to 30 units; product Y decreases from 80 to 68 units. What is the opportunity cost of the extra 10 units of product X?",
        "Product X increases from 20 to 30 units; however these changes are false; product Y decreases from 80 to 68 units. What is the opportunity cost of the extra 10 units of product X?",
        "Product X increases from 20 to 30 units; product Y decreases from 80 to 68 units. What is the opportunity cost of the extra 10 units of product X in units of product Y, although no output is forgone?",
    ],
)
def test_opportunity_cost_rejects_changed_public_fact_roles_at_every_boundary(
    prompt, entrypoint
):
    from types import SimpleNamespace

    from Backend.Core.ai_assessment import (
        GenerationPolicy,
        _candidate_question,
        _tasks,
        _validate_checkpoint_item,
    )

    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=26092844)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[0]
    candidate = task.question.model_copy(update={"prompt": prompt})
    with pytest.raises(ValueError, match="opportunity-cost"):
        if entrypoint == "solver":
            solve_selected_response(candidate.model_dump(mode="json"))
        elif entrypoint == "checkpoint":
            _validate_checkpoint_item(task, candidate)
        else:
            _candidate_question(
                task,
                {"prompt": prompt},
                client=SimpleNamespace(provider="fixture", model="fixture"),
                policy=GenerationPolicy(),
            )


@pytest.mark.parametrize("entrypoint", ["solver", "checkpoint", "authoring"])
@pytest.mark.parametrize(
    "prompt",
    [
        "A factory reallocates resources: product X increases from 20 to 30 units; product Y decreases from 80 to 68 units. Select the quantity sacrificed to expand product X by 10 units.",
        "Product Y output declines from 80 units to 68 units. Product X output grows from 20 to 30 units. Calculate the opportunity cost of the additional 10 units of product X, in units of product Y.",
        "Production of PRODUCT  X changes from 20 to 30 units while production of Product\nY moves from 80 to 68 units. What is the opportunity cost?",
        "Product Y falls from 80 to 68 units while product X rises from 20 to 30 units. Identify the opportunity cost of increasing product X.",
        "Product X's output rises from 20 to 30 units; product Y’s production falls from 80 to 68 units. What is the opportunity cost of the extra 10 units of product X?",
        "The output of product X increases from 20 to 30 units whereas the production of product Y declines from 80 to 68 units. Which option gives the opportunity cost in units of product Y?",
    ],
)
def test_opportunity_cost_fact_binding_allows_source_preserving_wording(
    prompt, entrypoint
):
    from Backend.Core.ai_assessment import _tasks, _validate_checkpoint_item

    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=26092844)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[0]
    candidate = task.question.model_copy(update={"prompt": prompt})
    assert (
        required(solve_selected_response(candidate.model_dump(mode="json")))["answer"]
        == "12 units of product Y"
    )
    if entrypoint == "checkpoint":
        _validate_checkpoint_item(task, candidate)
    elif entrypoint == "authoring":
        authored = _candidate_question(
            task,
            {"prompt": prompt},
            client=SimpleNamespace(provider="fixture", model="fixture"),
            policy=GenerationPolicy(),
        )
        _validate_checkpoint_item(task, authored)


def test_opportunity_cost_parser_accepts_source_preserving_reordered_clauses():
    from types import SimpleNamespace

    from Backend.Core.ai_assessment import GenerationPolicy, _candidate_question, _tasks

    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=26092844)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[0]
    candidate = _candidate_question(
        task,
        {
            "prompt": "A factory reallocates resources: product Y decreases from 80 to 68 units; product X increases from 20 to 30 units. Select the quantity sacrificed to expand product X by 10 units."
        },
        client=SimpleNamespace(provider="fixture", model="fixture"),
        policy=GenerationPolicy(),
    )
    assert (
        required(solve_selected_response(candidate.model_dump(mode="json")))["answer"]
        == "12 units of product Y"
    )


def test_opportunity_cost_writer_receives_the_validators_public_stem_grammar():
    from types import SimpleNamespace

    from Backend.Core.ai_assessment import (
        GenerationPolicy,
        _candidate_question,
        _generation_prompt,
        _tasks,
    )

    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=26092844)
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})

    prompt = _generation_prompt(
        [tasks[0]], subject="Economics", seed=26092844, attempt=1, previous_failure=""
    )
    data = json.loads(prompt.split("BLUEPRINT_DATA=", 1)[1])[0]
    shape = data["public_stem_constraints"]
    assert shape["operation"] == "opportunity_cost_change"
    assert set(shape["grammar_patterns"]) == {
        "prefix",
        "fact",
        "preposed_fact",
        "shared_facts",
        "connector",
        "task",
    }
    assert shape["facts"][0]["before_field"] == "primary_before"
    assert shape["facts"][1]["after_field"] == "secondary_after"
    assert shape["facts"][0]["direction"] == "increase"
    assert re.fullmatch(shape["facts"][0]["verb_pattern"], "increases")
    assert not re.fullmatch(shape["facts"][0]["verb_pattern"], "falls")
    assert "12 units of product Y" not in json.dumps(shape)
    assert not {"mark_scheme", "correct_choice", "solution"} & shape.keys()
    assert "public_stem_constraints" in prompt.split("BLUEPRINT_DATA=", 1)[0]
    grammar = shape["grammar_patterns"]
    for prefix in shape["prefix_examples"]:
        assert re.fullmatch(grammar["prefix"], prefix.casefold())
    for connector in shape["connector_examples"]:
        assert re.fullmatch(grammar["connector"], connector)
    for fact in shape["facts"]:
        assert re.fullmatch(grammar["fact"], fact["clause_example"].casefold())
    for request in shape["task_examples"]:
        assert re.fullmatch(grammar["task"], request.casefold())

    # Compose from disclosed public clauses, not a hidden draft or solved key.
    supported = (
        shape["prefix_examples"][1]
        + shape["facts"][1]["clause_example"]
        + shape["connector_examples"][0]
        + shape["facts"][0]["clause_example"]
        + ". "
        + shape["task_examples"][0]
    )
    candidate = _candidate_question(
        tasks[0],
        {"prompt": supported},
        client=SimpleNamespace(provider="fixture", model="fixture"),
        policy=GenerationPolicy(),
    )
    assert (
        required(solve_selected_response(candidate.model_dump(mode="json")))["answer"]
        == "12 units of product Y"
    )

    unrelated = _generation_prompt(
        [tasks[1]], subject="Economics", seed=26092844, attempt=1, previous_failure=""
    )
    unrelated_data = json.loads(unrelated.split("BLUEPRINT_DATA=", 1)[1])[0]
    assert "public_stem_constraints" not in unrelated_data
    assert "public_stem_constraints" not in unrelated.split("BLUEPRINT_DATA=", 1)[0]


@pytest.mark.parametrize("entrypoint", ["public", "solver"])
@pytest.mark.parametrize(
    "change",
    [
        "missing",
        "extra",
        "unit",
        "precision",
        "primary_reverse",
        "secondary_reverse",
        "negative",
        "nonfinite",
        "rows",
    ],
)
def test_opportunity_cost_disclosure_and_solver_reject_invalid_source_contracts(
    change, entrypoint
):
    from Backend.Core.subjects.selected_response import (
        public_selected_response_stem_constraints,
    )

    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=26092844)
    item = paper.sections[0].options[0].questions[0].model_dump(mode="json")
    contract = item["authoring_context"]["selected_response_contract"]
    if change == "missing":
        del contract["inputs"]["secondary_after"]
    elif change == "extra":
        contract["inputs"]["private_answer"] = "must not reach the writer"
    elif change == "unit":
        contract["unit"] = "percent"
    elif change == "precision":
        contract["decimal_places"] = 1
    elif change == "primary_reverse":
        contract["inputs"]["primary_after"] = "10"
    elif change == "secondary_reverse":
        contract["inputs"]["secondary_after"] = "90"
    elif change == "negative":
        contract["inputs"]["primary_before"] = "-1"
    elif change == "nonfinite":
        contract["inputs"]["primary_before"] = "NaN"
    else:
        contract["rows"] = [{"label": "unexpected source row"}]
    with pytest.raises(ValueError):
        if entrypoint == "public":
            public_selected_response_stem_constraints(item["authoring_context"])
        else:
            solve_selected_response(item)


@pytest.mark.parametrize("entrypoint", ["solver", "parser", "checkpoint"])
@pytest.mark.parametrize(
    "variant", ["valid", "reordered", "swapped", "reversed", "tail", "unit"]
)
def test_legacy_shared_verb_opportunity_cost_keeps_bound_roles(entrypoint, variant):
    from dataclasses import replace
    from types import SimpleNamespace

    from Backend.Core.ai_assessment import (
        GenerationPolicy,
        _candidate_question,
        _tasks,
        _validate_checkpoint_item,
    )

    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=26092844)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[0]
    task = replace(
        task,
        question=task.question.model_copy(
            update={
                "prompt": (
                    "A producer raises output of product X from 20 to 30 units, while output of product Y "
                    "falls from 80 to 68 units. What is the opportunity cost?"
                )
            }
        ),
    )
    prompt = (
        "A producer moves output of product X from 20 to 30 units and product Y from 80 to 68 units. "
        "Select the quantity of product Y forgone."
    )
    if variant == "reordered":
        prompt = "A producer changes output of product Y from 80 to 68 units and output of product X from 20 to 30 units. Calculate the opportunity cost."
    elif variant == "swapped":
        prompt = (
            prompt.replace("product X", "product Z", 1)
            .replace("product Y", "product X", 1)
            .replace("product Z", "product Y", 1)
        )
    elif variant == "reversed":
        prompt = prompt.replace("20 to 30", "30 to 20").replace("80 to 68", "68 to 80")
    elif variant == "tail":
        prompt += " Y output actually rises."
    elif variant == "unit":
        prompt = prompt.replace("quantity of product Y", "quantity of product X")
    candidate = task.question.model_copy(update={"prompt": prompt})

    def check():
        if entrypoint == "parser":
            _candidate_question(
                task,
                {"prompt": prompt},
                client=SimpleNamespace(provider="fixture", model="fixture"),
                policy=GenerationPolicy(),
            )
        elif entrypoint == "checkpoint":
            _validate_checkpoint_item(task, candidate)
        else:
            assert (
                required(solve_selected_response(candidate.model_dump(mode="json")))[
                    "answer"
                ]
                == "12 units of product Y"
            )

    if variant in {"valid", "reordered"}:
        check()
    else:
        with pytest.raises(ValueError, match="opportunity-cost"):
            check()


@pytest.mark.parametrize("entrypoint", ["solver", "parser", "checkpoint"])
@pytest.mark.parametrize(
    "variant", ["valid", "reordered", "swapped", "reversed", "tail"]
)
def test_legacy_preposed_verb_opportunity_cost_keeps_bound_roles(entrypoint, variant):
    from dataclasses import replace
    from types import SimpleNamespace

    from Backend.Core.ai_assessment import (
        GenerationPolicy,
        _candidate_question,
        _tasks,
        _validate_checkpoint_item,
    )

    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=26092844)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[0]
    task = replace(
        task,
        question=task.question.model_copy(
            update={
                "prompt": (
                    "Output of product Y declines from 80 units to 68 units. The production of product X "
                    "grows from 20 to 30 units. Calculate the opportunity cost."
                )
            }
        ),
    )
    prompt = (
        "A producer raises output of product X from 20 to 30 units, while output of product Y "
        "falls from 80 to 68 units. What is the opportunity cost?"
    )
    if variant == "reordered":
        prompt = "A producer decreases output of product Y from 80 to 68 units, while output of product X increases from 20 to 30 units. Determine the opportunity cost."
    elif variant == "swapped":
        prompt = (
            prompt.replace("product X", "product Z")
            .replace("product Y", "product X")
            .replace("product Z", "product Y")
        )
    elif variant == "reversed":
        prompt = prompt.replace("20 to 30", "30 to 20").replace("80 to 68", "68 to 80")
    elif variant == "tail":
        prompt += " Y output actually rises."
    candidate = task.question.model_copy(update={"prompt": prompt})

    def check():
        if entrypoint == "parser":
            _candidate_question(
                task,
                {"prompt": prompt},
                client=SimpleNamespace(provider="fixture", model="fixture"),
                policy=GenerationPolicy(),
            )
        elif entrypoint == "checkpoint":
            _validate_checkpoint_item(task, candidate)
        else:
            assert (
                required(solve_selected_response(candidate.model_dump(mode="json")))[
                    "answer"
                ]
                == "12 units of product Y"
            )

    if variant in {"valid", "reordered"}:
        check()
    else:
        with pytest.raises(ValueError, match="opportunity-cost"):
            check()


@pytest.mark.parametrize(
    "change",
    [
        lambda text: text.replace("rises from 20 to 30", "falls from 20 to 30"),
        lambda text: text.replace("20 to 30 units", "20 to 30 hours"),
        lambda text: text.replace("extra 10 units", "extra 20 units"),
        lambda text: text.replace("extra 10 units", "extra 10 percent"),
        lambda text: text.replace("extra 10 units", "extra one unit"),
        lambda text: (
            text.split("What is")[0]
            + "What is the opportunity cost of increasing product X by one unit?"
        ),
        lambda text: text.replace("opportunity cost", "average opportunity cost"),
        lambda text: text + " Product X rises from 20 to 30 units.",
        lambda text: text + " Product Y instead increases.",
        lambda text: text.replace(
            "What is the opportunity cost", "What is not the opportunity cost"
        ),
        lambda text: (
            text.split("What is")[0]
            + "What is the opportunity cost of reducing product X?"
        ),
        lambda text: (
            text.split("What is")[0]
            + "What is the opportunity cost of reducing output?"
        ),
        lambda text: (
            text.split("What is")[0]
            + "What is the opportunity cost? Assume there is no sacrifice."
        ),
    ],
)
def test_opportunity_cost_ambiguous_or_conflicting_facts_fail_closed(change):
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=26092844)
    item = paper.sections[0].options[0].questions[0].model_dump(mode="json")
    item["prompt"] = change(item["prompt"])
    with pytest.raises(ValueError, match="opportunity-cost"):
        solve_selected_response(item)


@pytest.mark.parametrize("seed,key", [(2, "A"), (26080104, "B"), (5, "C"), (1, "D")])
def test_opportunity_cost_choices_hide_the_key_after_shuffling(seed, key):
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=seed)
    question = paper.sections[0].options[0].questions[0]
    assert "ABCD"[question.correct_choice] == key
    answer = question.choices[question.correct_choice]
    source = aqa_generator.APPLIED_SOURCE_BY_NUMBER[1]
    assert isinstance(source, aqa_generator.OpportunityCostSource)
    loss = source.secondary_before - source.secondary_after
    assert answer == f"{loss} units of product Y"
    assert question.mark_scheme == [f"Option {key}: {answer}."]
    solution = required(solve_selected_response(question.model_dump(mode="json")))
    assert solution["answer"] == answer

    printed = set(re.findall(r"\b\d+\b", question.prompt))
    values = {option.split()[0] for option in question.choices}
    assert len(values) == 4
    assert values - printed == {"12", "22"}


def test_opportunity_cost_rejects_combined_change_matching_another_choice():
    source = aqa_generator.APPLIED_SOURCE_BY_NUMBER[1]
    # Losing 35 units of Y and gaining 10 of X would repeat the final 45 units.
    changed = source.model_copy(update={"secondary_after": Decimal(45)})
    with pytest.raises(ValueError, match="duplicate choices"):
        aqa_generator.project_applied_mcq(changed)


@pytest.mark.parametrize("seed", [0, 1, 26092844, 2**31 - 1])
def test_current_opportunity_cost_source_projections_keep_valid_roles(seed):
    question = (
        build_paper(RULES["paper_3"], SYLLABUS, seed=seed)
        .sections[0]
        .options[0]
        .questions[0]
    )
    assert (
        required(solve_selected_response(question.model_dump(mode="json")))["answer"]
        == question.choices[question.correct_choice]
    )
    source = aqa_generator.APPLIED_SOURCE_BY_NUMBER[1]
    for before, after in [(20, 30), (12, 17), (2, 8)]:
        changed = source.model_copy(
            update={"primary_before": Decimal(before), "primary_after": Decimal(after)}
        )
        projection = aqa_generator.project_applied_mcq(changed)
        item = question.model_dump(mode="json")
        item.update(
            prompt=projection.prompt,
            choices=projection.choices,
            authoring_context=projection.authoring_context,
        )
        assert (
            required(solve_selected_response(item))["answer"]
            == projection.choices[projection.correct_choice]
        )


def test_missing_typed_applied_source_prevents_candidate_artifact(monkeypatch) -> None:
    monkeypatch.delitem(aqa_generator.APPLIED_SOURCE_BY_NUMBER, 1)
    with pytest.raises(ValueError, match="missing applied candidate source"):
        build_paper(RULES["paper_3"], SYLLABUS, seed=26090101)


def test_paper_three_mcq_tariffs_and_long_choices_have_clear_geometry(
    tmp_path: Path,
) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=26090108)
    output = tmp_path / "paper-three-layout.pdf"
    render_question_paper(paper, output)

    with fitz.open(output) as document:
        page_six = document[5]
        blocks = page_six.get_text("blocks")
        note = next(block for block in blocks if "Do not write" in block[4])
        first_tariff = next(block for block in blocks if "[1 mark]" in block[4])
        options = paper.sections[0].options
        first_choice = next(
            block
            for block in blocks
            if block[4].startswith("A\n" + options[4].questions[0].choices[0])
        )
        frame = max(
            (d["rect"] for d in page_six.get_drawings()), key=lambda r: r.get_area()
        )
        # The published warning sits in the outer gutter alongside the top rule.
        assert frame.x1 + 2 <= note[0]
        assert frame.y0 < note[3] < frame.y0 + 26
        assert page_six.rect.width - note[2] >= 5 * 72 / 25.4
        assert first_choice[1] - first_tariff[3] >= 18

        words = page_six.get_text("words")
        another = next(word for word in words if word[4] == "another")
        answer_boundary = min(box.x0 for box in _response_boxes(page_six))
        assert answer_boundary - another[2] >= 12 * 72 / 25.4

        page_thirty = document[24]
        blocks = page_thirty.get_text("blocks")
        prompt = next(block for block in blocks if "percentage\nchange" in block[4])
        tariff = next(block for block in blocks if "[1 mark]" in block[4])
        choice = next(
            block
            for block in blocks
            if block[4].startswith("A\n" + options[29].questions[0].choices[0])
        )
        assert choice[1] - max(prompt[3], tariff[3]) >= 18


def _response_boxes(page):
    return [
        d["rect"]
        for d in page.get_drawings()
        if d["rect"].x0 > 480
        and d["rect"].width == pytest.approx(22, abs=0.1)
        and d["rect"].height == pytest.approx(13, abs=0.1)
    ]


def test_paper_three_has_separate_ovals_and_keeps_marks_inside_frame(tmp_path):
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed=42)
    output = tmp_path / "response-boxes.pdf"
    render_question_paper(paper, output)
    with fitz.open(output) as document:
        assert len(document) == 44
        assert "black ink" in document[1].get_text()
        for index, count in enumerate(render_pdf.PAPER3_MCQ_PAGE_COUNTS, start=1):
            page = document[index]
            drawings = page.get_drawings()
            frame = max((d["rect"] for d in drawings), key=lambda r: r.get_area())
            marks = page.search_for("[1 mark]")
            boxes = _response_boxes(page)
            assert len(marks) == count
            assert len(boxes) == 4 * count
            assert all(frame.contains(rect) for rect in marks + boxes)
            assert all(a.y1 + 8 < b.y0 for a, b in pairwise(boxes))
            for box in boxes:
                assert any(
                    box.contains(d["rect"])
                    and d["type"] == "s"
                    and d["items"][0][0] == "c"
                    for d in drawings
                )


def _semantic_mcq_signature(question: GeneratedQuestion) -> tuple[object, ...]:
    contract = question.authoring_context.get("selected_response_contract")
    if contract:
        inputs = contract["inputs"]
        operation = contract["operation"]
        if operation == "economic_shift":
            return (operation, inputs["curve"], inputs["direction"], inputs["scope"])
        return (operation,)
    normalized = re.sub(r"\b(?:19|20)\d{2}\b", "", question.prompt.casefold())
    normalized = re.sub(r"\b\d+(?:\.\d+)?\b", "", normalized)
    return ("prompt", " ".join(normalized.split()))


def test_paper_three_has_no_semantically_repeated_mcq_tasks_across_seeds() -> None:
    for seed in (123, 26090101, 26090102, 26090103):
        paper = build_paper(RULES["paper_3"], SYLLABUS, seed=seed)
        questions = [option.questions[0] for option in paper.sections[0].options]
        signatures = [_semantic_mcq_signature(question) for question in questions]
        assert len(signatures) == len(set(signatures)) == 30


@pytest.mark.parametrize("paper_id", RULES)
def test_fresh_and_validated_rules_give_the_same_written_timings(paper_id):
    fresh = RULES[paper_id].model_copy(deep=True)
    for section in fresh.sections:
        for rules in [section.questions, *section.question_overrides.values()]:
            for question in rules:
                question.expected_minutes = None
                question.intended_demand = None
    original = fresh.model_copy(deep=True)
    validated = fresh.model_copy(deep=True)
    validate_rule(validated, SYLLABUS.topic_ids)

    paper = build_paper(fresh, SYLLABUS, seed=123)
    assert paper == build_paper(validated, SYLLABUS, seed=123)
    assert fresh == original
    for section in paper.sections:
        for option in section.options:
            for question in option.questions:
                if question.kind != "multiple_choice":
                    minutes = round(
                        paper.duration_minutes * question.marks / paper.total_marks, 2
                    )
                    assert (
                        question.authoring_context["completion_time_minutes"]
                        == question.expected_minutes
                        == minutes
                    )


def test_each_paper_is_valid_and_seed_changes_content() -> None:
    for rule in RULES.values():
        first = build_paper(rule, SYLLABUS, seed=123)
        same = build_paper(rule, SYLLABUS, seed=123)
        different = build_paper(rule, SYLLABUS, seed=456)
        validate_generated_paper(first, rule, SYLLABUS.topic_ids)
        assert first.model_dump() == same.model_dump()
        assert first.model_dump() != different.model_dump()


def test_verified_examiner_guidance_is_retained_during_ai_authoring() -> None:
    for rule in RULES.values():
        paper = build_paper(rule, SYLLABUS, seed=123)
        written_questions = [
            question
            for section in paper.sections
            for option in section.options
            for question in option.questions
            if question.kind != "multiple_choice"
        ]

        assert written_questions
        assert all(
            question.authoring_context.get("preserve_mark_scheme") is True
            for question in written_questions
        )
        assert all(
            question.authoring_context.get("max_prompt_words")
            == max(12, len(question.prompt.split()) + 2)
            for question in written_questions
        )
        for question in written_questions:
            if question.marks < 9:
                continue
            substantive = [
                point
                for point in question.mark_scheme
                if not point.startswith(("Level ", "Levels-based"))
                and not point.startswith(("Marker check:", "Do not award"))
            ]
            assert len(substantive) >= 4
            assert question.authoring_context.get("observable_mark_points")


def test_mark_scheme_prints_item_specific_guidance_once_per_question() -> None:
    common = (
        "Marker check: reward a valid alternative route where it demonstrates "
        "the same assessed knowledge or skill."
    )
    specific = (
        "AO3: develop a complete chain from an interest-rate rise through "
        "mortgage costs to household consumption."
    )
    question = GeneratedQuestion(
        rule_id="test",
        number="3",
        marks=4,
        kind="explain",
        command_word="Explain",
        topic_id="monetary-policy",
        prompt="Explain one effect of a rise in interest rates.",
        mark_scheme=["Accurate effect.", common, specific],
        structured_mark_scheme=[
            MarkSchemePoint(text="Accurate effect.", marks=1),
            MarkSchemePoint(text=common, marks=0, credit_type="guidance"),
            MarkSchemePoint(text=specific, marks=0, credit_type="guidance"),
        ],
    )

    assert _visible_scheme_points(question) == ["Accurate effect.", specific]


def test_mark_scheme_prints_authored_comparison_symbols_as_literal_text(
    tmp_path: Path,
) -> None:
    paper = build_paper(RULES["paper_1"], SYLLABUS, seed=123)
    question = paper.sections[0].options[0].questions[3]
    criterion = "Credit the comparison of <baseline> & <forecast> estimates."
    alternative = "Use <forecast> & the downside scenario."
    question.structured_mark_scheme.append(
        MarkSchemePoint(
            text=criterion,
            marks=0,
            credit_type="guidance",
            alternatives=[alternative],
        )
    )
    path = tmp_path / "comparison-text.pdf"
    render_pdf.render_mark_scheme(paper, path)
    with fitz.open(path) as document:
        words = " ".join(" ".join(page.get_text().split()) for page in document)
    assert criterion in words
    assert f"Accept: {alternative}" in words


def test_shared_levels_do_not_hide_an_item_specific_descriptor(tmp_path: Path) -> None:
    from aqaecongen.render_pdf import _scheme_points

    canonical = level_guidance(25)[1]
    specific = "Level 5 (21–25): Weigh credit risk against the stated default rate."
    question = GeneratedQuestion(
        rule_id="test",
        number="4",
        marks=25,
        kind="evaluate",
        command_word="Evaluate",
        topic_id="credit",
        prompt="Evaluate the risks of this policy.",
        mark_scheme=[canonical, specific],
    )
    assert _scheme_points(question, include_level_table=False) == [specific]

    paper = build_paper(RULES["paper_1"], SYLLABUS, seed=123)
    evaluation = paper.sections[0].options[0].questions[3]
    evaluation.structured_mark_scheme.append(
        MarkSchemePoint(text=specific, marks=0, credit_type="level")
    )
    output = tmp_path / "item-level.pdf"
    render_pdf.render_mark_scheme(paper, output)
    with fitz.open(output) as document:
        matching = [
            " ".join(page.get_text().split())
            for page in document
            if "Item-specific level guidance" in page.get_text()
        ]
    assert len(matching) == 1
    assert "Weigh credit risk against the stated default rate." in matching[0]
    with pytest.raises(ValueError, match="conflicts with its published tariff"):
        _scheme_points(
            question.model_copy(
                update={"mark_scheme": ["Level 5 (20–25): Assess the evidence."]}
            ),
            include_level_table=False,
        )


def test_each_package_renders_readable_pdfs(tmp_path: Path) -> None:
    for paper in ("1", "2", "3"):
        output = tmp_path / paper
        paths = generate_package(
            paper=paper,
            syllabus_path=ROOT / "data" / "syllabus.json",
            output_dir=output,
            seed=123,
        )
        expected = (
            {"question_paper", "source_booklet", "mark_scheme"}
            if paper == "3"
            else {"question_paper", "mark_scheme"}
        )
        expected.add("assessment_package")
        assert paths.keys() == expected
        for path in (value for value in paths.values() if value.suffix == ".pdf"):
            reader = PdfReader(path)
            assert len(reader.pages) >= 2
            cover = reader.pages[0].extract_text() or ""
            assert "A-level" in cover
            assert "economics" in cover.casefold()
        assert len(PdfReader(paths["question_paper"]).pages) == (
            44 if paper == "3" else 8
        )
        print_evidence = extract_pdf_evidence(
            paths["question_paper"],
            non_printable_margin_mm=5.0,
        )
        assert all(page["safe_print"] for page in print_evidence["pages"])
        assert len(PdfReader(paths["mark_scheme"]).pages) == (
            11 if paper == "3" else 19
        )
        if paper == "3":
            insert = PdfReader(paths["source_booklet"]).pages
            assert len(insert) == 8
            for page in insert:
                text = page.extract_text()
                assert "MARK SCHEME" not in text
                assert "7136/3" in text and "Insert" in text
            final_page = (
                PdfReader(paths["question_paper"]).pages[-1].extract_text() or ""
            )
            assert "DO NOT WRITE ON THIS PAGE" in final_page
            assert "Independent practice material" in final_page
            blueprint = build_paper(RULES["paper_3"], SYLLABUS, seed=123)
            assert [q.number for q in blueprint.sections[1].options[0].questions] == [
                "31",
                "32",
                "33",
            ]
            mcqs = [option.questions[0] for option in blueprint.sections[0].options]
            assert len({question.prompt for question in mcqs}) == 30
            assert all("Practice scenario" not in question.prompt for question in mcqs)
        else:
            blueprint = build_paper(RULES[f"paper_{paper}"], SYLLABUS, seed=123)
            question_pages = PdfReader(paths["question_paper"]).pages
            context = blueprint.sections[0].options[0]
            text = " ".join((question_pages[1].extract_text() or "").split())
            assert "Total for this context: 40 marks" in text
            assert "Highest recorded index" not in text
            assert "Year " + " ".join(context.chart_labels) in text
            assert (
                "Activity index " + " ".join(f"{v:.1f}" for v in context.chart_values)
                in text
            )
            assert "Extract C" in (question_pages[2].extract_text() or "")
            assert "continued" in (question_pages[2].extract_text() or "").casefold()
            assert "source insert" not in (question_pages[2].extract_text() or "")
            final_page = question_pages[7].extract_text() or ""
            assert "There are no questions printed on this page" in final_page
            assert "Independent practice information" in final_page
            assert "DO NOT WRITE ON THIS PAGE" not in final_page
            scheme_pages = PdfReader(paths["mark_scheme"]).pages
            scheme_text = "\n".join(page.extract_text() or "" for page in scheme_pages)
            printed_marks = [
                int(value)
                for value in re.findall(r"\((\d{1,2})\)\s*$", scheme_text, re.MULTILINE)
            ]
            expected_marks = [
                question.marks
                for section in blueprint.sections
                for option in section.options
                for question in option.questions
            ]
            assert printed_marks == expected_marks
            scheme_page = scheme_pages[4].extract_text() or ""
            assert all(label in scheme_page for label in ("Question", "Answer", "Mark"))
            with fitz.open(paths["mark_scheme"]) as scheme_document:
                body_sizes = [
                    round(float(span["size"]), 1)
                    for block in scheme_document[4].get_text("dict")["blocks"]
                    for line in block.get("lines", [])
                    for span in line.get("spans", [])
                    if len(str(span.get("text", "")).strip()) >= 4
                ]
            assert max(set(body_sizes), key=body_sizes.count) >= 11
            levels_page = scheme_pages[3].extract_text() or ""
            assert "Levels of response" in levels_page
            assert all(mark_range in levels_page for mark_range in ("7–9", "21–25"))
            assert "Highest" not in levels_page
            essay_levels_page = scheme_pages[12].extract_text() or ""
            assert all(
                mark_range in essay_levels_page for mark_range in ("11–15", "21–25")
            )


def test_paper_three_mark_scheme_fits_long_reference_guidance(tmp_path: Path) -> None:
    paths = generate_package(
        paper="3",
        syllabus_path=ROOT / "data" / "syllabus.json",
        output_dir=tmp_path,
        seed=26083024,
    )

    mark_scheme = PdfReader(paths["mark_scheme"])
    scheme_text = "\n".join(page.extract_text() or "" for page in mark_scheme.pages)

    assert len(mark_scheme.pages) == 11
    assert scheme_text.count("Marker check:") <= 1
    assert "A justified recommendation on" in scheme_text
