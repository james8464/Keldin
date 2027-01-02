from __future__ import annotations

import json
from collections import Counter
from itertools import groupby
from pathlib import Path
from types import SimpleNamespace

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
from tests.generator_fixtures import OfflineClient, json_array

ROOT = Path(__file__).resolve().parents[1]
SYLLABUS = load_syllabus(ROOT / "data" / "syllabus.json")


def test_definition_credit_uses_the_named_concept_across_the_syllabus():
    from Backend.Core.subjects.economics_contracts import ocr_definition_term

    expected = {
        ocr_definition_term(point)
        for topic in SYLLABUS.topics
        if topic.id.startswith("micro-")
        for point in topic.points
    }
    seen = set()
    for seed in range(50):
        paper = build_paper(RULES["paper_1"], SYLLABUS, seed)
        question = paper.sections[0].options[0].questions[0]
        term = question.prompt.split("'")[1]
        if term in seen:
            continue
        seen.add(term)
        credit = [point for point in question.structured_mark_scheme if point.marks]
        assert [point.marks for point in credit] == [1, 1]
        assert all(point.assessment_objective == "AO1" for point in credit)
        assert all(point.text in question.mark_scheme for point in credit)
        assert not any(
            "accept a correct point about" in line for line in question.mark_scheme
        )
        if term == "price elasticity of demand":
            assert "quantity demanded" in credit[0].text
            assert "percentage change in price" in credit[1].text
            assert "specialisation" not in " ".join(question.mark_scheme)
        if seen == expected:
            break
    assert seen == expected


def test_micro_definition_authors_two_credits_and_solves_from_the_printed_stem(
    monkeypatch,
):
    from Backend.Core import ai_assessment, independent_solver
    from Backend.Core.assessment_prompts import compact_recall_stem_prompt

    seed = 26094615
    paper = build_paper(RULES["paper_1"], SYLLABUS, seed, live=True)
    task = ai_assessment._tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[
        0
    ]
    prompt = compact_recall_stem_prompt(task, "")
    assert prompt is not None
    meaning = "The demand for and supply of labour influence the wage rate."
    explanation = "The competitive wage rate clears the labour market."
    monkeypatch.setattr(
        ai_assessment, "request_json", lambda *_: {"phrase": "the meaning of"}
    )
    client = SimpleNamespace(provider="ollama", model="test", compact_local_ollama=True)
    authored = ai_assessment._author_recall_item(
        task, client, prompt, seed=seed, attempt=1, subject="OCR A-level Economics"
    )
    candidate = ai_assessment._candidate_question(
        task,
        authored["questions"][0],
        client=client,
        policy=ai_assessment.GenerationPolicy(),
    )
    assert candidate.prompt == "Explain the meaning of wage determination."
    credit = [entry.text for entry in candidate.structured_mark_scheme if entry.marks]
    assert len(credit) == 2
    assert "demand for labour" in credit[0]
    assert "equals the quantity supplied" in credit[1]

    def solve(_client, request):
        assert request.prompt.endswith(candidate.prompt)
        assert all(point not in request.prompt for point in credit)
        return {"meaning": meaning, "explanation": explanation}

    monkeypatch.setattr(independent_solver, "request_json", solve)
    answer = ai_assessment._independently_validate_candidate(
        task, candidate, client=client
    )
    assert answer.mark_points == [meaning, explanation]
    assert answer.evidence_ids == []


@pytest.mark.parametrize(
    ("direction", "shift", "price", "quantity"),
    [("rise", "left", "higher", "lower"), ("fall", "right", "lower", "higher")],
)
def test_micro_diagram_verifies_printed_cost_change_and_credit(
    direction, shift, price, quantity
):
    from Backend.Core import ai_assessment
    from Backend.Core.independent_solver import reconcile_solution
    from Backend.Core.model_review import _verified_source_workload
    from Backend.Core.subjects.economics_contracts import ocr_market_cost_diagram_work

    paper = build_paper(RULES["paper_1"], SYLLABUS, 26094615, live=True)
    task = ai_assessment._tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[
        1
    ]
    extract = task.option.stimulus[0]
    if direction == "rise":
        modified = extract.replace("marginal costs fall", "marginal costs rise")
        assert modified != extract
        task.option.stimulus[0] = modified
    workload = _verified_source_workload(
        ai_assessment._difficulty_candidate(task, task.question)
    )
    assert workload is not None
    assert f"supply to the {shift}" in workload.steps[1]
    assert f"{price} price and a {quantity} quantity" in workload.steps[2]
    if direction == "fall":
        answer = ai_assessment._independently_validate_candidate(
            task, task.question, client=OfflineClient()
        )
        assert workload.steps == answer.steps
        bad_credit = task.question.model_dump()
        bad_credit["structured_mark_scheme"][3]["text"] = (
            "The equilibrium quantity stays the same."
        )
        assert not reconcile_solution(answer, bad_credit).passed
    else:
        with pytest.raises(ValueError, match="printed cost change"):
            ai_assessment._independently_validate_candidate(
                task, task.question, client=OfflineClient()
            )
    with pytest.raises(ValueError, match="fixed demand"):
        ocr_market_cost_diagram_work(
            task.question.prompt,
            [extract.replace("demand remains unchanged", "demand increases")],
        )


