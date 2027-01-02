"""Exercise real workload contracts with local, deterministic model replies."""

import json
from pathlib import Path
from typing import get_args

import pytest
from aqaaccountgen.cli import _LIVE_ADAPTER

from Backend.Core import model_review as review
from Backend.Core.ai_assessment import _difficulty_candidate, _tasks
from Backend.Core.candidate_identity import (
    DifficultyCandidateProjection,
    shared_difficulty_candidate_projection,
)
from Backend.Core.subjects.computer_science_contracts import SumTrace
from tests.support.fixtures import RequestOnlyClient


class Reviewer(RequestOnlyClient):
    uses_fixed_workload_checks = False

    def __init__(self, *replies):
        self.replies = iter(replies)
        self.requests = []

    def generate_request(self, request):
        self.requests.append(request)
        assert request.temperature == 0
        assert request.operation in {"difficulty", "review"}
        assert request.schema["additionalProperties"] is False
        reply = next(self.replies)
        assert set(reply) == set(request.schema["required"])
        return reply


TARGET = {
    "minimum_reasoning_steps": 1,
    "maximum_reasoning_steps": 4,
    "expected_minutes_min": 1.2,
    "expected_minutes_max": 5.4,
    "requires_context": True,
    "demand_band": "standard",
    "maximum_scaffolding": 2,
    "requires_shortcut_resistance": True,
}


@pytest.fixture(scope="module")
def accounting():
    syllabus = _LIVE_ADAPTER.load_syllabus(
        Path("Resources/accounting/aqa/generator/data/syllabus.json")
    )
    cases = {}
    for paper in ("1", "2"):
        form = _LIVE_ADAPTER.build(_LIVE_ADAPTER.load_rule(paper), syllabus, 26080100)
        for task in _tasks(form, {topic.id: topic for topic in syllabus.topics}):
            candidate = _difficulty_candidate(task, task.question)
            workload = review._verified_source_workload(candidate)
            if workload:
                cases[workload.scope] = candidate, workload
    return cases


def _sample(scope):
    # Use distinguishable evidence to detect accidental exposure of hidden
    # inputs and confusion between a part, its source and the complete stem.
    selection = {
        "operation": "break_even_change",
        "unit": "effect",
        "decimal_places": 0,
        "inputs": {
            "curve": "supply",
            "direction": "right",
            "x_axis": "quantity",
            "y_axis": "price",
        },
    }
    choices = ["North", "South", "East", "West"]
    part = {
        "prompt": "Read the data. Identify the trend.",
        "number": "6",
        "choices": choices,
        "authoring_context": {
            "selected_response_contract": selection,
            "source_data": {
                "invoice_a_quantity_kg": 23,
                "invoice_b_quantity_kg": 29,
                "invoice_a_total": 71,
                "invoice_b_total": 87,
                "standard_price_per_kg": 3,
            },
        },
    }
    source = {
        "rows": [["date", "quantity"]],
        "values": [10, 20],
        "point_labels": ["January", "February"],
        "source_text": "Local output rose.",
        "diagram": {"relationships": "Demand shifted"},
        "code": "return total",
        "y_label": "units",
    }
    parent = {
        "stimulus": ["A local distributor", "total += price"],
        "chart_values": [10, 15],
        "printed_financial_statement": ["Sales £480"],
        "unrelated_mark_scheme": "DO_NOT_SEND",
    }
    candidate = DifficultyCandidateProjection(
        route="shared",
        review_content={
            "prompt": "Identify the trend.",
            "part": part,
            "stem": "Monthly purchases",
            "parent_source": parent,
            "stimulus": source,
            "choices": choices,
        },
        identity_content={"parent_source": parent},
    )
    workload = review._VerifiedSourceWorkload(
        scope, *review._SOURCE_WORKLOADS[scope], ["Compare prices", "Compute total"]
    )
    return candidate, workload


_RELATIONSHIPS = {
    review.OCR_ECONOMICS_FIGURE_RELATIONSHIP_SCOPE,
    review.OCR_ECONOMICS_TABLE_RELATIONSHIP_SCOPE,
}
_JUDGEMENTS = {
    review.OCR_ECONOMICS_POLICY_EVALUATION_SCOPE,
    review.OCR_ECONOMICS_ACTIVITY_EVALUATION_SCOPE,
    *review.OCR_ECONOMICS_ESSAY_SCOPES,
}


@pytest.mark.parametrize("scope", sorted(review._SOURCE_WORKLOADS))
def test_registered_workloads_keep_question_time_and_rejection(scope, accounting):
    candidate, workload = accounting[scope] if scope in accounting else _sample(scope)
    classification = scope in _RELATIONSHIPS | _JUDGEMENTS
    client = Reviewer(
        {"choice": "B"}
        if classification
        else {"verdict": "reject", "failed_checks": ["timing"]}
    )
    result = review._review_source_workload(client, "Q1", candidate, workload, TARGET)
    (request,) = client.requests
    assert request.operation == "difficulty"
    assert request.output_budget == (64 if classification else 256)
    assert "DO_NOT_SEND" not in request.prompt
    question = candidate.review_content["part"]["prompt"]
    if classification:
        assert request.prompt.endswith("Identify the trend.")
    elif request.prompt.rsplit("\n", 1)[-1].startswith('{"question":'):
        packet = json.loads(request.prompt.rsplit("\n", 1)[-1])
        expected = (
            question if "assessment" in packet else candidate.review_content["prompt"]
        )
        assert packet["question"] == expected
    else:
        assert question in request.prompt
    if scope in review.ANALYSIS_SCOPES or scope in {
        review.DISCUSSION_WORKLOAD_SCOPE,
        review.TRACE_DISCUSSION_WORKLOAD_SCOPE,
    }:
        public, separator, private = request.prompt.partition("\nPrivate solution:\n")
        assert public.endswith(question)
        assert all(step not in public for step in workload.steps)
        if separator:
            assert private.splitlines() == workload.steps
    assert result.approved is False
    assert result.reasoning_steps == len(workload.steps)
    assert result.estimated_minutes == workload.minutes
    assert result.estimated_demand == workload.band
    assert result.context_fit and result.cognitive_operations_fit
    if classification:
        assert result.issues == [
            "reviewer rejected the workload without identifying a failed check"
        ]
    assert result.timing_fit is classification


