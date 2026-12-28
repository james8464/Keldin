"""Check candidate selection, complete review windows, and exact printed evidence."""

import json
from dataclasses import replace

import pytest

from Backend.Core import exam_blueprints as bp
from Backend.Core import whole_paper_review as review
from Backend.Core.assessment_checkpoints import AssessmentCheckpointStore
from Backend.Core.assessment_contracts import AssessmentContract
from tests.test_assessment_checkpoints import identity
from tests.test_exam_blueprints import paper, rule
from tests.test_whole_paper_review import ScriptedReviewer, _items, _leakage


@pytest.mark.parametrize(
    ("index", "reason"),
    [(0, "out of range"), (3, "out of range"), (1, "complete option")],
)
def test_option_overrides_cannot_change_printed_scope(index, reason):
    source = rule().sections[0]
    with pytest.raises(ValueError, match=reason):
        bp.SectionRule.model_validate(
            {**source.model_dump(), "question_overrides": {index: []}}
        )
    if index != 1:
        with pytest.raises(ValueError, match="out of range"):
            bp.resolve_question_rules(source, index)


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("sections", [], "no sections"),
        ("allowed_topic_ids", set(), "no allowed topics"),
        ("allowed_topic_ids", {"unlisted"}, "unknown topics"),
        ("sections", rule().sections * 2, "repeats section"),
        ("answer_options", 3, "more options than printed"),
        ("assessment_objectives", {"AO1": 5}, "AO marks do not total"),
    ],
)
def test_invalid_blueprint_rejected_before_render(field, value, reason):
    config = rule()
    section = config.sections[0]
    owner = next(
        o for o in (config, section, section.questions[0]) if hasattr(o, field)
    )
    setattr(owner, field, value)
    with pytest.raises(ValueError, match=reason):
        bp.validate_rule(config, {"a"})


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("paper_code", "other", "identity"),
        ("sections", [], "section count"),
        ("id", "other", "expected section"),
        ("answer_options", 2, "selection topology"),
        ("answer_options", True, "selection topology"),
        ("candidate_marks", 10.0, "selection topology"),
        ("options", [], "has 0 options"),
        ("questions", [], "wrong question count"),
        ("chart_values", [1.0], "invalid chart data"),
        ("kind", "other", "does not match rule"),
        (
            "contract",
            AssessmentContract(
                item_id="q", marks=10, assessment_objectives={"AO1": 10}
            ),
            "assessment contract",
        ),
    ],
)
def test_edited_paper_cannot_drift_from_rule(field, value, reason):
    generated = paper()
    section = generated.sections[0]
    option = section.options[0]
    owner = next(
        o
        for o in (generated, section, option, option.questions[0])
        if hasattr(o, field)
    )
    setattr(owner, field, value)
    with pytest.raises(ValueError, match=reason):
        bp.validate_generated_paper(generated, rule(), {"a"})


@pytest.mark.parametrize(
    ("field", "value"), [("answer_options", True), ("candidate_marks", 10.0)]
)
def test_replay_rejects_equivalent_numbers_of_the_wrong_type(field, value):
    data = paper().model_dump(mode="json")
    assert bp.GeneratedPaper.model_validate(data) == paper()
    data["sections"][0]["options"][0]["selection_context"][field] = value
    with pytest.raises(ValueError, match="selection context is stale"):
        bp.GeneratedPaper.model_validate_json(json.dumps(data))


def test_missing_selection_metadata_cannot_supply_total():
    section = paper().sections[0]
    section.candidate_marks = None
    with pytest.raises(ValueError, match="Missing candidate marks"):
        section.require_candidate_marks()


@pytest.mark.parametrize(
    ("damage", "reason"),
    [
        ("total", "does not trace every mark"),
        ("objective", "without an assessment objective"),
        ("allocation", "structured scheme AO"),
        ("duplicate", "repeats a mark-scheme point"),
    ],
)
def test_stored_mark_allocations_checked_against_rules(damage, reason):
    config = rule()
    generated = paper()
    bp.validate_generated_paper(generated, config, {"a"})
    points = generated.sections[0].options[0].questions[0].structured_mark_scheme
    if damage == "total":
        points[0].marks += 1
    elif damage == "objective":
        points[0].assessment_objective = None
    elif damage == "allocation":
        points[0].assessment_objective = "other"
    else:
        points[1].text = "  " + points[0].text.upper()
    with pytest.raises(ValueError, match=reason):
        bp.validate_generated_paper(generated, config, {"a"})


