import re
from pathlib import Path

import pytest
from ocregen.configs import RULES
from ocregen.generator import build_paper
from ocregen.render_pdf import render_mark_scheme, render_question_paper
from ocregen.syllabus import load_syllabus

from Backend.Core.ai_assessment import _tasks, _validate_checkpoint_item

SYLLABUS = load_syllabus(Path(__file__).resolve().parents[1] / "data/syllabus.json")

_PRICE_PRESSURE_PROMPT = (
    "New firms can enter this market at low cost. How will incumbents respond "
    "to the threat of entry?"
)


def test_market_analysis_has_distinct_demand_in_both_themes() -> None:
    variants = set()
    for seed in range(24):
        question = (
            build_paper(RULES["paper_3"], SYLLABUS, seed)
            .sections[0]
            .options[8]
            .questions[0]
        )
        assert question.number == "9"
        assert question.topic_id == "micro-4"
        assert question.task_operation == "analyse"
        assert question.assessment_objectives == {"AO3": 1}
        assert question.marks == 1
        assert question.correct_choice is not None
        assert len(set(question.choices)) == 4
        cost, first, second = map(int, re.findall(r"£([0-9]+)", question.prompt))
        credited = question.choices[question.correct_choice]
        if "cinema" in question.prompt:
            assert second < cost < first
            assert "only if its rival does not match" in credited
            variants.add((seed % 2, "rival-deters"))
        else:
            assert "booking standard" in question.prompt
            assert first < cost < second
            assert "only if its rival adopts it too" in credited
            variants.add((seed % 2, "rival-enables"))
        assert question.structured_mark_scheme[0].text == credited
        evidence = " ".join((question.prompt, *question.choices)).casefold()
        assert all(
            phrase not in evidence
            for phrase in ("threat of entry", "differentiate", "higher price")
        )
    assert variants == {
        (theme, scenario)
        for theme in (0, 1)
        for scenario in ("rival-deters", "rival-enables")
    }


def test_checkpoint_cannot_replace_the_market_analysis_with_price_pressure() -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[8]
    original = task.question
    _validate_checkpoint_item(task, original)
    rewritten = original.model_copy(update={"prompt": _PRICE_PRESSURE_PROMPT})
    with pytest.raises(ValueError, match="preserved prompt"):
        _validate_checkpoint_item(task, rewritten)


@pytest.mark.parametrize("render", [render_question_paper, render_mark_scheme])
def test_export_rejects_rewritten_prompt_even_without_the_scenario_marker(
    tmp_path: Path, render
) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    question = paper.sections[0].options[8].questions[0]
    question.prompt = _PRICE_PRESSURE_PROMPT
    question.authoring_context.pop("market_structure_scenario", None)
    destination = tmp_path / "altered.pdf"
    with pytest.raises(ValueError, match="OCR market structure scenario"):
        render(paper, destination)
    assert not destination.exists()
