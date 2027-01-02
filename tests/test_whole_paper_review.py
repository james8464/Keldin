import json
from importlib import import_module
from itertools import combinations
from typing import Any

import pytest

from tests.support.fixtures import RequestOnlyClient


def _controller():
    try:
        return import_module("Backend.Core.whole_paper_review")
    except ModuleNotFoundError as error:
        if error.name != "Backend.Core.whole_paper_review":
            raise
        pytest.fail("The pre-export whole-paper review controller is missing.")


class ScriptedReviewer:
    def __init__(self, *verdicts):
        self.verdicts = iter(verdicts)
        self.prompts = []

    def generate_json(self, prompt):
        self.prompts.append(prompt)
        return next(self.verdicts)


def _items(controller):
    return (
        controller.ReviewItem("1", "Name the sorting algorithm.", "Merge sort"),
        controller.ReviewItem(
            "2", "The algorithm from question 1 is merge sort.", "Four"
        ),
    )


def _leakage(quote):
    return {
        "findings": [
            {
                "kind": "answer_leakage",
                "target_id": "2",
                "peer_id": "1",
                "target_quote": quote,
                "peer_quote": "Merge sort",
                "reason": "Question 2 supplies the answer to question 1.",
            }
        ]
    }


def test_redundant_clue_policy_checks_validated_live_and_cached_findings(tmp_path):
    from Backend.Core.assessment_checkpoints import AssessmentCheckpointStore
    from tests.test_assessment_checkpoints import identity

    controller = _controller()
    peer, _ = _items(controller)
    target = controller.ReviewItem(
        "2", "Which algorithm splits the input?", "Quick sort", options=("Merge sort",)
    )
    items = (peer, target)
    seen = []

    def redundant(finding):
        seen.append(finding.target_quote)
        return True

    reviewer = ScriptedReviewer(_leakage("Merge sort"))
    for _ in range(2):
        accepted = controller.review_and_repair_paper(
            items,
            reviewer,
            repair=lambda *_: pytest.fail(
                "A redundant citation must not trigger repair"
            ),
            redundant_finding=redundant,
            window_checkpoint=AssessmentCheckpointStore(
                tmp_path / "review.json", identity()
            ),
        )
        assert accepted.items == items and not accepted.repaired_ids
    assert len(reviewer.prompts) == 1
    with pytest.raises(ValueError, match="source evidence"):
        controller.review_and_repair_paper(
            items,
            ScriptedReviewer(_leakage("a citation not in the question")),
            repair=lambda *_: pytest.fail("Invalid evidence must not trigger repair"),
            redundant_finding=redundant,
        )
    assert seen == ["Merge sort", "Merge sort"]


@pytest.mark.parametrize("location", ["prompt", "context"])
def test_redundant_option_policy_preserves_ambiguous_evidence(location):
    controller = _controller()
    peer, _ = _items(controller)
    target = controller.ReviewItem(
        "2",
        "Which algorithm splits the input?"
        if location == "context"
        else "The answer to question 1 is Merge sort.",
        "Quick sort",
        options=("Merge sort",),
        context=("Question 1 uses Merge sort.",) if location == "context" else (),
    )
    repaired = controller.review_and_repair_paper(
        (peer, target),
        ScriptedReviewer(_leakage("Merge sort"), _leakage("Merge sort")),
        repair=lambda item, _: controller.ReviewItem(
            item.id,
            "Which algorithm partitions the input?",
            item.mark_scheme,
            options=item.options,
        ),
        redundant_finding=lambda _: True,
    )
    assert repaired.repaired_ids == ("2",)


@pytest.mark.parametrize("reference_evidence", [False, True])
def test_repairs_an_answer_disclosed_by_its_own_context(reference_evidence):
    controller = _controller()
    original = controller.ReviewItem(
        "1",
        "State the precondition for binary search.",
        "The index must be ordered by identifier.",
        context=("The index is already ordered by identifier.",),
    )
    revised = controller.ReviewItem(
        original.id,
        original.prompt,
        original.mark_scheme,
        context=("The library maintains an identifier index.",),
    )
    evidence = (
        {"target_ref": "C1.1", "peer_ref": "K1.1"}
        if reference_evidence
        else {
            "target_id": original.id,
            "peer_id": original.id,
            "target_quote": original.context[0],
            "peer_quote": original.mark_scheme,
        }
    )
    reviewer = ScriptedReviewer(
        {
            "findings": [
                {
                    "kind": "self_answer_leakage",
                    **evidence,
                    "reason": "The stem supplies the condition the question asks for.",
                }
            ]
        },
        {"findings": []},
    )
    result = controller.review_and_repair_paper(
        (original,),
        reviewer,
        repair=lambda item, findings: revised,
        reference_evidence=reference_evidence,
    )
    assert result.items == (revised,)
    assert result.repaired_ids == (original.id,)
    assert len(reviewer.prompts) == 2


@pytest.mark.parametrize("reference_evidence", [False, True])
@pytest.mark.parametrize("wrong_source", ["own_option", "other_key"])
def test_self_leakage_cannot_repair_from_wrong_evidence(
    reference_evidence, wrong_source
):
    controller = _controller()
    items = (
        controller.ReviewItem(
            "1",
            "Which planet is nearest the Sun?",
            "Mercury",
            context=("Mercury is nearest the Sun.",)
            if wrong_source == "other_key"
            else (),
            options=("Mercury", "Venus", "Earth", "Mars"),
        ),
        controller.ReviewItem("2", "Which planet has rings?", "Saturn"),
    )
    if reference_evidence:
        evidence = (
            {"target_ref": "O1.1", "peer_ref": "K1.1"}
            if wrong_source == "own_option"
            else {"target_ref": "C1.1", "peer_ref": "K2.1"}
        )
    else:
        evidence = (
            {
                "target_id": "1",
                "peer_id": "1",
                "target_quote": "Mercury",
                "peer_quote": "Mercury",
            }
            if wrong_source == "own_option"
            else {
                "target_id": "1",
                "peer_id": "2",
                "target_quote": items[0].context[0],
                "peer_quote": "Saturn",
            }
        )
    reviewer = ScriptedReviewer(
        {
            "findings": [
                {"kind": "self_answer_leakage", **evidence, "reason": "Invalid source."}
            ],
        }
    )
    with pytest.raises(ValueError, match="source evidence"):
        controller.review_and_repair_paper(
            items,
            reviewer,
            repair=lambda *_: pytest.fail("Wrong evidence must not trigger repair"),
            reference_evidence=reference_evidence,
        )


def test_quoted_review_cannot_cite_an_item_outside_its_request():
    controller = _controller()
    items = tuple(
        controller.ReviewItem(str(i), f"Question {i} prompt", f"Key {i} " + "x" * 4200)
        for i in range(3)
    )
    reviewer = ScriptedReviewer(
        {
            "findings": [
                {
                    "kind": "answer_leakage",
                    "target_id": "0",
                    "peer_id": "2",
                    "target_quote": "Question 0 prompt",
                    "peer_quote": "Key 2",
                    "reason": "This key was not included in the first window.",
                }
            ]
        },
        {"findings": []},
        {"findings": []},
    )

    with pytest.raises(ValueError, match="source evidence"):
        controller.review_and_repair_paper(
            items,
            reviewer,
            repair=lambda *_: pytest.fail(
                "Unpresented evidence cannot trigger repairs."
            ),
        )
    assert '"id": "2"' not in reviewer.prompts[0]


def test_staged_review_repairs_and_reviews_the_same_item_again():
    controller = _controller()
    original = controller.ReviewItem(
        "1",
        "Name the sorting method.",
        "Merge sort.",
        context=("The method is merge sort.",),
    )
    revised = controller.ReviewItem(
        "1",
        original.prompt,
        original.mark_scheme,
        context=("A divide-and-conquer approach is used.",),
    )
    reviewer = ScriptedReviewer(
        {
            "findings": [
                {
                    "kind": "self_answer_leakage",
                    "target_ref": "C1.1",
                    "peer_ref": "K1.1",
                    "reason": "The given context states the answer.",
                }
            ]
        },
        {"findings": []},
    )

    result = controller.review_and_repair_paper(
        (original,),
        reviewer,
        repair=lambda *_: revised,
        staged_evidence=True,
    )

    assert result.items == (revised,)
    assert len(reviewer.prompts) == 2
    assert original.context[0] in reviewer.prompts[0]
    assert revised.context[0] in reviewer.prompts[1]
    assert original.context[0] not in reviewer.prompts[1]


def test_validated_unrepairable_finding_stops_before_later_windows():
    controller = _controller()
    first = controller.ReviewItem(
        "1", "State the first two calls.", "value(4), value(3)."
    )
    second = controller.ReviewItem("2", "Name the method.", "Linear search.")
    reviewer = ScriptedReviewer(
        {
            "findings": [
                {
                    "kind": "credit_mismatch",
                    "target_ref": "P1.1",
                    "peer_ref": "K1.1",
                    "reason": "The declared credit contradicts the source.",
                }
            ]
        },
    )

    def reject(finding):
        assert finding.target_id == finding.peer_id == "1"
        assert finding.peer_quote == first.mark_scheme
        raise ValueError("locked source")

    with pytest.raises(ValueError, match="locked source"):
        controller.review_and_repair_paper(
            (first, second),
            reviewer,
            repair=lambda *_: pytest.fail("must not rewrite a locked question"),
            staged_evidence=True,
            check_finding=reject,
        )
    assert len(reviewer.prompts) == 1


