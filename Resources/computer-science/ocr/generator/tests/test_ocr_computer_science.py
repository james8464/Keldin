from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pymupdf as fitz
import pytest
from ocrcsgen.cli import generate_package
from ocrcsgen.configs import PAPER_1_MARKS, PAPER_2_MARKS, RULES
from ocrcsgen.generator import build_paper
from ocrcsgen.render_pdf import (
    MARK_SCHEME_PAGE_PLANS,
    STYLES,
    render_mark_scheme,
    render_question_paper,
)
from ocrcsgen.syllabus import load_syllabus
from pypdf import PdfReader

from Backend.Core.ai_assessment import (
    GenerationPolicy,
    _candidate_question,
    _generate_item_transaction,
    _tasks,
)
from Backend.Core.exam_blueprints import (
    MarkSchemePoint,
    validate_generated_paper,
    validate_rule,
)
from Backend.Core.model_review import ReviewResult
from Backend.Core.pdf_text import extract_pdf_text
from tests.generator_fixtures import OfflineClient, json_array

ROOT = Path(__file__).resolve().parents[1]
SYLLABUS = load_syllabus(ROOT / "data" / "syllabus.json")


def test_question_paper_keeps_markup_in_source_text_literal(tmp_path: Path) -> None:
    paper = build_paper(RULES["paper_1"], SYLLABUS, 123)
    option = paper.sections[0].options[0]
    option.stimulus[0] = "A program outputs <i>label</i> & <b>name</b>."
    option.chart_title = "Array <b>values</b>"
    path = tmp_path / "source.pdf"
    render_question_paper(paper, path)
    text = " ".join(extract_pdf_text(path).split())
    assert option.stimulus[0] in text
    assert option.chart_title in text


def test_processor_limitation_credits_a_reason_not_a_definition() -> None:
    paper = build_paper(RULES["paper_1"], SYLLABUS, 123)
    question = next(
        item
        for section in paper.sections
        for option in section.options
        for item in option.questions
        if item.number == "1(b)"
    )
    assert question.assessment_objectives == {"AO1": 1}
    assert "speeding up arithmetic" in question.prompt
    credited = [point for point in question.structured_mark_scheme if point.marks]
    assert len(credited) == 1
    assert "wait for an instruction to arrive from memory" in credited[0].text
    assert any("Do not accept merely naming" in row for row in question.mark_scheme)


def test_ocr_memory_read_credit_distinguishes_the_buses():
    from Backend.Core import ai_assessment
    from Backend.Core.independent_solver import reconcile_solution

    paper = build_paper(RULES["paper_1"], SYLLABUS, 26094613, mode="live")
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[0]
    answer = ai_assessment._independently_validate_candidate(
        task, task.question, client=OfflineClient()
    )
    assert answer.verified_scope == "ocr-cs-memory-read-buses-v1"
    assert len(answer.mark_points) == 4
    assert len(answer.steps) == 3
    changed = task.question.model_dump()
    changed["structured_mark_scheme"][1]["text"] = "The address bus returns the value."
    assert not reconcile_solution(answer, changed).passed


def test_ocr_processor_trace_uses_the_printed_array_and_code():
    from Backend.Core import ai_assessment
    from Backend.Core.model_review import _verified_source_workload

    paper = build_paper(RULES["paper_1"], SYLLABUS, 26094613, mode="live")
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[3]
    answer = ai_assessment._independently_validate_candidate(
        task, task.question, client=OfflineClient()
    )
    candidate = ai_assessment._difficulty_candidate(task, task.question)
    workload = _verified_source_workload(candidate)
    assert workload is not None
    assert workload.steps == answer.steps
    assert answer.answer_slots["output"] == "64"
    candidate.identity_content["parent_source"]["chart_values"][0] = 40
    with pytest.raises(ValueError, match="differs from the printed source"):
        _verified_source_workload(candidate)


def test_ocr_processor_design_checks_the_marking_without_rewriting():
    from Backend.Core import ai_assessment

    paper = build_paper(RULES["paper_1"], SYLLABUS, 26094613, mode="live")
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[4]
    assert task.question.authoring_context["preserve_prompt"]
    assert task.question.authoring_context["preserve_mark_scheme"]
    answer = ai_assessment._independently_validate_candidate(
        task, task.question, client=OfflineClient()
    )
    assert answer.verified_scope == "ocr-cs-processor-input-storage-design-v1"
    assert len(answer.mark_points) == 4
    assert "the control bus requests a write" in answer.answer
    assert "register-transfer trace" in task.question.prompt
    assert "Require the transfer directions" in answer.mark_points[2]
    assert "CPU MAR → main memory (address bus)" in answer.answer
    assert "CPU MDR → main memory (data bus)" in answer.answer
    assert "ACC ← ACC + 1" in answer.answer
    assert "memory-mapped" in task.question.prompt
    assert "READ on control bus" in answer.answer
    assert "WRITE on control bus" in answer.answer
    assert [step.split(".")[0] for step in answer.answer.split("MAR ← ")[1:]] == [
        "240",
        "42",
        "241",
    ]


@pytest.mark.parametrize("aspect", ["coordination", "overhead"])
def test_ocr_parallel_processing_recall_aligns_model_focus_and_credit(
    monkeypatch, aspect
):
    from Backend.Core import ai_assessment
    from Backend.Core.assessment_prompts import compact_recall_stem_prompt
    from Backend.Core.independent_solver import reconcile_solution

    seed = 26094613
    paper = build_paper(RULES["paper_1"], SYLLABUS, seed, mode="live")
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[6]
    assert "how work is distributed" in task.question.prompt
    assert "constraint on the speed gained" in task.question.prompt
    assert "service" not in " ".join([task.question.prompt, *task.question.mark_scheme])
    stem_request = compact_recall_stem_prompt(task, "")
    assert stem_request is not None
    monkeypatch.setattr(
        ai_assessment, "request_json", lambda _client, _request: {"aspect": aspect}
    )
    client = SimpleNamespace(provider="ollama", model="fixture")
    response = ai_assessment._author_recall_item(
        task,
        client,
        stem_request,
        seed=seed,
        attempt=1,
        subject="OCR A-level Computer Science",
    )
    candidate = _candidate_question(
        task, response["questions"][0], client=client, policy=GenerationPolicy()
    )
    assert candidate.prompt.startswith("State 2 facts about parallel processing")
    answer = ai_assessment._independently_validate_candidate(
        task, candidate, client=OfflineClient()
    )
    assert len(answer.mark_points) == 2
    assert reconcile_solution(answer, candidate.model_dump()).passed
    corrupt = candidate.model_dump()
    corrupt["structured_mark_scheme"][1]["text"] = answer.mark_points[0]
    assert not reconcile_solution(answer, corrupt).passed


def test_mark_scheme_typography_matches_reference_scale() -> None:
    assert STYLES["scheme_header"].fontSize == 11
    assert STYLES["scheme_small"].fontSize == 11
    assert STYLES["scheme_small"].leading == 13


@pytest.mark.parametrize(
    ("task_index", "points", "incorrect_last_point"),
    [
        (7, 3, "Durability reduces retrieval time."),
        (9, 4, "The operand is written back to the program counter."),
        (10, 3, "Extra cores remove every sequential dependence."),
        (12, 4, "The data bus transmits information only towards memory."),
        (
            13,
            5,
            "Minimum time: (7 × 6 + 2 × 4) / 3 = 16.67 ms.",
        ),
        (15, 5, "The printer service stores and changes the appointment calendar."),
    ],
)
def test_ocr_processor_analysis_checks_the_required_operations(
    task_index, points, incorrect_last_point
):
    from Backend.Core import ai_assessment
    from Backend.Core.independent_solver import reconcile_solution
    from Backend.Core.model_review import _verified_source_workload

    paper = build_paper(RULES["paper_1"], SYLLABUS, 26094613, mode="live")
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[task_index]
    answer = ai_assessment._independently_validate_candidate(
        task, task.question, client=OfflineClient()
    )
    workload = _verified_source_workload(
        ai_assessment._difficulty_candidate(task, task.question)
    )
    assert workload is not None
    assert workload.steps == answer.steps
    assert len(workload.steps) == points
    candidate = task.question.model_dump()
    assert reconcile_solution(answer, candidate).passed
    candidate["structured_mark_scheme"][points - 1]["text"] = incorrect_last_point
    assert not reconcile_solution(answer, candidate).passed


def test_live_tables_match_the_printed_prompts_and_independent_answers(tmp_path):
    from Backend.Core import ai_assessment
    from Backend.Core.subjects.ocr_analysis_tasks import OCR_TABLE_ROWS

    paper = build_paper(RULES["paper_1"], SYLLABUS, 26080113, mode="live")
    path = tmp_path / "questions.pdf"
    render_question_paper(paper, path)
    text = " ".join(extract_pdf_text(path).split())
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    for index in (13, 15):
        task = tasks[index]
        labels = OCR_TABLE_ROWS[task.question.prompt]
        assert "Feature Response " + " ".join(labels) in text
        answer = ai_assessment._independently_validate_candidate(
            task, task.question, client=OfflineClient()
        )
        points = [p for p in task.question.structured_mark_scheme if p.marks]
        for label, point in zip(labels, points, strict=True):
            assert label.lower() in task.question.prompt.lower()
            assert point.marks == 1 and point.text.startswith(label + ":")
            assert point.text in answer.answer


def test_bus_width_explanation_connects_each_change_to_its_cause():
    from Backend.Core import ai_assessment

    paper = build_paper(RULES["paper_1"], SYLLABUS, 26080113, mode="live")
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    task = next(item for item in tasks if item.question.number == "2(e)")
    assert "adding one line" in task.question.prompt
    solution = ai_assessment._independently_validate_candidate(
        task, task.question, client=OfflineClient()
    )
    assert "512 addresses instead of 256" in solution.answer
    assert "one more bit" in solution.steps[1]
    assert "both operations" in solution.steps[2]
    assert "data source changes" in solution.steps[3]


@pytest.mark.parametrize("choice", ["A", "B", "unclear"])
def test_controller_review_requires_waiting_even_when_a_core_is_idle(
    monkeypatch, choice
):
    from Backend.Core import model_review
    from Backend.Core.subjects.ocr_analysis_tasks import (
        OCR_PROCESSOR_TABLE_PROMPT,
        OCR_PROCESSOR_TABLE_SCOPE,
    )

    def respond(_client, request):
        assert OCR_PROCESSOR_TABLE_PROMPT in request.prompt
        assert "one independent task is still running" in request.prompt
        assert "All independent tasks must have finished" in request.prompt
        return {"choice": choice}

    monkeypatch.setattr(model_review, "request_json", respond)
    result = model_review.review_ocr_fixed_analysis(
        OfflineClient(),
        stem=OCR_PROCESSOR_TABLE_PROMPT,
        scope=OCR_PROCESSOR_TABLE_SCOPE,
    )
    assert result.approved == (choice == "B")


