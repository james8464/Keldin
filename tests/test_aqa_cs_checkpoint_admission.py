"""AQA admission follows its existing exact part-prompt duplicate rule."""

from __future__ import annotations

import hashlib
import re
import threading
from pathlib import Path
from typing import Any

import pytest
from cspapergen import ollama_client as subject
from cspapergen.generator import build_paper1_blueprint, build_paper2_blueprint
from cspapergen.syllabus import load_syllabus
from cspapergen.validation import validate_blueprint
from jsonschema import Draft202012Validator

from Backend.Core.assessment_checkpoints import (
    AssessmentCheckpointStore,
    DeferredCheckpoints,
    identity_for_blueprint,
)
from Backend.Core.computer_science_authoring import reviewed_question_metadata
from Backend.Core.events import GenerationUpdate
from Backend.Core.generation_diagnostics import GenerationEvidenceError
from Backend.Core.model_review import ReviewResult
from Backend.Core.whole_paper_review import PaperFinding

COMMON = "Explain the technical and legal considerations relevant to the organisation."
STEM = "An organisation is planning changes to its services."
FIRST, SECOND, LATE = 5, 8, 10


def test_paper1_locked_review_finding_retains_evidence_for_the_user():
    blueprint, _ = build_paper1_blueprint(load_syllabus(), seed=270248)
    part = blueprint.questions[4].parts[0]
    finding = PaperFinding(
        kind="credit_mismatch",
        target_id="1@questions.4.parts.0",
        peer_id="1@questions.4.parts.0",
        target_quote=part.prompt,
        peer_quote=part.marking.points[0],
        reason="Reviewer reported a mismatch.",
    )
    with pytest.raises(
        GenerationEvidenceError, match="fixed AQA question 05"
    ) as caught:
        subject.check_aqa_cs_paper_finding(blueprint, "1", finding)
    assert caught.value.details["finding"] == finding.model_dump(mode="json")
    subject.check_aqa_cs_paper_finding(blueprint, "2", finding)


def test_whole_paper_repair_rechecks_only_the_flagged_aqa_question(monkeypatch):
    _, paper, syllabus = fixture()
    original = paper.questions[0]
    replacement = original.model_copy(update={"stem": f"New scenario. {original.stem}"})
    item_id = "2@questions.0.parts.0"
    findings = (
        PaperFinding(
            kind="credit_mismatch",
            target_id=item_id,
            peer_id=item_id,
            target_quote="Explain this method.",
            peer_quote="Use the supplied evidence.",
            reason="The credit requires a detail the question does not ask for.",
        ),
    )

    def improve(_client, selected, _syllabus, **options):
        assert selected.questions == [original]
        assert findings[0].peer_quote in options["repair_feedback"]
        return selected.model_copy(update={"questions": [replacement]})

    def review(_client, selected, _syllabus, _progress):
        assert selected.questions == [replacement]
        return selected

    monkeypatch.setattr(subject, "improve_questions_with_ollama", improve)
    monkeypatch.setattr(subject, "review_blueprint_difficulty", review)
    repaired = subject.repair_aqa_cs_question(
        paper, paper, syllabus, "2", object(), None, item_id, findings
    )
    assert repaired.questions == [replacement, paper.questions[1]]


def fixture(numbers=(FIRST, SECOND)):
    assert (
        Path(subject.__file__)
        .resolve()
        .is_relative_to(Path(__file__).resolve().parents[1])
    )
    syllabus = load_syllabus()
    full = build_paper2_blueprint(syllabus, seed=270100)
    selected = [
        q.model_copy(
            update={"parts": q.parts[:1], "style_id": "fixture_late_authoring"}
        )
        if q.number == LATE
        else q.model_copy(update={"style_id": "fixture_first_authoring"})
        if q.number == FIRST
        else q.model_copy(update={"style_id": "fixture_network_authoring"})
        if q.number == SECOND
        else q
        for q in full.questions
        if q.number in numbers
    ]
    assert len(selected) == len(numbers)
    assert all(not subject._uses_review_only_generation(q) for q in selected)
    return full, full.model_copy(update={"questions": selected}), syllabus


