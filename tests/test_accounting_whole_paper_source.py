import json
from copy import deepcopy
from itertools import combinations
from pathlib import Path

import pymupdf
import pytest
from aqaaccountgen.case_data import (
    IncomeStatementCase,
    NonCurrentAssetCase,
    PartnershipCase,
    SalesLedgerCase,
)
from aqaaccountgen.cli import _LIVE_ADAPTER
from aqaaccountgen.render_pdf import render_question_paper

from Backend.Core import assessment_package as packages
from Backend.Core.ai_assessment import _tasks
from Backend.Core.assessment_prompts import demand_item
from Backend.Core.paper_review_contract import PaperFinding
from Backend.Core.preview_presentation import preview_presentation
from Backend.Core.reference_demand import build_item_demand_target, profile_for
from Backend.Core.whole_paper_review import (
    WHOLE_PAPER_REVIEW_V1,
    ReviewedPaper,
    _addressed_payload,
    _cross_item_windows,
    _review_payload,
    _verify_cross_item_finding,
    _within_item_windows,
)


@pytest.fixture
def paper():
    syllabus = _LIVE_ADAPTER.load_syllabus(
        Path("Resources/accounting/aqa/generator/data/syllabus.json")
    )
    return _LIVE_ADAPTER.build(_LIVE_ADAPTER.load_rule("1"), syllabus, 26080100)


def _stored_blueprint(paper):
    return json.loads(json.dumps(paper.model_dump(mode="json"), sort_keys=True))


def test_standalone_credit_sale_and_share_issue_cannot_contradict(paper):
    blueprint = _stored_blueprint(paper)
    family = {"subject": "accounting_aqa", "paper_number": "1"}

    def claims():
        items = packages.whole_paper_review_items(blueprint, **family)
        return tuple(
            next(item for item in items if item.id.startswith(label))
            for label in ("08@", "09@")
        )

    sale, issue = claims()
    finding = PaperFinding(
        kind="contradiction",
        target_id=sale.id,
        peer_id=issue.id,
        target_quote="recorded as a debit to cash",
        peer_quote="deducted from share premium",
        reason="The transactions supposedly post opposite entries.",
    )

    class Reviewer:
        def generate_json(self, prompt):
            return {
                "relationship": "incompatible",
                "first_quote": finding.target_quote,
                "second_quote": finding.peer_quote,
            }

    reviewer = Reviewer()
    assert not _verify_cross_item_finding(finding, sale, issue, reviewer, None)

    # A rewritten claim may refer to a different case. Re-check the printed claims.
    questions = blueprint["sections"][0]["options"][0]["questions"]
    questions[8]["prompt"] += (
        " These are also the issue costs of the preceding transaction."
    )
    updated_sale, updated_issue = claims()
    assert _verify_cross_item_finding(
        finding, updated_sale, updated_issue, reviewer, None
    )


def test_accounting_cover_reads_candidate_details_before_footer(paper, tmp_path):
    path = tmp_path / "question-paper.pdf"
    with preview_presentation(True):
        render_question_paper(paper, path)
    with pymupdf.open(path) as pdf:
        blocks = pdf[0].get_text("blocks")
        data = next(
            i for i, block in enumerate(blocks) if "Candidate number" in block[4]
        )
        footer = next(
            i
            for i, block in enumerate(blocks)
            if "Unofficial independent practice" in block[4]
        )
        assert data < footer == len(blocks) - 1
        assert blocks[footer][1] > 800
        assert blocks[footer][4].splitlines()[-1] == "7127/1"


def test_sales_journal_is_visible_only_to_its_owned_review_items(paper):
    option = paper.sections[0].options[0]
    sales = SalesLedgerCase.from_chart_values(option.title, option.chart_values)
    family = {"subject": "accounting_aqa", "paper_number": "1"}
    reviewed = packages.whole_paper_review_items(paper, **family)
    legacy = packages.whole_paper_review_items(
        _stored_blueprint(paper), **family, policy=WHOLE_PAPER_REVIEW_V1
    )
    changed = {
        after.id.split("@", 1)[0]: after
        for before, after in zip(legacy, reviewed, strict=True)
        if before != after
    }
    assert {"13.1", "13.2"} <= set(changed)
    assert not ({"01", "11"} & set(changed))
    for item in (changed["13.1"], changed["13.2"]):
        visible = "\n".join(item.context)
        assert "Credit sales" in visible and "Returns by credit customers" in visible
        assert "Sales journal" not in visible and "Sales returns journal" not in visible
        assert f"£{sales.credit_sales:,}" in visible
        assert f"£{sales.sales_returns:,}" in visible
        assert f"£{sales.net_sales:,}" not in visible
        assert f"£{sales.closing_receivables:,}" not in visible
    assert _review_payload(reviewed) != _review_payload(legacy)