def test_ocr_processor_table_requires_application_to_the_controller():
    from Backend.Core import ai_assessment
    from Backend.Core.model_review import (
        _public_task_operation_evidence,
        _verified_source_workload,
    )

    paper = build_paper(RULES["paper_1"], SYLLABUS, 26094613, mode="live")
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[13]
    candidate = ai_assessment._difficulty_candidate(task, task.question)
    workload = _verified_source_workload(candidate)
    assert workload is not None
    evidence = _public_task_operation_evidence(candidate, workload=workload)
    assert evidence.verified_operations == ["transform", "apply"]
    assert task.question.assessment_objectives == {"AO1": 4, "AO2": 1}
    assert (
        len(task.question.prompt.split())
        <= task.question.authoring_context["max_prompt_words"]
    )
    assert "Once all finish" in task.question.prompt
    solution = ai_assessment._independently_validate_candidate(
        task, task.question, client=OfflineClient()
    )
    # Simulate each job on the first available core, then run the serial phase.
    free_at = [0] * 3
    for _ in range(7):
        core = free_at.index(min(free_at))
        free_at[core] += 6
    assert sorted(free_at) == [12, 12, 18]
    assert f"3 × 6 + 2 × 4 = {max(free_at) + 2 * 4} ms" in solution.answer
    assert "3 batches" in solution.answer


@pytest.mark.parametrize(
    ("number", "printed_input", "different_input", "steps"),
    [
        ("4(c)", "depth of 8 bits", "depth of 4 bits", 2),
        ("4(d)", "for 3 seconds", "for 2 seconds", 2),
        ("4(e)", "01001100", "01001101", 3),
        ("4(f)", "using a 5-bit", "using a 6-bit", 2),
        ("5(b)", "B = 1", "B = 0", 1),
    ],
)
def test_ocr_representation_calculation_checks_printed_inputs(
    number, printed_input, different_input, steps
):
    from Backend.Core import ai_assessment
    from Backend.Core.model_review import (
        _public_task_operation_evidence,
        _verified_source_workload,
    )

    paper = build_paper(RULES["paper_1"], SYLLABUS, 26094613, mode="live")
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    task = next(task for task in tasks if task.question.number == number)
    answer = ai_assessment._independently_validate_candidate(
        task, task.question, client=OfflineClient()
    )
    candidate = ai_assessment._difficulty_candidate(task, task.question)
    workload = _verified_source_workload(candidate)
    assert workload is not None and workload.steps == answer.steps
    assert len(workload.steps) == steps
    assert _public_task_operation_evidence(
        candidate, workload=workload
    ).verified_operations == ["transform", "apply"]
    assert printed_input in task.question.prompt
    changed = task.question.model_copy(
        update={"prompt": task.question.prompt.replace(printed_input, different_input)}
    )
    with pytest.raises(ValueError, match="differ from the printed task"):
        _verified_source_workload(ai_assessment._difficulty_candidate(task, changed))


def test_live_ocr_paper_one_trace_tests_a_distinct_signed_update():
    from Backend.Core import ai_assessment
    from Backend.Core.model_review import _verified_source_workload
    from Backend.Core.subjects.computer_science_contracts import SumTrace

    paper = build_paper(RULES["paper_1"], SYLLABUS, 26094613, mode="live")
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    original = next(task for task in tasks if task.question.number == "1(d)")
    changed = next(task for task in tasks if task.question.number == "8(b)")
    assert original.question.prompt != changed.question.prompt
    assert "else" not in original.option.stimulus[1]
    assert "total = total - values[index]" in changed.option.stimulus[1]
    trace = SumTrace.model_validate(
        changed.question.authoring_context["cs_input_contract"]
    )
    answer = ai_assessment._independently_validate_candidate(
        changed, changed.question, client=OfflineClient()
    )
    workload = _verified_source_workload(
        ai_assessment._difficulty_candidate(changed, changed.question)
    )
    assert trace.totals() == [-30, 18, -8, 33, -6, -35]
    assert workload is not None and workload.steps == answer.steps


@pytest.mark.parametrize("paper_id", ["paper_1", "paper_2"])
@pytest.mark.parametrize("mode", ["live", "preview"])
def test_ocr_discussions_have_complete_markable_bands(paper_id, mode, tmp_path):
    from Backend.Core.ai_assessment import _validate_mark_points

    paper = build_paper(RULES[paper_id], SYLLABUS, 26080114, mode=mode)
    path = tmp_path / "scheme.pdf"
    render_mark_scheme(paper, path)
    text = " ".join(extract_pdf_text(path).split())
    for section in paper.sections:
        for question in section.options[0].questions:
            if question.kind != "extended_response":
                continue
            _validate_mark_points(question, question.structured_mark_scheme)
            for index, ao in enumerate(("AO1", "AO2", "AO3")):
                assert ao in question.mark_scheme[index]
            top, middle, low, zero = question.mark_scheme[3:7]
            assert "Require" in top and "caps the response here" in middle
            assert "Level 1" in low and "Level 0" in zero
            if mode == "live" and paper_id == "paper_2" and question.number == "2(a)":
                assert "problem decomposition" in top and "fitness for purpose" in top
                assert "pre-deployment" in top and "alternative" in top
                assert "Separate intake, validation and publication" in text
                assert "staff using collection totals" in text
                assert "A missing Level 3 requirement caps" in text


def test_live_ocr_contact_records_require_the_printed_outage_and_access_case():
    from Backend.Core.subjects.ocr_case_discussion import (
        OCR_CONTACT_RECORDS_CASE,
        OCR_CONTACT_RECORDS_SCOPE,
        worked_discussion_case,
    )

    paper = build_paper(RULES["paper_1"], SYLLABUS, 26094613, mode="live")
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    task = next(task for task in tasks if task.question.number == "7(a)")
    assert task.option.stimulus[0] == OCR_CONTACT_RECORDS_CASE
    worked = worked_discussion_case(task.question.prompt, task.option.stimulus[0])
    assert worked is not None and worked[0] == OCR_CONTACT_RECORDS_SCOPE
    assert (
        worked_discussion_case(
            task.question.prompt, OCR_CONTACT_RECORDS_CASE.replace("shared", "separate")
        )
        is None
    )


def test_ocr_normal_forms_check_partial_and_transitive_dependencies():
    from Backend.Core import ai_assessment
    from Backend.Core.independent_solver import reconcile_solution
    from Backend.Core.model_review import _verified_source_workload

    paper = build_paper(RULES["paper_1"], SYLLABUS, 26094613, mode="live")
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    task = next(task for task in tasks if task.question.number == "6(b)")
    answer = ai_assessment._independently_validate_candidate(
        task, task.question, client=OfflineClient()
    )
    workload = _verified_source_workload(
        ai_assessment._difficulty_candidate(task, task.question)
    )
    assert workload is not None and workload.steps == answer.steps
    assert len(workload.steps) == 4
    candidate = task.question.model_dump()
    candidate["structured_mark_scheme"][1]["text"] = (
        "Second normal form permits partial dependencies on a composite key."
    )
    assert not reconcile_solution(answer, candidate).passed


@pytest.mark.parametrize(
    ("number", "required_step", "credit_index", "incorrect_credit"),
    [
        ("6(d)", "counts[url] + 1", 4, "Keep the count for a repeated visit at one."),
        ("9(a)", "calculatedDigest = record.suppliedDigest", 3, "Store every record."),
    ],
)
def test_ocr_fixed_programming_checks_the_required_branch(
    number, required_step, credit_index, incorrect_credit
):
    from Backend.Core import ai_assessment
    from Backend.Core.independent_solver import reconcile_solution
    from Backend.Core.model_review import _verified_source_workload

    paper = build_paper(RULES["paper_1"], SYLLABUS, 26094613, mode="live")
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    task = next(task for task in tasks if task.question.number == number)
    answer = ai_assessment._independently_validate_candidate(
        task, task.question, client=OfflineClient()
    )
    workload = _verified_source_workload(
        ai_assessment._difficulty_candidate(task, task.question)
    )
    assert workload is not None and workload.steps == answer.steps
    assert required_step in answer.answer
    candidate = task.question.model_dump()
    candidate["structured_mark_scheme"][credit_index]["text"] = incorrect_credit
    assert not reconcile_solution(answer, candidate).passed


def test_ocr_warning_circuit_implements_both_printed_conditions():
    from Backend.Core import ai_assessment
    from Backend.Core.independent_solver import reconcile_solution
    from Backend.Core.model_review import _verified_source_workload

    paper = build_paper(RULES["paper_1"], SYLLABUS, 26094613, mode="live")
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    task = next(task for task in tasks if task.question.number == "5(a)")
    solution = ai_assessment._independently_validate_candidate(
        task, task.question, client=OfflineClient()
    )
    workload = _verified_source_workload(
        ai_assessment._difficulty_candidate(task, task.question)
    )
    assert workload is not None and workload.steps == solution.steps
    assert solution.steps[-1].endswith("01011101")
    candidate = task.question.model_dump()
    candidate["structured_mark_scheme"][1]["text"] = "A NOR gate combines A and NOT B."
    assert not reconcile_solution(solution, candidate).passed


def test_ocr_hex_workload_uses_the_printed_denary_input():
    from Backend.Core import ai_assessment
    from Backend.Core.model_review import (
        _public_task_operation_evidence,
        _verified_source_workload,
    )

    paper = build_paper(RULES["paper_1"], SYLLABUS, 26094613, mode="live")
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    task = next(task for task in tasks if task.question.number == "4(a)")
    answer = ai_assessment._independently_validate_candidate(
        task, task.question, client=OfflineClient()
    )
    candidate = ai_assessment._difficulty_candidate(task, task.question)
    workload = _verified_source_workload(candidate)
    assert workload is not None
    assert workload.steps == answer.steps
    assert _public_task_operation_evidence(
        candidate, workload=workload
    ).verified_operations == ["transform", "apply"]
    changed = task.question.model_copy(
        update={"prompt": task.question.prompt.replace("105", "106")}
    )
    assert changed.prompt != task.question.prompt
    with pytest.raises(ValueError, match="input differs"):
        _verified_source_workload(ai_assessment._difficulty_candidate(task, changed))