def test_micro_index_uses_the_printed_endpoints_of_the_two_mark_item():
    from Backend.Core import ai_assessment
    from Backend.Core.model_review import _verified_source_workload
    from Backend.Core.subjects.economics_contracts import (
        ocr_economics_figure_percentage_work,
    )

    paper = build_paper(RULES["paper_1"], SYLLABUS, 26094615, live=True)
    task = ai_assessment._tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[
        2
    ]
    solution = ai_assessment._independently_validate_candidate(
        task, task.question, client=OfflineClient()
    )
    assert solution.answer_slots == {"percentage_change": "25.8%"}
    workload = _verified_source_workload(
        ai_assessment._difficulty_candidate(task, task.question)
    )
    assert workload is not None and workload.marks == 2
    assert (
        "96.0 for 2021" in workload.steps[0] and "120.8 for 2025" in workload.steps[0]
    )
    assert (
        ocr_economics_figure_percentage_work(
            task.question.authoring_context,
            task.question.prompt.replace("2021", "2022"),
        )
        is None
    )


def test_synoptic_opportunity_cost_follows_the_authored_transfer(monkeypatch):
    from Backend.Core import ai_assessment
    from Backend.Core.model_review import _verified_source_workload

    seed = 26094617
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed, live=True)
    task = ai_assessment._tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[
        0
    ]
    monkeypatch.setattr(
        ai_assessment,
        "request_json",
        lambda *_: {"origin": "road repairs", "destination": "flood protection"},
    )
    client = SimpleNamespace(provider="ollama", model="test", compact_local_ollama=True)
    authored = ai_assessment._author_ocr_resource_transfer(
        task, client, seed=seed, attempt=1
    )
    candidate = ai_assessment._candidate_question(
        task,
        authored["questions"][0],
        client=client,
        policy=ai_assessment.GenerationPolicy(),
    )
    assert candidate.correct_choice == task.question.correct_choice
    assert candidate.mark_scheme == [
        "The road repairs those workers would otherwise have completed"
    ]
    solution = ai_assessment._independently_validate_candidate(
        task, candidate, client=OfflineClient()
    )
    assert solution.answer == candidate.mark_scheme[0]
    from Backend.Core.assessment_prompts import review_prompt

    review = review_prompt([task], [candidate], subject="OCR A-level Economics")
    terms = json.loads(review.split("REVIEW_DATA=")[1])[0]["semantic_task_contract"][
        "required_task_terms"
    ]
    assert {"road", "repairs", "flood", "protection"} <= set(terms)
    assert "clinics" not in terms
    assert "housebuilding" not in terms
    workload = _verified_source_workload(
        ai_assessment._difficulty_candidate(task, candidate)
    )
    assert workload is not None and workload.steps == solution.steps
    changed = candidate.model_copy(
        update={
            "prompt": candidate.prompt.replace(
                "from road repairs to flood protection",
                "from flood protection to road repairs",
            )
        }
    )
    with pytest.raises(ValueError, match="public activities and choices"):
        ai_assessment._independently_validate_candidate(
            task, changed, client=OfflineClient()
        )


