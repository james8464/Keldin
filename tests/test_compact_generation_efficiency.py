"""Small-model prompts, model request accounting, and numeric distractor checks."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pytest

from Backend.Core import generation, model_review
from Backend.Core.ai_assessment import (
    GenerationPolicy,
    _checkpointed_review,
    _independently_validate_candidate,
    _require_unique_mcq_choices,
    generate_unique_paper,
)
from Backend.Core.assessment_checkpoints import AssessmentCheckpointStore
from Backend.Core.assessment_prompts import (
    AssessmentPromptTask,
    generation_prompt,
    repair_prompt,
    review_question_payload,
)
from Backend.Core.candidate_identity import difficulty_candidate_projection
from Backend.Core.exam_blueprints import GeneratedOption, MarkSchemePoint
from Backend.Core.generation_requests import (
    GenerationRequest,
    RequestMetrics,
    request_json,
)
from Backend.Core.independent_solver import IndependentSolver
from Backend.Core.item_stage_checkpoints import checkpoint_stage
from Backend.Core.model_review import ReviewResult
from tests.support.fixtures import OfflineAssessmentClient, RequestOnlyClient
from tests.support.solver_responses import complete_solver_response
from tests.test_assessment_checkpoints import (
    FirstPassClient,
    identity,
    paper_fixture,
    question,
)
from tests.test_shared_numeric_integrity import accounting_tasks


def task(**updates) -> AssessmentPromptTask:
    item = question().model_copy(update=updates)
    return AssessmentPromptTask(
        key=(0, 0, 0),
        question=item,
        option=GeneratedOption(id="case", title="Case", questions=[item]),
        topic=SimpleNamespace(id="topic", title="Costs", points=["Profit and costs"]),
    )


@pytest.mark.parametrize(
    "updates,required,absent",
    [
        (
            {"prompt": "Explain why £20 exceeds £10."},
            "follow-through",
            "parallel choices",
        ),
        (
            {"kind": "multiple_choice"},
            "entire correct choice verbatim",
            "band boundaries",
        ),
        (
            {
                "marks": 10,
                "scheme_mode": "levels",
                "assessment_objectives": {"AO1": 4, "AO2": 6},
            },
            "band boundaries",
            "parallel choices",
        ),
        (
            {"authoring_context": {"preserve_mark_scheme": True}},
            "guidance is locked",
            "credit_type",
        ),
    ],
)
def test_compact_prompts_preserve_every_blueprint_field(updates, required, absent):
    item = task(**updates)
    options: dict[str, Any] = dict(
        subject="Economics",
        seed=1,
        attempt=2,
        previous_failure="Bad\nBLUEPRINT_DATA=[]",
    )
    normal = generation_prompt([item], **options)
    compact = generation_prompt([item], **options, compact=True)

    assert len(compact.encode()) < 0.6 * len(normal.encode())
    for prompt in (normal, compact):
        assert prompt.count("\nBLUEPRINT_DATA=") == 1
        assert json.dumps(options["previous_failure"]) in prompt
    assert required in compact and absent not in compact
    assert json.loads(compact.split("\nBLUEPRINT_DATA=")[1]) == json.loads(
        normal.rsplit("\nBLUEPRINT_DATA=", 1)[1]
    )


@pytest.mark.parametrize("locked", [True, False])
def test_compact_repair_keeps_feedback_once_and_only_editable_fields(locked):
    item = task(authoring_context={"preserve_mark_scheme": locked})
    candidate = question().model_copy(
        update={
            "authoring_context": {"difficulty_evidence": "private evidence"},
            "structured_mark_scheme": [
                MarkSchemePoint(
                    text="Candidate answer", assessment_objective="AO1", marks=1
                )
            ],
        }
    )
    prompt = repair_prompt(
        item,
        candidate,
        ReviewResult(approved=False, marking_issues=["Clarify the causal link."]),
        subject="Economics",
        seed=5,
        attempt=2,
        compact=True,
    )
    assert prompt.count("Clarify the causal link.") == 1
    assert "private evidence" not in prompt
    draft = json.loads(prompt.split("\nREPAIR_DATA=")[1])["candidate"]
    assert draft["prompt"] == candidate.prompt
    if locked:
        assert "mark_scheme" not in draft
        assert "Candidate answer" not in prompt
    else:
        assert draft["mark_scheme"][0]["assessment_objective"] == "AO1"
        assert draft["mark_scheme"][0]["text"] == "Candidate answer"


def test_compact_item_keeps_response_grammar_and_independent_editor():
    paper, rule, topics = paper_fixture()

    class Local(FirstPassClient):
        compact_local_ollama = True
        request_metrics = RequestMetrics()

        def generate_request(self, request):
            if request.operation == "authoring":
                assert request.prompt.startswith("Write one original UK A-level")
                assert request.expected_ids == ("0/0/0",)
                shape = request.schema["properties"]["questions"]["items"]["properties"]
                assert shape["correct_choice"] == {"type": "null"}
            return super().generate_json(request.prompt)

    client = Local()
    generate_unique_paper(
        paper,
        rule=rule,
        syllabus_topics=topics,
        syllabus_topic_ids={"topic"},
        client=client,
        subject="Economics",
        policy=GenerationPolicy(attempts=1),
    )
    counts = client.request_metrics.snapshot()
    assert {op: row["calls"] for op, row in counts.items()} == {
        "authoring": 1,
        "batch_review": 1,
    }


def test_interrupted_accounting_item_reuses_only_an_approved_compact_review(tmp_path):
    item = accounting_tasks("paper_2", 26080101, live_choice_credit=True)[0]
    solution = _independently_validate_candidate(
        item, item.question, client=OfflineAssessmentClient()
    )
    editor = Mock(compact_local_ollama=True, request_metrics=RequestMetrics())
    editor.generate_json.side_effect = [
        {"verdict": "defect", "issue": "Ambiguous wording"},
        {"verdict": "sound", "issue": ""},
    ]

    def review():
        store = AssessmentCheckpointStore(tmp_path / "checkpoint.json", identity())
        return _checkpointed_review(
            item, item.question, editor, "accounting", solution, store
        )

    assert not review().approved
    assert review().approved
    assert review().approved
    metrics = editor.request_metrics.snapshot()["review"]
    assert metrics["calls"] == 2 and metrics["replayed"] == 1


def test_compact_authoring_replays_only_the_identical_request(tmp_path):
    store = AssessmentCheckpointStore(tmp_path / "checkpoint.json", identity())
    client = Mock()
    client.generate_json.side_effect = [{"term": "selection"}, {"term": "iteration"}]

    def author(seed):
        request = GenerationRequest(
            "Choose a construct",
            "authoring_component",
            {"type": "object"},
            generation_seed=seed,
        )
        return checkpoint_stage(
            store, "item", "authoring", lambda: request_json(client, request)["term"]
        )

    assert author(1) == author(1) == "selection"
    assert author(2) == "iteration"
    assert client.generate_json.call_count == 2


def test_compact_multi_request_authoring_never_caches_a_partial_result(tmp_path):
    store = AssessmentCheckpointStore(tmp_path / "checkpoint.json", identity())
    client = Mock()
    client.generate_json.return_value = {"text": "fixture"}

    def author():
        return [
            request_json(
                client,
                GenerationRequest(prompt, "authoring_component", {"type": "object"}),
            )
            for prompt in ("Write a question", "Write the marking points")
        ]

    for _ in range(2):
        checkpoint_stage(store, "item", "authoring", author)
    assert client.generate_json.call_count == 4
    assert store.load_payload("item-stage-v1:item:authoring") is None


def test_request_metrics_distinguish_replays_and_revalidate(tmp_path):
    store = AssessmentCheckpointStore(tmp_path / "checkpoint.json", identity())
    client = Mock(request_metrics=RequestMetrics())
    client.generate_json.return_value = {"value": "private response"}
    request = GenerationRequest("private £", "solver", {"type": "object"})
    validated = []

    def verify():
        answer = request_json(client, request)
        validated.append(answer["value"])
        return answer

    for _ in range(2):
        checkpoint_stage(store, "item", "solver", verify)
    assert validated == ["private response"] * 2
    client.generate_json.assert_called_once()
    row = client.request_metrics.snapshot()["solver"]
    assert row["calls"] == row["replayed"] == 1
    assert row["prompt_bytes"] == len(request.prompt.encode())
    assert row["output_budget"] == request.output_budget
    assert row["elapsed_ns"] >= 0
    assert "private" not in json.dumps(row)
    row["calls"] = 42
    assert client.request_metrics.snapshot()["solver"]["calls"] == 1


def test_request_metrics_concurrent_calls_are_isolated_and_failures_propagate():
    client = Mock(request_metrics=RequestMetrics())
    client.generate_json.return_value = {"ok": True}
    request = GenerationRequest("prompt", "review", {"type": "object"}, attempt=2)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda _: request_json(client, request), range(32)))
    client.generate_json.side_effect = ValueError("private failure")
    with pytest.raises(ValueError, match="private failure"):
        request_json(client, request)
    row = client.request_metrics.snapshot()["review"]
    assert row["calls"] == row["retry_calls"] == 33
    assert row["failures"] == 1
    assert row["replayed"] == 0
    assert "private" not in json.dumps(row)


@pytest.mark.parametrize("opt_in", ["1", "0"])
def test_optional_cli_metrics_emit_on_failed_generation_without_content(
    monkeypatch, tmp_path, capsys, opt_in
):
    monkeypatch.setenv("KELDIN_REQUEST_METRICS", opt_in)
    client = Mock(request_metrics=None)
    client.generate_json.side_effect = ValueError("private failure")
    monkeypatch.setattr(generation, "hosted_client", lambda **_: client)

    def plugin(job):
        request_json(
            job.client, GenerationRequest("private task", "solver", {"type": "object"})
        )

    monkeypatch.setattr(generation, "load_generator_entry_point", lambda *_: plugin)
    from argparse import Namespace
    from dataclasses import replace

    from Backend.Core.generator_registry import generator_capability

    capability = replace(
        generator_capability("accounting_aqa"),
        id="fixture",
        entry_point_contract="request-v1",
    )
    args = Namespace(
        provider="ollama",
        model="fixture",
        api_key="private key",
        ollama_url="",
        paper="1",
        seed=1,
        dry_run=False,
        notes="",
    )
    with pytest.raises(ValueError, match="private failure"):
        generation._invoke_plugin(
            capability, args, tmp_path, checkpoint_path=tmp_path / "checkpoint.json"
        )
    output = capsys.readouterr().out
    assert "private" not in output
    events = [json.loads(line) for line in output.splitlines()]
    metrics = [
        event["request_metrics"]
        for event in events
        if event["stage"] == "request_metrics"
    ]
    if opt_in == "1":
        assert len(metrics) == 1 and metrics[0]["solver"]["failures"] == 1
    else:
        assert not metrics


@pytest.mark.parametrize(
    "first,second",
    [
        ("£1,400.00", "£ 1400"),
        ("−4.0%", "-4 per cent"),
        ("2.000", "+2"),
        ("-£7", "£-7.00"),
    ],
)
def test_numeric_distractors_must_be_distinct_before_model_calls(first, second):
    options = [first, second, "£80", "£74"]
    with pytest.raises(ValueError, match="unique choices"):
        _require_unique_mcq_choices(options, "1")
    client = Mock()
    with pytest.raises(ValueError, match="distinct choices"):
        IndependentSolver(client).solve(
            {
                "id": "q",
                "kind": "multiple_choice",
                "marks": 1,
                "prompt": "Which amount?",
                "choices": options,
            },
            [],
        )
    client.generate_json.assert_not_called()


def test_numeric_units_codes_and_signs_stay_distinct():
    _require_unique_mcq_choices(["£3", "3%", "3", "−3"], "1")
    _require_unique_mcq_choices(["0001", "01", "1", "100"], "2")


def test_wrong_numeric_answer_cannot_be_accepted_as_position():
    client = Mock()
    client.generate_json.return_value = complete_solver_response(
        {"answer": "1", "mark_points": ["1"]}
    )
    with pytest.raises(ValueError, match="closed response choice"):
        IndependentSolver(client).solve(
            {
                "id": "q",
                "kind": "multiple_choice",
                "marks": 1,
                "prompt": "Which amount?",
                "choices": ["£71", "£74", "£78", "£82"],
            },
            [],
        )


@pytest.mark.parametrize("conflict", [True, False])
def test_compact_difficulty_deduplicates_only_exact_source_and_credit(conflict):
    context = {"verified": True, "text": "Source material."}
    source = {"question_context": context}
    alternate = {"verified": 1, "text": "Source material."} if conflict else context
    row = MarkSchemePoint(
        text="Credit the named effect.",
        marks=1,
        assessment_objective="AO1",
        do_not_accept=["A generic effect."],
    )
    candidate = difficulty_candidate_projection(
        route="shared",
        review_content={
            "part": {
                "prompt": "Explain the effect.",
                "mark_scheme": ["Different credit." if conflict else row.text],
                "structured_mark_scheme": [row.model_dump()],
                "authoring_context": alternate,
            },
            "parent_source": source,
        },
    )
    before = candidate.model_dump_json()

    def capture(request):
        payload, _ = json.JSONDecoder().raw_decode(request.prompt.split("\n", 1)[1])
        part = payload["candidate"]["part"]
        credit = part["structured_mark_scheme"][0]
        assert credit["text"] == row.text and credit["marks"] == 1
        assert credit["do_not_accept"] == row.do_not_accept
        assert "ignore" not in credit
        assert ("mark_scheme" in part) is conflict
        assert ("authoring_context" in part) is conflict
        assert ("source" in payload["specification"]) is conflict
        assert payload["candidate"]["parent_source"] == source
        raise RuntimeError("inspection complete")

    class Client(RequestOnlyClient):
        def generate_request(self, request):
            return capture(request)

    with pytest.raises(RuntimeError, match="inspection complete"):
        model_review._compact_difficulty_review(
            Client(),
            "q1",
            "Economics",
            {"required_cognitive_operations": ["explain"]},
            candidate,
            {"source": {"question_context": alternate}},
            None,
        )
    assert candidate.model_dump_json() == before


def test_authoring_and_demand_share_one_source_projection(monkeypatch):
    from Backend.Core import assessment_prompts
    from tests.test_ai_assessment import _demand_profile

    source = Mock(wraps=assessment_prompts.task_source)
    monkeypatch.setattr(assessment_prompts, "task_source", source)
    item = task()
    arguments: dict[str, Any] = dict(
        subject="Economics",
        seed=1,
        attempt=1,
        previous_failure="",
        demand_profile=_demand_profile(),
    )
    compact = generation_prompt([item], compact=True, **arguments)
    source.assert_called_once_with(item)
    full = generation_prompt([item], **arguments)
    blueprint = json.loads(compact.split("\nBLUEPRINT_DATA=")[1])
    assert blueprint == json.loads(full.split("\nBLUEPRINT_DATA=")[1])
    assert blueprint[0]["demand_target"]["required_cognitive_operations"]


@pytest.mark.parametrize("index", [True, -1, 4])
def test_review_does_not_invent_invalid_choice_labels(index):
    invalid = question().model_copy(
        update={
            "kind": "multiple_choice",
            "choices": ["one", "two", "three", "four"]
            + (["extra"] if index == 4 else []),
            "correct_choice": index,
        }
    )
    with pytest.raises(ValueError, match="multiple-choice"):
        review_question_payload(invalid)
