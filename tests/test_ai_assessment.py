from __future__ import annotations

import io
import json
from decimal import Decimal

import pytest

from Backend.Core import apple_intelligence
from Backend.Core.ai_assessment import (
    GenerationPolicy,
    _batches_for_client,
    _candidate_question,
    _clean_generated_prompt,
    _demand_item,
    _difficulty_candidate,
    _effective_batch_size,
    _generate_batch,
    _generate_item_transaction,
    _generation_prompt,
    _independently_validate_candidate,
    _normalise_calculation_guidance,
    _normalise_command_word,
    _normalise_level_allocations,
    _normalise_multiple_choice_answer,
    _repair_prompt,
    _required_awarded_entries,
    _requires_model_review,
    _review_batch,
    _review_prompt,
    _Task,
    _task_source,
    _upgrade_checkpoint_metadata,
    _validate_checkpoint_item,
    _validate_mark_points,
    _validate_prompt_length,
)
from Backend.Core.assessment_contracts import (
    AssessmentContract,
    NumericValueContract,
)
from Backend.Core.exam_blueprints import (
    GeneratedOption,
    GeneratedQuestion,
    MarkSchemePoint,
    is_level_budget,
)
from Backend.Core.generation_diagnostics import (
    GenerationEvidenceError,
    ProviderServiceUnavailable,
)
from Backend.Core.independent_solver import CanonicalSolution
from Backend.Core.model_review import DifficultyReviewResult, ReviewResult
from Backend.Core.providers import HostedLLMClient
from Backend.Core.reference_demand import ReferenceDemandProfile
from Backend.Core.subjects.selected_response import (
    selected_response_contract,
    solve_selected_response,
)
from tests.support.fixtures import OfflineAssessmentClient, required
from tests.support.solver_responses import complete_solver_response


def _demand_profile() -> ReferenceDemandProfile:
    return ReferenceDemandProfile(
        family_id="aqa/economics",
        paper_id="1",
        comparison_basis="Aggregate features from official A-level papers.",
        source_document_count=4,
        source_fingerprint="b" * 64,
        mark_band_distribution={"short": 1.0},
        command_word_distribution={"explain": 1.0},
        demand_distribution={"standard": 1.0},
        mark_weighted_demand_distribution={"standard": 1.0},
        response_mode_distribution={"structured-reasoning": 1.0},
        cognitive_operation_distribution={"explain": 1.0},
        extraction_coverage=1.0,
        metric_tolerances={
            "mark_band_distribution": 0.5,
            "command_family_distribution": 0.5,
            "mark_weighted_demand_distribution": 0.5,
            "response_mode_distribution": 0.5,
            "cognitive_operation_distribution": 0.5,
        },
    )


def test_complete_command_receives_method_guidance() -> None:
    question = GeneratedQuestion(
        rule_id="trace",
        number="3(a)",
        marks=4,
        kind="analysis",
        command_word="complete",
        topic_id="systems",
        prompt="Complete the trace table.",
        mark_scheme=["Credit correct results."],
        assessment_objectives={"AO2": 4},
    )
    points = [
        MarkSchemePoint(
            text="Credit a correct result.",
            marks=4,
            assessment_objective="AO2",
        )
    ]

    normalised = _normalise_calculation_guidance(question, points)

    assert any("method credit" in point.text.casefold() for point in normalised)


def test_equivalent_leading_command_is_normalised_to_blueprint_word() -> None:
    assert (
        _normalise_command_word(
            "Identify 2 consequences for the program.",
            "State",
        )
        == "State 2 consequences for the program."
    )
    assert (
        _normalise_command_word(
            "The developer should identify a suitable test.",
            "State",
        )
        == "The developer should identify a suitable test."
    )


def test_family_prompt_word_limit_rejects_layout_breaking_text() -> None:
    question = GeneratedQuestion(
        rule_id="programming",
        number="9(e)",
        marks=5,
        kind="programming",
        command_word="Develop",
        topic_id="algorithms",
        prompt="Develop a concise solution.",
        mark_scheme=["Credit a valid solution."],
        assessment_objectives={"AO3": 5},
        authoring_context={"max_prompt_words": 12},
    )

    with pytest.raises(ValueError, match="maximum is 12"):
        _validate_prompt_length(
            question,
            "Develop a solution that includes many unnecessary explanatory words "
            "which would force the response area onto another page.",
        )


@pytest.mark.parametrize("provider", ["ollama", "apple"])
def test_local_precision_drift_cannot_export_the_seeded_draft(
    provider,
) -> None:
    point = MarkSchemePoint(
        text="Award two marks for the correct method and result.",
        marks=2,
        assessment_objective="AO2",
    )
    question = GeneratedQuestion(
        rule_id="calculation",
        number="1",
        marks=2,
        kind="calculation",
        command_word="Calculate",
        topic_id="indices",
        prompt="Calculate the change from 2024 to 2028 to one decimal place.",
        mark_scheme=[point.text],
        structured_mark_scheme=[point],
        assessment_objectives={"AO2": 2},
        authoring_context={
            "preserve_mark_scheme": True,
            "max_prompt_words": 14,
        },
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(id="data", title="Indices", questions=[question]),
        topic=type(
            "Topic",
            (),
            {"id": "indices", "title": "Index numbers", "points": []},
        )(),
    )

    class Client(OfflineAssessmentClient):
        provider = "ollama"
        model = "test"

        def __init__(self) -> None:
            invalid = {
                "questions": [
                    {
                        "id": "0/0/0",
                        "prompt": (
                            "Calculate the change from 2024 to 2028 to 2 decimal places."
                        ),
                    }
                ]
            }
            self.responses = iter(
                [invalid, invalid, invalid, _review_response("0/0/0", approved=True)]
            )

        def generate_json(self, _prompt: str) -> dict[str, object]:
            response = next(self.responses)
            assert isinstance(response, dict)
            return response

    client = Client()
    client.provider = provider
    stored_draft = question.model_copy(
        update={"provenance": f"reviewed-seeded-fallback:{provider}"}
    )
    with pytest.raises(ValueError, match="seeded draft"):
        _validate_checkpoint_item(task, stored_draft)
    with pytest.raises(
        RuntimeError, match="changed the required precision instruction"
    ):
        _generate_item_transaction(
            task,
            client=client,
            subject="Economics",
            seed=1,
            policy=GenerationPolicy(attempts=3),
            progress=None,
            accepted_prompts=[],
        )


class _Client(OfflineAssessmentClient):
    parallel_generation_workers: int

    def __init__(self, *, parallel: bool) -> None:
        self.supports_parallel_generation = parallel


def test_local_generation_uses_smaller_structured_output_batches() -> None:
    policy = GenerationPolicy(batch_size=6)

    assert _effective_batch_size(_Client(parallel=False), policy) == 3
    assert _effective_batch_size(_Client(parallel=True), policy) == 6
    serial = _Client(parallel=False)
    serial.provider = "ollama"
    serial.parallel_generation_workers = 1
    assert _effective_batch_size(serial, policy) == 1
    serial.parallel_generation_workers = 2
    assert _effective_batch_size(serial, policy) == 3


def test_generated_prompt_drops_renderer_owned_number_and_mark_label() -> None:
    question = GeneratedQuestion(
        rule_id="q01",
        number="01",
        marks=1,
        kind="multiple_choice",
        command_word="select",
        topic_id="topic",
        prompt="Which source document records a credit purchase?",
        mark_scheme=["Purchase invoice."],
    )

    assert (
        _clean_generated_prompt(
            "Question 01: Which document is evidence of a credit purchase? [1 mark]",
            question=question,
        )
        == "Which document is evidence of a credit purchase?"
    )


def test_generated_prompt_drops_an_unprotected_renderer_source_number() -> None:
    question = GeneratedQuestion(
        rule_id="q12",
        number="12",
        marks=7,
        kind="calculation",
        command_word="prepare",
        topic_id="topic",
        prompt="Prepare the non-current assets section. Show all workings.",
        mark_scheme=["Credit valid workings."],
    )

    assert (
        _clean_generated_prompt(
            "Prepare the non-current assets section using Extract 1. [7 marks]",
            question=question,
        )
        == "Prepare the non-current assets section using the extract."
    )


def test_multiple_choice_answer_shorthand_is_normalised_to_the_full_choice() -> None:
    question = GeneratedQuestion(
        rule_id="q01",
        number="01",
        marks=1,
        kind="multiple_choice",
        command_word="select",
        topic_id="topic",
        prompt="Select the correct statement.",
        mark_scheme=["Choice C"],
        assessment_objectives={"AO1": 1},
    )
    points = [
        MarkSchemePoint(
            text="Statement C",
            marks=1,
            assessment_objective="AO1",
        )
    ]

    normalised = _normalise_multiple_choice_answer(
        question,
        points,
        "Year-end adjustments match income to the correct period.",
    )

    assert (
        normalised[0].text == "Year-end adjustments match income to the correct period."
    )
    assert normalised[0].marks == 1
    assert (
        _clean_generated_prompt(
            "1. Which document is evidence of a credit purchase?",
            question=question,
        )
        == "Which document is evidence of a credit purchase?"
    )


def _position_owned_choice():
    question = GeneratedQuestion(
        rule_id="mcq",
        number="1",
        marks=1,
        kind="multiple_choice",
        command_word="Select",
        topic_id="opportunity_cost",
        prompt="Select the opportunity cost of opening an extra clinic.",
        choices=[
            "Paid wages",
            "Additional clinics",
            "Forgone school meals",
            "Higher tax",
        ],
        correct_choice=2,
        mark_scheme=["Forgone school meals"],
        assessment_objectives={"AO1": 1},
        authoring_context={"app_owned_choice_position": True},
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(
            id="option", title="Opportunity cost", questions=[question]
        ),
        topic=object(),
    )
    raw = {
        "prompt": (
            "The council spends its last grant on health care instead of school meals. "
            "Select the benefit it gives up."
        ),
        "choices": [
            "Forgone school meals",
            "Paid wages",
            "Additional clinics",
            "Higher tax",
        ],
        "correct_choice": 0,
        "mark_scheme": [
            {
                "text": "Forgone school meals",
                "marks": 1,
                "assessment_objective": "AO1",
                "credit_type": "answer",
            },
            {
                "text": "Reward the best alternative forgone.",
                "marks": 0,
                "credit_type": "guidance",
            },
        ],
    }
    return task, raw


def _positioned_candidate(task, raw):
    return _candidate_question(
        task,
        raw,
        client=type("Client", (), {"provider": "test", "model": "test"})(),
        policy=GenerationPolicy(),
    )


def test_model_choice_moves_to_blueprint_position_without_changing_credit() -> None:
    task, raw = _position_owned_choice()

    candidate = _positioned_candidate(task, raw)

    assert candidate.correct_choice == 2
    assert candidate.choices == [
        "Paid wages",
        "Additional clinics",
        "Forgone school meals",
        "Higher tax",
    ]
    assert candidate.mark_scheme == [
        "Forgone school meals",
        "Reward the best alternative forgone.",
    ]
    _validate_checkpoint_item(task, candidate)


