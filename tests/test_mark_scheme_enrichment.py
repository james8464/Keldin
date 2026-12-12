from __future__ import annotations

from types import SimpleNamespace

import pytest

from Backend.Core.exam_blueprints import GeneratedQuestion
from Backend.Core.mark_scheme_enrichment import _enrich_question


def question(
    *,
    kind: str,
    command_word: str,
    marks: int,
    mark_scheme: list[str] | None = None,
    authoring_context: dict[str, object] | None = None,
    assessment_objectives: dict[str, int] | None = None,
) -> GeneratedQuestion:
    return GeneratedQuestion(
        rule_id="test",
        number="1",
        marks=marks,
        kind=kind,
        command_word=command_word,
        topic_id="topic",
        prompt=f"{command_word} the required response.",
        mark_scheme=mark_scheme or ["Credit an accurate, fully worked answer."],
        authoring_context=authoring_context or {},
        assessment_objectives=assessment_objectives or {},
    )


def topic() -> SimpleNamespace:
    return SimpleNamespace(
        title="Limited company accounts",
        points=["published statements", "reserves", "share capital"],
    )


def test_high_mark_calculation_keeps_points_based_marking() -> None:
    enriched = _enrich_question(
        question(kind="calculation", command_word="Prepare", marks=14),
        topic(),
        "accounting",
    )

    assert not any(
        point.casefold().startswith(("level ", "levels-based"))
        for point in enriched.mark_scheme
    )


def test_high_mark_evaluation_receives_levels_guidance() -> None:
    enriched = _enrich_question(
        question(kind="extended_response", command_word="Advise", marks=25),
        topic(),
        "accounting",
    )

    assert "Levels-based marking" in enriched.mark_scheme
    assert any(point.startswith("Level 5") for point in enriched.mark_scheme)


def test_high_mark_analysis_receives_levels_guidance() -> None:
    enriched = _enrich_question(
        question(kind="analysis", command_word="Analyse", marks=12),
        topic(),
        "business",
    )

    assert "Levels-based marking" in enriched.mark_scheme


def test_business_paper_three_uses_distinct_analysis_and_evaluation_bands() -> None:
    from pathlib import Path

    from aqabizgen.configs import load_rule
    from aqabizgen.generator import build_paper
    from aqabizgen.syllabus import load_syllabus

    from Backend.Core.assessment_package import _extract_items, _validate_response_bands
    from Backend.Core.level_of_response import load_level_policies

    resources = Path("Resources")
    syllabus = load_syllabus(resources / "business/aqa/generator/data/syllabus.json")
    paper = build_paper(load_rule("3"), syllabus, 270240)
    questions = paper.sections[0].options[0].questions
    legacy = build_paper(load_rule("3"), syllabus, 270240, legacy_paper_three=True)
    for question, original in zip(
        questions, legacy.sections[0].options[0].questions, strict=True
    ):
        assert [line for line in question.mark_scheme if line.startswith("Level ")] == [
            line for line in original.mark_scheme if line.startswith("Level ")
        ]
    assert [question.kind for question in questions[:3]] == [
        "analysis",
        "analysis",
        "extended_response",
    ]
    policies = load_level_policies(resources / "level-of-response-policies.json")
    for question in questions[:2]:
        assert question.assessment_objectives == {"AO1": 3, "AO2": 3, "AO3": 6}
        assert (
            question.authoring_context["level_policy_id"]
            == "aqa-business-12-mark-analysis"
        )
        policy = policies[question.authoring_context["level_policy_id"]]
        assert [
            (level.minimum_mark, level.maximum_mark) for level in policy.levels
        ] == [
            (0, 0),
            (1, 4),
            (5, 8),
            (9, 12),
        ]
        guidance = [line for line in question.mark_scheme if line.startswith("Level ")]
        assert [line.split(":", 1)[0] for line in guidance] == [
            "Level 3 (9–12)",
            "Level 2 (5–8)",
            "Level 1 (1–4)",
            "Level 0 (0)",
        ]
        assert all(
            word not in " ".join(guidance).lower()
            for word in ("evaluation", "judgement")
        )
        assert question.authoring_context["preserve_mark_scheme"] is True
        assert len(question.source_references) == 1

    evaluation = questions[2]
    assert evaluation.assessment_objectives["AO4"] == 7
    assert (
        evaluation.authoring_context["level_policy_id"]
        != "aqa-business-12-mark-analysis"
    )
    assert any(line.startswith("Level 4 (13–16)") for line in evaluation.mark_scheme)

    synoptic = questions[-1]
    assert synoptic.assessment_objectives == {"AO1": 5, "AO2": 4, "AO3": 6, "AO4": 9}
    assert (
        synoptic.authoring_context["level_policy_id"]
        == "aqa-business-24-mark-evaluation"
    )
    policy = policies[synoptic.authoring_context["level_policy_id"]]
    bands = [(0, 0), (1, 5), (6, 10), (11, 15), (16, 20), (21, 24)]
    assert [
        (level.minimum_mark, level.maximum_mark) for level in policy.levels
    ] == bands
    assert [
        line.split(":", 1)[0]
        for line in synoptic.mark_scheme
        if line.startswith("Level ")
    ] == [
        "Level 5 (21–24)",
        "Level 4 (16–20)",
        "Level 3 (11–15)",
        "Level 2 (6–10)",
        "Level 1 (1–5)",
        "Level 0 (0)",
    ]
    assert any(
        "judgement" in line
        for line in synoptic.mark_scheme
        if line.startswith("Level 5")
    )
    items = _extract_items(
        paper.model_dump(mode="json"), subject="business_aqa", paper_number="3"
    )
    for item, top_band in (
        (items[0], (9, 12)),
        (items[1], (9, 12)),
        (items[-1], (21, 24)),
    ):
        simulation = _validate_response_bands(item)
        assert simulation is not None
        assert simulation["bands"][-1] == "excellent"
        assert top_band[0] <= simulation["marks"][-1] <= top_band[1]