@pytest.mark.parametrize(
    ("paper_id", "seed", "index", "expected"),
    [
        ("paper_1", 26094615, 3, "The difference is 2.2 index points."),
        (
            "paper_3",
            26094617,
            1,
            "The council should give bus travel priority over parking",
        ),
        ("paper_3", 26094617, 2, "Demand is price inelastic, so total spending rises"),
        ("paper_3", 26094617, 3, "A normal luxury"),
        ("paper_3", 26094617, 13, "Households putting income into savings"),
        (
            "paper_3",
            26094617,
            17,
            "More eligible people claim unemployment benefits under existing rules",
        ),
    ],
)
def test_source_bound_economics_answers_match_the_verified_workload(
    paper_id, seed, index, expected
):
    from Backend.Core import ai_assessment
    from Backend.Core.model_review import _verified_source_workload

    paper = build_paper(RULES[paper_id], SYLLABUS, seed, live=True)
    task = ai_assessment._tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[
        index
    ]
    answer = ai_assessment._independently_validate_candidate(
        task, task.question, client=OfflineClient()
    )
    assert answer.mark_points[-1] == expected
    workload = _verified_source_workload(
        ai_assessment._difficulty_candidate(task, task.question)
    )
    assert workload is not None and workload.steps == answer.steps


@pytest.mark.parametrize(
    ("relation", "answer"),
    [("above", "Average cost rises"), ("below", "Average cost falls")],
)
def test_marginal_cost_choice_credit_follows_the_authored_premise(
    monkeypatch, relation, answer
):
    from Backend.Core import ai_assessment
    from Backend.Core.model_review import _verified_source_workload

    seed = 26094617
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed, live=True)
    tasks = ai_assessment._tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    task = next(task for task in tasks if task.question.number == "7")
    monkeypatch.setattr(
        ai_assessment, "request_json", lambda *_: {"relation": relation}
    )
    client = SimpleNamespace(provider="ollama", model="test", compact_local_ollama=True)
    result = ai_assessment._author_ocr_marginal_cost(task, client, seed=seed, attempt=1)
    candidate = ai_assessment._candidate_question(
        task,
        result["questions"][0],
        client=client,
        policy=ai_assessment.GenerationPolicy(),
    )
    solution = ai_assessment._independently_validate_candidate(
        task, candidate, client=client
    )
    workload = _verified_source_workload(
        ai_assessment._difficulty_candidate(task, candidate)
    )
    assert solution.answer == answer
    assert workload is not None and workload.steps == solution.steps
    assert len(solution.steps) == 2


@pytest.mark.parametrize("seed", [26094617, 26094619])
def test_conditional_profit_uses_both_printed_contributions(seed):
    from ocregen.market_structure_scenario import market_structure_choice

    from Backend.Core.subjects.economics_contracts import ocr_profit_comparison_work

    choice = market_structure_choice(seed)
    options = [*choice.distractors, choice.correct]
    verified = ocr_profit_comparison_work(choice.prompt, options)
    assert verified is not None
    answer, steps = verified
    assert answer == choice.correct
    assert steps[0].endswith("−£200.")
    assert steps[1].endswith("+£200.")
    assert ocr_profit_comparison_work(choice.prompt, [choice.correct] * 4) is None


def test_monopsony_derives_the_effect_from_the_printed_labour_supply():
    from Backend.Core.subjects.economics_contracts import (
        ocr_monopsony_choice,
        ocr_monopsony_work,
    )

    prompt, options = ocr_monopsony_choice("a hospital")
    verified = ocr_monopsony_work(prompt, list(reversed(options)))
    assert verified is not None
    answer, steps = verified
    assert answer == "Lower wages and fewer staff employed"
    assert "marginal labour cost" in steps[1]
    assert (
        ocr_monopsony_work(prompt.replace("upward-sloping", "horizontal"), options)
        is None
    )


def test_specialisation_and_trade_credit_requires_both_concepts(monkeypatch):
    from Backend.Core import ai_assessment
    from Backend.Core.assessment_prompts import compact_recall_stem_prompt
    from Backend.Core.independent_solver import reconcile_solution

    seed = 26112015
    paper = build_paper(RULES["paper_1"], SYLLABUS, seed, live=True)
    task = ai_assessment._tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[
        0
    ]
    request = compact_recall_stem_prompt(task, "")
    assert request is not None
    monkeypatch.setattr(
        ai_assessment, "request_json", lambda *_: {"phrase": "the meaning of"}
    )
    client = SimpleNamespace(provider="ollama", model="test", compact_local_ollama=True)
    authored = ai_assessment._author_recall_item(
        task, client, request, seed=seed, attempt=1, subject="OCR A-level Economics"
    )
    candidate = ai_assessment._candidate_question(
        task,
        authored["questions"][0],
        client=client,
        policy=ai_assessment.GenerationPolicy(),
    )
    answer = ai_assessment._independently_validate_candidate(
        task, candidate, client=client
    )
    assert candidate.prompt == "Explain the meaning of specialisation and trade."
    assert len(answer.mark_points) == 2
    assert "exchange" in answer.mark_points[1]
    mutated = candidate.model_dump()
    mutated["structured_mark_scheme"][1]["text"] = "Specialisation increases output."
    assert not reconcile_solution(answer, mutated).passed