def test_uk_staged_review_checkpoints_only_valid_addressed_evidence(tmp_path):
    from Backend.Core.assessment_checkpoints import AssessmentCheckpointStore
    from tests.test_assessment_checkpoints import identity

    controller = _controller()
    item = controller.ReviewItem("1", "Name a sorting algorithm.", "Merge sort.")
    path = tmp_path / "addressed-review.json"
    with pytest.raises(ValueError, match="did not match the required source evidence"):
        controller.review_and_repair_paper(
            (item,),
            ScriptedReviewer(
                {
                    "findings": [
                        {
                            "kind": "self_answer_leakage",
                            "target_ref": "C9.1",
                            "peer_ref": "K1.1",
                            "reason": "Unowned evidence.",
                        }
                    ]
                },
            ),
            repair=lambda *_: pytest.fail("Unowned evidence cannot trigger repair."),
            staged_evidence=True,
            window_checkpoint=AssessmentCheckpointStore(path, identity()),
        )
    assert not path.exists()

    reviewer = ScriptedReviewer({"findings": []})
    for _ in range(2):
        result = controller.review_and_repair_paper(
            (item,),
            reviewer,
            repair=lambda *_: pytest.fail("No valid finding was returned."),
            staged_evidence=True,
            window_checkpoint=AssessmentCheckpointStore(path, identity()),
        )
        assert result.items == (item,)
    assert len(reviewer.prompts) == 1
    assert json.loads(path.read_text())["items"]


def test_apple_staged_review_resolves_numbered_evidence_and_rechecks_changed_item():
    from Backend.Core.apple_intelligence import solver_schema_mode

    controller = _controller()
    original = controller.ReviewItem(
        "1",
        "Name the sorting method.",
        "Merge sort.",
        context=("The method is merge sort.",),
    )
    repaired = controller.ReviewItem(
        "1",
        original.prompt,
        original.mark_scheme,
        context=("The method divides a list into smaller lists.",),
    )
    evidence = []

    class AppleReviewer:
        provider = "apple_intelligence"

        def generate_request(self, request):
            assert (
                solver_schema_mode(request.operation, request.schema)
                == "guided_with_postvalidation"
            )
            rows = json.loads(request.prompt.rsplit("\n", 1)[-1])["references"]
            refs = {field: int(next(iter(aliases))) for field, _, aliases in rows}
            evidence.append(rows)
            return {
                "findings": [
                    {
                        "kind": "self_answer_leakage",
                        "target_ref": refs["context"],
                        "peer_ref": refs["mark_scheme"],
                        "reason": "The context states the answer.",
                    }
                ]
                if len(evidence) == 1
                else []
            }

    def repair(item, findings):
        assert item == original
        assert findings[0].target_quote == original.context[0]
        assert findings[0].peer_quote == original.mark_scheme
        return repaired

    result = controller.review_and_repair_paper(
        (original,), AppleReviewer(), repair=repair, staged_evidence=True
    )
    assert result.items == (repaired,)
    assert result.repaired_ids == ("1",)
    assert len(evidence) == 2


@pytest.mark.parametrize(
    "invalid_reference", ["absent", "boolean", "choice", "wrong_kind"]
)
def test_apple_staged_review_rejects_invalid_numbered_evidence(invalid_reference):
    controller = _controller()
    item = controller.ReviewItem(
        "1",
        "Name the sorting method.",
        "Merge sort.",
        context=("The method is merge sort.",),
        options=("Merge sort", "Bubble sort"),
    )

    class AppleReviewer:
        provider = "apple_intelligence"

        def generate_request(self, request):
            rows = json.loads(request.prompt.rsplit("\n", 1)[-1])["references"]
            refs = {field: int(next(iter(aliases))) for field, _, aliases in rows}
            target = {
                "absent": max(refs.values()) + 1,
                "boolean": True,
                "choice": refs["options"],
                "wrong_kind": refs["prompt"],
            }[invalid_reference]
            return {
                "findings": [
                    {
                        "kind": "contradiction"
                        if invalid_reference == "wrong_kind"
                        else "self_answer_leakage",
                        "target_ref": target,
                        "peer_ref": refs["mark_scheme"],
                        "reason": "This claim does not have admissible evidence.",
                    }
                ]
            }

    def repair(*_):
        pytest.fail("An invalid citation must not trigger a repair.")

    with pytest.raises(ValueError):
        controller.review_and_repair_paper(
            (item,), AppleReviewer(), repair=repair, staged_evidence=True
        )


@pytest.mark.parametrize("reply", ["malformed", "out_of_packet"])
@pytest.mark.parametrize("compact_owners", [False, True])
def test_compact_uk_packet_retries_shape_but_not_invalid_evidence(
    tmp_path, reply, compact_owners
):
    from Backend.Core.assessment_checkpoints import AssessmentCheckpointStore
    from Backend.Core.paper_review_contract import BoundedStagedReview
    from tests.test_assessment_checkpoints import identity

    controller = _controller()
    item = controller.ReviewItem(
        "01@sections.0.options.0.questions.0", "Name a sorting method.", "Merge sort."
    )

    class Reviewer:
        def __init__(self):
            self.requests = []

        def generate_request(self, request):
            self.requests.append(request)
            if len(self.requests) == 1:
                if reply == "malformed":
                    return {"issues": []}
                return {
                    "findings": [
                        {
                            "kind": "credit_mismatch",
                            "target_ref": 99,
                            "peer_ref": 1,
                            "reason": "The cited evidence was not in the packet.",
                        }
                    ]
                }
            return {"findings": []}

    reviewer = Reviewer()
    store = AssessmentCheckpointStore(tmp_path / "checkpoint.json", identity())

    def review():
        return controller.review_and_repair_paper(
            (item,),
            reviewer,
            repair=lambda *_: pytest.fail("No valid finding was supplied"),
            staged_evidence=BoundedStagedReview(
                8_000, numbered_references=True, compact_owner_ids=compact_owners
            ),
            window_checkpoint=store,
        )

    if reply == "out_of_packet":
        with pytest.raises(ValueError, match="outside its packet"):
            review()
        assert len(reviewer.requests) == 1
        assert not store.path.exists()
    else:
        assert review().items == (item,)
        first, retry = reviewer.requests
        assert [first.attempt, retry.attempt] == [1, 2]
        assert first.prompt.rsplit("\n", 1)[1] == retry.prompt.rsplit("\n", 1)[1]
        assert first.schema == retry.schema
        assert review().items == (item,)
        assert len(reviewer.requests) == 2


@pytest.mark.parametrize(
    "replies",
    [
        ("same_owner", "valid"),
        ("same_owner", "same_owner"),
        ("malformed", "same_owner"),
        ("wrong_number", "no_retry"),
        ("wrong_role", "no_retry"),
        ("mixed", "no_retry"),
    ],
)
@pytest.mark.parametrize("numbered", [True, False])
def test_cross_item_review_shares_one_recovery_attempt(tmp_path, replies, numbered):
    from Backend.Core.assessment_checkpoints import AssessmentCheckpointStore
    from tests.test_assessment_checkpoints import identity

    controller = _controller()
    items = (
        controller.ReviewItem(
            "Q15.1", "Use inspection time to allocate inspection costs.", "£350."
        ),
        controller.ReviewItem(
            "Q15.2",
            "Inspectors are paid for their time. Give a suitable cost driver.",
            "Total inspection time for each product line.",
        ),
    )
    window = next(
        window
        for window in controller._cross_item_windows(items, payload_bytes=8_000)
        if window.kinds == {"answer_leakage"}
    )
    store = AssessmentCheckpointStore(tmp_path / "checkpoint.json", identity())

    class Reviewer:
        def __init__(self):
            self.requests = []

        def generate_request(self, request):
            reply = replies[len(self.requests)]
            self.requests.append(request)
            assert reply != "no_retry", "An invalid evidence ID or role must abort"
            if reply == "malformed":
                return {"issues": []}
            evidence = json.loads(request.prompt.rsplit("\n", 1)[1])
            refs = {
                (owner, field): int(ref) if numbered else ref
                for field, _, owners in evidence["references"]
                for ref, owner in owners.items()
            }
            finding = {
                "kind": "answer_leakage",
                "target_ref": refs[
                    ("Q15.1" if reply == "valid" else "Q15.2", "prompt")
                ],
                "peer_ref": refs["Q15.2", "mark_scheme"],
                "reason": "The cited prompt exposes the marking answer.",
            }
            if reply == "wrong_number":
                return {
                    "findings": [{**finding, "target_ref": 0 if numbered else "P99.1"}]
                }
            wrong_role = {**finding, "target_ref": refs["Q15.1", "mark_scheme"]}
            if reply == "wrong_role":
                return {"findings": [wrong_role]}
            if reply == "mixed":
                return {"findings": [finding, wrong_role]}
            return {"findings": [finding]}

    reviewer = Reviewer()

    def review():
        return controller._review_staged(
            window,
            reviewer,
            french_transport=False,
            presented={item.id: item for item in items},
            window_checkpoint=store,
            numbered_references=numbered,
        )

    if not numbered and replies[0] == "malformed":
        with pytest.raises(ValueError):
            review()
        assert len(reviewer.requests) == 1
        assert not store.path.exists()
        return
    if replies[-1] == "no_retry":
        with pytest.raises(ValueError):
            review()
        assert len(reviewer.requests) == 1
        assert not store.path.exists()
        return
    if replies[-1] == "valid":
        findings = review()
        assert [(entry.target_id, entry.peer_id) for entry in findings] == [
            ("Q15.1", "Q15.2")
        ]
        assert review() == findings  # Only the validated replacement is retained.
        assert "different question" in reviewer.requests[1].prompt
    else:
        with pytest.raises(ValueError, match="required source evidence"):
            review()
        assert not store.path.exists()
    first, retry = reviewer.requests
    assert [first.attempt, retry.attempt] == [1, 2]
    assert first.prompt.rsplit("\n", 1)[1] == retry.prompt.rsplit("\n", 1)[1]
    assert first.schema == retry.schema