@pytest.mark.parametrize("marks", [True, "1", 1.0])
def test_authored_credit_requires_integer_marks(marks) -> None:
    task, raw = _position_owned_choice()
    raw["mark_scheme"][0]["marks"] = marks
    with pytest.raises(ValueError, match="valid integer"):
        _positioned_candidate(task, raw)


@pytest.mark.parametrize(
    "part",
    [
        "choice",
        "scheme",
        "prompt",
        "alternative",
        "allow",
        "ignore",
        "refusal",
        "depends_on",
    ],
)
def test_app_owned_position_refuses_position_dependent_content(part: str) -> None:
    task, raw = _position_owned_choice()
    if part == "choice":
        raw["choices"][3] = "None of the above"
    elif part == "scheme":
        raw["mark_scheme"][1]["text"] = "Option A is the correct answer."
    elif part == "prompt":
        raw["prompt"] = "Select whether option A identifies the opportunity cost."
    else:
        field = {"alternative": "alternatives", "refusal": "do_not_accept"}.get(
            part, part
        )
        raw["mark_scheme"][0][field] = ["Option A identifies the opportunity cost."]
    with pytest.raises(ValueError, match="position-dependent"):
        _positioned_candidate(task, raw)


@pytest.mark.parametrize(
    ("field", "text"),
    [
        ("choice", "Both A & B"),
        ("choice", "The preceding answer and higher tax"),
        ("choice", "D — Higher tax"),
        ("choice", "Both A and B are correct"),
        ("choice", "**A.** Higher tax"),
        ("scheme", "The correct answer is A."),
        ("scheme", "Correct answer: A."),
        ("scheme", "The correct answer is “A”."),
        ("scheme", "Option a is the correct choice."),
        ("scheme", "A is correct because it states the forgone benefit."),
        ("scheme", "Do not credit B."),
    ],
)
def test_app_owned_position_refuses_informal_letter_references(
    field: str, text: str
) -> None:
    task, raw = _position_owned_choice()
    if field == "choice":
        raw["choices"][3] = text
    else:
        raw["mark_scheme"][1]["text"] = text
    with pytest.raises(ValueError, match="position-dependent"):
        _positioned_candidate(task, raw)


def test_saved_choice_cannot_add_a_contradictory_legacy_key() -> None:
    task, raw = _position_owned_choice()
    candidate = _positioned_candidate(task, raw)
    contradictory = candidate.model_copy(
        update={"mark_scheme": [*candidate.mark_scheme, "Option A: Paid wages."]}
    )

    with pytest.raises(ValueError, match="does not match structured choice credit"):
        _validate_checkpoint_item(task, contradictory)


def test_app_owned_position_preserves_named_projects_and_statements() -> None:
    task, raw = _position_owned_choice()
    raw["prompt"] = (
        "The council assessed projects A and B. The first statement describes its budget. "
        "After it awards funding to the clinic, select the benefit it gives up."
    )

    candidate = _positioned_candidate(task, raw)

    assert "projects A and B" in candidate.prompt
    assert candidate.correct_choice == 2


def test_saved_choice_cannot_bypass_the_blueprint_position() -> None:
    task, raw = _position_owned_choice()
    candidate = _positioned_candidate(task, raw)
    reordered = candidate.model_copy(
        update={"choices": raw["choices"], "correct_choice": 0}
    )  # Correct text, but a position not assigned by the app.

    with pytest.raises(ValueError, match="changed its choice position"):
        _validate_checkpoint_item(task, reordered)


# A model must not corrupt units or precision in deterministic MCQ options.
def test_candidate_question_preserves_selected_response_choices_owned_by_contract() -> (
    None
):

    choices = [
        "12 units of product Y",
        "10 units of product Y",
        "68 units of product Y",
        "30 units of product Y",
    ]
    point = MarkSchemePoint(
        text=choices[0],
        marks=1,
        assessment_objective="AO2",
    )
    question = GeneratedQuestion(
        rule_id="opportunity_cost",
        number="1",
        marks=1,
        kind="multiple_choice",
        command_word="Select",
        topic_id="opportunity_cost",
        prompt=(
            "A producer raises output of product X from 20 to 30 units, while "
            "output of product Y falls from 80 to 68 units. What is the "
            "opportunity cost?"
        ),
        mark_scheme=[point.text],
        structured_mark_scheme=[point],
        choices=choices,
        correct_choice=0,
        assessment_objectives={"AO2": 1},
        authoring_context={
            "selected_response_contract": selected_response_contract(
                "opportunity_cost_change",
                inputs={
                    "primary_before": Decimal(20),
                    "secondary_before": Decimal(80),
                    "primary_after": Decimal(30),
                    "secondary_after": Decimal(68),
                },
            ),
        },
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(
            id="option", title="Opportunity cost", questions=[question]
        ),
        topic=object(),
    )

    candidate = _candidate_question(
        task,
        {
            "prompt": (
                "A producer moves output of product X from 20 to 30 units and "
                "product Y from 80 to 68 units. Select the quantity of product "
                "Y forgone."
            ),
            "choices": ["12", "10", "68", "30"],
            "correct_choice": 1,
            "mark_scheme": [
                {
                    "text": "10 units of product Y",
                    "marks": 1,
                    "assessment_objective": "AO2",
                }
            ],
        },
        client=type("Client", (), {"provider": "test", "model": "test"})(),
        policy=GenerationPolicy(),
    )

    assert candidate.choices == choices
    assert candidate.correct_choice == 0
    assert candidate.prompt != question.prompt
    assert "quantity of product Y forgone" in candidate.prompt
    assert candidate.mark_scheme == question.mark_scheme
    assert candidate.structured_mark_scheme == question.structured_mark_scheme
    assert (
        required(solve_selected_response(candidate.model_dump(mode="json")))["answer"]
        == choices[0]
    )


def test_local_batches_separate_high_mark_items() -> None:
    option = GeneratedOption(
        id="option",
        title="Option",
        questions=[],
    )

    def task(index: int, marks: int) -> _Task:
        return _Task(
            key=(0, 0, index),
            option=option,
            topic=object(),
            question=GeneratedQuestion(
                rule_id=f"q{index}",
                number=str(index + 1),
                marks=marks,
                kind="essay" if marks > 1 else "multiple_choice",
                command_word="assess" if marks > 1 else "select",
                topic_id="topic",
                prompt="Assess the decision." if marks > 1 else "Select the item.",
                mark_scheme=["Credit a valid response."],
            ),
        )

    tasks = [task(0, 1), task(1, 1), task(2, 1), task(3, 16), task(4, 12)]
    local = _batches_for_client(
        tasks,
        client=_Client(parallel=False),
        policy=GenerationPolicy(),
    )
    remote = _batches_for_client(
        tasks,
        client=_Client(parallel=True),
        policy=GenerationPolicy(),
    )

    assert [len(batch) for batch in local] == [3, 1, 1]
    assert [len(batch) for batch in remote] == [5]


def test_generation_prompt_exposes_semantics_but_withholds_draft_marking_points() -> (
    None
):
    question = GeneratedQuestion(
        rule_id="q1",
        number="1",
        marks=4,
        kind="explain",
        command_word="explain",
        topic_id="topic",
        prompt="Explain the forbidden planning draft phrase.",
        mark_scheme=["Forbidden planning mark point."],
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(id="option", title="Case study", questions=[question]),
        topic=type(
            "Topic",
            (),
            {
                "id": "topic",
                "title": "Topic title",
                "points": ["Specification point"],
            },
        )(),
    )

    prompt = _generation_prompt(
        [task],
        subject="Test subject",
        seed=123,
        attempt=1,
        previous_failure="",
    )

    assert '"semantic_task_contract": {' in prompt
    assert (
        '"required_task_terms": ["forbidden", "planning", "draft", "phrase"]' in prompt
    )
    assert "forbidden planning mark point" not in prompt.casefold()
    assert "draft_to_replace" not in prompt
    assert '"required_exact_tokens": []' in prompt
    assert '"minimum_substantive_mark_scheme_points": 2' in prompt
    assert "an empty list means the prompt contains no numeric token" in prompt
    assert "source labels such as `Extract 1`" in prompt
    assert "Compose fresh prose around those elements" in prompt


def test_generation_prompt_includes_a_concrete_reference_demand_target() -> None:
    question = GeneratedQuestion(
        rule_id="q1",
        number="1",
        marks=15,
        kind="essay",
        command_word="Evaluate",
        topic_id="topic",
        prompt="Evaluate the decision using the case evidence.",
        mark_scheme=["Credit a supported judgement."],
        assessment_objectives={"AO1": 3, "AO2": 3, "AO3": 4, "AO4": 5},
        intended_demand="high",
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(
            id="case",
            title="Case",
            stimulus=["The case supplies evidence."],
            questions=[question],
        ),
        topic=type("Topic", (), {"id": "topic", "title": "Topic", "points": []})(),
    )

    prompt = _generation_prompt(
        [task],
        subject="Economics",
        seed=1,
        attempt=1,
        previous_failure="",
        demand_profile=_demand_profile(),
    )

    assert '"demand_target": {' in prompt
    assert '"minimum_reasoning_steps": 4' in prompt
    assert '"requires_judgement": true' in prompt
    assert '"reference_profile_fingerprint": "' + "b" * 64 + '"' in prompt
    assert "Do not make the item easier or harder than this target" in prompt


def test_content_approval_cannot_bypass_separate_difficulty_rejection() -> None:
    point = MarkSchemePoint(
        text="Credit a developed explanation linked to the supplied case.",
        marks=1,
        assessment_objective="AO1",
    )
    question = GeneratedQuestion(
        rule_id="q1",
        number="1",
        marks=1,
        kind="data_response",
        command_word="Explain",
        topic_id="topic",
        prompt="Explain one effect using the supplied case.",
        mark_scheme=[point.text],
        structured_mark_scheme=[point],
        assessment_objectives={"AO1": 1},
        intended_demand="standard",
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(
            id="case",
            title="Case",
            stimulus=["A firm's costs and demand both changed."],
            questions=[question],
        ),
        topic=type(
            "Topic", (), {"id": "topic", "title": "Business change", "points": []}
        )(),
    )

    class Client(OfflineAssessmentClient):
        provider = "openai"
        model = "test"

        def __init__(self) -> None:
            self.prompts: list[str] = []
            self.responses = iter(
                [
                    _question_response(
                        "0/0/0",
                        "Explain one effect of higher costs using the supplied case.",
                    ),
                    _review_response("0/0/0", approved=True),
                    _difficulty_response(
                        approved=False,
                        demand="low",
                        steps=1,
                        issues=["The item can be answered by one recalled statement."],
                    ),
                    _question_response(
                        "0/0/0",
                        "Explain how higher costs change profit and the firm's response using the supplied case.",
                    ),
                    _review_response("0/0/0", approved=True),
                    _difficulty_response(
                        approved=True,
                        demand="standard",
                        steps=2,
                    ),
                ]
            )

        def generate_json(self, prompt: str) -> dict[str, object]:
            self.prompts.append(prompt)
            response = next(self.responses)
            assert isinstance(response, dict)
            return response

    client = Client()
    result = _generate_item_transaction(
        task,
        client=client,
        subject="Economics",
        seed=1,
        policy=GenerationPolicy(attempts=2, require_difficulty_review=True),
        progress=None,
        accepted_prompts=[],
        demand_profile=_demand_profile(),
    )

    assert result.prompt.startswith("Explain how higher costs")
    assert result.authoring_context["difficulty_evidence"]["approved"] is True
    assert result.authoring_context["difficulty_evidence"]["schema_version"] == 4
    assert len(client.prompts) == 6
    assert "one recalled statement" in client.prompts[3]


