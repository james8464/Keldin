"""The mark scheme prints declared credit policy, never tariff-invented bands."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

import pymupdf
import pytest
from cspapergen.generator import build_paper1_blueprint, build_paper2_blueprint
from cspapergen.render_pdf import render_mark_scheme, render_question_paper
from cspapergen.syllabus import load_syllabus

from Backend.Core import assessment_package
from Backend.Core.open_credit import printed_credit_points
from Backend.Core.whole_paper_review import ReviewedPaper
from tests.support.fixtures import required


def normalise(value):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", value)).strip()


def rendered_text(blueprint, path):
    before = blueprint.model_dump_json()
    render_mark_scheme(blueprint, path)
    assert blueprint.model_dump_json() == before
    with pymupdf.open(path) as document:
        assert all(page.get_text().strip() for page in document)
        return normalise(" ".join(page.get_text() for page in document))


def assert_declared_credit(blueprint, text):
    for question in blueprint.questions:
        for part in question.parts:
            for point in printed_credit_points(part.marking.model_dump(mode="json")):
                assert normalise(point) in text
            for accepted in part.marking.accept:
                assert normalise(f"A. {accepted}") in text
            for rejected in part.marking.reject:
                assert normalise(f"R. {rejected}") in text
            for level in part.marking.levels:
                assert normalise(level) in text


@pytest.fixture(scope="module", params=[270100, 20, 123])
def point_scheme(request, tmp_path_factory):
    blueprint, _context = build_paper1_blueprint(load_syllabus(), seed=request.param)
    assert all(not part.marking.levels for q in blueprint.questions for part in q.parts)
    path = tmp_path_factory.mktemp(f"cs-point-policy-{request.param}") / "scheme.pdf"
    return blueprint, path, rendered_text(blueprint, path)


def test_point_only_scheme_does_not_invent_holistic_bands(point_scheme):
    _blueprint, _path, text = point_scheme
    assert "Mark range" not in text
    assert "Complete, logically structured solution" not in text
    assert "Level of response marking instructions" not in text
    assert "assessed holistically" not in text
    assert "Point-based marking instructions" in text


def test_all_declared_points_questions_marks_and_reference_solutions_survive(
    point_scheme,
):
    blueprint, _path, text = point_scheme
    assert [q.number for q in blueprint.questions] == list(range(1, 13))
    assert sum(part.marks for q in blueprint.questions for part in q.parts) == 100
    assert_declared_credit(blueprint, text)
    for number in (4, 9, 10, 11, 12):
        assert f"Question {number:02d}: Example Python 3 solution" in text
    assert text.count("Checking the solution") == 5
    assert text.count("Expected behaviour") == 5
    assert "Both means are 2 s." in text
    assert "No record is appended." in text
    assert "Show C with total 0 and no leader." in text
    assert "Completed adjacency matrix" in text
    assert "visited on entry" in text


@pytest.mark.parametrize("seed", [20, 123, 270100])
def test_recursive_call_credit_names_the_exact_arguments(seed, tmp_path):
    blueprint, _ = build_paper1_blueprint(load_syllabus(), seed=seed)
    question = next(q for q in blueprint.questions if q.number == 5)
    part = question.parts[0]
    start = int(required(re.search(r"for n = (\d+)", part.prompt)).group(1))
    calls = [f"value({start - 1})", f"value({start - 2})"]

    assert part.marks == 2
    assert part.marking.closed_answers == {
        "first-call-n": [str(start - 1)],
        "second-call-n": [str(start - 2)],
    }
    assert len(part.marking.points) == 2
    for point, call in zip(part.marking.points, calls, strict=True):
        assert call in point
    scheme = rendered_text(blueprint, tmp_path / "recursion-scheme.pdf")
    assert all(normalise(point) in scheme for point in part.marking.points)


def test_fsm_one_mark_checks_the_self_loop_without_printing_the_answer(tmp_path):
    blueprint, _ = build_paper1_blueprint(load_syllabus(), seed=270248)
    question = blueprint.questions[5]
    part = question.parts[3]
    assert part.marks == 1
    assert part.marking.assessment_objectives == {"AO1": 1}
    candidate = tmp_path / "fsm-subject.pdf"
    render_question_paper(blueprint, candidate)
    with pymupdf.open(candidate) as doc:
        page = next(page for page in doc if "S1 (accept)" in page.get_text())
        visible = normalise(page.get_text())
        assert "State what a self-loop does in a state-transition diagram." in visible
        assert "double circle" not in visible
        assert not any(normalise(point) in visible for point in part.marking.points)
    scheme = rendered_text(blueprint, tmp_path / "fsm-scheme.pdf")
    assert "Consumes the labelled input without changing the current state;" in scheme


def test_fsm_loops_are_connected_to_the_state_and_have_arrowheads(tmp_path):
    import math

    blueprint, _ = build_paper1_blueprint(load_syllabus(), seed=270248)
    candidate = tmp_path / "fsm-loops.pdf"
    render_question_paper(blueprint, candidate)
    with pymupdf.open(candidate) as doc:
        page = next(page for page in doc if "S1 (accept)" in page.get_text())
        drawings = page.get_drawings()
        commands = [item for path in drawings for item in path["items"]]
        centers = [
            (path["rect"].tl + path["rect"].br) / 2
            for path in drawings
            if path["rect"].width == pytest.approx(44)
            and path["rect"].height == pytest.approx(44)
            and all(item[0] == "c" for item in path["items"])
        ]
        loops = [
            item
            for item in commands
            if item[0] == "c"
            and item[1].y == pytest.approx(item[4].y)
            and item[2].y < item[1].y - 30
            and item[3].y < item[4].y - 30
        ]
        assert len(loops) == 2
        for _, start, _left, _right, end in loops:
            assert math.dist((start.x, start.y), (end.x, end.y)) == pytest.approx(28)
            assert any(
                start.distance_to(center) == pytest.approx(22, abs=0.01)
                and end.distance_to(center) == pytest.approx(22, abs=0.01)
                for center in centers
            )
            heads = [
                item
                for item in commands
                if item[0] == "l"
                and item[1].distance_to(end) < 0.01
                and item[1].distance_to(item[2]) == pytest.approx(8, abs=0.01)
            ]
            assert len(heads) == 2


def test_whole_paper_review_uses_published_marking_rows_not_unallocated_zeroes(
    tmp_path,
):
    blueprint, _ = build_paper1_blueprint(load_syllabus(), seed=270248)
    part = blueprint.questions[5].parts[7]
    part.marking.accept = ["A correctly described unconsumed suffix."]
    part.marking.reject = ["The prefix alone accepts the full input."]
    part.marking.credit_allocations = [
        {"criterion_id": "symbol", "marks": 1, "point_index": 1}
    ]
    family = {"subject": "computer_science", "paper_number": "1"}
    items = assessment_package.whole_paper_review_items(blueprint, **family)
    item = next(i for i in items if i.id.endswith("@questions.5.parts.7"))
    expected = [
        "All marks AO2",
        *printed_credit_points(part.marking.model_dump(mode="json")),
        "A. A correctly described unconsumed suffix.",
        "R. The prefix alone accepts the full input.",
    ]
    assert item.marks == 3
    assert item.mark_scheme.splitlines() == expected
    assert "(1 mark)" in item.mark_scheme
    printed = rendered_text(blueprint, tmp_path / "printed.pdf")
    assert all(normalise(row) in printed for row in expected)


def test_paper1_legacy_review_is_readable_but_cannot_certify_new_publication(
    tmp_path, monkeypatch
):
    import json

    monkeypatch.setattr(assessment_package, "_reference_demand_audit", lambda **_: None)
    monkeypatch.setattr(
        assessment_package, "validate_aqa_cs_reviews", lambda *_, **__: None
    )
    blueprint, _ = build_paper1_blueprint(load_syllabus(), seed=270248)
    family = {"subject": "computer_science", "paper_number": "1"}
    identity: dict[str, Any] = dict(
        **family, preview=False, provider="fixture", model="fixture"
    )
    legacy_policy = "whole-paper-review-v2"
    legacy = ReviewedPaper(
        assessment_package.whole_paper_review_items(
            blueprint, **family, policy=legacy_policy
        ),
        (),
    )
    current = ReviewedPaper(
        assessment_package.whole_paper_review_items(blueprint, **family), ()
    )
    path = tmp_path / "paper1.json"
    assessment_package.write_assessment_package(
        blueprint, path, **identity, whole_paper_review=current
    )
    assessment_package.validate_assessment_package(
        path, **identity, require_whole_paper_review=True
    )
    document = json.loads(path.read_text(encoding="utf-8"))
    document["whole_paper_review"] = legacy.receipt(policy=legacy_policy)
    path.write_text(json.dumps(document), encoding="utf-8")
    original = path.read_bytes()
    assessment_package.validate_assessment_package(path, **identity)
    assert path.read_bytes() == original
    with pytest.raises(ValueError, match="review evidence"):
        assessment_package.validate_assessment_package(
            path, **identity, require_whole_paper_review=True
        )


@pytest.mark.parametrize("paper", ["1", "2"])
def test_explicit_declared_levels_are_preserved_without_invented_bands(paper, tmp_path):
    syllabus = load_syllabus()
    blueprint = (
        build_paper1_blueprint(syllabus, seed=270100)[0]
        if paper == "1"
        else build_paper2_blueprint(syllabus, seed=270100)
    )
    target = (
        next(
            part
            for question in blueprint.questions
            for part in question.parts
            if part.marking.ao == "AO3" and part.marks >= 7
        )
        if paper == "1"
        else blueprint.questions[0].parts[0]
    )
    target.marking.levels = [
        "Mark range: apply this source-owned descriptor and its stated allocation."
    ]
    target.marking.accept.append("Technically equivalent source-owned route.")
    target.marking.reject.append("A response contradicting the declared contract.")
    text = rendered_text(blueprint, tmp_path / f"declared-{paper}.pdf")
    assert_declared_credit(blueprint, text)
    assert "Level of response marking instructions" in text
    assert "only to parts with explicitly declared levels" in text
    assert (
        "For every other part, use its stated creditworthy points and allocations"
        in text
    )
    assert "Complete, logically structured solution" not in text
    assert normalise(target.marking.levels[0]) in text


def test_programming_paper_prints_fair_timing_instructions_with_the_task(tmp_path):
    paper, _ = build_paper1_blueprint(load_syllabus(), seed=26081608)
    path = tmp_path / "timing.pdf"
    render_question_paper(paper, path)
    with pymupdf.open(path) as document:
        page = next(
            normalise(p.get_text())
            for p in document
            if "Comparing the algorithms" in p.get_text()
        )
    assert "Do not implement either algorithm" in page
    assert "Do not include the time taken to make or copy the data" in page
    assert "run_X(data)" in page and "run_Y(data)" in page and "report a tie" in page
    assert [part.marks for part in paper.questions[3].parts] == [12, 1]
