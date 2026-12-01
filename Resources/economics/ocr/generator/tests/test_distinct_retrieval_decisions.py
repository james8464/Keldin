"""Verify that late Paper 3 retrieval slots vary their assessed decisions."""

from pathlib import Path

import pytest
from ocregen.configs import RULES
from ocregen.generator import build_paper
from ocregen.render_pdf import render_mark_scheme, render_question_paper
from ocregen.syllabus import load_syllabus

from Backend.Core.ai_assessment import _tasks, _validate_checkpoint_item

SYLLABUS = load_syllabus(Path(__file__).resolve().parents[1] / "data/syllabus.json")
TOPICS = {topic.id: topic for topic in SYLLABUS.topics}
TARGETS = {
    24: (
        "micro-1",
        "resources_and_free_goods",
        {
            "It can be used without giving up an alternative use",
            "Organising the other factors and bearing business risk",
        },
    ),
    26: ("micro-2", "types_of_demand", {"Joint demand", "Composite demand"}),
    27: (
        "micro-3",
        "average_and_marginal_revenue",
        {"Total revenue divided by the number of units sold", "Marginal revenue"},
    ),
    29: (
        "micro-4",
        "market_structure_and_conduct",
        {
            "One firm can supply the entire market at a lower cost than several firms",
            "Rival firms agree a common minimum price",
        },
    ),
}


@pytest.mark.parametrize("number", sorted(TARGETS))
def test_variants_change_the_credited_economic_decision(number: int) -> None:
    topic, competency, expected = TARGETS[number]
    credited = set()
    for seed in range(32):
        paper = build_paper(RULES["paper_3"], SYLLABUS, seed)
        task = _tasks(paper, TOPICS)[number - 1]
        question = task.question
        assert question.number == str(number)
        assert question.topic_id == topic
        assert question.assessment_objectives == {"AO1": 1}
        assert question.marks == 1
        assert question.task_operation == "retrieve"
        assert len(set(question.choices)) == 4
        assert question.correct_choice is not None
        answer = question.choices[question.correct_choice]
        credited.add(answer)
        assert question.authoring_context["retrieval_competency"] == competency
        assert question.mark_scheme == [answer]
        assert question.structured_mark_scheme[0].text == answer
        _validate_checkpoint_item(task, question)
    assert credited == expected


@pytest.mark.parametrize("number", sorted(TARGETS))
def test_locked_retrieval_cannot_be_replaced_by_a_model_paraphrase(number: int) -> None:
    task = _tasks(build_paper(RULES["paper_3"], SYLLABUS, 123), TOPICS)[number - 1]
    paraphrase = task.question.model_copy(
        update={"prompt": "Choose the best definition."}
    )
    with pytest.raises(ValueError, match="immutable preserved prompt"):
        _validate_checkpoint_item(task, paraphrase)


@pytest.mark.parametrize("render", [render_question_paper, render_mark_scheme])
def test_export_does_not_treat_a_stripped_new_marker_as_legacy(
    render, tmp_path: Path
) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    target = paper.sections[0].options[25].questions[0]
    target.authoring_context.pop("retrieval_competency", None)
    target.prompt = "Choose the best definition."
    output = tmp_path / "substituted.pdf"
    with pytest.raises(ValueError, match="locked OCR retrieval question 26"):
        render(paper, output)
    assert not output.exists()