def test_micro_essays_verify_analysis_and_judgement_from_printed_conditions():
    from Backend.Core import ai_assessment
    from Backend.Core.model_review import _verified_source_workload
    from Backend.Core.subjects.ocr_macro_essays import OCR_MICRO_ESSAY_SCOPE

    paper = build_paper(RULES["paper_1"], SYLLABUS, 26094615, live=True)
    tasks = ai_assessment._tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    essays = [task for task in tasks if task.question.rule_id == "essay"]
    assert len(essays) == 4
    for task in essays:
        answer = ai_assessment._independently_validate_candidate(
            task, task.question, client=OfflineClient()
        )
        workload = _verified_source_workload(
            ai_assessment._difficulty_candidate(task, task.question)
        )
        assert answer.verified_scope == OCR_MICRO_ESSAY_SCOPE
        assert not answer.evidence_ids
        assert workload is not None
        assert workload.marks == 25
        assert workload.steps == answer.steps
        assert len(set(workload.steps)) == 5


def test_mark_scheme_body_scale_matches_reference() -> None:
    assert STYLES["scheme"].fontSize == 11


def test_microeconomics_chart_text_follows_printed_order(tmp_path: Path):
    from Backend.Core.pdf_validation import _reading_order_score

    paper = build_paper(RULES["paper_1"], SYLLABUS, 26094615, live=True)
    output = tmp_path / "question-paper.pdf"
    render_question_paper(paper, output)
    with fitz.open(output) as document:
        page = document[1]
        assert _reading_order_score(page) == 1
        text = page.get_text()
        assert "120.8" in text and "2025" in text


def test_macro_mark_scheme_starts_each_essay_option_on_a_new_page(tmp_path: Path):
    paper = build_paper(RULES["paper_2"], SYLLABUS, 26091816)
    output = tmp_path / "mark-scheme.pdf"
    render_mark_scheme(paper, output)

    with fitz.open(output) as document:
        pages = [" ".join(page.get_text().split()) for page in document]

    for section in paper.sections[1:]:
        for option in section.options:
            (question,) = option.questions
            heading = f"Section {section.id} · Question {question.number}"
            starts = [index for index, page in enumerate(pages) if heading in page]
            assert len(starts) == 1
            opening, continuation = pages[starts[0] : starts[0] + 2]
            assert opening.startswith(f"H460/02 Mark Scheme Practice {heading}")
            assert question.prompt in opening
            assert "Develop a counter-effect" in opening
            assert (
                f"Question {question.number} · Marking guidance continued"
                in continuation
            )
            assert "Credit a supported judgement in either direction" in continuation
            assert (
                "Use the whole response and apply the level descriptors by best fit"
                not in continuation
            )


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


def _response_labels(page):
    # A calculation stem may itself contain the words "your answer".
    return [
        r
        for r in page.search_for("Your answer")
        if page.get_textbox(r).strip() == "Your answer"
    ]


@pytest.mark.parametrize("seed", [42, 123, 26094618])
def test_paper_three_has_one_square_letter_box_beside_each_tariff(tmp_path, seed):
    paper = build_paper(RULES["paper_3"], SYLLABUS, seed)
    output = tmp_path / "paper.pdf"
    render_question_paper(paper, output)
    with fitz.open(output) as pdf:
        for index, count in enumerate([3] + [2] * 12 + [3], start=1):
            page = pdf[index]
            labels = _response_labels(page)
            tariffs = page.search_for("[1]")
            edges = [
                d["rect"]
                for d in page.get_drawings()
                if 28 < d["rect"].width < 29 and d["rect"].height < 1
            ]
            assert len(labels) == len(tariffs) == count
            assert len(edges) == 2 * count
            for label, tariff in zip(labels, tariffs, strict=True):
                top, bottom = sorted(e.y0 for e in edges if abs(e.y0 - label.y0) < 24)
                assert top < label.y0 < tariff.y1 < bottom
                assert bottom - top == pytest.approx(28.35, abs=0.1)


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
    assert "direction" in question.prompt and "index points" in question.prompt
    assert option.chart_labels[1] in question.prompt
    assert option.chart_labels[-2] in question.prompt
    assert option.chart_labels[0] not in question.prompt
    assert option.chart_labels[-1] not in question.prompt
    assert "extract" not in question.prompt.casefold()
    assert len(question.authoring_context["observable_mark_points"]) == question.marks
    assert all(
        str(value) in " ".join(question.mark_scheme)
        for value in (option.chart_values[1], option.chart_values[-2])
    )
    assert "percentage" in question.mark_scheme[2]


