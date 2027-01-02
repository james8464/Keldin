import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pymupdf
import pytest
from aqabizgen.configs import RULES, load_rule
from aqabizgen.generator import build_paper
from aqabizgen.paper_two_cases import CASE_PRODUCT_MARKETS, verified_explanation_credit
from aqabizgen.render_pdf import render_mark_scheme
from aqabizgen.source_figures import chart_values, source_chart_title, source_table_rows
from aqabizgen.syllabus import load_syllabus

from Backend.Core.ai_assessment import (
    GenerationPolicy,
    _candidate_question,
    _difficulty_candidate,
    _independently_validate_candidate,
    _tasks,
    _validate_checkpoint_item,
    _validate_release_mark_scheme,
)
from Backend.Core.assessment_package import _extract_items
from Backend.Core.assessment_prompts import AssessmentPromptTask, task_source
from Backend.Core.business_scheme_content import (
    BUSINESS_CASE_SOURCE_REVISION,
    BUSINESS_PAPER_THREE_FORECAST,
    BUSINESS_PAPER_THREE_GRID,
    BUSINESS_PAPER_THREE_RESEARCH,
    BUSINESS_PAPER_TWO_BOUND_CASE_REVISIONS,
    BUSINESS_PAPER_TWO_CASE_ANALYSIS,
    BUSINESS_PAPER_TWO_CASE_EVALUATION,
    BUSINESS_PAPER_TWO_GRID,
    verify_business_paper_two_scheme,
)
from Backend.Core.candidate_identity import ensure_difficulty_candidate_projection
from Backend.Core.exam_blueprints import is_level_budget
from Backend.Core.mark_scheme_quality import validate_mark_scheme_item
from Backend.Core.model_review import _verified_source_workload
from Backend.Core.preview_presentation import preview_presentation
from Backend.Core.subjects.business_case_explanations import business_case_work
from tests.generator_fixtures import OfflineClient, json_array

SYLLABUS = load_syllabus(Path(__file__).resolve().parents[1] / "data/syllabus.json")


@pytest.mark.parametrize("seed", [26094607, 26095807])
def test_paper_three_binds_all_six_tasks_to_the_printed_case(seed):
    rule = load_rule("3")
    paper = build_paper(rule, SYLLABUS, seed)
    historical = build_paper(rule, SYLLABUS, seed, legacy_paper_three=True)
    saved = build_paper(rule, SYLLABUS, seed, case_revision=BUSINESS_PAPER_THREE_GRID)
    assert (
        saved.sections[0].options[0].stimulus
        == historical.sections[0].options[0].stimulus
    )
    for question in paper.sections[0].options[0].questions:
        question.authoring_context["difficulty_evidence"] = {
            "public_task_operation_evidence": {"schema_version": 4}
        }
    items = _extract_items(
        paper.model_dump(mode="json"), subject="business_aqa", paper_number="3"
    )
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    assert len(tasks) == 6
    for index, task in enumerate(tasks, start=1):
        question = task.question
        assert question.number == f"{index:02}"
        assert question.source_references == [f"Extract {index}"]
        assert (
            len(question.prompt.split())
            <= question.authoring_context["max_prompt_words"]
        )
        assert question.authoring_context["preserve_prompt"] is True
        assert question.authoring_context["preserve_mark_scheme"] is True
        solution = _independently_validate_candidate(
            task, question, client=OfflineClient()
        )
        assert solution.evidence_ids == question.source_references
        assert (
            _verified_source_workload(_difficulty_candidate(task, question)) is not None
        )
        stored = ensure_difficulty_candidate_projection(
            items[index - 1]["difficulty_candidate_projection"]
        )
        assert _verified_source_workload(stored) == _verified_source_workload(
            _difficulty_candidate(task, question)
        )