def test_internal_revalidation_detects_objectives_that_no_longer_total():
    config = rule()
    bp.validate_rule(config, {"a"})
    section = config.sections[0]
    slot = section.questions[0]
    slot.assessment_objectives = {"AO1": 9}
    option = paper().sections[0].options[0]
    with pytest.raises(ValueError, match="assessment objectives total"):
        bp._validate_generated_question(
            option.questions[0],
            slot,
            rule=config,
            section_rule=section,
            option=option,
            seen_prompts=set(),
        )


@pytest.mark.parametrize(
    ("key", "answer", "reason"),
    [
        (4, "sales", "invalid multiple-choice"),
        (0, "purchases", "scheme does not identify"),
    ],
)
def test_legacy_choice_must_identify_the_printed_answer(key, answer, reason):
    config = rule()
    section = config.sections[0]
    slot = bp.multiple_choice_rule("AO1", "retrieve", "none")
    section.questions = [slot]
    config.total_marks = section.option_marks = 1
    bp.validate_rule(config, {"a"})
    option = paper().sections[0].options[0]
    question = option.questions[0].model_copy(
        update={
            "rule_id": slot.id,
            "marks": 1,
            "kind": slot.kind,
            "command_word": slot.command_word,
            "prompt": "Which account is credited?",
            "choices": ["sales", "purchases", "bank", "cash"],
            "correct_choice": key,
            "mark_scheme": [answer],
        }
    )
    with pytest.raises(ValueError, match=reason):
        bp._validate_generated_question(
            question,
            slot,
            rule=config,
            section_rule=section,
            option=option,
            seen_prompts=set(),
        )


def test_level_anchors_are_distinct_from_guidance_in_point_projection():
    q = paper().sections[0].options[0].questions[0]
    q.assessment_objectives = {"AO1": 10}
    q.mark_scheme = ["Level 1 summary", "State the correct relationship."]
    anchor, point = bp._structured_scheme(q)
    assert (anchor.credit_type, anchor.marks) == ("level", 0)
    assert (point.credit_type, point.marks) == ("point", 10)


def test_window_planner_splits_between_groups_without_losing_pairs(monkeypatch):
    from itertools import combinations

    items = tuple(review.ReviewItem(str(i), "Prompt", "Answer") for i in range(5))
    monkeypatch.setattr(review, "_REQUEST_BYTES", 4)

    def encode(batch):
        return "".join(i.id for i in batch)

    windows = review._review_windows(items, encode)
    assert [payload for _, payload in windows] == ["0123", "014", "234"]
    assert {pair for batch, _ in windows for pair in combinations(batch, 2)} == set(
        combinations(items, 2)
    )
    with pytest.raises(ValueError, match="exceeds the request budget"):
        review._review_windows(items[:2], lambda batch: "x" * 5)


@pytest.mark.parametrize(
    ("planner", "limit_name"),
    [
        (review._within_item_windows, "_MAX_ITEM_WINDOWS"),
        (review._cross_item_windows, "_MAX_CROSS_WINDOWS"),
    ],
)
def test_dispatch_limit_fails_before_any_partial_window(
    monkeypatch, planner, limit_name
):
    monkeypatch.setattr(review, limit_name, 0)
    with pytest.raises(ValueError, match="request count budget"):
        planner(_items(review))


def test_no_review_without_key_or_when_a_batch_exceeds_bytes():
    item = review.ReviewItem("1", "Identify the output.", "")
    with pytest.raises(ValueError, match="visible and marking"):
        review._within_item_windows((item,))
    _, refs = review._addressed_payload((item,))
    with pytest.raises(ValueError, match="staged paper review exceeds"):
        review._batch_review_windows(
            (item,), [refs], frozenset({"credit_mismatch"}), payload_bytes=3
        )
    no_peer = review._reference_verdict_schema(refs)
    assert no_peer["properties"]["findings"]["maxItems"] == 0