def test_staged_review_can_cover_every_pair_with_printed_sources(paper):
    reviewed = packages.whole_paper_review_items(
        paper, subject="accounting_aqa", paper_number="1"
    )
    cross = _cross_item_windows(reviewed)
    within = _within_item_windows(reviewed)
    by_id = {item.id for item in reviewed}
    assert {
        source.item_id for window in within for source in window.references.values()
    } == by_id
    prompt_pairs: set[frozenset[str]] = set()
    exposure_pairs: set[tuple[str, str]] = set()
    for window in cross:
        if "answer_leakage" in window.kinds:
            exposure_pairs.update(
                (a, b)
                for a, first in window.references.items()
                for b, second in window.references.items()
                if first.field != "mark_scheme"
                and second.field == "mark_scheme"
                and first.item_id != second.item_id
            )
        if "duplicate_demand" not in window.kinds:
            continue
        owners = {
            source.item_id
            for source in window.references.values()
            if source.field == "prompt"
        }
        prompt_pairs.update(frozenset(pair) for pair in combinations(owners, 2))
    assert prompt_pairs == {frozenset(pair) for pair in combinations(by_id, 2)}
    _, references = _addressed_payload(reviewed)
    assert exposure_pairs == {
        (a, b)
        for a, first in references.items()
        for b, second in references.items()
        if first.field != "mark_scheme"
        and second.field == "mark_scheme"
        and first.item_id != second.item_id
    }


def test_assets_and_income_statement_use_the_actual_printed_inputs(paper):
    section_a = paper.sections[0].options[0]
    section_b = paper.sections[1].options[0]
    assets = NonCurrentAssetCase.from_chart_values(
        section_a.title, section_a.chart_values
    )
    income = IncomeStatementCase.from_chart_values(
        section_b.title, section_b.chart_values
    )
    items = {
        item.id.split("@", 1)[0]: "\n".join(item.context)
        for item in packages.whole_paper_review_items(
            paper, subject="accounting_aqa", paper_number="1"
        )
    }
    assert f"£{assets.plant_purchase:,}" in items["12"]
    assert "reducing-balance method" in items["12"]
    assert items["14.1"] == items["14.2"]
    for key in ("14.1", "14.2"):
        assert f"£{income.supplier_invoice:,}" in items[key]
        assert f"£{income.revenue:,}" in items[key]
        assert f"£{income.profit_for_year:,}" not in items[key]
    for unrelated in ("11", "13.1", "15.1"):
        assert f"£{income.supplier_invoice:,}" not in items[unrelated]


def test_partnership_context_follows_the_printed_question_dependencies(paper):
    option = paper.sections[1].options[0]
    case = PartnershipCase.from_chart_values(option.chart_values)
    items = {
        item.id.split("@", 1)[0]: "\n".join(item.context)
        for item in packages.whole_paper_review_items(
            paper, subject="accounting_aqa", paper_number="1"
        )
    }
    for key in ("15.1", "15.2", "15.3"):
        assert f"£{case.goodwill:,}" in items[key]
        assert "80%" in items[key] and "nearest £100" in items[key]
        for amount in (*case.cash_withdrawn.values(), *case.target_capital.values()):
            assert f"£{amount:,}" not in items[key]
    assert f"£{case.profit_for_year:,}" not in items["15.1"]
    for key in ("15.2", "15.3"):
        assert f"£{case.profit_for_year:,}" in items[key]
        assert "closing balances from 15.1" in items[key]
    assert f"£{case.goodwill:,}" not in items["14.1"]