@pytest.mark.parametrize("fixed", [True, False])
@pytest.mark.parametrize(
    "scope,source",
    [
        (review.AQA_CIRCULAR_DEQUEUE_SCOPE, "Monthly purchases"),
        (review.AQA_ECONOMICS_INDEX_SCOPE, '"chart_values": [10, 15]'),
        (review.AQA_BUSINESS_SALES_INDEX_SCOPE, '"chart_values": [10, 15]'),
        (review.OCR_ECONOMICS_IDENTIFICATION_SCOPE, "Extract 1: Two firms expanded."),
        (review.OCR_ECONOMICS_FIGURE_PERCENTAGE_SCOPE, '"values": [21, 42]'),
    ],
)
def test_workload_separates_the_printed_source_from_private_steps(scope, source, fixed):
    candidate, workload = _sample(scope)
    printed = candidate.review_content
    printed["parent_source"].update(
        chart_labels=["2024", "2028"],
        evidence=[
            {"id": "Extract A", "text": "Extract A: The index rose from 10 to 15."},
            {
                "id": "Extract 1",
                "text": "Extract 1: Two firms expanded.<br/><br/>Jobs grew.",
            },
            {"id": "Extract 2", "text": "DO_NOT_SEND"},
        ],
    )
    printed["part"]["authoring_context"]["figure"] = {
        "labels": ["2021", "2025"],
        "series": [{"label": "Activity", "values": [21, 42], "secret": "DO_NOT_SEND"}],
    }
    target = {
        **TARGET,
        "requires_context": scope != review.AQA_CIRCULAR_DEQUEUE_SCOPE,
        "required_cognitive_operations": ["transform"],
    }
    checks = dict.fromkeys(review._compact_workload_schema()["required"], True)
    client = Reviewer(
        {**checks, "shortcut": False, "verdict": "pass"}
        if fixed
        else {"failed_checks": ["shortcut"], "verdict": "pass"}
    )
    client.uses_fixed_workload_checks = fixed
    result = review._review_source_workload(
        client, "Q1", candidate, workload, {**target, "notes": "DO_NOT_SEND"}
    )
    (request,) = client.requests
    assert not result.approved
    assert request.output_budget == 256
    assert "DO_NOT_SEND" not in request.prompt
    if fixed:
        assert "standalone tasks are self-contained" in request.prompt
    reference = request.prompt.split("Reference: ", 1)[1].splitlines()[0]
    expected = target.copy()
    if not expected["requires_context"]:
        del expected["requires_context"]
        expected["source_requirement"] = "standalone"
    assert json.loads(reference) == expected
    public, private = request.prompt.split("\nPrivate solution:\n")
    assert source in public
    assert "A. North" not in public
    assert public.endswith(printed["part"]["prompt"])
    assert all(step not in public for step in workload.steps)
    assert private.splitlines() == workload.steps
    assert ("Extract A: The index rose from 10 to 15." in public) is (
        scope == review.AQA_ECONOMICS_INDEX_SCOPE
    )
    assert "<br/>" not in public
    assert ("Two firms expanded.\n\nJobs grew." in public) is (
        scope == review.OCR_ECONOMICS_IDENTIFICATION_SCOPE
    )


@pytest.mark.parametrize("scope", sorted(_RELATIONSHIPS | _JUDGEMENTS))
def test_ocr_classification_accepts_only_supported_work(scope):
    candidate, workload = _sample(scope)
    if scope in _RELATIONSHIPS:
        name = (
            "Table 1"
            if scope == review.OCR_ECONOMICS_TABLE_RELATIONSHIP_SCOPE
            else "Figure 1"
        )
        candidate.review_content["part"]["source_references"] = [name]
        candidate.review_content["parent_source"]["evidence"] = [
            {"id": name, "text": "Output rose from 80 to 94."},
            {"id": "Figure 2", "text": "DO_NOT_SEND"},
        ]
    client = Reviewer({"choice": "A"})
    assert review._review_source_workload(
        client, "Q1", candidate, workload, TARGET
    ).approved
    (request,) = client.requests
    if scope in _RELATIONSHIPS:
        assert "Read the data." not in request.prompt
        assert "use numbers" in request.prompt
        assert "Output rose from 80 to 94." in request.prompt
        assert "DO_NOT_SEND" not in request.prompt
    else:
        assert "Read the data." in request.prompt
        assert "definition" in request.prompt or "meaning of a term" in request.prompt
    with pytest.raises(ValueError):
        review._review_source_workload(
            Reviewer({"choice": "C"}), "Q1", candidate, workload, TARGET
        )


