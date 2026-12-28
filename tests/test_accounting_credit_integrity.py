"""Accounting credit must match the printed question, source data and tariff."""

import json
import random
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from aqaaccountgen import generator as gen
from aqaaccountgen import marking_policy as policy
from aqaaccountgen.cli import generate_package
from aqaaccountgen.configs import RULES
from aqaaccountgen.syllabus import Topic

from Backend.Core import accounting_scheme_content as scheme
from Backend.Core import pdf
from Backend.Core.exam_blueprints import GeneratedPaper, GeneratedQuestion, QuestionRule
from Backend.Core.layout_master import LayoutConformanceError
from Backend.Core.paper_review_contract import PaperFinding


@pytest.fixture(scope="module")
def papers(tmp_path_factory: pytest.TempPathFactory) -> dict[str, dict[str, Path]]:
    return {
        number: generate_package(
            paper=number,
            syllabus_path=Path("Resources/accounting/aqa/generator/data/syllabus.json"),
            output_dir=tmp_path_factory.mktemp("accounting" + number),
            seed=270100,
            dry_run=True,
        )
        for number in ("1", "2")
    }


def trade() -> GeneratedQuestion:
    return GeneratedQuestion(
        number="12",
        rule_id="explain_trade",
        marks=6,
        kind="analysis",
        topic_id="trade",
        command_word="Explain",
        prompt="Explain two benefits of trade discounts.",
        mark_scheme=[
            "Trade discounts",
            "Larger orders",
            "Repeat sales",
            "Level 3",
            "Level 2",
            "Level 1",
        ],
        assessment_objectives={"AO1": 6},
    )


def test_retained_trade_award_separates_context_and_reasons() -> None:
    q = policy.apply_marking_policy(trade())
    assert policy.source_content(q)[0]["role"] == "context"
    groups = q.authoring_context["grouped_level_policy"]["groups"]
    assert [g["observable_mark_points"][0] for g in groups] == [
        "Larger orders",
        "Repeat sales",
    ]
    assert [p.marks for p in policy.explicit_credit_points(q)] == [3, 3]
    groups[1]["maximum_mark"] = 4
    with pytest.raises(ValueError, match="reason groups differ"):
        policy.explicit_credit_points(q)


@pytest.mark.parametrize(
    ("update", "message"),
    [
        ({"mark_scheme": ["One reason"]}, "source reasoning chains"),
        ({"assessment_objectives": {}}, "one objective"),
        ({"assessment_objectives": {"AO1": 5}}, "differs from the tariff"),
        ({"marks": 5, "assessment_objectives": {"AO1": 5}}, "six marks"),
        ({"rule_id": "statement_extract"}, "wrong number of source routes"),
    ],
)
def test_rejects_bad_credit_allocations(update: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        policy.apply_marking_policy(trade().model_copy(update=update))


@pytest.mark.parametrize("role", [[], {}, None, "unknown"])
def test_invalid_source_roles(role: Any) -> None:
    q = trade()
    with pytest.raises(ValueError, match="missing"):
        policy.source_content(q)
    q.authoring_context["accounting_source_content"] = [
        {"role": role, "text": "Credit"}
    ]
    with pytest.raises(ValueError, match="malformed"):
        policy.source_content(q)


def test_mcq_without_valid_key_cannot_be_reordered_or_printed() -> None:
    q = trade().model_copy(
        update={"kind": "multiple_choice", "choices": ["A", "B", "C", "D"]}
    )
    assert policy.apply_marking_policy(q) is q
    with pytest.raises(ValueError, match="valid key"):
        policy.printed_mcq_rows([q])
    with pytest.raises(ValueError, match="valid answer"):
        gen._place_answer(q, 1)
    assert q.choices == ["A", "B", "C", "D"]


def test_unregistered_display_contracts_are_rejected() -> None:
    q = trade().model_copy(update={"rule_id": "unknown", "marks": 8})
    with pytest.raises(ValueError, match="No printed"):
        policy.printed_level_rows(q)
    with pytest.raises(LayoutConformanceError, match="no printed"):
        scheme._calculation_table(q, {"numeric_results": {}})
    with pytest.raises(LayoutConformanceError, match="whole-pound"):
        scheme._amount("2.1")


TOPIC = Topic(id="trade", title="Trade", points=["sales", "returns", "receivables"])
VALUES = [97.0, 103.0, 115.0, 109.0, 118.0]


def written(name: str, kind: str) -> GeneratedQuestion:
    rule = QuestionRule(id=name, kind=kind, command_word="Discuss", marks=25)
    return gen._written(
        "paper_2",
        rule,
        "17",
        TOPIC,
        "Lane Foods",
        123,
        VALUES,
        random.Random(3),
        prior_questions=[],
    )


def test_generic_analysis_and_evaluation_have_different_marking_routes() -> None:
    analysis = written("other", "analysis")
    assert "Lane Foods" in analysis.prompt
    assert len(analysis.mark_scheme) == 4
    evaluation = written("other", "extended_response")
    assert "justified conclusion" in evaluation.prompt
    assert [p[:7] for p in evaluation.mark_scheme if p.startswith("Level ")] == [
        f"Level {n}" for n in reversed(range(6))
    ]
    assert gen._variance_direction(0) == "nil"


def test_calculations_require_preceding_work_and_known_rules() -> None:
    with pytest.raises(ValueError, match="preceding ABC"):
        gen._costing_comparison("Lane Foods", [])
    with pytest.raises(ValueError, match="preceding material"):
        written("variance_3", "analysis")
    with pytest.raises(ValueError, match="unsupported accounting"):
        gen._management_calculation("other", "Lane Foods", VALUES)


def test_missing_contribution_inputs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        gen.CostingCase, "authoring_context", lambda self: {"source_data": None}
    )
    with pytest.raises(ValueError, match="Missing contribution"):
        written("contribution", "calculation")


