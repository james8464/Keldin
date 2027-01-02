from __future__ import annotations

import json
from copy import deepcopy
from typing import Any

import pytest

from Backend.Core import model_review
from Backend.Core.candidate_identity import difficulty_candidate_projection
from Backend.Core.model_review import (
    ReviewResult,
    independent_review,
    require_independent_review,
)
from Backend.Core.numeric_integrity import NUMERIC_INTEGRITY_VERSION
from tests.support.fixtures import RequestOnlyClient, required


class ReviewClient:
    def __init__(self, response: dict[str, object]) -> None:
        self.response = response
        self.prompt = ""

    def generate_json(self, prompt: str) -> dict[str, object]:
        self.prompt = prompt
        return self.response


@pytest.mark.parametrize("price_direction", ["fall", "rise", "unclear"])
@pytest.mark.parametrize("quantity_direction", ["rise", "fall", "unclear"])
def test_economics_diagram_checks_each_credited_axis_separately(
    price_direction, quantity_direction
):
    class Editor(RequestOnlyClient):
        def generate_request(self, request):
            if request.prompt.startswith(
                "According to this mark criterion, does quantity"
            ):
                assert "raising equilibrium quantity." in request.prompt
                assert "lowering equilibrium price" not in request.prompt
                return {"direction": quantity_direction}
            assert request.prompt.startswith(
                "According to this mark criterion, does price"
            )
            assert (
                "Show a rightward shift of supply, lowering equilibrium price"
                in request.prompt
            )
            assert "raising equilibrium quantity" not in request.prompt
            return {"direction": price_direction}

    result = model_review.review_economics_diagram(
        Editor(),
        axes=(("Quantity", "rise"), ("Price", "fall")),
        marking=[
            "Show a rightward shift of supply, lowering equilibrium price and raising equilibrium quantity."
        ],
    )
    assert result.approved is (
        price_direction == "fall" and quantity_direction == "rise"
    )


@pytest.mark.parametrize(
    "criterion",
    [
        "Show a rightward shift of demand, raising equilibrium price and quantity.",
        "Show a fall in price and quantity and raising output.",
    ],
)
def test_shared_or_ambiguous_diagram_effects_keep_the_entire_criterion(criterion):
    class Editor(RequestOnlyClient):
        def generate_request(self, request):
            assert criterion in request.prompt
            return {"direction": "unclear"}

    result = model_review.review_economics_diagram(
        Editor(), axes=(("Quantity", "rise"), ("Price", "rise")), marking=[criterion]
    )
    assert not result.approved and len(result.marking_issues) == 2


def test_scenario_review_sends_a_lossless_stem_override() -> None:
    original = {"stem": "A library stores books.", "parts": [{"marks": 4}]}
    revised = {**original, "stem": "An archive stores documents."}
    client = ReviewClient(ReviewResult(approved=True).model_dump())
    result = require_independent_review(
        client,
        item_id="question-1",
        subject="AQA A-level Computer Science",
        blueprint=original,
        candidate=revised,
        specification={"topic": "data structures"},
        candidate_stem_only=True,
    )
    packet = json.loads(client.prompt.rsplit("\n", 1)[1])

    assert result.approved
    assert packet == {
        "item_id": "question-1",
        "blueprint": original,
        "candidate_stem": revised["stem"],
        "specification": {"topic": "data structures"},
    }
    assert {**packet["blueprint"], "stem": packet["candidate_stem"]} == revised
    assert "All other fields are exactly as given in the blueprint" in client.prompt


def test_scenario_review_refuses_changes_to_immutable_fields() -> None:
    client = ReviewClient(ReviewResult(approved=True).model_dump())
    with pytest.raises(ValueError, match="changed fields other than the stem"):
        require_independent_review(
            client,
            item_id="question-1",
            subject="AQA A-level Computer Science",
            blueprint={"stem": "A library.", "parts": [{"marks": 4}]},
            candidate={"stem": "An archive.", "parts": [{"marks": 3}]},
            specification={},
            candidate_stem_only=True,
        )
    assert client.prompt == ""


def test_unchanged_candidate_still_requires_a_positive_review() -> None:
    original = {"stem": "", "parts": [{"prompt": "Define decomposition."}]}
    client = ReviewClient(
        ReviewResult(
            approved=False, marking_issues=["Credit is ambiguous"]
        ).model_dump()
    )
    from Backend.Core.generation_diagnostics import GenerationEvidenceError

    with pytest.raises(GenerationEvidenceError, match="Credit is ambiguous") as failure:
        require_independent_review(
            client,
            item_id="question-2",
            subject="AQA A-level Computer Science",
            blueprint=original,
            candidate=original,
            specification={},
            candidate_stem_only=True,
        )
    assert failure.value.details["item_id"] == "question-2"
    assert failure.value.details["issues_by_category"]["marking_issues"] == [
        "Credit is ambiguous"
    ]
    assert (
        json.loads(client.prompt.rsplit("\n", 1)[1])["candidate_is_blueprint"] is True
    )


@pytest.mark.parametrize(
    ("first_issue", "second_approves", "expected_calls"),
    [("", True, 2), ("Specific source conflict", True, 1), ("", False, 2)],
)
def test_compact_editor_retries_only_a_bare_negative_verdict(
    first_issue,
    second_approves,
    expected_calls,
):
    class Editor:
        compact_local_ollama = True

        def __init__(self):
            self.prompts = []

        def generate_json(self, prompt):
            self.prompts.append(prompt)
            if len(self.prompts) == 1:
                return ReviewResult(
                    approved=False, source_issues=[first_issue] if first_issue else []
                ).model_dump()
            return ReviewResult(approved=second_approves).model_dump()

    client = Editor()
    item = {"stem": "Explain the effect of limited storage.", "parts": []}
    options: dict[str, Any] = {
        "item_id": "question-3",
        "subject": "AQA A-level Computer Science",
        "blueprint": item,
        "candidate": item,
        "specification": {},
    }
    if expected_calls == 2 and second_approves:
        assert require_independent_review(client, **options).approved
    else:
        with pytest.raises(ValueError, match=first_issue or "not approved"):
            require_independent_review(client, **options)
    assert len(client.prompts) == expected_calls
    if expected_calls == 2:
        assert "previous response was incomplete" in client.prompts[1]
        assert (
            client.prompts[0].rsplit("\n", 1)[1] == client.prompts[1].rsplit("\n", 1)[1]
        )


@pytest.mark.parametrize(
    ("findings", "second_approval", "calls", "passes"),
    [
        (["The value should be null"], True, 2, True),
        (["No marking issues detected."], True, 2, True),
        (["No marking issues detected."], False, 2, False),
        (["The value is 0 || Marker appears inconsistent."], False, 2, False),
        (["A missing link is marked none || The figure conflicts."], True, 1, False),
        (
            [
                "An invented finding",
                "A missing link is marked none || The figure conflicts.",
            ],
            True,
            1,
            False,
        ),
    ],
)
def test_focused_compact_editor_retries_only_if_no_finding_has_a_verified_quote(
    findings,
    second_approval,
    calls,
    passes,
):
    class Editor:
        compact_local_ollama = True

        def __init__(self):
            self.prompts = []

        def generate_json(self, prompt):
            self.prompts.append(prompt)
            if len(self.prompts) == 1:
                return ReviewResult(
                    approved=False, ambiguity_issues=findings
                ).model_dump()
            return {"approved": second_approval, "findings": []}

    editor = Editor()
    item = {
        "stem": "A missing link is marked none.",
        "parts": [{"prompt": "Identify a leaf.", "answer_format": "written response"}],
    }
    kwargs: dict[str, Any] = dict(
        item_id="3-1",
        subject="AQA A-level Computer Science",
        blueprint=item,
        candidate=item,
        specification={},
        candidate_stem_only=True,
        focused_part=True,
    )
    if passes:
        assert require_independent_review(editor, **kwargs).approved
    else:
        with pytest.raises(ValueError, match="failed second-pass assessment review"):
            require_independent_review(editor, **kwargs)
    assert len(editor.prompts) == calls
    assert "exact quote || specific defect" in editor.prompts[0]
    if calls == 2:
        assert '{"approved":true,"findings":[]}' in editor.prompts[1]
        assert (
            editor.prompts[0].rsplit("\n", 1)[1] == editor.prompts[1].rsplit("\n", 1)[1]
        )