def test_synoptic_marketing_tasks_separate_sampling_from_pricing():
    rule = load_rule("3")
    case = build_paper(rule, SYLLABUS, 26080107).sections[0].options[0]
    previous_paper = build_paper(
        rule, SYLLABUS, 26080107, case_revision=BUSINESS_PAPER_THREE_GRID
    )
    saved = previous_paper.sections[0].options[0]

    for current, previous in zip(case.questions, saved.questions, strict=True):
        assert (
            current.authoring_context[BUSINESS_CASE_SOURCE_REVISION]
            == BUSINESS_PAPER_THREE_FORECAST
        )
        assert current.assessment_objectives == previous.assessment_objectives
        assert current.marks == previous.marks
        assert current.topic_id == previous.topic_id
        assert current.command_word == previous.command_word
        if current.number not in {"01", "04"}:
            assert current.prompt == previous.prompt

    research, pricing = case.questions[0], case.questions[3]
    assert research.topic_id == pricing.topic_id == "business-3"
    assert "survey respondents" in research.prompt
    assert "advertising effectiveness" in research.prompt
    assert "first orders" in " ".join(research.mark_scheme)
    assert "lower prices" not in case.stimulus[0]
    assert "cheaper online offer" in pricing.prompt
    assert "contribution" in " ".join(pricing.mark_scheme)
    assert "entry of lower-priced rivals" in saved.questions[0].prompt
    assert "digital service" in saved.questions[3].prompt
    assert chart_values(saved, 2) != chart_values(saved, 1)
    first, second = source_table_rows(saved, 1), source_table_rows(saved, 2)
    assert first[2] == ["Employee engagement", "55%", "58%", "60%"]
    assert second[3] == ["Capacity utilisation", "70%", "74%", "72%"]


@pytest.mark.parametrize(
    ("number", "scope", "missing_fact"),
    [
        (1, "research", "at least three orders"),
        (4, "online-pricing", "the available evidence comes from one quarter"),
    ],
)
def test_synoptic_routes_require_the_printed_evidence(number, scope, missing_fact):
    case = build_paper(load_rule("3"), SYLLABUS, 26080107).sections[0].options[0]
    question = case.questions[number - 1]
    evidence = {f"Extract {number}": case.stimulus[number - 1]}
    route = business_case_work(question.prompt, evidence, question.marks)
    assert route is not None and route[0] == f"aqa-business-synoptic-{scope}-v1"
    assert len(set(route[2])) == 4
    evidence[route[1]] = evidence[route[1]].replace(missing_fact, "")
    assert business_case_work(question.prompt, evidence, question.marks) is None


def test_each_product_market_has_six_distinct_consistent_sources():
    companies = set()
    for seed in (26080107, 0, 1, 2, 9, 10, 11, 20):
        case = build_paper(load_rule("3"), SYLLABUS, seed).sections[0].options[0]
        companies.add(case.title)
        market = CASE_PRODUCT_MARKETS[case.title]
        assert market in case.stimulus[0] and market in case.stimulus[3]
        assert "Both prices include delivery" in case.stimulus[3]
        assert "January 2026" in case.stimulus[1]
        labels = set()
        series = set()
        for extract in range(1, 7):
            rows = source_table_rows(case, extract)
            values = chart_values(case, extract)
            assert rows[0][1:] == case.chart_labels[-3:]
            assert rows[1][1:] == [f"{value:.1f}" for value in values[-3:]]
            assert source_chart_title(case, extract) == f"{rows[1][0]} (2020 = 100)"
            labels.update(row[0] for row in rows[1:])
            series.add(tuple(values))
        assert len(labels) == 18
        assert len(series) == 6
    assert companies == set(CASE_PRODUCT_MARKETS)