@pytest.mark.parametrize("seed", [26094614, 26099714])
def test_ocr_long_mark_scheme_rows_preserve_pdf_reading_order(
    tmp_path: Path, seed: int
) -> None:
    from Backend.Core.pdf_validation import _reading_order_score
    from Backend.Core.subjects.ocr_case_discussion import (
        discussion_instruction,
        discussion_subject,
    )

    paper = build_paper(RULES["paper_2"], SYLLABUS, seed, mode="live")
    question = paper.sections[8].options[0].questions[8]
    task = discussion_subject(question.prompt)
    assert task is not None
    question.prompt = discussion_instruction(*task, "missing")
    path = tmp_path / "scheme.pdf"
    render_mark_scheme(paper, path)
    with fitz.open(path) as document:
        assert all(_reading_order_score(page) >= 0.95 for page in document)


def test_mark_scheme_prints_editorial_credit_conditions(tmp_path: Path) -> None:
    paper = build_paper(RULES["paper_1"], SYLLABUS, 123)
    question = paper.sections[0].options[0].questions[0]
    question.structured_mark_scheme.append(
        MarkSchemePoint(
            text="Check the requested representation.",
            marks=0,
            credit_type="guidance",
            alternatives=["Equivalent labelled notation"],
            allow=["Credit a correctly named register"],
            do_not_accept=["An unrelated storage device"],
            ignore=["Incidental whitespace"],
            depends_on=["The earlier method mark"],
        )
    )
    path = tmp_path / "conditions.pdf"
    render_mark_scheme(paper, path)
    text = " ".join(extract_pdf_text(path).split())
    for line in (
        "Accept: Equivalent labelled notation",
        "Allow: Credit a correctly named register",
        "Do not accept: An unrelated storage device",
        "Ignore: Incidental whitespace",
        "Depends on: The earlier method mark",
    ):
        assert text.count(line) == 1


def test_long_mark_scheme_conditions_keep_credit_on_landscape_continuations(
    tmp_path: Path,
) -> None:
    from Backend.Core.assessment_package import write_assessment_package
    from Backend.Core.layout_conformance import conform_generated_documents
    from Backend.Core.layout_master import LayoutConformanceError
    from Backend.Core.preview_presentation import preview_presentation

    paper = build_paper(RULES["paper_1"], SYLLABUS, 123)
    question = paper.sections[0].options[0].questions[0]
    conditions = [
        f"Credit test case {n:03} when the register, source and destination are correctly labelled."
        for n in range(60)
    ]
    question.structured_mark_scheme.append(
        MarkSchemePoint(
            text="Apply the listed conditions.",
            marks=0,
            credit_type="guidance",
            allow=conditions,
        )
    )
    scheme = tmp_path / "scheme.pdf"
    package = write_assessment_package(
        paper,
        tmp_path / "assessment.json",
        subject="computer_science_ocr",
        paper_number="1",
        preview=True,
        provider=None,
        model=None,
    )
    with preview_presentation(True):
        render_mark_scheme(paper, scheme)
    report = conform_generated_documents(
        "computer_science_ocr",
        "1",
        {"mark_scheme": scheme, "assessment_package": package},
    )["mark_scheme"]
    assert report["actual_page_count"] > report["reference_page_count"]
    with fitz.open(scheme) as document:
        assert all(page.rect.width > page.rect.height for page in list(document)[2:-1])
        assert document[-1].rect.height > document[-1].rect.width
    text = " ".join(extract_pdf_text(scheme).split())
    assert all(text.count(f"Allow: {value}") == 1 for value in conditions)

    altered = tmp_path / "altered.pdf"
    with fitz.open(scheme) as document:
        for page in document:
            hits = page.search_for("Credit test case 059")
            if hits:
                page.add_redact_annot(hits[0], fill=(1, 1, 1))
                page.apply_redactions()
                break
        else:
            pytest.fail("Expected continuation to contain the final credit condition")
        document.save(altered)
    with pytest.raises(
        LayoutConformanceError, match="differs from its assessed blueprint"
    ):
        conform_generated_documents(
            "computer_science_ocr",
            "1",
            {"mark_scheme": altered, "assessment_package": package},
        )


def test_mark_scheme_prints_one_best_fit_allocation_per_levels_item(tmp_path):
    paper = build_paper(RULES["paper_1"], SYLLABUS, 123)
    output = tmp_path / "levels.pdf"
    render_mark_scheme(paper, output)
    text = " ".join(extract_pdf_text(output).split())
    question_count = sum(
        question.scheme_mode == "levels"
        for section in paper.sections
        for option in section.options
        for question in option.questions
    )
    assert question_count
    assert text.count("Best-fit allocation:") == question_count
    assert "allocation within the levels grid" not in text


# Generic examiner rules belong in front matter, not every table row.
def test_mark_scheme_prints_shared_credit_rules_once(tmp_path: Path) -> None:
    paper = build_paper(RULES["paper_1"], SYLLABUS, 42)
    output = tmp_path / "mark-scheme.pdf"

    render_mark_scheme(paper, output)

    text = " ".join(extract_pdf_text(output).split())
    assert (
        text.count(
            "Accept equivalent answers; apply stated follow-through without duplicate credit."
        )
        == 1
    )
    assert (
        text.count(
            "Do not award the same developed point twice. Where an early numerical error is "
            "carried through consistently, award the later method marks."
        )
        == 1
    )
    assert (
        text.count(
            "Credit a technically correct equivalent method. Apply follow-through where "
            "the stated working remains coherent."
        )
        == 1
    )
    assert (
        text.count(
            "Marker check: reward a valid alternative route where it demonstrates the "
            "same assessed knowledge or skill."
        )
        == 1
    )
    assert (
        text.count(
            "Accept a technically equivalent answer applied to the wildlife monitoring network."
        )
        == 1
    )


# Consolidation must not erase per-question AO or marker instructions.
def test_mark_scheme_retains_question_assessment_guidance(tmp_path: Path) -> None:
    paper = build_paper(RULES["paper_1"], SYLLABUS, 42)
    output = tmp_path / "mark-scheme.pdf"

    render_mark_scheme(paper, output)

    text = " ".join(extract_pdf_text(output).split())
    expected = Counter(
        point.text.partition(":")[0]
        for section in paper.sections
        for option in section.options
        for question in option.questions
        for point in question.structured_mark_scheme
        if point.credit_type == "guidance" and point.text.casefold().startswith("ao")
    )
    for objective, count in expected.items():
        assert text.count(objective) >= count
    assert (
        text.count(
            "Marker check: reward a valid alternative route where it demonstrates the "
            "same assessed knowledge or skill."
        )
        == 1
    )


def _flatten(values: list[list[int]]) -> list[int]:
    return [mark for group in values for mark in group]


def test_current_mark_sequences_and_rules() -> None:
    assert sum(_flatten(PAPER_1_MARKS)) == 140
    assert sum(_flatten(PAPER_2_MARKS)) == 140
    assert len(_flatten(PAPER_1_MARKS)) == 41
    assert len(_flatten(PAPER_2_MARKS)) == 40
    for rule in RULES.values():
        validate_rule(rule, SYLLABUS.topic_ids)


def test_multi_seed_validity_scope_and_uniqueness() -> None:
    for rule in RULES.values():
        first = build_paper(rule, SYLLABUS, 123)
        same = build_paper(rule, SYLLABUS, 123)
        different = build_paper(rule, SYLLABUS, 456)
        validate_generated_paper(first, rule, SYLLABUS.topic_ids)
        assert first.model_dump() == same.model_dump()
        assert first.model_dump() != different.model_dump()
        topic_ids = {
            question.topic_id
            for section in first.sections
            for option in section.options
            for question in option.questions
        }
        assert topic_ids == rule.allowed_topic_ids


def test_packages_render_current_page_geometry(tmp_path: Path) -> None:
    for paper, expected_pages, expected_scheme_pages in (
        ("1", 28, 36),
        ("2", 32, 27),
    ):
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
        reader = PdfReader(paths["question_paper"])
        assert len(reader.pages) == expected_pages
        assert "A Level Computer Science" in (reader.pages[0].extract_text() or "")
        answer_page = reader.pages[-1] if paper == "1" else reader.pages[-3]
        assert "EXTRA ANSWER SPACE" in (answer_page.extract_text() or "")
        if paper == "2":
            assert "EXTRA ANSWER SPACE" not in (reader.pages[-1].extract_text() or "")
        if paper == "1":
            assert "Iteration" in (reader.pages[3].extract_text() or "")
            table = reader.pages[9].extract_text() or ""
            for label in (
                "Single-core instruction cycle",
                "Multicore operation",
                "Parallel benefit",
                "Dependency hazard",
                "Minimum time",
            ):
                assert label in table
        scheme = PdfReader(paths["mark_scheme"])
        assert len(scheme.pages) == expected_scheme_pages
        assert float(scheme.pages[0].mediabox.height) > float(
            scheme.pages[0].mediabox.width
        )
        assert float(scheme.pages[1].mediabox.height) > float(
            scheme.pages[1].mediabox.width
        )
        assert all(
            float(page.mediabox.width) > float(page.mediabox.height)
            for page in scheme.pages[2:-1]
        )
        assert float(scheme.pages[-1].mediabox.height) > float(
            scheme.pages[-1].mediabox.width
        )
        with fitz.open(paths["question_paper"]) as document:
            leaf = document[-1 if paper == "1" else -3]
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
                assert lines[:3] == [f"H446/0{paper}", "Mark Scheme", "Practice"]
                assert lines[-1] == str(page.number + 1)
                x0, y0, x1, *_ = page.get_text("words")[-1]
                assert (x0 + x1) / 2 == pytest.approx(page.rect.width / 2, abs=0.3)
                assert y0 == pytest.approx(page.rect.height - 37, abs=1)


def test_extra_answer_page_uses_open_ocr_rule_grammar(tmp_path: Path) -> None:
    paths = generate_package(
        paper="1",
        syllabus_path=ROOT / "data" / "syllabus.json",
        output_dir=tmp_path,
        seed=123,
    )

    document = fitz.open(paths["question_paper"])
    try:
        page = document[-1]
        rules = [
            span
            for block in page.get_text("dict")["blocks"]
            for line in block.get("lines", [])
            for span in line.get("spans", [])
            if span.get("text", "").strip().startswith("...")
        ]
        assert len(rules) == 20
        assert any(
            drawing["rect"].width <= 1 and drawing["rect"].height > 490
            for drawing in page.get_drawings()
        )
        assert "write the question numbers clearly" in page.get_text().replace(
            "\n", " "
        )
    finally:
        document.close()


def test_blank_leaf_matches_ocr_heading_and_message_baselines(tmp_path: Path) -> None:
    paths = generate_package(
        paper="1",
        syllabus_path=ROOT / "data" / "syllabus.json",
        output_dir=tmp_path,
        seed=123,
    )

    document = fitz.open(paths["question_paper"])
    try:
        page = document[1]
        assert page.search_for("BLANK PAGE")[0].y0 == pytest.approx(62, abs=3)
        assert page.search_for("PLEASE DO NOT WRITE ON THIS PAGE")[0].y0 == (
            pytest.approx(416, abs=3)
        )
    finally:
        document.close()