def test_generation_prompt_skips_model_scheme_for_verified_guidance() -> None:
    question = GeneratedQuestion(
        rule_id="q1",
        number="1",
        marks=2,
        kind="calculation",
        command_word="Calculate",
        topic_id="indices",
        prompt="Calculate the index change.",
        mark_scheme=["Award the verified method and answer."],
        assessment_objectives={"AO2": 2},
        authoring_context={
            "preserve_mark_scheme": True,
            "max_prompt_words": 14,
        },
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(id="data", title="Indices", questions=[question]),
        topic=type(
            "Topic",
            (),
            {"id": "indices", "title": "Index numbers", "points": []},
        )(),
    )

    prompt = _generation_prompt(
        [task],
        subject="Economics",
        seed=1,
        attempt=1,
        previous_failure="",
    )

    assert '"mark_scheme_locked": true' in prompt
    assert '"minimum_substantive_mark_scheme_points": 0' in prompt
    assert '"required_awarded_entries": []' in prompt
    assert '"maximum_prompt_words": 14' in prompt
    assert "return an empty `mark_scheme` array" in prompt
    assert "must not exceed `maximum_prompt_words`" in prompt


@pytest.mark.parametrize(
    "prompt",
    [
        "Glenmore Trading has revenue of £185000 and cost of sales of £35000. What is gross profit?",
        "Which source of finance normally increases gearing?",
        "Which of the following data structures uses last-in first-out ordering?",
        "Which source document records a credit purchase?",
        "Which statement about the sources of finance is correct?",
        "What is the purpose of the source code?",
    ],
)
def test_self_contained_numeric_mcq_excludes_unrelated_option_stimulus(prompt) -> None:
    question = GeneratedQuestion(
        rule_id="q07",
        number="07",
        marks=1,
        kind="multiple_choice",
        command_word="select",
        topic_id="topic",
        prompt=prompt,
        mark_scheme=["£150000"],
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(
            id="option",
            title="Glenmore Trading",
            stimulus=[
                "Extract 1. Glenmore Trading reported revenue of £1060000 and "
                "profit of £105000."
            ],
            questions=[question],
        ),
        topic=object(),
    )

    source = _task_source(task)

    assert source["scope"] == "self_contained_question"
    assert "stimulus" not in source
    assert "£1060000" not in str(source)
    assert _demand_item(task)["context"] == []
    projection = _difficulty_candidate(task, question)
    assert "£1060000" not in str(projection.review_content)
    assert "£1060000" in str(projection.identity_content)


@pytest.mark.parametrize(
    "kind,prompt",
    [
        (
            "extended_response",
            "Use the information in the case to advise Glenmore Trading.",
        ),
        ("multiple_choice", "According to Extract 1, which statement is correct?"),
        ("multiple_choice", "What does the data above show?"),
        ("multiple_choice", "Which statement is supported by the source?"),
    ],
)
def test_explicit_source_question_retains_option_material(kind, prompt) -> None:
    question = GeneratedQuestion(
        rule_id="q16",
        number="16",
        marks=25 if kind == "extended_response" else 1,
        kind=kind,
        command_word="advise",
        topic_id="topic",
        prompt=prompt,
        mark_scheme=["Credit a justified recommendation."],
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(
            id="option",
            title="Glenmore Trading",
            stimulus=["Extract 1. Revenue was £1060000."],
            questions=[question],
        ),
        topic=object(),
    )

    source = _task_source(task)

    assert source["stimulus"] == ["Extract 1. Revenue was £1060000."]
    assert _demand_item(task)["context"] == [source]


def test_generated_question_must_preserve_visual_contract_terms() -> None:
    question = GeneratedQuestion(
        rule_id="visual",
        number="2",
        marks=1,
        kind="multiple_choice",
        command_word="select",
        topic_id="topic",
        prompt=(
            "Figure 2 shows a D curve shifting to the right. Which outcome follows?"
        ),
        mark_scheme=["Equilibrium price and quantity rise."],
        choices=["Both rise", "Both fall", "Price rises", "Quantity falls"],
        correct_choice=0,
        assessment_objectives={"AO2": 1},
        authoring_context={
            "required_prompt_terms": ["Figure 2", "D", "right"],
        },
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(id="visual", title="Visual", questions=[question]),
        topic=object(),
    )
    raw = {
        "prompt": "Using Figure 2, what follows from the movement of the D curve?",
        "choices": ["Both rise", "Both fall", "Price rises", "Quantity falls"],
        "correct_choice": 0,
        "mark_scheme": [
            {
                "text": "Both rise",
                "marks": 1,
                "credit_type": "answer",
                "assessment_objective": "AO2",
            }
        ],
    }

    with pytest.raises(ValueError, match="omitted a required source or visual term"):
        _candidate_question(
            task,
            raw,
            client=type("Client", (), {"provider": "test", "model": "test"})(),
            policy=GenerationPolicy(),
        )


@pytest.fixture
def app_owned_choice_case():
    question = GeneratedQuestion(
        rule_id="bookkeeping",
        number="1",
        marks=1,
        kind="multiple_choice",
        command_word="select",
        topic_id="accounting",
        prompt="Which book of prime entry records credit purchases of inventory?",
        mark_scheme=["Purchases journal"],
        choices=["Purchases journal", "Sales journal", "Cash book", "General journal"],
        correct_choice=0,
        assessment_objectives={"AO1": 1},
        authoring_context={"app_owned_choice_credit": True},
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(
            id="section-a", title="Accounting", questions=[question]
        ),
        topic=type("Topic", (), {"id": "accounting", "title": "Bookkeeping"})(),
    )
    raw = {
        "prompt": "A shop receives an invoice for stock bought on account. Where is it first entered?",
        "choices": [
            "Cash book",
            "Returns journal",
            "Purchases journal",
            "Sales journal",
        ],
        "correct_choice": 2,
        "mark_scheme": [],
    }
    return task, raw


@pytest.mark.parametrize(
    ("override", "failure"),
    [
        ({}, None),
        ({"correct_choice": True}, "valid answer"),
        ({"correct_choice": 4}, "valid answer"),
        ({"choices": ["A", "A", "B", "C"]}, "unique choices"),
        (
            {
                "choices": [
                    "A. Cash book",
                    "(B) Returns journal",
                    "Option C: Purchases journal",
                    "D) Sales journal",
                ]
            },
            None,
        ),
        (
            {
                "choices": [
                    "A. Cash book",
                    "C. Returns journal",
                    "B. Purchases journal",
                    "D. Sales journal",
                ]
            },
            "app assigns option labels",
        ),
        (
            {
                "choices": [
                    "A. Cash book",
                    "B. Cash book",
                    "C. Purchases journal",
                    "D. Sales journal",
                ]
            },
            "unique choices",
        ),
        (
            {
                "choices": [
                    "Cash book",
                    "Option C: Returns journal",
                    "Purchases journal",
                    "Sales journal",
                ]
            },
            "app assigns option labels",
        ),
        ({"mark_scheme": [{"text": "App must not trust this."}]}, "empty mark scheme"),
    ],
)
def test_blueprint_owns_single_choice_marks_but_not_the_proposed_key(
    app_owned_choice_case, override, failure
) -> None:
    task, raw = app_owned_choice_case
    raw.update(override)
    if failure is not None:
        with pytest.raises(ValueError, match=failure):
            _candidate_question(
                task,
                raw,
                client=OfflineAssessmentClient(),
                policy=GenerationPolicy(),
            )
        return
    candidate = _candidate_question(
        task,
        raw,
        client=type("Client", (), {"provider": "test", "model": "test"})(),
        policy=GenerationPolicy(),
    )
    assert candidate.correct_choice == 2
    assert candidate.choices == [
        "Cash book",
        "Returns journal",
        "Purchases journal",
        "Sales journal",
    ]
    assert candidate.mark_scheme == ["Purchases journal"]
    assert candidate.structured_mark_scheme == [
        MarkSchemePoint(
            text="Purchases journal",
            marks=1,
            credit_type="answer",
            assessment_objective="AO1",
        )
    ]
    assert task.question.correct_choice == 0


def test_app_owned_credit_writer_and_repair_use_the_same_empty_schema(
    app_owned_choice_case,
) -> None:
    task, raw = app_owned_choice_case
    writing_attempts = []

    class Client(OfflineAssessmentClient):
        provider = "test"
        model = "fixture"

        def generate_request(self, request):
            if request.operation == "authoring":
                item_schema = request.schema["properties"]["questions"]["items"]
                assert item_schema["properties"]["mark_scheme"]["maxItems"] == 0
                data, _ = json.JSONDecoder().raw_decode(
                    request.prompt.split("\nBLUEPRINT_DATA=", 1)[1]
                )
                assert data[0]["mark_scheme_locked"] is True
                assert data[0]["minimum_awarded_entries"] == 0
                assert data[0]["required_awarded_entries"] == []
                writing_attempts.append("\nREPAIR_DATA=" in request.prompt)
                return {"questions": [{"id": task.id, **raw}]}
            if request.operation == "solver":
                return complete_solver_response(
                    {
                        "answer": "Purchases journal",
                        "steps": ["These are inventory purchases on credit."],
                        "mark_points": ["Purchases journal"],
                        "has_single_valid_choice": True,
                    }
                )
            assert request.operation == "batch_review"
            approved = len(writing_attempts) == 2
            review = ReviewResult(
                approved=approved,
                ambiguity_issues=[] if approved else ["Clarify the purchase context."],
            )
            return {"reviews": [{"id": task.id, **review.model_dump()}]}

    result = _generate_item_transaction(
        task,
        client=Client(),
        subject="Accounting",
        seed=1,
        policy=GenerationPolicy(attempts=2),
        progress=None,
        accepted_prompts=[],
    )
    assert writing_attempts == [False, True]
    assert result.correct_choice == 2
    assert result.structured_mark_scheme[0].marks == 1


