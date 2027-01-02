"""Failure boundaries for calibration evidence and subject marking contracts."""

import json
from decimal import Decimal
from pathlib import Path
from typing import Any, TypedDict

import pytest

from Backend.Core import psychometrics as metrics
from Backend.Core.subjects import accounting_selected_response as accounting
from Backend.Core.subjects import mathematics as maths


class _Form(TypedDict):
    family: str
    paper: str
    form_id: str


FORM = _Form(family="mathematics", paper="1", form_id="trial-1")


@pytest.mark.parametrize(
    ("key", "value", "message"),
    [
        ("schema_version", 2, "unsupported"),
        ("status", "provisional", "status"),
        ("thresholds", {}, "incomplete"),
        ("minimum_candidates", 2.5, "integer"),
        ("minimum_candidates", True, "numeric"),
        ("minimum_group_responses", 0, "positive"),
        ("minimum_reliability", 1.01, "proportion"),
        ("minimum_acceptable_facility", 1, "facility bounds"),
        ("policy_id", " ", "id is required"),
        ("status", "approved", "assessment-specialist"),
    ],
)
def test_invalid_policy(tmp_path: Path, key: str, value: Any, message: str) -> None:
    policy = json.loads(metrics.DEFAULT_POLICY_PATH.read_text())
    section = policy if key in policy else policy["thresholds"]
    section[key] = value
    source = tmp_path / "policy.json"
    source.write_text(json.dumps(policy))
    with pytest.raises(ValueError, match=message):
        metrics.load_calibration_policy(source)


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ("", "no response rows"),
        (" ,q,1,2,5", "blank identity"),
        ("a,q,1,2,no", "non-numeric"),
        ("a,q,1,inf,5", "non-finite score"),
        ("a,q,1,2,0", "invalid timing"),
        ("a,q,1,2,nan", "invalid timing"),
    ],
)
def test_invalid_response_csv(tmp_path: Path, row: str, message: str) -> None:
    path = tmp_path / "scores.csv"
    path.write_text(f"candidate_id,item_id,score,max_score,time_seconds\n{row}\n")
    with pytest.raises(ValueError, match=message):
        metrics.load_responses(path)


def test_response_csv_schema_and_whitespace(tmp_path: Path) -> None:
    path = tmp_path / "responses.csv"
    path.write_text("item_id,score\nq,1\n")
    with pytest.raises(ValueError, match="missing columns: candidate_id, max_score"):
        metrics.load_responses(path)
    path.write_text(
        "candidate_id,item_id,score,max_score,time_seconds,group,marker_id\n"
        " a , q ,1,2,5.5, East , m1 \nb,q,0,2,,,\n"
    )
    assert metrics.load_responses(path) == [
        metrics.Response("a", "q", 1, 2, 5.5, "East", "m1"),
        metrics.Response("b", "q", 0, 2),
    ]


@pytest.mark.parametrize(
    ("other", "message"),
    [
        (metrics.Response("b", "q", 1, 2), "inconsistent maximum marks"),
        (metrics.Response("a", "r", 1, 1, group="East"), "inconsistent groups"),
    ],
)
def test_calibration_rejects_inconsistent_rows(
    other: metrics.Response, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        metrics.calibrate_responses(
            [metrics.Response("a", "q", 0, 1, group="West"), other], **FORM
        )


@pytest.mark.parametrize("complete", [False, True])
def test_reliability_requires_complete_rows_and_total_variance(complete: bool) -> None:
    rows = [
        metrics.Response("a", "q", 0, 1),
        metrics.Response("a", "r", 1, 1),
        metrics.Response("b", "q", 1, 1),
    ]
    if complete:
        rows.append(metrics.Response("b", "r", 0, 1))
    data = metrics.calibrate_responses(rows, **FORM)
    assert data["form"]["cronbach_alpha"] is None
    assert data["checks"]["internal_consistency"] is False


def test_manual_review_needs_attribution() -> None:
    with pytest.raises(ValueError, match="reviewer, role, and date"):
        metrics.calibrate_responses(
            [metrics.Response("a", "q", 0, 1)], review={"approved": True}, **FORM
        )


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"schema_version": 2}, "unsupported"),
        ({"paper": "2"}, "exact form"),
        ({"checks": {}}, "invalid checks"),
        ({"difficulty_independently_verified": True}, "conclusion contradicts"),
    ],
)
def test_calibration_enforces_contract_even_with_matching_fingerprint(
    tmp_path: Path, change: dict[str, Any], message: str
) -> None:
    data = metrics.calibrate_responses([metrics.Response("a", "q", 0, 1)], **FORM)
    data.update(change)
    del data["evidence_fingerprint"]
    data["evidence_fingerprint"] = metrics.evidence_fingerprint(data)
    path = metrics.write_calibration(data, tmp_path / "trial" / "results.json")
    with pytest.raises(ValueError, match=message):
        metrics.validate_calibration(path, **FORM)


