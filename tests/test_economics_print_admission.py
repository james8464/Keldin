"""Exercise question dispatch, candidate evidence and print layout boundaries."""

import random
import runpy
import sys
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from aqaecongen import cli, generator
from ocregen import render_pdf as ocr

from Backend.Core import family_adapter
from Backend.Core.exam_blueprints import (
    GeneratedOption,
    GeneratedQuestion,
    MarkSchemePoint,
    QuestionRule,
)

SOURCE = Path("Resources/economics/aqa/generator/data/syllabus.json")


@pytest.mark.parametrize("entrypoint", [False, True])
def test_preview_cli_owns_paths_and_mode(monkeypatch, tmp_path, capsys, entrypoint):
    args = [
        "--paper",
        "3",
        "--out",
        str(tmp_path),
        "--syllabus",
        str(SOURCE),
        "--seed",
        "42",
    ]
    paths = {
        "question_paper": tmp_path / "paper.pdf",
        "mark_scheme": tmp_path / "marks.pdf",
    }
    run = Mock(return_value=paths)
    if entrypoint:
        monkeypatch.setattr(family_adapter, "run_family_adapter", run)
        monkeypatch.setattr(sys, "argv", ["cli", *args])
        with pytest.raises(SystemExit) as stop:
            runpy.run_path(cli.__file__, run_name="__main__")
        assert stop.value.code == 0
    else:
        monkeypatch.setattr(cli, "run_family_adapter", run)
        assert cli.main(args) == 0
    assert run.call_args.kwargs["dry_run"] is True
    assert run.call_args.kwargs["seed"] == 42
    assert capsys.readouterr().out.splitlines() == list(map(str, paths.values()))
    review = run.call_args.args[0].staged_paper_review(cli.load_rule("3"))
    assert (
        review.compact_owner_ids
        and review.verify_cross_item_findings
        and review.verify_same_item_findings
    )


def test_unknown_topic_and_visual_mismatch():
    with pytest.raises(ValueError, match="no syllabus"):
        generator.build_paper(cli.load_rule("1"), SimpleNamespace(topics=[]), seed=2)
    with pytest.raises(ValueError, match="visual topic"):
        generator._visual_mcq(
            next(iter(generator.VISUAL_SPECS)),
            SimpleNamespace(id="other"),
            random.Random(2),
        )


def test_short_task_preserves_its_mechanism_and_tariff():
    topic = next(t for t in cli.load_syllabus(SOURCE).topics if t.id == "4.2.3")
    profile = generator.profile_for(topic.id)
    rule = QuestionRule(
        id="explain",
        marks=6,
        kind="analysis",
        command_word="Explain",
        assessment_objectives={"AO1": 2, "AO2": 2, "AO3": 2},
    )
    result = generator._written_question(
        rule,
        "2",
        topic,
        "households",
        1,
        [100, 110],
        random.Random(2),
        is_data=True,
        paper_id="paper_2",
        task_profile=profile,
    )
    assert profile.data_mechanism in result.prompt
    assert sum(p.marks for p in result.structured_mark_scheme) == 6
    with pytest.raises(ValueError, match="fewer item-specific"):
        generator._item_specific_scheme(
            ["One mark.", "Do not award other credit."], rule
        )
    assert generator.policy_name(topic, random.Random(21)) == generator.policy_name(
        topic, random.Random(21)
    )


def test_bad_source_cannot_supply_a_printed_answer(monkeypatch):
    with pytest.raises(TypeError, match="unsupported applied"):
        generator.project_applied_mcq(None)
    source = generator.APPLIED_SOURCE_BY_NUMBER[1]
    with pytest.raises(ValueError, match="duplicate choices"):
        generator.project_applied_mcq(
            source.model_copy(update={"secondary_after": Decimal(70)})
        )
    monkeypatch.setattr(generator, "solve_selected_response", lambda item: None)
    with pytest.raises(ValueError, match="checked key"):
        generator.project_applied_mcq(source)


def item(**kw):
    return GeneratedQuestion(
        rule_id="explain",
        number="1",
        marks=2,
        kind="calculation",
        command_word="Calculate",
        topic_id="other",
        prompt="Calculate the cost.",
        mark_scheme=["Use total cost.", "Divide by output."],
    ).model_copy(update=kw)