def test_saved_app_owned_credit_must_match_the_exact_derived_row(
    app_owned_choice_case,
) -> None:
    task, raw = app_owned_choice_case
    candidate = _candidate_question(
        task, raw, client=OfflineAssessmentClient(), policy=GenerationPolicy()
    )
    _validate_checkpoint_item(task, candidate)
    changed = candidate.model_copy(
        update={
            "structured_mark_scheme": [
                *candidate.structured_mark_scheme,
                MarkSchemePoint(
                    text="Retain separate guidance.", marks=0, credit_type="guidance"
                ),
            ]
        }
    )
    with pytest.raises(ValueError, match="app-owned choice credit"):
        _validate_checkpoint_item(task, changed)


def test_saved_app_owned_choice_cannot_reintroduce_a_conflicting_label(
    app_owned_choice_case,
) -> None:
    task, raw = app_owned_choice_case
    candidate = _candidate_question(
        task, raw, client=OfflineAssessmentClient(), policy=GenerationPolicy()
    )
    changed = candidate.model_copy(
        update={"choices": ["(C) Cash book", *candidate.choices[1:]]}
    )
    with pytest.raises(ValueError, match="app assigns option labels"):
        _validate_checkpoint_item(task, changed)


@pytest.mark.parametrize("remaining_options", [[], ["B", "C", "   "]])
def test_saved_choices_require_four_nonempty_options(
    app_owned_choice_case, remaining_options
) -> None:
    task, raw = app_owned_choice_case
    candidate = _candidate_question(
        task, raw, client=OfflineAssessmentClient(), policy=GenerationPolicy()
    )
    options = [candidate.choices[2], *remaining_options]
    changed = candidate.model_copy(update={"choices": options, "correct_choice": 0})
    with pytest.raises(ValueError, match="four nonempty unique choices"):
        _validate_checkpoint_item(task, changed)


@pytest.mark.parametrize("second_failure", ["invalid draft", "wrong key"])
def test_retry_does_not_pair_a_previous_review_with_a_new_failure(
    app_owned_choice_case, second_failure
) -> None:
    task, raw = app_owned_choice_case
    authoring = []

    class Client(OfflineAssessmentClient):
        def generate_request(self, request):
            if request.operation == "authoring":
                authoring.append(request.prompt)
                if len(authoring) == 2:
                    assert "\nREPAIR_DATA=" in request.prompt
                    assert "Clarify the purchase context." in request.prompt
                    if second_failure == "invalid draft":
                        return {"questions": [{"id": task.id, **raw, "choices": []}]}
                    return {"questions": [{"id": task.id, **raw, "correct_choice": 0}]}
                if len(authoring) == 3:
                    assert "\nREPAIR_DATA=" not in request.prompt
                    assert "Clarify the purchase context." not in request.prompt
                    rejection = (
                        "four unique choices"
                        if second_failure == "invalid draft"
                        else "independent answer disagrees"
                    )
                    assert rejection in request.prompt
                return {"questions": [{"id": task.id, **raw}]}
            if request.operation == "solver":
                return complete_solver_response(
                    {
                        "answer": "Purchases journal",
                        "steps": ["These are inventory purchases on credit."],
                        "mark_points": ["Purchases journal"],
                        "has_single_valid_choice": True,
                    }
                )
            assert request.operation == "batch_review"
            approved = len(authoring) == 3
            review = ReviewResult(
                approved=approved,
                ambiguity_issues=[] if approved else ["Clarify the purchase context."],
            )
            return {"reviews": [{"id": task.id, **review.model_dump()}]}

    candidate = _generate_item_transaction(
        task,
        client=Client(),
        subject="Accounting",
        seed=1,
        policy=GenerationPolicy(attempts=3),
        progress=None,
        accepted_prompts=[],
    )
    assert len(authoring) == 3
    assert candidate.correct_choice == 2


@pytest.mark.parametrize("code", ["rate_limited", "unavailable"])
def test_system_model_interruption_does_not_retry_authoring(
    monkeypatch, app_owned_choice_case, code
) -> None:
    task, _ = app_owned_choice_case
    requests = []

    class Helper:
        returncode = 0

        def __init__(self, *args, **kwargs):
            pass

        def communicate(self, data, timeout):
            request = json.loads(data)
            requests.append(request)
            return json.dumps(
                {
                    "protocol_version": 1,
                    "request_id": request["request_id"],
                    "provider": apple_intelligence.PROVIDER,
                    "model": apple_intelligence.MODEL,
                    "os_version": "27.2",
                    "status": "error",
                    "error": {"code": code, "message": "private helper details"},
                }
            ).encode(), b""

        def poll(self):
            return 0

    monkeypatch.setattr(
        apple_intelligence, "helper_path", lambda: "/signed/KeldinAppleIntelligence"
    )
    monkeypatch.setattr(apple_intelligence.subprocess, "Popen", Helper)
    client = HostedLLMClient(
        provider=apple_intelligence.PROVIDER, model=apple_intelligence.MODEL, api_key=""
    )
    with pytest.raises(ProviderServiceUnavailable) as error:
        _generate_item_transaction(
            task,
            client=client,
            subject="Accounting",
            seed=1,
            policy=GenerationPolicy(attempts=3),
            progress=None,
            accepted_prompts=[],
        )
    assert error.value.code == f"apple_intelligence_{code}"
    assert len(requests) == 1
    assert client.usage_records == []


def test_app_owned_credit_does_not_make_a_wrong_model_key_pass_solving(
    app_owned_choice_case,
) -> None:
    task, raw = app_owned_choice_case
    raw["correct_choice"] = 0
    candidate = _candidate_question(
        task, raw, client=OfflineAssessmentClient(), policy=GenerationPolicy()
    )
    assert candidate.mark_scheme == ["Cash book"]

    class IndependentClient(OfflineAssessmentClient):
        def generate_request(self, request):
            assert request.operation == "solver"
            data = json.loads(request.prompt.split("\n", 1)[1])
            assert "correct_choice" not in data["item"]
            assert "mark_scheme" not in data["item"]
            return complete_solver_response(
                {
                    "answer": "Purchases journal",
                    "steps": [
                        "An invoice for credit inventory purchases is recorded in the purchases journal."
                    ],
                    "mark_points": ["Purchases journal"],
                    "has_single_valid_choice": True,
                }
            )

    with pytest.raises(GenerationEvidenceError, match="independent solution"):
        _independently_validate_candidate(task, candidate, client=IndependentClient())


def test_candidate_question_accepts_unordered_contract_values() -> None:
    question = GeneratedQuestion(
        rule_id="calculation",
        number="2",
        marks=2,
        kind="calculation",
        command_word="calculate",
        topic_id="topic",
        prompt="Calculate the result using 55 followed by 5%.",
        mark_scheme=["Credit a valid calculation."],
        assessment_objectives={"AO2": 2},
        contract=AssessmentContract(
            item_id="calculation",
            marks=2,
            assessment_objectives={"AO2": 2},
            numeric_values=[
                NumericValueContract(text="55"),
                NumericValueContract(text="5%"),
            ],
        ),
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(id="option", title="Option", questions=[question]),
        topic=type("Topic", (), {"title": "Economics", "points": []})(),
    )
    raw = {
        "prompt": "Calculate the outcome after applying 5% to 55.",
        "mark_scheme": [
            {
                "text": "Apply the percentage correctly.",
                "marks": 1,
                "assessment_objective": "AO2",
            },
            {
                "text": "State the correct outcome.",
                "marks": 1,
                "assessment_objective": "AO2",
            },
        ],
    }

    candidate = _candidate_question(
        task,
        raw,
        client=type("Client", (), {"provider": "test", "model": "test"})(),
        policy=GenerationPolicy(),
    )

    assert candidate.prompt == "Calculate the outcome after applying 5% to 55."


def test_legacy_candidate_question_treats_values_as_an_unordered_contract() -> None:
    question = GeneratedQuestion(
        rule_id="calculation",
        number="2",
        marks=2,
        kind="calculation",
        command_word="calculate",
        topic_id="topic",
        prompt="Calculate the result using 55 followed by 5%.",
        mark_scheme=["Credit a valid calculation."],
        assessment_objectives={"AO2": 2},
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(id="option", title="Option", questions=[question]),
        topic=object(),
    )

    candidate = _candidate_question(
        task,
        {
            "prompt": "Calculate the outcome after applying 5% to 55.",
            "mark_scheme": [
                {
                    "text": "Apply the percentage correctly.",
                    "marks": 1,
                    "assessment_objective": "AO2",
                },
                {
                    "text": "State the correct outcome.",
                    "marks": 1,
                    "assessment_objective": "AO2",
                },
            ],
        },
        client=type("Client", (), {"provider": "test", "model": "test"})(),
        policy=GenerationPolicy(),
    )

    assert candidate.prompt == "Calculate the outcome after applying 5% to 55."


def test_generated_question_rejects_a_forbidden_semantic_relationship() -> None:
    question = GeneratedQuestion(
        rule_id="partnership",
        number="15.1",
        marks=2,
        kind="calculation",
        command_word="prepare",
        topic_id="partnerships",
        prompt="Prepare the continuing partners' capital accounts after retirement.",
        mark_scheme=["Credit the goodwill adjustments and balances."],
        assessment_objectives={"AO1": 1, "AO2": 1},
        authoring_context={
            "forbidden_prompt_terms": ["retiring partner's account"],
        },
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(id="case", title="Partnership", questions=[question]),
        topic=type(
            "Topic",
            (),
            {"id": "partnerships", "title": "Partnerships", "points": []},
        )(),
    )
    raw = {
        "prompt": (
            "Prepare capital accounts after goodwill is written back out of the "
            "retiring partner's account."
        ),
        "mark_scheme": [
            {
                "text": "Credit the goodwill adjustment.",
                "marks": 1,
                "assessment_objective": "AO1",
            },
            {
                "text": "Calculate the closing balances.",
                "marks": 1,
                "assessment_objective": "AO2",
            },
        ],
    }

    with pytest.raises(ValueError, match="included a forbidden semantic term"):
        _candidate_question(
            task,
            raw,
            client=type("Client", (), {"provider": "test", "model": "test"})(),
            policy=GenerationPolicy(),
        )


def test_generated_mark_scheme_must_cover_each_required_period() -> None:
    question = GeneratedQuestion(
        rule_id="partnership",
        number="15.2",
        marks=2,
        kind="calculation",
        command_word="prepare",
        topic_id="partnerships",
        prompt="Prepare the appropriation account for both periods.",
        mark_scheme=["Credit calculations for both periods."],
        assessment_objectives={"AO1": 1, "AO2": 1},
        authoring_context={
            "required_mark_scheme_terms": ["first period", "second period"],
        },
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(id="case", title="Partnership", questions=[question]),
        topic=object(),
    )
    raw = {
        "prompt": "Prepare a two-part appropriation account from the supplied data.",
        "mark_scheme": [
            {
                "text": "Calculate interest for the first period.",
                "marks": 1,
                "assessment_objective": "AO1",
            },
            {
                "text": "Calculate first period residual profit.",
                "marks": 1,
                "assessment_objective": "AO2",
            },
        ],
    }

    with pytest.raises(ValueError, match="omitted required marking content"):
        _candidate_question(
            task,
            raw,
            client=type("Client", (), {"provider": "test", "model": "test"})(),
            policy=GenerationPolicy(),
        )