@pytest.mark.parametrize(
    ("candidate", "expected", "message"),
    [
        (
            maths.MathematicalAnswer("1", "g"),
            maths.MathematicalAnswer("1", "kg"),
            "unit",
        ),
        (
            maths.MathematicalAnswer("1//2"),
            maths.MathematicalAnswer("1/2"),
            "invalid mathematical",
        ),
        (
            maths.MathematicalAnswer("x+1"),
            maths.MathematicalAnswer("x"),
            "symbolically",
        ),
        (
            maths.MathematicalAnswer("2"),
            maths.MathematicalAnswer("1"),
            "exceeds tolerance",
        ),
        (
            maths.MathematicalAnswer("1/2"),
            maths.MathematicalAnswer("0.5", significant_figures=1),
            "required significant",
        ),
        (
            maths.MathematicalAnswer("1" * 1025),
            maths.MathematicalAnswer("1", significant_figures=1),
            "required significant",
        ),
    ],
)
def test_answer_mismatch(
    candidate: maths.MathematicalAnswer,
    expected: maths.MathematicalAnswer,
    message: str,
) -> None:
    result = maths.compare_mathematical_answers(candidate, expected)
    assert not result.equivalent
    assert message in result.diagnostics[0]


def test_malformed_numeric_metadata() -> None:
    raw: Any = "bad"
    result = maths.compare_mathematical_answers(
        maths.MathematicalAnswer("1", tolerance=raw), maths.MathematicalAnswer("1")
    )
    assert not result.equivalent
    assert "tolerance" in result.diagnostics[0]
    with pytest.raises(ValueError, match="significant figures"):
        maths.round_to_significant_figures(Decimal("1"), True)


RULE = {"code": "M1", "description": "Collect like terms"}
ITEM = {
    "question": "Simplify x+x",
    "marks": 1,
    "answer": "x+x",
    "variables": ["x"],
    "marking_rules": [RULE],
}