@pytest.mark.parametrize("stem", ["Revenue is £900.", "Transport costs £x per month."])
def test_monthly_cost_requires_a_printed_pound_amount_before_request(stem):
    with pytest.raises(ValueError, match="Missing monthly cost"):
        review.review_ocr_profit_cost(RequestOnlyClient(), stem=stem)


def _trace_candidate(trace, marks=3, **source_changes):
    return shared_difficulty_candidate_projection(
        question={
            "kind": "trace",
            "marks": marks,
            "prompt": trace.prompt(),
            "expected_minutes": 1.5 * marks,
            "authoring_context": {"cs_input_contract": trace.model_dump()},
        },
        option={
            "stimulus": ["Background case", trace.code()],
            "chart_values": [float(value) for value in trace.values],
            "chart_labels": [str(i) for i in range(len(trace.values))],
            **source_changes,
        },
    )


@pytest.mark.parametrize("mode,marks", [("add-qualifying", 3), ("add-or-subtract", 4)])
def test_trace_review_uses_verified_pseudocode_and_printed_array(mode, marks):
    trace = SumTrace(values=[1, 5, 3], initial_total=2, threshold=3, mode=mode)
    candidate = _trace_candidate(trace, marks)
    workload = review._verified_source_workload(candidate)
    assert workload is not None
    assert workload.scope == review.OCR_SUM_TRACE_WORKLOAD
    assert workload.marks == marks
    client = Reviewer({"verdict": "pass", "failed_checks": []})
    review._review_source_workload(client, "Q5", candidate, workload, TARGET)
    (request,) = client.requests
    assert request.prompt.endswith(f"{trace.code()}\n[1.0, 5.0, 3.0]\n{trace.prompt()}")
    assert "Background case" not in request.prompt


@pytest.mark.parametrize(
    "source_changes",
    [
        {"stimulus": None},
        {"stimulus": []},
        {"chart_values": [True, 5, 3]},
        {"chart_values": [1, 3, 5]},
        {"chart_labels": ["1", "2", "3"]},
    ],
)
def test_trace_requires_the_printed_zero_based_array(source_changes):
    trace = SumTrace(values=[1, 5, 3], initial_total=2, threshold=3)
    candidate = _trace_candidate(trace, **source_changes)
    with pytest.raises(ValueError, match="sum trace input differs"):
        review._verified_source_workload(candidate)


@pytest.mark.parametrize("trailing", [[], ["Unrelated code"]])
def test_trace_rejects_code_outside_the_printed_pseudocode_slot(trailing):
    trace = SumTrace(values=[1, 5, 3], initial_total=2, threshold=3)
    candidate = _trace_candidate(trace, stimulus=[trace.code(), *trailing])
    with pytest.raises(ValueError, match="sum trace input differs"):
        review._verified_source_workload(candidate)


@pytest.mark.parametrize(
    ("scope", "message"),
    [
        (review.ACCOUNTING_EMPLOYEE_ASSESSMENT_SCOPE, "company statement"),
        (review.ACCOUNTING_SYSTEM_ASSESSMENT_SCOPE, "linked accounting case"),
    ],
)
def test_no_request_before_assessment_source_is_verified(scope, message):
    candidate, workload = _sample(scope)
    with pytest.raises(ValueError, match=message):
        review._review_source_workload(
            RequestOnlyClient(), "Q2", candidate, workload, TARGET
        )


@pytest.mark.parametrize(
    ("scope", "expected"),
    [
        (review.OCR_PROCESSOR_TABLE_SCOPE, "comparison table"),
        (review.ACCOUNTING_CASH_BUDGET_SCOPE, "one-mark Accounting calculation"),
    ],
)
def test_specific_workload_precedes_broader_subject_contract(
    scope, expected, accounting
):
    candidate, workload = accounting[scope] if scope in accounting else _sample(scope)
    client = Reviewer({"verdict": "pass", "failed_checks": []})
    assert review._review_source_workload(
        client, "Q2", candidate, workload, TARGET
    ).approved
    assert expected in client.requests[0].prompt


@pytest.mark.parametrize(
    ("scope", "solver"),
    [
        (review.AQA_SQL_SELECT_WORKLOAD, review.SQL_VERIFIED_SCOPE),
        (review.OCR_MEDIA_SIZE_WORKLOAD, "declared-numeric-outputs-only"),
        (review.OCR_PROCESSOR_TABLE_SCOPE, review.OCR_PROCESSOR_TABLE_SCOPE),
    ],
)
def test_verified_work_requires_correct_solver_and_ordered_steps(scope, solver):
    candidate, workload = _sample(scope)
    part = candidate.review_content["part"]
    solution = {"steps": workload.steps, "verified_scope": solver}
    assert review._matches_workload_trace(candidate, workload, solution, part)
    for replacement in (
        {"steps": workload.steps[::-1]},
        {"verified_scope": "semantic-review-only"},
    ):
        assert not review._matches_workload_trace(
            candidate, workload, solution | replacement, part
        )


def test_sql_review_receives_only_the_printed_source():
    candidate, workload = _sample(review.AQA_SQL_SELECT_WORKLOAD)
    source = candidate.review_content["stimulus"]
    source.update(
        code="SELECT price FROM items;", sql_contract={"query": "DO_NOT_SEND"}
    )
    client = Reviewer({"verdict": "pass", "failed_checks": []})
    review._review_source_workload(client, "Q3", candidate, workload, TARGET)
    prompt = client.requests[0].prompt
    assert "DO_NOT_SEND" not in prompt
    assert json.loads(prompt.rsplit("\n", 1)[-1])["source"] == {"code": source["code"]}