def test_reference_schema_cannot_exceed_its_own_budget():
    refs = {
        f"P1.{i}": review._SourceReference("1", "prompt", "Specific question")
        for i in range(7000)
    }
    refs["K1.1"] = review._SourceReference("1", "mark_scheme", "Specific answer")
    with pytest.raises(ValueError, match="schema exceeds"):
        review._reference_verdict_schema(refs)


@pytest.mark.parametrize("repaired", [("1", "1"), ("3",)])
def test_receipt_requires_distinct_repaired_questions_from_this_paper(repaired):
    with pytest.raises(ValueError, match="Invalid whole-paper review"):
        review.ReviewedPaper(_items(review), repaired).receipt()


@pytest.mark.parametrize(
    ("options", "reason"),
    [
        ({"reference_evidence": True, "staged_evidence": True}, "only one"),
        ({"reference_evidence": True, "window_checkpoint": object()}, "standard UK"),
    ],
)
def test_mutually_exclusive_review_modes(options, reason):
    with pytest.raises(ValueError, match=reason):
        review.review_and_repair_paper(
            _items(review), ScriptedReviewer(), repair=lambda *_: None, **options
        )


def test_review_cannot_change_identity_or_tariff_during_repair():
    first, second = _items(review)
    with pytest.raises(ValueError, match="distinct, complete items"):
        review.review_and_repair_paper(
            (first, first), ScriptedReviewer(), repair=lambda *_: None
        )
    with pytest.raises(review.PaperRepairRejected):
        review.review_and_repair_paper(
            (first, second),
            ScriptedReviewer(_leakage("merge sort")),
            repair=lambda item, _: replace(item, prompt="Changed", marks=2),
        )


def test_invalid_peer_citation_and_unrelated_duplicate_are_not_combined():
    peer, target = _items(review)
    leak = review.PaperFinding.model_validate(_leakage("merge sort")["findings"][0])
    with pytest.raises(ValueError, match="peer quote"):
        review.validate_finding_evidence(
            leak.model_copy(update={"peer_quote": "Missing"}),
            {i.id: i for i in (peer, target)},
        )
    other = leak.model_copy(update={"kind": "duplicate_demand", "peer_id": "3"})
    assert not review._same_leak_evidence(other, leak)


@pytest.fixture
def credit_case():
    item = review.ReviewItem(
        "Q",
        "Name two sorting algorithms.",
        "Merge sort\nR. Linear search\nAll marks 2",
        marks=2,
    )
    finding = review.PaperFinding(
        kind="credit_mismatch",
        target_id="Q",
        peer_id="Q",
        target_quote="sorting",
        peer_quote="Merge sort",
        reason="Only one algorithm earns credit.",
    )
    return item, finding


@pytest.mark.parametrize("covered", [False, True])
def test_credit_review_separates_exclusions_and_replays_checked_evidence(
    tmp_path, credit_case, covered
):
    item, finding = credit_case
    reviewer = ScriptedReviewer(
        {
            "marking_covers_task": covered,
            "unmatched_requirement": "" if covered else "two sorting algorithms",
        }
    )
    for _ in range(2):
        checkpoint = AssessmentCheckpointStore(tmp_path / "review.json", identity())
        result = review._verify_printed_finding(finding, item, reviewer, checkpoint)
        if covered:
            assert result is None
        else:
            assert result.target_quote == "two sorting algorithms"
    assert len(reviewer.prompts) == 1
    packet = json.loads(reviewer.prompts[0].splitlines()[-1])
    assert packet == {
        "candidate_task": item.prompt,
        "credit": ["Merge sort"],
        "exclusions": ["Linear search"],
        "stated_marks": 2,
    }