@pytest.mark.parametrize(
    ("item", "message"),
    [
        (None, "object"),
        ({}, "question text"),
        ({**ITEM, "marks": 2}, "rule count"),
        ({**ITEM, "answer": "sin"}, "mathematical value"),
        ({**ITEM, "answer": "y"}, "undeclared symbol"),
        ({**ITEM, "variables": ["_x"]}, "variable name"),
        ({**ITEM, "answer": "1e309"}, "finite numbers"),
        ({**ITEM, "marking_rules": "M1"}, "must be a list"),
        ({**ITEM, "marking_rules": ["M1"]}, "must be an object"),
        ({**ITEM, "marking_rules": [RULE, RULE]}, "must be unique"),
        (
            {**ITEM, "marking_rules": [{**RULE, "depends_on": ["M2"]}]},
            "unknown dependency",
        ),
    ],
)
def test_solver_rejects_malformed_items(item: Any, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        maths.MathematicsPlugin().solve(item)


def test_validated_solution_and_scheme() -> None:
    plugin = maths.FurtherMathematicsPlugin()
    assert str(plugin.solve(ITEM)) == "2*x"
    assert plugin.calibration_features(ITEM)["subject"] == "further-mathematics"
    assert plugin.validate_scheme(ITEM, {"marking_rules": [RULE]}).passed
    for scheme in (None, {}, {"marking_rules": [None]}):
        assert not plugin.validate_scheme(ITEM, scheme).passed
    with pytest.raises(ValueError, match="unknown marking rule"):
        maths.MarkAward.from_observed((), {"M1"})


def test_mathematical_visual_contract() -> None:
    plugin = maths.MathematicsPlugin()
    assert plugin.render_visual({"kind": "plot"}) == {"kind": "plot"}
    with pytest.raises(ValueError, match="object"):
        plugin.render_visual(None)
    with pytest.raises(ValueError, match="unsupported"):
        plugin.render_visual({"kind": "video"})


@pytest.mark.parametrize("expression", ["1/0", "0/0", "x+1/0", "log(0)"])
def test_undefined_answer_cannot_be_a_marking_key(expression: str) -> None:
    plugin = maths.MathematicsPlugin()
    item = {**ITEM, "answer": expression}
    assert not plugin.validate_item(item).passed
    with pytest.raises(ValueError, match="undefined or infinite"):
        plugin.solve(item)


def test_malformed_scheme_and_visual_inputs() -> None:
    plugin = maths.MathematicsPlugin()
    assert not plugin.validate_scheme(None, {}).passed
    with pytest.raises(ValueError, match="unsupported"):
        plugin.render_visual({"kind": []})


@pytest.mark.parametrize("evaluation", ["NaN", "unevaluated"])
def test_invalid_numeric_evaluation_cannot_earn_credit(
    monkeypatch: pytest.MonkeyPatch, evaluation: str
) -> None:
    import sympy

    monkeypatch.setattr(sympy, "N", lambda value, precision: evaluation)
    result = maths.compare_mathematical_answers(
        maths.MathematicalAnswer("1"), maths.MathematicalAnswer("2")
    )
    assert not result.equivalent
    assert result.diagnostics == ("numeric difference is not finite",)


@pytest.mark.parametrize(
    ("section", "key", "value", "message"),
    [
        ("policy", "policy_id", "other", "different threshold policy"),
        ("thresholds", "minimum_candidates", 1, "thresholds contradict"),
        ("checks", "policy_approved", True, "approval contradicts"),
    ],
)
def test_calibration_rechecks_policy(
    tmp_path: Path, section: str, key: str, value: Any, message: str
) -> None:
    data = metrics.calibrate_responses([metrics.Response("a", "q", 1, 1)], **FORM)
    data[section][key] = value
    del data["evidence_fingerprint"]
    data["evidence_fingerprint"] = metrics.evidence_fingerprint(data)
    path = metrics.write_calibration(data, tmp_path / "trial.json")
    with pytest.raises(ValueError, match=message):
        metrics.validate_calibration(path, **FORM)


@pytest.mark.parametrize(
    ("operation", "inputs", "message"),
    [
        (
            "carriage_gross_profit",
            dict(
                revenue="50",
                opening_inventory="5",
                purchases="4",
                purchase_returns="7",
                carriage_inwards="1",
                carriage_outwards="1",
                closing_inventory="2",
            ),
            "inconsistent public inputs",
        ),
        (
            "sale_or_return_gross_profit",
            dict(
                revenue="30",
                opening_inventory="50",
                purchases="2",
                closing_inventory_excluding_return="4",
                sale_or_return_selling_price="40",
                markup_percent_on_cost="25",
            ),
            "inconsistent public inputs",
        ),
        ("credit_sale_correction", {"credit_sale": "0"}, "positive"),
        ("credit_sale_correction", {"credit_sale": "1.25"}, "whole-pound"),
        (
            "net_share_premium",
            dict(
                shares_issued="100",
                nominal_value_pence="100",
                issue_price_pence="110",
                issue_costs="11",
            ),
            "inconsistent public inputs",
        ),
        ("prime_entry_book", {"transaction": "unknown"}, "Unknown public"),
        ("accruals_concept", {"recognition_basis": "paid"}, "income is earned"),
        ("gearing_finance", {"measure": "liquidity"}, "gearing measure"),
        ("professional_integrity", {"ethical_requirement": "independence"}, "honesty"),
        ("paper_two_recall", {"fact": "unlisted"}, "supported public fact"),
        (
            "gross_profit_margin_formula",
            {"measure": "net_profit_margin"},
            "gross profit margin",
        ),
        ("liquidity_ratio_definition", {"measure": "inventory"}, "inventory treatment"),
        ("standard_production_cost", {"basis": "actual"}, "per-unit benchmark"),
    ],
)
def test_inconsistent_accounting_inputs(
    operation: accounting.AccountingOperation, inputs: dict[str, str], message: str
) -> None:
    raw = accounting.accounting_selected_response_contract(operation, inputs)
    with pytest.raises(ValueError, match=message):
        accounting.derive_accounting_choice(raw)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"planned_unit_cost": "10"}, "distinct positive amounts"),
        ({"planned_unit_cost": "110"}, "must exceed"),
        ({"planned_quantity": "5", "unit_price": "30"}, "distinct choices"),
    ],
)
def test_ambiguous_planned_cost_choices(changes: dict[str, str], message: str) -> None:
    inputs = {
        "planned_total_cost": "100",
        "unit_price": "40",
        "previous_unit_cost": "10",
        **changes,
    }
    raw = accounting.accounting_selected_response_contract(
        "planned_standard_production_cost", inputs
    )
    with pytest.raises(ValueError, match=message):
        accounting.planned_standard_production_cost_prompt(raw)


