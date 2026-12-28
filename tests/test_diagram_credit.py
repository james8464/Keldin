"""Diagram credit must describe the source-derived economic change."""

from pathlib import Path

import pytest
from aqaecongen.configs import RULES
from aqaecongen.generator import build_paper
from aqaecongen.syllabus import load_syllabus
from aqaecongen.written_tasks import PROFILES

from Backend.Core.subjects.economics_contracts import (
    aqa_economics_diagram,
    verify_aqa_economics_diagram_credit,
)


def _model(topic):
    profile = PROFILES[topic]
    contract = profile.diagram_contract
    stem = (
        "With the help of a correctly labelled diagram and using the extracts about "
        f"Alpha, explain how {contract['cause']} is likely to affect "
        f"{contract['outcomes']} in Alpha."
    )
    if diagram := aqa_economics_diagram(stem, profile.source_evidence):
        return diagram[0]
    # These two diagrams take the model-reviewed route in the app. Exercise
    # the credit check without claiming a deterministic solver for them.
    assert topic in {"4.1.1", "4.1.7"}
    return {key: value for key, value in contract.items() if key != "effect"}


def _question(topic):
    model = _model(topic)
    effect = PROFILES[topic].diagram_contract["effect"]
    return {
        "authoring_context": {"written_diagram_contract": {**model, "effect": effect}},
        "mark_scheme": [f"Show {effect}."],
        "structured_mark_scheme": [{"marks": 3, "text": f"Show {effect}."}],
    }


@pytest.mark.parametrize("topic", sorted(PROFILES))
def test_diagram_rejects_a_coordinated_change_to_all_credit_fields(topic):
    model = _model(topic)
    question = _question(topic)
    verify_aqa_economics_diagram_credit(question, model)

    # Change the contract and both credit representations together. Matching
    # one another cannot rescue a direction contradicted by the public case.
    opposite = "4.2.2" if model["direction"] == "left" else "4.2.3"
    replacement = _question(opposite)
    question["authoring_context"]["written_diagram_contract"]["effect"] = PROFILES[
        opposite
    ].diagram_contract["effect"]
    question["mark_scheme"] = replacement["mark_scheme"]
    question["structured_mark_scheme"] = replacement["structured_mark_scheme"]
    with pytest.raises(ValueError, match="diagram credit disagrees"):
        verify_aqa_economics_diagram_credit(question, model)


@pytest.mark.parametrize("paper", ["paper_1", "paper_2"])
def test_generated_diagrams_keep_their_exact_marked_effects(paper):
    syllabus = load_syllabus(
        Path("Resources/economics/aqa/generator/data/syllabus.json")
    )
    topics = set()
    expected = {topic for topic in PROFILES if topic.startswith(f"4.{paper[-1]}.")}
    for seed in range(1, 41):
        form = build_paper(RULES[paper], syllabus, seed=seed)
        for option in form.sections[0].options:
            question = option.questions[2]
            assert question.kind == "diagram_analysis"
            topics.add(question.topic_id)
            verify_aqa_economics_diagram_credit(
                question.model_dump(mode="json"), _model(question.topic_id)
            )
        if topics == expected:
            break
    assert topics == expected


@pytest.mark.parametrize(
    "topic,other",
    [
        ("4.1.5", "4.1.3"),  # Supply versus demand, both moving right.
        ("4.1.6", "4.1.2"),  # Labour demand versus product demand.
        ("4.2.5", "4.2.2"),  # Long-run supply versus aggregate demand.
    ],
)
def test_matching_direction_does_not_authorise_the_wrong_curve(topic, other):
    question = _question(other)
    model = _model(topic)
    question["authoring_context"]["written_diagram_contract"].update(model)
    with pytest.raises(ValueError, match="diagram credit disagrees"):
        verify_aqa_economics_diagram_credit(question, model)


@pytest.mark.parametrize("field", ["mark_scheme", "structured_mark_scheme"])
def test_additional_contradictory_effect_is_rejected(field):
    question = _question("4.1.5")
    question[field].extend(_question("4.1.2")[field])
    with pytest.raises(ValueError, match="diagram credit disagrees"):
        verify_aqa_economics_diagram_credit(question, _model("4.1.5"))


@pytest.mark.parametrize("marks", [0, -1, True, 1.5, "3"])
def test_effect_requires_positive_integer_credit(marks):
    question = _question("4.1.5")
    question["structured_mark_scheme"][0]["marks"] = marks
    with pytest.raises(ValueError, match="diagram credit disagrees"):
        verify_aqa_economics_diagram_credit(question, _model("4.1.5"))


@pytest.mark.parametrize(
    "field,extra",
    [
        ("mark_scheme", "  SHOW\tfalling employment."),
        ("mark_scheme", None),
        ("structured_mark_scheme", {"marks": 1}),
        ("structured_mark_scheme", "Show an invalid point."),
    ],
)
def test_unreadable_or_disguised_extra_credit_is_never_ignored(field, extra):
    question = _question("4.1.6")
    question[field].append(extra)
    with pytest.raises(ValueError, match="diagram credit disagrees"):
        verify_aqa_economics_diagram_credit(question, _model("4.1.6"))