CRITERIA = (
    "tariff",
    "command_word",
    "context",
    "profile",
    "cognitive_operations",
    "reasoning_range",
    "timing",
    "scaffolding",
    "shortcut",
)


@pytest.mark.parametrize("criterion", CRITERIA)
def test_each_compact_check_can_veto_a_pass(criterion):
    candidate, workload = _sample(review.AQA_SQL_SELECT_WORKLOAD)
    reply = dict.fromkeys(CRITERIA, True)
    client = Reviewer(reply | {"verdict": "pass", criterion: False})
    client.uses_fixed_workload_checks = True
    result = review._review_source_workload(client, "Q3", candidate, workload, TARGET)
    assert not result.approved
    field = "shortcut_resistant" if criterion == "shortcut" else f"{criterion}_fit"
    assert getattr(result, field) is False
    assert result.issues


@pytest.mark.parametrize(
    "reply",
    [
        {"verdict": "reject", "failed_checks": ["timing", "timing"]},
        {"verdict": "pass", "failed_checks": ["unknown"]},
        {"verdict": "pass", "failed_checks": "none"},
    ],
)
def test_invalid_review_payload_reports_item_id(reply):
    candidate, workload = _sample(review.AQA_SQL_SELECT_WORKLOAD)
    with pytest.raises(
        ValueError, match="Q4 returned an invalid source workload review"
    ):
        review._review_source_workload(
            Reviewer(reply), "Q4", candidate, workload, TARGET
        )


@pytest.mark.parametrize(
    ("scope", "instruction", "field", "expected", "confusion"),
    [
        (
            review.ACCOUNTING_SCARCE_LABOUR_SCOPE,
            "Rank products using unrounded values.",
            "ranking_basis",
            "unrounded values",
            "rounded values",
        ),
        (
            review.ACCOUNTING_RETIREMENT_SCOPE,
            "Prepare capital accounts.",
            "deliverable",
            "capital accounts",
            "list of items",
        ),
        (
            review.ACCOUNTING_APPROPRIATION_SCOPE,
            "Prepare a profit and loss appropriation account.",
            "deliverable",
            "profit and loss appropriation account",
            "capital accounts",
        ),
        (
            review.ACCOUNTING_ACTIVITY_COST_SCOPE,
            "Calculate overhead cost per unit. Show your working.",
            "requested_result",
            "overhead cost per unit",
            "total overhead cost per unit",
        ),
    ],
)
def test_calculation_requires_the_precise_printed_deliverable(
    scope, instruction, field, expected, confusion
):
    for identified in (expected, confusion):
        client = Reviewer({field: identified})
        result = review.review_scoped_accounting_calculation(
            client, stem=instruction, scope=scope
        )
        assert result.approved is (identified == expected)
        assert bool(result.ambiguity_issues) is (identified != expected)


@pytest.mark.parametrize(
    ("control", "account"),
    [(True, "sales ledger control account"), (False, "sales account")],
)
def test_sales_ledger_reports_both_wrong_account_and_ambiguous_sources(
    control, account
):
    source = (
        "Credit sales, year-end total: £400.",
        "Returns by credit customers, year-end total: £70.",
    )
    client = Reviewer(
        {"account": account, "basis": "year-end total", "issue": "none"},
        {"account": "other", "basis": "single transaction", "issue": "unclear_period"},
    )
    request = dict(
        stem=f"Prepare the {account}.", public_source=source, control=control
    )
    assert review.review_sales_ledger_scope(client, **request).approved
    assert client.requests[0].prompt.endswith("\n".join(source))
    rejected = review.review_sales_ledger_scope(client, **request)
    assert not rejected.approved
    assert rejected.ambiguity_issues == [
        "Ledger review reported: unclear period.",
        "The editor did not identify the year-end journal totals.",
        "The editor did not identify the requested account.",
    ]


@pytest.mark.parametrize(
    ("editor", "stem", "answer"),
    [
        (
            review.review_employee_assessment,
            "Is profit a measure of funds available for wages?",
            "Profit includes credit sales yet to be paid.",
        ),
        (
            review.review_linked_accounting_assessment,
            "Assess this investment.",
            "Saving £100 per year may not offset the maintenance cost.",
        ),
        (
            review.review_linked_variance_explanation,
            "Explain two causes of the lower price.",
            "A bulk discount or a lower-grade input could reduce prices.",
        ),
    ],
)
@pytest.mark.parametrize(
    ("verdict", "reason", "approved"),
    [
        ("consistent", "The case supports the conclusion.", True),
        ("consistent", " ", False),
        ("conflict", "Missing justification", False),
    ],
)
def test_linked_accounting_verdict_requires_an_explanation(
    editor, stem, answer, verdict, reason, approved
):
    client = Reviewer({"verdict": verdict, "reason": reason})
    credit = "Credit each distinct reason."
    result = editor(client, stem=stem, answer=answer, marking=[credit])
    (request,) = client.requests
    assert all(evidence in request.prompt for evidence in (stem, credit, answer))
    assert result.approved is approved
    if not approved:
        assert result.marking_issues == [
            reason.strip() or "The editor did not justify its verdict."
        ]


@pytest.mark.parametrize(
    ("outputs", "issue", "approved"),
    [
        ("budgeted profit and closing cash", "", True),
        ("other", "", False),
        ("budgeted profit and closing cash", "No period given", False),
    ],
)
def test_budget_requires_both_outputs_and_no_ambiguity(outputs, issue, approved):
    result = review.review_budget_wording(
        Reviewer({"requested_results": outputs, "issue": issue}),
        stem="Calculate budgeted profit and closing cash.",
    )
    assert result.approved is approved
    assert bool(result.ambiguity_issues) is not approved


