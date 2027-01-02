"""Offline checks for workload evidence and review input boundaries."""

import json
from types import SimpleNamespace

import pytest

from Backend.Core import model_review as review
from Backend.Core.candidate_identity import difficulty_candidate_projection
from Backend.Core.subjects import ocr_case_discussion as discussion
from Backend.Core.subjects.economics_contracts import ocr_trade_elasticity_choice
from Backend.Core.subjects.ocr_economics_choices import ocr_calculation_case
from Backend.Core.subjects.ocr_programming_recall import construct_recall_stem
from Backend.Core.subjects.ocr_structure_recall import structure_recall_stem
from Backend.Core.subjects.selected_response import selected_response_contract
from tests.support.fixtures import RequestOnlyClient


def shared(part, **source):
    return difficulty_candidate_projection(
        route="shared", review_content={"part": part, "parent_source": source}
    )


@pytest.mark.parametrize(
    "prompt, marks, scope",
    [
        (
            structure_recall_stem("operating systems and utilities", "function"),
            2,
            review.OCR_STRUCTURE_RECALL_SCOPE,
        ),
        (
            "State one reason why speeding up arithmetic alone will not remove every delay in the fetch-decode-execute cycle.",
            1,
            review.OCR_ALGORITHM_RECALL_SCOPE,
        ),
        (
            construct_recall_stem(["sequence", "selection"], examples=True),
            2,
            review.OCR_CONSTRUCT_EXAMPLE_SCOPE,
        ),
    ],
)
def test_recall_requires_an_exact_tariff(prompt, marks, scope):
    part = {
        "prompt": prompt,
        "kind": "short_answer",
        "task_operation": "retrieve",
        "marks": marks,
        "expected_minutes": 2.5,
    }
    workload = review._verified_source_workload(shared(part))
    assert workload and workload.scope == scope and workload.minutes == 2.5
    assert len(workload.steps) == marks
    assert review._ocr_recall_workload({**part, "marks": marks + 1}) is None
    assert (
        review._ocr_recall_workload({**part, "prompt": "Explain this program."}) is None
    )


def test_ocr_analysis_requires_the_exact_program_and_operation():
    part = {
        "prompt": review.OCR_CYCLE_PROMPT,
        "kind": "analysis",
        "marks": 4,
        "expected_minutes": 5,
        "authoring_context": {"task_operation": "analyse"},
    }
    workload = review._verified_source_workload(shared(part))
    assert workload and workload.scope == review.OCR_CYCLE_SCOPE
    assert workload.steps == list(review.OCR_CYCLE_STEPS)
    with pytest.raises(ValueError, match="strict-threshold"):
        review._verified_source_workload(
            shared(
                {**part, "prompt": review.OCR_BOUNDARY_PROMPT, "marks": 2},
                stimulus=["background"],
            )
        )


@pytest.mark.parametrize(
    "marks,scope",
    [
        (9, discussion.TRACE_DISCUSSION_WORKLOAD_SCOPE),
        (12, discussion.DISCUSSION_WORKLOAD_SCOPE),
    ],
)
def test_discussion_trace_binds_source_and_distinct_steps(marks, scope):
    part = {
        "prompt": discussion.OCR_CONTACT_RECORDS_STEM,
        "kind": "extended_response",
        "marks": marks,
        "expected_minutes": 15,
        "authoring_context": {"task_operation": "judge"},
    }
    candidate = shared(part, stimulus=[discussion.OCR_CONTACT_RECORDS_CASE])
    workload = review._verified_source_workload(candidate)
    assert workload and workload.scope == scope
    payload = {
        "verified_scope": discussion.OCR_CONTACT_RECORDS_SCOPE,
        "solution_source": "deterministic-candidate-inputs",
        "evidence_ids": [discussion.DISCUSSION_CASE_ID],
        "steps": list(discussion.OCR_CONTACT_RECORDS_WORK),
    }
    assert review._matches_workload_trace(candidate, workload, payload, part)
    assert not review._matches_workload_trace(
        shared(part, stimulus=["unrelated"]), workload, payload, part
    )
    payload.update(
        verified_scope="semantic-review-only", solution_source="independent-model"
    )
    assert review._matches_workload_trace(candidate, workload, payload, part)
    payload["steps"][1] = payload["steps"][0]
    assert not review._matches_workload_trace(candidate, workload, payload, part)