@pytest.mark.parametrize("invented_band", [False, True])
def test_live_business_paper_three_prints_registered_bands(
    tmp_path: Path, invented_band: bool
) -> None:
    paper = build_paper(load_rule("3"), SYLLABUS, 129, legacy_paper_three=True)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[0]
    assert (task.question.number, task.question.marks) == ("01", 12)
    credit = (
        "Market research estimates how consumers would respond to a change in price.",
        "Extract 1 says that Beacon Foods used a small sample to forecast demand.",
        "A small sample may overrepresent shoppers who prioritise reliability, "
        "so Beacon Foods could underestimate how many shoppers will switch to cheaper rivals.",
    )
    required_guidance = " ".join(
        row
        for field in (
            "valid_alternatives",
            "partial_credit_boundaries",
            "follow_through_rules",
        )
        for row in task.question.authoring_context[field]
    )
    raw_points = [
        {"text": statement, "marks": 1, "credit_type": "point"} for statement in credit
    ]
    raw_points.append(
        {"text": required_guidance, "marks": 0, "credit_type": "guidance"}
    )
    if invented_band:
        raw_points.append(
            {
                "text": "Level 1 (1–12): Award all marks without evidence.",
                "marks": 0,
                "credit_type": "level",
            }
        )
    candidate = _candidate_question(
        task,
        {
            "prompt": "Analyse how the limitations of Beacon Foods's market research could affect its response to lower-priced rivals. Use the case evidence.",
            "mark_scheme": raw_points,
        },
        client=SimpleNamespace(provider="fixture", model="test"),
        policy=GenerationPolicy(),
    )
    expected_bands = [
        row for row in task.question.mark_scheme if row.startswith("Level ")
    ]
    assert len(expected_bands) == 4
    levels = [
        row for row in candidate.structured_mark_scheme if row.credit_type == "level"
    ]
    assert [
        (row.assessment_objective, row.marks) for row in levels if is_level_budget(row)
    ] == list(task.question.assessment_objectives.items())
    assert [row.text for row in levels if not is_level_budget(row)] == expected_bands
    assert all(row.marks == 0 for row in levels if not is_level_budget(row))
    _validate_checkpoint_item(task, candidate)
    missing_band = candidate.model_copy(
        update={"mark_scheme": candidate.mark_scheme[:-1]}
    )
    with pytest.raises(ValueError, match="incorrect marking bands"):
        _validate_checkpoint_item(task, missing_band)
    tampered_credit = candidate.model_copy(
        update={
            "structured_mark_scheme": [
                row.model_copy(update={"text": "Level 0: Credit unrelated knowledge."})
                if row.text == expected_bands[-1]
                else row
                for row in candidate.structured_mark_scheme
            ]
        }
    )
    with pytest.raises(ValueError, match="incorrect marking bands"):
        _validate_checkpoint_item(task, tampered_credit)
    section, option, question = task.key
    paper.sections[section].options[option].questions[question] = candidate
    output = tmp_path / "paper-three-scheme.pdf"
    render_mark_scheme(paper, output)
    with pymupdf.open(output) as document:
        pdf = " ".join(" ".join(page.get_text().split()) for page in document)
    assert all(row in pdf for row in [*expected_bands, *credit])
    assert "Accurate knowledge of Marketing management." not in pdf


@pytest.mark.parametrize("seed", [26094606, 26095406])
def test_case_tasks_keep_the_printed_extract_and_support_blind_solution(seed):
    paper = build_paper(load_rule("2"), SYLLABUS, seed)
    historical = build_paper(
        load_rule("2"), SYLLABUS, seed, case_revision=BUSINESS_PAPER_TWO_CASE_EVALUATION
    )
    previous = build_paper(
        load_rule("2"), SYLLABUS, seed, case_revision=BUSINESS_PAPER_TWO_GRID
    )
    assert [
        option.stimulus for section in previous.sections for option in section.options
    ] == [
        option.stimulus for section in historical.sections for option in section.options
    ]
    first, second, third = [section.options[0].stimulus for section in paper.sections]
    assert "transport costs may remain volatile" in first[1]
    assert all(
        "transport costs may remain volatile" not in case[1] for case in (second, third)
    )
    assert "new regional markets" in second[2]
    assert "shared investment decisions" in second[2]
    assert "new regional markets" not in third[2]
    assert "shared investment decisions" not in third[2]
    assert "process orders twice daily instead of weekly" in third[2]
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    evaluated = []
    for task in tasks:
        question = task.question
        if question.kind == "calculation":
            continue
        evaluated.append(question.number)
        assert (
            len(question.prompt.split())
            <= question.authoring_context["max_prompt_words"]
        )
        solution = _independently_validate_candidate(
            task, question, client=OfflineClient()
        )
        assert solution.evidence_ids == question.source_references
        workload = _verified_source_workload(_difficulty_candidate(task, question))
        assert workload is not None
        assert workload.scope == solution.verified_scope
        assert workload.steps == solution.steps
        if question.number not in {"01.2", "02.2"}:
            continue
        changed = task.option.model_copy(
            update={
                "stimulus": [
                    text.replace("Harbour Analytics", "Another Business")
                    if question.number == "01.2"
                    else text.replace(
                        "reduce management control", "increase management control"
                    )
                    for text in task.option.stimulus
                ]
            }
        )
        forged = AssessmentPromptTask(
            task.key, question, changed, task.topic, task.paper_code
        )
        with pytest.raises(ValueError, match="printed extract"):
            _independently_validate_candidate(forged, question, client=OfflineClient())
    assert len(evaluated) == 9