@pytest.mark.parametrize(
    ("retry", "message"),
    [
        ({"approved": True}, "invalid review response"),
        ({"approved": True, "findings": ["No issues"]}, "invalid review response"),
        ({"approved": False, "findings": []}, "not approved"),
        (
            {
                "approved": True,
                "findings": [
                    {"category": "source", "quote": "absent claim", "defect": "wrong"}
                ],
            },
            "lack a verified source quotation",
        ),
        (
            {
                "approved": True,
                "findings": [
                    {"category": "source", "quote": "missing link", "defect": "wrong"}
                ],
            },
            "missing link.*wrong",
        ),
    ],
)
def test_focused_retry_never_accepts_malformed_or_conflicting_verdicts(retry, message):
    class Editor(RequestOnlyClient):
        compact_local_ollama = True
        calls = 0

        def generate_request(self, request):
            self.calls += 1
            if self.calls == 1:
                return ReviewResult(
                    approved=False, marking_issues=["No marking issues detected."]
                ).model_dump()
            assert request.schema["required"] == ["approved", "findings"]
            assert request.schema["properties"]["findings"]["maxItems"] == 1
            return retry

    editor = Editor()
    item = {
        "stem": "A missing link is marked none.",
        "parts": [{"prompt": "Identify a leaf.", "answer_format": "written response"}],
    }
    with pytest.raises(ValueError, match=message):
        require_independent_review(
            editor,
            item_id="3-1",
            subject="AQA A-level Computer Science",
            blueprint=item,
            candidate=item,
            specification={},
            candidate_stem_only=True,
            focused_part=True,
        )
    assert editor.calls == 2


@pytest.mark.parametrize("field", list(ReviewResult.model_fields))
@pytest.mark.parametrize("mutation", ["missing", "null", "wrong_type"])
def test_live_content_review_requires_every_explicit_strict_check(field, mutation):
    response = ReviewResult(approved=True).model_dump()
    if mutation == "missing":
        del response[field]
    else:
        response[field] = (
            None if mutation == "null" else ("true" if field == "approved" else "clear")
        )
    with pytest.raises(ValueError, match="invalid review response"):
        independent_review(
            ReviewClient(response),
            item_id="q",
            subject="Economics",
            blueprint={},
            candidate={},
            specification={},
        )


@pytest.mark.parametrize("bad", [1, [], {}, [None], [1]])
def test_live_content_review_rejects_invalid_issue_members(bad):
    response = ReviewResult(approved=True).model_dump()
    response["source_issues"] = bad
    if bad == []:
        response["approved"] = 1
    with pytest.raises(ValueError, match="invalid review response"):
        independent_review(
            ReviewClient(response),
            item_id="q",
            subject="Economics",
            blueprint={},
            candidate={},
            specification={},
        )


def test_live_content_review_rejects_extra_raw_fields() -> None:
    response = ReviewResult(approved=True).model_dump()
    response["confidence"] = 0.9
    with pytest.raises(ValueError, match="invalid review response"):
        independent_review(
            ReviewClient(response),
            item_id="q",
            subject="Economics",
            blueprint={},
            candidate={},
            specification={},
        )


@pytest.mark.parametrize(
    "missing",
    [
        "observed_cognitive_operations",
        "cognitive_operations_fit",
        "reasoning_range_fit",
        "shortcut_resistant",
        "timing_fit",
        "scaffolding_fit",
        "estimated_minutes",
    ],
)
def test_live_difficulty_response_must_explicitly_include_every_check(missing) -> None:
    response = model_review.DifficultyReviewResult(
        approved=True,
        estimated_demand="low",
        reasoning_steps=1,
        tariff_fit=True,
        command_word_fit=True,
        context_fit=True,
        profile_fit=True,
        observed_cognitive_operations=["retrieve"],
        estimated_minutes=1.5,
    ).model_dump(
        mode="json",
        exclude={"public_task_operation_evidence", "candidate_content_identity"},
    )
    del response[missing]
    with pytest.raises(ValueError, match="invalid difficulty review response"):
        model_review.difficulty_review(
            ReviewClient(response),
            item_id="q1",
            subject="Accounting",
            target={},
            candidate={},
            specification={},
        )


def test_live_difficulty_response_rejects_extra_raw_fields() -> None:
    response = model_review.DifficultyReviewResult(
        approved=True,
        estimated_demand="low",
        reasoning_steps=1,
        tariff_fit=True,
        command_word_fit=True,
        context_fit=True,
        profile_fit=True,
        observed_cognitive_operations=["retrieve"],
        estimated_minutes=1.5,
    ).model_dump(
        mode="json",
        exclude={"public_task_operation_evidence", "candidate_content_identity"},
    )
    response["confidence"] = 0.9
    with pytest.raises(ValueError, match="invalid difficulty review response"):
        model_review.difficulty_review(
            ReviewClient(response),
            item_id="q1",
            subject="Economics",
            target={},
            candidate={},
            specification={},
        )


@pytest.mark.parametrize(
    "provider_value",
    [None, {"schema_version": 1, "projection_version": "difficulty-candidate-v1"}],
)
def test_live_difficulty_response_rejects_host_candidate_identity(
    provider_value,
) -> None:
    response = _difficulty_raw_with_operations(["retrieve"])
    response["candidate_content_identity"] = provider_value

    with pytest.raises(ValueError, match="invalid difficulty review response"):
        model_review.difficulty_review(
            ReviewClient(response),
            item_id="q1",
            subject="Economics",
            target={},
            candidate={"prompt": "Identify one reason."},
            specification={},
        )


def test_independent_review_returns_structured_repair_diagnostics() -> None:
    client = ReviewClient(
        {
            "approved": False,
            "factual_issues": ["The exchange-rate direction is reversed."],
            "marking_issues": [],
            "source_issues": [],
            "difficulty_issues": [],
            "ambiguity_issues": [],
        }
    )
    result = independent_review(
        client,
        item_id="q1",
        subject="Economics",
        blueprint={"marks": 4},
        candidate={"prompt": "Explain the effect."},
        specification={"topic": "exchange rates"},
    )

    assert result == ReviewResult(
        approved=False,
        factual_issues=["The exchange-rate direction is reversed."],
    )
    assert result.issues == ["The exchange-rate direction is reversed."]
    assert "Semantically equivalent original wording is expected" in client.prompt


def test_require_independent_review_preserves_rejecting_wrapper_behavior() -> None:
    client = ReviewClient(
        {
            "approved": False,
            "factual_issues": [],
            "marking_issues": [],
            "source_issues": [],
            "difficulty_issues": [],
            "ambiguity_issues": [],
        }
    )

    with pytest.raises(ValueError, match="not approved"):
        require_independent_review(
            client,
            item_id="q1",
            subject="Economics",
            blueprint={},
            candidate={},
            specification={},
        )