@pytest.mark.parametrize(
    ("reference", "cause", "benefit", "instruction"),
    [
        (
            "Figure 1",
            "Higher income",
            "households can spend more",
            "Compare the series from 2010 to 2020",
        ),
        (
            "Table 1",
            "Better equipment",
            "raising output per hour",
            "Identify an exception to the trend",
        ),
    ],
)
def test_economics_question_and_marking_are_reviewed_independently(
    reference, cause, benefit, instruction
):
    stem = "Compare the series from 2010 to 2020. Identify an exception to the trend"
    mechanism = (
        "Higher income means households can spend more."
        if reference == "Figure 1"
        else "Better equipment saves time, raising output per hour."
    )
    for choice in ("A", "B"):
        for quoted_cause, quoted_benefit in [
            (cause, benefit),
            ("", ""),
            (benefit, cause),
            (cause, "invented " + benefit),
            ("invented " + cause, benefit),
            (cause, ""),
            (cause, mechanism),
        ]:
            client = Reviewer(
                {"choice": choice}, {"cause": quoted_cause, "benefit": quoted_benefit}
            )
            result = review.review_ocr_economics_relationship(
                client, stem=stem, mechanism=mechanism, reference=reference
            )
            task, credit = client.requests
            assert task.prompt.endswith(instruction)
            assert credit.prompt.endswith(mechanism)
            supported = (quoted_cause, quoted_benefit) == (cause, benefit)
            assert result.approved is (choice == "A" and supported)
            assert bool(result.ambiguity_issues) is (choice == "B")
            assert bool(result.marking_issues) is not supported


@pytest.mark.parametrize(
    "cause,benefit,reference",
    [
        ("Higher income", "reduces household spending", "Figure 1"),
        ("Better equipment", "reduces hourly output", "Table 1"),
        ("Higher income", "households can spend more", "Table 1"),
        ("Better equipment", "raising output per hour", "Figure 1"),
    ],
)
def test_quoted_relationship_must_match_the_source_and_direction(
    cause, benefit, reference
):
    evidence = review._OCRRelationshipMechanism(cause=cause, benefit=benefit)
    assert not evidence.matches(f"{cause}, {benefit}.", reference)


@pytest.mark.parametrize(
    "selection,issue,approved",
    [
        ("B", "", True),
        ("A", "", False),
        ("multiple", "", False),
        ("none", "", False),
        ("B", "Unclear term", False),
    ],
)
def test_printed_choice_distinguishes_incorrect_credit_from_ambiguity(
    selection, issue, approved
):
    client = Reviewer({"best_option": selection, "wording_issue": issue})
    result = review.review_printed_choice(
        client,
        stem="Which is a prime number?",
        choices=["4", "5", "6", "8"],
        credited_index=1,
    )
    assert client.requests[0].prompt.endswith("A. 4\nB. 5\nC. 6\nD. 8")
    assert result.approved is approved
    assert bool(result.factual_issues) is (selection == "A")
    assert bool(result.ambiguity_issues) is (
        selection in {"none", "multiple"} or bool(issue)
    )


def test_printed_index_chart_rejects_boolean_disguised_as_one():
    title = "Business sales index for Example"
    task = {
        "source_dependency": "figure",
        "task_operation": "transform",
        "command_word": "calculate",
        "mark_scheme": ["100%"],
        "prompt": f"Using the {title}, calculate the percentage change from 2024 to 2025. Give your answer to one decimal place.",
        "authoring_context": {
            "preserve_prompt": True,
            "preserve_mark_scheme": True,
            "calculation_expression": "(end - start) / start * 100",
            "calculation_variables": {"start": 1, "end": 2},
        },
    }
    sales = {
        "label": "Business sales index",
        "values_are_labels": True,
        "values": [1, 2],
    }
    chart = {"years": ["2024", "2025"], "title": title, "series": [sales]}
    source = {
        "title": "Example",
        "chart_title": title,
        "chart_labels": chart["years"],
        "chart_values": [1, 2],
        "fixed_chart_marking_sha256": review.chart_marking_digest(task),
        "printed_index_chart": chart,
        "evidence": [{"id": "example:chart", "text": json.dumps(chart)}],
    }
    assert review._bound_index_chart(task, source) is not None
    sales["values"] = [True, 2]
    source["evidence"] = [{"id": "example:chart", "text": json.dumps(chart)}]
    assert review._bound_index_chart(task, source) is None


@pytest.mark.parametrize(
    "scope,context",
    [
        (review.ACCOUNTING_PRIME_ENTRY_SCOPE, True),
        (review.ACCOUNTING_PAPER_TWO_RECALL_SCOPE, False),
    ],
)
def test_accounting_choice_shows_reference_and_source_requirement(
    accounting, scope, context
):
    candidate, workload = accounting[scope]
    target = {
        **TARGET,
        "requires_context": context,
        "demand_band": "low",
        "maximum_reasoning_steps": 2,
        "expected_minutes_min": 1.12,
        "expected_minutes_max": 1.88,
    }
    prompt = review._WorkloadPrompt(candidate, workload, target, "Check.").render()
    assert "reference demand is low" in prompt
    assert "1–2 steps and 1.12–1.88 minutes" in prompt
    assert ("must use a detail in the question" in prompt) is context
    assert ("No external source is required" in prompt) is not context


