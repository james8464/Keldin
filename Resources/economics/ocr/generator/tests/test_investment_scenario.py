from pathlib import Path

import pytest
from ocregen.configs import RULES
from ocregen.generator import build_paper
from ocregen.render_pdf import render_mark_scheme
from ocregen.syllabus import load_syllabus

from Backend.Core.ai_assessment import _tasks, _validate_checkpoint_item

SYLLABUS = load_syllabus(Path(__file__).resolve().parents[1] / "data/syllabus.json")


def test_investment_variants_bind_output_to_printed_short_run_conditions() -> None:
    directions = set()
    for seed in range(12):
        question = (
            build_paper(RULES["paper_3"], SYLLABUS, seed)
            .sections[0]
            .options[18]
            .questions[0]
        )
        assert (
            "upward-sloping short-run aggregate supply curve does not shift"
            in question.prompt
        )
        assert "spare capacity" in question.prompt
        assert (
            "All other components of aggregate demand are unchanged" in question.prompt
        )
        assert question.assessment_objectives == {"AO3": 1}
        assert question.marks == 1
        assert question.task_operation == "analyse"
        assert len(set(question.choices)) == 4
        assert question.correct_choice is not None
        direction = (
            "rise" if "increase planned investment" in question.prompt else "fall"
        )
        assert (
            f"Aggregate demand and real output both {direction}"
            == question.choices[question.correct_choice]
        )
        verb = "rises" if direction == "rise" else "falls"
        assert (
            f"Aggregate demand {verb} but real output does not change"
            in question.choices
        )
        assert (
            question.structured_mark_scheme[0].text
            == question.choices[question.correct_choice]
        )
        directions.add(direction)
    assert directions == {"rise", "fall"}


def test_checkpoint_cannot_drop_the_investment_supply_assumption() -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[18]
    original = task.question
    _validate_checkpoint_item(task, original)
    narrowed = original.model_copy(
        update={"prompt": "Firms change investment. What follows?"}
    )
    with pytest.raises(ValueError, match="preserved prompt"):
        _validate_checkpoint_item(task, narrowed)


@pytest.mark.parametrize("remove_marker", [False, True])
def test_export_refuses_an_investment_answer_detached_from_its_scenario(
    tmp_path: Path,
    remove_marker: bool,
) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    question = paper.sections[0].options[18].questions[0]
    question.prompt = "Investment changes. What happens to output?"
    if remove_marker:
        question.authoring_context.pop("investment_scenario")
    destination = tmp_path / "altered.pdf"
    with pytest.raises(ValueError, match="OCR investment scenario"):
        render_mark_scheme(paper, destination)
    assert not destination.exists()