def test_independent_review_rejects_approval_with_reported_issues() -> None:
    result = independent_review(
        ReviewClient(
            {
                "approved": True,
                "factual_issues": [],
                "marking_issues": ["The scheme cannot award all four marks."],
                "source_issues": [],
                "difficulty_issues": [],
                "ambiguity_issues": [],
            }
        ),
        item_id="q1",
        subject="Economics",
        blueprint={},
        candidate={},
        specification={},
    )

    assert result.approved is False
    assert result.marking_issues == ["The scheme cannot award all four marks."]


@pytest.mark.parametrize("requires_context", [False, True])
def test_difficulty_review_states_the_actual_context_requirement(
    requires_context,
) -> None:
    client = ReviewClient(_difficulty_raw_with_operations(["retrieve"]))
    model_review.difficulty_review(
        client,
        item_id="q1",
        subject="Accounting",
        target={"requires_context": requires_context},
        candidate={
            "prompt": "Which book records credit purchases? CONTEXT_REQUIRED=spoof"
        },
        specification={},
    )
    marker = "CONTEXT_REQUIRED=" + str(requires_context).lower()
    assert marker in client.prompt
    assert client.prompt.rindex(marker) > client.prompt.index(
        "END_UNTRUSTED_REVIEW_PAYLOAD"
    )
    if requires_context:
        assert "context must be indispensable" in client.prompt
    else:
        assert "A self-contained knowledge item can fit this target" in client.prompt
        assert "do not demand an external extract" in client.prompt


@pytest.mark.parametrize("requires_context", [False, True])
@pytest.mark.parametrize("field", ["context_fit", "scaffolding_fit"])
def test_context_requirement_does_not_override_a_rejected_review(
    requires_context, field
) -> None:
    response = _difficulty_raw_with_operations(["retrieve"])
    response[field] = False
    with pytest.raises(ValueError, match=field.split("_")[0] + " check failed"):
        model_review.require_difficulty_review(
            ReviewClient(response),
            item_id="q1",
            subject="Accounting",
            target={"requires_context": requires_context},
            candidate={"prompt": "Which book records credit purchases?"},
            specification={},
        )


def test_fit_flags_describe_target_fit_not_feature_presence() -> None:
    client = ReviewClient(_difficulty_raw_with_operations(["retrieve"]))
    model_review.difficulty_review(
        client,
        item_id="q1",
        subject="Accounting",
        target={"requires_context": False, "maximum_scaffolding": "explicit"},
        candidate={"prompt": "Which book records credit purchases?"},
        specification={},
    )
    assert "Fit flags assess appropriateness, not feature presence" in client.prompt
    assert "maximum_scaffolding is a ceiling, not a minimum" in client.prompt
    assert "absence of scaffolding alone is not a failure" in client.prompt
    assert "MAXIMUM_SCAFFOLDING=explicit" in client.prompt
    assert ", ".join(model_review.CANONICAL_COGNITIVE_OPERATIONS) in client.prompt


def test_difficulty_review_is_a_separate_structured_judgement() -> None:
    client = ReviewClient(
        {
            "approved": False,
            "estimated_demand": "low",
            "reasoning_steps": 1,
            "tariff_fit": False,
            "command_word_fit": False,
            "context_fit": True,
            "profile_fit": False,
            "observed_cognitive_operations": ["retrieve"],
            "cognitive_operations_fit": False,
            "reasoning_range_fit": False,
            "shortcut_resistant": False,
            "timing_fit": False,
            "scaffolding_fit": False,
            "estimated_minutes": 2.0,
            "issues": ["The response requires recall only, not evaluation."],
        }
    )

    result = model_review.difficulty_review(
        client,
        item_id="q8",
        subject="Economics",
        target={
            "demand_band": "high",
            "minimum_reasoning_steps": 4,
            "requires_judgement": True,
        },
        candidate={"prompt": "State one effect.", "marks": 15},
        specification={"topic": "market failure"},
    )

    assert result == model_review.DifficultyReviewResult(
        approved=False,
        estimated_demand="low",
        reasoning_steps=1,
        tariff_fit=False,
        command_word_fit=False,
        context_fit=True,
        profile_fit=False,
        observed_cognitive_operations=["retrieve"],
        cognitive_operations_fit=False,
        reasoning_range_fit=False,
        shortcut_resistant=False,
        timing_fit=False,
        scaffolding_fit=False,
        estimated_minutes=2.0,
        issues=["The response requires recall only, not evaluation."],
    )
    assert "difficulty calibration specialist" in client.prompt
    assert "factual correctness is reviewed separately" in client.prompt


def test_require_difficulty_review_rejects_under_demanded_item() -> None:
    client = ReviewClient(
        {
            "approved": True,
            "estimated_demand": "standard",
            "reasoning_steps": 2,
            "tariff_fit": True,
            "command_word_fit": True,
            "context_fit": True,
            "profile_fit": True,
            "observed_cognitive_operations": ["explain", "analyse"],
            "cognitive_operations_fit": True,
            "reasoning_range_fit": True,
            "shortcut_resistant": True,
            "timing_fit": True,
            "scaffolding_fit": True,
            "estimated_minutes": 4.0,
            "issues": [],
        }
    )

    with pytest.raises(ValueError, match="minimum 4"):
        model_review.require_difficulty_review(
            client,
            item_id="q8",
            subject="Economics",
            target={
                "demand_band": "high",
                "minimum_reasoning_steps": 4,
                "requires_judgement": True,
            },
            candidate={"prompt": "Evaluate the decision.", "marks": 15},
            specification={"topic": "market failure"},
        )


def test_require_difficulty_review_rejects_over_demanded_item() -> None:
    client = ReviewClient(
        {
            "approved": True,
            "estimated_demand": "standard",
            "reasoning_steps": 7,
            "tariff_fit": True,
            "command_word_fit": True,
            "context_fit": True,
            "profile_fit": True,
            "observed_cognitive_operations": ["explain", "analyse"],
            "cognitive_operations_fit": True,
            "reasoning_range_fit": False,
            "shortcut_resistant": True,
            "timing_fit": True,
            "scaffolding_fit": True,
            "estimated_minutes": 8.0,
            "issues": [],
        }
    )

    with pytest.raises(ValueError, match="maximum 4"):
        model_review.require_difficulty_review(
            client,
            item_id="q4",
            subject="Computer Science",
            target={
                "demand_band": "standard",
                "minimum_reasoning_steps": 2,
                "maximum_reasoning_steps": 4,
                "required_cognitive_operations": ["explain", "analyse"],
                "requires_shortcut_resistance": True,
                "expected_minutes_min": 4.0,
                "expected_minutes_max": 7.0,
            },
            candidate={"prompt": "Explain the process.", "marks": 4},
            specification={"topic": "networks"},
            canonical_solution={
                "answer": "A complete answer",
                "integrity_version": NUMERIC_INTEGRITY_VERSION,
                "steps": ["one", "two", "three", "four", "five", "six", "seven"],
            },
        )


