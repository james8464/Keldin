"""Keep deterministic OCR previews distinct without bypassing publication checks."""

import hashlib
import json
import random
import subprocess
import sys
from pathlib import Path

import pytest
from ocrcsgen.configs import RULES
from ocrcsgen.generator import _distinct_short_answer_points, _question, build_paper
from ocrcsgen.syllabus import load_syllabus

from Backend.Core.assessment_package import _extract_items, validate_cross_paper_quality
from Backend.Core.subjects.computer_science_contracts import SumTrace

ROOT = Path(__file__).resolve().parents[1]
SYLLABUS = load_syllabus(
    ROOT / "Resources/computer-science/ocr/generator/data/syllabus.json"
)


def _digest(value: dict) -> str:
    # This digest predates the live author's selected-syllabus-point field.
    # Keep the full Paper 2 question 1(c) wording, including its line 03 reference.
    for section in value["sections"]:
        for option in section["options"]:
            for question in option["questions"]:
                question["authoring_context"].pop("authoring_syllabus_point", None)
                if (
                    question["number"] == "3(a)"
                    and question["mark_scheme"][0] == "Accept the array and target."
                ):
                    _restore_historical_search_credit(question)
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _restore_historical_search_credit(question):
    # The new split credits each initialisation and each update independently.
    # Check it exactly before comparing all other fields to the original digest.
    current = [
        "Initialise the count to zero (1 mark) and independently set the last index to -1 (1 mark).",
        "Visit every valid index, including those after a match.",
        "Compare each identifier with the target.",
        "Increment the count once per match and never for a non-match.",
        "Retain the most recent matching index, leaving it unchanged on a non-match.",
    ]
    original = [
        "Initialise the match count to zero.",
        "Initialise the last index to -1.",
        "Visit each valid index.",
        "Compare the identifier at that index with the target.",
        "On a match, increment the count and retain that index.",
    ]
    for rows in (
        question["mark_scheme"],
        question["authoring_context"]["observable_mark_points"],
    ):
        assert rows[1:6] == current
        rows[1:6] = original
    for row, new, old in zip(
        question["structured_mark_scheme"][1:6], current, original, strict=True
    ):
        assert row["text"] == new
        row["text"] = old


def _items(paper):
    return _extract_items(
        paper.model_dump(mode="json"),
        subject="computer_science_ocr",
        paper_number="2",
    )


def test_known_seed_replaces_the_colliding_knowledge_not_its_label() -> None:
    paper = build_paper(RULES["paper_2"], SYLLABUS, 270100)
    first = paper.sections[6].options[0].questions[1]
    second = paper.sections[8].options[0].questions[1]
    assert first.number == "7(b)" and second.number == "9(b)"
    assert first.topic_id == second.topic_id == "algorithms-2"
    assert first.marks == second.marks == 2
    assert "functions, procedures and recursion" in first.prompt
    assert "object-oriented programming" in second.prompt
    assert (
        second.authoring_context["authoring_syllabus_point"]
        == "object-oriented programming"
    )
    assert "object-oriented programming" in second.mark_scheme[0]
    assert "functions, procedures and recursion" not in second.mark_scheme[0]
    validate_cross_paper_quality(_items(paper))

    # Includes the best-fit budgets and draft-credit metadata. The other
    # tasks and raw source are unchanged by this collision repair.
    unchanged = paper.model_dump(mode="json")
    unchanged["sections"][8]["options"][0]["questions"].pop(1)
    assert (
        _digest(unchanged)
        == "d420c37b1ab3723d7b4b4eacf90be3ac3e5a925a1b31db6ac5e0be4837598440"
    )


@pytest.mark.parametrize("seed", [0, 1, 2, 42, 123, 456, 270100, 270101])
def test_finite_preview_seeds_pass_the_unmodified_duplicate_guard(seed: int) -> None:
    paper = build_paper(RULES["paper_2"], SYLLABUS, seed)
    validate_cross_paper_quality(_items(paper))