@pytest.mark.parametrize(
    ("covered", "reason"), [(False, "actual printed"), (True, "unsubstantiated")]
)
def test_unverified_credit_quotes_cannot_be_cached(credit_case, covered, reason):
    item, finding = credit_case
    reviewer = ScriptedReviewer(
        {"marking_covers_task": covered, "unmatched_requirement": "Unprinted task"}
    )
    with pytest.raises(ValueError, match=reason):
        review._verify_printed_finding(finding, item, reviewer, None)


def test_credit_review_rejects_excessive_evidence_without_dispatch(
    monkeypatch, credit_case
):
    item, finding = credit_case
    monkeypatch.setattr(review, "_REQUEST_BYTES", 9)
    with pytest.raises(ValueError, match="same-item finding evidence"):
        review._verify_printed_finding(finding, item, ScriptedReviewer(), None)


def test_leakage_review_displays_all_choices_without_flagging_the_key():
    peer, target = _items(review)
    peer = replace(peer, options=("Merge sort", "Bubble sort"))
    leak = review.PaperFinding.model_validate(_leakage("merge sort")["findings"][0])
    client = ScriptedReviewer({"verdict": "unsubstantiated", "printed_quote": ""})
    assert (
        review._verify_printed_finding(leak, peer, client, None, clue_source=target)
        is None
    )
    payload = json.loads(client.prompts[0].splitlines()[-1])
    assert payload["task choices"] == list(peer.options)
    assert "mark_scheme" not in payload


def test_compatible_claims_are_replayed_and_never_truncated(tmp_path, monkeypatch):
    first = review.ReviewItem("1", "Demand increased.", "Yes")
    second = review.ReviewItem("2", "Price increased.", "Yes")
    finding = review.PaperFinding(
        kind="contradiction",
        target_id="1",
        peer_id="2",
        target_quote=first.prompt,
        peer_quote=second.prompt,
        reason="Check joint change.",
    )
    client = ScriptedReviewer(
        {"relationship": "compatible", "first_quote": "", "second_quote": ""}
    )
    check = review._verify_cross_item_finding
    assert not check(
        finding,
        replace(first, prompt="Which change?", options=(first.prompt,)),
        second,
        client,
        None,
    )
    packet = {"first": first.prompt, "second": second.prompt}
    monkeypatch.setattr(
        review, "_REQUEST_BYTES", len(review._compact_json(packet).encode())
    )
    for _ in range(2):
        checkpoint = AssessmentCheckpointStore(tmp_path / "claims.json", identity())
        assert not check(finding, first, second, client, checkpoint)
    assert len(client.prompts) == 1
    assert json.loads(client.prompts[0].splitlines()[-1]) == packet
    monkeypatch.setattr(review, "_REQUEST_BYTES", 8)
    with pytest.raises(ValueError, match="cross-item finding evidence"):
        check(finding, first, second, client, None)


@pytest.mark.parametrize("confirmed", [False, True])
def test_staged_cross_task_checks_confirm_duplicate_demand_only_after_review(confirmed):
    items = (
        review.ReviewItem("one", "Describe how sorting works.", "Order the values."),
        review.ReviewItem("two", "Describe how to sort values.", "Compare two values."),
    )

    class Reviewer:
        def generate_json(self, prompt):
            if "Compare the work" in prompt:
                return {"relationship": "same_work" if confirmed else "different_work"}
            if (
                "duplicate_demand"
                not in prompt.split("for these findings only: ")[-1].split(".")[0]
            ):
                return {"findings": []}
            return {
                "findings": [
                    {
                        "kind": "duplicate_demand",
                        "target_ref": "P1.1",
                        "peer_ref": "P2.1",
                        "reason": "Both tasks require identical work.",
                    }
                ]
            }

    findings = review._findings(
        items,
        Reviewer(),
        french_transport=False,
        reference_evidence=False,
        staged_evidence=review.BoundedStagedReview(
            12000, verify_cross_item_findings=True
        ),
        window_checkpoint=None,
        check_finding=None,
    )
    assert [f.kind for f in findings] == (["duplicate_demand"] if confirmed else [])