def test_difficulty_review_receives_independent_solution_and_operation_contract() -> (
    None
):
    client = ReviewClient(
        {
            "approved": True,
            "estimated_demand": "high",
            "reasoning_steps": 4,
            "tariff_fit": True,
            "command_word_fit": True,
            "context_fit": True,
            "profile_fit": True,
            "observed_cognitive_operations": [
                "contextualise",
                "analyse",
                "integrate",
                "judge",
            ],
            "cognitive_operations_fit": True,
            "reasoning_range_fit": True,
            "shortcut_resistant": True,
            "timing_fit": True,
            "scaffolding_fit": True,
            "estimated_minutes": 18.0,
            "issues": [],
        }
    )

    result = model_review.require_difficulty_review(
        client,
        item_id="q8",
        subject="Economics",
        target={
            "demand_band": "high",
            "minimum_reasoning_steps": 4,
            "maximum_reasoning_steps": 7,
            "required_cognitive_operations": [
                "contextualise",
                "analyse",
                "integrate",
                "judge",
            ],
            "requires_shortcut_resistance": True,
            "expected_minutes_min": 14.0,
            "expected_minutes_max": 22.0,
            "reference_profile_fingerprint": "a" * 64,
        },
        candidate={"prompt": "Evaluate the decision.", "marks": 15},
        specification={"topic": "market failure"},
        canonical_solution={
            "answer": "Judgement",
            "steps": ["a", "b", "c", "d"],
            "integrity_version": NUMERIC_INTEGRITY_VERSION,
        },
    )

    assert result.schema_version == 4
    assert result.target_profile_fingerprint == "a" * 64
    assert result.independent_solution_steps == 4
    assert "canonical_solution" in client.prompt
    assert "shortcut" in client.prompt.casefold()


def test_compact_aqa_demand_keeps_all_calibration_requirements(monkeypatch) -> None:
    class Client(RequestOnlyClient):
        compact_local_ollama = True

    class Captured(Exception):
        pass

    target: dict[str, Any] = {
        "minimum_reasoning_steps": 2,
        "maximum_reasoning_steps": 4,
        "expected_minutes_min": 4.5,
        "expected_minutes_max": 7.5,
        "required_cognitive_operations": ["describe"],
        "requires_context": False,
        "reference_profile_fingerprint": "a" * 64,
        "objective_policy_fingerprint": "b" * 64,
    }

    def capture(client, request):
        assert request.operation == "difficulty"
        prompt = request.prompt
        assert "shortest valid solution's distinct conceptual operations" in prompt
        payload = json.loads(prompt.rsplit("\n", 1)[1])
        assert payload["target"] == {
            key: value
            for key, value in target.items()
            if not key.endswith("fingerprint")
        }
        assert payload["candidate"]["stem"] == "A circular queue uses a count."
        assert payload["canonical_solution"] == {"steps": ["Test count for zero."]}
        assert not payload["public_task_facts"]["candidate_authors_declarative_sql"]
        raise Captured

    monkeypatch.setattr(model_review, "request_json", capture)
    with pytest.raises(Captured):
        model_review.difficulty_review(
            Client(),
            item_id="1-1",
            subject="AQA A-level Computer Science",
            target=target,
            candidate=difficulty_candidate_projection(
                route="aqa-computer-science",
                review_content={
                    "stem": "A circular queue uses a count.",
                    "part": {"prompt": "Describe dequeue.", "marks": 4},
                },
            ),
            specification={"topic": "Data structures"},
            canonical_solution={"steps": ["Test count for zero."], "alternatives": []},
        )


def test_difficulty_review_makes_low_demand_operation_tokens_unambiguous() -> None:
    class VocabularySensitiveClient:
        def generate_json(self, prompt: str) -> dict[str, object]:
            explicit_contract = (
                "copy every required cognitive-operation token verbatim" in prompt
                and "retrieval and contextualisation still count" in prompt
            )
            return {
                "approved": explicit_contract,
                "estimated_demand": "low",
                "reasoning_steps": 1,
                "tariff_fit": True,
                "command_word_fit": True,
                "context_fit": True,
                "profile_fit": True,
                "observed_cognitive_operations": (
                    ["retrieve", "contextualise"] if explicit_contract else []
                ),
                "cognitive_operations_fit": explicit_contract,
                "reasoning_range_fit": True,
                "shortcut_resistant": True,
                "timing_fit": True,
                "scaffolding_fit": True,
                "estimated_minutes": 1.0,
                "issues": [],
            }

    result = model_review.require_difficulty_review(
        VocabularySensitiveClient(),
        item_id="q1",
        subject="Accounting",
        target={
            "demand_band": "low",
            "minimum_reasoning_steps": 1,
            "maximum_reasoning_steps": 2,
            "required_cognitive_operations": ["retrieve", "contextualise"],
            "expected_minutes_min": 0.5,
            "expected_minutes_max": 1.5,
        },
        candidate={"prompt": "Which treatment is correct?", "marks": 1},
        specification={"topic": "financial accounting"},
        canonical_solution={
            "answer": "B",
            "steps": ["identify the treatment"],
            "integrity_version": NUMERIC_INTEGRITY_VERSION,
        },
    )

    assert result.approved is True
    assert result.observed_cognitive_operations == ["retrieve", "contextualise"]


def test_difficulty_review_makes_single_item_timing_units_unambiguous() -> None:
    class TimingSensitiveClient:
        def generate_json(self, prompt: str) -> dict[str, object]:
            minutes_are_explicit = (
                "estimated_minutes is minutes for this one item" in prompt
                and "9.0 means nine minutes" in prompt
                and "never seconds" in prompt
            )
            return {
                "approved": True,
                "estimated_demand": "standard",
                "reasoning_steps": 3,
                "tariff_fit": True,
                "command_word_fit": True,
                "context_fit": True,
                "profile_fit": True,
                "observed_cognitive_operations": ["apply", "transform"],
                "cognitive_operations_fit": True,
                "reasoning_range_fit": True,
                "shortcut_resistant": True,
                "timing_fit": True,
                "scaffolding_fit": True,
                "estimated_minutes": 9.0 if minutes_are_explicit else 90.0,
                "issues": [],
            }

    result = model_review.require_difficulty_review(
        TimingSensitiveClient(),
        item_id="q11",
        subject="Accounting",
        target={
            "demand_band": "standard",
            "minimum_reasoning_steps": 2,
            "maximum_reasoning_steps": 5,
            "required_cognitive_operations": ["apply", "transform"],
            "requires_shortcut_resistance": True,
            "expected_minutes_min": 6.75,
            "expected_minutes_max": 11.25,
        },
        candidate={"prompt": "Prepare the account.", "marks": 9},
        specification={"topic": "financial accounting"},
        canonical_solution={
            "answer": "Account",
            "steps": ["a", "b", "c"],
            "integrity_version": NUMERIC_INTEGRITY_VERSION,
        },
    )

    assert result.estimated_minutes == 9.0


def test_difficulty_review_surfaces_exact_target_checklist_before_payload() -> None:
    class ChecklistSensitiveClient:
        def generate_json(self, prompt: str) -> dict[str, object]:
            checklist_is_prominent = (
                'REQUIRED_COGNITIVE_OPERATIONS=["explain", "contextualise", "analyse"]'
                in prompt
                and "EXPECTED_MINUTES_RANGE=6.75..11.25" in prompt
            )
            return {
                "approved": checklist_is_prominent,
                "estimated_demand": "standard",
                "reasoning_steps": 3,
                "tariff_fit": True,
                "command_word_fit": True,
                "context_fit": True,
                "profile_fit": True,
                "observed_cognitive_operations": (
                    ["explain", "contextualise", "analyse"]
                    if checklist_is_prominent
                    else ["contextualise", "analyse"]
                ),
                "cognitive_operations_fit": checklist_is_prominent,
                "reasoning_range_fit": True,
                "shortcut_resistant": True,
                "timing_fit": True,
                "scaffolding_fit": True,
                "estimated_minutes": 9.0,
                "issues": [],
            }

    result = model_review.require_difficulty_review(
        ChecklistSensitiveClient(),
        item_id="q11",
        subject="Accounting",
        target={
            "demand_band": "standard",
            "minimum_reasoning_steps": 2,
            "maximum_reasoning_steps": 4,
            "required_cognitive_operations": [
                "explain",
                "contextualise",
                "analyse",
            ],
            "requires_shortcut_resistance": True,
            "expected_minutes_min": 6.75,
            "expected_minutes_max": 11.25,
        },
        candidate={"prompt": "Explain the accounting effect.", "marks": 6},
        specification={"topic": "financial accounting"},
        canonical_solution={
            "answer": "Explanation",
            "steps": ["a", "b", "c"],
            "integrity_version": NUMERIC_INTEGRITY_VERSION,
        },
    )

    assert result.approved is True