@pytest.mark.parametrize("compact_owners", [False, True])
def test_prompt_only_compact_review_applies_nonempty_numbered_finding(compact_owners):
    from Backend.Core.paper_review_contract import BoundedStagedReview

    controller = _controller()
    owner = "01@sections.0.options.0.questions.0"
    original = controller.ReviewItem(
        owner, "Name the method.", "Merge sort.", context=("The method is merge sort.",)
    )
    repaired = controller.ReviewItem(
        owner, original.prompt, original.mark_scheme, context=("The list is unsorted.",)
    )
    prompts = []

    class PromptOnlyReviewer:
        def generate_json(self, prompt):
            prompts.append(prompt)
            instructions, payload = prompt.rsplit("\n", 1)
            assert "kind, target_ref, peer_ref and reason" in instructions
            rows = json.loads(payload)["references"]
            marks = json.loads(payload)["marks"]
            assert list(marks) == (["Q01"] if compact_owners else [owner])
            refs = {field: int(next(iter(owners))) for field, _, owners in rows}
            return {
                "findings": [
                    {
                        "kind": "self_answer_leakage",
                        "target_ref": refs["context"],
                        "peer_ref": refs["mark_scheme"],
                        "reason": "The context gives the answer.",
                    }
                ]
                if len(prompts) == 1
                else []
            }

    def repair(item, findings):
        assert item == original
        assert findings[0].target_id == findings[0].peer_id == owner
        assert findings[0].target_quote == original.context[0]
        assert findings[0].peer_quote == original.mark_scheme
        return repaired

    report = controller.review_and_repair_paper(
        (original,),
        PromptOnlyReviewer(),
        repair=repair,
        staged_evidence=BoundedStagedReview(
            8_000, numbered_references=True, compact_owner_ids=compact_owners
        ),
    )
    assert report.items == (repaired,)
    assert report.repaired_ids == (owner,)
    assert len(prompts) == 2


@pytest.mark.parametrize(
    ("kind", "target", "peer", "wrong_owner"),
    [
        ("self_answer_leakage", "C2.5", "K2.1", "K1.1"),
        ("credit_mismatch", "P2.1", "K2.1", "K1.1"),
        ("answer_leakage", "C2.5", "K1.1", "K2.1"),
        ("duplicate_demand", "P2.1", "P1.1", "P2.1"),
        ("contradiction", "P2.1", "P1.1", "P2.1"),
    ],
)
def test_numbered_schema_restricts_both_citations_to_their_roles(
    kind, target, peer, wrong_owner
):
    from jsonschema import Draft202012Validator

    controller = _controller()
    items = tuple(
        controller.ReviewItem(
            str(i),
            f"Explain effect {i}.",
            "Shared marking text.",
            ("Shared data.",) * 5,
        )
        for i in (1, 2)
    )
    windows = controller._within_item_windows(items) + controller._cross_item_windows(
        items
    )
    window = next(window for window in windows if kind in window.kinds)
    ids = {ref: index for index, ref in enumerate(window.references, 1)}

    class Reviewer:
        def generate_request(self, request):
            validator = Draft202012Validator(request.schema)
            finding = {
                "kind": kind,
                "target_ref": ids[target],
                "peer_ref": ids[peer],
                "reason": "Specific evidence from the packet.",
            }
            assert validator.is_valid({"findings": [finding]})
            for invalid in (
                {"target_ref": ids[peer]},
                {"peer_ref": ids[wrong_owner]},
                {"peer_ref": ids.get("C2.5", 999)},
            ):
                assert not validator.is_valid({"findings": [finding | invalid]})
            return {"findings": [finding]}

    (finding,) = controller._review_staged(
        window,
        Reviewer(),
        french_transport=False,
        presented={item.id: item for item in items},
        window_checkpoint=None,
        numbered_references=True,
    )
    assert finding.target_id == window.references[target].item_id
    assert finding.peer_id == window.references[peer].item_id


def test_staged_owner_aliases_restore_both_cross_question_ids():
    from dataclasses import replace

    from Backend.Core.paper_review_contract import BoundedStagedReview

    controller = _controller()
    items = tuple(
        replace(
            item, id=f"{('12', '15.2')[index]}@sections.0.options.0.questions.{index}"
        )
        for index, item in enumerate(_items(controller))
    )
    items = (
        items[0],
        replace(items[1], prompt="Question 12 uses merge sort. What is 2 + 2?"),
    )

    class Reviewer:
        def generate_request(self, request):
            payload = json.loads(request.prompt.rsplit("\n", 1)[1])
            assert set(payload["marks"]) <= {"Q12", "Q15.2"}
            forms = request.schema["properties"]["findings"]["items"]["anyOf"]
            if not any(
                form["properties"]["kind"]["const"] == "answer_leakage"
                for form in forms
            ):
                return {"findings": []}
            refs = {
                (owner, field): int(ref)
                for field, _, owners in payload["references"]
                for ref, owner in owners.items()
            }
            if not {("Q15.2", "prompt"), ("Q12", "mark_scheme")} <= refs.keys():
                return {"findings": []}
            return {
                "findings": [
                    {
                        "kind": "answer_leakage",
                        "target_ref": refs["Q15.2", "prompt"],
                        "peer_ref": refs["Q12", "mark_scheme"],
                        "reason": "The second prompt reveals the first answer.",
                    }
                ]
            }

    findings = controller._findings(
        items,
        Reviewer(),
        french_transport=False,
        reference_evidence=False,
        staged_evidence=BoundedStagedReview(
            8_000, numbered_references=True, compact_owner_ids=True
        ),
        window_checkpoint=None,
        check_finding=None,
    )
    (finding,) = findings
    assert (finding.target_id, finding.peer_id) == (items[1].id, items[0].id)
    assert (finding.target_quote, finding.peer_quote) == (
        items[1].prompt,
        items[0].mark_scheme,
    )


@pytest.mark.parametrize(
    "second_id", ["01@sections.1.options.1.questions.0", "question-two"]
)
def test_staged_owner_aliases_do_not_hide_ambiguous_printed_numbers(second_id):
    controller = _controller()
    items = tuple(
        controller.ReviewItem(owner, "Name an algorithm.", "Merge sort.")
        for owner in ("01@sections.0.options.0.questions.0", second_id)
    )
    assert controller._review_owner_aliases(items) == {}


@pytest.mark.parametrize(
    ("subject", "paper", "seed"),
    [
        ("accounting", "1", 26080100),
        ("accounting", "2", 26080101),
        ("economics", "1", 26080102),
        ("economics", "2", 26080103),
        ("economics", "3", 26080104),
        ("business", "1", 26080105),
        ("business", "2", 26080106),
        ("business", "3", 26080107),
    ],
)
def test_printed_aqa_labels_preserve_every_citation_in_fewer_windows(
    subject, paper, seed
):
    from dataclasses import replace
    from itertools import product
    from pathlib import Path

    from aqaaccountgen.cli import _LIVE_ADAPTER as accounting
    from aqabizgen.cli import ADAPTER as business
    from aqaecongen.cli import ADAPTER as economics

    from Backend.Core.assessment_package import whole_paper_review_items

    controller = _controller()
    adapters = {"accounting": accounting, "business": business, "economics": economics}
    adapter = adapters[subject]
    rule = adapter.load_rule(paper)
    policy = adapter.staged_paper_review(rule)
    assert policy.compact_owner_ids and not policy.numbered_references
    assert policy.verify_same_item_findings and policy.verify_cross_item_findings
    syllabus = adapter.load_syllabus(
        Path(f"Resources/{subject}/aqa/generator/data/syllabus.json")
    )
    items = whole_paper_review_items(
        adapter.build(rule, syllabus, seed),
        subject=adapter.backend_subject,
        paper_number=paper,
    )
    aliases = controller._review_owner_aliases(items)
    assert aliases == {item.id: "Q" + item.id.split("@")[0] for item in items}
    if subject == "accounting" and paper == "2":
        assert len(aliases) == 24 and "Q15.2" in aliases.values()

    def plan(questions):
        return controller._within_item_windows(
            questions, payload_bytes=policy.payload_bytes
        ) + controller._cross_item_windows(
            questions, payload_bytes=policy.payload_bytes
        )

    def citations(windows):
        # Each allowed finding must still be able to cite the same two passages.
        pairs = set()
        for window in windows:
            schema = window.schema["properties"]["findings"]["items"]
            for form in schema["anyOf"]:
                fields = form["properties"]
                kind = fields["kind"]["const"]
                targets = fields["target_ref"]["enum"]
                peers = fields["peer_ref"]["enum"]
                pairs.update(product([kind], targets, peers))
        return pairs

    full = plan(items)
    compact = plan(tuple(replace(item, id=aliases[item.id]) for item in items))
    assert len(compact) < len(full)
    assert citations(compact) == citations(full)
    _, references = controller._addressed_payload(items)
    assert {
        ref: src for window in compact for ref, src in window.references.items()
    } == {
        ref: replace(src, item_id=aliases[src.item_id])
        for ref, src in references.items()
    }