class Client:
    model = "owned-aqa-admission-fixture"

    def __init__(self, mode, *, prompts=None, failure=None, admitted=None, before=None):
        self.provider = "openai" if mode == "hosted" else "ollama"
        self.supports_parallel_generation = mode == "hosted"
        self.parallel_generation_workers = 2 if mode == "local" else 1
        self.calls = []
        self.lock = threading.Lock()
        self.prompts = prompts or {}
        self.failure = failure
        self.admitted = admitted
        self.before = before

    def generate_request(self, request):
        match = re.search(r"question-(\d+)", request.prompt)
        number = (
            int(match.group(1))
            if match
            else next(
                number
                for style, number in {
                    "fixture_first_authoring": FIRST,
                    "fixture_network_authoring": SECOND,
                    "fixture_late_authoring": LATE,
                }.items()
                if f"({style})" in request.prompt
            )
        )
        with self.lock:
            self.calls.append((request.operation, number))
        if request.operation == "aqa_cs":
            if self.before is not None:
                self.before(number)
            if self.failure is not None and number == SECOND:
                if self.admitted is not None:
                    assert self.admitted.wait(5)
                raise self.failure
            response: dict[str, Any] = {
                "stem": STEM,
                "parts": [{"label": "1", "prompt": self.prompts.get(number, COMMON)}],
            }
        else:
            assert request.operation == "review"
            response = {
                "approved": True,
                "factual_issues": [],
                "marking_issues": [],
                "source_issues": [],
                "difficulty_issues": [],
                "ambiguity_issues": [],
            }
        Draft202012Validator(request.schema).validate(response)
        return response


def store_for(path, paper, client):
    return AssessmentCheckpointStore(
        path,
        identity_for_blueprint(
            {
                "paper_id": "aqa-pattern",
                "seed": paper.seed,
                "blueprint": paper.model_dump(mode="json"),
            },
            provider=client.provider,
            model=client.model,
            prompt_version="owned-unchanged-admission",
        ),
    )


@pytest.mark.parametrize("mode", ["serial", "local", "hosted"])
@pytest.mark.parametrize("variant", [COMMON, "  " + COMMON.upper() + "  "])
def test_colliding_questions_are_not_both_durable_or_reported_accepted(
    tmp_path, mode, variant
):
    _, paper, syllabus = fixture()
    client = Client(mode, prompts={SECOND: variant})
    store = store_for(tmp_path / "job.json", paper, client)
    store.save_payload("unrelated", {"retained": True})
    events: list[dict[str, Any]] = []
    with pytest.raises(ValueError, match="duplicates another prompt"):
        subject.improve_questions_with_ollama(
            client, paper, syllabus, checkpoint_store=store, progress=events.append
        )
    assert (
        sum(
            store.load_payload(f"question-{q.number}") is not None
            for q in paper.questions
        )
        == 1
    )
    assert store.load_payload("unrelated") == {"retained": True}
    assert (
        len(
            [
                e
                for e in events
                if isinstance(e, str) and e.startswith("Generated and reviewed")
            ]
        )
        <= 1
    )
    accepted = [
        e.completed_units
        for e in events
        if isinstance(e, GenerationUpdate) and e.stage == "checkpoint"
    ]
    assert not accepted or max(accepted) == 1


@pytest.mark.parametrize("mode", ["serial", "local", "hosted"])
def test_legacy_conflict_is_evicted_and_only_refused_question_is_reauthored(
    tmp_path, mode
):
    _, paper, syllabus = fixture()
    client = Client(mode)
    store = store_for(tmp_path / "job.json", paper, client)
    for question in paper.questions:
        candidate = subject._merge_question(
            question, {"stem": STEM, "parts": [{"label": "1", "prompt": COMMON}]}
        )
        subject._validate_ai_question(question, candidate)
        candidate = candidate.model_copy(
            update=reviewed_question_metadata(
                question.model_dump(mode="json"),
                candidate.model_dump(mode="json"),
                ReviewResult(approved=True),
            )
        )
        store.save_payload(
            f"question-{question.number}", candidate.model_dump(mode="json")
        )
    with pytest.raises(ValueError, match="duplicates another prompt"):
        subject.improve_questions_with_ollama(
            client, paper, syllabus, checkpoint_store=store
        )
    assert client.calls == []
    survivors = {
        q.number: store.load_payload(f"question-{q.number}")
        for q in paper.questions
        if store.load_payload(f"question-{q.number}") is not None
    }
    assert len(survivors) == 1
    missing = ({FIRST, SECOND} - survivors.keys()).pop()
    prompt = (
        "Explain how centralised authentication and shared storage benefit a growing business network."
        if missing == FIRST
        else "Explain how an address and subnet mask identify a network."
    )
    repaired = Client(mode, prompts={missing: prompt})
    result = subject.improve_questions_with_ollama(
        repaired, paper, syllabus, checkpoint_store=store
    )
    assert repaired.calls == [("aqa_cs", missing), ("review", missing)]
    assert len(result.questions) == 2
    for number, payload in survivors.items():
        assert store.load_payload(f"question-{number}") == payload


