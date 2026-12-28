"""The independent SQL solver sees exactly the printed source and selected task."""

import json
from copy import deepcopy

import pytest
from cspapergen import ollama_client as editor
from cspapergen.generator import build_topic_question_bank
from cspapergen.syllabus import load_syllabus
from cspapergen.topic_bank import build_reference_bank_questions

from Backend.Core.assessment_contracts import EvidenceRecord
from Backend.Core.json_io import read_json_object, same_json


@pytest.mark.parametrize(
    ("a", "b", "matches"),
    [
        (True, 1, False),
        (False, 0, False),
        (1, 1.0, False),
        ([1, 2], [2, 1], False),
        ({"p": 1, "q": [True]}, {"q": [True], "p": 1}, True),
        ({"p": 1, "q": [True]}, {"q": [1], "p": 1}, False),
    ],
)
def test_json_comparison_preserves_wire_types(a, b, matches):
    assert same_json(a, b) is matches


def test_nonfinite_evidence_never_matches_even_itself():
    payload = {"amount": float("nan")}
    with pytest.raises(ValueError):
        same_json(payload, payload)


def test_read_json_object_rejects_arrays(tmp_path):
    path = tmp_path / "evidence.json"
    path.write_text("[]")
    with pytest.raises(ValueError, match="JSON object"):
        read_json_object(path)


@pytest.fixture
def question():
    return build_topic_question_bank(
        load_syllabus(), topic_id="4.10", seed=26080111
    ).questions[0]


@pytest.mark.parametrize(
    "fault",
    [
        "no_source",
        "bad_json",
        "duplicate",
        "scalar",
        "wrong_identity",
        "typed_table",
        "unbound",
        "schema",
        "no_context",
        "digest",
        "intent_type",
        "intent",
        "private",
    ],
)
def test_solver_rejects_substituted_source_and_answer_contract(question, fault):
    projection = editor._part_solver_projection(question, question.parts[0])
    assert projection.sql_intent_id == "2"
    item = deepcopy(projection.item)
    context = item["authoring_context"]
    contract = projection.sql_contract
    source = item["stimulus"]
    if fault == "scalar":
        source = item["stimulus"] = None
    if fault == "wrong_identity":
        source["source_id"] = "other"
    if fault == "typed_table":
        source["sql_contract"]["tables"][0]["columns"][0]["nullable"] = 0
    if fault == "schema":
        source["code"] = "different printed data"
    if fault == "no_context":
        del item["authoring_context"]
    if fault == "digest":
        context["sql_source_intent_sha256"] = "stale"
    if fault == "intent_type":
        context["sql_answer_contract"]["tables"][0]["columns"][0]["nullable"] = 0
    if fault == "intent":
        context["sql_answer_contract"] = {}
    if fault == "private":
        context["sql_answer_contract"]["canonical_solution"] = "answer"
    text = json.dumps(source)
    if fault == "unbound":
        source["sql_contract"]["tables"][0]["columns"][0]["nullable"] = 0
    if fault == "bad_json":
        text = "{"
    if fault == "duplicate":
        text = '{"source_id":"other",' + text[1:]
    evidence = (
        ()
        if fault == "no_source"
        else (EvidenceRecord(id=contract.source_id, text=text),)
    )
    with pytest.raises(ValueError, match="SQL"):
        editor._validate_sql_solver_projection(
            item, evidence, contract, projection.sql_intent_id
        )


@pytest.mark.parametrize("fault", ["missing", "wrong_style", "different_projection"])
def test_invalid_public_sql_evidence_fails_before_solving(question, monkeypatch, fault):
    part = question.parts[0]
    if fault == "missing":
        question.stimulus = None
    elif fault == "wrong_style":
        question.style_id = "data_structures_stack_queue"
    else:
        monkeypatch.setattr(editor, "aqa_cs_solver_item", lambda *_: {"stimulus": {}})
    with pytest.raises(ValueError, match="SQL"):
        editor._part_solver_projection(question, part)


@pytest.mark.parametrize(
    "change",
    ["extra_select", "no_select", "broken_insert", "wrong_insert", "wrong_intent"],
)
def test_mark_scheme_requires_a_single_correct_exemplar(question, change):
    part = question.parts[int(change.endswith("insert"))]
    contract = question.stimulus.sql_contract
    if change == "extra_select":
        part.marking.accept *= 2
    elif change == "no_select":
        part.marking.accept = []
    elif change == "broken_insert":
        part.marking.points.pop()
    elif change == "wrong_insert":
        part.marking.points[1] = "VALUES (0) used in matching order;"
    else:
        contract.intents["2"] = contract.intents["3"]
    with pytest.raises(ValueError, match="printed SQL"):
        editor._check_sql_marking(part, contract, part.sql_intent_id)