def test_difficulty_prompt_distinguishes_authored_sql_from_supplied_sql_analysis() -> (
    None
):
    response = model_review.DifficultyReviewResult(
        approved=True,
        estimated_demand="standard",
        reasoning_steps=2,
        tariff_fit=True,
        command_word_fit=True,
        context_fit=True,
        profile_fit=True,
        observed_cognitive_operations=["program"],
        estimated_minutes=3.0,
    ).model_dump(
        mode="json",
        exclude={"public_task_operation_evidence", "candidate_content_identity"},
    )
    client = ReviewClient(response)
    model_review.difficulty_review(
        client,
        item_id="sql",
        subject="Computer Science",
        target={"required_cognitive_operations": ["program"]},
        candidate={"prompt": "Write the SELECT statement."},
        specification={},
    )
    assert "candidate-authored declarative SQL SELECT or INSERT" in client.prompt
    assert "analysis of SQL already supplied" in client.prompt


@pytest.mark.parametrize(
    ("prompt", "task_operation", "observed_operation"),
    [
        (
            "Identify the result produced by the supplied SELECT query.",
            "analyse",
            "analyse",
        ),
        (
            "Identify the rows affected by the supplied UPDATE statement.",
            "analyse",
            "analyse",
        ),
        (
            "Identify the row removed by the supplied DELETE statement.",
            "analyse",
            "analyse",
        ),
        (
            "Write a Python function that returns the larger argument.",
            "program",
            "program",
        ),
    ],
)
def test_difficulty_prompt_limits_declarative_sql_fact_to_authored_select_or_insert(
    prompt, task_operation, observed_operation
) -> None:
    response = model_review.DifficultyReviewResult(
        approved=True,
        estimated_demand="low",
        reasoning_steps=1,
        tariff_fit=True,
        command_word_fit=True,
        context_fit=True,
        profile_fit=True,
        observed_cognitive_operations=[observed_operation],
        estimated_minutes=1.5,
    ).model_dump(
        mode="json",
        exclude={"public_task_operation_evidence", "candidate_content_identity"},
    )
    client = ReviewClient(response)

    model_review.difficulty_review(
        client,
        item_id="sql-analysis",
        subject="Computer Science",
        target={"required_cognitive_operations": [observed_operation]},
        candidate={
            "part": {
                "prompt": prompt,
                "task_operation": task_operation,
            }
        },
        specification={},
    )

    assert "LITERAL_CANDIDATE_TASK_FACTS=" in client.prompt
    assert '"candidate_authors_declarative_sql": false' in client.prompt
    assert '"declarative_sql_statement_kind": null' in client.prompt
    assert client.prompt.index("END_UNTRUSTED_REVIEW_PAYLOAD") < client.prompt.rindex(
        "LITERAL_CANDIDATE_TASK_FACTS="
    )
    assert client.prompt.rindex(
        "FINAL_SEMANTIC_RESPONSE_CHECK="
    ) < client.prompt.rindex("Return JSON only:")


def test_sql_literal_fact_does_not_mirror_a_program_target_for_supplied_analysis() -> (
    None
):
    target: dict[str, Any] = {
        "demand_band": "low",
        "minimum_reasoning_steps": 1,
        "maximum_reasoning_steps": 2,
        "required_cognitive_operations": ["program"],
    }
    response = model_review.DifficultyReviewResult(
        approved=True,
        estimated_demand="low",
        reasoning_steps=1,
        tariff_fit=True,
        command_word_fit=True,
        context_fit=True,
        profile_fit=True,
        observed_cognitive_operations=["analyse"],
        estimated_minutes=1.5,
    ).model_dump(
        mode="json",
        exclude={"public_task_operation_evidence", "candidate_content_identity"},
    )
    client = ReviewClient(response)

    with pytest.raises(
        ValueError, match="missing required cognitive operations: program"
    ):
        model_review.require_difficulty_review(
            client,
            item_id="supplied-select",
            subject="Computer Science",
            target=target,
            candidate={
                "part": {
                    "prompt": "Identify the result produced by this supplied SELECT query.",
                    "task_operation": "analyse",
                }
            },
            specification={},
        )

    assert '"candidate_authors_declarative_sql": false' in client.prompt


def _sql_difficulty_target() -> dict[str, object]:
    return {
        "demand_band": "standard",
        "minimum_reasoning_steps": 2,
        "maximum_reasoning_steps": 6,
        "required_cognitive_operations": ["program"],
        "expected_minutes_min": 6.0,
        "expected_minutes_max": 12.0,
        "reference_profile_fingerprint": "a" * 64,
        "objective_policy_fingerprint": "b" * 64,
    }


def _authored_select_candidate() -> dict[str, object]:
    return {
        "part": {
            "prompt": "Write one SELECT statement that counts bookings by activity.",
            "task_operation": "program",
        }
    }


def _difficulty_raw_with_operations(operations: list[str]) -> dict[str, object]:
    return {
        "approved": True,
        "estimated_demand": "standard",
        "reasoning_steps": 5,
        "tariff_fit": True,
        "command_word_fit": True,
        "context_fit": True,
        "profile_fit": True,
        "observed_cognitive_operations": operations,
        "cognitive_operations_fit": True,
        "reasoning_range_fit": True,
        "shortcut_resistant": True,
        "timing_fit": True,
        "scaffolding_fit": True,
        "estimated_minutes": 9.0,
        "issues": [],
    }


