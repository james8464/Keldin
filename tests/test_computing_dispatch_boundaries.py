"""Exercise Computer Science plugin validation and CLI dispatch without model calls."""

import runpy
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
from cspapergen import cli, notes

from Backend.Core import family_adapter
from Backend.Core.events import GenerationUpdate
from Backend.Core.subjects import computer_science as cs


@pytest.fixture
def plugin():
    return cs.ComputerSciencePlugin()


@pytest.fixture
def item():
    return {
        "question": "Calculate the result.",
        "marks": 2,
        "answer": "X ← 2",
        "answer_kind": "pseudocode",
    }


@pytest.mark.parametrize(
    "value,error",
    [
        (None, "item must be an object"),
        ({"question": "Q", "marks": True, "answer": "A"}, "positive integer"),
        ({"item_kind": "trace-table"}, "recomputed states"),
        ({"answer_kind": "pseudocode", "answer": "  "}, "pseudocode answer is empty"),
    ],
)
def test_invalid_items_refused_before_solving(plugin, value, error):
    assert error in " ".join(plugin.validate_item(value).diagnostics)
    with pytest.raises(ValueError, match=error):
        plugin.solve(value)


def test_solver_distinguishes_literal_and_logic_answers(plugin, item):
    assert plugin.solve(item) == item["answer"]
    item.update(
        answer_kind="logic-expression", answer="A XOR B  ", variables=["A", "B"]
    )
    assert [row["result"] for row in plugin.solve(item)] == [False, True, True, False]


@pytest.mark.parametrize(
    "expression,variables,error",
    [
        ("A", (), "unique and non-empty"),
        ("A", ("A", "A"), "unique and non-empty"),
        ("A", ("1A",), "invalid name"),
        ("A * B", ("A", "B"), "unsupported operation"),
        (" ", ("A",), "empty"),
        ("A A", ("A",), "unexpected token"),
        ("(A B)", ("A", "B"), "unmatched parentheses"),
        ("A + B", ("A",), "undeclared truth-table"),
        ("A +", ("A",), "ended unexpectedly"),
    ],
)
def test_boolean_grammar_errors(expression, variables, error):
    with pytest.raises(ValueError, match=error):
        cs.truth_table(expression, variables=variables)


def test_evaluator_rejects_unknown_binary_operation():
    variable = ("VARIABLE", "A")
    with pytest.raises(ValueError, match="unsupported operation"):
        cs._evaluate_boolean(("IMPLIES", variable, variable), {"A": True})


def test_visual_dispatch(plugin):
    visual = {"kind": "trace-table", "rows": [["a", 1]]}
    assert plugin.render_visual(visual) == visual
    with pytest.raises(ValueError, match="unsupported"):
        plugin.render_visual({"kind": "unknown"})


def test_pseudocode_scheme_requires_points_and_list_of_alternatives(plugin, item):
    assert not plugin.validate_scheme(item, {}).passed
    scheme = {"mark_points": ["Assign 2 to X."], "accepted_alternatives": "X = 2"}
    assert not plugin.validate_scheme(item, scheme).passed
    assert plugin.validate_scheme(
        item, {**scheme, "accepted_alternatives": ["X = 2"]}
    ).passed


def test_calibration_metadata(plugin, item):
    assert plugin.calibration_features(item) == dict(
        subject="computer-science", marks=2.0, topic="unknown", answer_kind="pseudocode"
    )


def test_invalid_paper_is_not_routed_to_a_bank():
    with pytest.raises(ValueError, match="Unsupported Computer Science paper"):
        cli._load_rule("bank-unknown")
    assert cli.ADAPTER.staged_paper_review("unknown") is False


def test_review_pipeline_forwards_checkpoint_and_progress(monkeypatch):
    improve = Mock()
    review = Mock()
    monkeypatch.setattr(cli, "improve_questions_with_ollama", improve)
    monkeypatch.setattr(cli, "review_blueprint_difficulty", review)
    blueprint, syllabus, client, store = object(), object(), object(), object()
    progress = Mock()
    args = (blueprint, syllabus, "2", client, progress, store)
    assert cli.ADAPTER.improve(*args) is improve.return_value
    improve.assert_called_once_with(
        client, blueprint, syllabus, progress=progress, checkpoint_store=store
    )
    assert cli.ADAPTER.calibrate_difficulty(*args) is review.return_value
    review.assert_called_once_with(
        client,
        blueprint,
        syllabus,
        progress,
        checkpoint_store=store,
        improve_inline=False,
    )


def test_cli_bank_dispatch_and_output(monkeypatch, tmp_path, capsys):
    pdf = tmp_path / "paper.pdf"
    generate = Mock(return_value={"question_paper": pdf})
    monkeypatch.setattr(cli, "generate_package", generate)
    assert (
        cli.main(
            ["--paper", "bank-4.2", "--seed", "42", "--dry-run", "--out", str(tmp_path)]
        )
        == 0
    )
    kwargs = generate.call_args.kwargs
    assert kwargs["paper"] == "bank-4.2"
    assert kwargs["seed"] == 42
    assert kwargs["dry_run"] is True
    assert kwargs["output_dir"] == tmp_path
    assert capsys.readouterr().out.strip() == str(pdf)
    kwargs["progress"]("Loading")
    kwargs["progress"](GenerationUpdate("review", "Checking question 1"))
    assert capsys.readouterr().out.splitlines() == ["Loading", "Checking question 1"]


def test_script_entrypoint_defaults_to_paper_two(monkeypatch):
    run = Mock(return_value={})
    monkeypatch.setattr(family_adapter, "run_family_adapter", run)
    monkeypatch.setattr(notes, "cache_notes", Mock())
    monkeypatch.setattr(sys, "argv", ["cspapergen", "--dry-run"])
    with pytest.raises(SystemExit) as exc:
        runpy.run_path(cli.__file__, run_name="__main__")
    assert exc.value.code == 0
    assert run.call_args.kwargs["paper"] == "2"
    assert run.call_args.kwargs["output_dir"] == Path.home() / "Downloads"
    assert run.call_args.kwargs["dry_run"] is True


@pytest.mark.parametrize(
    "evidence",
    [
        [None, None, None],
        ["normal", "boundary", "  "],
        ["normal", "boundary", "NORMAL"],
        ["normal", "boundary", "unrelated"],
        ["normal", "boundary", "invalid", {}],
    ],
)
def test_practical_evidence_requires_all_categories(plugin, item, evidence):
    item.update(
        item_kind="practical-programming", language="Python", test_evidence=evidence
    )
    with pytest.raises(ValueError, match="test evidence"):
        plugin.solve(item)


def test_practical_evidence_accepts_descriptive_categories(plugin, item):
    item.update(
        item_kind="practical-programming",
        language="Python",
        test_evidence=["Invalid: text", " Normal: 5 ", "Boundary: 0"],
    )
    assert plugin.validate_item(item).passed


@pytest.mark.parametrize(
    "expression,limit", [("A" * 2049, "length"), ("¬" * 192 + "A", "token")]
)
def test_logic_expression_resource_limits(expression, limit):
    with pytest.raises(ValueError, match=limit):
        cs.truth_table(expression, variables=("A",))


def test_boolean_node_contract_matches_parser_shapes():
    from typing import get_args

    variants = get_args(cs.BooleanNode.__value__)
    shapes = [cs._BooleanParser(expr, {"A"}).parse() for expr in ("A", "¬A", "A+A")]
    assert [len(get_args(variant)) for variant in variants] == [
        len(node) for node in shapes
    ]