def test_decision_cases_only_expose_their_published_inputs(paper):
    option = paper.sections[2].options[0]
    option.questions[0].authoring_context["verified_answers"] = {
        "private": "not printed system answer"
    }
    source = option.questions[1].authoring_context["candidate_source"]
    source["market_data"]["private_calculation"] = "not printed market answer"
    items = {
        item.id.split("@", 1)[0]: "\n".join(item.context)
        for item in packages.whole_paper_review_items(
            paper, subject="accounting_aqa", paper_number="1"
        )
    }
    assert "subscription increases" in items["16"]
    assert "buyback" not in items["16"]
    assert "not printed system answer" not in items["16"]
    assert "equipment" in items["17"]
    assert source["comparator"]["name"] in items["17"]
    assert "not printed market answer" not in items["17"]
    assert "subscription increases" not in items["17"]


def test_paper_two_review_uses_each_printed_decision_case_without_unprinted_extracts():
    syllabus = _LIVE_ADAPTER.load_syllabus(
        Path("Resources/accounting/aqa/generator/data/syllabus.json")
    )
    paper = _LIVE_ADAPTER.build(_LIVE_ADAPTER.load_rule("2"), syllabus, 270101)
    blueprint = _stored_blueprint(paper)
    option = blueprint["sections"][2]["options"][0]
    option["stimulus"] = ["Unprinted trader planning extract."]
    family = {"subject": "accounting_aqa", "paper_number": "2"}
    items = {
        item.id.split("@", 1)[0]: "\n".join(item.context)
        for item in packages.whole_paper_review_items(blueprint, **family)
    }
    assert "sole trader" in items["16"]
    assert "subscription increases" in items["16"]
    assert "Ashdown Packaging plc" in items["17"]
    assert "Northbridge plc" in items["17"]
    assert "Bracken Retail" not in items["17"]
    assert "Unprinted trader planning extract." not in items["16"]
    assert "Unprinted trader planning extract." not in items["17"]
    legacy = packages.whole_paper_review_items(
        blueprint, **family, policy="whole-paper-review-v2"
    )
    assert "Unprinted trader planning extract." in legacy[-1].context


def test_new_paper_two_blueprint_has_no_unprinted_section_c_extracts():
    syllabus = _LIVE_ADAPTER.load_syllabus(
        Path("Resources/accounting/aqa/generator/data/syllabus.json")
    )
    paper = _LIVE_ADAPTER.build(_LIVE_ADAPTER.load_rule("2"), syllabus, 270101)
    assert paper.sections[2].options[0].stimulus == []


def test_repeated_cash_choice_does_not_disclose_a_printed_budget_input():
    syllabus = _LIVE_ADAPTER.load_syllabus(
        Path("Resources/accounting/aqa/generator/data/syllabus.json")
    )
    rule = _LIVE_ADAPTER.load_rule("2")
    paper = _LIVE_ADAPTER.build(rule, syllabus, 123)
    findings_policy = getattr(_LIVE_ADAPTER, "redundant_whole_paper_finding", None)
    assert findings_policy is not None
    choice = paper.sections[0].options[0].questions[3]
    quote = f"{'ABCD'[choice.choices.index('£40,000')]}. £40,000"
    finding = PaperFinding(
        kind="answer_leakage",
        target_id="04@sections.0.options.0.questions.3",
        peer_id="13@sections.0.options.0.questions.13",
        target_quote=quote,
        peer_quote="£40,000 + (−£102,000) = −£62,000",
        reason="The option repeats the opening cash supplied in Question 13.",
    )
    assert findings_policy(paper, rule, finding)
    assert not findings_policy(
        paper, rule, finding.model_copy(update={"target_quote": "B. £100,000"})
    )
    assert not findings_policy(
        paper, rule, finding.model_copy(update={"kind": "duplicate_demand"})
    )
    assert not findings_policy(
        paper,
        rule,
        finding.model_copy(update={"target_quote": f"{quote} closing cash"}),
    )
    assert not findings_policy(
        paper,
        rule,
        finding.model_copy(update={"peer_id": "05@sections.0.options.0.questions.4"}),
    )
    missing_given = deepcopy(paper)
    receiver = missing_given.sections[0].options[0].questions[13]
    receiver.prompt = receiver.prompt.replace(
        "opening cash £40,000", "opening cash unknown"
    )
    assert not findings_policy(missing_given, rule, finding)
    wrong_source = deepcopy(paper)
    receiver = wrong_source.sections[0].options[0].questions[13]
    receiver.authoring_context["source_data"]["opening_cash"] = 41_000
    assert not findings_policy(wrong_source, rule, finding)

    negated = deepcopy(paper)
    receiver = negated.sections[0].options[0].questions[13]
    receiver.prompt = receiver.prompt.replace(
        "Sales receipts are", "It is not true that Sales receipts are"
    )
    assert not findings_policy(negated, rule, finding)

    malformed = deepcopy(paper)
    receiver = malformed.sections[0].options[0].questions[13]
    receiver.authoring_context["numeric_input_contract"]["version"] = True
    assert not findings_policy(malformed, rule, finding)