@pytest.mark.parametrize("paper", ["1", "bank-4.2", "bank-4.10", "bank-4.12"])
def test_aqa_cs_review_labels_follow_printed_parent_and_part(paper):
    from dataclasses import replace
    from pathlib import Path

    from cspapergen.cli import ADAPTER

    from Backend.Core.assessment_package import whole_paper_review_items

    controller = _controller()
    syllabus = ADAPTER.load_syllabus(
        Path("Resources/computer-science/aqa/generator/data/syllabus_seed.json")
    )
    blueprint = ADAPTER.build(paper, syllabus, 123).assessment
    items = whole_paper_review_items(
        blueprint, subject=ADAPTER.backend_subject, paper_number=paper
    )
    expected = []
    for question in blueprint.questions:
        for part in question.parts:
            label = f"{question.number:02d}"
            expected.append(
                f"{label}.{part.label}" if len(question.parts) > 1 else label
            )
    assert [item.printed_label for item in items] == expected
    assert len(set(expected)) == len(items)
    assert set(controller._review_owner_aliases(items).values()) == {
        f"Q{label}" for label in expected
    }
    without_transport_labels = tuple(
        replace(item, printed_label=None) for item in items
    )
    assert (
        controller.ReviewedPaper(items, ()).receipt()
        == controller.ReviewedPaper(without_transport_labels, ()).receipt()
    )
    assert controller._review_payload(items) == controller._review_payload(
        without_transport_labels
    )


def test_whole_paper_review_reports_each_validated_packet_in_order(tmp_path):
    from Backend.Core.assessment_checkpoints import AssessmentCheckpointStore
    from Backend.Core.paper_review_contract import BoundedStagedReview
    from tests.test_assessment_checkpoints import identity

    controller = _controller()
    items = _items(controller)
    store = AssessmentCheckpointStore(tmp_path / "checkpoint.json", identity())
    progress: list[tuple[int, int, int]] = []
    requests = []

    class CompleteReviewer:
        def generate_request(self, request):
            requests.append(request)
            assert progress[-1][1] == len(requests) - 1
            return {"findings": []}

    def run():
        return controller.review_and_repair_paper(
            items,
            CompleteReviewer(),
            repair=lambda *args: pytest.fail("No findings should trigger repair"),
            staged_evidence=BoundedStagedReview(8_000),
            window_checkpoint=store,
            review_progress=lambda round_number, completed, total: progress.append(
                (round_number, completed, total)
            ),
        )

    assert run().items == items
    total = len(requests)
    assert total > 1
    assert progress == [(1, n, total) for n in range(total + 1)]
    progress.clear()
    assert run().items == items
    assert len(requests) == total
    assert progress == [(1, n, total) for n in range(total + 1)]


def test_whole_paper_review_distinguishes_the_repair_round():
    from dataclasses import replace

    controller = _controller()
    items = _items(controller)
    repaired = replace(items[1], prompt="What is two plus two?")
    progress = []
    report = controller.review_and_repair_paper(
        items,
        ScriptedReviewer(_leakage("merge sort"), {"findings": []}),
        repair=lambda *_: repaired,
        review_progress=lambda *update: progress.append(update),
    )
    assert report.items == (items[0], repaired)
    assert progress == [(1, 0, 1), (1, 1, 1), (2, 0, 1), (2, 1, 1)]


def test_whole_paper_review_does_not_count_an_invalid_packet():
    controller = _controller()
    progress = []
    with pytest.raises(ValueError, match="source evidence"):
        controller.review_and_repair_paper(
            _items(controller),
            ScriptedReviewer(_leakage("This phrase does not appear")),
            repair=lambda *_: pytest.fail("Invalid findings cannot start repair"),
            review_progress=lambda *update: progress.append(update),
        )
    assert progress == [(1, 0, 1)]


def test_staged_review_refuses_a_cross_question_finding_during_own_item_review():
    controller = _controller()
    reviewer = ScriptedReviewer(
        {
            "findings": [
                {
                    "kind": "answer_leakage",
                    "target_ref": "P2.1",
                    "peer_ref": "K1.1",
                    "reason": "The second question exposes the first answer.",
                }
            ]
        }
    )
    with pytest.raises(ValueError, match="wrong stage"):
        controller.review_and_repair_paper(
            _items(controller),
            reviewer,
            repair=lambda *_: pytest.fail("Do not repair a wrong-stage finding."),
            staged_evidence=True,
        )


def test_repairs_only_the_flagged_item_and_reviews_the_changed_pair():
    controller = _controller()
    reviewer = ScriptedReviewer(_leakage("merge sort"), {"findings": []})
    items = _items(controller)

    def repair(item, findings):
        assert item.id == "2" and findings[0].peer_id == "1"
        return controller.ReviewItem("2", "How many values are present?", "Four")

    result = controller.review_and_repair_paper(items, reviewer, repair=repair)
    assert result.items == (
        items[0],
        controller.ReviewItem("2", "How many values are present?", "Four"),
    )
    assert len(reviewer.prompts) == 2
    assert "How many values are present?" in reviewer.prompts[1]
    assert "Name the sorting algorithm." in reviewer.prompts[1]


def test_rejects_a_finding_with_no_matching_source_evidence():
    controller = _controller()
    reviewer = ScriptedReviewer(_leakage("invented passage"))

    def repair(*_):
        pytest.fail("Unverified reports must not trigger regeneration.")

    with pytest.raises(ValueError, match="evidence"):
        controller.review_and_repair_paper(_items(controller), reviewer, repair=repair)


def test_same_clue_reported_twice_repairs_only_the_leaking_item():
    controller = _controller()
    clue = "Merge sort is the answer to question 1."
    items = (
        controller.ReviewItem("1", "Name the sorting algorithm.", "Merge sort."),
        controller.ReviewItem("2", clue + " Explain a queue’s purpose.", "FIFO."),
    )
    raw = _leakage(clue)
    raw["findings"].append(
        {
            "kind": "duplicate_demand",
            "target_id": "1",
            "peer_id": "2",
            "target_quote": "Name the sorting algorithm.",
            "peer_quote": clue + " Explain a queue's purpose.",
            "reason": "These are distinct concepts but the second refers to the answer.",
        }
    )
    revised = controller.ReviewItem("2", "Explain a queue’s purpose.", "FIFO.")
    reviewer = ScriptedReviewer(raw, {"findings": []})

    def repair(item, findings):
        assert item.id == "2"
        assert tuple(finding.kind for finding in findings) == ("answer_leakage",)
        return revised

    result = controller.review_and_repair_paper(items, reviewer, repair=repair)
    assert result.items == (items[0], revised)
    assert result.repaired_ids == ("2",)


def test_distinct_duplicate_evidence_is_not_hidden_by_a_leak():
    controller = _controller()
    clue = "Merge sort is the answer to question 1."
    items = (
        controller.ReviewItem("1", "Name the sorting algorithm.", "Merge sort."),
        controller.ReviewItem(
            "2", clue + " Name the sorting algorithm.", "Merge sort."
        ),
    )
    raw = _leakage(clue)
    raw["findings"].append(
        {
            "kind": "duplicate_demand",
            "target_id": "2",
            "peer_id": "1",
            "target_quote": "Name the sorting algorithm.",
            "peer_quote": "Name the sorting algorithm.",
            "reason": "Both prompts separately ask the same question.",
        }
    )
    reviewer = ScriptedReviewer(raw, {"findings": []})

    def repair(item, findings):
        assert tuple(finding.kind for finding in findings) == (
            "answer_leakage",
            "duplicate_demand",
        )
        return controller.ReviewItem(item.id, "State a use for a stack.", "Undo.")

    controller.review_and_repair_paper(items, reviewer, repair=repair)


@pytest.mark.parametrize("peer_ref", ["K1.1", "K2.1"])
def test_addressed_review_resolves_exact_ownership_without_model_quotes(peer_ref):
    controller = _controller()
    draft = {
        "findings": [
            {
                "kind": "answer_leakage",
                "target_ref": "P2.1",
                "peer_ref": peer_ref,
                "reason": "The second prompt gives away the sorting algorithm.",
            }
        ],
    }
    reviewer = ScriptedReviewer(draft, {"findings": []})
    items = _items(controller)
    revised = controller.ReviewItem("2", "Explain a queue’s purpose.", "Four")

    def repair(item, findings):
        assert item.id == "2"
        assert findings[0].peer_id == "1"
        assert findings[0].peer_quote == "Merge sort"
        assert findings[0].target_quote == items[1].prompt
        return revised

    if peer_ref == "K2.1":
        with pytest.raises(ValueError, match="source evidence"):
            controller.review_and_repair_paper(
                items, reviewer, repair=repair, reference_evidence=True
            )
        return
    result = controller.review_and_repair_paper(
        items, reviewer, repair=repair, reference_evidence=True
    )
    assert result.items == (items[0], revised)