def test_demand_review_keeps_explanation_separate_from_blocking_findings():
    target: dict[str, Any] = {
        "demand_band": "low",
        "requires_shortcut_resistance": False,
        "reference_profile_fingerprint": "a" * 64,
        "objective_policy_fingerprint": "b" * 64,
    }
    candidate = {"prompt": "Select the correct opening balance."}
    raw = {
        **_difficulty_raw_with_operations(["retrieve"]),
        "estimated_demand": "low",
        "shortcut_resistant": False,
        "rationale": "Recognising the balance is appropriate for one mark.",
    }
    arguments: dict[str, Any] = dict(
        item_id="q1",
        subject="Accounting",
        target=target,
        candidate=candidate,
        specification={},
    )
    review = model_review.require_difficulty_review(ReviewClient(raw), **arguments)
    assert review.approved and review.issues == []
    assert review.rationale == raw["rationale"]
    receipt = review.model_dump(mode="json")
    # An unconstrained provider may send a paragraph instead of one sentence.
    # Limit only the stored commentary; keep every substantive finding and veto.
    long_note = "The item matches its target. " * 40
    verbose = {**raw, "rationale": long_note}
    bounded = model_review.require_difficulty_review(ReviewClient(verbose), **arguments)
    assert bounded.approved and bounded.rationale == long_note[:511] + "…"
    assert verbose["rationale"] == long_note
    with pytest.raises(ValueError, match="last option duplicates the first"):
        model_review.require_difficulty_review(
            ReviewClient({**verbose, "issues": ["last option duplicates the first"]}),
            **arguments,
        )
    with pytest.raises(ValueError, match="invalid difficulty evidence"):
        model_review.validate_saved_difficulty_evidence(
            {**receipt, "rationale": long_note},
            target,
            item_id="q1",
            candidate=candidate,
        )
    with pytest.raises(ValueError, match="invalid difficulty review response"):
        model_review.require_difficulty_review(
            ReviewClient({**raw, "rationale": ["not text"]}), **arguments
        )
    # Older receipts did not store a rationale. Both formats must still be checked.
    for saved in (receipt, {k: v for k, v in receipt.items() if k != "rationale"}):
        model_review.validate_saved_difficulty_evidence(
            saved, target, item_id="q1", candidate=candidate
        )
    for changes, message in (
        ({"approved": False}, "did not approve"),
        ({"issues": ["Two options have the same value."]}, "same value"),
        ({"context_fit": False}, "context check failed"),
        ({"estimated_demand": "high"}, "judged high"),
    ):
        with pytest.raises(ValueError, match=message):
            model_review.require_difficulty_review(
                ReviewClient({**raw, **changes}), **arguments
            )
    with pytest.raises(ValueError, match="shortcut can bypass"):
        model_review.require_difficulty_review(
            ReviewClient(raw),
            **{**arguments, "target": {**target, "requires_shortcut_resistance": True}},
        )


def test_public_task_evidence_covers_authored_sql_without_mutating_model_observations() -> (
    None
):
    captured_model_operations = [
        "retrieve",
        "contextualise",
        "apply",
        "transform",
        "integrate",
        "explain",
        "analyse",
        "describe",
        "judge",
    ]

    result = model_review.require_difficulty_review(
        ReviewClient(_difficulty_raw_with_operations(captured_model_operations)),
        item_id="question-6-2",
        subject="Computer Science",
        target=_sql_difficulty_target(),
        candidate=_authored_select_candidate(),
        specification={},
        canonical_solution={
            "answer": "SELECT Activity, COUNT(*) ...",
            "steps": ["construct the statement"],
            "integrity_version": NUMERIC_INTEGRITY_VERSION,
        },
    )

    assert result.schema_version == 4
    assert result.observed_cognitive_operations == captured_model_operations
    assert required(result.public_task_operation_evidence).model_dump(mode="json") == {
        "schema_version": 1,
        "source": "deterministic-public-task-v1",
        "candidate_task_sha256": required(
            result.public_task_operation_evidence
        ).candidate_task_sha256,
        "candidate_authors_declarative_sql": True,
        "declarative_sql_statement_kind": "SELECT",
        "verified_operations": ["program"],
    }


@pytest.mark.parametrize(
    "operations",
    [
        ["analyse", "analyse"],
        ["analyse", "sql_statement_construction"],
        ["Analyse"],
    ],
)
def test_raw_model_operations_reject_duplicates_unknowns_and_normalisation(
    operations,
) -> None:
    with pytest.raises(ValueError, match="invalid difficulty review response"):
        model_review.difficulty_review(
            ReviewClient(_difficulty_raw_with_operations(operations)),
            item_id="invalid-operations",
            subject="Computer Science",
            target={},
            candidate={},
            specification={},
        )


@pytest.mark.parametrize(
    "provider_value",
    [
        None,
        {
            "schema_version": 1,
            "source": "deterministic-public-task-v1",
            "candidate_task_sha256": "0" * 64,
            "candidate_authors_declarative_sql": True,
            "declarative_sql_statement_kind": "SELECT",
            "verified_operations": ["program"],
        },
    ],
)
def test_raw_model_response_cannot_supply_deterministic_operation_evidence(
    provider_value: object,
) -> None:
    response = _difficulty_raw_with_operations(["analyse"])
    response["public_task_operation_evidence"] = provider_value

    with pytest.raises(ValueError, match="invalid difficulty review response"):
        model_review.difficulty_review(
            ReviewClient(response),
            item_id="forged-public-evidence",
            subject="Computer Science",
            target={},
            candidate=_authored_select_candidate(),
            specification={},
        )


@pytest.mark.parametrize(
    ("prompt", "task_operation"),
    [
        ("Identify the result produced by the supplied SELECT query.", "analyse"),
        ("Identify the rows affected by the supplied UPDATE statement.", "analyse"),
        ("Identify the row removed by the supplied DELETE statement.", "analyse"),
        ("Write one SELECT statement that counts bookings.", "analyse"),
        ("Explain how a SELECT statement groups rows.", "program"),
    ],
)
def test_public_task_evidence_does_not_cover_unverified_sql_work(
    prompt, task_operation
) -> None:
    with pytest.raises(
        ValueError, match="missing required cognitive operations: program"
    ):
        model_review.require_difficulty_review(
            ReviewClient(_difficulty_raw_with_operations(["analyse"])),
            item_id="unverified-sql",
            subject="Computer Science",
            target=_sql_difficulty_target(),
            candidate={"part": {"prompt": prompt, "task_operation": task_operation}},
            specification={},
        )


def test_saved_public_task_evidence_is_recomputed_from_the_current_candidate() -> None:
    candidate = _authored_select_candidate()
    target = _sql_difficulty_target()
    result = model_review.require_difficulty_review(
        ReviewClient(_difficulty_raw_with_operations(["analyse"])),
        item_id="question-6-2",
        subject="Computer Science",
        target=target,
        candidate=candidate,
        specification={},
    )
    evidence = result.model_dump(mode="json")

    model_review.validate_saved_difficulty_evidence(
        evidence,
        target,
        candidate=candidate,
        item_id="question-6-2",
    )

    forged = required(result.public_task_operation_evidence).model_copy(
        update={"candidate_task_sha256": "0" * 64}
    )
    evidence["public_task_operation_evidence"] = forged.model_dump(mode="json")
    with pytest.raises(ValueError, match="public-task operation evidence"):
        model_review.validate_saved_difficulty_evidence(
            evidence,
            target,
            candidate=candidate,
            item_id="question-6-2",
        )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("schema_version", 2),
        ("source", "model-inferred"),
        ("candidate_authors_declarative_sql", False),
        ("declarative_sql_statement_kind", "INSERT"),
        ("verified_operations", []),
    ],
)
def test_saved_public_task_evidence_rejects_every_forged_provenance_field(
    field, value
) -> None:
    candidate = _authored_select_candidate()
    target = _sql_difficulty_target()
    result = model_review.require_difficulty_review(
        ReviewClient(_difficulty_raw_with_operations(["analyse"])),
        item_id="question-6-2",
        subject="Computer Science",
        target=target,
        candidate=candidate,
        specification={},
    )
    evidence = result.model_dump(mode="json")
    evidence["public_task_operation_evidence"][field] = value

    with pytest.raises(ValueError, match="public-task operation evidence"):
        model_review.validate_saved_difficulty_evidence(
            evidence,
            target,
            candidate=candidate,
            item_id="question-6-2",
        )


def test_saved_public_task_evidence_rejects_candidate_drift_and_missing_candidate() -> (
    None
):
    candidate = _authored_select_candidate()
    target = _sql_difficulty_target()
    evidence = model_review.require_difficulty_review(
        ReviewClient(_difficulty_raw_with_operations(["analyse"])),
        item_id="question-6-2",
        subject="Computer Science",
        target=target,
        candidate=candidate,
        specification={},
    ).model_dump(mode="json")

    changed = {
        "part": {
            "prompt": "Write one INSERT statement for member 1900.",
            "task_operation": "program",
        }
    }
    with pytest.raises(ValueError, match="public-task operation evidence"):
        model_review.validate_saved_difficulty_evidence(
            evidence, target, candidate=changed, item_id="question-6-2"
        )
    with pytest.raises(ValueError, match="current candidate"):
        model_review.validate_saved_difficulty_evidence(
            evidence, target, item_id="question-6-2"
        )