def test_live_recall_requires_public_contract(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gen, "_recall_contract", lambda paper_one, index: None)
    rule = QuestionRule(
        id="mcq", kind="multiple_choice", marks=1, command_word="Select"
    )
    with pytest.raises(ValueError, match="lacks a public choice contract"):
        gen._mcq(
            "paper_1",
            rule,
            "2",
            1,
            TOPIC,
            random.Random(1),
            seed=1,
            live_choice_credit=True,
        )


def test_unknown_or_corrupt_peer_does_not_suppress_leakage(papers) -> None:
    package = json.loads(papers["2"]["assessment_package"].read_text())
    paper = GeneratedPaper.model_validate(package["blueprint"])
    indexed = {
        f"{q.number}@sections.{s}.options.{i}.questions.{j}": q
        for s, section in enumerate(paper.sections)
        for i, option in enumerate(section.options)
        for j, q in enumerate(option.questions)
    }
    target = next(k for k, q in indexed.items() if q.kind == "multiple_choice")
    peer = next(k for k, q in indexed.items() if q.rule_id == "budget")
    finding = PaperFinding(
        kind="answer_leakage",
        target_id=target,
        peer_id="missing",
        target_quote="A. £100",
        peer_quote="£100",
        reason="An input may disclose the answer",
    )
    assert not gen.redundant_budget_leakage(paper, RULES["paper_2"], finding)
    indexed[peer].authoring_context["numeric_input_contract"] = {object()}
    assert not gen.redundant_budget_leakage(
        paper, RULES["paper_2"], finding.model_copy(update={"peer_id": peer})
    )


@pytest.mark.parametrize(
    ("number", "change", "message"),
    [
        ("1", "subject", "cannot apply"),
        ("2", "subject", "cannot apply"),
        ("2", "budget", "mark budget differs"),
    ],
)
def test_wrong_package_identity_or_section_budget(
    papers, tmp_path: Path, number: str, change: str, message: str
) -> None:
    paths = papers[number]
    package = json.loads(paths["assessment_package"].read_text())
    if change == "subject":
        package["subject"] = "economics"
    else:
        package["blueprint"]["sections"][0]["candidate_marks"] = 999
        package["blueprint"]["sections"][0]["options"][0]["selection_context"] = {}
    modified = tmp_path / "package.json"
    modified.write_text(json.dumps(package))
    verify = (
        scheme.verify_accounting_scheme
        if number == "1"
        else scheme.verify_accounting_paper_two_scheme
    )
    with pytest.raises(LayoutConformanceError, match=message):
        verify(paths["mark_scheme"], modified, 26)