@pytest.mark.parametrize(("section_index", "number"), [(0, "11"), (1, "15.2")])
def test_paper_two_review_limits_old_blueprints_to_printed_extracts(
    section_index, number
):
    syllabus = _LIVE_ADAPTER.load_syllabus(
        Path("Resources/accounting/aqa/generator/data/syllabus.json")
    )
    paper = _LIVE_ADAPTER.build(_LIVE_ADAPTER.load_rule("2"), syllabus, 270101)
    blueprint = _stored_blueprint(paper)
    if number == "11":
        # Saved papers predate the standalone accounting-standards wording.
        option = blueprint["sections"][0]["options"][0]
        question = next(q for q in option["questions"] if q["rule_id"] == "frc")
        question["prompt"] = (
            f"Explain one benefit to investors of {option['title']} preparing "
            "its financial statements in accordance with accounting standards."
        )
        question["source_dependency"] = None
    stimulus = blueprint["sections"][section_index]["options"][0]["stimulus"]
    printed = stimulus[0]
    unprinted = "Unprinted second extract."
    stimulus[:] = [printed, unprinted]
    family = {"subject": "accounting_aqa", "paper_number": "2"}
    current = packages.whole_paper_review_items(blueprint, **family)
    legacy = packages.whole_paper_review_items(
        blueprint, **family, policy="whole-paper-review-v2"
    )
    current_item = next(item for item in current if item.id.startswith(f"{number}@"))
    legacy_item = next(item for item in legacy if item.id.startswith(f"{number}@"))
    assert current_item.context == (printed,)
    assert legacy_item.context == (f"{printed} {unprinted}",)
    assert next(item for item in current if item.id.startswith("01@")).context == ()


@pytest.mark.parametrize("seed", [123, 270101])
def test_accounting_standards_credit_does_not_depend_on_section_extract(seed):
    syllabus = _LIVE_ADAPTER.load_syllabus(
        Path("Resources/accounting/aqa/generator/data/syllabus.json")
    )
    paper = _LIVE_ADAPTER.build(_LIVE_ADAPTER.load_rule("2"), syllabus, seed)
    tasks = {
        task.question.rule_id: task
        for task in _tasks(paper, {topic.id: topic for topic in syllabus.topics})
    }
    item = demand_item(tasks["frc"])
    profile = profile_for(_LIVE_ADAPTER.id, "2")
    target = build_item_demand_target(item, profile)
    assert item["assessment_objectives"] == {"AO1": 3}
    assert item["context"] == []
    assert "explain" in target.required_cognitive_operations
    assert "contextualise" not in target.required_cognitive_operations
    assert demand_item(tasks["limitation"])["context"]
    review = packages.whole_paper_review_items(
        paper, subject="accounting_aqa", paper_number="2"
    )
    assert next(item for item in review if item.id.startswith("11@")).context == ()
    assert next(item for item in review if item.id.startswith("12.2@")).context


def test_new_paper_two_stores_only_the_printed_sections_a_and_b_extracts():
    syllabus = _LIVE_ADAPTER.load_syllabus(
        Path("Resources/accounting/aqa/generator/data/syllabus.json")
    )
    paper = _LIVE_ADAPTER.build(_LIVE_ADAPTER.load_rule("2"), syllabus, 270101)
    for section in paper.sections[:2]:
        option = section.options[0]
        (printed,) = option.stimulus
        assert printed.startswith(f"Extract 1. {option.title} ")
        for question in option.questions:
            source = question.authoring_context.get("candidate_source", {})
            if source.get("source_type") == "accounting_printed_section_extract_v1":
                assert source["printed_extract"] == printed