@pytest.mark.parametrize(
    ("path", "replacement"),
    [
        (("part", "prompt"), "Changed public prompt."),
        (("parent_source", "rows", 0, 1), "changed source value"),
        (("part", "options", 1, "text"), "changed option"),
        (("part", "correct_option"), "B"),
        (("part", "response_slots", 0), "changed-slot"),
        (("part", "marking", "points", 0), "changed full credit"),
        (("part", "marking", "accept", 0), "changed complete alternative"),
        (("part", "assessment_contract", "operation"), "changed-contract"),
    ],
)
def test_saved_difficulty_evidence_binds_all_candidate_content(
    path: tuple[object, ...], replacement: object
) -> None:
    candidate = {
        "parent_source": {
            "title": "Booking data",
            "rows": [["Activity", "Count"], ["Swimming", "5"]],
        },
        "part": {
            "prompt": "Select the activity with five bookings.",
            "task_operation": "analyse",
            "options": [
                {"label": "A", "text": "Swimming"},
                {"label": "B", "text": "Running"},
            ],
            "correct_option": "A",
            "response_slots": ["choice"],
            "marking": {
                "points": ["Swimming"],
                "accept": ["Option A"],
            },
            "assessment_contract": {
                "operation": "selected-response-v1",
                "inputs": {"required_count": 5},
            },
        },
    }
    target: dict[str, Any] = {
        "demand_band": "standard",
        "minimum_reasoning_steps": 1,
        "maximum_reasoning_steps": 5,
        "required_cognitive_operations": ["analyse"],
        "reference_profile_fingerprint": "profile",
        "objective_policy_fingerprint": "policy",
    }
    evidence = model_review.require_difficulty_review(
        ReviewClient(_difficulty_raw_with_operations(["analyse"])),
        item_id="candidate-content",
        subject="Economics",
        target=target,
        candidate=candidate,
        specification={},
    ).model_dump(mode="json")
    changed = deepcopy(candidate)
    current: object = changed
    for component in path[:-1]:
        current = current[component]  # type: ignore[index]
    current[path[-1]] = replacement  # type: ignore[index]

    with pytest.raises(
        ValueError,
        match=r"public-task operation evidence|candidate content identity",
    ):
        model_review.validate_saved_difficulty_evidence(
            evidence,
            target,
            candidate=changed,
            item_id="candidate-content",
        )


def test_candidate_projection_excludes_only_declared_evidence_and_preserves_contracts() -> (
    None
):
    projection = difficulty_candidate_projection(
        route="shared",
        review_content={
            "prompt": "Use the source value.",
            "options": ["B", "A", "C", "D"],
            "source_instance": {
                "provenance": "reviewed-public-source",
                "value": 10.5,
            },
            "authoring_context": {
                "provenance": "ai-authored",
                "typed_source_contract": {"value": 10.5, "units": "percent"},
                "difficulty_evidence": {"approved": True},
                "content_review": {"approved": True},
            },
        },
    )

    assert projection.review_content == {
        "prompt": "Use the source value.",
        "options": ["B", "A", "C", "D"],
        "source_instance": {
            "provenance": "reviewed-public-source",
            "value": 10.5,
        },
        "authoring_context": {
            "typed_source_contract": {"value": 10.5, "units": "percent"}
        },
    }
    assert projection.identity_content == projection.review_content


@pytest.mark.parametrize(
    "identity_value",
    [
        None,
        {
            "schema_version": 1,
            "projection_version": "difficulty-candidate-v0",
            "route": "shared-generic",
            "sha256": "0" * 64,
        },
    ],
)
def test_saved_evidence_requires_current_candidate_identity_version(
    identity_value,
) -> None:
    candidate = {"prompt": "Explain the relationship.", "task_operation": "explain"}
    target: dict[str, Any] = {
        "demand_band": "standard",
        "minimum_reasoning_steps": 1,
        "maximum_reasoning_steps": 5,
        "required_cognitive_operations": ["explain"],
        "reference_profile_fingerprint": "profile",
        "objective_policy_fingerprint": "policy",
    }
    evidence = model_review.require_difficulty_review(
        ReviewClient(_difficulty_raw_with_operations(["explain"])),
        item_id="identity-version",
        subject="Economics",
        target=target,
        candidate=candidate,
        specification={},
    ).model_dump(mode="json")
    evidence["candidate_content_identity"] = identity_value

    with pytest.raises(ValueError, match=r"candidate content identity.*regenerate"):
        model_review.validate_saved_difficulty_evidence(
            evidence,
            target,
            candidate=candidate,
            item_id="identity-version",
        )


def test_saved_v3_difficulty_evidence_requires_regeneration() -> None:
    evidence = model_review.DifficultyReviewResult(
        approved=True,
        estimated_demand="standard",
        reasoning_steps=5,
        tariff_fit=True,
        command_word_fit=True,
        context_fit=True,
        profile_fit=True,
        observed_cognitive_operations=["program"],
        estimated_minutes=9.0,
    ).model_dump(mode="json")
    evidence["schema_version"] = 3
    evidence.pop("public_task_operation_evidence", None)

    with pytest.raises(ValueError, match=r"schema version 3.*regenerate"):
        model_review.validate_saved_difficulty_evidence(
            evidence,
            _sql_difficulty_target(),
            candidate=_authored_select_candidate(),
            item_id="old-sql",
        )


def test_model_observation_can_cover_non_sql_program_without_public_sql_evidence() -> (
    None
):
    result = model_review.require_difficulty_review(
        ReviewClient(_difficulty_raw_with_operations(["program"])),
        item_id="python-program",
        subject="Computer Science",
        target=_sql_difficulty_target(),
        candidate={
            "part": {
                "prompt": "Write a Python function that returns the larger argument.",
                "task_operation": "program",
            }
        },
        specification={},
    )

    assert result.observed_cognitive_operations == ["program"]
    assert required(result.public_task_operation_evidence).verified_operations == []


def test_union_rejects_operation_covered_by_neither_evidence_source() -> None:
    target: dict[str, Any] = {
        **_sql_difficulty_target(),
        "required_cognitive_operations": ["retrieve", "program"],
    }
    with pytest.raises(
        ValueError, match="missing required cognitive operations: retrieve"
    ):
        model_review.require_difficulty_review(
            ReviewClient(_difficulty_raw_with_operations(["analyse"])),
            item_id="question-6-2",
            subject="Computer Science",
            target=target,
            candidate=_authored_select_candidate(),
            specification={},
        )