def test_live_business_short_analysis_prints_authored_credit(tmp_path: Path) -> None:
    paper = build_paper(
        load_rule("2"), SYLLABUS, 129, case_revision=BUSINESS_PAPER_TWO_CASE_EVALUATION
    )
    topics = {topic.id: topic for topic in SYLLABUS.topics}
    task = next(
        task for task in _tasks(paper, topics) if task.question.number == "01.2"
    )
    prompt = (
        "Explain how a mission focused on reliable deliveries could help Beacon Foods "
        "respond to lower-priced competitors. Use the case evidence."
    )
    client = SimpleNamespace(provider="fixture", model="test")
    policy = GenerationPolicy()
    with pytest.raises(ValueError, match="requires structured marking points"):
        _candidate_question(
            task,
            {"prompt": prompt, "mark_scheme": []},
            client=client,
            policy=policy,
        )
    points = [
        ("AO1", "A mission states the business's overall purpose."),
        (
            "AO1",
            "A clear purpose guides the choice of strategy when rivals compete on price.",
        ),
        (
            "AO2",
            "Beacon Foods could prioritise reliable deliveries because late orders were the most common reason surveyed customers gave for switching.",
        ),
        (
            "AO2",
            "Consistently meeting agreed dates could help Beacon Foods retain those customers without matching its new rivals' lower prices.",
        ),
    ]
    context = task.question.authoring_context
    guidance = [
        {"text": text, "marks": 0, "credit_type": "guidance"}
        for field in (
            "valid_alternatives",
            "partial_credit_boundaries",
            "follow_through_rules",
        )
        for text in context.get(field, [])
    ]
    candidate = _candidate_question(
        task,
        {
            "prompt": prompt,
            "mark_scheme": [
                *(
                    {
                        "text": text,
                        "marks": 1,
                        "assessment_objective": ao,
                        "credit_type": "point",
                    }
                    for ao, text in points
                ),
                *guidance,
            ],
        },
        client=client,
        policy=policy,
    )
    assert candidate.assessment_objectives == {"AO1": 2, "AO2": 2}
    assert [
        point.text for point in candidate.structured_mark_scheme if point.marks
    ] == [text for _, text in points]
    section, option, question = task.key
    paper.sections[section].options[option].questions[question] = candidate
    output = tmp_path / "mark-scheme.pdf"
    render_mark_scheme(paper, output)
    with pymupdf.open(output) as document:
        text = " ".join(" ".join(page.get_text().split()) for page in document)
    assert all(point in text for _, point in points)
    assert "Accurate knowledge of Strategic position." not in text


