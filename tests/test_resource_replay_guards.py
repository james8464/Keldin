"""Reject ambiguous candidate evidence and incompatible generator replays."""

import json
import random
import runpy
import sys
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from aqaaccountgen import case_data as cases
from aqaaccountgen import (
    numbering,
    scheme_policy,
)
from aqaaccountgen import selected_response as accounting
from aqaaccountgen import syllabus as account_syllabus
from aqabizgen import cli as biz_cli
from aqabizgen import configs as biz_cfg
from aqabizgen import financials
from aqabizgen import generator as biz
from aqabizgen import render_pdf as biz_pdf
from aqabizgen import syllabus as biz_syllabus
from aqaecongen import level_policy, written_tasks
from ocregen import cli as ocr_cli
from ocregen import investment_scenario as investment
from ocregen import market_structure_scenario as market
from ocregen import retrieval_choices as retrieval
from pastpapergen import (
    _cli_runtime,
    exam_dates,
    paper_configs,
    source_credit,
    stimulus_data,
)
from pastpapergen import assessment_contracts as contracts
from pastpapergen import cli as ed_cli
from pastpapergen import generator as edgen
from pastpapergen import models as ed_models
from pastpapergen import selection_contracts as selection
from pastpapergen import stimulus_diagrams as diagrams

from Backend.Core.exam_blueprints import MarkSchemePoint, QuestionRule
from Backend.Core.subjects.economics_contracts import EconomicsSource
from tests.support.edexcel import forced_part

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = str(ROOT / "Resources/configured-generators/generator")
if CONFIG_PATH not in sys.path:
    sys.path.insert(0, CONFIG_PATH)
import configuredgen.generator as configured  # noqa: E402
import configuredgen.models as configs  # noqa: E402
import configuredgen.render_pdf as config_pdf  # noqa: E402

VALUES = [100.0, 101.0, 102.0, 103.0, 104.0]


def record(**fields: Any) -> Any:
    return SimpleNamespace(**fields)


def syllabus_path(subject):
    return ROOT / f"Resources/{subject}/aqa/generator/data/syllabus.json"


@pytest.mark.parametrize(
    "case",
    [
        cases.AccountingSystemCase,
        cases.CostingCase,
        cases.ShareholderCase,
        cases.IncomeStatementCase,
        cases.PartnershipCase,
        cases.NonCurrentAssetCase,
        cases.SalesLedgerCase,
    ],
)
def test_incomplete_chart(case):
    args = () if case in (cases.CostingCase, cases.PartnershipCase) else ("Lane",)
    with pytest.raises(ValueError, match="five chart values"):
        case.from_chart_values(*args, VALUES[:-1])


def test_accounting_source_and_exact_division(monkeypatch):
    with pytest.raises(ValueError, match="notes"):
        cases._published_paragraphs({"notes": [" "]}, "notes")
    monkeypatch.setattr(
        cases.PartnershipCase,
        "appropriation_by_period",
        lambda self: {
            "first_period": {"residual_profit": 1},
            "second_period": {"residual_profit": 0},
        },
    )
    with pytest.raises(ValueError, match="exact partnership"):
        cases.PartnershipCase.from_chart_values(VALUES)


@pytest.mark.parametrize("index", [True, 1.5, 2, -1])
def test_printed_number_bounds(index):
    with pytest.raises(ValueError, match="index"):
        numbering.question_number("paper_2", "C", index)
    with pytest.raises(ValueError, match="Unknown"):
        numbering.question_number("other", "A", 0)


def test_misplaced_accounting_policy():
    q = record(authoring_context={"accounting_marking_policy": "other"})
    paper = record(
        paper_id="paper_1", sections=[record(id="A", options=[record(questions=[q])])]
    )
    with pytest.raises(ValueError, match="misplaced"):
        scheme_policy.paper_two_policy(paper)


@pytest.mark.parametrize(
    "marks,reason", [(1, "additional award"), (0, "only to a levels")]
)
def test_level_description_cannot_be_point_credit(marks, reason):
    scheme = [MarkSchemePoint(text="Level 1 (1): Some", marks=marks)]
    if not marks:
        scheme.append(MarkSchemePoint(text="Correct figure", marks=1))
    q = record(
        kind="analysis",
        marks=1,
        assessment_objectives={"AO1": 1},
        scheme_mode="points",
        structured_mark_scheme=scheme,
    )
    with pytest.raises(ValueError, match=reason):
        scheme_policy.question_rows(q)