def test_paper_two_extra_leaves_use_headed_continuation_and_blank_roles(
    tmp_path: Path,
) -> None:
    paths = generate_package(
        paper="2",
        syllabus_path=ROOT / "data" / "syllabus.json",
        output_dir=tmp_path,
        seed=123,
    )

    document = fitz.open(paths["question_paper"])
    try:
        blank = document[10]
        spans = {
            span["text"].strip(): span
            for block in blank.get_text("dict")["blocks"]
            for line in block.get("lines", [])
            for span in line.get("spans", [])
        }
        assert spans["11"]["size"] == pytest.approx(11, abs=0.1)
        assert spans["11"]["bbox"][1] == pytest.approx(43.3, abs=1)
        assert spans["Turn over"]["size"] == pytest.approx(10, abs=0.1)
        assert spans["Turn over"]["bbox"][1] == pytest.approx(773.7, abs=1)
        assert spans["Turn over"]["bbox"][2] == pytest.approx(530.1, abs=1)
        for text in ("11", "Turn over"):
            box = blank.search_for(text)[0] + (-2, -2, 2, 2)
            pixels = blank.get_pixmap(
                matrix=fitz.Matrix(2, 2),
                colorspace=fitz.csGRAY,
                clip=box,
                alpha=False,
            )
            assert min(pixels.samples) < 100
        counts = []
        for page_index in range(len(document) - 3, len(document)):
            page = document[page_index]
            counts.append(
                len(
                    [
                        span
                        for block in page.get_text("dict")["blocks"]
                        for line in block.get("lines", [])
                        for span in line.get("spans", [])
                        if span.get("text", "").strip().startswith("...")
                    ]
                )
            )
        assert counts == [25, 27, 0]
    finally:
        document.close()


def test_mark_scheme_cover_does_not_inherit_page_chrome(tmp_path: Path) -> None:
    paths = generate_package(
        paper="2",
        syllabus_path=ROOT / "data" / "syllabus.json",
        output_dir=tmp_path,
        seed=123,
    )

    document = fitz.open(paths["mark_scheme"])
    try:
        text = document[0].get_text()
        assert "H446/02 · Mark scheme" not in text
        assert "Page 1" not in text
    finally:
        document.close()


def test_mark_scheme_preserves_measured_guidance_and_annotation_roles(
    tmp_path: Path,
) -> None:
    paths = generate_package(
        paper="2",
        syllabus_path=ROOT / "data" / "syllabus.json",
        output_dir=tmp_path,
        seed=123,
    )
    pages = PdfReader(paths["mark_scheme"]).pages

    assert "continued" in (pages[3].extract_text() or "").casefold()
    page_six = pages[5].extract_text() or ""
    assert "ANNOTATIONS" in page_six
    assert "Correct response" in page_six
    assert "BLANK PAGE" not in page_six


def test_paper_two_ends_before_extra_space_and_has_a_blank_legal_leaf(
    tmp_path: Path,
) -> None:
    paths = generate_package(
        paper="2",
        syllabus_path=ROOT / "data" / "syllabus.json",
        output_dir=tmp_path,
        seed=123,
    )
    pages = PdfReader(paths["question_paper"]).pages

    assert "END OF QUESTION PAPER" in (pages[28].extract_text() or "")
    assert "EXTRA ANSWER SPACE" in (pages[29].extract_text() or "")
    assert "BLANK PAGE" in (pages[31].extract_text() or "")
    assert "Independent practice material" in (pages[31].extract_text() or "")


def test_mark_scheme_page_plans_cover_every_part() -> None:
    for paper_id, rule in RULES.items():
        planned = {
            (section_index, question_index)
            for page in MARK_SCHEME_PAGE_PLANS[paper_id]
            for section_index, question_index, _segment, _segment_count in page
        }
        expected = {
            (section_index, question_index)
            for section_index, section in enumerate(rule.sections)
            for question_index, _question in enumerate(section.questions)
        }
        assert planned == expected


def test_every_question_has_board_specific_context_and_marking() -> None:
    for rule in RULES.values():
        paper = build_paper(rule, SYLLABUS, 123)
        questions = [
            question
            for section in paper.sections
            for option in section.options
            for question in option.questions
        ]
        assert all("For part" not in question.prompt for question in questions)
        assert all("Independent case" not in question.prompt for question in questions)
        assert all(question.mark_scheme for question in questions)
        assert all(
            not re.search(r"\bcase \d{4}\b", " ".join(question.mark_scheme).casefold())
            for question in questions
        )
        assert all(
            any("Level " in point for point in question.mark_scheme)
            for question in questions
            if question.marks >= 9
        )


def test_contextual_analysis_items_record_analysis_not_the_surface_command() -> None:
    paper = build_paper(RULES["paper_2"], SYLLABUS, 26092853)
    analysis_items = [
        question
        for section in paper.sections
        for option in section.options
        for question in option.questions
        if question.kind == "analysis"
        and question.assessment_objectives.get("AO2", 0) > 0
    ]

    assert analysis_items
    assert all(
        question.authoring_context["task_operation"] == "analyse"
        for question in analysis_items
    )


def test_programming_items_allow_reviewed_code_literals() -> None:
    paper = build_paper(RULES["paper_2"], SYLLABUS, 26080118)
    programming = next(
        question
        for section in paper.sections
        for option in section.options
        for question in option.questions
        if question.kind == "programming"
    )

    assert programming.authoring_context["allow_additional_numeric_values"] is True
    assert programming.authoring_context["max_prompt_words"] >= len(
        programming.prompt.split()
    )
    extended = next(
        question
        for section in paper.sections
        for option in section.options
        for question in option.questions
        if question.number == "3(c)"
    )
    assert extended.authoring_context["allow_additional_numeric_values"] is True


def test_processor_design_item_has_architecture_specific_mark_scheme() -> None:
    paper = build_paper(RULES["paper_1"], SYLLABUS, 26080117)
    design = next(
        question
        for section in paper.sections
        for option in section.options
        for question in option.questions
        if question.kind == "programming" and "processor" in question.prompt.casefold()
    )
    scheme = " ".join(design.mark_scheme).casefold()

    assert "main memory" in scheme
    assert "register" in scheme
    assert "address bus" in scheme
    assert "data bus" in scheme
    assert "control bus" in scheme
    assert "sequence, selection and iteration" not in scheme
    assert "case 9320" not in scheme


@pytest.mark.parametrize("paper_id", ["paper_1", "paper_2"])
def test_generic_short_answers_are_drafts_for_live_authoring(paper_id: str) -> None:
    paper = build_paper(RULES[paper_id], SYLLABUS, 137, mode="live")
    draft_items = [
        question
        for section in paper.sections
        for option in section.options
        for question in option.questions
        if question.mark_scheme[0].startswith(
            "One mark for each accurate, distinct point"
        )
    ]

    assert draft_items
    assert all(
        not question.authoring_context.get("preserve_prompt")
        and not question.authoring_context.get("preserve_mark_scheme")
        for question in draft_items
    )


@pytest.mark.parametrize("issue", ["missing", "duplicated", "delayed"])
def test_record_discussion_solver_and_review_share_the_assessed_fault(
    monkeypatch, issue
):
    from Backend.Core import model_review
    from Backend.Core.assessment_contracts import EvidenceRecord
    from Backend.Core.solver_prompts import build_compact_written_solver_prompt
    from Backend.Core.subjects.ocr_case_discussion import (
        discussion_instruction,
        discussion_subject,
    )

    paper = build_paper(RULES["paper_2"], SYLLABUS, 26080114, mode="live")
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[4]
    assert task.question.number == "2(a)"
    subject = discussion_subject(task.question.prompt)
    assert subject is not None
    stem = discussion_instruction(*subject, issue)
    case = task.option.stimulus[0]
    marking = task.question.mark_scheme
    solver = build_compact_written_solver_prompt(
        {"subject": "computer_science_ocr", "prompt": stem},
        [EvidenceRecord(id="stimulus-1", text=case)],
    )
    focus = f"Focus on {issue} records."
    assert focus in solver
    assert "passes to the other" in solver
    assert all(point not in solver for point in marking)

    def respond(_client, request):
        assert focus in request.prompt
        assert case in request.prompt and stem in request.prompt
        assert all(point in request.prompt for point in marking)
        return {"verdict": "defect", "issue": "No comparison or test evidence."}

    monkeypatch.setattr(model_review, "request_json", respond)
    review = model_review.review_ocr_case_discussion(
        OfflineClient(), case=case, stem=stem, answer="Use a loop.", marking=marking
    )
    assert not review.approved


@pytest.mark.parametrize(
    ("method", "required"),
    [
        ("algorithm design and trace tables", "trace-table state"),
        ("sequence, selection and iteration", "sequence, selection and iteration"),
        ("processor performance and parallel processing", "parallel processing"),
        ("compression, encryption and hashing", "compression, encryption and hashing"),
    ],
)
def test_record_solver_uses_the_assessed_method_without_inventing_a_route(
    method, required
):
    from Backend.Core.assessment_contracts import EvidenceRecord
    from Backend.Core.solver_prompts import build_compact_written_solver_prompt
    from Backend.Core.subjects.ocr_case_discussion import discussion_instruction

    stem = discussion_instruction(method, "the clinic", "reliability", "duplicated")
    prompt = build_compact_written_solver_prompt(
        {"subject": "computer_science_ocr", "prompt": stem},
        [EvidenceRecord(id="stimulus-1", text="The clinic stores appointments.")],
    )
    guidance = prompt.splitlines()[0]
    assert required in guidance
    assert "route search" not in guidance and "two subproblems" not in guidance