def test_restructuring_verification_binds_the_two_printed_changes():
    part = {
        "rule_id": "analysis_1",
        "prompt": "Analyse how restructuring could influence response speed.",
        "kind": "analysis",
        "marks": 9,
        "task_operation": "analyse",
        "source_dependency": "figure",
    }
    table = "Feature | Before restructuring | After restructuring\nLevels of hierarchy | 6 | 4\nAverage span of control | 5 | 9"
    candidate = shared(part, evidence=[{"id": "Restructuring table", "text": table}])
    workload = review._verified_source_workload(candidate)
    assert workload and workload.steps[:2] == [
        "Levels of hierarchy decreases from 6 to 4.",
        "Average span of control increases from 5 to 9.",
    ]
    payload = {
        "verified_scope": "semantic-review-only",
        "solution_source": "independent-model",
        "evidence_ids": ["Restructuring table"],
        "steps": [
            *workload.steps[:2],
            "Fewer approval stages shorten delays.",
            "Managers may take longer to respond to more reports.",
        ],
    }
    assert review._matches_workload_trace(candidate, workload, payload, part)
    payload["steps"][0] = "Levels of hierarchy stay at 6."
    assert not review._matches_workload_trace(candidate, workload, payload, part)


def test_hex_input_cannot_override_printed_number():
    part = {
        "kind": "calculation",
        "marks": 1,
        "expected_minutes": 1,
        "prompt": "Calculate the hexadecimal representation of the denary value 245.",
        "authoring_context": {
            "cs_input_contract": {"kind": "denary-hex", "value": 245}
        },
    }
    workload = review._verified_source_workload(shared(part))
    assert workload and workload.scope == review.OCR_HEX_WORKLOAD
    assert "sixteen" in workload.steps[0]
    part["authoring_context"]["cs_input_contract"]["value"] = 244
    with pytest.raises(ValueError, match="conversion input"):
        review._verified_source_workload(shared(part))


@pytest.mark.parametrize(
    "text",
    [
        '{"years":[],"years":["2024"]}',
        '{"years":["2024"]',
        '{"series":[{"label":"A","label":"B"}],"years":["2024"]}',
    ],
)
def test_chart_receipts_reject_ambiguous_or_broken_json(text):
    assert not review._chart_evidence_matches(
        [{"id": "q1:chart", "text": text}], {"years": ["2024"]}
    )


def test_chart_is_bound_to_the_interval_units_and_marking():
    task = {
        "prompt": "Using the Business sales index for X, calculate the percentage change from 2023 to 2024. Give your answer to one decimal place.",
        "command_word": "Calculate",
        "source_dependency": "figure",
        "task_operation": "transform",
        "authoring_context": {
            "preserve_prompt": True,
            "preserve_mark_scheme": True,
            "calculation_expression": "(end - start) / start * 100",
            "calculation_variables": {"start": 100, "end": 105},
        },
        "marks": 2,
        "mark_scheme": ["5.0%"],
    }
    chart = {
        "title": "Business sales index for X",
        "years": ["2023", "2024"],
        "series": [
            {
                "label": "Business sales index",
                "values_are_labels": True,
                "values": [100, 105],
            }
        ],
    }
    source = {
        "title": "X",
        "chart_title": chart["title"],
        "chart_labels": chart["years"],
        "chart_values": [100, 105],
        "printed_index_chart": chart,
        "fixed_chart_marking_sha256": review.chart_marking_digest(task),
        "evidence": [{"id": "item:chart", "text": json.dumps(chart)}],
    }
    assert review._bound_index_chart(task, source)
    for change in (
        {"title": "Y"},
        {"chart_labels": ["2021", "2024"]},
        {"chart_values": [100, False]},
        {"evidence": None},
    ):
        assert review._bound_index_chart(task, {**source, **change}) is None
    assert review._bound_index_chart({**task, "mark_scheme": [""]}, source) is None
    chart["title"] = "Wrong title"
    assert review._bound_index_chart(task, source) is None


def test_compact_review_only_exposes_candidate_fields_and_trace():
    class Reader(RequestOnlyClient):
        compact_local_ollama = True

        def generate_request(self, request):
            assert "withheld" not in request.prompt
            assert "Classify the translator" in request.prompt
            assert "Identify its role" in request.prompt
            return {
                "approved": True,
                "estimated_demand": "low",
                "reasoning_steps": 1,
                "estimated_minutes": 0,
                "tariff_fit": True,
                "command_word_fit": True,
                "profile_fit": True,
                "context_fit": True,
                "observed_cognitive_operations": ["retrieve"],
                "cognitive_operations_fit": True,
                "reasoning_range_fit": True,
                "shortcut_resistant": True,
                "timing_fit": True,
                "scaffolding_fit": True,
                "issues": [],
            }

    candidate = difficulty_candidate_projection(
        route="aqa-computer-science",
        review_content={
            "part": {
                "prompt": "Classify the translator",
                "marks": 1,
                "internal": "withheld",
            }
        },
    )
    solution = SimpleNamespace(
        verified_scope=review.AQA_SOFTWARE_CLASSIFICATION_SCOPE,
        steps=("Identify its role",),
        answer="withheld",
    )
    with pytest.raises(ValueError, match="missing timing"):
        review.difficulty_review(
            Reader(),
            item_id="Q1",
            subject="Computer Science",
            target={"reference_comparison_basis": "withheld"},
            candidate=candidate,
            specification={},
            canonical_solution=solution,
        )


