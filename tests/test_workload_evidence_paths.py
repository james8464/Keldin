"""Exercise blind review, evidence isolation and rejection diagnostics offline."""

from pathlib import Path

import pytest
from aqaecongen.configs import RULES
from aqaecongen.generator import build_paper
from aqaecongen.syllabus import load_syllabus
from pydantic import ValidationError

from Backend.Core import model_review as review
from Backend.Core.ai_assessment import _difficulty_candidate, _tasks
from Backend.Core.subjects import economics_contracts as econ
from Backend.Core.subjects.ocr_programming_recall import (
    construct_definition_points,
    construct_example_stem,
    construct_recall_stem,
)
from tests.support.fixtures import RequestOnlyClient


class Reviewer(RequestOnlyClient):
    """Only answer explicitly expected, schema-bound requests."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.prompts = []

    def generate_request(self, request):
        assert request.operation in {"difficulty", "review"}
        assert request.temperature == 0
        assert request.schema["additionalProperties"] is False
        assert self.responses, "Unplanned model request"
        self.prompts.append(request.prompt)
        response = self.responses.pop(0)
        assert set(request.schema["required"]) == response.keys()
        return response

    @property
    def prompt(self):
        assert not self.responses
        (prompt,) = self.prompts
        return prompt


@pytest.mark.parametrize(
    "check,arguments,key,correct,incorrect,issue_type",
    [
        (
            review.review_ocr_search_function,
            {},
            "function_name",
            " FIRST_above ",
            "firstBelow",
            "ambiguity",
        ),
        (
            review.review_ocr_fixed_analysis,
            {"scope": review.BINARY_PROGRESS_SCOPE},
            "update",
            "low = mid",
            "low = mid + 1",
            "ambiguity",
        ),
        (
            review.review_ocr_fixed_analysis,
            {"scope": "ocr-cs-data-protection-and-access-v1"},
            "choice",
            "B",
            "A",
            "ambiguity",
        ),
        (
            review.review_ocr_fixed_analysis,
            {"scope": "ocr-cs-fifo-urgency-v1"},
            "choice",
            "A",
            "B",
            "ambiguity",
        ),
        (
            review.review_ocr_calculation_target,
            {"operation": "exchange_purchase_cost"},
            "choice",
            "A",
            "B",
            "ambiguity",
        ),
        (review.review_ocr_trade_adjustment, {}, "choice", "A", "B", "ambiguity"),
        (review.review_ocr_trade_elasticity, {}, "choice", "A", "B", "ambiguity"),
        (
            review.review_ocr_marginal_premise,
            {"rises": True},
            "relation",
            "above",
            "below",
            "source",
        ),
        (
            review.review_ocr_marginal_premise,
            {"rises": False},
            "relation",
            "below",
            "unclear",
            "source",
        ),
        (
            review.review_ocr_economics_identification,
            {},
            "requirements",
            "policy_and_limitation",
            "policy_only",
            "ambiguity",
        ),
        (
            review.review_ocr_market_cost_diagram,
            {"premise": "Input prices fall.", "supply_increases": True},
            "choice",
            "A",
            "B",
            "source",
        ),
        (
            review.review_ocr_market_cost_diagram,
            {"premise": "Input prices rise.", "supply_increases": False},
            "choice",
            "B",
            "A",
            "source",
        ),
        (
            review.review_inspection_driver,
            {},
            "driver",
            "inspection duration",
            "number of items",
            "ambiguity",
        ),
    ],
)
def test_editor_reports_only_the_mismatched_dimension(
    check, arguments, key, correct, incorrect, issue_type
):
    for reply, expected in ((correct, True), (incorrect, False)):
        client = Reviewer({key: reply})
        stem = "The exact printed question."
        result = check(client, stem=stem, **arguments)
        assert stem in client.prompt
        if "premise" in arguments:
            assert arguments["premise"] in client.prompt
        assert result.approved is expected
        assert bool(getattr(result, f"{issue_type}_issues")) is not expected
        assert len(result.issues) == int(not expected)


@pytest.mark.parametrize("first", ["count", "values", "unclear"])
@pytest.mark.parametrize("second", ["last_index", "first_index", "unclear"])
def test_search_must_request_both_outputs(first, second):
    client = Reviewer({"first_output": first, "second_output": second})
    stem = "Report the number of matches and the final matching index."
    result = review.review_ocr_match_summary(client, stem=stem)
    assert stem in client.prompt
    assert result.approved is (first == "count" and second == "last_index")
    assert bool(result.ambiguity_issues) is not result.approved


@pytest.mark.parametrize("choice", ["A", "B", "unclear"])
def test_partial_application_requires_the_correct_binding_order(choice):
    client = Reviewer({"choice": choice})
    result = review.review_partial_application(
        client, prompt="Compare f(2) with f(2)(3)."
    )
    assert "f(2)(3)" in client.prompt
    assert result.approved is (choice == "A")
    assert bool(result.marking_issues) is not result.approved


@pytest.mark.parametrize("name", ["function", "procedure", "recursion"])
@pytest.mark.parametrize("unclear", [False, True])
def test_single_programming_definition_is_reviewed_without_its_label(name, unclear):
    stem = construct_recall_stem([name])
    points = construct_definition_points(stem)
    client = Reviewer({"term": "unclear" if unclear else name})
    result = review.review_programming_construct_definitions(
        client, stem=stem, marking=points
    )
    assert client.prompt.endswith(points[0].split(": ", 1)[1])
    assert points[0] not in client.prompt
    assert result.approved is not unclear
    assert bool(result.marking_issues) is unclear


@pytest.mark.parametrize(
    "terms", [("sequence", "selection"), ("function", "procedure")]
)
def test_definition_order_is_bound_to_printed_terms(terms):
    stem = construct_recall_stem(list(terms))
    points = construct_definition_points(stem)
    with pytest.raises(ValueError, match="one marking point"):
        review.review_programming_construct_definitions(
            Reviewer(), stem=stem, marking=points[:1]
        )
    client = Reviewer({"first": terms[1], "second": terms[0]})
    result = review.review_programming_construct_definitions(
        client, stem=stem, marking=points
    )
    assert not result.approved
    assert len(result.marking_issues) == 2
    assert "Definition 2" in result.marking_issues[1]


def test_construct_example_discloses_no_private_credit():
    stem = construct_example_stem("iteration", "sequence")
    client = Reviewer({"first": "sequence", "second": "iteration"})
    result = review.review_programming_construct_definitions(
        client, stem=stem, marking=["private answer"]
    )
    assert stem in client.prompt
    assert "private answer" not in client.prompt
    assert not result.approved and result.ambiguity_issues


@pytest.mark.parametrize(
    "check,arguments,expected",
    [
        (
            review.review_ocr_structure_recall,
            {"marking": ["First mark"]},
            ["First mark"],
        ),
        (
            review.review_ocr_case_discussion,
            {
                "case": "Case study",
                "answer": "Blind solution",
                "marking": ["Criterion"],
            },
            ["Case study", "Blind solution", "Criterion"],
        ),
        (
            review.review_ocr_economics_definition,
            {
                "answer": "Independent definition",
                "marking": ["First mark", "Second mark"],
            },
            ["Independent definition", "First mark", "Second mark"],
        ),
        (
            review.review_business_analysis,
            {
                "source": "Printed case",
                "response": "Verified response",
                "indicative_content": ["Chain one"],
            },
            [
                "Printed case",
                "Verified response",
                "Chain one",
                "Explanations of mechanisms",
            ],
        ),
        (
            review.review_business_analysis,
            {
                "source": "",
                "response": "Verified response",
                "indicative_content": ["Chain two"],
            },
            ["Verified response", "Chain two", "Evaluate each analysis chain"],
        ),
    ],
)
def test_editorial_review_supplies_the_evidence_and_propagates_the_issue(
    check, arguments, expected
):
    client = Reviewer({"verdict": "defect", "issue": "  Inconsistent source. "})
    stem = "Discuss the situation."
    result = check(client, stem=stem, **arguments)
    assert not result.approved
    assert result.issues == ["Inconsistent source."]
    for text in [stem, *expected]:
        assert text in client.prompt


@pytest.mark.parametrize("topic", ["Specialisation and trade", "Wage determination"])
@pytest.mark.parametrize("choice", ["A", "B", "unclear"])
def test_economics_credit_only_task_omits_independent_answer(topic, choice):
    client = Reviewer({"choice": choice})
    result = review.review_ocr_economics_definition(
        client, stem=topic, marking=["Reason one", "Reason two"], answer="private key"
    )
    assert topic in client.prompt and "Reason two" in client.prompt
    assert "private key" not in client.prompt
    assert result.approved is (choice == "A")
    assert bool(result.issues) is not result.approved


@pytest.mark.parametrize("first,last", [(2019, 2024), (2024, 2019), (2019, 2023)])
def test_index_requires_the_exact_order_of_years(first, last):
    client = Reviewer({"first_year": first, "last_year": last})
    result = review.review_ocr_index_comparison(client, stem="Compare 2019 to 2024.")
    assert result.approved is ((first, last) == (2019, 2024))
    assert bool(result.ambiguity_issues) is not result.approved


@pytest.mark.parametrize("price,quantity", [(2.5, -4), (-2.5, 4), (2.5, 4), (2, -4)])
def test_spending_review_preserves_sign_and_fraction(price, quantity):
    client = Reviewer(
        {"price_change_percent": price, "quantity_change_percent": quantity}
    )
    result = review.review_ocr_elasticity_spending(
        client, stem="Price rises by 2.5% and demand falls by 4%."
    )
    assert result.approved is ((price, quantity) == (2.5, -4))
    assert bool(result.issues) is not result.approved


def test_unknown_review_category_is_not_a_pass():
    with pytest.raises(ValidationError, match="driver"):
        review.review_inspection_driver(
            Reviewer({"driver": "timescale"}), stem="Read the inspection log."
        )


@pytest.mark.parametrize(
    "quantity,issue,expected",
    [
        ("current_ratio", "", []),
        ("operating_profit", "", ["Reviewer read the task as operating_profit"]),
        ("unclear", " Unclear date ", ["Unclear date"]),
        ("current_ratio", " Missing units ", ["Missing units"]),
    ],
)
def test_financial_wording_preserves_printed_figures(quantity, issue, expected):
    client = Reviewer({"requested_quantity": quantity, "wording_issue": issue})
    rows = ("£m | £m", "Assets | 7520", "Liabilities | 3000")
    result = review.review_business_financial_wording(
        client,
        stem="Calculate the current ratio.",
        expected_quantity="current_ratio",
        printed_rows=rows,
    )
    assert "\n".join(rows) in client.prompt
    assert "current_ratio" not in client.prompt
    assert result.approved == (not expected)
    assert result.ambiguity_issues == expected


@pytest.mark.parametrize(
    "scope,effect",
    [
        ("engagement", "employees attend more shifts"),
        ("transport", "operating profit falls"),
        ("partnership", "partnership opens markets but can delay decisions"),
    ],
)
def test_case_explanation_is_relative_to_the_selected_case(scope, effect):
    for reported in [effect, "unclear"]:
        client = Reviewer({"effect": reported})
        result = review.review_business_case_explanation(
            client,
            credit=["First point", "Second point"],
            scope=f"aqa-business-case-{scope}-v1",
        )
        assert "First point\nSecond point" in client.prompt
        assert result.approved is (reported == effect)
        assert bool(result.marking_issues) is not result.approved


@pytest.mark.parametrize("judging", ["open", "fixed", None])
def test_extended_case_separates_mechanisms_and_judgement(judging):
    credit = ["AO3: Lower costs", "AO3: Better margins", "AO1: Other term"]
    client = Reviewer({"verdict": "sound", "issue": ""})
    if judging:
        credit.append("AO4, judgement: Weigh the alternatives.")
        client.responses.append({"judging": judging})
    result = review.review_business_extended_case(
        client,
        stem="The firm should expand.",
        credit=credit,
        evaluation=True,
    )
    assert result.approved is (judging == "open")
    assert "Lower costs" in client.prompts[0] and "Better margins" in client.prompts[0]
    assert "Weigh" not in client.prompts[0] and "Other term" not in client.prompts[0]
    if judging:
        assert "Weigh" in client.prompts[1] and "Lower costs" not in client.prompts[1]
    else:
        assert len(client.prompts) == 1 and result.marking_issues


def test_rejected_mechanisms_short_circuit_extended_judgement():
    client = Reviewer({"verdict": "defect", "issue": "Wrong relationship"})
    result = review.review_business_extended_case(
        client,
        stem="Expand?",
        credit=["AO3: Misleading.", "AO4, judgement: Weigh costs."],
        evaluation=True,
    )
    assert not result.approved and result.issues == ["Wrong relationship"]
    assert len(client.prompts) == 1


@pytest.mark.parametrize(
    "contribution,key,expected",
    [
        (True, "requested_results", "total_contribution_and_profit"),
        (False, "requested_section", "non_current_assets"),
    ],
)
@pytest.mark.parametrize(
    "matched,issue",
    [(True, ""), (False, ""), (True, "Missing date"), (False, "No period")],
)
def test_accounting_wording_reviews_are_blind_to_results(
    contribution, key, expected, matched, issue
):
    client = Reviewer({key: expected if matched else "other", "issue": issue})
    result = review.review_fixed_written_calculation(
        client,
        stem="Prepare the requested schedule.",
        marks=4,
        marking=[{"marks": 1, "text": "private instruction"}],
        outputs={"total": "private answer"},
        public_source=() if contribution else ("Factory premises",),
        contribution=contribution,
    )
    assert ("Factory premises" in client.prompt) is not contribution
    assert "private" not in client.prompt
    assert result.approved is (matched and not issue)
    assert len(result.ambiguity_issues) == int(not matched) + int(bool(issue))


def test_calculation_review_distinguishes_guidance_from_credit():
    client = Reviewer({"verdict": "sound", "issue": ""})
    result = review.review_fixed_written_calculation(
        client,
        stem="Calculate profit.",
        marks=1,
        marking=[
            {"marks": 1, "text": "Correct amount"},
            {"marks": 0, "text": "Accept equivalent"},
        ],
        outputs={"net_profit": "£921"},
    )
    assert result.approved
    assert "[1 mark] Correct amount\nGuidance: Accept equivalent" in client.prompt
    assert "net profit: £921" in client.prompt


@pytest.mark.parametrize(
    "bad_field,reason",
    [
        ("explains_requested_effect", "causal effect"),
        ("uses_printed_case", "printed case"),
        ("credit_matches_question", "printed task"),
        (None, None),
    ],
)
def test_economics_extract_rejection_identifies_the_failed_criterion(bad_field, reason):
    reply = dict.fromkeys(
        ("explains_requested_effect", "uses_printed_case", "credit_matches_question"),
        True,
    )
    if bad_field:
        reply[bad_field] = False
    client = Reviewer(reply)
    result = review.review_economics_extract_explanation(
        client,
        stem="Explain the effect.",
        extract="Output grew.",
        answer="More units.",
        marking=["Award for a link."],
    )
    assert all(
        s in client.prompt for s in ("Output grew.", "More units.", "Award for a link.")
    )
    assert result.approved is (bad_field is None)
    if reason:
        assert len(result.marking_issues) == 1 and reason in result.marking_issues[0]


@pytest.mark.parametrize(
    "effect,applies", [("increase", True), ("unclear", True), ("increase", False)]
)
def test_verified_causal_review_isolates_effects_from_case_application(effect, applies):
    client = Reviewer({"outcome": "decrease"}, {"outcome": effect})
    arguments = dict(
        stem="Explain how higher productivity lowers average cost and can raise profit.",
        extract="The factory introduced training.",
        answer="Unseen solution",
        verified_causal_trace=True,
    )
    credit = [
        "Average cost falls.",
        "Profit rises.",
        arguments["extract"] if applies else "Generic.",
        "Link to case.",
    ]
    short = review.review_economics_extract_explanation(
        client, **arguments, marking=credit[:3]
    )
    assert not short.approved and short.marking_issues and not client.prompts
    result = review.review_economics_extract_explanation(
        client, **arguments, marking=credit
    )
    first, second = client.prompts
    assert "Average cost falls." in first and "Profit rises." not in first
    assert "Profit rises." in second and "Average cost falls." not in second
    assert (
        "Unseen solution" not in first + second
        and arguments["extract"] not in first + second
    )
    assert result.approved is (effect == "increase" and applies)
    assert any("applying" in reason for reason in result.marking_issues) is not applies


@pytest.mark.parametrize("position", ["above", "below"])
def test_external_cost_review_uses_relative_position(position):
    client = Reviewer({"outcome": position})
    result = review.review_economics_extract_explanation(
        client,
        stem="Explain how an unpriced external cost causes market output to exceed the socially efficient quantity in manufacturing.",
        extract="Pollution is unpriced.",
        answer="Overproduction.",
        verified_causal_trace=True,
        marking=[
            "External costs are ignored.",
            "Output exceeds the social optimum.",
            "Pollution is unpriced.",
            "Explain impact.",
        ],
    )
    assert "above" in client.prompt and "below" in client.prompt
    assert result.approved is (position == "above")


@pytest.mark.parametrize("subject,minutes", [("Business", 1.2), ("Economics", 1.5)])
@pytest.mark.parametrize(
    "work,steps,failed",
    [("one_fact", 1, []), ("two_facts", 2, []), ("other", 0, ["cognitive_operations"])],
)
def test_one_mark_review_records_demands_without_disclosing_the_key(
    subject, minutes, work, steps, failed
):
    client = Reviewer(
        {
            "verdict": "reject" if failed else "pass",
            "failed_checks": failed,
            "work": work,
        }
    )
    part = {
        "prompt": "Identify the term.",
        "choices": ["One", "Two", "Three", "Four"],
        "mark_scheme": "private answer",
    }
    result = review._review_one_mark_recall(
        client, part, subject, {"demand_band": "low"}
    )
    assert "private answer" not in client.prompt
    assert "A. One" in client.prompt and "D. Four" in client.prompt
    assert result.estimated_minutes == minutes and result.reasoning_steps == steps
    assert result.approved is (not failed)
    assert result.cognitive_operations_fit is (not failed)
    if result.approved:
        assert result.observed_cognitive_operations == ["retrieve"]


@pytest.mark.parametrize(
    "builder,focus,flag,scope",
    [
        (
            econ.ocr_trade_adjustment_choice,
            "strong",
            "trade_adjustment",
            review.OCR_TRADE_ADJUSTMENT_SCOPE,
        ),
        (
            econ.ocr_interest_rate_choice,
            "firms",
            "interest_rate_transmission",
            review.OCR_INTEREST_RATE_SCOPE,
        ),
        (
            econ.ocr_monopsony_choice,
            econ.OCR_MONOPSONY_EMPLOYERS[0],
            None,
            review.OCR_MONOPSONY_SCOPE,
        ),
        (
            econ.ocr_pollution_output_choice,
            econ.OCR_POLLUTION_TYPES[0],
            None,
            review.OCR_POLLUTION_OUTPUT_SCOPE,
        ),
    ],
)
def test_scenario_workload_requires_the_exact_public_choices(
    builder, focus, flag, scope
):
    prompt, choices = builder(focus)
    task = {
        "kind": "multiple_choice",
        "marks": 1,
        "task_operation": "analyse",
        "prompt": prompt,
        "choices": choices[::-1],
        "authoring_context": {flag: True} if flag else {},
    }
    workload = review._ocr_economics_scenario_workload(task, prompt)
    assert (
        workload and workload.scope == scope and workload.marks == 1 and workload.steps
    )
    task["choices"][0] = "Invented option"
    assert review._ocr_economics_scenario_workload(task, prompt) is None


@pytest.mark.parametrize(
    "paper,scopes",
    [
        (
            "paper_1",
            {
                review.AQA_ECONOMICS_EXTRACT_SCOPE,
                review.AQA_ECONOMICS_DIAGRAM_SCOPE,
                review.AQA_ECONOMICS_DISCUSSION_SCOPE,
                review.AQA_ECONOMICS_THEORY_SCOPE,
                review.AQA_ECONOMICS_EVALUATION_SCOPE,
            },
        ),
        (
            "paper_3",
            {
                review.AQA_ECONOMICS_MULTIPLIER_INVESTIGATION_SCOPE,
                review.AQA_ECONOMICS_MULTIPLIER_EXPLANATION_SCOPE,
                review.AQA_ECONOMICS_INVESTMENT_RECOMMENDATION_SCOPE,
            },
        ),
    ],
)
def test_written_workloads_are_derived_from_printed_paper(paper, scopes):
    syllabus = load_syllabus(
        Path("Resources/economics/aqa/generator/data/syllabus.json")
    )
    form = build_paper(RULES[paper], syllabus, 26092844)
    found = set()
    for task in _tasks(form, {topic.id: topic for topic in syllabus.topics}):
        if task.question.marks < 4:
            continue
        candidate = _difficulty_candidate(task, task.question)
        workload = review._verified_source_workload(candidate)
        assert workload and workload.marks == task.question.marks
        assert workload.steps and all(step.strip() for step in workload.steps)
        found.add(workload.scope)
    assert scopes == found


@pytest.mark.parametrize(
    ("price", "quantity", "approved"),
    [(6, -2, True), (0.06, -0.02, False), (6, 2, False), (-2, 6, False)],
)
def test_spending_review_requests_percentage_units_without_rescaling(
    price, quantity, approved
):
    stem = "A firm raises price by 6% and quantity demanded falls by 2%. Which conclusion is supported?"
    client = Reviewer(
        {"price_change_percent": price, "quantity_change_percent": quantity}
    )
    result = review.review_ocr_elasticity_spending(client, stem=stem)
    assert result.approved is approved
    (prompt,) = client.prompts
    assert "Do not divide by 100" in prompt
    assert prompt.endswith(stem)


@pytest.mark.parametrize(
    "stem",
    [
        "A firm cuts price by 6% and quantity demanded falls by 2%.",
        "A firm raises price by 6% and quantity demanded rises by 2%.",
        "Quantity demanded rises by 6% and price falls by 2%.",
        "Price rises by -6% and demand falls by 2%.",
        "Price rises by 6% and demand falls by 2%. Costs rise by 3%.",
        "Price rises by 6% and demand falls.",
    ],
)
def test_spending_review_rejects_incompatible_printed_directions(stem):
    client = Reviewer({"price_change_percent": 6, "quantity_change_percent": -2})
    result = review.review_ocr_elasticity_spending(client, stem=stem)
    assert not result.approved
    assert result.ambiguity_issues


@pytest.mark.parametrize(
    "printed,quote,timing,expected",
    [
        ("before", "before recursion", "before", True),
        ("before", "recursion", "before", True),
        ("before", "after recursion", "before", False),
        ("before", "before recursion", "after", False),
        ("before", "", "before", False),
        ("after", "before recursion", "before", False),
        ("", "recursion", "before", False),
    ],
)
def test_recursion_review_checks_the_fix_separately(printed, quote, timing, expected):
    client = Reviewer({"evidence": quote, "mark_timing": timing})
    stem = f"Record after exploring neighbours. Explain why recording it {printed} recursion prevents that failure."
    result = review.review_ocr_recursion_cycle(client, stem=stem)
    assert "after exploring" not in client.prompt
    assert result.approved is expected
    assert bool(result.ambiguity_issues) is not expected