@pytest.mark.parametrize("seed", [123, 129])
@pytest.mark.parametrize(
    (
        "section",
        "number",
        "extract",
        "decision",
        "fact",
        "benefit",
        "risk",
        "condition",
    ),
    [
        (
            0,
            "01.4",
            2,
            "30-day trade credit",
            "14 days",
            "larger orders",
            "cash shortfall",
            "cash buffer",
        ),
        (
            1,
            "02.4",
            1,
            "introductory discount",
            "six weeks",
            "reduce the risk of a first purchase",
            "lower contribution",
            "repeat purchases",
        ),
        (
            2,
            "03.3",
            3,
            "second supplier",
            "two recent interruptions",
            "keep orders or bookings running",
            "volume discount",
            "spare capacity",
        ),
    ],
)
def test_paper_two_evaluation_tests_a_printed_decision_with_balanced_credit(
    seed: int,
    section: int,
    number: str,
    extract: int,
    decision: str,
    fact: str,
    benefit: str,
    risk: str,
    condition: str,
) -> None:
    paper = build_paper(load_rule("2"), SYLLABUS, seed)
    option = paper.sections[section].options[0]
    question = next(row for row in option.questions if row.number == number)
    reference = f"Extract {extract}"
    printed = option.stimulus[extract - 1]

    assert question.marks == 16
    assert question.assessment_objectives == {"AO1": 2, "AO2": 3, "AO3": 4, "AO4": 7}
    assert decision in question.prompt and "action on" not in question.prompt
    assert option.title in question.prompt and reference in question.prompt
    assert question.source_references == [reference]
    assert decision in printed and fact in printed
    assert any(
        row.startswith("AO3:") and benefit in row for row in question.mark_scheme
    )
    assert any(
        row.startswith("AO3, counterargument:") and risk in row
        for row in question.mark_scheme
    )
    assert any(
        row.startswith("AO4, judgement:") and condition in row
        for row in question.mark_scheme
    )
    assert question.authoring_context["preserve_prompt"] is True
    items = _extract_items(
        paper.model_dump(mode="json"), subject="business_aqa", paper_number="2"
    )
    export = next(item for item in items if item["id"].startswith(f"{number}@"))
    assert export["evidence_ids"] == [reference]
    validate_mark_scheme_item(export)


def test_second_supplier_judgement_values_only_the_disruption_avoided() -> None:
    paper = build_paper(load_rule("2"), SYLLABUS, 129)
    question = paper.sections[2].options[0].questions[2]
    judgement = next(
        row for row in question.mark_scheme if row.startswith("AO4, judgement:")
    )
    assert "losses the second supplier can avoid" in judgement
    assert "lost volume discount" in judgement


@pytest.mark.parametrize("seed", [123, 140])
@pytest.mark.parametrize(
    ("section", "index", "source", "decision", "outcome"),
    [
        (0, 2, 1, "service guarantee", "customer retention"),
        (1, 2, 2, "automatic quality checks", "operating costs"),
        (2, 0, 3, "distribution partnership", "rate of revenue growth"),
        (2, 1, 2, "training programme", "ability to meet delivery deadlines"),
    ],
)
def test_paper_two_analysis_uses_the_same_named_evidence_in_print_review_and_credit(
    seed: int, section: int, index: int, source: int, decision: str, outcome: str
) -> None:
    paper = build_paper(RULES["paper_2"], SYLLABUS, seed)
    option = paper.sections[section].options[0]
    question = option.questions[index]
    reference = f"Extract {source}"
    printed = option.stimulus[source - 1]

    assert question.marks == 9
    assert question.assessment_objectives == {"AO1": 2, "AO2": 3, "AO3": 4}
    assert question.source_references == [reference]
    assert all(term in question.prompt for term in (reference, decision, outcome))
    assert decision in printed
    assert question.authoring_context["preserve_prompt"] is True
    assert question.authoring_context["preserve_mark_scheme"] is True
    assert any(
        reference in credit and decision in credit for credit in question.mark_scheme
    )
    assert any(
        outcome in credit for credit in question.mark_scheme if credit.startswith("AO3")
    )

    reviewer_source = task_source(
        AssessmentPromptTask(
            (section, 0, index), question, option, None, paper.paper_code
        )
    )
    assert {row["id"]: row["text"] for row in json_array(reviewer_source["evidence"])}[
        reference
    ] == printed
    items = _extract_items(
        paper.model_dump(mode="json"), subject="business_aqa", paper_number="2"
    )
    export = next(
        item for item in items if item["id"].startswith(f"{question.number}@")
    )
    assert export["evidence_ids"] == [reference]
    assert any(printed in passage for passage in export["context"])
    validate_mark_scheme_item(export)


def test_paper_two_operations_case_names_the_redesign_not_an_unrelated_topic() -> None:
    paper = build_paper(RULES["paper_2"], SYLLABUS, 123)
    extract = paper.sections[1].options[0].stimulus[1]

    assert "expects the redesign to improve consistency and reduce waste" in extract
    assert "business ownership and external environment would improve" not in extract