@pytest.mark.parametrize(
    ("readings", "movement", "difference"),
    [
        ([102.0, 107.2], "rose", "5.2"),
        ([107.2, 102.0], "fell", "5.2"),
        ([102.0, 102.0], "unchanged", "0.0"),
    ],
)
def test_activity_comparison_uses_the_printed_interior_years(
    readings, movement, difference
):
    from Backend.Core.subjects.economics_contracts import ocr_activity_comparison_work

    paper = build_paper(RULES["paper_1"], SYLLABUS, 26094615)
    item = paper.sections[0].options[0].questions[3]
    figure = item.authoring_context["figure"]
    figure["series"][0]["values"] = [99.0, readings[0], 106.1, readings[1], 121.1]
    points = ocr_activity_comparison_work(item.prompt, figure)
    assert points and movement in points[0]
    assert points[1] == f"The difference is {difference} index points."
    for bad in (
        item.prompt.replace("2022", "2021"),
        item.prompt.replace("2024", "2025"),
        item.prompt.replace("index points", "percent"),
    ):
        assert ocr_activity_comparison_work(bad, figure) is None
    figure["labels"][2] = "2022"
    assert ocr_activity_comparison_work(item.prompt, figure) is None


def test_activity_comparison_rejects_stale_or_percentage_credit():
    from Backend.Core import ai_assessment

    paper = build_paper(RULES["paper_1"], SYLLABUS, 26094615, live=True)
    task = ai_assessment._tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[
        3
    ]
    for changed in ("The difference is 24.8 index points.", "The difference is 2.2%."):
        candidate = task.question.model_copy(deep=True)
        candidate.mark_scheme[1] = changed
        with pytest.raises(ValueError, match="comparison credit"):
            ai_assessment._independently_validate_candidate(
                task, candidate, client=OfflineClient()
            )


@pytest.mark.parametrize("index", [2, 3])
def test_activity_calculation_and_comparison_require_the_printed_figure(index):
    from Backend.Core import ai_assessment

    paper = build_paper(RULES["paper_1"], SYLLABUS, 26094615, live=True)
    task = ai_assessment._tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[
        index
    ]
    candidate = task.question.model_copy(deep=True)
    candidate.authoring_context["figure"]["series"][0]["values"][1] += 1
    with pytest.raises(ValueError, match="Figure 1"):
        ai_assessment._independently_validate_candidate(
            task, candidate, client=OfflineClient()
        )
    task.option.chart_values[1] += 1
    with pytest.raises(ValueError, match="Figure 1"):
        task_source(task)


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