def test_unprintable_accounting_choice(monkeypatch):
    rng = random.Random(1)
    with pytest.raises(ValueError, match="multi-step"):
        accounting.build_accounting_choice(0, rng)
    response = record(paper_one_prompt=None, journal_choices=["Debit"] * 4)
    monkeypatch.setattr(
        accounting, "derive_accounting_choice", lambda contract: response
    )
    with pytest.raises(ValueError, match="public wording"):
        accounting._fixed_classification_choice(rng, {})
    with pytest.raises(ValueError, match="public wording"):
        accounting.build_accounting_choice(5, rng)
    response.paper_one_prompt = "Which entry?"
    with pytest.raises(ValueError, match="ambiguous"):
        accounting.build_accounting_choice(5, rng)


@pytest.mark.parametrize(
    "subject,module",
    [
        ("accounting", account_syllabus),
        ("business", biz_syllabus),
        ("mathematics", configs),
    ],
)
def test_duplicate_topic(tmp_path, subject, module):
    raw = json.loads(syllabus_path(subject).read_text())
    raw["topics"].append(raw["topics"][0])
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps(raw))
    with pytest.raises(ValueError, match=r"duplicate|repeats"):
        module.load_syllabus(path)


def test_configured_paper_membership(tmp_path):
    with pytest.raises(ValueError, match="three points"):
        account_syllabus.Topic(id="a", title="a", points=[])
    path = syllabus_path("mathematics")
    with pytest.raises(ValueError, match="no paper"):
        configs.load_syllabus(path).paper("other")
    raw = json.loads(path.read_text())
    papers = raw["papers"]
    for change, reason in [
        ({"schema_version": 2}, "unsupported"),
        ({"papers": [*papers, papers[0]]}, "repeats"),
        ({"papers": [*papers, dict(papers[0], id="other")]}, "no syllabus topics"),
    ]:
        target = tmp_path / "invalid.json"
        target.write_text(json.dumps(raw | change))
        with pytest.raises(ValueError, match=reason):
            configs.load_syllabus(target)


def test_revision_and_legacy_business_layout(tmp_path):
    syllabus = biz_syllabus.load_syllabus(syllabus_path("business"))
    for number in ("1", "2", "3"):
        with pytest.raises(ValueError, match="revision"):
            biz.build_paper(
                biz_cfg.load_rule(number), syllabus, 1, case_revision="stale"
            )
    legacy = biz.build_paper(biz_cfg.load_rule("2"), syllabus, 1, legacy_paper_two=True)
    assert biz_pdf._paper_two_pages(legacy)
    with pytest.raises(ValueError, match="only AQA Business Paper 3"):
        biz_pdf.render_source_booklet(legacy, tmp_path / "unexpected.pdf")
    assert (
        "Cost"
        in biz_pdf._indicative_points(
            record(authoring_context={}, mark_scheme=["Cost"])
        )[0].getPlainText()
    )


def test_business_inputs():
    rng = random.Random(1)
    with pytest.raises(ValueError, match="distinct businesses"):
        biz._choose_business(rng, "paper_2", set(biz.BUSINESSES))
    with pytest.raises(ValueError, match="headings"):
        financials.restructuring_facts("bad")
    assert financials.restructuring_facts(
        "Feature | Before restructuring | After restructuring\nLevels of hierarchy | 3 | 3\nAverage span of control | 4 | 4"
    ) == ["Levels of hierarchy stays at 3.", "Average span of control stays at 4."]
    rule = QuestionRule(
        id="other", kind="calculation", marks=4, command_word="Calculate"
    )
    topic = record(id="cost", points=["cost"])
    with pytest.raises(ValueError, match="Unsupported financial"):
        biz._financial_calculation(rule, "Lane", VALUES)
    with pytest.raises(ValueError, match="distinct"):
        biz._essay_content(rule, topic, "cost", VALUES, rng)
    question = biz._written_question(rule, "1", topic, "Lane", 123, VALUES, rng)
    assert "performance data for Lane" in question.prompt


def test_statistics_and_render_evidence(tmp_path, monkeypatch):
    rule = QuestionRule(
        id="stats", kind="calculation", marks=10, command_word="Calculate"
    )
    question = configured._mathematics_question(
        rule,
        number=1,
        topic=record(id="statistics-1", title="Data"),
        rng=random.Random(1),
    )
    assert "State the median. State the range." in question.prompt
    monkeypatch.setattr(config_pdf.Paginator, "layout", lambda self, spec: spec)
    monkeypatch.setattr(
        config_pdf.ReportLabBackend,
        "render",
        lambda *args: record(selectable_text=False),
    )
    with pytest.raises(RuntimeError, match="usable PDF"):
        config_pdf._render(record(), tmp_path / "bad.pdf")