def test_rejects_unrelated_contract_and_unverifiable_transaction() -> None:
    raw = accounting.accounting_selected_response_contract(
        "credit_sale_correction", {"credit_sale": "0"}
    )
    with pytest.raises(ValueError, match="own public contract"):
        accounting.material_variance_prompt(raw)
    with pytest.raises(ValueError, match="planned standard production"):
        accounting.planned_standard_production_cost_prompt(raw)
    assert accounting.accounting_standalone_transaction(raw, "Sale") is None
    assert accounting.accounting_standalone_transaction(None, "Sale") is None
    assert accounting.accounting_choice_workload_scope({}, "Sale") is None


def test_standard_cost_requires_exact_prompt_and_choice_domain() -> None:
    raw = accounting.accounting_selected_response_contract(
        "standard_production_cost", {"basis": "standard_per_unit"}
    )
    working = accounting.derive_accounting_choice(raw)
    item: dict[str, Any] = {
        "authoring_context": {"selected_response_contract": raw},
        "prompt": accounting.STANDARD_PRODUCTION_COST_PROMPT,
        "kind": "multiple_choice",
        "marks": 1,
        "choices": list(working.classification_choices),
    }
    solve = accounting.solve_accounting_selected_response
    assert (
        solve(item)["answer"]
        == "The expected production cost of one unit under specified conditions"
    )
    with pytest.raises(ValueError, match="visible wording"):
        solve({**item, "prompt": "What was the actual production cost?"})
    with pytest.raises(ValueError, match="classification domain"):
        solve({**item, "choices": [*item["choices"][:3], "Other"]})


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"authoring_context": None}, "authoring context"),
        ({"marks": True}, "one-mark"),
        ({"authoring_context": {}}, "Missing accounting"),
        ({"choices": ["A", "B", "C", " "]}, "nonempty"),
        ({"choices": ["A", "B", "C", " a "]}, "distinct options"),
        ({"choices": ["A", "B", "C", "D"]}, "public journal"),
    ],
)
def test_public_choice_shape(changes: dict[str, Any], message: str) -> None:
    raw = accounting.accounting_selected_response_contract(
        "credit_sale_correction", {"credit_sale": "100"}
    )
    item = {
        "authoring_context": {"selected_response_contract": raw},
        "kind": "multiple_choice",
        "marks": 1,
        "prompt": accounting.derive_accounting_choice(raw).paper_one_prompt,
        **changes,
    }
    with pytest.raises(ValueError, match=message):
        accounting.solve_accounting_selected_response(item)


def test_planned_cost_requires_matching_amounts_in_prompt() -> None:
    raw = accounting.accounting_selected_response_contract(
        "planned_standard_production_cost",
        dict(
            previous_unit_cost="10",
            planned_unit_cost="11",
            planned_total_cost="110",
            unit_price="25",
        ),
    )
    item = {
        "authoring_context": {"selected_response_contract": raw},
        "kind": "multiple_choice",
        "marks": 1,
        "prompt": accounting.planned_standard_production_cost_prompt(raw).replace(
            "£11 ", "£12 "
        ),
    }
    with pytest.raises(ValueError, match="visible wording"):
        accounting.solve_accounting_selected_response(item)


def test_transaction_scope_is_bound_to_printed_facts() -> None:
    raw = accounting.accounting_selected_response_contract(
        "credit_sale_correction", {"credit_sale": "100"}
    )
    prompt = accounting.derive_accounting_choice(raw).paper_one_prompt
    assert prompt is not None
    assert (
        accounting.accounting_standalone_transaction(raw, prompt)
        == "credit_sale_correction"
    )
    assert (
        accounting.accounting_standalone_transaction(
            raw, prompt.replace("£100", "£200")
        )
        is None
    )
    assert accounting.accounting_standalone_transaction({}, prompt) is None