def test_reference_schema_cannot_assign_a_prompt_to_the_answer_key_role():
    from jsonschema import Draft202012Validator

    controller = _controller()
    items = _items(controller)
    revised = controller.ReviewItem("2", "Explain a queue’s purpose.", "Four")

    class SchemaReviewer:
        def generate_request(self, request):
            if "Explain a queue’s purpose." in request.prompt:
                return {"findings": []}
            finding = {
                "kind": "answer_leakage",
                "target_ref": "P2.1",
                "peer_ref": "K1.1",
                "reason": "The visible clue gives away the correct answer.",
            }
            validator = Draft202012Validator(request.schema)
            assert validator.is_valid({"findings": [finding]})
            assert not validator.is_valid(
                {"findings": [{**finding, "peer_ref": "P1.1"}]}
            )
            assert not validator.is_valid(
                {"findings": [{**finding, "peer_ref": "K99.1"}]}
            )
            assert not validator.is_valid(
                {"findings": [{**finding, "peer_ref": "K2.1"}]}
            )
            assert validator.is_valid(
                {
                    "findings": [
                        {**finding, "kind": "credit_mismatch", "peer_ref": "K2.1"}
                    ]
                }
            )
            return {"findings": [finding]}

    reviewed = controller.review_and_repair_paper(
        items,
        SchemaReviewer(),
        repair=lambda _item, _: revised,
        reference_evidence=True,
    )
    assert reviewed.repaired_ids == ("2",)


def test_distinguishes_the_leaking_question_from_the_answer_key_owner():
    controller = _controller()
    raw = _leakage("merge sort")
    raw["findings"][0].update(target_id="1", peer_id="2", peer_quote="Four")
    reviewer = ScriptedReviewer(raw)
    with pytest.raises(ValueError, match="source evidence: target quote belongs"):
        controller.review_and_repair_paper(
            _items(controller), reviewer, repair=lambda item, _: item
        )


def test_large_review_covers_each_item_pair_without_truncation():
    controller = _controller()
    items = tuple(
        controller.ReviewItem(str(i), f"Question {i}", f"Evidence {i}: " + "x" * 4200)
        for i in range(3)
    )
    reviewer = ScriptedReviewer(*({"findings": []} for _ in range(3)))

    def repair(*_):
        pytest.fail("A clean paper should not be changed.")

    result = controller.review_and_repair_paper(items, reviewer, repair=repair)
    assert result.items == items and result.repaired_ids == ()
    payloads = [json.loads(prompt.rsplit("\n", 1)[-1]) for prompt in reviewer.prompts]
    assert {tuple(row["id"] for row in payload) for payload in payloads} == set(
        combinations(("0", "1", "2"), 2)
    )
    for payload in payloads:
        assert all(
            row["mark_scheme"] == items[int(row["id"])].mark_scheme for row in payload
        )


def test_paper_that_exceeds_both_plans_refuses_before_dispatch(monkeypatch):
    controller = _controller()
    monkeypatch.setattr(controller, "_REQUEST_BYTES", 420)
    items = tuple(
        controller.ReviewItem(str(i), f"Question {i}", "x" * 11_000) for i in range(2)
    )
    reviewer = ScriptedReviewer()
    with pytest.raises(ValueError, match="budget"):
        controller.review_and_repair_paper(items, reviewer, repair=lambda item, _: item)
    assert not reviewer.prompts


def test_single_oversized_item_cannot_pass_without_review():
    controller = _controller()
    items = (controller.ReviewItem("1", "Explain the result.", "x" * 13_000),)
    reviewer = ScriptedReviewer({})
    with pytest.raises(ValueError, match="findings"):
        controller.review_and_repair_paper(items, reviewer, repair=lambda item, _: item)
    assert len(reviewer.prompts) == 1


@pytest.mark.parametrize("payload_bytes", [8_000, 12_000])
def test_within_item_plan_covers_every_source_to_credit_pair(payload_bytes):
    controller = _controller()
    items = (
        controller.ReviewItem(
            "1",
            "Explain the primary effect.",
            "\n".join(f"Credit {i}: " + "a" * 200 for i in range(65)),
            ("Référence " * 850,),
            ("Distractor", "Correct option"),
            15,
        ),
        controller.ReviewItem("2", "Name the method.", "Record the method.", marks=1),
    )
    _, expected_refs = controller._addressed_payload(items)
    assert len(controller._addressed_payload(items[:1])[0].encode()) > 12_000

    windows = controller._within_item_windows(items, payload_bytes=payload_bytes)

    seen = {}
    actual_pairs: set[tuple[str, str]] = set()
    for window in windows:
        assert len(window.payload.encode()) <= payload_bytes
        seen.update(window.references)
        visible = {
            ref
            for ref, source in window.references.items()
            if source.field != "mark_scheme"
        }
        keys = {
            ref
            for ref, source in window.references.items()
            if source.field == "mark_scheme"
        }
        actual_pairs.update(
            (clue, key)
            for clue in visible
            for key in keys
            if window.references[clue].item_id == window.references[key].item_id
        )
    assert seen == expected_refs
    assert actual_pairs == {
        (clue, key)
        for clue, visible in expected_refs.items()
        if visible.field != "mark_scheme"
        for key, credit in expected_refs.items()
        if credit.field == "mark_scheme"
        if visible.item_id == credit.item_id
    }


def test_within_item_plan_batches_short_items_without_permitting_cross_item_findings():
    from jsonschema import Draft202012Validator

    controller = _controller()
    items = tuple(
        controller.ReviewItem(str(i), "Explain the effect.", "A worked answer.")
        for i in range(1, 8)
    )
    (window,) = controller._within_item_windows(items)
    assert window.payload.count("A worked answer.") == 1
    validator = Draft202012Validator(window.schema)

    def finding(kind, key):
        return {
            "findings": [
                {
                    "kind": kind,
                    "target_ref": "P1.1",
                    "peer_ref": key,
                    "reason": "Concrete cited evidence.",
                }
            ]
        }

    assert validator.is_valid(finding("credit_mismatch", "K1.1"))
    assert not validator.is_valid(finding("credit_mismatch", "K2.1"))
    assert not validator.is_valid(finding("answer_leakage", "K2.1"))


@pytest.mark.parametrize("payload_bytes", [8_000, 12_000])
def test_cross_item_plan_covers_each_relevant_pair_within_byte_budget(payload_bytes):
    controller = _controller()
    items = tuple(
        controller.ReviewItem(
            str(i),
            f"Prompt for question {i}. " * 120,
            f"Answer for question {i}. " * 160,
            (f"Context for question {i}. " * 100,),
            ("The first option.", "The second option."),
        )
        for i in range(3)
    )
    _, refs = controller._addressed_payload(items)
    windows = controller._cross_item_windows(items, payload_bytes=payload_bytes)
    for window in windows:
        assert len(window.payload.encode()) <= payload_bytes
        assert "self_answer_leakage" not in window.kinds

    for kind in ("answer_leakage", "duplicate_demand", "contradiction"):

        def relevant(first, second, kind=kind):
            return first.item_id != second.item_id and (
                (first.field != "mark_scheme" and second.field == "mark_scheme")
                if kind == "answer_leakage"
                else first.field == second.field == "prompt"
            )

        expected = {
            (a, b)
            for a, first in refs.items()
            for b, second in refs.items()
            if relevant(first, second)
        }
        actual = {
            (a, b)
            for w in windows
            if kind in w.kinds
            for a, first in w.references.items()
            for b, second in w.references.items()
            if relevant(first, second)
        }
        assert expected and actual == expected


def test_addressed_repeated_source_is_sent_once_without_losing_owners():
    controller = _controller()
    source = "Source excerpt: all devices use copper wiring."
    items = (
        controller.ReviewItem("1", "Explain a suitable cable.", "Copper", (source,)),
        controller.ReviewItem(
            "2", "Describe a cable property.", "Conductivity", (source,)
        ),
    )

    payload, references = controller._addressed_payload(items)

    rows = json.loads(payload)
    assert payload.count(source) == 1
    assert rows[0]["context"]["C1.1"] == source
    assert rows[1]["context"]["C2.1"] == {"same_text_as": "C1.1"}
    assert (references["C1.1"].item_id, references["C2.1"].item_id) == ("1", "2")
    assert references["C1.1"].text == references["C2.1"].text == source


def test_common_candidate_source_is_sent_once_per_window():
    controller = _controller()
    source = "Relevant source text " + "x" * 4500
    items = tuple(
        controller.ReviewItem(str(i), f"Question {i}", f"Answer {i}", context=(source,))
        for i in range(4)
    )
    reviewer = ScriptedReviewer({"findings": []})
    result = controller.review_and_repair_paper(
        items, reviewer, repair=lambda item, _: item
    )
    assert result.items == items
    assert len(reviewer.prompts) == 1 and reviewer.prompts[0].count(source) == 1
    payload = json.loads(reviewer.prompts[0].rsplit("\n", 1)[-1])
    assert all(
        row["context"] == [{"item_id": "0", "context_index": 0}] for row in payload[1:]
    )


def test_projection_keeps_candidate_context_choices_key_and_allocated_marks():
    from Backend.Core import assessment_package

    project = getattr(assessment_package, "whole_paper_review_items", None)
    assert project is not None, "review must use the same marked items as export"
    blueprint = {
        "sections": [
            {
                "options": [
                    {
                        "stimulus": ["The firm reports a 10% rise in sales."],
                        "questions": [
                            {
                                "number": "01",
                                "topic_id": "business",
                                "prompt": "Using the extract, which measure increased?",
                                "marks": 1,
                                "choices": ["Cost", "Sales"],
                                "correct_choice": 1,
                                "mark_scheme": ["Award one mark for option B."],
                            }
                        ],
                    }
                ]
            }
        ],
    }
    (item,) = project(blueprint, subject="business_aqa", paper_number="1")

    assert item.id == "01@sections.0.options.0.questions.0"
    assert item.prompt == "Using the extract, which measure increased?"
    assert item.context == ("The firm reports a 10% rise in sales.",)
    assert item.options == ("A. Cost", "B. Sales")
    assert "B. Sales" in item.mark_scheme
    assert "Award one mark for option B." in item.mark_scheme
    assert item.marks == 1