def test_review_limits_and_economics_tariffs():
    assert biz_cli.ADAPTER.staged_paper_review(record()).payload_bytes == 12000
    review = ocr_cli.ADAPTER.staged_paper_review(ocr_cli.load_rule("3"))
    assert review.payload_bytes == 12_000 and review.numbered_references
    assert review.verify_same_item_findings and review.verify_cross_item_findings
    assert ocr_cli.ADAPTER.staged_paper_review(record(id="unknown")) is False
    with pytest.raises(ValueError, match="tariff"):
        level_policy.level_rows(7)
    with pytest.raises(ValueError, match="profile"):
        written_tasks.profile_for("invalid")


def test_ocr_locked_slots(monkeypatch):
    first = record(
        authoring_context={
            "investment_scenario": True,
            "market_structure_scenario": True,
            "retrieval_competency": "other",
        }
    )
    section = record(id="A", options=[record(questions=[first])])
    paper = record(paper_id="paper_3", sections=[section], seed=1)
    for validate in (
        investment.validate_investment_scenario,
        market.validate_market_structure_scenario,
        retrieval.validate_retrieval_choices,
    ):
        with pytest.raises(ValueError, match="locked"):
            validate(paper)
    section.options = [
        record(
            questions=[
                record(
                    number=str(i),
                    authoring_context={"retrieval_competency": "X"}
                    if i in retrieval._RETRIEVAL
                    else {},
                )
            ]
        )
        for i in range(1, 31)
    ]
    monkeypatch.setattr(retrieval, "seeded_retrieval_choice", lambda *_: None)
    with pytest.raises(ValueError, match="retrieval question"):
        retrieval.validate_retrieval_choices(paper)


def test_balanced_positions_after_repeated_runs(monkeypatch):
    monkeypatch.setattr(random.Random, "shuffle", lambda self, values: values.sort())
    positions = retrieval.section_answer_positions(30, 1)
    assert sorted(positions.count(i) for i in range(4)) == [7, 7, 8, 8]
    assert all(len(set(positions[i : i + 4])) == 4 for i in range(0, 28, 4))


@pytest.mark.parametrize(
    "entry", ["pastpapergen.__main__", "keldin_edexcel.__main__", "pastpapergen.cli"]
)
@pytest.mark.filterwarnings("ignore:.*found in sys.modules.*:RuntimeWarning")
def test_edexcel_help(entry, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["paper", "--help"])
    with pytest.raises(SystemExit) as status:
        runpy.run_module(entry, run_name="__main__")
    assert status.value.code == 0
    assert "--paper" in capsys.readouterr().out


@pytest.mark.filterwarnings("ignore:.*found in sys.modules.*:RuntimeWarning")
def test_checkout_runtime(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "path", [path for path in sys.path if path != str(ROOT)])
    runpy.run_module("pastpapergen.render_pdf")
    assert sys.path.pop(0) == str(ROOT)
    monkeypatch.setattr(_cli_runtime.importlib.util, "find_spec", lambda _: None)
    _cli_runtime._prepare_runtime()
    assert sys.path.pop(0) == str(ROOT)
    monkeypatch.setattr(_cli_runtime, "__file__", str(tmp_path / "_cli_runtime.py"))
    with pytest.raises(RuntimeError, match="shared Keldin Backend"):
        _cli_runtime._prepare_runtime()


def test_edexcel_callbacks_and_namespace(tmp_path, monkeypatch):
    from unittest.mock import Mock

    generate = Mock()
    review = Mock()
    monkeypatch.setattr(ed_cli, "generate_questions_with_ollama", generate)
    monkeypatch.setattr(ed_cli, "review_blueprint_difficulty", review)
    args = tuple(record() for _ in range(6))
    blueprint, syllabus, _, client, progress, store = args
    ed_cli._improve(*args)
    generate.assert_called_once_with(
        client, blueprint, syllabus, progress=progress, checkpoint_store=store
    )
    assert ed_cli.ADAPTER.calibrate_difficulty
    ed_cli.ADAPTER.calibrate_difficulty(*args)
    review.assert_called_once_with(client, blueprint, syllabus, progress)
    monkeypatch.setattr(
        ed_cli, "generator_capability", lambda _: record(checkpoint_namespace=None)
    )
    with pytest.raises(ValueError, match="checkpoint namespace"):
        ed_cli.generate_package(
            paper="1",
            syllabus_path=tmp_path,
            output_dir=tmp_path,
            seed=1,
            model="test",
            ollama_url="",
            dry_run=True,
            checkpoint_path=tmp_path / "state",
        )


def test_unknown_paper():
    with pytest.raises(SystemExit, match="--paper"):
        ed_cli._normalise_paper_id("unknown")
    with pytest.raises(ValueError, match="Unknown"):
        paper_configs.load_builtin_paper_config("other")
    with pytest.raises(ValueError, match="Unknown"):
        exam_dates.economics_exam_schedule("other")


