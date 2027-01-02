"""Regression checks for model output, checkpoint replay and provider failures."""

import io

import pytest

from Backend.Core import ai_assessment as ai
from Backend.Core.assessment_contracts import AssessmentContract, GeneratedNumericField
from Backend.Core.assessment_prompts import AssessmentPromptTask
from Backend.Core.exam_blueprints import (
    GeneratedOption,
    GeneratedQuestion,
    MarkSchemePoint,
)
from Backend.Core.generation_diagnostics import GenerationEvidenceError
from Backend.Core.providers import HostedLLMClient, urllib_request
from tests.support.fixtures import OfflineAssessmentClient


@pytest.fixture
def task() -> AssessmentPromptTask:
    point = MarkSchemePoint(
        text="Lower costs raise profit.", marks=1, assessment_objective="AO1"
    )
    question = GeneratedQuestion(
        rule_id="q1",
        number="1",
        marks=1,
        kind="explain",
        command_word="Explain",
        topic_id="cost",
        prompt="Explain why costs fell by 5%.",
        assessment_objectives={"AO1": 1},
        mark_scheme=[point.text],
        structured_mark_scheme=[point],
    )
    option = GeneratedOption(id="cost", title="Costs", questions=[question])
    return AssessmentPromptTask((0, 0, 0), question, option, object())


@pytest.mark.parametrize("kind", ["context_capacity", "provider_capability"])
def test_terminal_provider_failure_is_not_retried(task, monkeypatch, kind):
    error = GenerationEvidenceError("capacity", details={"kind": kind})
    calls = []

    def fail():
        calls.append(True)
        raise error

    monkeypatch.setattr(ai, "_select_item_author", lambda *args, **kwargs: fail)
    with pytest.raises(GenerationEvidenceError) as raised:
        ai._generate_item_transaction(
            task,
            client=OfflineAssessmentClient(),
            subject="Business",
            seed=5,
            policy=ai.GenerationPolicy(attempts=3),
            progress=None,
            accepted_prompts=[],
        )
    assert raised.value is error
    assert len(calls) == 1


@pytest.mark.parametrize(
    ("context", "prompt", "reason"),
    [
        ({}, "Explain why costs fell by 6%.", "immutable numeric"),
        ({}, "Discuss why costs fell by 5%.", "command word"),
        (
            {"required_prompt_terms": ["costs"]},
            "Explain why sales fell by 5%.",
            "required source",
        ),
        (
            {"forbidden_prompt_terms": ["sales"]},
            "Explain why sales fell by 5%.",
            "forbidden semantic",
        ),
        ({"required_mark_scheme_terms": ["revenue"]}, None, "required marking"),
        ({"forbidden_mark_scheme_terms": ["profit"]}, None, "forbidden marking"),
    ],
)
def test_replay_rechecks_prompt_and_credit(task, context, prompt, reason):
    task.question.authoring_context.update(context)
    candidate = task.question.model_copy(
        update={"prompt": prompt or task.question.prompt}
    )
    with pytest.raises(ValueError, match=reason):
        ai._validate_checkpoint_item(task, candidate)


@pytest.mark.parametrize(
    "field", ["syllabus_outcomes", "source_dependency", "task_operation"]
)
def test_replay_rejects_changed_metadata(task, field):
    candidate = task.question.model_copy(
        update={field: ["changed"] if field == "syllabus_outcomes" else "changed"}
    )
    with pytest.raises(ValueError, match=field):
        ai._validate_checkpoint_item(task, candidate)


def test_declared_generated_number_survives_replay_and_is_revalidated(task):
    task.question.prompt = "Explain the market change."
    task.question.contract = AssessmentContract(
        item_id="q1",
        marks=1,
        assessment_objectives={"AO1": 1},
        generated_numeric_fields=[
            GeneratedNumericField(name="year", minimum=2024, maximum=2030)
        ],
    )
    candidate = ai._candidate_question(
        task,
        {
            "prompt": "Explain why a firm might reduce costs in 2027.",
            "generated_numeric_values": {"year": 2027},
            "mark_scheme": [task.question.structured_mark_scheme[0].model_dump()],
        },
        client=OfflineAssessmentClient(),
        policy=ai.GenerationPolicy(),
    )
    ai._validate_checkpoint_item(task, candidate)
    candidate.authoring_context["generated_numeric_values"]["year"] = 2031
    with pytest.raises(ValueError, match="year"):
        ai._validate_checkpoint_item(task, candidate)


@pytest.mark.parametrize(
    "text", ["Option A", "Tax", "Nonprofit", "Gross profit", "Surplus"]
)
def test_credit_cannot_contradict_choice_even_when_guidance_mentions_key(task, text):
    task.question.kind = "multiple_choice"
    with pytest.raises(ValueError, match="correct choice"):
        ai._candidate_choices(
            task.question,
            {
                "choices": ["Tax", "Profit", "Surplus", "Gross profit"],
                "correct_choice": 1,
            },
            "Select the correct term.",
            [
                MarkSchemePoint(text=text, marks=1, assessment_objective="AO1"),
                MarkSchemePoint(
                    text="Profit is a distractor", marks=0, credit_type="guidance"
                ),
            ],
            has_selected_response_contract=False,
            app_owned_credit=False,
        )


@pytest.mark.parametrize(
    "text", ["1.25 kg of flour", "1 kg of flour", "1-2 kg of flour"]
)
def test_leading_quantity_is_not_a_rendering_label(task, text):
    assert ai._clean_generated_prompt(text, question=task.question) == text


@pytest.mark.parametrize("attempts", [True, 1.5, 0, 4])
def test_invalid_attempts_are_rejected_before_transport(attempts):
    client = HostedLLMClient(provider="openai", api_key="", model="fixture")
    with pytest.raises(ValueError, match="attempts"):
        client.generate_json("prompt", retries=attempts)
    with pytest.raises(ValueError, match="attempts"):
        urllib_request("invalid", b"", {}, attempts=attempts)


def test_replay_rejects_swapped_key(task):
    question = task.question
    question.kind = "multiple_choice"
    question.choices = ["Tax", "Lower costs raise profit.", "Loss", "Surplus"]
    question.correct_choice = 1
    ai._validate_checkpoint_item(task, question)
    with pytest.raises(ValueError, match="award the correct choice"):
        ai._validate_checkpoint_item(
            task, question.model_copy(update={"correct_choice": 2})
        )


def test_malformed_provider_stop_reason_is_reported_as_structure_error(monkeypatch):
    def respond(*args, **kwargs):
        return io.BytesIO(b'{"stop_reason": []}')

    monkeypatch.setattr("Backend.Core.providers.urllib_request", respond)
    client = HostedLLMClient(provider="anthropic", api_key="", model="fixture")
    with pytest.raises(GenerationEvidenceError) as exc:
        client._anthropic("prompt")
    assert exc.value.details["kind"] == "provider_structure"
