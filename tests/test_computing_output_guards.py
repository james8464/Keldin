"""AQA solver, credit and local notes admission using generated source material."""

import re
import sys
from unittest.mock import Mock

import pytest
from cspapergen import notes
from cspapergen.generator import build_paper2_blueprint, build_topic_question_bank
from cspapergen.models import candidate_stimulus_data
from cspapergen.ollama_client import _part_solver_item
from cspapergen.syllabus import load_syllabus
from reportlab.pdfgen.canvas import Canvas

from Backend.Core import computer_science_authoring as author
from Backend.Core.computer_science_audit import audit_computer_science_blueprint
from Backend.Core.model_review import ReviewResult
from Backend.Core.subjects import aqa_functional_bank as functions
from Backend.Core.subjects import aqa_media_contracts as media
from Backend.Core.subjects import aqa_program_analysis as analysis


def test_note_excerpt_and_cross_block_keyword(tmp_path):
    def context(title, limit=8):
        return notes.note_context_for_topic("4.5", title, tmp_path, limit)

    assert context("Absent") == ""
    text = tmp_path / "text"
    text.mkdir()
    (text / "unmatched.txt").write_text("a" * 8188 + "NeTwOrK")
    assert context("network layer") == "a" * 8
    assert context("missing") == ""
    assert context(" ") == ""
    (text / "5.topic.txt").write_text("short excerpt")
    assert context("title", 0) == ""
    assert context("title") == "short ex"


@pytest.mark.parametrize("child", [".", "text", "raw"])
def test_cache_refuses_linked_directories(tmp_path, child):
    private = tmp_path / "private"
    private.mkdir()
    (private / "5.topic.txt").write_text("unrelated")
    cache = tmp_path / "cache"
    if child != ".":
        cache.mkdir()
    (cache / child).symlink_to(private, target_is_directory=True)
    with pytest.raises(OSError, match="symbolic link"):
        notes.cache_notes(tmp_path / "missing", cache)
    if child == "text":
        with pytest.raises(OSError, match="symbolic link"):
            notes.note_context_for_topic("4.5", "title", cache)


def test_bundled_notes_refresh_linked_text_without_mutating_target(
    tmp_path, monkeypatch
):
    source = tmp_path / "input"
    source.mkdir()
    cache = tmp_path / "cache"
    pdf = source / "5.topic.pdf"
    canvas = Canvas(str(pdf))
    canvas.drawString(100, 600, "Visible context")
    canvas.save()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(notes.subprocess, "run", Mock(side_effect=AssertionError))
    assert notes.cache_notes(source, cache).text_count == 1
    text = cache / "text" / "5.topic.txt"
    outside = tmp_path / "outside"
    outside.write_text("unrelated")
    text.unlink()
    text.symlink_to(outside)
    assert notes.cache_notes(source, cache).text_count == 1
    assert outside.read_text() == "unrelated"
    assert not text.is_symlink()
    assert (
        notes.note_context_for_topic("4.5", "title", cache).strip() == "Visible context"
    )


@pytest.fixture
def paper():
    return build_paper2_blueprint(load_syllabus(), seed=42)


def question(paper, style):
    return next(q for q in paper.questions if q.style_id == style)


@pytest.mark.parametrize(
    "case,error",
    [
        ("options", "selection count"),
        ("code", "calibrated objective"),
        ("allocation", "per-item objective"),
        ("timing", "item timing"),
        ("total", "do not reconcile"),
        ("budget", "objective budget"),
    ],
)
def test_audit_fails_on_inconsistent_candidate_work(paper, case, error):
    raw = paper.model_dump(mode="json")
    part = raw["questions"][0]["parts"][0]
    if case == "options":
        raw["sections"] = [dict(options=[dict(questions=[])] * 2)]
    elif case == "code":
        raw["paper_code"] = "unknown"
    elif case == "allocation":
        part["assessment_objectives"] = {"AO1": True}
    elif case == "timing":
        part["expected_minutes"] = True
    elif case == "total":
        raw["questions"].pop()
    else:
        part["assessment_objectives"] = {"AO2": part["marks"]}
    with pytest.raises(ValueError, match=error):
        audit_computer_science_blueprint(raw)