def test_generated_mark_scheme_rejects_forbidden_semantic_relationship() -> None:
    question = GeneratedQuestion(
        rule_id="partnership",
        number="15.1",
        marks=1,
        kind="calculation",
        command_word="prepare",
        topic_id="partnerships",
        prompt="Prepare the continuing partners' capital accounts.",
        mark_scheme=["Credit the goodwill adjustment."],
        assessment_objectives={"AO2": 1},
        authoring_context={
            "forbidden_mark_scheme_terms": ["Riley's goodwill write-off"],
        },
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(id="case", title="Partnership", questions=[question]),
        topic=object(),
    )
    raw = {
        "prompt": "Prepare capital accounts for the partners who continue trading.",
        "mark_scheme": [
            {
                "text": "Calculate Riley's goodwill write-off.",
                "marks": 1,
                "assessment_objective": "AO2",
            }
        ],
    }

    with pytest.raises(ValueError, match="included forbidden marking content"):
        _candidate_question(
            task,
            raw,
            client=type("Client", (), {"provider": "test", "model": "test"})(),
            policy=GenerationPolicy(),
        )


def test_generated_extended_mark_scheme_adds_examiner_guidance() -> None:
    question = GeneratedQuestion(
        rule_id="evaluation",
        number="16",
        marks=12,
        kind="extended_response",
        command_word="assess",
        topic_id="decision-making",
        prompt="Assess whether the business should make the investment.",
        mark_scheme=["Credit a supported decision."],
        assessment_objectives={"AO1": 2, "AO2": 2, "AO3": 4, "AO4": 4},
        scheme_mode="levels",
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(id="case", title="Business case", questions=[question]),
        topic=object(),
    )
    raw = {
        "prompt": "Assess the case for proceeding with the proposed investment.",
        "mark_scheme": [
            {
                "text": "Define the relevant accounting principle.",
                "marks": 2,
                "assessment_objective": "AO1",
            },
            {
                "text": "Apply the source figures to the proposed investment.",
                "marks": 2,
                "assessment_objective": "AO2",
            },
            {
                "text": "Develop a causal chain from finance cost to liquidity.",
                "marks": 4,
                "assessment_objective": "AO3",
            },
            {
                "text": "Reach a supported judgement using the source evidence.",
                "marks": 4,
                "assessment_objective": "AO4",
            },
            *[
                {
                    "text": f"Level {level}: descriptor for this band.",
                    "marks": 0,
                    "credit_type": "level",
                    "assessment_objective": None,
                }
                for level in range(1, 4)
            ],
        ],
    }

    candidate = _candidate_question(
        task,
        raw,
        client=type("Client", (), {"provider": "test", "model": "test"})(),
        policy=GenerationPolicy(),
    )

    assert any(point.alternatives for point in candidate.structured_mark_scheme)
    assert any(point.do_not_accept for point in candidate.structured_mark_scheme)


def test_checkpointed_item_must_still_meet_release_quality_gate() -> None:
    question = GeneratedQuestion(
        rule_id="evaluation",
        number="16",
        marks=12,
        kind="extended_response",
        command_word="assess",
        topic_id="decision-making",
        prompt="Assess whether the business should make the investment.",
        mark_scheme=[
            "AO1: define the principle.",
            "AO2: apply the source.",
            "AO3: develop the causal chain.",
            "AO4: reach a supported judgement.",
        ],
        structured_mark_scheme=[
            MarkSchemePoint(
                text=f"{objective} allocation within the levels grid.",
                marks=marks,
                assessment_objective=objective,
            )
            for objective, marks in {"AO1": 2, "AO2": 2, "AO3": 4, "AO4": 4}.items()
        ]
        + [
            MarkSchemePoint(
                text=f"Level {level}: descriptor for this band.",
                marks=0,
                credit_type="level",
            )
            for level in range(1, 4)
        ],
        assessment_objectives={"AO1": 2, "AO2": 2, "AO3": 4, "AO4": 4},
        scheme_mode="levels",
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(id="case", title="Business case", questions=[question]),
        topic=object(),
    )

    with pytest.raises(ValueError, match="alternative-answer guidance"):
        _validate_checkpoint_item(task, question)


@pytest.mark.parametrize(
    "context",
    [
        {"preserve_mark_scheme": True},
        {
            "selected_response_contract": selected_response_contract(
                "index_percentage_increase",
                inputs={"base": Decimal(176), "rate": Decimal(15)},
            )
        },
    ],
)
def test_checkpoint_cannot_replace_a_locked_verified_mark_scheme(context) -> None:
    verified = MarkSchemePoint(
        text="Credit the verified economic relationship.",
        marks=1,
        assessment_objective="AO1",
    )
    question = GeneratedQuestion(
        rule_id="q1",
        number="1",
        marks=1,
        kind="explain",
        command_word="Explain",
        topic_id="economics",
        prompt="Explain the economic relationship.",
        mark_scheme=[verified.text],
        structured_mark_scheme=[verified],
        assessment_objectives={"AO1": 1},
        authoring_context=context,
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(id="case", title="Case", questions=[question]),
        topic=object(),
    )
    replacement = MarkSchemePoint(
        text="Credit an unrelated replacement relationship.",
        marks=1,
        assessment_objective="AO1",
    )
    checkpoint = question.model_copy(
        update={
            "mark_scheme": [replacement.text],
            "structured_mark_scheme": [replacement],
        }
    )

    with pytest.raises(ValueError, match="changed verified marking guidance"):
        _validate_checkpoint_item(task, checkpoint)


def test_checkpoint_preserves_verified_examiner_guidance_without_reauthoring_limits() -> (
    None
):
    points = [
        MarkSchemePoint(
            text="Revenue is £12,000.", marks=1, assessment_objective="AO2"
        ),
        MarkSchemePoint(text="Profit is £3,000.", marks=1, assessment_objective="AO2"),
        *[
            MarkSchemePoint(
                text=f"Marker note {index}: accept a valid equivalent presentation.",
                marks=0,
                credit_type="guidance",
            )
            for index in range(10)
        ],
    ]
    question = GeneratedQuestion(
        rule_id="verified",
        number="12",
        marks=2,
        kind="calculation",
        command_word="Prepare",
        topic_id="accounts",
        prompt="Prepare the verified statement.",
        mark_scheme=[point.text for point in points],
        structured_mark_scheme=points,
        assessment_objectives={"AO2": 2},
        authoring_context={"preserve_mark_scheme": True},
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(id="case", title="Case", questions=[question]),
        topic=object(),
    )

    _validate_checkpoint_item(task, question)


def test_checkpoint_can_adopt_a_new_prompt_budget_without_content_changes() -> None:
    point = MarkSchemePoint(
        text="A change in the independent variable changes the outcome.",
        marks=1,
        assessment_objective="AO1",
    )
    current = GeneratedQuestion(
        rule_id="q1",
        number="1",
        marks=1,
        kind="explain",
        command_word="Explain",
        topic_id="economics",
        prompt="Explain the relationship.",
        mark_scheme=[point.text],
        structured_mark_scheme=[point],
        assessment_objectives={"AO1": 1},
        authoring_context={
            "preserve_mark_scheme": True,
            "max_prompt_words": 12,
        },
    )
    task = _Task(
        key=(0, 0, 0),
        question=current,
        option=GeneratedOption(id="case", title="Case", questions=[current]),
        topic=object(),
    )
    stored = current.model_copy(
        update={"authoring_context": {"preserve_mark_scheme": True}}
    )

    upgraded = _upgrade_checkpoint_metadata(task, stored)

    assert upgraded.authoring_context == current.authoring_context
    _validate_checkpoint_item(task, upgraded)


@pytest.mark.parametrize(
    "evidence", [{"schema_version": 2, "approved": True}, None, []]
)
def test_checkpoint_requires_complete_evidence_when_difficulty_review_is_enabled(
    evidence,
) -> None:
    from Backend.Core.reference_demand import profile_for

    point = MarkSchemePoint(
        text="A change in the independent variable changes the outcome.",
        marks=1,
        assessment_objective="AO1",
    )
    current = GeneratedQuestion(
        rule_id="q1",
        number="1",
        marks=1,
        kind="explain",
        command_word="Explain",
        topic_id="economics",
        prompt="Explain the relationship.",
        mark_scheme=[point.text],
        structured_mark_scheme=[point],
        assessment_objectives={"AO1": 1},
        authoring_context={"preserve_mark_scheme": True},
    )
    task = _Task(
        key=(0, 0, 0),
        question=current,
        option=GeneratedOption(id="case", title="Case", questions=[current]),
        topic=object(),
    )
    checkpoint = current.model_copy(
        update={
            "authoring_context": {
                **current.authoring_context,
                "difficulty_evidence": evidence,
            },
            "provenance": "verified-contract-reviewed",
        }
    )

    _validate_checkpoint_item(task, checkpoint)
    with pytest.raises(
        ValueError, match=r"incomplete difficulty evidence|stale; regenerate"
    ):
        _validate_checkpoint_item(
            task, checkpoint, demand_profile=profile_for("aqa/economics", "1")
        )


def test_source_constrained_calculation_preserves_its_verified_prompt() -> None:
    question = GeneratedQuestion(
        rule_id="partnership",
        number="15.2",
        marks=1,
        kind="calculation",
        command_word="prepare",
        topic_id="partnerships",
        prompt="Prepare the appropriation account for both periods.",
        mark_scheme=["Credit both periods."],
        assessment_objectives={"AO2": 1},
        authoring_context={
            "preserve_prompt": True,
            "required_mark_scheme_terms": ["both periods"],
        },
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(id="case", title="Partnership", questions=[question]),
        topic=object(),
    )
    raw = {
        "prompt": (
            "Prepare the account using £80,400, a 6% rate and every figure from "
            "the source panel."
        ),
        "mark_scheme": [
            {
                "text": "Calculate the allocation for both periods.",
                "marks": 1,
                "assessment_objective": "AO2",
            }
        ],
    }

    candidate = _candidate_question(
        task,
        raw,
        client=type("Client", (), {"provider": "test", "model": "test"})(),
        policy=GenerationPolicy(),
    )

    assert candidate.prompt == question.prompt