def test_paper_two_growth_case_gives_facts_not_the_answer() -> None:
    paper = build_paper(RULES["paper_2"], SYLLABUS, 129)
    option = paper.sections[2].options[0]
    question = option.questions[0]
    printed = option.stimulus[2]

    assert "Organic expansion would be funded from retained profit." in printed
    assert "Organic growth would be slower" not in printed
    assert "rate of revenue growth" in question.prompt


def test_paper_two_prompt_does_not_misform_a_plural_business_name() -> None:
    paper = build_paper(RULES["paper_2"], SYLLABUS, 129)
    option = paper.sections[0].options[0]
    assert option.title == "Beacon Foods"
    assert "customer retention at Beacon Foods" in option.questions[2].prompt


def test_service_cases_can_reason_from_order_approval_without_physical_delivery() -> (
    None
):
    paper = build_paper(RULES["paper_2"], SYLLABUS, 140)
    software = paper.sections[1].options[0]
    tourism = paper.sections[2].options[0]
    assert software.title == "Harbour Analytics"
    assert tourism.title == "Fjord Outdoor"
    assert "correct the record and contact the customer again" in software.stimulus[1]
    assert "transport spending" not in " ".join(software.questions[2].mark_scheme)
    assert "orders or bookings must be approved" in tourism.stimulus[1]
    assert "before dispatch" not in " ".join(tourism.questions[1].mark_scheme)