@pytest.mark.parametrize(
    ("part", "volume"), [(4, "250 records"), (7, "823 records"), (39, "171 records")]
)
def test_ocr_discussion_uses_model_selected_case_issue_and_preserves_credit(
    monkeypatch, part, volume
) -> None:
    from dataclasses import replace

    from Backend.Core import ai_assessment, independent_solver, model_review
    from Backend.Core.assessment_prompts import (
        compact_ocr_discussion_prompt,
        demand_item,
        task_source,
    )
    from Backend.Core.candidate_identity import shared_difficulty_candidate_projection
    from Backend.Core.reference_demand import build_item_demand_target, profile_for

    paper = build_paper(RULES["paper_2"], SYLLABUS, 26094614)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[part]
    request = compact_ocr_discussion_prompt(task, "")
    assert request is not None
    prompt, _ = request
    assert task.option.stimulus[0] in prompt
    assert task.option.stimulus[1] not in prompt
    assert all(point not in prompt for point in task.question.mark_scheme)
    monkeypatch.setattr(
        ai_assessment, "request_json", lambda _client, _request: {"issue": "delayed"}
    )
    client = SimpleNamespace(
        provider="ollama", model="fixture", compact_local_ollama=True
    )
    response = ai_assessment._author_ocr_discussion_item(
        task, client, request, seed=26094614, attempt=1
    )
    candidate = _candidate_question(
        task, response["questions"][0], client=client, policy=GenerationPolicy()
    )
    assert "with delayed records" in candidate.prompt
    assert (
        len(candidate.prompt.split())
        <= task.question.authoring_context["max_prompt_words"]
    )
    assert candidate.structured_mark_scheme == task.question.structured_mark_scheme
    expected_source = [{"id": "stimulus-1", "text": task.option.stimulus[0]}]
    for version in (task, replace(task, question=candidate)):
        evidence = task_source(version)["evidence"]
        assert [
            {"id": row["id"], "text": row["text"]} for row in json_array(evidence)
        ] == expected_source
        assert "stimulus" not in task_source(version)

    steps = [
        "Separate late arrivals from updates in the main queue."
        if part == 4
        else "Branch on whether an update is late and record the late flag in a trace table.",
        "Weigh stale information for travellers against faster updates.",
        "Compare buffering updates before displaying them.",
        "Use a busy-period delay test to choose between the approaches.",
    ]
    if part == 39:
        steps = [
            "Iterate over receipts, check for late arrivals before updating stock, and route them for review.",
            "Holding late records avoids duplicate stock changes but delays updates for centre staff.",
            "Compare processing late records in a separate reconciliation batch.",
            "Test both designs with delayed receipts and compare stock errors and processing delay.",
        ]

    def solve(_client, request):
        assert task.option.stimulus[0].split(". ", 1)[0] in request.prompt
        assert "when data is delayed" in request.prompt
        assert volume not in request.prompt
        assert task.option.stimulus[1] not in request.prompt
        assert all(point not in request.prompt for point in task.question.mark_scheme)
        return {
            "approach": steps[0],
            "user_risk": steps[1],
            "alternative": steps[2],
            "test_of_both_designs": steps[3],
            "case_id": "stimulus-1",
        }

    monkeypatch.setattr(independent_solver, "request_json", solve)
    solution = ai_assessment._independently_validate_candidate(
        task, candidate, client=client
    )
    assert solution.evidence_ids == ["stimulus-1"]
    if part in {4, 7}:
        assert solution.verified_scope == "ocr-computing-delayed-record-discussion-v1"
        assert "a newer record arriving before an older one" in solution.steps[-1]
    if part == 7:
        assert "publish, then hold" in solution.steps[0]
    target = build_item_demand_target(
        demand_item(task), profile_for("ocr/computer-science", "2")
    )
    projection = ai_assessment._difficulty_candidate(task, candidate)
    monkeypatch.setattr(
        model_review,
        "request_json",
        lambda _client, _request: {"verdict": "pass", "failed_checks": []},
    )
    result = model_review.require_difficulty_review(
        client,
        item_id=task.id,
        subject="OCR A-level Computer Science",
        target=target,
        candidate=projection,
        specification={},
        canonical_solution=solution,
    )
    assert result.reasoning_steps == 4
    assert result.public_task_operation_evidence is not None
    assert result.public_task_operation_evidence.verified_operations == [
        "judge",
        "apply",
        "integrate",
    ]
    restored = shared_difficulty_candidate_projection(
        question=candidate, option=task.option
    )
    model_review.validate_saved_difficulty_evidence(
        result.model_dump(), target, item_id=task.id, candidate=restored
    )


def test_ocr_match_summary_searches_to_the_end_without_a_model() -> None:
    from Backend.Core import ai_assessment
    from Backend.Core.independent_solver import reconcile_solution
    from Backend.Core.subjects.ocr_algorithm_tasks import OCR_MATCH_SUMMARY_SCOPE

    paper = build_paper(RULES["paper_2"], SYLLABUS, 26094614)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[5]
    solution = ai_assessment._independently_validate_candidate(
        task, task.question, client=OfflineClient()
    )
    assert solution.verified_scope == OCR_MATCH_SUMMARY_SCOPE
    awarded = [r for r in task.question.structured_mark_scheme if r.marks]
    assert [r.marks for r in awarded] == [2, 1, 1, 1, 1, 1]
    assert "independently set the last index to -1 (1 mark)" in awarded[0].text
    assert "Increment the count" in awarded[3].text
    assert "most recent matching index" in awarded[4].text
    assert solution.evidence_ids == []
    functions: dict[str, Callable] = {}
    exec(solution.answer, {"__builtins__": {"enumerate": enumerate}}, functions)
    search = functions["matchSummary"]
    assert search(["A", "B", "A", "C"], "A") == (2, 2)
    assert search(["C", "A", "B", "A"], "A") == (2, 3)
    assert search(["B"], "A") == (0, -1)
    assert search([], "A") == (0, -1)

    wrong_scheme = task.question.model_dump()
    final = [
        point for point in wrong_scheme["structured_mark_scheme"] if point["marks"]
    ][-1]
    final["text"] = "Return the count and first index after completing the search."
    assert not reconcile_solution(solution, wrong_scheme).passed


def test_ocr_recursive_cycle_requires_marking_before_recursion() -> None:
    from Backend.Core import ai_assessment
    from Backend.Core.independent_solver import reconcile_solution
    from Backend.Core.subjects.ocr_algorithm_tasks import OCR_CYCLE_SCOPE

    paper = build_paper(RULES["paper_2"], SYLLABUS, 26094614)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[6]
    solution = ai_assessment._independently_validate_candidate(
        task, task.question, client=OfflineClient()
    )
    assert solution.verified_scope == OCR_CYCLE_SCOPE
    assert "A → B → C → A" in solution.answer
    assert solution.evidence_ids == []

    wrong_scheme = task.question.model_dump()
    wrong_scheme["structured_mark_scheme"][3]["text"] = (
        "Recording after recursive calls lets the visited test reject the repeated vertex."
    )
    assert not reconcile_solution(solution, wrong_scheme).passed


@pytest.mark.parametrize(
    ("paper_number", "index", "aspect", "first", "second"),
    [
        (1, 8, "input", "the control unit", "the arithmetic logic unit"),
        (1, 18, "portability", "assembly language", "a high-level language"),
        (
            1,
            19,
            "reliability",
            "the operating system's memory manager",
            "a backup utility",
        ),
        (2, 9, "insertion", "a stack", "a queue"),
        (2, 8, "access", "an array", "a record"),
        (2, 9, "removal", "a stack", "a queue"),
        (2, 10, "links", "a singly linked list", "a rooted binary tree"),
        (2, 17, "resource", "time complexity", "space complexity"),
        (2, 18, "ordering", "binary search", "insertion sort"),
    ],
)
def test_ocr_structure_recall_binds_both_structures(
    monkeypatch, paper_number, index, aspect, first, second
):
    from Backend.Core import ai_assessment
    from Backend.Core.assessment_prompts import compact_recall_stem_prompt
    from Backend.Core.independent_solver import reconcile_solution
    from Backend.Core.subjects.ocr_structure_recall import OCR_STRUCTURE_RECALL_SCOPE

    seed = 26080113 if paper_number == 1 else 26094614
    paper = build_paper(RULES[f"paper_{paper_number}"], SYLLABUS, seed, mode="live")
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[index]
    request = compact_recall_stem_prompt(task, "")
    assert request is not None
    monkeypatch.setattr(
        ai_assessment, "request_json", lambda _client, _request: {"aspect": aspect}
    )
    client = SimpleNamespace(provider="ollama", model="fixture")
    response = ai_assessment._author_recall_item(
        task,
        client,
        request,
        seed=seed,
        attempt=1,
        subject="OCR A-level Computer Science",
    )
    candidate = _candidate_question(
        task, response["questions"][0], client=client, policy=GenerationPolicy()
    )
    assert f"one for {first} and one for {second}" in candidate.prompt
    solution = ai_assessment._independently_validate_candidate(
        task, candidate, client=OfflineClient()
    )
    assert solution.verified_scope == OCR_STRUCTURE_RECALL_SCOPE
    assert solution.evidence_ids == []
    assert [point.split(":")[0] for point in solution.mark_points] == [first, second]
    wrong_scheme = candidate.model_dump()
    credited = [
        point for point in wrong_scheme["structured_mark_scheme"] if point["marks"]
    ]
    credited[1]["text"] = credited[0]["text"]
    assert not reconcile_solution(solution, wrong_scheme).passed


@pytest.mark.parametrize(
    ("index", "fragment", "step_count"),
    [
        (11, "the first score is now paired with Rey", 4),
        (12, "For example, with capacity 4, tail 3 and head 0", 4),
        (13, "makes new link to new", 4),
        (14, "low = mid repeats the interval", 2),
        (16, "Copy the remaining items", 5),
        (24, "active.status is paused", 4),
        (25, "per-line handling processes [4, 7]", 3),
        (26, "their intervals intersect: True", 4),
        (27, "the rejected record is still stored: True", 2),
        (28, "The final value is 1", 3),
        (31, "the guarded result is False", 2),
        (33, "the second object sees ['A']", 2),
        (34, "the routine returns [4]", 2),
        (36, "output is ['C', 'B', 'A']", 3),
        (37, "first entry changes to slot 4", 4),
        (38, "after the rename: False", 3),
    ],
)
def test_ocr_fixed_operations_have_independent_evidence(index, fragment, step_count):
    from Backend.Core import ai_assessment
    from Backend.Core.independent_solver import reconcile_solution
    from Backend.Core.subjects.ocr_analysis_tasks import ANALYSIS_TASKS

    paper = build_paper(RULES["paper_2"], SYLLABUS, 26094614, mode="live")
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[index]
    contract = ANALYSIS_TASKS[task.question.prompt]
    solution = ai_assessment._independently_validate_candidate(
        task, task.question, client=OfflineClient()
    )
    assert solution.verified_scope == contract.scope
    assert solution.evidence_ids == []
    assert fragment in solution.answer
    assert len(solution.steps) == step_count

    wrong_scheme = task.question.model_dump()
    wrong_scheme["structured_mark_scheme"][0]["text"] = (
        "Award credit for an unrelated operation."
    )
    assert not reconcile_solution(solution, wrong_scheme).passed


