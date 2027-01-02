"""Reviewers must preserve every veto and apply the right tariff and evidence."""

from itertools import product

import pytest

from Backend.Core import model_review as review
from Backend.Core.subjects import edexcel_source_reasoning as reasoning
from tests.test_model_review import ReviewClient
from tests.test_model_review_edges import shared


class CompactReviewer(ReviewClient):
    compact_local_ollama = True


def test_every_compact_verdict_respects_all_nine_checks():
    names = set(review._compact_workload_schema()["required"]) - {"verdict"}
    assert len(names) == 9
    for values in product((True, False), repeat=len(names)):
        flags = dict(zip(sorted(names), values, strict=True))
        for verdict in ("pass", "reject"):
            parsed = review._compact_workload_review({**flags, "verdict": verdict})
            result = review._workload_review_result(
                parsed, band="low", steps=1, minutes=1.5
            )
            assert set(parsed.failed_checks) == {k for k, v in flags.items() if not v}
            assert result.approved == (all(values) and verdict == "pass")


@pytest.mark.parametrize(
    "subject,minutes",
    [
        ("AQA A-level Economics", 1.5),
        ("OCR A-level Economics", 1.5),
        ("AQA A-level Business", 1.2),
    ],
)
def test_one_mark_recall_uses_subject_timing(subject, minutes):
    client = CompactReviewer(
        {"verdict": "pass", "failed_checks": [], "work": "one_fact"}
    )
    candidate = shared(
        dict(
            rule_id="mcq",
            kind="multiple_choice",
            marks=1,
            task_operation="retrieve",
            source_dependency="none",
            choices=["Revenue", "Cost", "Profit", "Loss"],
            prompt="Which term means total sales income?",
        )
    )
    result = review.require_difficulty_review(
        client,
        item_id="q1",
        subject=subject,
        target={"demand_band": "low", "requires_shortcut_resistance": False},
        candidate=candidate,
        specification={},
        canonical_solution={
            "integrity_version": review.NUMERIC_INTEGRITY_VERSION,
            "solution_source": "independent-model",
        },
    )
    assert result.approved and result.estimated_minutes == minutes
    assert result.observed_cognitive_operations == ["retrieve"]
    assert "A. Revenue" in client.prompt and "D. Loss" in client.prompt


def test_level_examples_do_not_become_mandatory_content():
    client = CompactReviewer(review.ReviewResult(approved=True).model_dump())
    item = {"parts": [{"marking": {"levels": ["reasoned argument"]}}]}
    review.independent_review(
        client,
        item_id="q1",
        subject="Business",
        blueprint=item,
        candidate=item,
        specification={},
    )
    assert "Do not treat each indicative example as compulsory" in client.prompt


def test_intervention_discussion_depends_on_printed_evidence():
    task = {
        "marks": 12,
        "prompt": "With reference to Extract B, discuss whether government intervention could reshape incentives in housing and construction.",
    }
    text = (
        "Residents paid for cleaning and respiratory treatment without reimbursement. "
        "Monitoring used only two stations. Neighbours benefiting from backup paid no fee. "
        "All firms face the same annual inspection fee. Firms prefer grants for cleaner equipment. "
        "Residents want immediate emissions limits."
    )
    result = reasoning._extract_reasoning(task, {"source_text": text}, "B")
    assert result.scope == reasoning.INTERVENTION_SCOPE
    assert result.evidence_id == "B" and len(result.steps) == 5
    assert (
        reasoning._extract_reasoning(
            task, {"source_text": text.replace("two stations", "ten stations")}, "B"
        )
        is None
    )


def test_chart_reasoning_rejects_unknown_tasks_and_non_numeric_options():
    item = {
        "marks": 1,
        "choices": ["0", "1", "2", "3%"],
        "prompt": "Using Figure 1, which of the following is the change in the index between Year 1 and Year 4, in index points?",
    }
    source = {
        "kind": "line_graph",
        "unit": "index",
        "y_label": "Index",
        "point_labels": [f"Year {i}" for i in range(1, 5)],
        "values": [100, 102, 100, 101],
    }
    assert reasoning._source_choice(item, source, "A") is None
    source = {
        "kind": "exchange_rate_index_chart",
        "point_labels": [f"Year {i}" for i in range(1, 8)],
        "values": list(range(100, 107)),
    }
    assert reasoning._chart_reasoning(item, source, "A") is None


@pytest.mark.parametrize(
    "verdict,checks,expected",
    [
        (
            "pass",
            ["shortcut"],
            [
                "reviewer passed the workload despite failed checks",
                "shortcut check failed",
            ],
        ),
        (
            "reject",
            ["shortcut"],
            ["reviewer rejected the verified workload", "shortcut check failed"],
        ),
        (
            "reject",
            [],
            ["reviewer rejected the workload without identifying a failed check"],
        ),
    ],
)
def test_workload_failures_survive_demand_validation(verdict, checks, expected):
    result = review._workload_review_result(
        review._SourceWorkloadReview(verdict=verdict, failed_checks=checks),
        band="low",
        steps=1,
        minutes=1.5,
    )
    with pytest.raises(review.GenerationEvidenceError) as error:
        review._validate_difficulty_result(
            result, {"requires_shortcut_resistance": False}, item_id="q1"
        )
    assert error.value.details["failures"] == expected


def test_non_recall_cannot_supply_retrieval_credit_even_when_reviewer_passes():
    result = review._review_one_mark_recall(
        CompactReviewer({"verdict": "pass", "failed_checks": [], "work": "other"}),
        {"prompt": "Calculate the cost.", "choices": ["1", "2", "3", "4"]},
        "Economics",
        {"demand_band": "low"},
    )
    assert not result.approved
    assert not result.cognitive_operations_fit
    assert result.observed_cognitive_operations == []
    with pytest.raises(review.GenerationEvidenceError, match="non-recall"):
        review._validate_difficulty_result(
            result, {"minimum_reasoning_steps": 0}, item_id="q1"
        )


def test_reading_the_chart_alone_cannot_approve_an_index_calculation():
    from Backend.Core.reference_demand import build_item_demand_target, profile_for

    target = build_item_demand_target(
        {
            "kind": "line_graph",
            "command_word": "mcq",
            "marks": 1,
            "source_reference": "Figure 1",
            "prompt": "Using Figure 1, which of the following is the change in the index between Year 1 and Year 4, in index points?",
        },
        profile_for("pearson-edexcel/economics-a-2015", "1"),
    )
    verdict = review._workload_review_result(
        review._SourceWorkloadReview(verdict="pass", failed_checks=[]),
        band="low",
        steps=2,
        minutes=1.2,
    )
    verdict.observed_cognitive_operations = ["retrieve", "contextualise"]
    with pytest.raises(
        review.GenerationEvidenceError,
        match="missing required cognitive operations: transform",
    ):
        review._validate_difficulty_result(verdict, target.model_dump(), item_id="Q1")
    verdict.observed_cognitive_operations.append("transform")
    review._validate_difficulty_result(verdict, target.model_dump(), item_id="Q1")