def test_review_projection_keeps_credit_without_duplicate_plain_rows():
    from Backend.Core.assessment_package import whole_paper_review_items

    answer = "Net profit fell despite higher revenue."
    row = {
        "text": answer,
        "marks": 2,
        "assessment_objective": "AO2",
        "alternatives": ["Higher costs outweighed sales growth."],
        "allow": [],
        "do_not_accept": ["Revenue declined."],
        "depends_on": ["row-1"],
    }
    quote = 'Accept "retained profit" where relevant.'
    quoted_row = {**row, "text": quote, "marks": 0}
    standalone = "A valid conclusion must use the source."
    blueprint = {
        "questions": [
            {
                "number": "01",
                "topic_id": "business",
                "prompt": "Explain the reported result.",
                "marks": 2,
                "mark_scheme": [answer, quote, standalone],
                "structured_mark_scheme": [row, quoted_row],
            }
        ]
    }
    (item,) = whole_paper_review_items(
        blueprint, subject="business_aqa", paper_number="1"
    )
    *plain, encoded = item.mark_scheme.splitlines()
    assert plain == [quote, standalone]
    assert json.loads(encoded) == [
        {key: value for key, value in point.items() if value != []}
        for point in (row, quoted_row)
    ]


def test_interrupted_whole_paper_review_resumes_only_exact_completed_windows(tmp_path):
    from dataclasses import replace

    from Backend.Core.assessment_checkpoints import AssessmentCheckpointStore
    from tests.test_assessment_checkpoints import identity

    controller = _controller()
    items = tuple(
        controller.ReviewItem(str(index), f"Question {index} " + "a" * 4_400, "Key")
        for index in range(3)
    )
    assert len(controller._review_windows(items)) == 3
    successful: dict[str, list[dict[str, Any]]] = {"findings": []}

    class InterruptedReviewer(ScriptedReviewer):
        def generate_json(self, prompt):
            if self.prompts:
                raise RuntimeError("provider quota reached after first response")
            return super().generate_json(prompt)

    path = tmp_path / "paper-wide-review.json"
    first = InterruptedReviewer(successful)
    with pytest.raises(RuntimeError, match="provider quota"):
        controller.review_and_repair_paper(
            items,
            first,
            repair=lambda item, _: item,
            window_checkpoint=AssessmentCheckpointStore(path, identity()),
        )
    resumed = ScriptedReviewer(successful, successful)
    reviewed = controller.review_and_repair_paper(
        items,
        resumed,
        repair=lambda item, _: item,
        window_checkpoint=AssessmentCheckpointStore(path, identity()),
    )
    assert reviewed.items == items
    assert len(resumed.prompts) == 2
    assert first.prompts[0] not in resumed.prompts

    changed = (replace(items[0], prompt=items[0].prompt + " changed."), *items[1:])
    fresh = ScriptedReviewer(successful, successful)
    assert (
        controller.review_and_repair_paper(
            changed,
            fresh,
            repair=lambda item, _: item,
            window_checkpoint=AssessmentCheckpointStore(path, identity()),
        ).items
        == changed
    )
    assert len(fresh.prompts) == 2


@pytest.mark.parametrize("recovers", [True, False])
def test_standard_review_retries_malformed_uncached_verdict(tmp_path, recovers):
    from Backend.Core.assessment_checkpoints import AssessmentCheckpointStore
    from tests.test_assessment_checkpoints import identity

    controller = _controller()
    items = _items(controller)
    valid = _leakage("merge sort")
    malformed = {"findings": [dict(valid["findings"][0])]}
    finding = malformed["findings"][0]
    finding["type"] = finding.pop("kind")
    del finding["reason"]
    reviewer = ScriptedReviewer(
        malformed, valid if recovers else malformed, {"findings": []}
    )
    path = tmp_path / "paper-review.json"
    repaired = controller.ReviewItem("2", "Count the comparisons.", "Four")
    repairs = []

    def repair(item, findings):
        repairs.append((item.id, findings[0].kind))
        return repaired

    def review(client):
        return controller.review_and_repair_paper(
            items,
            client,
            repair=repair,
            window_checkpoint=AssessmentCheckpointStore(path, identity()),
        )

    if recovers:
        assert review(reviewer).items == (items[0], repaired)
        assert repairs == [("2", "answer_leakage")]
        assert len(reviewer.prompts) == 3
        repairs.clear()
        resumed = ScriptedReviewer()
        assert review(resumed).items == (items[0], repaired)
        assert not resumed.prompts
        assert repairs == [("2", "answer_leakage")]
    else:
        with pytest.raises(ValueError, match="Field required"):
            review(reviewer)
        assert len(reviewer.prompts) == 2
        assert not path.exists()
        assert not repairs
    assert reviewer.prompts[0] in reviewer.prompts[1]
    assert reviewer.prompts[0] != reviewer.prompts[1]


def test_unverified_paper_review_citation_is_not_checkpointed(tmp_path):
    from Backend.Core.assessment_checkpoints import AssessmentCheckpointStore
    from tests.test_assessment_checkpoints import identity

    controller = _controller()
    items = _items(controller)
    path = tmp_path / "paper-wide-review.json"
    with pytest.raises(ValueError, match="source evidence"):
        controller.review_and_repair_paper(
            items,
            ScriptedReviewer(_leakage("This text was never sent.")),
            repair=lambda item, _: item,
            window_checkpoint=AssessmentCheckpointStore(path, identity()),
        )
    assert not path.exists()


def test_multipart_repair_rereviews_its_siblings_together():
    controller = _controller()
    items = (
        controller.ReviewItem("1", "Name the sorting algorithm.", "Merge sort"),
        controller.ReviewItem(
            "2", "The algorithm from question 1 is merge sort.", "Four"
        ),
        controller.ReviewItem("2b", "Explain the running time.", "One key comparison."),
    )
    reviewer = ScriptedReviewer(_leakage("merge sort"), {"findings": []})
    edited = (
        controller.ReviewItem("2", "Describe the next step.", "Four"),
        controller.ReviewItem(
            "2b", "Explain the cost of the next step.", "One key comparison."
        ),
    )

    def repair(item, findings):
        assert item.id == "2" and findings[0].target_id == "2"
        return edited

    result = controller.review_and_repair_paper(
        items, reviewer, repair=repair, owner=lambda item_id: item_id.removesuffix("b")
    )
    assert result.items == (items[0], *edited)
    assert result.repaired_ids == ("2", "2b")
    assert "Explain the cost of the next step." in reviewer.prompts[1]


def test_french_review_counts_every_invalid_provider_dispatch(monkeypatch):
    from Backend.Core.france.generation_budget import FrenchGenerationBudget
    from Backend.Core.providers import HostedLLMClient

    controller = _controller()
    client = HostedLLMClient(provider="ollama", model="fixture", api_key="")
    attempts = []

    def invalid_reply(*_args, **options):
        attempts.append(options.get("french_nsi", False))
        raise ValueError("Invalid JSON")

    monkeypatch.setattr(client, "_ollama", invalid_reply)
    budget = FrenchGenerationBudget(client)
    with pytest.raises(ValueError, match="Invalid JSON"):
        controller.review_and_repair_paper(
            _items(controller),
            budget,
            repair=lambda item, _: item,
            french_transport=True,
        )
    assert attempts == [True]
    assert budget.snapshot()["started_requests"] == 1


@pytest.mark.parametrize("staged_evidence", [False, True])
@pytest.mark.parametrize(
    ("limit", "maximum"), [("MAX_REQUESTS", 2), ("MAX_RESERVED_OUTPUT_TOKENS", 2048)]
)
def test_french_review_plan_must_fit_all_remaining_calls(
    monkeypatch, staged_evidence, limit, maximum
):
    from Backend.Core.france import generation_budget

    controller = _controller()
    items = tuple(
        controller.ReviewItem(str(i), f"Question {i}", f"Credit {i}: " + "x" * 4200)
        for i in range(3)
    )

    class LocalReviewer(RequestOnlyClient):
        def generate_request(self, request):
            return {"findings": []}

    monkeypatch.setattr(generation_budget, limit, maximum)
    budget = generation_budget.FrenchGenerationBudget(LocalReviewer())
    with pytest.raises(generation_budget.GenerationLimitError, match="limite"):
        controller.review_and_repair_paper(
            items,
            budget,
            repair=lambda item, _: item,
            french_transport=True,
            staged_evidence=staged_evidence,
        )
    assert budget.snapshot()["started_requests"] == 0
    assert budget.snapshot()["reserved_output_tokens"] == 0


