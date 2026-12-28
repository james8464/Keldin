"""Essay provenance, source projection and OCR examiner-credit boundaries."""

import json
from dataclasses import replace

import pytest
from reportlab.pdfgen.canvas import Canvas

from Backend.Core import assessment_prompts as prompts
from Backend.Core import ocr_scheme_content as scheme
from Backend.Core.assessment_package import _extract_items
from Backend.Core.layout_master import LayoutConformanceError
from Backend.Core.model_review import ReviewResult
from Backend.Core.subjects.essay import EssaySubjectPlugin
from tests.test_assessment_checkpoints import paper_fixture

ITEM = {
    "question": "Assess the impact.",
    "answer": "A causal explanation.",
    "marks": 12,
    "level_policy_id": "bands",
}
HISTORY = EssaySubjectPlugin("history")


@pytest.mark.parametrize(
    "years,valid",
    [
        (["999", "1000"], True),
        (["1000", "999"], False),
        (["-44", "-20", "30"], True),
        (["1066-10-14", "1086-01-01"], True),
        (["1086-01-01", "1066-10-14"], False),
        ([1914, 1918], True),
        ([True, 1900], False),
        ([1914, "1918"], False),
    ],
)
def test_history_compares_numeric_years_and_preserves_iso_dates(years, valid):
    assert HISTORY.validate_item(dict(ITEM, chronology=years)).passed is valid


def test_essay_solve_requires_valid_source_and_calibrates_marks():
    assert not HISTORY.validate_item(None).passed
    assert HISTORY.solve(ITEM) == ITEM["answer"]
    with pytest.raises(ValueError, match="unsupported rights"):
        HISTORY.solve(
            dict(
                ITEM,
                interpretation="Text",
                source_provenance=dict(
                    source_id="record", rights_basis="unknown", verification_hash="hash"
                ),
            )
        )
    assert HISTORY.calibration_features(ITEM) == {
        "subject": "history",
        "command": "unknown",
        "level_policy": "bands",
        "marks": 12.0,
    }
    assert HISTORY.calibration_features(None)["marks"] == 0


@pytest.mark.parametrize(
    "subject,kind",
    [
        ("history", "timeline"),
        ("sociology", "source-panel"),
        ("geography", "map"),
        ("psychology", "distribution"),
        ("english-literature", "text-comparison"),
    ],
)
def test_visual_kind_is_scoped_and_rejects_non_strings(subject, kind):
    plugin = EssaySubjectPlugin(subject)
    assert plugin.render_visual({"kind": kind}) == {"kind": kind}
    for invalid in (None, {}, {"kind": []}, {"kind": "unsupported"}):
        with pytest.raises(ValueError, match="unsupported"):
            plugin.render_visual(invalid)


@pytest.mark.parametrize(
    "levels,valid",
    [
        (["Causal explanation"], True),
        ([{"level": 1, "descriptor": "A link."}], True),
        ({"1": "A link."}, True),
        ({"descriptor": "A link."}, True),
        ("A link.", True),
        (True, False),
        ([], False),
        ([" "], False),
        ([{"level": 1}], False),
        ([{"descriptor": " "}], False),
    ],
)
def test_essay_credit_requires_usable_level_descriptors(levels, valid):
    marking = {
        "indicative_content": ["A valid reason"],
        "levels": levels,
        "level_policy_id": "bands",
    }
    assert HISTORY.validate_scheme(ITEM, marking).passed is valid


def test_invalid_essay_schemes_report_the_failure():
    assert not HISTORY.validate_scheme(ITEM, None).passed
    result = HISTORY.validate_scheme({"marks": True}, {"indicative_content": "Content"})
    assert result.diagnostics == ("marks must be a positive integer",)
    result = HISTORY.validate_scheme(
        ITEM,
        {"indicative_content": "Content", "levels": ["A"], "level_policy_id": "wrong"},
    )
    assert result.diagnostics == ("mark scheme level policy does not match the item",)


