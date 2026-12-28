"""Offline evidence checks for solver, workload, credit and provider boundaries."""

import json
import urllib.request
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from cspapergen.question_bank import fitness_centre_sql_contract

from Backend.Core import independent_solver as solver
from Backend.Core import model_review as review
from Backend.Core import open_credit as credit
from Backend.Core import providers
from Backend.Core.candidate_identity import difficulty_candidate_projection
from Backend.Core.subjects import aqa_cpu_derivation as cpu
from Backend.Core.subjects import ocr_analysis_tasks as analysis
from Backend.Core.subjects import ocr_case_discussion as discussion
from Backend.Core.subjects import ocr_economics_choices as economics
from Backend.Core.subjects.business_analysis import business_evaluation_work
from Backend.Core.subjects.selected_response import selected_response_contract
from tests.test_model_review import ReviewClient, _difficulty_raw_with_operations
from tests.test_open_credit_reconciliation import (
    ReplaySolver,
    adjudication_response,
    cpu_fixture,
)
from tests.test_workload_review_paths import TARGET, Reviewer


def test_required_solve_refuses_abstention_from_solver_extension():
    class AbstainingSolver(solver.IndependentSolver):
        def _solve(self, *args, **kwargs):
            return None

    extension = AbstainingSolver()
    assert extension.solve_if_deterministic({}, []) is None
    with pytest.raises(ValueError, match="no solution"):
        extension.solve({}, [])


def test_mapping_and_rubric_do_not_turn_unknown_fields_into_text():
    item = SimpleNamespace(id="Q1", marks=1)
    assert solver._as_mapping(item) == {"id": "Q1", "marks": 1}
    with pytest.raises(TypeError, match="object"):
        solver._as_mapping(["Q1"])
    assert solver._string_list([{}, None, {"point": False}, {"answer": " 12 "}]) == [
        "12"
    ]


def test_ansoff_solution_routes_to_compact_recall_check():
    part = {
        "id": "Q1",
        "subject": "business_aqa",
        "rule_id": "mcq",
        "kind": "multiple_choice",
        "marks": 1,
        "task_operation": "retrieve",
        "source_dependency": "none",
        "prompt": "Which Ansoff option combines new products with existing markets?",
        "choices": [
            "Market penetration",
            "Market development",
            "Product development",
            "Diversification",
        ],
    }
    solution = solver.IndependentSolver().solve(part, [])
    assert solution.answer == "Product development"
    assert solution.verified_scope == review.AQA_BUSINESS_CONCEPT_CHOICE_SCOPE
    client = Reviewer({"verdict": "pass", "work": "two_facts", "failed_checks": []})
    client.compact_local_ollama = True
    result = review.require_difficulty_review(
        client,
        item_id="Q1",
        subject="AQA A-level Business",
        target={"required_cognitive_operations": ["retrieve"]},
        candidate=difficulty_candidate_projection(
            route="shared", review_content={"part": part, "parent_source": {}}
        ),
        specification={},
        canonical_solution=solution,
    )
    assert result.approved and result.reasoning_steps == 2
    assert result.estimated_minutes == 1.2
    assert "one-mark Business" in client.requests[0].prompt


def test_business_strategy_cannot_compare_itself():
    prompt = "A business operating in urban delivery recorded revenue growth of 4% last year and has an investment budget of £5m. Evaluate whether prioritising leadership styles rather than risk, reward and opportunity cost is likely to be the better way to improve operating profit over the next 3 years."
    assert business_evaluation_work(prompt)
    assert (
        business_evaluation_work(
            prompt.replace("risk, reward and opportunity cost", "leadership styles")
        )
        is None
    )


def test_cpu_store_instruction_cannot_be_assumed_from_generic_stem():
    item = {
        "subject": "AQA Computer Science",
        "kind": "stored_program",
        "context": cpu.AQA_STORE_STEM,
        "prompt": cpu.AQA_STORE_TASK,
        "marks": 6,
    }
    assert cpu.solve_cpu_application(item)
    item["context"] = (
        "A computer executes machine-code instructions using the stored program concept."
    )
    assert cpu.solve_cpu_application(item) is None


def test_cpu_contract_can_be_carried_by_the_part_but_review_is_bound_to_answer():
    _, part, item, solution = cpu_fixture()
    item["open_credit_contract"] = item["authoring_context"].pop("open_credit_contract")
    assert credit.validate_open_credit_contract(item) == part.open_credit_contract
    client = ReplaySolver(exact_response=adjudication_response(part))
    stale = solution.model_copy(update={"credit_policy_version": "obsolete"})
    with pytest.raises(ValueError, match="current independently solved"):
        credit.review_open_credit(client, item, stale)
    assert not client.prompts
    evidence = credit.review_open_credit(client, item, solution)
    other = solution.model_copy(
        update={"answer": "Instructions are fetched in parallel."}
    )
    with pytest.raises(ValueError, match="another independent answer"):
        credit.validate_open_credit_review(item, evidence, solution=other)


