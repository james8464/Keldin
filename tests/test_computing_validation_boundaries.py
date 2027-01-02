"""Reject malformed AQA computing papers and ambiguous candidate evidence."""

import pytest
from cspapergen import validation
from cspapergen.generator import build_paper2_blueprint, build_topic_question_bank
from cspapergen.models import MultipleChoiceOption, Stimulus
from cspapergen.ollama_client import _part_solver_item
from cspapergen.syllabus import load_syllabus

from Backend.Core.subjects import aqa_sql_derivation as sql


@pytest.fixture(scope="module")
def syllabus():
    return load_syllabus()


@pytest.fixture
def paper(syllabus):
    return build_paper2_blueprint(syllabus, seed=42)


@pytest.mark.parametrize(
    "field,value,error",
    [
        ("duration_minutes", 0, "positive marks and duration"),
        ("assessment_kind", "quiz", "Unsupported assessment kind"),
        ("paper_number", "1", "number must match"),
        ("paper_code", "7517/3", "Paper code"),
        ("delivery_mode", "online", "Unsupported delivery mode"),
        ("delivery_mode", "on-screen", "Paper 2 must use written"),
        ("total_marks", 99, "Paper total"),
    ],
)
def test_paper_metadata(paper, syllabus, field, value, error):
    setattr(paper, field, value)
    with pytest.raises(ValueError, match=error):
        validation.validate_blueprint(paper, syllabus)


@pytest.mark.parametrize(
    "field,value,error",
    [
        ("paper_code", "7517/2", "document identity"),
        ("delivery_mode", "on-screen", "written delivery"),
        ("focus_topic_id", "4.99", "not in the syllabus"),
        ("focus_topic_id", "4.3", "outside its focus topic"),
        ("total_marks", 9, "between 10 and 60"),
        ("total_marks", 61, "between 10 and 60"),
        ("questions", [], "3 to 12 questions"),
    ],
)
def test_bank_metadata(syllabus, field, value, error):
    bank = build_topic_question_bank(syllabus, topic_id="4.2", seed=26080110)
    setattr(bank, field, value)
    with pytest.raises(ValueError, match=error):
        validation.validate_blueprint(bank, syllabus)


@pytest.mark.parametrize(
    "field,value,error",
    [
        ("number", 2, "Duplicate question number"),
        ("topic_id", "4.99", "unknown topic"),
        ("parts", [], "has no parts"),
        ("stimulus", Stimulus(kind="code", code="X" * 59), "too wide"),
    ],
)
def test_question_identity_and_layout(paper, syllabus, field, value, error):
    setattr(paper.questions[0], field, value)
    with pytest.raises(ValueError, match=error):
        validation.validate_blueprint(paper, syllabus)


@pytest.mark.parametrize(
    "field,value,error",
    [
        ("marking.points", ["Valid", " "], "no marking guidance"),
        ("expected_minutes", None, "timing must match"),
        ("assessment_objectives", {}, "matching each tariff"),
        ("label", " ", "part label"),
        ("label", "2", "part label"),
        ("prompt", "  ", "no prompt"),
        ("marking.points", ["One point", " ONE  POINT "], "repeats a marking point"),
        ("marking.points", ["One point"], "insufficient traceable"),
        ("marking.ao", " ", "no AO reference"),
        ("marking.assessment_objectives", {"AO2": 2}, "differs from the item"),
    ],
)
def test_item_and_mark_scheme(paper, syllabus, field, value, error):
    part = paper.questions[0].parts[0]
    target = part.marking if field.startswith("marking.") else part
    setattr(target, field.split(".")[-1], value)
    with pytest.raises(ValueError, match=error):
        validation.validate_blueprint(paper, syllabus)


@pytest.mark.parametrize(
    "labels,texts,answer,error",
    [
        ("ABC", ["1", "2", "3"], "A", "four options"),
        ("ABCC", ["1", "2", "3", "4"], "A", "must be A-D"),
        ("ABCD", ["1", "2", "3", "4"], "E", "no valid correct"),
        ("ABCD", ["1", "2", "3", " 1 "], "A", "distinct"),
        ("ABCD", ["1", "2", "3", " "], "A", "distinct"),
    ],
)
def test_multiple_choice(paper, syllabus, labels, texts, answer, error):
    part = paper.questions[0].parts[0]
    part.options = [
        MultipleChoiceOption(label=label, text=text)
        for label, text in zip(labels, texts, strict=True)
    ]
    part.correct_option = answer
    with pytest.raises(ValueError, match=error):
        validation.validate_blueprint(paper, syllabus)