@pytest.mark.parametrize("mode", ["serial", "local", "hosted"])
@pytest.mark.parametrize("error", [RuntimeError, KeyboardInterrupt])
def test_earlier_question_survives_later_failure_or_cancellation(tmp_path, mode, error):
    _, paper, syllabus = fixture()
    admitted = threading.Event()
    client = Client(mode, failure=error("controlled stop"), admitted=admitted)
    store = store_for(tmp_path / "job.json", paper, client)

    def progress(event):
        if (isinstance(event, GenerationUpdate) and event.stage == "checkpoint") or (
            isinstance(event, str)
            and event.startswith("Generated and reviewed question")
        ):
            admitted.set()

    with pytest.raises(error, match="controlled stop"):
        subject.improve_questions_with_ollama(
            client, paper, syllabus, checkpoint_store=store, progress=progress
        )
    assert store.load_payload(f"question-{FIRST}") is not None
    assert store.load_payload(f"question-{SECOND}") is None


def test_nearby_but_unequal_part_prompts_keep_existing_exact_predicate(tmp_path):
    _, paper, syllabus = fixture()
    client = Client("serial", prompts={SECOND: COMMON.removesuffix(".") + " clearly."})
    store = store_for(tmp_path / "job.json", paper, client)
    result = subject.improve_questions_with_ollama(
        client, paper, syllabus, checkpoint_store=store
    )
    assert len(result.questions) == 2


def test_actual_complete_blueprint_rejects_case_and_space_only_duplicates():
    full, paper, syllabus = fixture()
    replacements = {
        q.number: q.model_copy(
            update={
                "parts": [
                    q.parts[0].model_copy(
                        update={
                            "prompt": COMMON
                            if q.number == FIRST
                            else "  " + COMMON.upper() + "  "
                        }
                    )
                ]
            }
        )
        for q in paper.questions
    }
    candidate = full.model_copy(
        update={"questions": [replacements.get(q.number, q) for q in full.questions]}
    )
    with pytest.raises(ValueError, match="duplicates another prompt"):
        validate_blueprint(candidate, syllabus)


def test_late_hosted_question_stays_deferred_after_another_question_fails(
    tmp_path, monkeypatch
):
    _, paper, syllabus = fixture((FIRST, SECOND, LATE))
    late_started, release_late, late_staged = (
        threading.Event(),
        threading.Event(),
        threading.Event(),
    )
    admitted = threading.Event()
    caller = threading.get_ident()

    def before(number):
        if number == LATE:
            late_started.set()
            assert release_late.wait(5)
        elif number == FIRST:
            assert late_started.wait(5)

    client = Client(
        "hosted",
        failure=RuntimeError("controlled stop"),
        admitted=admitted,
        before=before,
    )
    store = store_for(tmp_path / "job.json", paper, client)
    original_write = store.save_payload
    original_stage = DeferredCheckpoints.save_payload
    writes = []

    def record_write(key, payload):
        writes.append(threading.get_ident())
        original_write(key, payload)

    def observe_stage(deferred, key, payload):
        original_stage(deferred, key, payload)
        if key == f"question-{LATE}":
            late_staged.set()

    monkeypatch.setattr(store, "save_payload", record_write)
    monkeypatch.setattr(DeferredCheckpoints, "save_payload", observe_stage)

    def progress(event):
        if isinstance(event, str) and event.startswith(
            "Generated and reviewed question"
        ):
            admitted.set()

    try:
        with pytest.raises(RuntimeError, match="controlled stop"):
            subject.improve_questions_with_ollama(
                client, paper, syllabus, checkpoint_store=store, progress=progress
            )
        before_release = hashlib.sha256(store.path.read_bytes()).hexdigest()
    finally:
        release_late.set()
        assert late_staged.wait(5)
    assert hashlib.sha256(store.path.read_bytes()).hexdigest() == before_release
    assert store.load_payload(f"question-{FIRST}") is not None
    assert store.load_payload(f"question-{SECOND}") is None
    assert store.load_payload(f"question-{LATE}") is None
    assert writes == [caller]