def test_extract_keeps_only_the_authored_breaks() -> None:
    from ocregen.render_pdf import _extract_paragraph

    paragraph = _extract_paragraph("A & B<br/><br/><b>Literal</b>")
    assert paragraph.text == "A &amp; B<br/><br/>&lt;b&gt;Literal&lt;/b&gt;"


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
            with fitz.open(paths["question_paper"]) as pdf:
                words = pdf[3].get_text("words")
                prompts = [w[1] for w in words if w[4].startswith("1(")]
                lines = [w[1] for w in words if w[4].startswith("..........")]
                assert len(prompts) == 3
                for top, bottom in zip(
                    prompts, [*prompts[1:], pdf[3].rect.height], strict=True
                ):
                    assert sum(top < y < bottom for y in lines) >= 3
                if paper == "1":
                    # Leave unruled working space for the supply and demand diagram.
                    assert min(y for y in lines if y > prompts[1]) - prompts[1] > 125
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
        with fitz.open(paths["question_paper"]) as document:
            page = document[2]
            lines = page.get_text(sort=False).splitlines()
            assert lines[0] == "3"
            code = f"H460/0{paper}"
            assert lines[-2:] == ["Turn over", code]
            assert page.search_for("Turn over")[-1].y0 < page.search_for(code)[-1].y0
            if paper in {"1", "2"}:
                leaf = document[17 if paper == "1" else 16]
                folio = str(leaf.number + 1)
                assert leaf.get_text(sort=False).splitlines()[:2] == [
                    folio,
                    "EXTRA ANSWER SPACE",
                ]
                bounds = leaf.search_for(folio)[0]
                assert bounds.y0 == pytest.approx(43.33, abs=0.3)
                assert min(leaf.get_pixmap(clip=bounds, dpi=150).samples) < 70
        with fitz.open(paths["mark_scheme"]) as document:
            for index in (2, -1):
                page = document[index]
                lines = page.get_text(sort=False).splitlines()
                assert lines[:3] == [f"H460/0{paper}", "Mark Scheme", "Practice"]
                assert lines[-1] == str(page.number + 1)
                x0, y0, x1, *_ = page.get_text("words")[-1]
                assert (x0 + x1) / 2 == pytest.approx(page.rect.width / 2, abs=0.3)
                assert y0 == pytest.approx(page.rect.height - 37, abs=1)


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

    with fitz.open(paths["question_paper"]) as rendered:
        assert all(
            len(rendered[page_index].get_drawings()) >= 12
            for page_index in (15, 19, 23)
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
            if "The table shows two price indices" in page.get_text()
        )
        (stem,) = page.search_for("The table shows two price indices")
        assert any(
            word[4] == "5" and word[2] < stem.x0 and abs(word[1] - stem.y0) < 2
            for word in page.get_text("words")
        )
        # OCR puts the tariff on the response line, below the numeric choices.
        label = next(r for r in _response_labels(page) if r.y0 > stem.y1)
        tariff = next(r for r in page.search_for("[1]") if r.y0 > stem.y1)
        assert abs(tariff.y0 - label.y0) < 2
        assert tariff.x0 - label.x1 >= 15 * 72 / 25.4
        assert all(
            r.y0 >= label.y1 or r.y1 <= stem.y0
            for r in page.search_for("[1]")
            if r != tariff
        )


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
    if number == "31":
        assert "from 2019 to 2023" in question.prompt
        assert "signed percentage" in question.prompt
    topic = next(topic for topic in SYLLABUS.topics if topic.id == question.topic_id)
    review_source = task_source(
        AssessmentPromptTask((1, 0, index), question, option, topic, paper.paper_code)
    )

    evidence = {row["id"]: row["text"] for row in json_array(review_source["evidence"])}
    assert set(evidence) == {extract_id, figure_id}
    assert evidence[extract_id] == question.authoring_context["extract_text"]
    assert "chart_values" not in review_source
    assert "chart_labels" not in review_source
    if number == "38":
        assert '"values": [108.0,' in evidence[figure_id]
        assert '"label": "Sailing frequency index"' in evidence[figure_id]
        assert '"values": [94.0,' in evidence[figure_id]
        assert '"values": [88.0,' not in evidence[figure_id]