def test_source_constrained_calculation_preserves_its_verified_mark_scheme() -> None:
    verified_point = MarkSchemePoint(
        text="Credit both periods using the verified figures.",
        marks=1,
        assessment_objective="AO2",
    )
    examiner_guidance = [
        MarkSchemePoint(
            text=f"Examiner guidance {index}.",
            marks=0,
            credit_type="guidance",
        )
        for index in range(13)
    ]
    question = GeneratedQuestion(
        rule_id="partnership",
        number="15.2",
        marks=1,
        kind="calculation",
        command_word="prepare",
        topic_id="partnerships",
        prompt="Prepare the appropriation account for both periods.",
        mark_scheme=[verified_point.text],
        structured_mark_scheme=[verified_point, *examiner_guidance],
        assessment_objectives={"AO2": 1},
        authoring_context={
            "preserve_prompt": True,
            "preserve_mark_scheme": True,
        },
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(id="case", title="Partnership", questions=[question]),
        topic=object(),
    )
    raw = {
        "prompt": "Prepare the account from the supplied data.",
        "mark_scheme": [
            {
                "text": "Credit only the first period.",
                "marks": 1,
                "assessment_objective": "AO2",
            }
        ],
    }

    candidate = _candidate_question(
        task,
        raw,
        client=type("Client", (), {"provider": "test", "model": "test"})(),
        policy=GenerationPolicy(),
    )

    assert candidate.mark_scheme == question.mark_scheme
    assert candidate.structured_mark_scheme == question.structured_mark_scheme


def test_verified_contract_item_bypasses_model_generation() -> None:
    verified_point = MarkSchemePoint(
        text="Credit the verified calculation.",
        marks=1,
        assessment_objective="AO2",
    )
    question = GeneratedQuestion(
        rule_id="verified",
        number="15.1",
        marks=1,
        kind="calculation",
        command_word="prepare",
        topic_id="partnerships",
        prompt="Prepare the verified capital accounts.",
        mark_scheme=[verified_point.text],
        structured_mark_scheme=[verified_point],
        assessment_objectives={"AO2": 1},
        authoring_context={
            "preserve_prompt": True,
            "preserve_mark_scheme": True,
        },
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(id="case", title="Partnership", questions=[question]),
        topic=object(),
    )

    class Client(OfflineAssessmentClient):
        provider = "ollama"
        model = "test"

        def generate_json(self, _prompt: str) -> dict[str, object]:
            raise AssertionError("verified contracts must not invoke the model")

    class Checkpoint:
        def load_item(self, _key: str) -> GeneratedQuestion | None:
            raise AssertionError("verified contracts must not reload a checkpoint")

    result = _generate_batch(
        [task],
        client=Client(),
        subject="accounting",
        seed=1,
        policy=GenerationPolicy(require_model_review=False),
        progress=None,
        checkpoint_store=Checkpoint(),  # type: ignore[arg-type]
    )

    assert result[task.key].prompt == question.prompt
    assert result[task.key].provenance == "verified-contract"


def test_live_verified_contract_is_solved_and_difficulty_reviewed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    point = MarkSchemePoint(
        text="M1: calculates the closing balance.",
        marks=1,
        assessment_objective="AO2",
    )
    question = GeneratedQuestion(
        rule_id="verified",
        number="12",
        marks=1,
        kind="calculation",
        command_word="prepare",
        topic_id="partnerships",
        prompt="Prepare the verified capital account.",
        mark_scheme=[point.text],
        structured_mark_scheme=[point],
        assessment_objectives={"AO2": 1},
        intended_demand="low",
        expected_minutes=1.5,
        authoring_context={
            "preserve_prompt": True,
            "preserve_mark_scheme": True,
        },
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(id="case", title="Partnership", questions=[question]),
        topic=type(
            "Topic",
            (),
            {"id": "partnerships", "title": "Partnerships", "points": []},
        )(),
    )
    calls: list[str] = []

    def record_calls(*_args, **_kwargs):
        calls.append("solve")
        return CanonicalSolution(
            item_id="verified",
            answer="Balance",
            steps=["calculate the balance"],
            mark_points=[point.text],
            assessment_objectives={"AO2": 1},
        )

    monkeypatch.setattr(
        "Backend.Core.ai_assessment._independently_validate_candidate",
        record_calls,
    )

    def review_batch(*_args, **_kwargs):
        calls.append("review")
        return {task.id: ReviewResult(approved=True)}

    monkeypatch.setattr(
        "Backend.Core.ai_assessment._review_batch",
        review_batch,
    )

    def review_difficulty(*_args, **_kwargs):
        calls.append("difficulty")
        return DifficultyReviewResult(
            approved=True,
            estimated_demand="low",
            reasoning_steps=2,
            tariff_fit=True,
            command_word_fit=True,
            context_fit=True,
            profile_fit=True,
            observed_cognitive_operations=["apply", "transform", "contextualise"],
        )

    monkeypatch.setattr(
        "Backend.Core.ai_assessment.require_difficulty_review",
        review_difficulty,
    )

    class Client(OfflineAssessmentClient):
        provider = "ollama"
        model = "test"

        def generate_json(self, _prompt: str) -> dict[str, object]:
            raise AssertionError("locked contracts must not be re-authored")

    class Checkpoint:
        saved: GeneratedQuestion | None = None

        def load_item(self, _key: str) -> GeneratedQuestion | None:
            return None

        def save_item(self, _key: str, value: GeneratedQuestion) -> None:
            self.saved = value

    checkpoint = Checkpoint()
    result = _generate_batch(
        [task],
        client=Client(),
        subject="accounting",
        seed=1,
        policy=GenerationPolicy(
            require_independent_solution=True,
            require_difficulty_review=True,
        ),
        progress=None,
        checkpoint_store=checkpoint,  # type: ignore[arg-type]
        demand_profile=_demand_profile(),
    )

    reviewed = result[task.key]
    assert calls == ["solve", "review", "difficulty"]
    assert reviewed.prompt == question.prompt
    assert reviewed.mark_scheme == question.mark_scheme
    assert reviewed.provenance == "verified-contract-reviewed"
    assert reviewed.authoring_context["difficulty_evidence"]["approved"] is True
    assert checkpoint.saved == reviewed


def test_locked_contract_cannot_skip_editor_rejection_when_difficulty_is_disabled() -> (
    None
):
    point = MarkSchemePoint(
        text="Correct economic answer.", marks=1, assessment_objective="AO1"
    )
    question = GeneratedQuestion(
        rule_id="q1",
        number="1",
        marks=1,
        kind="multiple_choice",
        command_word="Select",
        topic_id="economics",
        prompt="Select the outcome.",
        mark_scheme=[point.text],
        structured_mark_scheme=[point],
        choices=[point.text, "Other", "Third", "Fourth"],
        correct_choice=0,
        assessment_objectives={"AO1": 1},
        authoring_context={"preserve_prompt": True, "preserve_mark_scheme": True},
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(id="case", title="Case", questions=[question]),
        topic=type("Topic", (), {"title": "Economics", "points": []})(),
    )

    class Editor(OfflineAssessmentClient):
        def generate_json(self, prompt):
            assert "REVIEW_DATA=" in prompt
            return {
                "reviews": [
                    {
                        "id": task.id,
                        "approved": False,
                        "factual_issues": [],
                        "marking_issues": [],
                        "source_issues": [],
                        "difficulty_issues": [],
                        "ambiguity_issues": ["Two options are correct."],
                    }
                ]
            }

    with pytest.raises(RuntimeError, match="Two options are correct"):
        _generate_batch(
            [task],
            client=Editor(),
            subject="Economics",
            seed=1,
            policy=GenerationPolicy(),
            progress=None,
        )


def test_rejected_second_item_does_not_regenerate_accepted_first_item() -> None:
    first = GeneratedQuestion(
        rule_id="q1",
        number="1",
        marks=1,
        kind="explain",
        command_word="explain",
        topic_id="topic",
        prompt="Explain how a cost change affects profit.",
        mark_scheme=["Higher costs reduce profit, other things being equal."],
        assessment_objectives={"AO1": 1},
    )
    second = first.model_copy(
        update={
            "rule_id": "q2",
            "number": "2",
            "prompt": "Explain how an exchange-rate change affects imports.",
        }
    )
    option = GeneratedOption(
        id="option",
        title="Case study",
        questions=[first, second],
    )
    topic = type(
        "Topic",
        (),
        {"id": "topic", "title": "Applied economics", "points": []},
    )()
    tasks = [
        _Task(key=(0, 0, 0), question=first, option=option, topic=topic),
        _Task(key=(0, 0, 1), question=second, option=option, topic=topic),
    ]

    class ScriptedClient:
        provider = "ollama"
        model = "test"
        supports_parallel_generation = False

        def __init__(self) -> None:
            self.responses = iter(
                [
                    _question_response(
                        "0/0/0",
                        "Explain why higher costs can reduce a firm's profit.",
                    ),
                    _review_response("0/0/0", approved=True),
                    _question_response(
                        "0/0/1",
                        "Explain why a tariff always lowers import prices.",
                    ),
                    _review_response(
                        "0/0/1",
                        approved=False,
                        factual_issues=["The exchange-rate direction is reversed."],
                    ),
                    _question_response(
                        "0/0/1",
                        "Explain why a tariff can raise import prices.",
                    ),
                    _review_response("0/0/1", approved=True),
                ]
            )

        def generate_json(self, _prompt: str) -> dict[str, object]:
            response = next(self.responses)
            assert isinstance(response, dict)
            return response

    generated = _generate_batch(
        tasks,
        client=ScriptedClient(),
        subject="Economics",
        seed=1,
        policy=GenerationPolicy(attempts=2),
        progress=None,
    )

    assert generated[tasks[0].key].prompt == (
        "Explain why higher costs can reduce a firm's profit."
    )
    assert generated[tasks[1].key].prompt == (
        "Explain why a tariff can raise import prices."
    )


def test_repair_prompt_targets_the_rejected_item_and_issues() -> None:
    question = GeneratedQuestion(
        rule_id="q1",
        number="1",
        marks=1,
        kind="explain",
        command_word="explain",
        topic_id="topic",
        prompt="Explain how exchange rates affect imports.",
        mark_scheme=["Credit a correct relationship."],
        assessment_objectives={"AO1": 1},
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(id="option", title="Option", questions=[question]),
        topic=type(
            "Topic",
            (),
            {"id": "topic", "title": "Exchange rates", "points": []},
        )(),
    )
    candidate = question.model_copy(
        update={"prompt": "Explain why appreciation raises import costs."}
    )

    prompt = _repair_prompt(
        task,
        candidate,
        ReviewResult(
            approved=False,
            factual_issues=["The exchange-rate direction is reversed."],
        ),
        subject="Economics",
        seed=1,
        attempt=2,
    )

    assert "The exchange-rate direction is reversed." in prompt
    assert '"id": "0/0/0"' in prompt
    assert "other paper items" not in prompt.casefold()