def test_live_queue_distinguishes_wrap_reuse_full_and_empty() -> None:
    paper = build_paper(RULES["paper_2"], SYLLABUS, 26080114, mode="live")
    question = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[
        12
    ].question
    assert question.number == "5(b)"
    assert "tail is the insertion index" in question.prompt
    assert "test for full and empty" in question.prompt
    points = [point for point in question.structured_mark_scheme if point.marks]
    assert [point.marks for point in points] == [1, 1, 1, 1]
    for point, expected in zip(
        points, ("zero", "reused", "proposed next tail", "current tail"), strict=True
    ):
        assert expected in point.text


def test_ocr_record_constructor_creates_independent_bookings() -> None:
    from Backend.Core import ai_assessment
    from Backend.Core.independent_solver import reconcile_solution

    paper = build_paper(RULES["paper_2"], SYLLABUS, 26094614, mode="live")
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[35]
    assert task.question.number == "9(e)"
    solution = ai_assessment._independently_validate_candidate(
        task, task.question, client=OfflineClient()
    )
    assert solution.verified_scope == "ocr-cs-record-constructor-v1"
    namespace: dict[str, type] = {}
    exec(solution.answer, namespace)
    record_type = namespace["Record"]
    first, second = record_type(1, "A"), record_type(2, "B")
    assert (first.identifier, first.name, first.status) == (1, "A", "new")
    assert first.bookings == second.bookings == []
    first.bookings.append("booking")
    assert second.bookings == []
    wrong_scheme = task.question.model_dump()
    wrong_scheme["structured_mark_scheme"][4]["text"] = "Reuse the class-level list."
    assert not reconcile_solution(solution, wrong_scheme).passed


@pytest.mark.parametrize(
    ("index", "aspect", "expected"),
    [
        (15, "breadth_first", "may not minimise their total weight"),
        (19, "dijkstra", "must be non-negative"),
        (20, "initialisation", "their specified initial values"),
        (23, "instantiation", "A class must define the type"),
        (29, "lost_update", "the total number of increments"),
    ],
)
def test_ocr_single_algorithm_recall_preserves_the_requested_fact(
    monkeypatch, index, aspect, expected
) -> None:
    from Backend.Core import ai_assessment
    from Backend.Core.assessment_prompts import compact_recall_stem_prompt
    from Backend.Core.subjects.ocr_structure_recall import OCR_ALGORITHM_RECALL_SCOPE

    seed = 26094614
    paper = build_paper(RULES["paper_2"], SYLLABUS, seed)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[index]
    request = compact_recall_stem_prompt(task, "")
    assert request is not None
    monkeypatch.setattr(
        ai_assessment, "request_json", lambda _client, _request: {"aspect": aspect}
    )
    client = SimpleNamespace(provider="ollama", model="fixture")
    response = ai_assessment._author_recall_item(
        task,
        client,
        request,
        seed=seed,
        attempt=1,
        subject="OCR A-level Computer Science",
    )
    candidate = _candidate_question(
        task, response["questions"][0], client=client, policy=GenerationPolicy()
    )
    solution = ai_assessment._independently_validate_candidate(
        task, candidate, client=OfflineClient()
    )
    assert solution.verified_scope == OCR_ALGORITHM_RECALL_SCOPE
    assert solution.evidence_ids == []
    assert len(solution.mark_points) == 1
    assert expected in solution.mark_points[0]


@pytest.mark.parametrize(
    ("paper_id", "number", "topic"),
    [
        ("paper_2", "2(a)", "problem decomposition"),
        ("paper_2", "3(c)", "algorithm design and trace tables"),
        ("paper_2", "9(i)", "sequence, selection and iteration"),
        ("paper_1", "2(g)", "processor performance and parallel processing"),
        ("paper_1", "6(a)", "compression, encryption and hashing"),
    ],
)
def test_hosted_discussion_stays_with_the_assessed_method_and_requires_review(
    monkeypatch, paper_id, number, topic
):
    from Backend.Core import ai_assessment, independent_solver
    from Backend.Core.subjects.ocr_case_discussion import (
        delayed_record_discussion_example,
        discussion_instruction,
        discussion_subject,
    )

    paper = build_paper(RULES[paper_id], SYLLABUS, 26080114, mode="live")
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    task = next(item for item in tasks if item.question.number == number)
    operations = []

    def respond(client, request):
        operations.append(request.operation)
        if request.operation == "authoring_component":
            assert f"discussion about {topic}." in request.prompt
            assert task.option.stimulus[0] in request.prompt
            return {"issue": "delayed"}
        if request.operation == "solver":
            subject = discussion_subject(task.question.prompt)
            assert subject is not None
            prompt = discussion_instruction(*subject, "delayed")
            assert prompt in request.prompt
            steps = delayed_record_discussion_example(prompt, task.option.stimulus[0])
            assert steps is not None
            return {
                "steps": steps,
                "answer": " ".join(steps),
                "mark_points": steps,
                "evidence_ids": ["stimulus-1"],
                "alternatives": [],
                "partial_credit_boundaries": [],
                "follow_through_rules": [],
            }
        assert request.operation == "batch_review"
        assert f"Discuss {topic} for" in request.prompt
        assert "with delayed records" in request.prompt
        assert "pre-deployment" in request.prompt
        return {
            "reviews": [{"id": task.id, **ReviewResult(approved=True).model_dump()}]
        }

    monkeypatch.setattr(ai_assessment, "request_json", respond)
    monkeypatch.setattr(independent_solver, "request_json", respond)
    candidate = _generate_item_transaction(
        task,
        client=SimpleNamespace(provider="hosted", model="fixture"),
        subject="OCR A-level Computer Science",
        seed=26080114,
        policy=GenerationPolicy(require_independent_solution=True),
        progress=None,
        accepted_prompts=[],
    )
    assert operations == ["authoring_component", "solver", "batch_review"]
    assert candidate.prompt.startswith(f"Discuss {topic} for")
    assert candidate.structured_mark_scheme == task.question.structured_mark_scheme


def test_hosted_construct_recall_credits_the_selected_pair_and_requires_review(
    monkeypatch,
):
    from Backend.Core import ai_assessment

    paper = build_paper(RULES["paper_2"], SYLLABUS, 26080114, mode="live")
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[0]
    operations = []

    def respond(client, request):
        operations.append(request.operation)
        if request.operation == "authoring_component":
            return {"constructs": ["selection", "iteration"]}
        assert request.operation == "batch_review"
        assert "one for selection and one for iteration" in request.prompt
        return {
            "reviews": [{"id": task.id, **ReviewResult(approved=True).model_dump()}]
        }

    monkeypatch.setattr(ai_assessment, "request_json", respond)
    candidate = _generate_item_transaction(
        task,
        client=SimpleNamespace(provider="hosted", model="fixture"),
        subject="OCR A-level Computer Science",
        seed=26080114,
        policy=GenerationPolicy(require_independent_solution=True),
        progress=None,
        accepted_prompts=[],
    )
    assert operations == ["authoring_component", "batch_review"]
    assert [
        row.text.split(":")[0] for row in candidate.structured_mark_scheme if row.marks
    ] == ["Selection", "Iteration"]


def test_ocr_later_construct_question_uses_examples_after_an_earlier_definition(
    monkeypatch,
) -> None:
    from Backend.Core import ai_assessment, model_review
    from Backend.Core.reference_demand import profile_for
    from Backend.Core.subjects.ocr_programming_recall import OCR_CONSTRUCT_EXAMPLE_SCOPE

    seed = 26094614
    paper = build_paper(RULES["paper_2"], SYLLABUS, seed)
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    task = tasks[21]
    client = SimpleNamespace(
        provider="ollama", model="fixture", compact_local_ollama=True
    )
    earlier = {
        "id": tasks[0].id,
        "prompt": "State 2 definitions: one for sequence and one for iteration as programming constructs.",
    }

    def author(_client, request):
        assert "identify the constructs" in request.prompt
        return {"constructs": ["sequence", "iteration"]}

    def review(_client, request):
        if request.operation == "review":
            assert "read each line until the file ends" in request.prompt
            return {"first": "sequence", "second": "iteration"}
        return {"verdict": "pass", "failed_checks": []}

    monkeypatch.setattr(ai_assessment, "request_json", author)
    monkeypatch.setattr(model_review, "request_json", review)
    candidates = ai_assessment._generate_batch(
        [task],
        client=client,
        subject="OCR A-level Computer Science",
        seed=seed,
        policy=GenerationPolicy(
            require_independent_solution=True, require_difficulty_review=True
        ),
        progress=None,
        demand_profile=profile_for("ocr/computer-science", "2"),
        prior_prompts=(earlier,),
    )
    candidate = candidates[task.key]
    solution = ai_assessment._independently_validate_candidate(
        task, candidate, client=OfflineClient()
    )
    assert solution.verified_scope == OCR_CONSTRUCT_EXAMPLE_SCOPE
    assert solution.mark_points == ["(i) Sequence.", "(ii) Iteration."]


@pytest.mark.parametrize(
    ("aspect", "key_word"), [("model", "purpose"), ("procedural", "interface")]
)
def test_ocr_abstraction_recall_rejects_credit_for_encapsulation(
    monkeypatch, aspect, key_word
) -> None:
    from Backend.Core import ai_assessment
    from Backend.Core.assessment_prompts import compact_recall_stem_prompt
    from Backend.Core.independent_solver import reconcile_solution
    from Backend.Core.subjects.ocr_structure_recall import OCR_STRUCTURE_RECALL_SCOPE

    seed = 26094614
    paper = build_paper(RULES["paper_2"], SYLLABUS, seed)
    task = _tasks(paper, {group.id: group for group in SYLLABUS.topics})[30]
    assert task.question.number == "8(e)"
    request = compact_recall_stem_prompt(task, "")
    assert request is not None
    monkeypatch.setattr(
        ai_assessment, "request_json", lambda _client, _request: {"aspect": aspect}
    )
    client = SimpleNamespace(provider="ollama", model="fixture")
    response = ai_assessment._author_recall_item(
        task,
        client,
        request,
        seed=seed,
        attempt=1,
        subject="OCR A-level Computer Science",
    )
    candidate = _candidate_question(
        task, response["questions"][0], client=client, policy=GenerationPolicy()
    )
    assert "abstraction" in candidate.prompt
    assert candidate.assessment_objectives == {"AO1": 2}
    solution = ai_assessment._independently_validate_candidate(
        task, candidate, client=OfflineClient()
    )
    assert solution.verified_scope == OCR_STRUCTURE_RECALL_SCOPE
    assert len(solution.mark_points) == 2
    assert key_word in solution.mark_points[0]
    wrong_scheme = candidate.model_dump()
    credited = [
        point for point in wrong_scheme["structured_mark_scheme"] if point["marks"]
    ]
    credited[1]["text"] = "Encapsulation protects fields from direct changes."
    assert not reconcile_solution(solution, wrong_scheme).passed