def test_cpu_quote_requires_a_known_criterion_and_substantive_clause():
    assert not credit._relation_is_qualified("only sometimes", None)
    assert not credit._cpu_quote_supports_criterion("instructions-main-memory", "   ")
    with pytest.raises(ValueError, match="unknown CPU credit"):
        credit._cpu_quote_supports_criterion(
            "invented", "Instructions are stored in main memory."
        )


def test_legacy_bus_width_distinguishes_selectable_locations_and_parallel_transfer():
    example = analysis.worked_analysis(
        analysis.ANALYSIS_TASKS[analysis.OCR_BUS_WIDTH_DRAFT]
    )
    assert "8 address lines can select 256 locations" in example
    assert "16 data lines can carry 16 bits" in example


def test_misplaced_return_example_stops_at_first_valid_record():
    task = next(
        task
        for task in analysis.ANALYSIS_TASKS.values()
        if task.scope == "ocr-cs-return-inside-import-v1"
    )
    assert "returns [4]" in analysis.worked_analysis(task)


@pytest.mark.parametrize("issue", ["missing", "duplicated", "delayed"])
def test_qualitative_case_only_includes_assessed_fault(issue):
    case = "A developer is developing a warehouse. During its busiest interval, the system processes 600 records. It must continue to behave predictably when data is missing, duplicated or delayed. The team is also considering alternatives."
    prompt = discussion.discussion_instruction(
        "problem decomposition", "the warehouse", "correctness", issue
    )
    assert (
        discussion.qualitative_discussion_case(case, prompt)
        == f"A developer is developing a warehouse. It must continue to behave predictably when data is {issue}."
    )
    assert bool(discussion.delayed_record_discussion_example(prompt, case)) == (
        issue == "delayed"
    )


def test_inflation_rejects_exhausted_distractor_pool(monkeypatch):
    collisions = Mock(return_value=SimpleNamespace(choices=["5%", "5%", "10%", "20%"]))
    monkeypatch.setattr(economics, "ocr_calculation_case", collisions)
    with pytest.raises(ValueError, match="distinct inflation choices"):
        economics.seeded_calculation_inputs("consumer_price_inflation", 1)
    assert (
        len({call.args[1]["producer_current"] for call in collisions.call_args_list})
        == 12
    )


def test_stem_analysis_uses_interest_rate_direction_and_credit_share():
    contract = selected_response_contract(
        "interest_rate_demand_change",
        inputs={
            "interest_rate_before": "3",
            "interest_rate_after": "5",
            "credit_share_percent": "25",
        },
    )
    part = {
        "rule_id": "mcq",
        "kind": "multiple_choice",
        "marks": 1,
        "source_dependency": "stem",
        "task_operation": "analyse",
        "choices": [
            "Credit-financed consumption and investment weaken",
            "Credit-financed consumption and investment strengthen",
            "Credit-financed consumption and investment are unchanged",
            "Only investment strengthens",
        ],
        "authoring_context": {"selected_response_contract": contract},
    }
    workload = review._aqa_economics_theory_workload(part)
    assert workload.scope == review.AQA_ECONOMICS_STEM_ANALYSE_SCOPE
    assert "borrowing costs" in workload.steps[0]


def test_sql_workload_rejects_an_edited_candidate_prompt():
    schema = fitness_centre_sql_contract()
    intent = next(iter(schema.intents))
    task = {"sql_intent_id": intent, "prompt": "Write a query returning all records."}
    candidate = difficulty_candidate_projection(
        route="aqa-computer-science",
        review_content={
            "stimulus": {
                "sql_contract": schema.model_dump(),
                "code": review.render_sql_schema(schema),
            }
        },
        identity_content={"question": {"style_id": "sql_normalisation"}},
    )
    with pytest.raises(ValueError, match="differs from the printed task"):
        review._aqa_cs_workload(candidate, task)


def test_contribution_prompt_omits_unprinted_production_split():
    scope = review.ACCOUNTING_CONTRIBUTION_WRITTEN_SCOPE
    workload = review._VerifiedSourceWorkload(
        scope,
        *review._SOURCE_WORKLOADS[scope],
        [
            "Calculate contribution per unit",
            "Multiply by quantity",
            "Deduct fixed costs",
        ],
    )
    prompt = "Calculate total contribution and profit for 80 units sold at £15 with variable cost £6 per unit and fixed cost £210."
    candidate = difficulty_candidate_projection(
        route="shared", review_content={"part": {"prompt": prompt}}
    )
    audit = review._WorkloadPrompt(
        candidate, workload, TARGET, "Check the arithmetic."
    ).render()
    assert prompt in audit and "contribution per unit" in audit
    assert "both production observations" not in audit