@pytest.mark.parametrize("second_failure", ["invalid draft", "wrong key"])
def test_retry_uses_current_failure_not_stale_review(second_failure) -> None:
    question = GeneratedQuestion(
        rule_id="bookkeeping",
        number="1",
        marks=1,
        kind="multiple_choice",
        command_word="select",
        topic_id="accounting",
        prompt="Which book of prime entry records credit purchases of inventory?",
        mark_scheme=["Purchases journal"],
        choices=["Purchases journal", "Sales journal", "Cash book", "General journal"],
        correct_choice=0,
        assessment_objectives={"AO1": 1},
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(
            id="section-a", title="Accounting", questions=[question]
        ),
        topic=type("Topic", (), {"id": "accounting", "title": "Bookkeeping"})(),
    )
    choices = ["Cash book", "Returns journal", "Purchases journal", "Sales journal"]
    authoring = []

    class Client(OfflineAssessmentClient):
        def generate_request(self, request):
            if request.operation == "authoring":
                authoring.append(request.prompt)
                options, key = choices, 2
                if len(authoring) == 2:
                    assert "\nREPAIR_DATA=" in request.prompt
                    assert "Clarify the purchase context." in request.prompt
                    if second_failure == "invalid draft":
                        options = []
                    else:
                        key = 0
                if len(authoring) == 3:
                    assert "\nREPAIR_DATA=" not in request.prompt
                    assert "Clarify the purchase context." not in request.prompt
                    rejection = (
                        "four unique choices"
                        if second_failure == "invalid draft"
                        else "independent answer disagrees"
                    )
                    assert rejection in request.prompt
                return {
                    "questions": [
                        {
                            "id": task.id,
                            "prompt": "A shop receives an invoice for stock bought on account. Where is it first entered?",
                            "choices": options,
                            "correct_choice": key,
                            "mark_scheme": [
                                {
                                    "text": choices[key],
                                    "marks": 1,
                                    "credit_type": "answer",
                                    "assessment_objective": "AO1",
                                }
                            ],
                        }
                    ]
                }
            if request.operation == "solver":
                return complete_solver_response(
                    {
                        "answer": "Purchases journal",
                        "steps": ["These are inventory purchases on credit."],
                        "mark_points": ["Purchases journal"],
                        "has_single_valid_choice": True,
                    }
                )
            assert request.operation == "batch_review"
            approved = len(authoring) == 3
            review = ReviewResult(
                approved=approved,
                ambiguity_issues=[] if approved else ["Clarify the purchase context."],
            )
            return {"reviews": [{"id": task.id, **review.model_dump()}]}

    candidate = _generate_item_transaction(
        task,
        client=Client(),
        subject="Accounting",
        seed=1,
        policy=GenerationPolicy(attempts=3, require_independent_solution=True),
        progress=None,
        accepted_prompts=[],
    )
    assert len(authoring) == 3
    assert candidate.correct_choice == 2


def _question_response(item_id: str, prompt: str) -> dict[str, object]:
    return {
        "questions": [
            {
                "id": item_id,
                "prompt": prompt,
                "mark_scheme": [
                    {
                        "text": (
                            "The stated change affects the outcome through a "
                            "relevant causal relationship."
                        ),
                        "marks": 1,
                        "assessment_objective": "AO1",
                    }
                ],
            }
        ]
    }


def _review_response(
    item_id: str,
    *,
    approved: bool,
    factual_issues: list[str] | None = None,
) -> dict[str, object]:
    return {
        "reviews": [
            {
                "id": item_id,
                "approved": approved,
                "factual_issues": factual_issues or [],
                "marking_issues": [],
                "source_issues": [],
                "difficulty_issues": [],
                "ambiguity_issues": [],
            }
        ]
    }


@pytest.mark.parametrize("provider", ["openai", "anthropic"])
@pytest.mark.parametrize("case", ["valid", "duplicate", "missing_checks"])
def test_hosted_assessment_review_requires_one_complete_row_per_question(
    monkeypatch: pytest.MonkeyPatch, provider: str, case: str
) -> None:
    question = GeneratedQuestion(
        rule_id="costs",
        number="1",
        marks=1,
        kind="explain",
        command_word="explain",
        topic_id="costs",
        prompt="Explain how higher costs affect profit.",
        mark_scheme=["Higher costs reduce profit, other things equal."],
        assessment_objectives={"AO1": 1},
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(id="case", title="Costs", questions=[question]),
        topic=type("Topic", (), {"id": "costs", "title": "Costs", "points": []})(),
    )
    reviews = _review_response("0/0/0", approved=True)["reviews"]
    assert isinstance(reviews, list)
    if case == "duplicate":
        denial = _review_response(
            "0/0/0", approved=False, factual_issues=["Direction is wrong."]
        )["reviews"]
        assert isinstance(denial, list)
        reviews = [*denial, *reviews]
    elif case == "missing_checks":
        reviews = [{"id": "0/0/0", "approved": True}]
    content = json.dumps({"reviews": reviews})
    envelope = (
        {
            "status": "completed",
            "output": [
                {
                    "type": "message",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": content}],
                }
            ],
        }
        if provider == "openai"
        else {"stop_reason": "end_turn", "content": [{"type": "text", "text": content}]}
    )
    monkeypatch.setattr(
        "Backend.Core.providers.urllib_request",
        lambda *_args, **_kwargs: io.BytesIO(json.dumps(envelope).encode()),
    )
    client = HostedLLMClient(provider=provider, model="fixture", api_key="test-only")

    if case == "duplicate":
        with pytest.raises(ValueError, match="one review per requested question"):
            _review_batch([task], [question], client=client, subject="Economics")
    elif case == "missing_checks":
        with pytest.raises(ValueError, match="missing required checks"):
            _review_batch([task], [question], client=client, subject="Economics")
    else:
        result = _review_batch([task], [question], client=client, subject="Economics")
        assert result["0/0/0"].approved


def _difficulty_response(
    *,
    approved: bool,
    demand: str,
    steps: int,
    issues: list[str] | None = None,
) -> dict[str, object]:
    return {
        "approved": approved,
        "estimated_demand": demand,
        "reasoning_steps": steps,
        "tariff_fit": approved,
        "command_word_fit": approved,
        "context_fit": True,
        "profile_fit": approved,
        "observed_cognitive_operations": [
            "retrieve",
            "apply",
            "transform",
            "explain",
            "contextualise",
            "analyse",
            "integrate",
            "judge",
        ],
        "cognitive_operations_fit": approved,
        "reasoning_range_fit": approved,
        "shortcut_resistant": approved,
        "timing_fit": approved,
        "scaffolding_fit": approved,
        "estimated_minutes": 1.2,
        "issues": issues or [],
    }


def test_review_prompt_uses_structured_semantics_not_withheld_draft_prose() -> None:
    question = GeneratedQuestion(
        rule_id="q1",
        number="1",
        marks=4,
        kind="explain",
        command_word="explain",
        topic_id="topic",
        prompt="Explain the forbidden planning sentence about contestability.",
        mark_scheme=["Credit valid analysis."],
        assessment_objectives={"AO1": 1, "AO2": 1, "AO3": 2},
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(id="option", title="Case study", questions=[question]),
        topic=type(
            "Topic",
            (),
            {"title": "Market structures", "points": ["Contestable markets"]},
        )(),
    )
    candidate = question.model_copy(
        update={"prompt": "Explain how contestability can influence a market."}
    )

    prompt = _review_prompt([task], [candidate], subject="Economics")

    assert '"required_task_terms": [' in prompt
    assert "forbidden planning sentence about contestability" not in prompt.casefold()


def test_review_prompt_labels_multiple_choice_keys_without_index_ambiguity() -> None:
    choices = ["First", "Second", "Third", "Fourth"]
    question = GeneratedQuestion(
        rule_id="q1",
        number="1",
        marks=1,
        kind="multiple_choice",
        command_word="Select",
        topic_id="economics",
        prompt="Select the correct outcome.",
        mark_scheme=[choices[3]],
        choices=choices,
        correct_choice=3,
        assessment_objectives={"AO1": 1},
    )
    task = _Task(
        key=(0, 0, 0),
        question=question,
        option=GeneratedOption(id="option", title="Option", questions=[question]),
        topic=type("Topic", (), {"title": "Economics", "points": []})(),
    )

    solution = CanonicalSolution(
        item_id="q1",
        answer="Fourth",
        steps=["Independent derivation"],
        solution_source="deterministic",
        verified_scope="selected-response",
    )
    prompt = _review_prompt(
        [task], [question], subject="Economics", canonical_solutions={task.id: solution}
    )

    assert '"correct_choice_label": "D: Fourth"' in prompt
    assert '"correct_choice_index_convention": "zero-based"' in prompt
    assert '"protected_numeric_tokens": []' in prompt
    assert "do not compare the candidate against withheld draft prose" in prompt
    import json

    payload = json.loads(prompt.split("REVIEW_DATA=", 1)[1])[0]
    assert payload["independent_solution"]["answer"] == "Fourth"
    assert payload["independent_solution"]["steps"] == ["Independent derivation"]


@pytest.mark.parametrize(
    "contract",
    [
        {},
        selected_response_contract(
            "index_percentage_increase",
            inputs={"base": Decimal(176), "rate": Decimal(15)},
        ),
    ],
)
def test_selected_response_still_requires_editorial_review(contract) -> None:
    question = GeneratedQuestion(
        rule_id="q1",
        number="1",
        marks=1,
        kind="multiple_choice",
        command_word="Select",
        topic_id="economics",
        prompt="Select the checked result.",
        mark_scheme=["12"],
        choices=["12", "10", "8", "6"],
        correct_choice=0,
        assessment_objectives={"AO1": 1},
        authoring_context={"selected_response_contract": contract},
    )

    assert _requires_model_review(question, GenerationPolicy())
    assert not _requires_model_review(
        question, GenerationPolicy(require_model_review=False)
    )
    assert _requires_model_review(
        question.model_copy(update={"authoring_context": {}}), GenerationPolicy()
    )


def test_points_scheme_prompt_requires_enough_distinct_awarded_rows() -> None:
    question = GeneratedQuestion(
        rule_id="q12",
        number="12",
        marks=7,
        kind="explain",
        command_word="explain",
        topic_id="topic",
        prompt="Explain the accounting treatment.",
        mark_scheme=["Credit valid accounting treatment."],
        assessment_objectives={"AO1": 2, "AO2": 2, "AO3": 3},
    )

    entries = _required_awarded_entries(question)
    assert all(isinstance(entry["marks"], int) for entry in entries)

    assert len(entries) == 7
    assert {entry["marks"] for entry in entries} == {1}
    assert [entry["assessment_objective"] for entry in entries].count("AO3") == 3