@pytest.mark.parametrize(
    "scope,include_drawings",
    [
        (review.ACCOUNTING_RETIREMENT_SCOPE, False),
        (review.ACCOUNTING_APPROPRIATION_SCOPE, True),
    ],
)
def test_partnership_workload_uses_only_figures_printed_so_far(
    accounting, scope, include_drawings
):
    from aqaaccountgen.case_data import PartnershipCase

    candidate, workload = accounting[scope]
    case = PartnershipCase.from_chart_values(
        candidate.identity_content["parent_source"]["chart_values"]
    )
    prompt = review._WorkloadPrompt(candidate, workload, TARGET, "Check.").render()
    printed, private = prompt.split("Private solution:")
    assert all(text in printed for text in case.candidate_retirement_paragraphs())
    for text in case.candidate_appropriation_paragraphs():
        assert (text in printed) is include_drawings
    assert all(step in private for step in workload.steps)


@pytest.mark.parametrize(
    "scope",
    [
        review.OCR_MONOPSONY_SCOPE,
        review.OCR_TRADE_ADJUSTMENT_SCOPE,
        review.OCR_INVESTMENT_CHANGE_SCOPE,
        review.OCR_PROFIT_COMPARISON_SCOPE,
        review.OCR_MARGINAL_COST_SCOPE,
        review.OCR_POLLUTION_OUTPUT_SCOPE,
        review.OCR_ELASTICITY_SPENDING_SCOPE,
        review.OCR_RESOURCE_TRANSFER_SCOPE,
        review.OCR_VALUE_JUDGEMENT_SCOPE,
        review.OCR_INCOME_ELASTICITY_SCOPE,
        review.OCR_CIRCULAR_FLOW_SCOPE,
        review.OCR_AUTOMATIC_STABILISER_SCOPE,
        review.OCR_TRADE_ELASTICITY_SCOPE,
        review.OCR_INTEREST_RATE_SCOPE,
        review.OCR_CALCULATION_CHOICE_SCOPE,
    ],
)
def test_ocr_economics_choice_workload_shows_only_printed_options_and_honours_veto(
    scope,
):
    candidate, workload = _sample(scope)
    part = candidate.review_content["part"]
    part.update(
        kind="multiple_choice", correct_choice=2, mark_scheme=["PRIVATE_CREDIT"]
    )
    checks = dict.fromkeys(review._compact_workload_schema()["required"], True)
    client = Reviewer({**checks, "shortcut": False, "verdict": "pass"})
    client.uses_fixed_workload_checks = True
    result = review._review_source_workload(client, "Q1", candidate, workload, TARGET)
    assert not result.approved and not result.shortcut_resistant
    (request,) = client.requests
    public, _, _ = request.prompt.partition("\nPrivate solution:\n")
    options = "A. North\nB. South\nC. East\nD. West"
    direction = "Write your answer to each question in the box provided."
    assert public.endswith(f"{direction}\n{part['prompt']}\n{options}")
    assert request.prompt.count(direction) == 1
    assert request.prompt.count(options) == 1
    assert "PRIVATE_CREDIT" not in request.prompt
    assert "correct_choice" not in request.prompt
    assert all(step not in public for step in workload.steps)


def test_business_sales_index_review_shows_both_series_and_only_printed_readings():
    from aqabizgen.cli import ADAPTER

    syllabus = ADAPTER.load_syllabus(
        Path("Resources/business/aqa/generator/data/syllabus.json")
    )
    form = ADAPTER.build(ADAPTER.load_rule("2"), syllabus, 26080106)
    task = _tasks(form, {topic.id: topic for topic in syllabus.topics})[0]
    candidate = _difficulty_candidate(task, task.question)
    workload = review._verified_source_workload(candidate)
    assert (
        workload is not None and workload.scope == review.AQA_BUSINESS_SALES_INDEX_SCOPE
    )
    source = candidate.review_content["parent_source"]
    chart = source["printed_index_chart"]
    prompt = review._WorkloadPrompt(candidate, workload, TARGET, "Check.").render()
    public, private = prompt.split("\nPrivate solution:\n")
    assert chart["title"] in public
    assert all(year in public for year in chart["years"])
    market, sales = chart["series"]
    assert market["label"] in public and sales["label"] in public
    assert all(str(value) in public for value in sales["values"])
    assert all(str(value) not in public for value in market["values"])
    assert source["fixed_chart_marking_sha256"] not in prompt
    assert private.splitlines() == workload.steps


def test_business_choices_include_the_printed_direction_before_any_table_or_figure():
    from aqabizgen.cli import ADAPTER

    syllabus = ADAPTER.load_syllabus(
        Path("Resources/business/aqa/generator/data/syllabus.json")
    )
    form = ADAPTER.build(ADAPTER.load_rule("1"), syllabus, 26080105)
    direction = form.sections[0].instructions
    assert direction == "Answer all 15 questions. Select one answer for each question."
    scopes = set()
    for task in _tasks(form, {topic.id: topic for topic in syllabus.topics}):
        question = task.question
        if question.kind != "multiple_choice":
            continue
        candidate = _difficulty_candidate(task, question)
        workload = review._verified_source_workload(candidate)
        if workload is None:
            continue
        prompt = review._WorkloadPrompt(candidate, workload, TARGET, "Audit.").render()
        public, private = prompt.split("\nPrivate solution:\n")
        assert prompt.count(direction) == 1
        assert f"Printed material:\n{direction}\n" in public
        options = "\n".join(
            f"{label}. {text}"
            for label, text in zip("ABCD", question.choices, strict=True)
        )
        assert public.endswith(f"{question.prompt}\n{options}")
        if int(question.number) == 5:
            assert f"{direction}\n{question.prompt}" in public
        if int(question.number) == 6:
            assert f"{direction}\nFigure 1 shows" in public
        assert private.splitlines() == workload.steps
        scopes.add(workload.scope)
    assert scopes == {
        review.AQA_BUSINESS_CHOICE_TRANSFORM_SCOPE,
        review.AQA_BUSINESS_CHOICE_ANALYSE_SCOPE,
    }