@pytest.mark.parametrize(
    ("paper_number", "old_policy"),
    [("1", WHOLE_PAPER_REVIEW_V1), ("2", "whole-paper-review-v2")],
)
def test_package_receipt_requires_current_source_for_current_publication(
    paper, tmp_path, monkeypatch, paper_number, old_policy
):
    # This seeded fixture does not use live model difficulty calibration.
    monkeypatch.setattr(packages, "_reference_demand_audit", lambda **kwargs: None)
    path = tmp_path / "receipt.json"
    if paper_number == "2":
        syllabus = _LIVE_ADAPTER.load_syllabus(
            Path("Resources/accounting/aqa/generator/data/syllabus.json")
        )
        paper = _LIVE_ADAPTER.build(_LIVE_ADAPTER.load_rule("2"), syllabus, 270101)
    family = {"subject": "accounting_aqa", "paper_number": paper_number}
    identity = dict(**family, preview=False, provider="fixture", model="fixture")
    current = ReviewedPaper(packages.whole_paper_review_items(paper, **family), ())
    legacy = ReviewedPaper(
        packages.whole_paper_review_items(
            _stored_blueprint(paper), **family, policy=old_policy
        ),
        (),
    )
    with pytest.raises(ValueError, match="review evidence"):
        packages.write_assessment_package(
            paper, path, **identity, whole_paper_review=legacy
        )
    assert not path.exists()
    packages.write_assessment_package(
        paper, path, **identity, whole_paper_review=current
    )
    document = json.loads(path.read_text(encoding="utf-8"))
    receipt = document["whole_paper_review"]
    assert receipt["policy"] != old_policy
    packages.validate_assessment_package(
        path, **identity, require_whole_paper_review=True
    )

    def write_receipt(value):
        document["whole_paper_review"] = value
        path.write_text(json.dumps(document), encoding="utf-8")

    write_receipt(legacy.receipt(policy=old_policy))
    original = path.read_bytes()
    packages.validate_assessment_package(path, **identity)
    assert path.read_bytes() == original
    with pytest.raises(ValueError, match="review evidence"):
        packages.validate_assessment_package(
            path, **identity, require_whole_paper_review=True
        )
    for altered in (
        {**receipt, "policy": "unknown"},
        {
            **receipt,
            "reviewed_content_sha256": legacy.receipt(policy=old_policy)[
                "reviewed_content_sha256"
            ],
        },
    ):
        write_receipt(altered)
        with pytest.raises(ValueError, match="review evidence"):
            packages.validate_assessment_package(path, **identity)


@pytest.mark.parametrize("seed", [123, 26080100, 270100])
def test_retirement_then_appropriation_use_only_published_figures(seed):
    from Backend.Core.subjects.accounting import solve_accounting_calculation
    from tests.test_shared_numeric_integrity import accounting_tasks

    tasks = {
        task.question.number: task.question.model_dump(mode="json")
        for task in accounting_tasks("paper_1", seed, live_choice_credit=True)
    }
    retirement = tasks["15.1"]
    appropriation = tasks["15.2"]
    source = retirement["authoring_context"]["source_data"]
    interest = appropriation["authoring_context"]["source_data"]
    assert "target_capital" not in source and "capital_balances" not in interest
    assert interest["retirement"] == source
    solved = solve_accounting_calculation(retirement)
    allocated = solve_accounting_calculation(appropriation)
    assert solved and allocated
    for name, share in source["new_profit_sharing_ratio"].items():
        goodwill = source["goodwill"]
        adjusted = (
            source["opening_capital"][name]
            + goodwill * share // 6
            - goodwill * share // 5
        )
        retained = ((adjusted * 80 + 5000) // 10000) * 100
        assert solved["numeric_results"][f"{name}_closing_capital"] == retained
        assert (
            solved["numeric_results"][f"{name}_cash_withdrawn"] == adjusted - retained
        )
        assert (
            allocated["numeric_results"][f"second_period_{name}_capital_interest"]
            == retained * interest["capital_interest_rate_percent"] * 4 // 1200
        )
    source["target_capital"] = {"Alex": 100, "Morgan": 200}
    with pytest.raises(ValueError, match="retention terms"):
        solve_accounting_calculation(retirement)
    interest["retirement"]["retained_percent"] = 90
    with pytest.raises(ValueError, match="retention terms"):
        solve_accounting_calculation(appropriation)