@pytest.mark.parametrize("resume", [False, True])
def test_compact_demand_veto_stops_before_next_question(tmp_path, monkeypatch, resume):
    from cspapergen.cli import ADAPTER

    syllabus = load_syllabus()
    full, _ = build_paper1_blueprint(syllabus, seed=26080108)
    paper = full.model_copy(update={"questions": full.questions[:2]})
    assert all(subject._uses_review_only_generation(q) for q in paper.questions)
    calls = []

    def content(client, question, *args):
        calls.append(("content", question.number))
        return ReviewResult(approved=True)

    def demand(client, *, item_id, **kwargs):
        calls.append(("difficulty", item_id))
        raise ValueError("reference-demand veto")

    monkeypatch.setattr(subject, "_review_fixed_parts", content)
    monkeypatch.setattr(subject, "require_difficulty_review", demand)
    client = Client("serial")
    client.compact_local_ollama = True
    store = store_for(tmp_path / "review.json", paper, client) if resume else None
    events = []
    args = (syllabus, "1", client, events.append, store)

    def run():
        improved = ADAPTER.improve(paper, *args)
        return ADAPTER.calibrate_difficulty(improved, *args)

    with pytest.raises(ValueError, match="reference-demand veto"):
        run()
    assert calls == [("content", 1), ("difficulty", "question-1-1")]
    progress = [event for event in events if isinstance(event, GenerationUpdate)]
    assert progress and progress[0].completed_units == 0
    assert progress[0].total_units == sum(len(q.parts) for q in paper.questions)
    if store is not None:
        assert store.load_payload("question-1") is not None
        assert store.load_payload("question-2") is None
        calls.clear()
        with pytest.raises(ValueError, match="reference-demand veto"):
            run()
        assert calls == [("difficulty", "question-1-1")]


def test_serial_compact_questions_keep_the_same_workload_evidence(
    tmp_path, monkeypatch
):
    from cspapergen.cli import ADAPTER

    syllabus = load_syllabus()
    full, _ = build_paper1_blueprint(syllabus, seed=26080108)
    paper = full.model_copy(
        update={
            "questions": [
                q.model_copy(update={"parts": q.parts[:1]}) for q in full.questions[:2]
            ]
        }
    )
    client = Client("serial")
    client.compact_local_ollama = True
    client.uses_fixed_workload_checks = True
    calls = []

    def content(client, question, *args):
        calls.append(("content", question.number))
        return ReviewResult(approved=True)

    def reply(request):
        assert request.operation == "difficulty"
        calls.append(("difficulty", request.prompt))
        result = {key: True for key in request.schema["required"]}
        result["verdict"] = "pass"
        Draft202012Validator(request.schema).validate(result)
        return result

    monkeypatch.setattr(subject, "_review_fixed_parts", content)
    monkeypatch.setattr(client, "generate_request", reply)
    improved = subject.improve_questions_with_ollama(client, paper, syllabus)
    expected = subject.review_blueprint_difficulty(client, improved, syllabus)
    first, second, check1, check2 = calls
    assert first == ("content", 1) and second == ("content", 2)
    assert check1 != check2
    calls.clear()
    store = store_for(tmp_path / "review.json", paper, client)
    progress = []
    args = (syllabus, "1", client, progress.append, store)

    def run():
        return ADAPTER.calibrate_difficulty(ADAPTER.improve(paper, *args), *args)

    assert run() == expected
    assert calls == [first, check1, second, check2]
    assert [event.progress for event in progress] == [0, 0, 0, 0.5, 0.5, 0.5]
    assert [event.stage for event in progress] == ["review", "review", "difficulty"] * 2
    calls.clear()
    assert run() == expected
    assert calls == []