@pytest.mark.parametrize(
    ("prompt", "axis"),
    [
        ("Aggregate demand", "Price level"),
        ("Exchange rates", "Exchange rate"),
        ("Financial institutions", "Interest rate"),
    ],
)
def test_unmapped_topic_uses_economic_axes(prompt, axis):
    assert ocr._market_axis_labels(ocr._question_focus(item(prompt=prompt)))[0] == axis


def test_default_focus_and_guidance():
    q = item()
    assert ocr._question_focus(q) == "the economic issue in the question"
    assert any("method credit" in line for line in ocr._question_guidance(q))
    q.authoring_context["item_specific_mark_scheme"] = True
    assert ocr._question_guidance(q) == []


def test_figure_requires_its_own_extract_and_layout(monkeypatch):
    opt = GeneratedOption(
        id="a",
        title="Case",
        questions=[item()],
        chart_title="Index",
        chart_labels=["1", "2"],
        chart_values=[1, 2],
    )
    monkeypatch.setattr(
        ocr, "bound_extract_scope", lambda *a: SimpleNamespace(extract_id="Extract 2")
    )
    with pytest.raises(ValueError, match="extract number"):
        ocr._paper_three_figure_source(opt, 1)
    monkeypatch.setattr(ocr, "bound_extract_scope", lambda *a: None)
    assert ocr._paper_three_figure(opt, 1).height > 0
    opt.questions[0].authoring_context = {"figure": {"reading_table_layout": "other"}}
    with pytest.raises(ValueError, match="Unsupported OCR"):
        ocr._paper_three_figure_with_readings(opt, 1)
    opt.questions[0].authoring_context = {"bound_extract_id": "Extract 1"}
    with pytest.raises(ValueError, match="missing its extract"):
        ocr._paper_three_figure_source(opt, 1)


def test_macro_same_figure_required():
    data = SimpleNamespace(
        questions=[
            item(),
            item(),
            item(authoring_context={"figure": {"title": "A"}}),
            item(authoring_context={"table": {}}),
        ]
    )
    with pytest.raises(ValueError, match="disagree"):
        ocr._paper_one_two_pages(
            SimpleNamespace(
                paper_id="paper_2",
                sections=[SimpleNamespace(options=[data]), None, None],
            )
        )


def test_overflow_cannot_force_clipping(monkeypatch):
    option = SimpleNamespace(questions=[item()])
    section = SimpleNamespace(options=[option] * 3)
    monkeypatch.setattr(
        ocr, "_mcq_table", lambda *a: SimpleNamespace(wrap=lambda *a: (100, 1000))
    )
    with pytest.raises(ValueError, match="do not fit"):
        ocr._paper_three_pages(SimpleNamespace(sections=[section, section]))


def test_mcq_must_bind_exact_prompt_and_integer_key(monkeypatch):
    q = item(
        kind="multiple_choice",
        correct_choice=True,
        mark_scheme=["A"],
        structured_mark_scheme=[MarkSchemePoint(text="A", marks=1)],
        choices=list("ABCD"),
        authoring_context={
            "app_owned_choice_position": True,
            "selected_response_contract": {
                "operation": "consumer_price_inflation",
                "inputs": {},
            },
        },
    )
    monkeypatch.setattr(
        ocr, "ocr_calculation_case", lambda *a: SimpleNamespace(prompt="Another task")
    )
    with pytest.raises(ValueError, match="candidate prompt"):
        ocr._mcq_stem(q)
    with pytest.raises(ValueError, match="verified key"):
        ocr._scheme_block(q)


def test_repeated_labelled_guidance_is_printed_once():
    points = [
        MarkSchemePoint(text=text, marks=1, allow=["Equivalent method"])
        for text in item().mark_scheme
    ]
    blocks = ocr._scheme_block(item(structured_mark_scheme=points))
    notes = [row[-1].getPlainText() for row in blocks[0]._cellvalues]
    assert notes.count("Allow: Equivalent method") == 1