@pytest.mark.parametrize(
    "text,error",
    [(" ", "no generated text"), ("Calculate 13 units.", "numeric quantity")],
)
def test_new_draft_preserves_numeric_inputs(text, error):
    with pytest.raises(ValueError, match=error):
        review.assert_materially_new("Calculate 12 units.", text, item_id="Q1")


@pytest.mark.parametrize(
    "check,arguments,count",
    [
        (review.review_business_fiscal_policy, {"indicative_content": []}, 2),
        (review.review_business_innovation_hr, {"indicative_content": []}, 2),
        (
            review.review_economics_diagram,
            {"axes": (("Price", "rise"),), "marking": []},
            1,
        ),
        (review.review_economics_theory, {"marking": []}, 1),
    ],
)
def test_empty_marking_guidance_blocks_review_without_a_request(
    check, arguments, count
):
    result = check(RequestOnlyClient(), **arguments)
    assert not result.approved
    assert len(result.marking_issues) == count


def test_unrecognised_essay_and_unbound_index_cannot_reach_a_reviewer():
    client = RequestOnlyClient()
    with pytest.raises(ValueError, match="known printed proposition"):
        review.review_ocr_macro_essay(
            client, stem="Discuss imports.", indicative_judgement=""
        )
    result = review.review_business_index_wording(
        client, shared({"prompt": "Calculate the change."})
    )
    assert not result.approved and result.source_issues


def test_trade_examples_must_be_separated_and_factually_correct():
    class Reader(RequestOnlyClient):
        def generate_request(self, request):
            if "Receivables:" in request.prompt:
                return {
                    "entry": "debit",
                    "benefit": "receivables",
                    "issue": "Incorrect entry.",
                }
            return {"entry": "credit", "benefit": "revenue", "issue": ""}

    rows = [
        {"text": "Receivables: incorrect entry"},
        {"text": "Revenue: avoid overstatement"},
        {"text": "Level 3"},
    ]
    with pytest.raises(ValueError, match="separate"):
        review._review_separate_trade_reasons(
            RequestOnlyClient(), review.ACCOUNTING_TRADE_ENTRY_PROMPT, rows[1:]
        )
    result = review._review_separate_trade_reasons(
        Reader(), review.ACCOUNTING_TRADE_ENTRY_PROMPT, rows
    )
    assert not result.approved and result.marking_issues == ["Incorrect entry."]


@pytest.mark.parametrize(
    "version,source",
    [(3, "deterministic-dequeue-task-v3"), (4, review.OCR_HEX_WORKLOAD)],
)
def test_public_operation_evidence_cannot_be_relabelled(version, source):
    with pytest.raises(ValueError, match="verified operations must match"):
        review.PublicTaskOperationEvidence.model_validate(
            {
                "schema_version": version,
                "source": source,
                "candidate_task_sha256": "a" * 64,
                "candidate_authors_declarative_sql": False,
                "declarative_sql_statement_kind": None,
                "verified_operations": ["retrieve"],
            }
        )


def test_trade_elasticity_requires_the_complete_option_set():
    stem, options = ocr_trade_elasticity_choice("threshold")
    part = {
        "kind": "multiple_choice",
        "marks": 1,
        "prompt": stem,
        "choices": options[::-1],
        "authoring_context": {"retrieval_competency": "trade_elasticity"},
    }
    workload = review._verified_source_workload(shared(part))
    assert workload and workload.scope == review.OCR_TRADE_ELASTICITY_SCOPE
    assert "exceed one" in workload.steps[0]
    assert (
        review._verified_source_workload(shared({**part, "choices": options[:3]}))
        is None
    )