@pytest.mark.parametrize("route", ["edexcel-economics", "shared"])
def test_compact_demand_preserves_credit_and_requires_independent_skill_decisions(
    route,
):
    assert set(model_review._SKILL_CHECKS) == set(
        model_review.CANONICAL_COGNITIVE_OPERATIONS
    )
    scheme = ["Credit the rise in imports and the effect on net trade."]
    task = {
        "prompt": "Using the chart, explain the effect of rising imports on net trade.",
        "mark_scheme": scheme,
        "indicative_content": scheme,
        "assessment_contract": {
            "credit": scheme,
            "published_scheme": ["Different guidance"],
        },
        "stimulus": {"values": [42.1, 49.5]},
    }
    candidate = difficulty_candidate_projection(
        route=route,
        review_content=task
        if route == "edexcel-economics"
        else {"part": task, "parent_source": {}},
    )
    before = deepcopy(candidate)
    target: dict[str, Any] = {
        "demand_band": "standard",
        "required_cognitive_operations": ["explain", "contextualise", "analyse"],
        "minimum_reasoning_steps": 2,
        "maximum_reasoning_steps": 5,
        "expected_minutes_min": 7.0,
        "expected_minutes_max": 10.0,
        "reference_profile_fingerprint": "a" * 64,
    }
    response = _difficulty_raw_with_operations([])
    del response["observed_cognitive_operations"]
    skills = {
        model_review._SKILL_CHECKS[op]: "required"
        for op in target["required_cognitive_operations"]
    }
    response["skills"] = skills

    class Local(RequestOnlyClient):
        compact_local_ollama = True

        def generate_request(self, request):
            assert request.temperature == 0
            assert list(request.schema["properties"])[-1] == "approved"
            assert "rationale" not in request.schema["properties"]
            assert "issues" in request.schema["required"]
            assert request.schema["properties"]["skills"]["required"] == list(skills)
            assert "Different guidance" in request.prompt
            if route == "edexcel-economics":
                assert request.prompt.count(scheme[0]) == 1
                assert request.prompt.count("42.1") == 1
                assert "49.6" in request.prompt
            return response

    def review():
        return model_review.require_difficulty_review(
            Local(),
            subject="Edexcel A-level Economics A",
            item_id="1(a)",
            target=target,
            candidate=candidate,
            specification={
                "rendered_stimulus": {"values": [42.1, 49.5], "variant": 49.6}
            },
        )

    receipt = review()
    assert (
        receipt.observed_cognitive_operations == target["required_cognitive_operations"]
    )
    assert receipt.target_profile_fingerprint == "a" * 64
    assert candidate == before
    operation = model_review._SKILL_CHECKS["analyse"]
    response["skills"] = {**skills, operation: "absent"}
    with pytest.raises(
        ValueError, match="missing required cognitive operations: analyse"
    ):
        review()
    for bad in [{}, {**skills, operation: True}, {**skills, "invented": "required"}]:
        response["skills"] = bad
        with pytest.raises(ValueError, match="invalid difficulty skill checks"):
            review()
    response["skills"] = skills
    response["issues"] = ["The chart supplies the answer"]
    with pytest.raises(ValueError, match="chart supplies"):
        review()
    response["issues"] = []
    response["estimated_minutes"] = 0.1
    with pytest.raises(ValueError, match="outside"):
        review()
    response["public_task_operation_evidence"] = {}
    with pytest.raises(ValueError, match="invalid difficulty review response"):
        review()


def test_business_evaluation_prompt_uses_the_recorded_exam_allocation() -> None:
    scope = "aqa-business-operating-profit-v1"
    workload = model_review._VerifiedSourceWorkload(
        scope, *model_review._SOURCE_WORKLOADS[scope], ["Compare", "Evaluate"]
    )
    client = ReviewClient({"verdict": "pass", "failed_checks": []})
    candidate = difficulty_candidate_projection(
        route="aqa-business",
        review_content={"part": {"prompt": "Evaluate both strategies."}},
    )
    result = model_review._review_source_workload(client, "q1", candidate, workload, {})
    assert result.estimated_minutes == 30
    assert "fits 30 minutes" in client.prompt


def test_workload_review_limits_repeated_failures_in_decoder_and_validator():
    review = model_review._SourceWorkloadReview
    checks = review.model_json_schema()["properties"]["failed_checks"]
    names = checks["items"]["enum"]
    assert checks["maxItems"] == len(names)
    assert review(verdict="reject", failed_checks=names).failed_checks == names
    with pytest.raises(ValueError, match="only once"):
        review.model_validate({"verdict": "reject", "failed_checks": ["timing"] * 2})
    with pytest.raises(ValueError, match="at most"):
        review.model_validate(
            {"verdict": "reject", "failed_checks": [*names, "timing"]}
        )


def test_compact_workload_requires_every_check_and_preserves_rejections():
    class Compact(ReviewClient):
        uses_fixed_workload_checks = True

    scope = "aqa-business-operating-profit-v1"
    workload = model_review._VerifiedSourceWorkload(
        scope, *model_review._SOURCE_WORKLOADS[scope], ["Compare", "Evaluate"]
    )
    candidate = difficulty_candidate_projection(
        route="aqa-business",
        review_content={"part": {"prompt": "Evaluate both strategies."}},
    )
    names = model_review._SourceWorkloadReview.model_json_schema()["properties"][
        "failed_checks"
    ]["items"]["enum"]
    schema = model_review._compact_workload_schema()
    assert set(schema["required"]) == {*names, "verdict"}
    assert schema["additionalProperties"] is False
    passed = dict.fromkeys(names, True) | {"verdict": "pass"}

    def audit(response):
        client = Compact(response)
        result = model_review._review_source_workload(
            client, "q1", candidate, workload, {}
        )
        assert "failed_checks" not in client.prompt
        assert "all nine checks" in client.prompt
        assert all(f"{name} =" in client.prompt for name in names)
        assert "false means failure or uncertainty" in client.prompt
        return result

    assert audit(passed).approved
    assert not audit({**passed, "verdict": "reject"}).approved
    for name in names:
        assert not audit({**passed, name: False}).approved
        with pytest.raises(ValueError):
            audit({k: v for k, v in passed.items() if k != name})
    for bad in [
        {"timing": 1},
        {"extra": True},
        {"verdict": "maybe"},
        {"failed_checks": []},
    ]:
        with pytest.raises(ValueError):
            audit({**passed, **bad})


def test_fixed_workload_format_is_scoped_to_local_compact_decoder(monkeypatch):
    from Backend.Core.providers import HostedLLMClient

    monkeypatch.setenv("KELDIN_PARALLEL_LOCAL_REVIEWS", "0")
    local = HostedLLMClient(provider="ollama", model="qwen3.5:2b-q4_K_M", api_key="")
    assert local.uses_fixed_workload_checks
    local.parallel_review_workers = 2
    assert not local.uses_fixed_workload_checks
    hosted = HostedLLMClient(provider="openai", model="qwen3.5:2b-q4_K_M", api_key="")
    assert not hosted.uses_fixed_workload_checks


@pytest.mark.parametrize(
    "minutes", [True, None, 0, -1, float("nan"), float("inf"), "2"]
)
def test_invalid_timing_cannot_establish_a_verified_recall_workload(minutes):
    task = {
        "kind": "short_answer",
        "task_operation": "retrieve",
        "marks": 1,
        "expected_minutes": minutes,
        "prompt": "State one reason why speeding up arithmetic alone will not remove every delay in the fetch-decode-execute cycle.",
    }
    assert model_review._ocr_recall_workload(task) is None
    valid = model_review._ocr_recall_workload({**task, "expected_minutes": 1.5})
    assert valid is not None
    assert valid.minutes == 1.5


def test_unrelated_shared_questions_skip_recall_catalogue_scans(monkeypatch):
    def unexpected(prompt):
        pytest.fail(f"unexpected recall search for {prompt}")

    monkeypatch.setattr(model_review, "structure_recall_points", unexpected)
    candidate = model_review.DifficultyCandidateProjection(
        route="shared",
        review_content={"part": {"kind": "essay", "prompt": "Discuss market failure."}},
        identity_content={"parent_source": {}},
    )
    assert model_review._verified_source_workload(candidate) is None