def test_no_unsupported_topic_fallback():
    with pytest.raises(ValueError, match="No reviewed bank"):
        build_reference_bank_questions("4.99", None)


@pytest.mark.parametrize(
    "field",
    [
        "number",
        "topic_id",
        "style_id",
        "title",
        "part_count",
        "marks",
        "reference",
        "credit",
    ],
)
def test_authored_checkpoint_preserves_question_identity_and_contract(field):
    from tests.test_aqa_cs_checkpoint_admission import COMMON, STEM, fixture

    original = fixture()[1].questions[0]
    original.parts[0].open_credit_contract = {"locked": True}
    candidate = editor._merge_question(
        original, {"stem": STEM, "parts": [{"label": "1", "prompt": COMMON}]}
    )
    editor._validate_ai_question(original, candidate)
    if field == "number":
        candidate.number += 1
    elif field == "part_count":
        candidate.parts.pop()
    elif field == "marks":
        candidate.parts[0].marks += 1
    elif field == "reference":
        candidate.parts[0].open_credit_contract["locked"] = 1
    elif field == "credit":
        candidate.parts[0].marking.points = []
    else:
        setattr(candidate, field, "wrong identity")
    with pytest.raises(ValueError, match=r"immutable|part count"):
        editor._validate_ai_question(original, candidate)


def test_scenario_only_cannot_change_the_task_on_resume():
    from tests.test_aqa_cs_checkpoint_admission import fixture

    original = fixture()[1].questions[0]
    original.stem = (
        "A library employs 25 people to maintain its central borrowing database."
    )
    original.parts = [
        original.parts[0].model_copy(
            deep=True, update={"label": str(i), "prompt": f"Explain risk {i}."}
        )
        for i in range(1, 4)
    ]
    assert editor._uses_scenario_only_generation(original)
    proposed = (
        "A regional cinema is introducing contactless ticket sales at 25 locations."
    )
    candidate = editor._merge_question(original, {"stem": proposed})
    editor._validate_ai_question(original, candidate)
    candidate.parts[1].prompt = "Describe a network with 2 routers."
    with pytest.raises(ValueError, match="immutable"):
        editor._validate_ai_question(original, candidate)


def test_part_numbers_cannot_move_into_the_stem_on_resume():
    from tests.test_aqa_cs_checkpoint_admission import COMMON, STEM, fixture

    original = fixture()[1].questions[0]
    original.parts = original.parts[:1]
    original.parts[0].prompt = "State the risks for 25 clients."
    candidate = original.model_copy(
        deep=True, update={"stem": STEM + " It has 25 employees."}
    )
    candidate.parts[0].prompt = COMMON
    with pytest.raises(ValueError, match="numeric quantity"):
        editor._validate_ai_question(original, candidate)


@pytest.mark.parametrize("choice", ["A", "B", "unclear", "altered", "empty"])
def test_partial_application_requires_both_correct_credit_and_review(choice):
    syllabus = load_syllabus()
    q = build_topic_question_bank(syllabus, topic_id="4.12", seed=26080112).questions[
        -1
    ]
    part = q.parts[2]
    q.parts = [] if choice == "empty" else [part]
    if choice == "altered":
        part.marking.points[0] = "Give both marks for naming either function."

    class Reviewer:
        def generate_request(self, request):
            assert choice not in ("altered", "empty")
            assert part.prompt in request.prompt and request.operation == "review"
            return {"choice": choice}

    def review():
        return editor._review_fixed_parts(
            Reviewer(),
            q,
            editor._compact_editor_view(q),
            syllabus.get_topic(q.topic_id),
            None,
        )

    if choice == "A":
        assert review().approved
    else:
        with pytest.raises(
            ValueError, match=r"credit changed|second-pass|at least one"
        ):
            review()


@pytest.mark.parametrize("index", [0, 900])
def test_paper_review_cannot_rewrite_or_invent_fixed_parts(index):
    syllabus = load_syllabus()
    bank = build_topic_question_bank(syllabus, topic_id="4.2", seed=1)
    with pytest.raises(ValueError, match=r"cannot rewrite|could not locate"):
        editor.repair_aqa_cs_question(
            bank,
            bank,
            syllabus,
            "bank-4.2",
            object(),
            None,
            f"bank-4.2@questions.{index}.parts.0",
            (),
        )


def test_sql_context_without_a_query_still_requires_the_printed_source(
    question, monkeypatch
):
    part = next(p for p in question.parts if not p.sql_intent_id)
    assert editor._part_solver_projection(question, part).evidence
    monkeypatch.setattr(editor, "aqa_cs_solver_item", lambda *_: {"stimulus": {}})
    with pytest.raises(ValueError, match="public SQL evidence"):
        editor._part_solver_projection(question, part)