@pytest.mark.parametrize(
    ("paper", "expected"),
    [
        ("1", "4338139c79532a4d872879df327548144f07d98e9ca10a8db39df104e3295f86"),
        ("2", "259017f4ccdb7354f803b200e56410160046e86496314a96dc6666519a6e9804"),
    ],
)
def test_noncolliding_seed_preserves_the_complete_blueprint(
    paper: str,
    expected: str,
) -> None:
    # Includes distinct Q1(a) read and write transfers, the Q1(b) repair and
    # grouped trace credit with a separate final output mark. Paper 1 Q4(e)
    # uses the new overflow range and asks for 61 + 186 in binary.
    assert (
        _digest(
            build_paper(RULES[f"paper_{paper}"], SYLLABUS, 123).model_dump(mode="json")
        )
        == expected
    )


@pytest.mark.parametrize(
    "number,seed", [(1, 123), (2, 123), (2, 2), (2, 30), (2, 270100)]
)
def test_exported_previews_have_distinct_short_answer_keys(
    number: int, seed: int
) -> None:
    paper = build_paper(RULES[f"paper_{number}"], SYLLABUS, seed, mode="preview")
    items = _extract_items(
        paper.model_dump(mode="json"),
        subject="computer_science_ocr",
        paper_number=str(number),
    )
    validate_cross_paper_quality(items)
    for section in paper.sections:
        for question in section.options[0].questions:
            if question.kind == "short_answer":
                points = question.authoring_context["observable_mark_points"]
                assert len(set(points)) >= question.marks
                assert not any(
                    "One mark for each accurate" in point for point in points
                )
            elif question.kind == "extended_response":
                assert len(question.mark_scheme) >= 9
                assert "Consider correctness, performance" not in " ".join(
                    question.mark_scheme
                )


def test_renaming_an_item_does_not_bypass_the_duplicate_guard() -> None:
    first = _items(build_paper(RULES["paper_2"], SYLLABUS, 123))[0]
    with pytest.raises(ValueError, match="cross-paper duplication"):
        validate_cross_paper_quality([first, {**first, "id": "different-label"}])


def test_early_collision_does_not_steal_a_later_original_knowledge_point() -> None:
    paper = build_paper(RULES["paper_2"], SYLLABUS, 2)
    repaired = paper.sections[6].options[0].questions[0]
    later = paper.sections[6].options[0].questions[1]
    assert "object-oriented programming" in repaired.prompt
    assert "object-oriented programming" in repaired.structured_mark_scheme[0].text
    assert "functions, procedures and recursion" in later.prompt
    unchanged = paper.model_dump(mode="json")
    unchanged["sections"][6]["options"][0]["questions"].pop(0)
    assert (
        _digest(unchanged)
        == "d39ed4b2a41566015bb7f79dd7e2c8ac906ae8b97542f8f4d794dd7c8c76dff0"
    )


def test_exhausted_genuine_point_pool_fails_instead_of_rewording_the_same_task() -> (
    None
):
    topic = next(topic for topic in SYLLABUS.topics if topic.id == "algorithms-2")
    rule = RULES["paper_2"].sections[6].questions[1]
    trace = SumTrace(values=[1, 2, 3], initial_total=0, threshold=1)
    tasks = []
    for index in [*range(1, len(topic.points) + 1), 1]:
        question = _question(
            rule,
            "99",
            index,
            topic,
            "a school robotics club",
            1234,
            random.Random(123),
            trace,
        )
        tasks.append((question, rule, topic, index, "the school robotics club"))
    with pytest.raises(
        ValueError, match="No distinct short-answer syllabus point remains"
    ):
        _distinct_short_answer_points(tasks)


def test_known_seed_completes_actual_public_preview_publication(tmp_path: Path) -> None:
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "bridge.py"),
            "generate",
            "--subject",
            "computer_science_ocr",
            "--paper",
            "2",
            "--seed",
            "270100",
            "--dry-run",
            "--provider",
            "ollama",
            "--model",
            "unused-offline",
            "--api-key",
            "",
            "--output",
            str(tmp_path),
        ],
        capture_output=True,
        timeout=120,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    events = [json.loads(line) for line in result.stdout.splitlines()]
    assert events[-1]["type"] == "done"
    manifest = json.loads(next(tmp_path.glob("*-package.json")).read_text())
    assert manifest["request"]["preview_mode"] is True
    assert set(manifest["outputs"]) == {
        "question_paper",
        "mark_scheme",
        "assessment_package",
    }
    for item in manifest["outputs"].values():
        path = tmp_path / item["filename"]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == item["sha256"]
        if path.suffix == ".pdf":
            assert item["pdf_validation"]["presentation"]["first_page_notice"] is True