def test_enriched_guidance_does_not_quote_a_replaceable_draft_stem() -> None:
    draft = question(kind="extended_response", command_word="Discuss", marks=25)

    enriched = _enrich_question(draft, topic(), "economics")

    assert draft.prompt not in " ".join(enriched.mark_scheme)
    assert any(
        "precise proposition in the final question" in point
        for point in enriched.mark_scheme
    )


def test_enriched_written_item_locks_guidance_and_calibrates_stem_length() -> None:
    draft = question(kind="extended_response", command_word="Discuss", marks=25)

    enriched = _enrich_question(draft, topic(), "economics")

    assert enriched.authoring_context["preserve_mark_scheme"] is True
    assert enriched.authoring_context["max_prompt_words"] == max(
        12, len(draft.prompt.split()) + 2
    )


def test_single_bound_concept_does_not_invent_an_alternative_route() -> None:
    draft = question(
        kind="extended_response",
        command_word="Evaluate",
        marks=15,
        authoring_context={"bound_concepts": ["reserves"]},
        assessment_objectives={"AO1": 2, "AO2": 3, "AO3": 4, "AO4": 6},
    )
    enriched = _enrich_question(draft, topic(), "economics")

    analysis_guidance = [
        point for point in enriched.mark_scheme if point.startswith("AO3:")
    ]
    assert "reserves" in analysis_guidance[0]
    assert not any("second valid route" in point for point in analysis_guidance)


@pytest.mark.parametrize("bound", [[], "reserves", ["unrelated concept"]])
def test_invalid_bound_concepts_do_not_fall_back_to_the_whole_topic(
    bound: object,
) -> None:
    draft = question(
        kind="extended_response",
        command_word="Evaluate",
        marks=15,
        authoring_context={"bound_concepts": bound},
    )

    with pytest.raises(ValueError, match="invalid source-bound marking concepts"):
        _enrich_question(draft, topic(), "economics")


def test_enrichment_keeps_explicit_observable_mark_points() -> None:
    expected = ["Exact answer: £12,345.", "Exact working: £15,000 − £2,655."]
    draft = question(
        kind="calculation",
        command_word="Calculate",
        marks=2,
        mark_scheme=expected,
        authoring_context={"observable_mark_points": expected},
    )

    enriched = _enrich_question(draft, topic(), "accounting")

    assert enriched.authoring_context["observable_mark_points"] == expected


def test_enrichment_derives_observable_points_before_structured_hydration() -> None:
    expected = ["Answer: 42.", "Working: 6 × 7."]
    draft = question(
        kind="calculation",
        command_word="Calculate",
        marks=2,
        mark_scheme=expected,
    )

    enriched = _enrich_question(draft, topic(), "accounting")

    assert enriched.authoring_context["observable_mark_points"] == expected


def test_short_guidance_mentions_only_objectives_assessed_by_the_item() -> None:
    enriched = _enrich_question(
        question(
            kind="calculation",
            command_word="Calculate",
            marks=2,
            assessment_objectives={"AO2": 2},
        ),
        topic(),
        "economics",
    )

    guidance = " ".join(enriched.mark_scheme)
    assert "AO2:" in guidance
    assert "AO1:" not in guidance
    assert "AO3:" not in guidance
    assert "AO4:" not in guidance


def test_existing_level_grid_is_not_duplicated() -> None:
    draft = question(
        kind="extended_response",
        command_word="Advise",
        marks=25,
        mark_scheme=[
            "Item-specific indicative point.",
            "Level 5 (21–25): fully supported.",
            "Level 0 (0): no creditworthy material.",
        ],
    )

    enriched = _enrich_question(draft, topic(), "accounting")

    assert sum(point.startswith("Level 5") for point in enriched.mark_scheme) == 1
    assert sum(point.startswith("Level 0") for point in enriched.mark_scheme) == 1
