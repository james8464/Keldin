"""Exercise review admission and failure reporting without calling a provider."""

from collections.abc import Callable

import pytest

from Backend.Core import model_review as review
from Backend.Core.candidate_identity import difficulty_candidate_projection
from Backend.Core.generation_requests import GenerationRequest
from Backend.Core.subjects.economics_contracts import (
    OCR_ECONOMICS_ACTIVITY_EVALUATION_SCOPE,
    OCR_ECONOMICS_FIGURE_RELATIONSHIP_SCOPE,
    OCR_ECONOMICS_POLICY_EVALUATION_SCOPE,
    OCR_ECONOMICS_TABLE_RELATIONSHIP_SCOPE,
)
from Backend.Core.subjects.ocr_macro_essays import OCR_ECONOMICS_ESSAY_SCOPES
from tests.support.fixtures import RequestOnlyClient


class OfflineReviewer(RequestOnlyClient):
    compact_local_ollama = True

    def __init__(self, *responses: dict[str, object]) -> None:
        self.responses = iter(responses)
        self.requests: list[GenerationRequest] = []

    def generate_request(self, request: GenerationRequest) -> dict[str, object]:
        self.requests.append(request)
        return next(self.responses)


_CHOICE_REVIEWS = (review.review_printed_choice, review.review_ocr_value_judgement)


@pytest.mark.parametrize("reviewer", _CHOICE_REVIEWS)
@pytest.mark.parametrize("index", [-4, -1, 4, 5, False, True, "2", 1.0])
def test_invalid_credit_index_is_rejected_before_review(
    reviewer: Callable[..., review.ReviewResult], index: object
) -> None:
    with pytest.raises(ValueError, match="credited index"):
        reviewer(
            RequestOnlyClient(),
            stem="Which answer is correct?",
            choices=["First", "Second", "Third", "Fourth"],
            credited_index=index,
        )


@pytest.mark.parametrize("reviewer", _CHOICE_REVIEWS)
@pytest.mark.parametrize(("index", "letter"), [(0, "A"), (3, "D")])
def test_outermost_valid_choice_positions_keep_their_key(
    reviewer: Callable[..., review.ReviewResult], index: int, letter: str
) -> None:
    client = OfflineReviewer({"best_option": letter, "wording_issue": ""})
    result = reviewer(
        client,
        stem="Which answer is correct?",
        choices=["First", "Second", "Third", "Fourth"],
        credited_index=index,
    )
    assert result.approved
    assert not result.issues


@pytest.mark.parametrize("issue", ["", " \n\t", "Both answers are valid."])
def test_compact_editor_rejection_always_has_a_diagnostic(issue: str) -> None:
    client = OfflineReviewer({"verdict": "defect", "issue": issue})
    result = review._compact_editorial_review(client, "Review the item.")
    assert not result.approved
    assert result.issues == [
        issue.strip() or "The editor reported a defect without explaining it."
    ]


def test_ocr_incorrect_choice_with_whitespace_explanation_has_a_diagnostic() -> None:
    client = OfflineReviewer({"best_option": "C", "wording_issue": "  "})
    result = review.review_ocr_value_judgement(
        client,
        stem="Which option expresses a judgement?",
        choices=["First", "Second", "Third", "Fourth"],
        credited_index=0,
    )
    assert not result.approved
    assert result.issues


def test_rejected_workload_without_failed_checks_has_a_diagnostic() -> None:
    verdict = review._SourceWorkloadReview(verdict="reject", failed_checks=[])
    result = review._workload_review_result(verdict, band="low", steps=1, minutes=1.5)
    assert not result.approved
    assert result.issues


@pytest.mark.parametrize(
    ("scope", "prompt"),
    [
        (
            OCR_ECONOMICS_FIGURE_RELATIONSHIP_SCOPE,
            "Compare the two series in Figure 1. Use the figures.",
        ),
        (
            OCR_ECONOMICS_TABLE_RELATIONSHIP_SCOPE,
            "Using Table 1, explain the pattern. Identify an exception.",
        ),
        (
            OCR_ECONOMICS_ACTIVITY_EVALUATION_SCOPE,
            "Evaluate the two explanations for changes in output.",
        ),
        (
            OCR_ECONOMICS_POLICY_EVALUATION_SCOPE,
            "Using Extract 1, evaluate the policy.",
        ),
        (min(OCR_ECONOMICS_ESSAY_SCOPES), "Evaluate the effect on exports."),
    ],
)
@pytest.mark.parametrize("choice", ["A", "B"])
def test_binary_ocr_audit_covers_every_criterion_in_one_request(
    scope: str, prompt: str, choice: str
) -> None:
    candidate = difficulty_candidate_projection(
        route="shared",
        review_content={
            "part": {"prompt": prompt, "mark_scheme": ["PRIVATE"]},
            "parent_source": {"unrelated": "PRIVATE"},
        },
    )
    workload = review._VerifiedSourceWorkload(
        scope, *review._SOURCE_WORKLOADS[scope], ["PRIVATE"]
    )
    target = {
        "demand_band": workload.band,
        "required_cognitive_operations": [workload.operation],
        "requires_context": scope not in OCR_ECONOMICS_ESSAY_SCOPES,
        "minimum_reasoning_steps": 1,
        "maximum_reasoning_steps": 7,
        "expected_minutes_min": 0.75,
        "expected_minutes_max": 45,
        "maximum_scaffolding": "limited",
        "requires_shortcut_resistance": True,
        "reference_comparison_basis": "PRIVATE",
    }
    client = OfflineReviewer({"choice": choice})
    result = review._review_source_workload(client, "q1", candidate, workload, target)
    assert result.approved is (choice == "A")
    (request,) = client.requests
    assert request.operation == "difficulty"
    assert request.output_budget == 64
    assert request.schema["required"] == ["choice"]
    assert "PRIVATE" not in request.prompt
    assert prompt in request.prompt
    assert "all nine checks" in request.prompt
    assert "uncertain" in request.prompt
    assert "limited" in request.prompt
    assert "0.75" in request.prompt
    assert f"{workload.marks} marks" in request.prompt
    assert f"{workload.minutes:g} minutes" in request.prompt
    for check in (
        "tariff",
        "command_word",
        "context",
        "profile",
        "cognitive_operations",
        "reasoning_range",
        "timing",
        "scaffolding",
        "shortcut",
    ):
        assert f"{check} =" in request.prompt