def test_marked_legacy_case_reproduces_its_original_source_and_still_verifies(
    tmp_path: Path,
) -> None:
    paper = build_paper(RULES["paper_2"], SYLLABUS, 129, legacy_paper_two=True)
    raw = paper.model_dump(mode="json")
    projection = [
        (
            {key: value for key, value in option.items() if key != "questions"},
            [
                (question["number"], question["topic_id"])
                for question in option["questions"]
            ],
        )
        for section in raw["sections"]
        for option in section["options"]
    ]
    # From a retained, pre-case seed 129 package, not the current generator.
    digest = hashlib.sha256(
        json.dumps(projection, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()
    assert digest == "948535a9431f5dff50bed631088fec57c126b71685d568ae0bf1d9a24ba00ccc"
    package = tmp_path / "historical.json"
    package.write_text(
        json.dumps(
            {
                "subject": "business_aqa",
                "paper": "2",
                "preview": True,
                "blueprint": raw,
                "items": _extract_items(raw, subject="business_aqa", paper_number="2"),
            }
        )
    )
    scheme = tmp_path / "historical.pdf"
    with preview_presentation(True):
        render_mark_scheme(paper, scheme)
    result = verify_business_paper_two_scheme(scheme, package, 20)
    assert result is not None and result["complete_printed_credit"]


def test_fresh_unhydrated_case_rule_replays_its_own_assessment(tmp_path: Path) -> None:
    paper = build_paper(load_rule("2"), SYLLABUS, 129)
    raw = paper.model_dump(mode="json")
    package = tmp_path / "assessment.json"
    package.write_text(
        json.dumps(
            {
                "subject": "business_aqa",
                "paper": "2",
                "preview": True,
                "blueprint": raw,
                "items": _extract_items(raw, subject="business_aqa", paper_number="2"),
            }
        )
    )
    scheme = tmp_path / "mark-scheme.pdf"
    with preview_presentation(True):
        render_mark_scheme(paper, scheme)
    result = verify_business_paper_two_scheme(scheme, package, 20)
    assert result is not None and result["complete_printed_credit"]
    question = paper.sections[0].options[0].questions[2]
    assert (
        question.authoring_context["completion_time_minutes"]
        == question.expected_minutes
    )


def test_prior_case_revision_replays_original_excerpts_and_guidance(
    tmp_path: Path,
) -> None:
    paper = build_paper(
        load_rule("2"), SYLLABUS, 129, case_revision=BUSINESS_PAPER_TWO_CASE_ANALYSIS
    )
    raw = paper.model_dump(mode="json")
    projection = [
        (
            option["stimulus"],
            [
                (q["number"], q["topic_id"], q["prompt"], q["mark_scheme"])
                for q in option["questions"]
            ],
        )
        for section in raw["sections"]
        for option in section["options"]
    ]
    # From the retained v2 seed 129 package, independent of today's builder.
    digest = hashlib.sha256(
        json.dumps(projection, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()
    assert digest == "eaeb586abfd0f166e66e9ae03def005cf047ec8a59547270ce3dfcb90d4b65d3"
    package = tmp_path / "v2-assessment.json"
    package.write_text(
        json.dumps(
            {
                "subject": "business_aqa",
                "paper": "2",
                "preview": True,
                "blueprint": raw,
                "items": _extract_items(raw, subject="business_aqa", paper_number="2"),
            }
        )
    )
    scheme = tmp_path / "v2-mark-scheme.pdf"
    with preview_presentation(True):
        render_mark_scheme(paper, scheme)
    result = verify_business_paper_two_scheme(scheme, package, 20)
    assert result is not None
    assert result["complete_printed_credit"] and result["actual_page_count"] == 17


def test_saved_case_evaluation_prints_and_exports_inline_sixteen_mark_bands(
    tmp_path: Path,
) -> None:
    paper = build_paper(
        load_rule("2"), SYLLABUS, 129, case_revision="business-paper2-case-marking-v6"
    )
    scheme = tmp_path / "scheme.pdf"
    render_mark_scheme(paper, scheme)
    with pymupdf.open(scheme) as document:
        text = " ".join(page.get_text() for page in document)
    for band in (
        "Level 4 (13–16)",
        "Level 3 (9–12)",
        "Level 2 (5–8)",
        "Level 1 (1–4)",
    ):
        assert text.count(band) == 3
    items = _extract_items(
        paper.model_dump(mode="json"), subject="business_aqa", paper_number="2"
    )
    evaluated = [item for item in items if item["marks"] == 16]
    assert len(evaluated) == 3
    assert all(
        item["assessment_contract"]["level_policy_id"]
        == "aqa-business-16-mark-evaluation"
        for item in evaluated
    )


@pytest.mark.parametrize(
    ("revision", "cut", "hold"),
    [
        (
            BUSINESS_PAPER_THREE_GRID,
            "retained sales outweigh lost margin",
            "buyers value repairability",
        ),
        (
            BUSINESS_PAPER_THREE_RESEARCH,
            "contribution from retained sales outweighs the margin lost on other orders",
            "buyers value less packaging",
        ),
    ],
)
def test_pricing_case_credits_both_reasoned_judgements(revision, cut, hold):
    paper = build_paper(load_rule("3"), SYLLABUS, 26080107, case_revision=revision)
    question = next(
        q for q in paper.sections[0].options[0].questions if q.number == "04"
    )
    judgement = next(
        row for row in question.mark_scheme if row.startswith("AO4, judgement:")
    )
    assert "for or against cutting prices" in judgement
    assert cut in judgement
    assert hold in judgement


def test_synoptic_investor_returns_and_capacity_use_explicit_timeframes():
    rule = load_rule("3")
    case = build_paper(rule, SYLLABUS, 26080107).sections[0].options[0]
    investors, forecast = case.stimulus[4:6]
    returns, capacity = (" ".join(q.mark_scheme) for q in case.questions[4:6])
    assert (
        "Investors want a return within 2 years through higher dividends" in investors
    )
    assert "managing director favours projects with a short payback" in investors
    assert "dividend" in returns and "initial outlay" in returns
    assert "over the next 2 years" in forecast
    assert "sales volume in the final year 13% above this year's level" in forecast
    assert "downside case puts it 10% below that level" in forecast
    assert "Credit either conclusion" in capacity
    assert "level descriptors to the whole response" in capacity
    assert "Award full credit" not in capacity

    previous = (
        build_paper(rule, SYLLABUS, 26080107, case_revision=BUSINESS_PAPER_THREE_GRID)
        .sections[0]
        .options[0]
    )
    assert "higher dividends" not in previous.stimulus[4]
    assert "sales rise by 13%" in previous.stimulus[5]
    assert "Award full credit for either conclusion" in " ".join(
        previous.questions[5].mark_scheme
    )


def test_saved_research_paper_replays_its_original_sources_figures_and_credit():
    rule = load_rule("3")
    saved = build_paper(
        rule, SYLLABUS, 26080107, case_revision=BUSINESS_PAPER_THREE_RESEARCH
    )
    original = saved.sections[0].options[0]
    current = build_paper(rule, SYLLABUS, 26080107).sections[0].options[0]
    assert original.stimulus[:4] == current.stimulus[:4]
    for index, question in enumerate(original.questions, 1):
        revision = question.authoring_context[BUSINESS_CASE_SOURCE_REVISION]
        assert revision == "business-paper3-research-v6"
        assert source_table_rows(original, index) == source_table_rows(current, index)
        assert chart_values(original, index) == chart_values(current, index)
        assert source_chart_title(original, index) == source_chart_title(current, index)
        if index <= 4:
            assert question.mark_scheme == current.questions[index - 1].mark_scheme

    investors, forecast = original.stimulus[4:]
    returns, capacity = (" ".join(q.mark_scheme) for q in original.questions[4:])
    assert "the time needed to recover the investment" in investors
    assert "higher dividends" not in investors
    assert "sales rise by 13%" in forecast
    assert "the time needed to install new equipment" in forecast
    assert "Stakeholder objectives can conflict" in returns
    assert "Award full credit for either conclusion" in capacity


def test_investor_deadline_drives_the_stakeholder_counterargument():
    paper = build_paper(load_rule("3"), SYLLABUS, 26080107)
    question = next(
        q for q in paper.sections[0].options[0].questions if q.number == "05"
    )
    counter = next(
        row for row in question.mark_scheme if row.startswith("AO3, counterargument:")
    )
    assert "investor deadline" in counter and "savings arrive later" in counter
    assert "customer problems" in counter
    assert "meet that deadline" in counter and "local opposition" in counter
    assert question.assessment_objectives == {"AO1": 4, "AO2": 3, "AO3": 5, "AO4": 8}
    assert any("either supported judgement" in line for line in question.mark_scheme)


@pytest.mark.parametrize("seed", [123, 26080106, 26094607, 26095807])
def test_paper_two_application_credit_requires_inference_from_the_extract(
    seed: int,
) -> None:
    from aqabizgen.paper_two_cases import CASE_ANALYSES, CASE_EVALUATIONS

    paper = build_paper(RULES["paper_2"], SYLLABUS, seed)
    questions = {
        q.number: q for section in paper.sections for q in section.options[0].questions
    }
    for number, case in {**CASE_ANALYSES, **CASE_EVALUATIONS}.items():
        row = next(
            line for line in questions[number].mark_scheme if line.startswith("AO2 (")
        )
        assert case.facts not in row
        assert case.decision in row
    assert "customers most at risk" in " ".join(questions["01.3"].mark_scheme)
    question = questions["01.2"]
    application = [
        line.text
        for line in question.structured_mark_scheme
        if line.assessment_objective == "AO2"
    ]
    assert len(application) == 2
    expected = (
        "pressure on colleagues"
        if question.topic_id == "business-6"
        else "freight surcharge"
    )
    assert expected in " ".join(application)
    _validate_release_mark_scheme(question)
    assert "Extract 2" in " ".join(application)


@pytest.mark.parametrize("revision", BUSINESS_PAPER_TWO_BOUND_CASE_REVISIONS)
@pytest.mark.parametrize("seed", [26080106, 26080119])
def test_explanation_review_uses_the_issued_case_and_marking_revision(seed, revision):
    paper = build_paper(RULES["paper_2"], SYLLABUS, seed, case_revision=revision)
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    explanations = [task for task in tasks if task.question.number in {"01.2", "02.2"}]
    assert len(explanations) == 2
    for task in explanations:
        item = task.question
        solution = _independently_validate_candidate(task, item, client=OfflineClient())
        assert verified_explanation_credit(
            item, solution.verified_scope, task.option.title, revision=revision
        ) == [point.text for point in item.structured_mark_scheme]
        assert (
            verified_explanation_credit(
                item, "unknown", task.option.title, revision=revision
            )
            is None
        )
        assert (
            verified_explanation_credit(
                item, solution.verified_scope, task.option.title, revision="unknown"
            )
            is None
        )