def test_french_oversized_item_uses_staged_review_without_dropping_evidence():
    from Backend.Core.france.generation_budget import FrenchGenerationBudget

    controller = _controller()
    long_context = " ".join(
        f"Équipe {index} retient le résultat de cette étape." for index in range(245)
    )
    items = (
        controller.ReviewItem(
            "E1/1", "Expliquer la règle.", "Donner la règle correcte.", (long_context,)
        ),
        controller.ReviewItem("E2/1", "Identifier la structure.", "Une file."),
    )
    requests = []

    class LocalReviewer(RequestOnlyClient):
        def generate_request(self, request):
            requests.append(request)
            return {"findings": []}

    budget = FrenchGenerationBudget(LocalReviewer())
    result = controller.review_and_repair_paper(
        items, budget, repair=lambda item, _: item, french_transport=True
    )
    assert result.items == items
    assert 1 < len(requests) == budget.snapshot()["started_requests"]
    assert all(request.operation == "french_nsi_authoring" for request in requests)
    assert all(
        len(request.prompt.split("\n", 1)[-1].encode()) <= 12_000
        for request in requests
    )
    packets = [json.loads(request.prompt.split("\n", 1)[-1]) for request in requests]
    sent = {
        text
        for packet in packets
        for field, text, _owners in packet["references"]
        if field == "context"
    }
    assert sent == {
        long_context[start : start + 240] for start in range(0, len(long_context), 240)
    }