def test_missing_topic_pool(monkeypatch):
    from pastpapergen.syllabus import load_syllabus

    syllabus = load_syllabus(
        Path(edgen.__file__).parent.parent / "data/syllabus_seed.json"
    )
    config = paper_configs.load_builtin_paper_config("paper_1")
    monkeypatch.setattr(edgen, "_theme_plan", lambda *_: {})
    assert edgen.build_paper_blueprint(config, syllabus, 7).questions
    monkeypatch.setattr(edgen, "_topics_suitable_for_template", lambda *_: [])
    with pytest.raises(ValueError, match="suitable"):
        edgen.build_paper_blueprint(config, syllabus, 7)


def test_diagram_limits_and_labels():
    assert (
        ed_models.GraphParams.from_dict({"eq_price": "invalid"})
        == ed_models.GraphParams()
    )
    for price in ("bad", 1e308):
        with pytest.raises(ValueError, match=r"finite|representable"):
            diagrams._market({"eq_price": price}, kind="tariff_diagram")
    with pytest.raises(ValueError, match="domestic equilibrium"):
        diagrams._tariff_inputs({"eq_price": 100, "world_price": 90, "tariff": 10})
    assert (
        "upward throughout"
        in diagrams.printed_diagram_review_context(
            "ad_as_diagram", {"kind": "classical"}
        )[-1]
    )
    assert (
        "Subsidy cost"
        in diagrams.printed_diagram_review_context(
            "tax_subsidy_diagram", {"kind": "subsidy"}
        )[-1]
    )
    assert stimulus_data.line_chart_values("unknown") == []
    series = stimulus_data.line_chart_values("current_account_line_chart")
    assert series and series is not stimulus_data.line_chart_values(
        "current_account_line_chart"
    )


def test_deficit_and_option_collisions():
    part = record(prompt="Choose", options=[])
    source = record(kind="current_account_line_chart", values=[-2, 1])
    with pytest.raises(ValueError, match="deficit"):
        selection.selection_contract(part, source)
    source.values = [-1, -2]
    with pytest.raises(ValueError, match="interval"):
        selection.selection_contract(part, source)
    flat = record(kind="line_graph", labels=["A", "B"], values=[100, 100])
    with pytest.raises(ValueError, match="colliding"):
        selection.selection_contract(part, flat)


@pytest.mark.parametrize(
    ("readings", "error"),
    [
        (["100", "100"], "five distinct"),
        # Five distinct interior readings can still coincide after rounding.
        (["99", "100", "100.01", "100.02", "100.03", "100.04", "101"], "colliding"),
    ],
)
def test_rebased_choices_need_distinct_readings_and_printed_answers(readings, error):
    source = EconomicsSource(
        source_id="trade",
        kind="terms_of_trade_index_chart",
        values=[Decimal(value) for value in readings],
        unit="index",
        labels=[f"Year {year}" for year in range(1, len(readings) + 1)],
    )
    with pytest.raises(ValueError, match=error):
        contracts._bind_selection(
            record(source_reference="Figure 1"),
            record(prompt="Choose", options=[]),
            source,
            freight=False,
        )


def test_extract_and_input_required():
    question = record(
        topic_id="1.2.3", marks=5, source_reference="Figure 1", source_title="Market"
    )
    source = record(givens={})
    with pytest.raises(ValueError, match="designated extract"):
        source_credit.source_bound_points(question, source)
    question.source_reference = "Extract A"
    with pytest.raises(ValueError, match="Price change"):
        source_credit.source_bound_points(question, source)


def test_edexcel_allocation_must_match():
    question = forced_part("household_savings_line_chart", "calculate", 2)
    item = question.parts[0]
    contracts.validate_assessment_contract(record(source_instance=None), item)
    item.mark_breakdown = "AO1 1"
    with pytest.raises(ValueError, match="printed allocation"):
        contracts.validate_assessment_contract(question, item)
    item.assessment_objectives = {}
    item.assessment_contract["assessment_objectives"] = {}
    with pytest.raises(ValueError, match="incomplete tariff"):
        contracts.validate_assessment_contract(question, item)


def test_unemployment_prompt():
    kind = "unemployment_rate_bar_chart"
    assert "unemployment rises" in selection._contextual_options(kind, "")[0]
    question = forced_part(kind, "explain", 4, "2.1")
    assert "unemployment rises" in question.parts[0].prompt


@pytest.mark.parametrize(
    "data",
    [
        "Levels of hierarchy | 5 | 3",
        "Levels of hierarchy | 5 | 3\nLevels of hierarchy | 3 | 1\nAverage span of control | 5 | 8",
    ],
)
def test_restructuring_evidence_must_be_complete_and_unambiguous(data):
    with pytest.raises(ValueError, match="missing or duplicate"):
        financials.restructuring_facts(
            f"Feature | Before restructuring | After restructuring\n{data}"
        )