def test_unverified_operation_cannot_satisfy_demand_target():
    result = review.DifficultyReviewResult(
        approved=True,
        estimated_demand="low",
        reasoning_steps=1,
        tariff_fit=True,
        command_word_fit=True,
        profile_fit=True,
        context_fit=True,
        observed_cognitive_operations=["retrieve"],
    )
    with pytest.raises(
        ValueError, match="missing required cognitive operations: analyse"
    ):
        review._validate_difficulty_result(
            result, {"required_cognitive_operations": ["analyse"]}, item_id="Q1"
        )


def test_compact_computing_review_without_solution_does_not_invent_one():
    class Reader(ReviewClient):
        compact_local_ollama = True

    client = Reader(_difficulty_raw_with_operations(["retrieve"]))
    part = {"prompt": "State the purpose of an interrupt.", "marks": 1}
    candidate = difficulty_candidate_projection(
        route="aqa-computer-science", review_content={"part": part}
    )
    review.difficulty_review(
        client,
        item_id="Q2",
        subject="Computer Science",
        target={},
        candidate=candidate,
        specification={},
    )
    packet = json.loads(client.prompt.rsplit("\n", 1)[1])
    assert packet["canonical_solution"] is None
    assert packet["candidate"]["part"] == part


def test_corrupt_projection_cannot_grant_operation_credit():
    candidate = difficulty_candidate_projection(
        route="aqa-computer-science",
        review_content={
            "part": {
                "task_operation": "program",
                "prompt": "Write one SELECT statement.",
            }
        },
    )
    assert review._public_task_operation_evidence(candidate).verified_operations == [
        "program"
    ]
    damaged = candidate.model_copy(update={"review_content": None})
    evidence = review._public_task_operation_evidence(damaged)
    assert not evidence.verified_operations
    assert not evidence.candidate_authors_declarative_sql


@pytest.mark.parametrize("bad_values", [[100], [100, False], [100, 0], [100, 1e14]])
def test_secondary_index_series_requires_a_valid_market_value_for_every_year(
    bad_values,
):
    task = {
        "prompt": "Using the Business sales index for Nova, calculate the percentage change from 2023 to 2024. Give your answer to one decimal place.",
        "command_word": "Calculate",
        "source_dependency": "figure",
        "task_operation": "transform",
        "authoring_context": {
            "preserve_prompt": True,
            "preserve_mark_scheme": True,
            "calculation_expression": "(end - start) / start * 100",
            "calculation_variables": {"start": 100, "end": 110},
        },
        "marks": 2,
        "mark_scheme": ["10.0%"],
    }

    def source(values):
        chart = {
            "title": "Market value and Nova sales (index values)",
            "years": ["2023", "2024"],
            "series": [
                {
                    "label": "Market value index",
                    "values_are_labels": False,
                    "values": values,
                },
                {
                    "label": "Business sales index",
                    "values_are_labels": True,
                    "values": [100, 110],
                },
            ],
        }
        return {
            "title": "Nova",
            "chart_title": "Business sales index for Nova",
            "chart_labels": chart["years"],
            "chart_values": [100, 110],
            "printed_index_chart": chart,
            "fixed_chart_marking_sha256": review.chart_marking_digest(task),
            "evidence": [{"id": "item:chart", "text": json.dumps(chart)}],
        }

    assert review._bound_index_chart(task, source([100, 108]))
    assert review._bound_index_chart(task, source(bad_values)) is None


@pytest.mark.parametrize("attempts", [1, 2, 3])
def test_transport_and_repair_preserve_the_terminal_failure(monkeypatch, attempts):
    client = providers.HostedLLMClient(provider="apple", model="test", api_key="")
    failures = [ValueError(f"invalid reply {n}") for n in range(attempts)]
    generate = Mock(side_effect=failures)
    monkeypatch.setattr(client, "_apple", generate)
    with pytest.raises(ValueError) as error:
        client.generate_json("Write one question.", retries=attempts)
    assert error.value is failures[-1]
    assert generate.call_count == attempts

    timeouts = [TimeoutError(f"timeout {n}") for n in range(attempts)]
    transport = Mock(side_effect=timeouts)
    monkeypatch.setattr(urllib.request, "urlopen", transport)
    monkeypatch.setattr(providers, "time", SimpleNamespace(sleep=Mock()))
    with pytest.raises(RuntimeError, match="timed out") as stopped:
        providers.urllib_request(
            "https://example.invalid", b"{}", {}, attempts=attempts
        )
    assert stopped.value.__cause__ is timeouts[-1]
    assert transport.call_count == attempts


@pytest.mark.parametrize(
    "records,expected",
    [((), []), (("bad", "invalid"), []), (("bad", "0", "9"), [0])],
)
def test_premature_import_returns_only_the_first_valid_record(records, expected):
    assert analysis._premature_import(records) == expected


def test_unrecognised_discussion_cannot_inherit_a_worked_example():
    case = "A team is developing a warehouse. It needs to operate when data is missing, duplicated or delayed."
    prompt = discussion.discussion_instruction(
        "another subject", "the warehouse", "correctness", "delayed"
    )
    assert discussion.printed_discussion_case(prompt, [case]) is None
    assert discussion.delayed_record_discussion_example(prompt, case) is None