def test_compact_recall_authors_the_stem_and_credit_separately(monkeypatch) -> None:
    from dataclasses import replace

    from Backend.Core import ai_assessment
    from Backend.Core.assessment_prompts import compact_recall_stem_prompt

    paper = build_paper(RULES["paper_2"], SYLLABUS, 26094614)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[0]
    task = replace(
        task,
        question=task.question.model_copy(
            update={
                "authoring_context": {
                    **task.question.authoring_context,
                    "authoring_syllabus_point": "object-oriented programming",
                }
            }
        ),
    )
    stem = compact_recall_stem_prompt(task, "")
    assert stem is not None
    assert stem[0] == "State 2"
    assert "object-oriented programming" in stem[1]
    assert "community transport" not in stem[1]
    replies = iter(
        [
            {"phrase": "State two features of object-oriented programming."},
            {
                "points": [
                    "Encapsulation groups data and methods inside an object.",
                    "Inheritance lets a subclass reuse behavior from its superclass.",
                ]
            },
        ]
    )
    requests = []

    def respond(_client, request):
        requests.append(request)
        return next(replies)

    monkeypatch.setattr(ai_assessment, "request_json", respond)
    output = ai_assessment._author_recall_item(
        task,
        OfflineClient(),
        stem,
        seed=26094614,
        attempt=1,
        subject="OCR A-level Computer Science",
    )
    assert len(requests) == 2
    assert '"phrase"' in requests[0].prompt
    assert "State 2 features of object-oriented programming" in requests[1].prompt
    client = SimpleNamespace(provider="ollama", model="test")
    candidate = _candidate_question(
        task, output["questions"][0], client=client, policy=GenerationPolicy()
    )
    assert candidate.prompt.startswith("State 2 features")
    assert candidate.provenance == "ai:ollama:test"
    assert [point.marks for point in candidate.structured_mark_scheme] == [1, 1, 0]

    requests.clear()
    replies = iter([{"phrase": " ".join(["word"] * 28)}])
    with pytest.raises(ValueError, match="maximum is 28"):
        ai_assessment._author_recall_item(
            task,
            OfflineClient(),
            stem,
            seed=26094614,
            attempt=1,
            subject="OCR A-level Computer Science",
        )
    assert len(requests) == 1


@pytest.mark.parametrize(
    ("part", "selected", "expected_prompt", "scope"),
    [
        (
            0,
            ["selection", "iteration"],
            "State 2 definitions: one for selection and one for iteration as programming constructs.",
            "ocr-cs-programming-construct-definitions-v1",
        ),
        (
            1,
            ["recursion"],
            "State the definition of recursion in programming.",
            "ocr-cs-subroutine-definition-v1",
        ),
    ],
)
def test_model_selects_terms_and_solver_derives_definitions(
    monkeypatch,
    part,
    selected,
    expected_prompt,
    scope,
) -> None:
    from Backend.Core import ai_assessment
    from Backend.Core.assessment_prompts import compact_recall_stem_prompt

    paper = build_paper(RULES["paper_2"], SYLLABUS, 26094614)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[part]
    stem = compact_recall_stem_prompt(task, "")
    assert stem is not None
    replies = iter([{"constructs": selected}])
    monkeypatch.setattr(
        ai_assessment, "request_json", lambda _client, _request: next(replies)
    )
    client = SimpleNamespace(provider="ollama", model="test")
    raw = ai_assessment._author_recall_item(
        task,
        client,
        stem,
        seed=26094614,
        attempt=1,
        subject="OCR A-level Computer Science",
    )
    candidate = _candidate_question(
        task, raw["questions"][0], client=client, policy=GenerationPolicy()
    )
    solution = ai_assessment._independently_validate_candidate(
        task, candidate, client=client
    )
    from Backend.Core.assessment_prompts import (
        _review_task_contract,
        semantic_task_contract,
    )

    contract = _review_task_contract(task, candidate)
    assert set(selected).issubset(contract["required_task_terms"])
    assert "cinema" not in contract["required_task_terms"]
    changed = candidate.model_copy(
        update={"prompt": candidate.prompt + " Give a business example."}
    )
    assert _review_task_contract(task, changed) == semantic_task_contract(task)
    assert candidate.prompt == expected_prompt
    assert solution.verified_scope == scope
    assert [point.marks for point in candidate.structured_mark_scheme] == [1] * len(
        selected
    ) + [0]
    from Backend.Core.model_review import _verified_source_workload

    workload = _verified_source_workload(
        ai_assessment._difficulty_candidate(task, candidate)
    )
    assert workload is not None
    assert workload.minutes == task.question.expected_minutes
    assert workload.steps == solution.steps


def test_programming_construct_editor_checks_both_points_without_labels(
    monkeypatch,
) -> None:
    from Backend.Core import model_review

    replies = iter(
        [
            {"first": "selection", "second": "iteration"},
            {"first": "iteration", "second": "selection"},
        ]
    )

    def respond(_client, request):
        assert "Selection:" not in request.prompt
        assert "Iteration:" not in request.prompt
        return next(replies)

    monkeypatch.setattr(model_review, "request_json", respond)
    stem = "State 2 definitions: one for selection and one for iteration as programming constructs."
    marking = [
        "Selection: A condition determines which instructions are executed.",
        "Iteration: A group of instructions is executed repeatedly.",
    ]
    assert model_review.review_programming_construct_definitions(
        OfflineClient(), stem=stem, marking=marking
    ).approved
    result = model_review.review_programming_construct_definitions(
        OfflineClient(), stem=stem, marking=marking
    )
    assert not result.approved and len(result.marking_issues) == 2


def test_processor_workload_checks_each_explanation_against_the_credit():
    from Backend.Core import ai_assessment, model_review
    from Backend.Core.reference_demand import build_item_demand_target, profile_for

    paper = build_paper(RULES["paper_1"], SYLLABUS, 26080113, mode="live")
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[2]
    candidate = ai_assessment._difficulty_candidate(task, task.question)
    workload = model_review._verified_source_workload(candidate)
    assert workload is not None and workload.scope == "ocr-cs-processor-performance-v1"
    target = build_item_demand_target(
        ai_assessment._demand_item(task), profile_for("ocr/computer-science", "1")
    )
    assert not target.requires_context
    prompt = model_review._WorkloadPrompt(
        candidate, workload, target.model_dump(), "Check."
    ).render()
    public, private = prompt.split("\nPrivate solution:\n")
    assert "each part" in public
    assert public.endswith(task.question.prompt)
    assert "work through the operation" not in public
    assert private.splitlines() == workload.steps
    assert len(workload.steps) == task.question.marks == 3


def test_boundary_question_leaves_both_outcomes_to_the_student(tmp_path):
    paper = build_paper(RULES["paper_2"], SYLLABUS, 26080114, mode="live")
    question = paper.sections[0].options[0].questions[2]
    assert "line 03" in question.prompt
    assert "does not change" not in question.prompt and " > " not in question.prompt
    path = tmp_path / "questions.pdf"
    render_question_paper(paper, path)
    text = " ".join(extract_pdf_text(path).split())
    assert "03 if values[index] > 29 then 04 total = total + values[index]" in text
    assert question.prompt in text


@pytest.mark.parametrize("historical", [False, True])
def test_boundary_answer_and_demand_use_the_printed_code(
    monkeypatch, historical
) -> None:
    from dataclasses import replace

    from Backend.Core import ai_assessment, model_review
    from Backend.Core.candidate_identity import shared_difficulty_candidate_projection
    from Backend.Core.independent_solver import reconcile_solution
    from Backend.Core.reference_demand import build_item_demand_target, profile_for

    paper = build_paper(RULES["paper_2"], SYLLABUS, 26094614)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[2]
    assert task.question.number == "1(c)"
    if historical:
        task.question.prompt = (
            "Explain why a reading equal to the threshold does not change total in the supplied code, "
            "and how replacing > with >= would change this boundary behaviour."
        )
    source = ai_assessment._task_source(task)
    assert any(
        "if values[index] > " in row["text"] for row in json_array(source["evidence"])
    )
    solution = ai_assessment._independently_validate_candidate(
        task, task.question, client=OfflineClient()
    )
    assert solution.verified_scope == "ocr-cs-sum-threshold-boundary-v1"
    assert solution.evidence_ids == ["stimulus-2"]
    assert "question_context" not in source
    wrong_scheme = task.question.model_dump()
    wrong_scheme["structured_mark_scheme"][0]["text"] = solution.steps[1]
    assert not reconcile_solution(solution, wrong_scheme).passed
    replies = iter(
        [
            ("review", {"named_change": "comparison"}),
            ("difficulty", {"verdict": "pass", "failed_checks": []}),
            ("review", {"named_change": "unclear"}),
        ]
    )

    def respond(_client, request):
        operation, reply = next(replies)
        assert request.operation == operation
        assert task.option.stimulus[1] in request.prompt
        assert all(point not in request.prompt for point in solution.steps)
        return reply

    monkeypatch.setattr(model_review, "request_json", respond)
    client = SimpleNamespace(compact_local_ollama=True)
    assert ai_assessment._checkpointed_review(
        task, task.question, client, "OCR A-level Computer Science", solution, None
    ).approved
    target = build_item_demand_target(
        ai_assessment._demand_item(task), profile_for("ocr/computer-science", "2")
    )
    assert target.requires_context and target.required_cognitive_operations == [
        "analyse"
    ]
    result = model_review.require_difficulty_review(
        client,
        item_id=task.id,
        subject="OCR A-level Computer Science",
        target=target,
        candidate=ai_assessment._difficulty_candidate(task, task.question),
        specification={},
        canonical_solution=solution,
    )
    assert result.approved and result.reasoning_steps == 2
    model_review.validate_saved_difficulty_evidence(
        result.model_dump(),
        target,
        item_id=task.id,
        candidate=shared_difficulty_candidate_projection(
            question=task.question,
            option=task.option,
        ),
    )
    assert not ai_assessment._checkpointed_review(
        task, task.question, client, "OCR A-level Computer Science", solution, None
    ).approved
    changed = task.option.model_copy(
        update={
            "stimulus": [
                task.option.stimulus[0],
                task.option.stimulus[1].replace(" > ", " >= "),
            ],
        }
    )
    with pytest.raises(ValueError, match="printed strict-threshold code"):
        ai_assessment._independently_validate_candidate(
            replace(task, option=changed), task.question, client=OfflineClient()
        )