def _ocr_files(tmp_path, change):
    question = {
        "number": "1(a)",
        "prompt": "State the effect.",
        "marks": 1,
        "mark_scheme": ["Rising prices."],
        "structured_mark_scheme": [
            dict(
                text="Rising prices.",
                do_not_accept=["Rising prices."],
                ignore=["A generic claim."],
            )
        ],
    }
    questions = [question]
    blueprint = {"sections": [{"options": [{"questions": questions}]}]}
    if change == "duplicate":
        questions.append(dict(question))
    if change == "no_credit":
        question.update(mark_scheme=[], structured_mark_scheme=[])
    if change == "extra":
        blueprint["other"] = dict(question, number="1(b)")
    items = _extract_items(blueprint, subject="economics_ocr", paper_number="1")
    package = tmp_path / "paper.json"
    package.write_text(
        json.dumps(
            dict(
                blueprint=blueprint,
                paper="1",
                subject="economics_ocr",
                items=[] if change == "mismatch" else items,
            )
        )
    )
    path = tmp_path / "scheme.pdf"
    pdf = Canvas(str(path))
    portrait = (595, 842)
    landscape = (842, 595)
    for index in range(10):
        pdf.setPageSize(portrait if index < 2 else landscape)
        pdf.drawString(50, 500, f"General marking instructions {index}")
        pdf.showPage()
    if change != "short":
        pdf.setPageSize(portrait if change == "orientation" else landscape)
        pdf.drawString(48, 510, "1(a)")
        if change != "negative_only":
            pdf.drawString(122, 510, "Rising")
            pdf.drawString(122, 493, "prices.")
        pdf.drawString(470, 510, "Do not accept: Rising")
        pdf.drawString(470, 493, "prices.")
        if change != "missing_ignore":
            pdf.drawString(470, 475, "Ignore: A generic claim.")
        pdf.showPage()
    extras = {
        "objective": ["Assessment objectives"],
        "objectives": ["Assessment objectives A", "Assessment objectives B"],
        "diagram": ["Question 1(a) diagram guidance"],
        "diagram_wrong": ["Question 2 diagram guidance"],
        "diagram_repeat": [
            "Question 1(a) diagram guidance A",
            "Question 1(a) diagram guidance B",
        ],
    }
    for title in extras.get(change, []):
        pdf.drawString(180, 490, title)
        pdf.showPage()
    pdf.setPageSize(portrait)
    pdf.drawString(
        45,
        700,
        "Independent practice material from no examination board"
        if change != "final"
        else "End",
    )
    pdf.save()
    return path, package


@pytest.mark.parametrize(
    "change,reason",
    [
        ("short", "front matter"),
        ("orientation", "remain landscape"),
        ("duplicate", "duplicate assessed"),
        ("extra", "omits assessed questions"),
        ("mismatch", "matching assessed items"),
        ("no_credit", "no assessed credit"),
        ("final", "invalid final"),
        ("objectives", "duplicate objective"),
        ("diagram_repeat", "repeated diagram"),
        ("diagram_wrong", "unassessed"),
        ("negative_only", "truncates marking"),
        ("missing_ignore", "truncates marking"),
    ],
)
def test_ocr_scheme_checks_ownership_and_excludes_denied_credit(
    tmp_path, change, reason
):
    path, package = _ocr_files(tmp_path, change)
    with pytest.raises(LayoutConformanceError, match=reason):
        scheme.verify_ocr_scheme_content(path, package, paper="1", reference_count=30)


@pytest.mark.parametrize("appendix", ["diagram", "objective"])
def test_ocr_preserves_wrapped_answers_and_exclusions(tmp_path, appendix):
    path, package = _ocr_files(tmp_path, appendix)
    report = scheme.verify_ocr_scheme_content(
        path, package, paper="1", reference_count=30
    )
    assert report["checked_credit_statements"] == 3
    assert report["actual_page_count"] == 13


def test_ocr_credit_requires_package_and_nonblank_credit(tmp_path):
    assert not scheme._contains_credit("value", " ")
    with pytest.raises(LayoutConformanceError, match="requires its assessment"):
        scheme.verify_ocr_scheme_content(
            tmp_path / "paper.pdf", None, paper="1", reference_count=30
        )


@pytest.fixture
def task():
    paper, _, topics = paper_fixture()
    option = paper.sections[0].options[0]
    return prompts.AssessmentPromptTask(
        (0, 0, 0), option.questions[0], option, topics[0], paper.paper_code
    )


def _task(task, code, **fields):
    question = task.question.model_copy(update=fields)
    return replace(
        task,
        paper_code=code,
        question=question,
        option=task.option.model_copy(update={"questions": [question]}),
    )


def test_repair_prompt_preserves_unstructured_credit(task):
    text = prompts.repair_prompt(
        task,
        task.question,
        ReviewResult(approved=False, source_issues=["Clarify the link."]),
        subject="Economics",
        seed=3,
        attempt=2,
        compact=True,
    )
    draft = json.loads(text.split("REPAIR_DATA=")[1])["candidate"]
    assert draft["mark_scheme"] == task.question.mark_scheme


def test_authoring_prompt_discloses_stem_constraints():
    data = dict(
        kind="multiple_choice",
        demand_target=None,
        mark_scheme_locked=True,
        public_stem_constraints=["Use a percentage."],
    )
    text = prompts._compact_authoring_prompt(
        data, subject="Business", seed=1, attempt=2, previous_failure=""
    )
    assert "Use the disclosed stem grammar" in text
    assert json.loads(text.split("BLUEPRINT_DATA=")[1]) == [data]