@pytest.mark.parametrize(
    "style,prompt,points,error",
    [
        ("sound_sampling", "Calculate the size.", ["2 MiB"], "canonical final"),
        ("stored_program", "Describe storage.", ["Memory"], "cycle part"),
        ("truth_table_completion", "Evaluate A AND B.", ["0"], "symbolic"),
        ("fibonacci_recursion", "What is the result?", ["8"], "functional concepts"),
    ],
)
def test_question_specific_evidence(paper, style, prompt, points, error):
    question = paper.questions[0]
    question.style_id = style
    question.parts = question.parts[:1]
    question.parts[0].prompt = prompt
    question.parts[0].marking.points = points
    with pytest.raises(ValueError, match=error):
        validation._validate_verified_question_contract(question)


def test_fetch_cycle_requires_control_bus(paper):
    question = next(q for q in paper.questions if q.style_id == "stored_program")
    question.parts[1].marking.points = ["Address bus and data bus"]
    with pytest.raises(ValueError, match="all three buses"):
        validation._validate_verified_question_contract(question)


@pytest.fixture
def booking(paper):
    question = next(q for q in paper.questions if q.style_id == "sql_normalisation")
    return _part_solver_item(question, question.parts[1])


@pytest.mark.parametrize(
    "solver,prompt,error",
    [
        (sql.solve_sql_null_task, sql._NULL_TASK, "nullable Email"),
        (
            sql.solve_booking_statement,
            "Write one UPDATE statement that marks member 1105 as having attended session 38. Your statement must not change any other booking.",
            "composite booking key",
        ),
        (sql.solve_booking_rows, None, "original printed"),
    ],
)
def test_mismatched_printed_sql(booking, solver, prompt, error):
    booking["prompt"] = prompt or booking["prompt"]
    booking["response_slots"] = [] if prompt else booking["response_slots"]
    assert solver(booking)
    booking["stimulus"]["code"] += "\nExtra field"
    with pytest.raises(ValueError, match=error):
        solver(booking)


@pytest.mark.parametrize(
    "problem,error",
    [
        ("missing", "lack the required fields"),
        ("type", "invalid field types"),
        ("duplicate", "duplicate keys"),
        ("slots", "requested key slots"),
    ],
)
def test_booking_evidence(booking, problem, error):
    stimulus = booking["stimulus"]
    samples = stimulus["sql_contract"]["sample_tables"]
    rows = samples[0]["rows"]
    if problem == "missing":
        samples.clear()
    elif problem == "type":
        rows[0][2] = 1
    elif problem == "duplicate":
        rows.append(rows[0])
    else:
        booking["response_slots"] = []
    contract = sql.SQLSourceContract.model_validate(
        stimulus["sql_contract"], strict=True
    )
    stimulus["code"] = sql.render_sql_schema(contract)
    with pytest.raises(ValueError, match=error):
        sql.solve_booking_rows(booking)


@pytest.mark.parametrize("alternatives", [[], ["(2, 3)", "(3, 2)"], [23]])
def test_booking_credit_rejects_invalid_alternatives(alternatives):
    assert not sql.booking_credit_matches(
        sql.AQA_SQL_DELETE_ROW_SCOPE,
        {"removed-booking": "(2, 3)"},
        ["Removed booking: (2, 3)."],
        {"removed-booking": alternatives},
    )


@pytest.mark.parametrize(
    "prompt,scope,phrase",
    [
        (
            sql._REDUNDANT_ACTIVITY_TASK,
            sql.AQA_DATABASE_REDUNDANT_ACTIVITY_SCOPE,
            "without joining SESSION",
        ),
        (sql._BOOKING_KEY_TASK, sql.AQA_DATABASE_BOOKING_KEY_SCOPE, "BookingID"),
    ],
)
def test_relationships_require_visible_schema(prompt, scope, phrase):
    item = dict(
        kind="erd_keys",
        subject="AQA Computer Science",
        prompt=prompt,
        context=sql.AQA_BOOKING_STEM,
        stimulus={"code": sql._ERD_SCHEMA},
    )
    solution = sql.solve_booking_relationships(item)
    assert solution is not None
    assert solution["verified_scope"] == scope
    assert phrase in " ".join(solution["mark_points"])
    assert sql.solve_booking_relationships(dict(item, context="")) is None
    assert sql.solve_booking_relationships(dict(item, prompt="Explain.")) is None


def test_redundant_column_must_belong_to_named_parent():
    item = dict(
        kind="erd_keys",
        subject="AQA Computer Science",
        prompt="Describe one advantage and one disadvantage of an additional redundant Email field in BOOKING when SESSION already stores this value.",
        context=sql.AQA_BOOKING_STEM,
        stimulus={"code": sql._ERD_SCHEMA.replace("FullName", "FullName, Email")},
    )
    assert sql.solve_booking_relationships(item) is None