def test_high_mark_points_scheme_caps_rows_without_losing_ao_marks() -> None:
    question = GeneratedQuestion(
        rule_id="q16",
        number="16",
        marks=12,
        kind="analysis",
        command_word="analyse",
        topic_id="topic",
        prompt="Analyse the accounting decision.",
        mark_scheme=["Credit developed analysis."],
        assessment_objectives={"AO1": 3, "AO2": 3, "AO3": 6},
    )

    entries = _required_awarded_entries(question)
    assert all(isinstance(entry["marks"], int) for entry in entries)

    assert len(entries) == 8
    assert sum(int(str(entry["marks"])) for entry in entries) == 12
    for objective, marks in question.assessment_objectives.items():
        assert (
            sum(
                int(str(entry["marks"]))
                for entry in entries
                if entry["assessment_objective"] == objective
            )
            == marks
        )


def test_levels_scheme_uses_ao_allocations_and_descriptors() -> None:
    question = GeneratedQuestion(
        rule_id="q1",
        number="1",
        marks=12,
        kind="analysis",
        command_word="analyse",
        topic_id="topic",
        prompt="Analyse the decision.",
        mark_scheme=["Levels-based marking."],
        assessment_objectives={"AO1": 3, "AO2": 3, "AO3": 6},
        scheme_mode="levels",
    )
    points = [
        MarkSchemePoint(
            text="Accurate knowledge.",
            marks=3,
            assessment_objective="AO1",
        ),
        MarkSchemePoint(
            text="Applied case evidence.",
            marks=3,
            assessment_objective="AO2",
        ),
        MarkSchemePoint(
            text="Developed chain of reasoning.",
            marks=6,
            assessment_objective="AO3",
        ),
        *[
            MarkSchemePoint(
                text=f"Level {level} descriptor.",
                marks=0,
                credit_type="level",
            )
            for level in range(1, 4)
        ],
    ]

    _validate_mark_points(question, points)


def test_levels_scheme_requires_explicit_descriptors() -> None:
    import pytest

    question = GeneratedQuestion(
        rule_id="q1",
        number="1",
        marks=12,
        kind="analysis",
        command_word="analyse",
        topic_id="topic",
        prompt="Analyse the decision.",
        mark_scheme=["Levels-based marking."],
        assessment_objectives={"AO1": 3, "AO2": 3, "AO3": 6},
        scheme_mode="levels",
    )
    points = [
        MarkSchemePoint(
            text="Knowledge.",
            marks=3,
            assessment_objective="AO1",
        ),
        MarkSchemePoint(
            text="Application.",
            marks=3,
            assessment_objective="AO2",
        ),
        MarkSchemePoint(
            text="Analysis.",
            marks=6,
            assessment_objective="AO3",
        ),
    ]

    with pytest.raises(ValueError, match="level descriptors"):
        _validate_mark_points(question, points)


@pytest.mark.parametrize(
    "text",
    [
        "Indicative content",
        "Award each reason only when it is developed in the business context.",
        "Credit any suitable answer.",
        "Credit balance if the candidate gives the correct value.",
        "Credit is awarded for a correct entry.",
        "Credit is recorded only if the candidate gives the correct total.",
        "Credit sales increase as an alternative.",
        "Credit is used for a correct entry.",
        "Credit is recorded if the calculation is correct.",
        "Credit is entered for any valid method.",
        "Credit is recorded in a ledger account; allow any answer.",
        "Examiner guidance: accept any other reasonable response.",
        "One mark for each accurate, distinct point about sequence, selection and iteration.",
        "One mark for another correct feature of control structures.",
        "1 mark for any valid point about data structures.",
    ],
)
def test_awarded_mark_points_reject_examiner_meta_guidance(text: str) -> None:
    question = GeneratedQuestion(
        rule_id="q1",
        number="1",
        marks=1,
        kind="short_answer",
        command_word="state",
        topic_id="topic",
        prompt="State one valid reason.",
        mark_scheme=["One valid reason."],
        assessment_objectives={"AO1": 1},
    )

    with pytest.raises(ValueError, match="candidate answer content"):
        _validate_mark_points(
            question,
            [
                MarkSchemePoint(
                    text=text,
                    marks=1,
                    assessment_objective="AO1",
                )
            ],
        )


@pytest.mark.parametrize(
    "text",
    [
        "Credit is recorded on the right-hand side of a ledger account.",
        "Credit balances are carried down to the next period.",
        "Credit purchases increase trade payables.",
        "Credit notes are issued to correct an overcharge.",
        "Credit sales are recognised when control passes to the customer.",
    ],
)
def test_awarded_mark_points_accept_credit_as_an_accounting_noun(text: str) -> None:
    question = GeneratedQuestion(
        rule_id="q1",
        number="1",
        marks=1,
        kind="short_answer",
        command_word="state",
        topic_id="bookkeeping",
        prompt="State one bookkeeping fact.",
        mark_scheme=[text],
        assessment_objectives={"AO1": 1},
    )
    _validate_mark_points(
        question,
        [MarkSchemePoint(text=text, marks=1, assessment_objective="AO1")],
    )


def test_levels_scheme_normalises_model_arithmetic_to_blueprint() -> None:
    question = GeneratedQuestion(
        rule_id="q1",
        number="1",
        marks=12,
        kind="analysis",
        command_word="analyse",
        topic_id="topic",
        prompt="Analyse the decision.",
        mark_scheme=["Levels-based marking."],
        assessment_objectives={"AO1": 3, "AO2": 3, "AO3": 6},
        scheme_mode="levels",
    )
    raw = [
        MarkSchemePoint(
            text="Knowledge.",
            marks=1,
            assessment_objective="AO1",
        ),
        MarkSchemePoint(
            text="Application.",
            marks=1,
            assessment_objective="AO2",
        ),
        MarkSchemePoint(
            text="Analysis.",
            marks=1,
            assessment_objective="AO3",
        ),
        *[
            MarkSchemePoint(
                text=f"Level {level}.",
                marks=level,
                credit_type="level",
                assessment_objective="AO3",
            )
            for level in range(1, 4)
        ],
    ]

    normalised = _normalise_level_allocations(question, raw)

    assert [point.marks for point in normalised] == [
        3,
        3,
        6,
        0,
        0,
        0,
        0,
        0,
        0,
    ]
    assert all(is_level_budget(point) for point in normalised if point.marks)
    assert sum(point.marks for point in normalised) == 12
    _validate_mark_points(question, normalised)


def test_levels_scheme_recovers_unlabelled_substantive_ao_content() -> None:
    question = GeneratedQuestion(
        rule_id="q1",
        number="1",
        marks=12,
        kind="analysis",
        command_word="analyse",
        topic_id="topic",
        prompt="Analyse the decision.",
        mark_scheme=["Levels-based marking."],
        assessment_objectives={"AO1": 3, "AO2": 3, "AO3": 6},
        scheme_mode="levels",
    )
    raw = [
        MarkSchemePoint(
            text="Accurate knowledge of the business concept.",
            marks=1,
            assessment_objective="AO1",
        ),
        MarkSchemePoint(
            text="Application to the source evidence and business context.",
            marks=1,
            assessment_objective="AO2",
        ),
        MarkSchemePoint(
            text=(
                "A developed causal chain showing the effect on costs and "
                "therefore the consequence for profit."
            ),
            marks=0,
            assessment_objective=None,
        ),
        MarkSchemePoint(
            text="Additional acceptable indicative content.",
            marks=2,
            assessment_objective="AO2",
        ),
        *[
            MarkSchemePoint(
                text=f"Level {level}.",
                marks=level,
                credit_type="level",
                assessment_objective="AO3",
            )
            for level in range(1, 4)
        ],
    ]

    normalised = _normalise_level_allocations(question, raw)

    awarded = [point for point in normalised if point.marks]
    assert [(point.assessment_objective, point.marks) for point in awarded] == [
        ("AO1", 3),
        ("AO2", 3),
        ("AO3", 6),
    ]
    assert (
        next(
            point for point in normalised if point.text.startswith("Additional")
        ).credit_type
        == "guidance"
    )
    _validate_mark_points(question, normalised)


def test_levels_scheme_adds_missing_objective_rubric_row() -> None:
    question = GeneratedQuestion(
        rule_id="q1",
        number="1",
        marks=12,
        kind="analysis",
        command_word="analyse",
        topic_id="topic",
        prompt="Analyse the decision.",
        mark_scheme=["Levels-based marking."],
        assessment_objectives={"AO1": 3, "AO2": 3, "AO3": 6},
        scheme_mode="levels",
    )
    raw = [
        MarkSchemePoint(
            text="Accurate understanding of the concept.",
            marks=1,
            assessment_objective="AO1",
        ),
        MarkSchemePoint(
            text="Application to the source evidence.",
            marks=1,
            assessment_objective="AO2",
        ),
        *[
            MarkSchemePoint(
                text=f"Level {level}.",
                marks=level,
                credit_type="level",
                assessment_objective="AO3",
            )
            for level in range(1, 4)
        ],
    ]

    normalised = _normalise_level_allocations(question, raw)

    assert [point.assessment_objective for point in normalised[:3]] == [
        "AO1",
        "AO2",
        "AO3",
    ]
    assert "allocation within the levels grid" in normalised[2].text
    assert [point.marks for point in normalised[:3]] == [3, 3, 6]
    assert any(point.alternatives for point in normalised)
    assert any(point.do_not_accept for point in normalised)
    _validate_mark_points(question, normalised)


def test_levels_scheme_preserves_late_indicative_credit_and_limits() -> None:
    question = GeneratedQuestion(
        rule_id="q1",
        number="1",
        marks=25,
        kind="evaluate",
        command_word="evaluate",
        topic_id="topic",
        prompt="Evaluate the decision.",
        mark_scheme=["Levels-based marking"],
        assessment_objectives={"AO2": 5, "AO3": 20},
        scheme_mode="levels",
    )
    level_rows = [
        MarkSchemePoint(text=f"Band {index}", marks=0, credit_type="level")
        for index in range(6)
    ]
    indicative = [
        MarkSchemePoint(
            text=f"Specific criterion {index}", marks=1, assessment_objective="AO3"
        )
        for index in range(4)
    ]
    indicative[-1] = indicative[-1].model_copy(
        update={
            "alternatives": ["Use a comparison of the two supplied estimates."],
            "do_not_accept": ["A bare assertion about the final outcome."],
            "depends_on": ["A supported comparison of the evidence."],
        }
    )
    normalised = _normalise_level_allocations(question, [*level_rows, *indicative])
    _validate_mark_points(question, normalised)
    final = normalised[-1]
    assert final.credit_type == "guidance"
    assert final.marks == 0
    assert final.text == indicative[-1].text
    assert final.alternatives == indicative[-1].alternatives
    assert final.do_not_accept == indicative[-1].do_not_accept
    assert final.depends_on == indicative[-1].depends_on

    extra = [
        MarkSchemePoint(text=f"Excess criterion {i}", marks=0, credit_type="guidance")
        for i in range(5)
    ]
    over_budget = _normalise_level_allocations(
        question, [*level_rows, *indicative, *extra]
    )
    with pytest.raises(ValueError, match="excessive zero-mark guidance"):
        _validate_mark_points(question, over_budget)