def test_compact_stems_require_consistent_numbers_and_a_printed_case(task):
    point = "Data structures"
    task.topic.points = [point]
    question = _task(
        task,
        "H446/02",
        kind="short_answer",
        prompt="State 3 advantages.",
        command_word="State",
        marks=2,
        authoring_context={
            "task_operation": "retrieve",
            "authoring_syllabus_point": point,
            "max_prompt_words": 18,
        },
    )
    assert prompts.compact_recall_stem_prompt(question, "") is None
    case = _task(
        task,
        "H446/01",
        kind="extended_response",
        authoring_context={
            "task_operation": "judge",
            "preserve_mark_scheme": True,
            "max_prompt_words": 60,
        },
    )
    assert prompts.compact_ocr_discussion_prompt(case, "") is None


def test_review_without_a_programming_point_keeps_the_task_contract(task):
    recall = _task(task, "H446/02", kind="short_answer")
    assert prompts._review_task_contract(
        recall, recall.question
    ) == prompts.semantic_task_contract(recall)


@pytest.mark.parametrize(
    "case,reason",
    [
        ("economics", "percentage change"),
        ("boundary", "strict-threshold code"),
        ("business", "printed Extract 1"),
    ],
)
def test_specialist_projection_requires_printed_operands(task, case, reason):
    if case == "economics":
        changed = _task(task, "7136/1", rule_id="calculation")
    elif case == "boundary":
        changed = _task(task, "H446/02", prompt=prompts.OCR_BOUNDARY_PROMPT)
    else:
        changed = _task(
            task,
            "7132/2",
            source_references=["Extract 1"],
            authoring_context={
                "preserve_mark_scheme": True,
                prompts.BUSINESS_CASE_SOURCE_REVISION: next(
                    iter(prompts.BUSINESS_PAPER_TWO_BOUND_CASE_REVISIONS)
                ),
            },
        )
    with pytest.raises(ValueError, match=reason):
        prompts.task_source(changed)


def _figure():
    return {"number": "1.1", "labels": ["Year"], "series": [{"values": [5]}]}


@pytest.mark.parametrize(
    "override,reason",
    [
        ({"number": True}, "Invalid printed"),
        ({"labels": []}, "Missing printed"),
        ({"series": [{"values": []}]}, "do not match"),
    ],
)
def test_figure_cannot_publish_invalid_labels_or_missing_values(task, override, reason):
    with pytest.raises(ValueError, match=reason):
        prompts._printed_figure_text({**_figure(), **override}, task.option)


@pytest.mark.parametrize("kind", ["figure", "table"])
def test_context_evidence_cannot_override_printed_values(task, kind):
    table = {"number": 1, "headings": ["Year"], "rows": [[5]]}
    identifier = "Figure 1.1" if kind == "figure" else "Table 1"
    context = {
        kind: _figure() if kind == "figure" else table,
        "assessment_contract": {
            "evidence": [{"id": identifier, "text": "Different figures."}]
        },
    }
    changed = _task(
        task, "TEST/1", source_references=[identifier], authoring_context=context
    )
    assert prompts.question_uses_option_source(changed)
    with pytest.raises(ValueError, match="Conflicting candidate-visible evidence"):
        prompts.task_source(changed)


def test_bound_extract_rejects_external_contract_evidence(task):
    questions = []
    for number, slot in enumerate((1, 1, 1, 2, 2, 2, 3, 3), 31):
        identifier = f"Extract {slot}"
        context = {
            "bound_extract_id": identifier,
            "extract_text": f"{identifier}: Case",
            "figure": _figure(),
            "assessment_contract": {
                "evidence": [{"id": "Extract 1", "text": "Incorrect source."}]
            },
        }
        questions.append(
            task.question.model_copy(
                update={
                    "number": str(number),
                    "authoring_context": context,
                    "source_references": [identifier],
                }
            )
        )
    option = task.option.model_copy(
        update={
            "questions": questions,
            "stimulus": [f"Extract {i}: Case" for i in (1, 2, 3)],
        }
    )
    changed = replace(task, question=questions[0], option=option, paper_code="H460/03")
    with pytest.raises(ValueError, match="Conflicting candidate-visible evidence"):
        prompts.task_source(changed)


@pytest.mark.parametrize("directive", ["Do not accept", "Ignore"])
def test_exclusions_do_not_supply_missing_credit_or_merge_unrelated_lines(directive):
    point = "Rising prices."
    text = f"Rising\n{directive}: Rising\nprices.\nprices."
    assert scheme._contains_credit(text, point, directive)
    stripped = scheme._without_exclusions(text, [(point, directive)])
    assert not scheme._contains_credit(stripped, point)
    assert not scheme._contains_credit(
        scheme._without_exclusions(f"{directive}: {point}", []), point
    )
    assert scheme._contains_credit(
        scheme._without_exclusions(f"Allow: {point}", []), point, "Allow"
    )


def test_history_rejects_non_list_calendar():
    assert not HISTORY.validate_item(dict(ITEM, chronology="1000")).passed