def test_search_function_is_solved_for_arbitrary_inputs(monkeypatch) -> None:
    from Backend.Core import ai_assessment, model_review
    from Backend.Core.independent_solver import reconcile_solution
    from Backend.Core.reference_demand import build_item_demand_target, profile_for

    paper = build_paper(RULES["paper_2"], SYLLABUS, 26094614)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[3]
    assert task.question.number == "1(d)"
    solution = ai_assessment._independently_validate_candidate(
        task, task.question, client=OfflineClient()
    )
    assert solution.verified_scope == "ocr-cs-first-above-function-v1"
    assert solution.evidence_ids == []
    functions: dict[str, Callable] = {}
    exec(solution.answer, {"__builtins__": {"enumerate": enumerate}}, functions)
    function = functions["firstAbove"]
    assert function([2, 4, 8, 10], 4) == 2
    assert function([4], 4) == -1
    assert function([], 4) == -1
    assert function([8, None], 4) == 0

    wrong_scheme = task.question.model_dump()
    last_point = [
        point for point in wrong_scheme["structured_mark_scheme"] if point["marks"]
    ][-1]
    last_point["text"] = "Return 0 after the search finishes without a match."
    assert not reconcile_solution(solution, wrong_scheme).passed

    def respond(_client, request):
        assert solution.answer not in request.prompt
        if request.operation == "review":
            return {"function_name": "first_above"}
        assert request.operation == "difficulty"
        return {"verdict": "pass", "failed_checks": []}

    monkeypatch.setattr(model_review, "request_json", respond)
    client = SimpleNamespace(compact_local_ollama=True)
    assert ai_assessment._checkpointed_review(
        task, task.question, client, "OCR A-level Computer Science", solution, None
    ).approved
    target = build_item_demand_target(
        ai_assessment._demand_item(task), profile_for("ocr/computer-science", "2")
    )
    result = model_review.require_difficulty_review(
        client,
        item_id=task.id,
        subject="OCR A-level Computer Science",
        target=target,
        candidate=ai_assessment._difficulty_candidate(task, task.question),
        specification={},
        canonical_solution=solution,
    )
    assert result.approved and result.reasoning_steps == 4


def test_ocr_live_short_answer_prints_authored_credit(tmp_path: Path) -> None:
    paper = build_paper(RULES["paper_2"], SYLLABUS, 137)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[0]
    assert task.question.number == "1(a)"
    points = [
        "Selection: the addition runs only if the reading exceeds the threshold.",
        "Iteration: the loop repeats the threshold check for indices zero to three.",
    ]
    candidate = _candidate_question(
        task,
        {
            "prompt": "State 2 programming constructs illustrated by the supplied pseudocode.",
            "mark_scheme": [
                *(
                    {
                        "text": text,
                        "marks": 1,
                        "assessment_objective": "AO1",
                        "credit_type": "point",
                    }
                    for text in points
                ),
                {
                    "text": "Marker check: reward a valid alternative route where it demonstrates the same assessed knowledge or skill.",
                    "marks": 0,
                    "credit_type": "guidance",
                },
            ],
        },
        client=SimpleNamespace(provider="fixture", model="test"),
        policy=GenerationPolicy(),
    )
    paper.sections[0].options[0].questions[0] = candidate
    output = tmp_path / "ocr-live-credit.pdf"

    render_mark_scheme(paper, output)

    with fitz.open(output) as document:
        page = next(
            " ".join(page.get_text().split())
            for page in document
            if re.search(r"(?m)^1\(a\)\s*$", page.get_text())
        )
    assert all(point in page for point in points)
    assert "One mark for each accurate, distinct point about sequence" not in page


@pytest.mark.parametrize("provider", ["ollama", "apple"])
@pytest.mark.parametrize(
    ("index", "reason"),
    [(0, "choose 2 distinct terms"), (1, "only a paraphrase of the draft")],
)
def test_local_generation_cannot_fall_back_to_generic_ocr_credit(
    provider, index, reason
) -> None:
    paper = build_paper(RULES["paper_2"], SYLLABUS, 137)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[index]

    class Client(OfflineClient):
        model = "test"
        requests = 0

        def generate_json(self, _prompt: str) -> dict:
            self.requests += 1
            if self.requests <= 3:
                return {"questions": [{"id": task.id, "prompt": task.question.prompt}]}
            return {
                "reviews": [{"id": task.id, **ReviewResult(approved=True).model_dump()}]
            }

    client = Client()
    client.provider = provider
    with pytest.raises(RuntimeError, match=reason):
        _generate_item_transaction(
            task,
            client=client,
            subject="OCR A-level Computer Science",
            seed=137,
            policy=GenerationPolicy(),
            progress=None,
            accepted_prompts=[],
        )
    assert client.requests == 3


def test_calculation_enrichment_always_contains_explicit_method_guidance() -> None:
    paper = build_paper(RULES["paper_1"], SYLLABUS, 26080117)
    calculations = [
        question
        for section in paper.sections
        for option in section.options
        for question in option.questions
        if question.kind == "calculation"
    ]

    assert calculations
    assert all(
        question.authoring_context.get("preserve_prompt") is True
        and question.authoring_context.get("preserve_mark_scheme") is True
        for question in calculations
    )
    assert all(
        any(
            token in " ".join(question.mark_scheme).casefold()
            for token in ("working", "method", "substitution")
        )
        for question in calculations
        if question.marks >= 3
    )


def test_boolean_calculation_parts_are_distinct_and_topic_aligned() -> None:
    paper = build_paper(RULES["paper_1"], SYLLABUS, 26080117)
    group = paper.sections[4].options[0].questions
    calculations = [question for question in group if question.kind == "calculation"]

    assert [question.marks for question in calculations] == [1, 1, 2]
    assert len({question.prompt for question in calculations}) == 3
    assert all(
        any(operator in question.prompt for operator in (" OR ", " AND ", " XOR "))
        for question in calculations
    )


def test_data_representation_calculations_are_distinct_and_spec_aligned() -> None:
    paper = build_paper(RULES["paper_1"], SYLLABUS, 26080117)
    calculations = [
        question
        for question in paper.sections[3].options[0].questions
        if question.kind == "calculation"
    ]
    prompts = " ".join(question.prompt for question in calculations).casefold()

    assert [question.marks for question in calculations] == [1, 2, 3, 4, 2]
    assert len({question.prompt for question in calculations}) == len(calculations)
    assert "hexadecimal" in prompts
    assert "bitmap" in prompts
    assert "mono sound" in prompts
    assert "overflow" in prompts
    assert "normalised floating-point" in prompts


def test_fetch_decode_execute_questions_apply_distinct_case_evidence() -> None:
    paper = build_paper(RULES["paper_1"], SYLLABUS, 26080117)
    questions = [
        question
        for section in paper.sections
        for option in section.options
        for question in option.questions
        if "fetch-decode-execute cycle" in question.prompt.casefold()
    ]

    assert len(questions) >= 2
    assert len({question.prompt for question in questions}) == len(questions)
    assert all(
        question.authoring_context.get("preserve_prompt") is True
        and question.authoring_context.get("preserve_mark_scheme") is True
        for question in questions
    )


def test_maximum_length_programming_prompt_preserves_paper_two_page_count(
    tmp_path: Path,
) -> None:
    paper = build_paper(RULES["paper_2"], SYLLABUS, 26080118)
    question = paper.sections[5].options[0].questions[2]
    words = [
        "Develop",
        "pseudocode",
        "that",
        "finds",
        "one",
        "appointment",
        "by",
        "its",
        "identifier,",
        "validates",
        "every",
        "input,",
        "handles",
        "a",
        "missing",
        "record",
        "safely,",
        "and",
        "labels",
        "all",
        "variables",
        "consistently.",
        "Include",
        "selection,",
        "iteration,",
        "a",
        "suitable",
        "data",
        "structure,",
        "and",
        "brief",
        "comments",
        "that",
        "explain",
        "the",
        "important",
        "design",
        "decisions",
        "for",
        "the",
        "medical",
        "appointment",
        "service",
        "when",
        "implemented.",
    ]
    assert len(words) == 45
    paper.sections[5].options[0].questions[2] = question.model_copy(
        update={"prompt": " ".join(words)}
    )

    output = tmp_path / "paper.pdf"
    render_question_paper(paper, output)
    document = fitz.open(output)
    try:
        assert len(document) == 32
        assert "Question 7" in document[15].get_text()
    finally:
        document.close()


@pytest.mark.parametrize(
    ("paper", "seed"), [("paper_1", 26080113), ("paper_2", 26080114)]
)
def test_wrapped_prompt_marks_follow_the_last_line(tmp_path, paper, seed):
    from Backend.Core import pdf
    from Backend.Core.pdf_validation import _reading_order_score

    path = tmp_path / "questions.pdf"
    render_question_paper(build_paper(RULES[paper], SYLLABUS, seed), path)
    with pdf.open(path) as document:
        for number, page in enumerate(document, 1):
            assert _reading_order_score(page) >= 0.95, number


def test_memory_read_requires_correct_address_and_data_directions():
    paper = build_paper(RULES["paper_1"], SYLLABUS, 137, mode="live")
    item = paper.sections[0].options[0].questions[0]
    assert "location 42" in item.prompt and "holds 17" in item.prompt
    address, data, request, write = [
        p.text for p in item.structured_mark_scheme if p.marks
    ]
    assert "42 from the processor to memory" in address
    assert "17 from memory to the processor" in data
    assert "control bus" in request and "memory-read" in request
    assert "write" in write and "reverses" in write


def test_live_trace_awards_whole_iteration_groups_and_output_separately():
    paper = build_paper(RULES["paper_1"], SYLLABUS, 26094613, mode="live")
    question = paper.sections[0].options[0].questions[3]
    rows = question.structured_mark_scheme
    awarded = [row for row in rows if row.marks]
    assert [row.marks for row in awarded] == [1, 1, 1]
    assert awarded[-1].text == "Final output: 64."
    indices = [
        int(index) for row in awarded[:-1] for index in re.findall(r"\d+", row.text)
    ]
    assert indices == list(
        range(1, len(question.authoring_context["cs_input_contract"]["values"]) + 1)
    )
    assert all(
        row.credit_type == "answer" and not row.marks for row in rows[: len(indices)]
    )


@pytest.mark.parametrize("section", [0, 7])
def test_live_trace_review_checks_printed_code_and_array(section):
    from Backend.Core.assessment_prompts import task_source

    paper = build_paper(RULES["paper_1"], SYLLABUS, 26080113, mode="live")
    tasks = _tasks(paper, {t.id: t for t in SYLLABUS.topics})
    trace = next(
        task
        for task in tasks
        if task.key[0] == section and task.question.kind == "trace"
    )
    assert trace.question.topic_id == "systems-4"
    code, array = task_source(trace)["evidence"]
    assert code["text"] == trace.option.stimulus[1]
    assert f"values[0] = {trace.option.chart_values[0]:.0f}" in array["text"]
    trace.option.chart_values[0] += 1
    with pytest.raises(ValueError, match="printed code or array"):
        task_source(trace)