@pytest.mark.parametrize("mode", ["bytes", "requests"])
def test_explicit_reference_mode_does_not_fallback_after_preflight_failure(
    monkeypatch, mode
):
    client = ScriptedReviewer()
    budget = review.FrenchGenerationBudget(client)
    if mode == "bytes":
        monkeypatch.setattr(review, "_REQUEST_BYTES", 1)
        error = review._WholeItemBudgetError
    else:
        import Backend.Core.france.generation_budget as limits

        monkeypatch.setattr(limits, "MAX_REQUESTS", 0)
        error = review.GenerationLimitError
    with pytest.raises(error):
        review.review_and_repair_paper(
            _items(review),
            budget,
            repair=lambda *_: None,
            reference_evidence=True,
            french_transport=True,
        )
    assert not client.prompts


def test_wrong_owner_without_checkpoint_does_not_start_an_unrecorded_retry():
    items = _items(review)
    window = next(
        w for w in review._cross_item_windows(items) if w.kinds == {"answer_leakage"}
    )
    reviewer = ScriptedReviewer(
        {
            "findings": [
                {
                    "kind": "answer_leakage",
                    "target_ref": "P1.1",
                    "peer_ref": "K1.1",
                    "reason": "Incorrectly identifies a different question.",
                }
            ]
        }
    )
    with pytest.raises(review._ReviewOwnerMismatch):
        review._review_staged(
            window,
            reviewer,
            french_transport=False,
            presented={item.id: item for item in items},
            window_checkpoint=None,
        )
    assert len(reviewer.prompts) == 1


def test_whole_item_group_limit_rejects_excessive_pairwise_work(monkeypatch):
    monkeypatch.setattr(review, "_REQUEST_BYTES", 2)
    items = tuple(
        review.ReviewItem(str(i), "Prompt", "Answer")
        for i in range(review._MAX_GROUPS + 1)
    )
    with pytest.raises(review._WholeItemBudgetError, match="request count budget"):
        review._review_windows(items, lambda batch: "x" * len(batch))


def test_explicit_award_instruction_still_receives_allocated_credit():
    question = paper().sections[0].options[0].questions[0]
    question.assessment_objectives = {"AO1": 1}
    question.marks = 1
    question.mark_scheme = ["Award one mark for identifying an increase in supply."]
    (point,) = bp._structured_scheme(question)
    assert point.text == question.mark_scheme[0]
    assert (point.marks, point.assessment_objective) == (1, "AO1")


@pytest.mark.parametrize("preserve", [True, False])
def test_exclusion_only_scheme_cannot_receive_marks(preserve):
    generated = paper()
    config = rule()
    q = generated.sections[0].options[0].questions[0]
    if preserve:
        bp.validate_generated_paper(generated, config, {"a"})
    q.mark_scheme = [
        " Ignore references to cost.",
        "DO NOT   ACCEPT output without explanation.",
    ]
    with pytest.raises(ValueError, match="exclusion"):
        bp.validate_generated_paper(generated, config, {"a"})


def test_exclusion_preceding_conditional_award_never_receives_credit():
    generated = paper()
    q = generated.sections[0].options[0].questions[0]
    q.mark_scheme = [
        "Do not credit an unsupported conclusion.",
        "Award marks if the effect on supply is explained.",
    ]
    bp.validate_generated_paper(generated, rule(), {"a"})
    exclusion, *credit = q.structured_mark_scheme
    assert exclusion.credit_type == "guidance" and exclusion.marks == 0
    assert sum(point.marks for point in credit) == q.marks
    assert all(point.text.startswith("Award marks if") for point in credit)


def test_replayed_structured_point_cannot_credit_an_exclusion():
    generated = paper()
    config = rule()
    bp.validate_generated_paper(generated, config, {"a"})
    q = generated.sections[0].options[0].questions[0]
    q.structured_mark_scheme[0].text = "Do not award for repeating the question."
    with pytest.raises(ValueError, match="credits an exclusion"):
        bp.validate_generated_paper(generated, config, {"a"})


def test_unvalidated_point_only_projection_rejects_an_exclusion():
    q = paper().sections[0].options[0].questions[0]
    q.mark_scheme = ["Ignore: guesses."]
    with pytest.raises(ValueError, match="exclusions"):
        bp._structured_scheme(q)