def test_mutually_dependent_cinema_profits_require_two_different_signs():
    stem = "A cinema is considering a loyalty scheme that costs £100 per month. The scheme would add £120 in monthly contribution before its cost if the rival cinema does not match it, but £75 if it does. What can the cinema conclude about the effect on profit?"
    part = {
        "kind": "multiple_choice",
        "marks": 1,
        "task_operation": "analyse",
        "prompt": stem,
        "choices": [
            "The scheme raises profit only if its rival does not match it, because only then does the extra contribution cover the cost",
            "The scheme raises profit only when the rival matches it, because only then does the extra contribution cover the cost",
            "The scheme raises profit in both cases because both outcomes add contribution",
            "The scheme lowers profit in both cases because the cinema pays for it either way",
        ],
        "authoring_context": {"market_structure_scenario": True},
    }
    workload = review._verified_source_workload(shared(part))
    assert workload and workload.scope == review.OCR_PROFIT_COMPARISON_SCOPE
    assert "−£25" in workload.steps[0] and "+£20" in workload.steps[1]
    assert (
        review._verified_source_workload(
            shared({**part, "prompt": stem.replace("£75", "£110")})
        )
        is None
    )


@pytest.mark.parametrize(
    "operation,inputs,mode,choices,scope",
    [
        (
            "economic_shift",
            {
                "curve": "D",
                "direction": "right",
                "scope": "market",
                "x_axis": "Quantity",
                "y_axis": "Price",
            },
            ("analyse", "figure"),
            [
                f"Equilibrium price {p} and equilibrium quantity {q}"
                for p in ("rises", "falls")
                for q in ("rises", "falls")
            ],
            review.AQA_ECONOMIC_SHIFT_SCOPE,
        ),
        (
            "index_percentage_increase",
            {"base": "100", "rate_percent": "10"},
            ("transform", "stem"),
            ["101.0", "110.0", "120.0", "130.0"],
            review.AQA_ECONOMICS_STEM_TRANSFORM_SCOPE,
        ),
        (
            "gross_profit",
            {"revenue": "90", "cost_of_sales": "60"},
            ("transform", "stem"),
            ["£10m", "£20m", "£30m", "£40m"],
            review.AQA_BUSINESS_CHOICE_TRANSFORM_SCOPE,
        ),
        (
            "strategic_drift",
            {"external_change": "high", "strategic_change": "low"},
            ("analyse", "figure"),
            [
                "Strategic drift",
                "Strategic fit",
                "Product development",
                "Diversification",
            ],
            review.AQA_BUSINESS_CHOICE_ANALYSE_SCOPE,
        ),
    ],
)
def test_choice_scope_binds_operation_and_source(
    operation, inputs, mode, choices, scope
):
    part = {
        "rule_id": "mcq",
        "kind": "multiple_choice",
        "marks": 1,
        "task_operation": mode[0],
        "source_dependency": mode[1],
        "choices": choices,
        "authoring_context": {
            "selected_response_contract": selected_response_contract(
                operation, inputs=inputs
            )
        },
    }
    workload = review._aqa_economics_theory_workload(part)
    assert workload and workload.scope == scope and len(workload.steps) == 2
    assert (
        review._aqa_economics_theory_workload({**part, "source_dependency": "none"})
        is None
    )


def test_simple_multiplier_workload_rejects_an_edited_stem():
    operation = "simple_expenditure_multiplier"
    inputs = {"marginal_propensity_to_consume": "0.8"}
    case = ocr_calculation_case(operation, inputs)
    part = {
        "kind": "multiple_choice",
        "marks": 1,
        "task_operation": "transform",
        "choices": list(case.choices),
        "prompt": case.prompt,
        "authoring_context": {
            "selected_response_contract": selected_response_contract(
                operation, inputs=inputs
            )
        },
    }
    workload = review._verified_source_workload(shared(part))
    assert workload and workload.scope == review.OCR_CALCULATION_CHOICE_SCOPE
    assert case.step in workload.steps
    with pytest.raises(ValueError, match="public calculation stem"):
        review._verified_source_workload(
            shared({**part, "prompt": case.prompt.replace("0.8", "0.7")})
        )


def test_stack_queue_review_keeps_independent_credit_private():
    stem = structure_recall_stem("stacks and queues", "removal")
    part = {
        "prompt": stem,
        "kind": "short_answer",
        "task_operation": "retrieve",
        "marks": 2,
        "expected_minutes": 2.14,
    }
    candidate = shared(part)
    work = review._verified_source_workload(candidate)
    assert work and work.scope == review.OCR_STRUCTURE_RECALL_SCOPE
    prompt = review._WorkloadPrompt(
        candidate, work, {"requires_context": False}, "Check."
    ).render()
    printed, private = prompt.split("Private solution:")
    assert printed.endswith(stem + "\n")
    assert private.strip().splitlines() == work.steps
    assert all(step not in printed for step in work.steps)
    for wrong_marks in (1, 3):
        assert review._ocr_recall_workload({**part, "marks": wrong_marks}) is None