def test_structure_and_legacy_policy(papers, tmp_path: Path) -> None:
    paths = papers["1"]
    package = json.loads(paths["assessment_package"].read_text())
    paper = GeneratedPaper.model_validate(package["blueprint"])
    for section in paper.sections:
        for q in section.options[0].questions:
            q.authoring_context.pop("accounting_marking_policy", None)
    path = tmp_path / "legacy.json"
    path.write_text(json.dumps({"blueprint": paper.model_dump(mode="json")}))
    assert scheme.verify_accounting_scheme(paths["mark_scheme"], path, 26) is None
    with pytest.raises(LayoutConformanceError, match="different paper structure"):
        scheme._require_paper_shape(paper.model_copy(update={"total_marks": 999}))
    paper.sections[0].options.clear()
    with pytest.raises(LayoutConformanceError, match="one option"):
        scheme._require_paper_shape(paper)


@pytest.mark.parametrize(
    ("number", "index", "replacement", "message"),
    [
        ("1", 3, "", "body-empty"),
        ("1", 7, "Question Answer Mark", "omits choice credit"),
        ("1", 8, "Question 11", "omits the case heading"),
        ("2", 1, "General marking guidance", "missing guidance"),
    ],
)
def test_missing_printed_text(
    papers,
    monkeypatch: pytest.MonkeyPatch,
    number: str,
    index: int,
    replacement: str,
    message: str,
) -> None:
    paths = papers[number]
    original = pdf.Page.get_text

    def read(page: pdf.Page, *args: Any, **kwargs: Any) -> str:
        return replacement if page.number == index else original(page, *args, **kwargs)

    monkeypatch.setattr(pdf.Page, "get_text", read)
    verify = (
        scheme.verify_accounting_scheme
        if number == "1"
        else scheme.verify_accounting_paper_two_scheme
    )
    with pytest.raises(LayoutConformanceError, match=message):
        verify(paths["mark_scheme"], paths["assessment_package"], 26)


def test_case_page_contract_requires_every_part(
    papers, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = papers["1"]
    monkeypatch.delitem(scheme._CASE_PAGES, "11")
    with pytest.raises(LayoutConformanceError, match="missing or repeated case"):
        scheme.verify_accounting_scheme(
            paths["mark_scheme"], paths["assessment_package"], 26
        )


@pytest.mark.parametrize(
    ("missing", "message"),
    [(True, "no public-input check"), (False, "omits a derived figure")],
)
def test_every_solver_result_must_be_visible(
    papers, monkeypatch: pytest.MonkeyPatch, missing: bool, message: str
) -> None:
    paths = papers["1"]
    original = scheme.solve_accounting_calculation

    def solve(item: dict[str, Any]) -> dict[str, Any] | None:
        if missing:
            return None
        solution = original(item)
        assert solution
        solution["numeric_results"]["additional_total"] = 123456789
        return solution

    monkeypatch.setattr(scheme, "solve_accounting_calculation", solve)
    with pytest.raises(LayoutConformanceError, match=message):
        scheme.verify_accounting_scheme(
            paths["mark_scheme"], paths["assessment_package"], 26
        )


@pytest.mark.parametrize(
    ("unavailable", "message"),
    [(True, "requires table extraction"), (False, "empty credit table")],
)
def test_paper_two_requires_readable_credit_tables(
    papers, monkeypatch: pytest.MonkeyPatch, unavailable: bool, message: str
) -> None:
    paths = papers["2"]

    def unreadable(page: pdf.Page) -> SimpleNamespace:
        return SimpleNamespace(tables=[SimpleNamespace(extract=lambda: [[]])])

    monkeypatch.setattr(pdf.Page, "find_tables", None if unavailable else unreadable)
    with pytest.raises(LayoutConformanceError, match=message):
        scheme.verify_accounting_paper_two_scheme(
            paths["mark_scheme"], paths["assessment_package"], 26
        )