@pytest.mark.parametrize(
    "subject,direction,minutes",
    [
        (
            "AQA A-level Business",
            "Answer all 15 questions. Select one answer for each question.",
            1.2,
        ),
        (
            "AQA A-level Economics",
            "Answer all 30 questions. For each question, select one answer.",
            1.5,
        ),
        (
            "OCR A-level Economics",
            "Write your answer to each question in the box provided.",
            1.5,
        ),
    ],
)
def test_recall_review_uses_the_printed_board_direction(subject, direction, minutes):
    candidate, _ = _sample(review.OCR_VALUE_JUDGEMENT_SCOPE)
    part = candidate.review_content["part"]
    part.update(
        rule_id="mcq",
        kind="multiple_choice",
        marks=1,
        task_operation="retrieve",
        source_dependency="none",
        authoring_context={},
        mark_scheme=["DO_NOT_SEND"],
    )
    client = Reviewer({"work": "one_fact", "verdict": "pass", "failed_checks": []})
    client.compact_local_ollama = True
    target = {
        "demand_band": "low",
        "required_cognitive_operations": ["retrieve"],
        "minimum_reasoning_steps": 1,
        "maximum_reasoning_steps": 2,
        "expected_minutes_min": minutes * 0.75,
        "expected_minutes_max": minutes * 1.25,
        "requires_context": False,
        "requires_shortcut_resistance": False,
        "private_notes": "DO_NOT_SEND",
    }
    result = review.require_difficulty_review(
        client,
        item_id="Q1",
        subject=subject,
        target=target,
        candidate=candidate,
        specification={},
        canonical_solution={
            "integrity_version": review.NUMERIC_INTEGRITY_VERSION,
            "solution_source": "independent-model",
        },
    )
    (request,) = client.requests
    assert review._WORKLOAD_CRITERIA in request.prompt
    assert review._workload_reference(target) in request.prompt
    assert "requires_shortcut_resistance" not in request.prompt
    assert "uncertain" in request.prompt
    assert request.prompt.count(direction) == 1
    assert request.prompt.endswith(
        f"{direction}\n{part['prompt']}\nA. North\nB. South\nC. East\nD. West"
    )
    assert "DO_NOT_SEND" not in request.prompt
    assert result.estimated_minutes == minutes
    assert result.approved


@pytest.mark.parametrize("criterion", get_args(review._WorkloadCheck))
def test_recall_veto_survives_an_inconsistent_pass(criterion):
    client = Reviewer(
        {"work": "one_fact", "verdict": "pass", "failed_checks": [criterion]}
    )
    part = {"prompt": "Which is an asset?", "choices": ["A", "B", "C", "D"]}
    result = review._review_one_mark_recall(
        client, part, "AQA A-level Business", {"demand_band": "low"}
    )
    assert not result.approved
    assert result.observed_cognitive_operations == []
    with pytest.raises(review.GenerationEvidenceError, match="despite failed checks"):
        review._validate_difficulty_result(result, {}, item_id="Q1")


@pytest.mark.parametrize(
    "scope",
    sorted(
        {
            *review.BUSINESS_CASE_EXTENDED_SCOPES,
            *review.BUSINESS_CASE_EXPLANATION_SCOPES,
        }
    ),
)
def test_business_levels_allow_equivalent_reasoning_but_still_reject_shortcuts(scope):
    candidate, workload = _sample(scope)
    part = candidate.review_content["part"]
    part["source_references"] = ["Extract 1"]
    candidate.review_content["parent_source"]["evidence"] = [
        {"id": "Extract 1", "text": "Two new entrants offer lower prices."}
    ]
    client = Reviewer({"verdict": "reject", "failed_checks": ["shortcut"]})
    result = review._review_source_workload(client, "Q1", candidate, workload, TARGET)
    (request,) = client.requests
    public, private = request.prompt.split("\nPrivate solution:\n")
    assert "Two new entrants offer lower prices." in public
    assert private.splitlines() == workload.steps
    if scope in review.BUSINESS_CASE_EXTENDED_SCOPES:
        assert "one example" in public and "equivalent depth" in public
        assert ("supported judgement" in public) is (workload.operation == "judge")
        assert "forming the links below" not in public
    else:
        assert "forming the links below" in public
    assert not result.approved and not result.shortcut_resistant