def test_french_review_can_choose_a_smaller_complete_plan_before_dispatch(monkeypatch):
    from Backend.Core.france import generation_budget

    controller = _controller()
    items = tuple(
        controller.ReviewItem(
            f"E{i + 1}/1",
            f"Question {i}",
            "".join(f"{i:02d}{index:04d}" for index in range(2900 // 6)),
            ("Faits partagés." * 10,),
        )
        for i in range(5)
    )
    requests = []

    class LocalReviewer(RequestOnlyClient):
        def generate_request(self, request):
            requests.append(request)
            return {"findings": []}

    monkeypatch.setattr(generation_budget, "MAX_REQUESTS", 5)
    budget = generation_budget.FrenchGenerationBudget(LocalReviewer())
    result = controller.review_and_repair_paper(
        items, budget, repair=lambda item, _: item, french_transport=True
    )
    assert result.items == items
    assert len(requests) == budget.snapshot()["started_requests"] == 5
    assert all(
        "references" in json.loads(request.prompt.split("\n", 1)[-1])
        for request in requests
    )


def test_uk_export_receipt_verifies_exact_reviewed_content(tmp_path):
    from Backend.Core import assessment_package

    controller = _controller()
    path = tmp_path / "paper.json"
    args: dict[str, Any] = dict(
        subject="fixture",
        paper_number="1",
        preview=False,
        provider="ollama",
        model="fixture",
    )
    blueprint = {
        "questions": [
            {
                "number": "1",
                "prompt": "State the capital of France.",
                "marks": 1,
                "mark_scheme": ["Award one mark for Paris."],
            }
        ]
    }
    items = assessment_package.whole_paper_review_items(
        blueprint, subject="fixture", paper_number="1"
    )
    assessed = controller.ReviewedPaper(items, (items[0].id,))
    assessment_package.write_assessment_package(
        blueprint,
        path,
        **args,
        whole_paper_review=assessed,
    )
    report = assessment_package.validate_assessment_package(
        path,
        **args,
        require_whole_paper_review=True,
    )
    assert report["whole_paper_review"]["repaired_ids"] == ["1@questions.0"]
    package = json.loads(path.read_text())
    package["whole_paper_review"]["reviewed_content_sha256"] = "0" * 64
    path.write_text(json.dumps(package))
    with pytest.raises(ValueError, match="review evidence"):
        assessment_package.validate_assessment_package(path, **args)
    package.pop("whole_paper_review")
    path.write_text(json.dumps(package))
    assessment_package.validate_assessment_package(path, **args)
    with pytest.raises(ValueError, match="review evidence"):
        assessment_package.validate_assessment_package(
            path, **args, require_whole_paper_review=True
        )


def test_staged_aqa_rechecks_same_item_findings_against_printed_evidence():
    from Backend.Core import whole_paper_review as controller
    from Backend.Core.paper_review_contract import BoundedStagedReview

    item = controller.ReviewItem(
        "1@part",
        "State two characteristics that distinguish a binary tree from a graph.",
        "A tree has a root and no cycles. Each other node has one parent.",
        marks=2,
    )

    class Reviewer:
        def generate_json(self, prompt):
            if "Verify one proposed defect independently" in prompt:
                assert "cited printed clue" in prompt
                assert "examiner answer" not in prompt
                return {"verdict": "unsubstantiated", "printed_quote": ""}
            return {
                "findings": [
                    {
                        "kind": "self_answer_leakage",
                        "target_ref": "P1.1",
                        "peer_ref": "K1.1",
                        "reason": "The answer key gives away that a tree has a root.",
                    }
                ]
            }

    policy = BoundedStagedReview(12_000, verify_same_item_findings=True)

    def scan(printed, reviewer):
        return controller._findings(
            (printed,),
            reviewer,
            french_transport=False,
            reference_evidence=False,
            staged_evidence=policy,
            window_checkpoint=None,
            check_finding=None,
        )

    assert scan(item, Reviewer()) == ()

    class ConfirmedReviewer(Reviewer):
        def generate_json(self, prompt):
            if "Verify one proposed defect independently" in prompt:
                return {
                    "verdict": "confirmed",
                    "printed_quote": "A tree has a root and no cycles.",
                }
            return super().generate_json(prompt)

    leaked = controller.replace(
        item, prompt="A tree has a root and no cycles. State two properties of a tree."
    )
    findings = scan(leaked, ConfirmedReviewer())
    assert len(findings) == 1
    assert findings[0].target_quote == "A tree has a root and no cycles."


def test_staged_aqa_rechecks_cross_item_clue_without_the_key():
    from Backend.Core import whole_paper_review as controller
    from Backend.Core.paper_review_contract import BoundedStagedReview

    first = controller.ReviewItem(
        "1@part", "The server uses a queue. Name one benefit.", "Faster sharing."
    )
    second = controller.ReviewItem("2@part", "State the capital of Greece.", "Athens.")

    class Reviewer:
        defect_present = False

        def generate_json(self, prompt):
            if "printed_quote" in prompt:
                assert "cited printed clue" in prompt
                assert "examiner answer" not in prompt
                return {
                    "verdict": "confirmed"
                    if self.defect_present
                    else "unsubstantiated",
                    "printed_quote": "Athens is the Greek capital."
                    if self.defect_present
                    else "",
                }
            if "for these findings only: answer_leakage." not in prompt:
                return {"findings": []}
            return {
                "findings": [
                    {
                        "kind": "answer_leakage",
                        "target_ref": "P1.1",
                        "peer_ref": "K2.1",
                        "reason": "The first task supposedly gives the second answer.",
                    }
                ]
            }

    def scan(item, reviewer):
        return controller._findings(
            (item, second),
            reviewer,
            french_transport=False,
            reference_evidence=False,
            staged_evidence=BoundedStagedReview(
                12_000, verify_cross_item_findings=True
            ),
            window_checkpoint=None,
            check_finding=None,
        )

    reviewer = Reviewer()
    assert scan(first, reviewer) == ()
    reviewer.defect_present = True
    disclosed = controller.replace(first, prompt="Athens is the Greek capital.")
    assert len(scan(disclosed, reviewer)) == 1


def test_duplicate_recheck_compares_printed_tasks_before_unshared_sources():
    from Backend.Core import whole_paper_review as controller

    calculation = controller.ReviewItem(
        "1@part",
        "Calculate the percentage change in the index.",
        "The change is 12.5%.",
        ("The index increased from 80 to 90.",),
    )
    essay = controller.ReviewItem(
        "2@part",
        "Explain how heuristics can affect choices.",
        "Credit bounded rationality.",
    )
    finding = controller.PaperFinding(
        kind="duplicate_demand",
        target_id=calculation.id,
        peer_id=essay.id,
        target_quote=calculation.prompt,
        peer_quote=essay.prompt,
        reason="The tasks supposedly ask for the same answer.",
    )

    class Reviewer:
        def generate_json(self, prompt):
            payload = json.loads(prompt.split("\n", 1)[1])
            assert "mark_scheme" not in payload
            if "first" in payload:
                assert payload["first"] == calculation.prompt
                assert set(payload) == {"first", "second"}
                return {"same_task": payload["second"] != essay.prompt}
            assert payload["first_source"] == list(calculation.context)
            assert payload["second_source"] == ["The index increased from 95 to 115."]
            return {"relationship": "different_work"}

    reviewer = Reviewer()
    assert not controller._verify_cross_item_finding(
        finding, calculation, essay, reviewer, None
    )
    matching = controller.replace(calculation, id=essay.id)
    assert controller._verify_cross_item_finding(
        finding.model_copy(update={"peer_quote": matching.prompt}),
        calculation,
        matching,
        reviewer,
        None,
    )
    differing_inputs = controller.replace(
        matching, context=("The index increased from 95 to 115.",)
    )
    assert not controller._verify_cross_item_finding(
        finding.model_copy(update={"peer_quote": matching.prompt}),
        calculation,
        differing_inputs,
        reviewer,
        None,
    )


def test_contradiction_recheck_distinguishes_open_questions_from_asserted_facts():
    from Backend.Core import whole_paper_review as controller

    left = controller.ReviewItem(
        "1@part",
        "Discuss the view that depreciation can improve the trade balance.",
        "Examiner credit.",
        ("Exchange rates changed in a regional case.",),
    )
    right = controller.ReviewItem(
        "2@part", "Explain how interest rates can reduce inflation.", "Examiner credit."
    )
    finding = controller.PaperFinding(
        kind="contradiction",
        target_id=left.id,
        peer_id=right.id,
        target_quote=left.prompt,
        peer_quote=right.prompt,
        reason="The policy questions supposedly contradict one another.",
    )

    class Reviewer:
        def generate_json(self, prompt):
            instructions, data = prompt.split("\n", 1)
            assert "mutually exclusive facts" in instructions
            packet = json.loads(data)
            assert packet == {"first": left.prompt, "second": right.prompt}
            assert "Examiner credit" not in prompt
            return {"relationship": "compatible", "first_quote": "", "second_quote": ""}

    assert not controller._verify_cross_item_finding(
        finding, left, right, Reviewer(), None
    )


@pytest.mark.parametrize(
    ("first_prompt", "second_prompt"),
    [
        (
            "Using Extract 2, evaluate whether the 30-day trade credit would improve financial performance at Harbour Analytics.",
            "Using Extract 1, evaluate whether the introductory discount would improve long-term performance at Cobalt Learning.",
        ),
        (
            "Using Extract 1, evaluate whether the proposed policy would improve resource allocation.",
            "Using Extracts 2 and 3, evaluate whether shifts in demand and supply or expectations better explain the index changes.",
        ),
        (
            "Using Extract 2, analyse how the automatic quality checks could affect operating costs at Elm Health.",
            "Using Extract 3, analyse how the distribution partnership could affect the rate of revenue growth at Harbour Analytics.",
        ),
        (
            "Discuss problem decomposition for the community transport service with delayed records. "
            "Weigh technical effects, user risks and alternatives. Justify using pre-deployment evidence.",
            "Develop pseudocode to search an array. Return an index of -1 if there is no match.",
        ),
    ],
)
def test_contradiction_recheck_recognises_open_source_instructions(
    first_prompt, second_prompt
):
    controller = _controller()
    first = controller.ReviewItem(
        "1@part",
        first_prompt,
        "Private credit.",
    )
    second = controller.ReviewItem(
        "2@part",
        second_prompt,
        "Private credit.",
    )
    finding = controller.PaperFinding(
        kind="contradiction",
        target_id=first.id,
        peer_id=second.id,
        target_quote=first.prompt,
        peer_quote=second.prompt,
        reason="The tasks supposedly make incompatible assertions.",
    )
    assert not controller._verify_cross_item_finding(
        finding, first, second, object(), None
    )


@pytest.mark.parametrize(
    ("first_quote", "second_quote", "confirmed"),
    [
        ("the store employed 40 people", "the store employed 20 people", True),
        ("Calculate revenue per employee.", "Calculate profit per employee.", False),
        ("What was revenue per employee?", "the store employed 20 people", False),
        (
            "Use relevant economic theory and your economic knowledge.",
            "With the help of a correctly labelled diagram",
            False,
        ),
        ("the store employed 30 people", "the store employed 20 people", None),
    ],
)
def test_contradiction_recheck_requires_two_printed_assertions(
    first_quote, second_quote, confirmed
):
    controller = _controller()
    left = controller.ReviewItem(
        "1@part",
        "In 2025 the store employed 40 people. Calculate revenue per employee. "
        "What was revenue per employee? Use relevant economic theory and your economic knowledge.",
        "Private credit.",
    )
    right = controller.ReviewItem(
        "2@part",
        "In 2025 the store employed 20 people. Calculate profit per employee. "
        "With the help of a correctly labelled diagram, explain the difference.",
        "Private credit.",
    )
    finding = controller.PaperFinding(
        kind="contradiction",
        target_id=left.id,
        peer_id=right.id,
        target_quote=left.prompt,
        peer_quote=right.prompt,
        reason="Employee counts conflict.",
    )

    class Reviewer:
        def generate_json(self, prompt):
            assert "Private credit" not in prompt
            return {
                "relationship": "incompatible",
                "first_quote": first_quote,
                "second_quote": second_quote,
            }

    if confirmed is None:
        with pytest.raises(ValueError, match="printed evidence on both sides"):
            controller._verify_cross_item_finding(
                finding, left, right, Reviewer(), None
            )
    else:
        assert (
            controller._verify_cross_item_finding(
                finding, left, right, Reviewer(), None
            )
            is confirmed
        )


def test_contradiction_recheck_refuses_an_interrogative_as_an_assertion():
    controller = _controller()
    left = controller.ReviewItem(
        "7@part",
        "The poorest group's income share changes from 20% to 25%, while the richest "
        "group's share changes from 45% to 38%. What does this evidence suggest?",
        "Private credit.",
    )
    right = controller.ReviewItem(
        "8@part",
        "Which behaviour is most consistent with bounded rationality?",
        "Private credit.",
    )
    finding = controller.PaperFinding(
        kind="contradiction",
        target_id=left.id,
        peer_id=right.id,
        target_quote=left.prompt,
        peer_quote=right.prompt,
        reason="The claims supposedly conflict.",
    )

    class Reviewer:
        def generate_json(self, prompt):
            pytest.fail(
                "A standalone interrogative should not go to contradiction review"
            )

    assert not controller._verify_cross_item_finding(
        finding, left, right, Reviewer(), None
    )


@pytest.mark.parametrize("paper", ["1", "2"])
def test_ocr_computing_verifies_claims_before_repairing_fixed_tasks(paper):
    from ocrcsgen.cli import ADAPTER

    policy = ADAPTER.staged_paper_review(ADAPTER.load_rule(paper))
    assert policy.verify_same_item_findings
    assert policy.verify_cross_item_findings


def test_option_leak_verification_sees_all_unmarked_choices_and_keeps_real_clues():
    controller = _controller()
    source = controller.ReviewItem(
        "1",
        "Which city hosted the games?",
        "Paris",
        options=("A. Athens", "B. Paris", "C. Rome", "D. London"),
    )
    other = controller.ReviewItem("2", "Name the capital of Greece.", "Athens")
    finding = controller.PaperFinding(
        kind="answer_leakage",
        target_id="1",
        peer_id="2",
        target_quote="A. Athens",
        peer_quote="Athens",
        reason="Repeated answer",
    )
    reviewer = ScriptedReviewer(
        {"verdict": "unsubstantiated", "printed_quote": ""},
        {"verdict": "confirmed", "printed_quote": "Athens is the capital of Greece"},
    )
    verify = controller._verify_printed_finding
    assert verify(finding, other, reviewer, None, clue_source=source) is None
    evidence = json.loads(reviewer.prompts[0].rsplit("\n", 1)[1])
    assert evidence["source task"] == source.prompt
    assert evidence["source choices"].splitlines() == list(source.options)
    text = "A. Athens is the capital of Greece"
    leak = finding.model_copy(update={"target_quote": text})
    marked = controller.ReviewItem(
        "1", source.prompt, "Paris", options=(text, *source.options[1:])
    )
    assert verify(leak, other, reviewer, None, clue_source=marked) is not None


@pytest.mark.parametrize("paper", ["1", "2"])
def test_ocr_economics_uses_bounded_numbered_citation_review(paper):
    from ocregen.cli import ADAPTER

    policy = ADAPTER.staged_paper_review(ADAPTER.load_rule(paper))
    assert policy.numbered_references
    assert policy.verify_same_item_findings and policy.verify_cross_item_findings


def test_shared_extract_clue_review_restores_context_without_disclosing_key():
    controller = _controller()
    shared = "Household consumption fell. Firms reported spare capacity."
    source = controller.ReviewItem(
        "1", "Identify a trend.", "Falling.", context=(shared,)
    )
    task = controller.ReviewItem(
        "2", "Explain the impact on jobs.", "Private key", context=(shared,)
    )
    finding = controller.PaperFinding(
        kind="answer_leakage",
        target_id="1",
        peer_id="2",
        target_quote="sehold consumption fell.",
        peer_quote="Private key",
        reason="The source repeats a premise.",
    )
    reviewer = ScriptedReviewer(
        {"verdict": "unsubstantiated", "printed_quote": ""},
        {"verdict": "confirmed", "printed_quote": "consumption fell"},
    )
    verify = controller._verify_printed_finding
    assert verify(finding, task, reviewer, None, clue_source=source) is None
    evidence = json.loads(reviewer.prompts[0].rsplit("\n", 1)[1])
    assert evidence["source passage"] == shared
    assert evidence["shared passage"] is True
    assert "Private key" not in reviewer.prompts[0]
    # Shared text can still disclose an answer to a different task.
    assert verify(finding, source, reviewer, None, clue_source=source) is not None


@pytest.mark.parametrize(
    ("clue", "quote"),
    [
        ("Return the count and last matching index.", ""),
        ("A trace table records variable values.", "records variable values"),
    ],
)
def test_complete_clue_appears_once_and_can_still_disclose_an_answer(clue, quote):
    controller = _controller()
    source = controller.ReviewItem("1", clue, "Private source key")
    task = controller.ReviewItem("2", "Explain a trace table.", "Private task key")
    finding = controller.PaperFinding(
        kind="answer_leakage",
        target_id="1",
        peer_id="2",
        target_quote=clue,
        peer_quote=task.mark_scheme,
        reason="Possible disclosure.",
    )
    reviewer = ScriptedReviewer(
        {"verdict": "confirmed" if quote else "unsubstantiated", "printed_quote": quote}
    )
    result = controller._verify_printed_finding(
        finding, task, reviewer, None, clue_source=source
    )
    assert (result is not None) == bool(quote)
    assert json.loads(reviewer.prompts[0].rsplit("\n", 1)[1]) == {
        "task": task.prompt,
        "cited printed clue": clue,
    }