def test_review_provenance_inconsistent_with_source(paper):
    q = paper.questions[0].model_dump(mode="json")
    q["reviewed_content_sha256"] = "x"
    with pytest.raises(ValueError, match="contradictory"):
        author.validate_question_review(q)
    q.update(author.reviewed_question_metadata(q, q, ReviewResult(approved=True)))
    q["reviewed_blueprint_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="immutable"):
        author.validate_question_review(q)


def test_solver_refuses_blank_prompt():
    with pytest.raises(ValueError, match="prompt"):
        author.aqa_cs_solver_item({}, {"prompt": " "}, {})


@pytest.mark.parametrize(
    "case,error",
    [
        ("intent", "unknown public intent"),
        ("source", "source identity"),
        ("render", "cannot be rendered"),
    ],
)
def test_sql_identity_and_render_admission(paper, monkeypatch, case, error):
    q = question(paper, "sql_normalisation")
    p = q.parts[2].model_dump(mode="json")
    source = candidate_stimulus_data(q.stimulus)
    if case == "intent":
        p["sql_intent_id"] = "missing"
    elif case == "source":
        source["source_id"] = "different"
    else:
        monkeypatch.setattr(
            author, "render_sql_intent_prompt", Mock(side_effect=ValueError)
        )
    with pytest.raises(ValueError, match=error):
        author.aqa_cs_solver_item(q.model_dump(mode="json"), p, source)


def test_missing_functional_source():
    part = {
        "prompt": "Evaluate this.",
        "response_slots": [
            "filtered-values",
            "mapped-values",
            "total-values",
            "total-mapped",
        ],
    }
    with pytest.raises(ValueError, match="no candidate-visible code"):
        author.aqa_cs_solver_item(dict(style_id="functional_programming"), part, {})


@pytest.mark.parametrize(
    "style,fault,error",
    [
        ("boolean_simplification", "title", "printed expression"),
        ("boolean_simplification", "code", "bounded simplification"),
        ("boolean_simplification", "proof", "truth function"),
        ("assembly_program", "code", "bounded printed shift"),
    ],
)
def test_program_must_match_candidate_material(paper, monkeypatch, style, fault, error):
    q = question(paper, style)
    item = _part_solver_item(q, q.parts[0])
    if fault == "proof":
        monkeypatch.setattr(analysis, "_boolean_proof", lambda _: ["Result: B"])
    else:
        item["stimulus"][fault] = "invalid"
    with pytest.raises(ValueError, match=error):
        analysis.solve_program_analysis(item)


def test_credit_requires_valid_distinct_boolean_work_and_assembly_trace(paper):
    q = question(paper, "boolean_simplification")
    solution = analysis.solve_program_analysis(_part_solver_item(q, q.parts[0]))
    assert solution is not None
    steps = solution["steps"]
    points = q.parts[0].marking.points
    assert analysis.boolean_credit_matches(steps, points)
    assert not analysis.boolean_credit_matches([], points)
    assert not analysis.boolean_credit_matches(steps, [*points[:3], "incorrect"])
    assert not analysis.boolean_credit_matches(
        steps, ["1 mark: invalid gives X;", *points[1:]]
    )
    assert not analysis.boolean_credit_matches(steps, [points[0]] * 3 + [points[-1]])
    assert not analysis.boolean_credit_matches(
        steps, ["1 mark: invalid gives B;", *points[1:]]
    )
    assert not analysis.assembly_credit_matches([], [])
    assert not analysis.assembly_credit_matches(["invalid"], [])


@pytest.mark.parametrize(
    "case,error",
    [
        ("headers", "quantity table"),
        ("row", "invalid row"),
        ("label", "unrecognised"),
        ("unit", "invalid value"),
        ("missing", "incomplete"),
        ("slots", "single result"),
    ],
)
def test_sound_quantity_table(paper, case, error):
    q = question(paper, "sound_sampling")
    item = _part_solver_item(q, q.parts[0])
    source = item["stimulus"]
    rows = source["rows"]
    if case == "headers":
        source["headers"] = []
    elif case == "row":
        rows[0] = []
    elif case == "label":
        rows.append(rows[0])
    elif case == "unit":
        rows[0][1] = "100 kHz"
    elif case == "missing":
        rows.pop()
    else:
        item["response_slots"] = []
    with pytest.raises(ValueError, match=error):
        media.solve_media_contract(item)


@pytest.mark.parametrize(
    "closed",
    [
        None,
        {"result": []},
        {"result": [1]},
        {"result": ["invalid"]},
        {"result": ["36 MiB"]},
    ],
)
def test_nyquist_credit_requires_matching_units(paper, closed):
    q = question(paper, "sound_sampling")
    part = q.parts[1]
    item = _part_solver_item(q, part)
    assert media.solve_media_contract({**item, "subject": "other"}) is None
    solved = media.solve_media_contract(item)
    assert solved is not None
    scope = solved["verified_scope"]
    values = solved["numeric_results"]
    points = part.marking.points
    assert media.media_credit_matches(scope, values, points, {"result": ["36 kHz"]})
    assert not media.media_credit_matches(scope, values, [], closed)
    assert not media.media_credit_matches(scope, values, points, closed)


def functional_item(kind, code, prompt):
    return dict(
        kind=kind,
        subject="AQA Computer Science",
        stimulus=dict(kind="code", code=code),
        marks=1,
        prompt=prompt,
    )


def test_functional_tariff_and_slots_are_exact():
    item = functional_item(
        "functional_type_short",
        "f: Natural -> Integer",
        "Describe the co-domain of function f.",
    )
    result = functions.solve_aqa_functional_bank(item)
    assert result and "integers" in result["answer"]
    for marks in (True, 1.0, 2):
        assert functions.solve_aqa_functional_bank(dict(item, marks=marks)) is None
    item = functional_item(
        "functional_recursion",
        functions._SUM_CODE,
        "The result of fold (+) k [2,3] must equal total [2,1,3] where k is the initial accumulator. Deduce k. Write your answer as a call to total on a one-element list.",
    )
    assert (
        functions.solve_aqa_functional_bank(
            dict(item, response_slots=["result", "result"])
        )
        is None
    )


def test_recursive_inputs_must_preserve_the_printed_task():
    item = functional_item(
        "functional_recursion",
        functions._SUM_CODE,
        "Payments are positive and refunds negative. State the purpose of the function total when applied to this list of transactions.",
    )
    result = functions.solve_aqa_functional_bank(item)
    assert result and "net receipts" in result["answer"]
    assert functions.solve_aqa_functional_bank(dict(item, prompt="unknown")) is None
    bank = build_topic_question_bank(load_syllabus(), topic_id="4.12", seed=42)
    q = question(bank, "functional_recursion")

    for part, error in zip(
        q.parts[1:], ["three inputs", "two payments", "middle input"], strict=True
    ):
        item = _part_solver_item(q, part)
        item["prompt"] = re.sub(r"\[[^\]]+\]", "[1]", item["prompt"])
        with pytest.raises(ValueError, match=error):
            functions.solve_aqa_functional_bank(item)


def test_malformed_media_task_cannot_be_a_known_explanation():
    assert (
        media.solve_media_contract(
            {"subject": "AQA Computer Science", "kind": "sound_sampling", "prompt": []}
        )
        is None
    )


@pytest.mark.parametrize("seed", [0, 3, 4, 5, 10])
def test_all_supported_boolean_derivations_preserve_credit(seed):
    q = question(
        build_paper2_blueprint(load_syllabus(), seed=seed), "boolean_simplification"
    )
    part = q.parts[0]
    solved = analysis.solve_program_analysis(_part_solver_item(q, part))
    assert solved is not None
    assert analysis.boolean_credit_matches(solved["steps"], part.marking.points)


@pytest.mark.parametrize("style", ["sound_sampling", "bitmap_storage"])
def test_media_credit_enforces_two_decimal_places_and_known_scope(paper, style):
    q = question(paper, style)
    part = q.parts[0]
    result = media.solve_media_contract(_part_solver_item(q, part))
    assert result is not None
    scope = result["verified_scope"]
    values = result["numeric_results"]
    points = part.marking.points
    closed = part.marking.closed_answers
    assert media.media_credit_matches(scope, values, points, closed)
    assert not media.media_credit_matches(
        scope, values, points, {"result": [f"{values['bits'] / (8 * 1024**2)} MiB"]}
    )
    assert not media.media_credit_matches("unknown", values, points, closed)