def test_aqa_economics_choices_include_the_printed_section_direction():
    from aqaecongen.cli import ADAPTER

    syllabus = ADAPTER.load_syllabus(
        Path("Resources/economics/aqa/generator/data/syllabus.json")
    )
    form = ADAPTER.build(ADAPTER.load_rule("3"), syllabus, 26080104)
    section = form.sections[0]
    assert "select one answer" in section.instructions
    scopes = set()
    for task in _tasks(form, {topic.id: topic for topic in syllabus.topics}):
        if task.question.kind != "multiple_choice":
            continue
        candidate = _difficulty_candidate(task, task.question)
        workload = review._verified_source_workload(candidate)
        if workload is None:
            continue
        prompt = review._WorkloadPrompt(candidate, workload, TARGET, "Audit.").render()
        assert prompt.count(section.instructions) == 1
        scopes.add(workload.scope)
    assert scopes == {
        review.AQA_ECONOMIC_SHIFT_SCOPE,
        review.AQA_ECONOMICS_STEM_TRANSFORM_SCOPE,
        review.AQA_ECONOMICS_STEM_ANALYSE_SCOPE,
    }


def test_aqa_economics_shift_review_includes_every_printed_option_in_order():
    from aqaecongen.cli import ADAPTER
    from aqaecongen.generator import VISUAL_SPECS

    syllabus = ADAPTER.load_syllabus(
        Path("Resources/economics/aqa/generator/data/syllabus.json")
    )
    form = ADAPTER.build(ADAPTER.load_rule("3"), syllabus, 26080104)
    reviewed = set()
    for task in _tasks(form, {topic.id: topic for topic in syllabus.topics}):
        question = task.question
        if int(question.number) not in VISUAL_SPECS:
            continue
        candidate = _difficulty_candidate(task, question)
        workload = review._verified_source_workload(candidate)
        assert workload and workload.scope == review.AQA_ECONOMIC_SHIFT_SCOPE
        prompt = review._WorkloadPrompt(candidate, workload, TARGET, "Audit.").render()
        assert question.prompt in prompt
        options = "\n".join(
            f"{label}. {text}"
            for label, text in zip("ABCD", question.choices, strict=True)
        )
        assert prompt.count(options) == 1
        assert all(step not in prompt for step in workload.steps)
        reviewed.add(int(question.number))
    assert reviewed == set(VISUAL_SPECS)


def test_workload_distinguishes_printed_material_from_private_credit_and_step_limits():
    candidate, workload = _sample(review.AQA_SQL_SELECT_WORKLOAD)
    points = ["Filter by account", "Order by date"]
    candidate.review_content["part"]["marking"] = {
        "points": points,
        "internal_note": "DO_NOT_SEND",
    }
    target = {**TARGET, "required_cognitive_operations": ["apply"]}
    prompt = review._WorkloadPrompt(candidate, workload, target, "Audit.").render()
    instructions, raw = prompt.rsplit("\n", 1)
    fields = json.loads(raw)
    assert "private worked solution" in instructions
    assert "DO_NOT_SEND" not in prompt
    assert fields["stem"] == candidate.review_content["stem"]
    assert fields["work"] == workload.steps
    assert fields["credit_points"] == points
    for name in (
        "required_cognitive_operations",
        "minimum_reasoning_steps",
        "maximum_reasoning_steps",
        "expected_minutes_min",
        "expected_minutes_max",
    ):
        assert fields["assessment"][name] == target[name]


@pytest.mark.parametrize("number", [-1, 0, 1, 2, 3, 100])
def test_discussion_rejects_missing_invented_or_irrelevant_credit(number):
    client = Reviewer({"criterion_number": number})
    result = review.review_economics_discussion(
        client,
        question="Discuss the view that a subsidy should be introduced.",
        marking=[
            "Define a value judgemental error.",
            "A judgement in favour is required.",
        ],
    )
    assert not result.approved
    assert len(client.requests) == 1


def test_shared_stem_cannot_disclose_the_complete_marking_points():
    candidate, _ = _sample(review.AQA_SQL_SELECT_WORKLOAD)
    part = candidate.review_content["part"]
    part["marking"] = {"points": ["Apply a filter.", "Sort by date."]}
    candidate.review_content["stem"] = "The task involves a filter."
    assert review._aqa_cs_workload(candidate, part) is None
    candidate.review_content["stem"] += " APPLY A FILTER.\nSort by date."
    with pytest.raises(ValueError, match="shared stem"):
        review._aqa_cs_workload(candidate, part)


@pytest.mark.parametrize(
    "scope", [review.OCR_TRADE_ADJUSTMENT_SCOPE, review.AQA_SQL_SELECT_WORKLOAD]
)
def test_verified_workload_always_requires_the_shortcut_check(scope):
    candidate, workload = _sample(scope)
    target = {**TARGET, "requires_shortcut_resistance": False}
    checks = dict.fromkeys(review._compact_workload_schema()["required"], True)
    reviewer = Reviewer({**checks, "verdict": "pass", "shortcut": False})
    reviewer.uses_fixed_workload_checks = True
    result = review._review_source_workload(reviewer, "Q1", candidate, workload, target)
    assert not result.approved and not result.shortcut_resistant
    prompt = reviewer.requests[0].prompt
    assert "shortcut = required steps cannot be bypassed" in prompt
    assert "all nine checks" in prompt
    assert '"requires_shortcut_resistance":false' not in prompt
    assert '"shortcut_resistance_required":false' not in prompt
    assert target["requires_shortcut_resistance"] is False


@pytest.mark.parametrize("index", [0, 1])
def test_both_ledger_rows_must_be_totals_before_request(index):
    rows = [
        "Credit sales, year-end total: £400.",
        "Returns by credit customers, year-end total: £70.",
    ]
    rows[index] = rows[index].replace("year-end total", "single transaction")
    result = review.review_sales_ledger_scope(
        Reviewer(),
        stem="Prepare the sales account.",
        public_source=tuple(rows),
        control=False,
    )
    assert result.source_issues and not result.approved