def test_paper_one_export_reconstructs_verified_extract_and_figure_evidence() -> None:
    from Backend.Core import ai_assessment
    from Backend.Core.model_review import _verified_source_workload

    paper = build_paper(RULES["paper_1"], SYLLABUS, 26094615, live=True)
    tasks = ai_assessment._tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    for task in tasks[1:6]:
        candidate = ai_assessment._difficulty_candidate(task, task.question)
        task.question.authoring_context["difficulty_evidence"] = {
            "public_task_operation_evidence": {"schema_version": 4}
        }
        items = _extract_items(
            paper.model_dump(mode="json"), subject="economics_ocr", paper_number="1"
        )
        item = next(item for item in items if item["prompt"] == task.question.prompt)
        projection = type(candidate).model_validate(
            item["difficulty_candidate_projection"]
        )
        assert (
            projection.review_content["parent_source"]
            == candidate.review_content["parent_source"]
        )
        assert _verified_source_workload(projection) == _verified_source_workload(
            candidate
        )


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

    with fitz.open(paths["mark_scheme"]) as rendered:
        assert any(
            abs(drawing["rect"].width - 726.96) < 1
            for drawing in rendered[10].get_drawings()
        )
        diagram = next(
            page
            for page in rendered.pages()
            if "diagram guidance" in page.get_text()
            and "contestability" in page.get_text()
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
        # The OCR header is text only. Count the thirteen graph lines separately.
        assert "Mark Scheme" in diagram.get_text()
        assert len(diagram.get_drawings()) >= 13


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
    dependency = "Award the second step only after a correct intermediate deduction."
    conditions = MarkSchemePoint(
        text="Apply the working rule.",
        marks=0,
        credit_type="guidance",
        depends_on=[dependency],
    )
    questions[2] = target.model_copy(
        update={
            "mark_scheme": marking_points,
            "structured_mark_scheme": [*target.structured_mark_scheme, conditions],
        }
    )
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
    assert " ".join(text.split()).count(f"Depends on: {dependency}") == 1


def test_credit_table_terminates_when_generated_points_are_exhausted() -> None:
    paper = build_paper(RULES["paper_1"], SYLLABUS, 123)
    question = paper.sections[0].options[0].questions[4]
    question = question.model_copy(
        update={"mark_scheme": ["One concise valid indicative point."]}
    )

    flowables = _scheme_block(question)

    assert flowables


@pytest.mark.parametrize("seed", [42, 123, 26094618])
def test_mcq_data_sources_preserve_exact_inputs_and_scale(tmp_path, seed):
    from Backend.Core.subjects.ocr_economics_choices import ocr_calculation_case

    paper = build_paper(RULES["paper_3"], SYLLABUS, seed)
    output = tmp_path / "sources.pdf"
    render_question_paper(paper, output)
    with fitz.open(output) as pdf:
        for index, page_no in ((5, 3), (10, 6), (15, 8), (20, 11), (25, 13)):
            question = paper.sections[0].options[index - 1].questions[0]
            contract = question.authoring_context["selected_response_contract"]
            data = contract["inputs"]
            case = ocr_calculation_case(contract["operation"], data)
            page = pdf[page_no - 1]
            text = " ".join(page.get_text().split())
            assert case.task in text and case.context not in text
            for value in data.values():
                assert value in text
            assert question.choices[question.correct_choice] == case.choices[0]
            if index in (20, 25):
                bars = [
                    d["rect"]
                    for d in page.get_drawings()
                    if abs(d["rect"].height - 12) < 0.1 and d["fill"]
                ]
                fields = (
                    ("first", "second", "third", "fourth")
                    if index == 20
                    else ("price_increase_percent", "demand_decrease_percent")
                )
                assert len(bars) == len(fields)
                for bar, key in zip(bars, fields, strict=True):
                    assert bar.width / bars[0].width == pytest.approx(
                        float(data[key]) / float(data[fields[0]]), abs=0.0001
                    )
                if index == 25:
                    assert abs(bars[0].x0 - bars[1].x1) < 0.01
                    assert f"-{data['demand_decrease_percent']}%" in text


def test_figure_two_uses_evaluation_readings_instead_of_annual_market_shares():
    from ocregen.render_pdf import _activity_chart
    from reportlab.graphics.shapes import String

    from Backend.Core.subjects.economics_contracts import (
        ocr_economics_activity_readings,
        ocr_economics_activity_work,
    )

    paper = build_paper(RULES["paper_1"], SYLLABUS, 26094615, live=True)
    option = paper.sections[0].options[0]
    question = option.questions[-1]
    extracts = option.stimulus[1:]
    pairs = ocr_economics_activity_readings(question.topic_id, extracts)
    work = ocr_economics_activity_work(question.prompt, extracts)
    assert work is not None
    drawing = _activity_chart(option)
    labels = [node.text for node in drawing.contents if isinstance(node, String)]
    for i, (start, end) in enumerate(pairs, start=2):
        assert f"Extract {i}" in labels
        assert f"{start:.1f}" in labels and f"{end:.1f}" in labels
        assert f"from {start} to {end}" in work[0]
    assert not any("%" in label for label in labels)
    option.stimulus[1] += " " + option.stimulus[1]
    with pytest.raises(ValueError, match="cannot verify Extract 2"):
        _activity_chart(option)
    with pytest.raises(ValueError, match="cannot verify Extract 2"):
        ocr_economics_activity_work(question.prompt, option.stimulus[1:])


@pytest.mark.parametrize("compact", [False, True])
@pytest.mark.parametrize("revenue", [False, True])
def test_firm_quantity_guide_matches_marginal_curves(
    compact: bool, revenue: bool
) -> None:
    from ocregen.render_pdf import _add_firm_objectives_diagram
    from reportlab.graphics.shapes import Drawing, Line

    drawing = Drawing(300, 180)
    _add_firm_objectives_diagram(
        drawing,
        x0=10,
        y0=20,
        width=235 if compact else 250,
        height=63 if compact else 145,
        alternative_objective=revenue,
        compact=compact,
    )
    _, _, ar, mr, mc, quantity, price = [
        shape for shape in drawing.contents if isinstance(shape, Line)
    ]

    def at_quantity(line: Line) -> float:
        return line.y1 + (quantity.x1 - line.x1) * (line.y2 - line.y1) / (
            line.x2 - line.x1
        )

    assert at_quantity(mr) == pytest.approx(20 if revenue else at_quantity(mc))
    assert at_quantity(ar) == pytest.approx(price.y1)


def test_pollution_choice_requires_a_welfare_chain_and_matching_costs():
    from Backend.Core.subjects.economics_contracts import (
        OCR_POLLUTION_TYPES,
        ocr_pollution_output_choice,
        ocr_pollution_output_work,
    )

    for pollution in OCR_POLLUTION_TYPES:
        prompt, choices = ocr_pollution_output_choice(pollution)
        assert pollution in prompt and "why" in prompt
        answer, steps = ocr_pollution_output_work(prompt, choices[::-1])
        assert "too high" in answer and "costs society more" in answer
        assert "reducing output improves welfare" in steps[-1]
        assert ocr_pollution_output_work(prompt, [*choices[1:], choices[1]]) is None


@pytest.mark.parametrize("focus", ["strong", "weak"])
def test_trade_adjustment_review_requires_a_complete_verified_scenario(focus):
    from Backend.Core import ai_assessment, assessment_prompts
    from Backend.Core.subjects.economics_contracts import ocr_trade_adjustment_choice

    paper = build_paper(RULES["paper_3"], SYLLABUS, 26080117, live=True)
    tasks = ai_assessment._tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    task = next(t for t in tasks if t.question.number == "23")
    prompt, choices = ocr_trade_adjustment_choice(focus)
    candidate = task.question.model_copy(update={"prompt": prompt, "choices": choices})
    review = assessment_prompts._review_task_contract
    terms = review(task, candidate)["required_task_terms"]
    assert "depreciates" in terms and "gdp" not in terms
    changed = candidate.model_copy(update={"choices": choices[:-1]})
    assert review(task, changed) == assessment_prompts.semantic_task_contract(task)


@pytest.mark.parametrize(
    "seed, term, points, private_phrase",
    [
        (
            26080115,
            "price elasticity of demand",
            [
                "Quantity demanded responds to a change in the good's price, other things equal.",
                "The percentage change in quantity demanded is divided by the percentage change in price.",
            ],
            "quantity demanded",
        ),
        (
            3,
            "scarcity",
            [
                "Resources are limited relative to people's wants.",
                "Meeting one want can therefore mean giving up another.",
            ],
            "limited relative",
        ),
    ],
)
def test_definition_author_receives_only_the_guidance_for_the_named_term(
    monkeypatch, seed, term, points, private_phrase
):
    from Backend.Core import ai_assessment
    from Backend.Core.assessment_prompts import compact_recall_stem_prompt

    paper = build_paper(RULES["paper_1"], SYLLABUS, seed, live=True)
    task = ai_assessment._tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[
        0
    ]
    prompt = compact_recall_stem_prompt(task, "")
    assert prompt is not None

    def author(_client, request):
        if "phrase" in request.schema["properties"]:
            return {"phrase": "the meaning of"}
        assert term in request.prompt
        assert "meaning of the whole phrase" in request.prompt
        assert private_phrase not in request.prompt
        elasticity = term == "price elasticity of demand"
        assert ("ratio" in request.prompt) is elasticity
        assert ("percentage changes" in request.prompt) is elasticity
        return {"points": points}

    monkeypatch.setattr(ai_assessment, "request_json", author)
    client = SimpleNamespace(provider="ollama", model="test", compact_local_ollama=True)
    authored = ai_assessment._author_recall_item(
        task, client, prompt, seed=seed, attempt=1, subject="OCR A-level Economics"
    )
    scheme = authored["questions"][0]["mark_scheme"]
    assert [(entry["marks"], entry["text"]) for entry in scheme if entry["marks"]] == [
        (1, point) for point in points
    ]