def test_workshop_context_and_lost_update():
    item = dict(
        kind="database_extended",
        subject="AQA Computer Science",
        prompt=sql._LOST_UPDATE_TASK,
    )
    result = sql.solve_workshop_database(item)
    assert result is not None
    assert result["verified_scope"] == sql.AQA_DATABASE_LOST_UPDATE_SCOPE
    assert "overwrites" in result["answer"]
    assert sql.solve_workshop_database(dict(item, prompt="Explain.")) is None
    item["prompt"] = (
        "Write a CREATE TABLE statement for WORKSHOP using the two workshop attributes described above. Choose its primary key, allow text up to 60 characters and add an integer Capacity."
    )
    with pytest.raises(ValueError, match="Missing workshop attributes"):
        sql.solve_workshop_database(item)


def test_full_paper_requires_enough_questions(paper, syllabus):
    paper.questions = paper.questions[:7]
    with pytest.raises(ValueError, match="full set"):
        validation.validate_blueprint(paper, syllabus)


def test_zero_tariff_even_when_timing_and_objectives_agree(paper, syllabus):
    part = paper.questions[0].parts[0]
    part.marks = 0
    part.expected_minutes = 0
    part.assessment_objectives = {"AO1": 0}
    part.marking.assessment_objectives = {"AO1": 0}
    with pytest.raises(ValueError, match="invalid marks"):
        validation.validate_blueprint(paper, syllabus)


def test_marks_must_reconcile_with_paper_total(paper, syllabus):
    paper.questions.pop()
    with pytest.raises(ValueError, match="Question marks total 94"):
        validation.validate_blueprint(paper, syllabus)


def test_unbalanced_assessment_objective_budget(paper, syllabus):
    part = paper.questions[0].parts[0]
    part.assessment_objectives = {"AO2": part.marks}
    part.marking.assessment_objectives = part.assessment_objectives.copy()
    with pytest.raises(ValueError, match="objective budget"):
        validation.validate_blueprint(paper, syllabus)


def test_paper_one_requires_screen_delivery(paper, syllabus):
    paper.paper_code = "7517/1"
    paper.paper_number = "1"
    with pytest.raises(ValueError, match="on-screen delivery"):
        validation.validate_blueprint(paper, syllabus)


def test_duplicate_prompt_ignores_case_and_spacing(paper, syllabus):
    first, second = paper.questions[0].parts[:2]
    second.prompt = first.prompt.upper().replace(" ", "   ")
    with pytest.raises(ValueError, match="duplicates another prompt"):
        validation.validate_blueprint(paper, syllabus)


def test_missing_delete_task(paper):
    question = next(q for q in paper.questions if q.style_id == "sql_normalisation")
    question.parts = [part for part in question.parts if "DELETE" not in part.prompt]
    with pytest.raises(ValueError, match=r"missing required SQL work.*DELETE"):
        validation._validate_verified_question_contract(question)


def test_valid_paper(paper, syllabus):
    validation.validate_blueprint(paper, syllabus)


def test_database_bank_includes_delete_error_analysis(syllabus):
    bank = build_topic_question_bank(syllabus, topic_id="4.10", seed=26080111)
    validation.validate_blueprint(bank, syllabus)
    question = next(q for q in bank.questions if q.style_id == "sql_normalisation")
    part = next(p for p in question.parts if "DELETE" in p.prompt)
    solution = sql.solve_booking_statement(_part_solver_item(question, part))
    assert solution is not None
    assert solution["verified_scope"] == sql.AQA_SQL_ANALYSE_DELETE_SCOPE
    assert len(solution["mark_points"]) == part.marks


def test_booking_count_depends_on_the_last_writer():
    item = dict(kind="database_extended", subject="AQA Computer Science")
    task = " Describe the lost update, giving the final and correct counts."
    current = (
        "Two concurrent users, A and B, both read 60 places remaining. A books 4 and B books 7. "
        "A saves the new count first, then B saves theirs."
    )
    previous = (
        "Two concurrent users both read 60 places remaining. One books 4 and the other books 7. "
        "Each saves a new count, in that order."
    )
    result = sql.solve_workshop_database(dict(item, prompt=current + task))
    assert result and "leaving 53 places" in result["answer"]
    assert "correct number remaining is 49" in result["answer"]
    assert sql.solve_workshop_database(dict(item, prompt=previous + task)) == result
    other_order = current.replace("first, then B", "last, after B")
    assert sql.solve_workshop_database(dict(item, prompt=other_order + task)) is None
