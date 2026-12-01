from __future__ import annotations

from pathlib import Path

import pytest
from ocregen.configs import RULES
from ocregen.generator import build_paper
from ocregen.render_pdf import render_mark_scheme, render_question_paper
from ocregen.syllabus import load_syllabus

from Backend.Core.ai_assessment import _tasks, _validate_checkpoint_item

SYLLABUS = load_syllabus(Path(__file__).resolve().parents[1] / "data/syllabus.json")
COMPETENCIES = {
    2: "normative_positive",
    4: "income_elasticity",
    6: "fixed_variable_cost",
    8: "monopolistic_competition",
    11: "derived_labour_demand",
    12: "asymmetric_information",
    14: "circular_flow_withdrawals",
    16: "disinflation",
    18: "automatic_stabilisers",
}


@pytest.mark.parametrize(("number", "competency"), COMPETENCIES.items())
def test_retrieval_has_its_own_locked_decision(number: int, competency: str) -> None:
    prompts = set()
    for seed in range(12):
        paper = build_paper(RULES["paper_3"], SYLLABUS, seed)
        question = paper.sections[0].options[number - 1].questions[0]
        context = question.authoring_context
        assert context.get("retrieval_competency") == competency
        assert context.get("preserve_prompt") is True
        assert context.get("preserve_mark_scheme") is True
        assert question.assessment_objectives == {"AO1": 1}
        assert len(set(question.choices)) == 4
        assert question.mark_scheme == [question.choices[question.correct_choice]]
        prompts.add(question.prompt)
    assert len(prompts) == 2


def test_checkpoint_cannot_replace_a_locked_retrieval_distractor() -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[1]
    original = task.question
    assert original.number == "2"
    _validate_checkpoint_item(task, original)
    choices = list(original.choices)
    other = next(index for index in range(4) if index != original.correct_choice)
    choices[other] = "A judgement about what the government should do"
    changed = original.model_copy(update={"choices": choices})

    with pytest.raises(ValueError, match="changed source-owned choices or key"):
        _validate_checkpoint_item(task, changed)


@pytest.mark.parametrize("render", [render_question_paper, render_mark_scheme])
def test_pdf_refuses_a_detached_retrieval_key(render, tmp_path: Path) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    question = paper.sections[0].options[1].questions[0]
    question.correct_choice = (question.correct_choice + 1) % 4
    destination = tmp_path / "detached.pdf"

    with pytest.raises(ValueError, match="locked OCR retrieval question 2"):
        render(paper, destination)
    assert not destination.exists()


@pytest.mark.parametrize("case", ["credit", "reordered", "missing_marker"])
def test_export_requires_all_seeded_retrieval_content(
    case: str, tmp_path: Path
) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    question = paper.sections[0].options[1].questions[0]
    original = question.correct_choice
    assert original is not None
    next_position = (original + 1) % 4
    if case == "credit":
        question.structured_mark_scheme[0].allow.append(question.choices[next_position])
    elif case == "reordered":
        choices = question.choices
        choices[original], choices[next_position] = (
            choices[next_position],
            choices[original],
        )
        question.correct_choice = next_position
    else:
        question.authoring_context.pop("retrieval_competency")

    destination = tmp_path / "altered.pdf"
    with pytest.raises(ValueError, match="locked OCR retrieval"):
        render_mark_scheme(paper, destination)
    assert not destination.exists()
