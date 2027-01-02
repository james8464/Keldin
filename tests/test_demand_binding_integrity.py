"""Reference identity and review boundaries for generated computer science items."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from cspapergen import ollama_client as cs
from cspapergen.generator import build_paper2_blueprint, build_topic_question_bank
from cspapergen.models import MultipleChoiceOption
from cspapergen.syllabus import load_syllabus

from Backend.Core import reference_demand as demand
from Backend.Core.independent_solver import CanonicalSolution
from Backend.Core.model_review import ReviewResult
from tests.support.fixtures import RequestOnlyClient


@pytest.fixture
def profile() -> demand.ReferenceDemandProfile:
    return demand.profile_for("aqa/computer-science", "2").model_copy(deep=True)


def test_reference_distributions_and_tolerances(profile) -> None:
    with pytest.raises(ValueError, match="total 1"):
        demand.ReferenceDemandProfile.validate_distribution({"low": 0.4, "high": 0.1})
    with pytest.raises(ValueError, match="cover every"):
        demand.ReferenceDemandProfile.validate_tolerances({})
    with pytest.raises(ValueError, match="must be within"):
        demand.ReferenceDemandProfile.validate_tolerances(
            {**profile.metric_tolerances, "mark_band_distribution": 0}
        )
    with pytest.raises(ValueError, match="empty weighted"):
        demand._weighted_distribution([("low", 0)])


def test_no_duplicate_or_missing_profile_records(profile, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="profiles are missing"):
        demand.load_reference_demand_document(tmp_path / "absent.json")
    document = demand.load_reference_demand_document().model_dump(mode="json")
    document["profiles"] = [profile.model_dump(mode="json")] * 2
    with pytest.raises(ValueError, match="must be unique"):
        demand.ReferenceDemandDocument.model_validate(document)
    with pytest.raises(ValueError, match="requires assessment items"):
        demand.audit_form_demand([], profile)


def test_verified_profile_refuses_modified_cache(
    profile, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert not demand._is_checked_in_reference_profile(profile.model_dump())
    profile.comparison_basis = "Unapproved local modification"
    monkeypatch.setattr(demand, "profile_for", lambda family, paper: profile)
    with pytest.raises(ValueError, match="no longer matches"):
        demand.verified_reference_profile(profile.family_id, profile.paper_id)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"marks": True}, "positive integer"),
        ({"source_dependency": []}, "invalid source dependency"),
        ({"source_dependency": "answer key"}, "invalid source dependency"),
        ({"task_operation": "other"}, "invalid task operation"),
    ],
)
def test_bad_demand_metadata(profile, change: dict[str, Any], message: str) -> None:
    item = {
        "marks": 1,
        "command_word": "State",
        "assessment_objectives": {"AO1": 1},
        **change,
    }
    with pytest.raises(ValueError, match=message):
        demand.build_item_demand_target(item, profile)


def test_non_object_targets(profile) -> None:
    with pytest.raises(TypeError, match="model or mapping"):
        demand.build_item_demand_target([], profile)
    with pytest.raises(TypeError, match="serialise to an object"):
        demand.build_item_demand_target(
            SimpleNamespace(model_dump=lambda mode: []), profile
        )


def test_foreign_projection_cannot_import_accounting_choice_context() -> None:
    item = {
        "difficulty_candidate_projection": {
            "route": "foreign",
            "review_content": {},
            "identity_content": {
                "part": {
                    "authoring_context": {
                        "selected_response_contract": {"unverified": True}
                    }
                }
            },
        }
    }
    assert "authoring_context" not in demand._accounting_choice_demand_item(item)


def test_fallbacks_for_legacy_items() -> None:
    assert demand.assessment_objectives_for_item({"marking": {"ao": "unmapped"}}) == {}
    assert (
        demand._infer_demand(marks=4, command="choose", kind="multiple_choice") == "low"
    )
    assert (
        demand._primary_cognitive_operation(command="outline", calculation=False)
        == "describe"
    )
    item = {"authoring_context": {"difficulty_evidence": {"scope": "legacy"}}}
    assert demand._difficulty_evidence(item) == {"scope": "legacy"}


@pytest.fixture
def paper():
    return build_paper2_blueprint(load_syllabus(), seed=42)


def test_choice_key_is_bound_to_the_label_in_both_reviews(
    paper, monkeypatch: pytest.MonkeyPatch
) -> None:
    q = paper.questions[4]
    part = q.parts[0]
    part.options = [
        MultipleChoiceOption(label="A", text="Router"),
        MultipleChoiceOption(label="B", text="Switch"),
    ]
    part.correct_option = "B"
    view = cs._compact_editor_view(q)
    packet = cs._fixed_review_packet(q, 0, view)
    for record in (view["parts"][0], packet["parts"][0]):
        assert record["answer_format"] == "provided options"
        assert record["correct_option"] == "B"
        assert record["options"][1]["text"] == "Switch"
    projection = cs._part_solver_projection(q, part)
    wrong = CanonicalSolution(item_id="choice", answer="Router")
    monkeypatch.setattr(
        cs, "_solve_part_with_sql_validation", lambda client, projection: wrong
    )
    with pytest.raises(ValueError, match="disagrees with the keyed option"):
        cs._solve_and_reconcile_part(RequestOnlyClient(), part, projection)


def test_open_credit_and_unbound_sql_intent(
    paper, monkeypatch: pytest.MonkeyPatch
) -> None:
    q = paper.questions[6]
    packet = cs._fixed_review_packet(q, 0, cs._compact_editor_view(q))
    assert packet["parts"][0]["open_credit_contract"] == q.parts[0].open_credit_contract
    q.parts[0].sql_intent_id = "2"
    with pytest.raises(ValueError, match="public SQL contract is invalid"):
        cs._part_solver_projection(q, q.parts[0])
    # Even if the item builder accepts an orphaned intent, the projection must refuse it.
    monkeypatch.setattr(cs, "aqa_cs_solver_item", lambda *_: {})
    with pytest.raises(ValueError, match="no candidate-visible public SQL"):
        cs._part_solver_projection(q, q.parts[0])


class LocalClient(RequestOnlyClient):
    compact_local_ollama = True


def test_unverified_sql_is_never_returned(
    paper, monkeypatch: pytest.MonkeyPatch
) -> None:
    q = paper.questions[5]
    part = next(p for p in q.parts if p.sql_intent_id)
    projection = cs._part_solver_projection(q, part)
    monkeypatch.setattr(
        cs,
        "_sql_solution_validation",
        lambda *_: SimpleNamespace(passed=False, findings=["missing column"]),
    )
    with pytest.raises(ValueError, match=r"failed verification.*missing column"):
        cs._solve_part_with_sql_validation(LocalClient(), projection)


def test_question_bank_cannot_use_unrelated_full_paper_profile() -> None:
    syllabus = load_syllabus()
    bank = build_topic_question_bank(syllabus, topic_id="4.2", seed=26080110)
    bank.focus_topic_id = "4.99"
    with pytest.raises(ValueError, match=r"no reference demand profile.*bank-4[.]99"):
        cs._prompt(bank.questions[0], "Data structures", "", bank)
    with pytest.raises(ValueError, match=r"no reference demand profile.*bank-4[.]99"):
        cs.review_blueprint_difficulty(RequestOnlyClient(), bank, syllabus)


def test_scenario_only_prompt_preserves_tasks(paper) -> None:
    q = paper.questions[6]
    q.style_id = "multipart"
    q.stem = "A service handles 12 requests."
    prompt = cs._compact_authoring_prompt(q, "Processors")
    assert '"parts":[]' in prompt and "printed unchanged" in prompt
    rewritten = cs._merge_question(
        q,
        {
            "stem": "A shop receives 12 orders.",
            "parts": [{"label": "1", "prompt": "Replace this task"}],
        },
    )
    assert rewritten.parts == q.parts


def test_malformed_provider_parts_cannot_replace_marking(paper) -> None:
    q = paper.questions[4]
    q.style_id = "authoring"
    result = cs._merge_question(
        q, {"parts": [None, [], {"label": "other", "prompt": "Unknown"}]}
    )
    assert result.parts == q.parts
    assert result.parts[0] is not q.parts[0]


STEM = "A new charity is planning its digital services."
TASK = "Explain the technical and legal considerations relevant to the organisation."


def test_duplicate_marking_points_cannot_be_reused(paper) -> None:
    q = paper.questions[4]
    q.style_id = "authoring"
    q.parts[0].marking.points = ["Credit", "credit", "CREDIT"]
    revised = cs._merge_question(
        q, {"stem": STEM, "parts": [{"label": "1", "prompt": TASK}]}
    )
    with pytest.raises(ValueError, match="insufficient distinct"):
        cs._validate_ai_question(q, revised)


def test_compact_authoring_reviews_original_and_candidate(
    paper, monkeypatch: pytest.MonkeyPatch
) -> None:
    q = paper.questions[4]
    q.style_id = "authoring"
    response = {"stem": STEM, "parts": [{"label": "1", "prompt": TASK}]}
    monkeypatch.setattr(cs, "request_json", lambda *_: response)

    def review(client, *, blueprint, candidate, **kwargs):
        assert blueprint["stem"] == q.stem
        assert candidate["stem"] == STEM
        assert candidate["parts"][0]["marking"] == blueprint["parts"][0]["marking"]
        return ReviewResult(approved=True)

    monkeypatch.setattr(cs, "require_independent_review", review)
    result = cs._author_question(
        RequestOnlyClient(),
        q,
        load_syllabus().get_topic(q.topic_id),
        paper,
        compact_fixed_review=True,
        compact_local_review=True,
        repair_feedback="",
    )
    assert result.parts[0].prompt == TASK
