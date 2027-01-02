# Edexcel's public-source and selected-answer handoff to the shared solver.

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pastpapergen.ollama_client as subject
import pytest
from pastpapergen.generator import build_paper_blueprint
from pastpapergen.models import QuestionBlueprint
from pastpapergen.paper_configs import load_builtin_paper_config
from pastpapergen.syllabus import load_syllabus

from Backend.Core.assessment_contracts import EvidenceRecord
from Backend.Core.assessment_package import _extract_items
from Backend.Core.candidate_identity import (
    candidate_content_identity,
    candidate_review_content,
)
from Backend.Core.independent_solver import (
    IndependentSolver,
    require_solution_matches_scheme,
)
from Backend.Core.model_review import (
    require_difficulty_review,
    validate_saved_difficulty_evidence,
)
from Backend.Core.numeric_integrity import NUMERIC_INTEGRITY_VERSION
from Backend.Core.reference_demand import build_item_demand_target, profile_for
from tests.generator_fixtures import (
    DifficultyInputs,
    json_array,
    json_object,
    required,
)
from tests.support.edexcel import forced_part
from tests.support.solver_responses import complete_solver_response

DATA = Path(__file__).parents[1] / "data" / "syllabus_seed.json"
CAPTURED = json.loads(
    (Path(__file__).parent / "fixtures" / "task7f_solver_responses.json").read_text()
)


def _paper(paper_id: str, seed: int):
    return build_paper_blueprint(
        load_builtin_paper_config(paper_id), load_syllabus(DATA), seed
    )


class Replay:
    compact_local_ollama = False

    def __init__(self, response):
        self.response = response
        self.prompts = []

    def generate_json(self, prompt):
        self.prompts.append(prompt)
        return copy.deepcopy(self.response)


def test_actual_paper_three_partial_solver_shape_is_rejected_before_review() -> None:
    question = _paper("paper_3", 26083051).questions[0]
    projection = subject._question_solver_projection(question, question)
    client = Replay(
        {
            "steps": ["Use Extract A and explain the labour-market factors."],
            "answer": "A source-based analysis without the other envelope fields.",
        }
    )

    with pytest.raises(ValueError, match="invalid solver response envelope"):
        IndependentSolver(client).solve(projection.item, projection.evidence)
    assert len(client.prompts) == 1


def test_edexcel_identity_binds_selected_source_key_credit_and_contract() -> None:
    multipart = _paper("paper_1", 26083049).questions[0]
    mcq = next(part for part in multipart.parts if part.options)
    baseline = candidate_content_identity(subject._difficulty_candidate(multipart, mcq))

    source = multipart.source_instance.model_copy(deep=True)
    rows = copy.deepcopy(source.rows)
    rows[0][0] = rows[0][0].model_copy(update={"text": "Changed public value"})
    changed_source = multipart.model_copy(
        update={"source_instance": source.model_copy(update={"rows": rows})}
    )
    changed_options = mcq.model_copy(
        update={
            "options": [
                *mcq.options[:-1],
                mcq.options[-1].model_copy(update={"text": "Changed distractor"}),
            ]
        }
    )
    changed_key = mcq.model_copy(update={"correct_option": mcq.options[-1].label})
    changed_credit = mcq.model_copy(
        update={"mark_scheme": [*mcq.mark_scheme, "Complete alternative"]}
    )
    changed_contract = mcq.model_copy(
        update={"assessment_contract": {"operation": "changed-contract"}}
    )

    changed_source_part = next(
        part for part in changed_source.parts if part.label == mcq.label
    )
    assert (
        candidate_content_identity(
            subject._difficulty_candidate(changed_source, changed_source_part)
        )
        != baseline
    )
    for changed_part in [
        changed_options,
        changed_key,
        changed_credit,
        changed_contract,
    ]:
        assert (
            candidate_content_identity(
                subject._difficulty_candidate(multipart, changed_part)
            )
            != baseline
        )


def test_edexcel_typed_source_provenance_is_live_visible_and_identity_bearing() -> None:
    question = _paper("paper_1", 26083049).questions[0]
    part = question.parts[0]
    baseline = subject._difficulty_candidate(question, part)
    changed_source = question.source_instance.model_copy(
        update={"provenance": "reviewed-public-source"}
    )
    changed_question = question.model_copy(update={"source_instance": changed_source})
    changed_part = changed_question.parts[0]
    changed = subject._difficulty_candidate(changed_question, changed_part)

    assert candidate_review_content(baseline)["stimulus"]["provenance"] == (
        "illustrative-generated"
    )
    assert candidate_review_content(changed)["stimulus"]["provenance"] == (
        "reviewed-public-source"
    )
    assert (
        baseline.identity_content["parent_source"]["source_instance"]["provenance"]
        == "illustrative-generated"
    )
    assert "provenance" not in baseline.identity_content["parent_source"]
    assert (
        changed.identity_content["parent_source"]["source_instance"]["provenance"]
        == "reviewed-public-source"
    )
    assert candidate_content_identity(changed) != candidate_content_identity(baseline)


def test_edexcel_saved_review_rejects_changed_typed_source_provenance() -> None:
    question = _paper("paper_1", 26083049).questions[0]
    part = question.parts[0]
    candidate = subject._difficulty_candidate(question, part)
    target = build_item_demand_target(
        subject._question_demand_items(question)[0],
        profile_for("pearson-edexcel/economics-a-2015", "1"),
    )
    response = {
        "approved": True,
        "estimated_demand": target.demand_band,
        "reasoning_steps": target.minimum_reasoning_steps,
        "tariff_fit": True,
        "command_word_fit": True,
        "context_fit": True,
        "profile_fit": True,
        "observed_cognitive_operations": target.required_cognitive_operations,
        "cognitive_operations_fit": True,
        "reasoning_range_fit": True,
        "shortcut_resistant": True,
        "timing_fit": True,
        "scaffolding_fit": True,
        "estimated_minutes": target.expected_minutes_min,
        "issues": [],
    }
    saved = require_difficulty_review(
        Replay(response),
        item_id="question-1-a",
        subject="Edexcel A-level Economics A",
        target=target,
        candidate=candidate,
        specification={},
    ).model_dump(mode="json")
    changed_question = question.model_copy(
        update={
            "source_instance": question.source_instance.model_copy(
                update={"provenance": "reviewed-public-source"}
            )
        }
    )

    validate_saved_difficulty_evidence(
        saved, target, item_id="question-1-a", candidate=candidate
    )
    with pytest.raises(ValueError, match="candidate content identity"):
        validate_saved_difficulty_evidence(
            saved,
            target,
            item_id="question-1-a",
            candidate=subject._difficulty_candidate(
                changed_question, changed_question.parts[0]
            ),
        )


def test_edexcel_multipart_parent_credit_is_not_duplicated_in_part_identity() -> None:
    multipart = _paper("paper_1", 26083049).questions[0]
    part = multipart.parts[0]
    baseline = candidate_content_identity(
        subject._difficulty_candidate(multipart, part)
    )
    changed_parent = multipart.model_copy(
        update={
            "mark_scheme": ["Duplicate parent guidance must not be part credit"],
            "mark_breakdown": "duplicate",
            "indicative_content": ["duplicate"],
            "assessment_contract": {"duplicate": True},
        }
    )

    assert (
        candidate_content_identity(subject._difficulty_candidate(changed_parent, part))
        == baseline
    )


@pytest.mark.parametrize("paper_id", ["paper_1", "paper_3"])
def test_edexcel_export_recomputes_standalone_and_multipart_identity(paper_id) -> None:
    blueprint = _paper(paper_id, 26083049)
    items = _extract_items(
        blueprint.model_dump(mode="json"),
        subject="economics_edexcel_a",
        paper_number=paper_id.removeprefix("paper_"),
    )
    live_candidates = [
        subject._difficulty_candidate(question, part)
        for question in blueprint.questions
        for part in (question.parts or [question])
    ]

    assert len(items) == len(live_candidates)
    assert [
        candidate_content_identity(item["difficulty_candidate_projection"])
        for item in items
    ] == [candidate_content_identity(candidate) for candidate in live_candidates]


def test_edexcel_export_identity_binds_typed_source_provenance() -> None:
    blueprint = _paper("paper_1", 26083049)
    question = blueprint.questions[0]
    baseline = _extract_items(
        blueprint.model_dump(mode="json"),
        subject="economics_edexcel_a",
        paper_number="1",
    )[0]["difficulty_candidate_projection"]
    changed_question = question.model_copy(
        update={
            "source_instance": question.source_instance.model_copy(
                update={"provenance": "reviewed-public-source"}
            )
        }
    )
    changed_blueprint = blueprint.model_copy(
        update={
            "questions": [changed_question, *blueprint.questions[1:]],
        }
    )
    changed = _extract_items(
        changed_blueprint.model_dump(mode="json"),
        subject="economics_edexcel_a",
        paper_number="1",
    )[0]["difficulty_candidate_projection"]

    assert changed["identity_content"]["parent_source"]["source_instance"][
        "provenance"
    ] == ("reviewed-public-source")
    assert candidate_content_identity(changed) != candidate_content_identity(baseline)


@pytest.mark.parametrize(
    "paper_id,seed,question_index,response_id",
    [
        ("paper_1", 26083049, 0, "p1"),
        ("paper_2", 26083122, 0, "p2_1"),
        ("paper_2", 26083122, 1, "p2_2"),
        ("paper_3", 26083051, 0, "p3"),
    ],
)
def test_actual_recorded_responses_cross_the_real_source_and_choice_boundary(
    monkeypatch, paper_id, seed, question_index, response_id
):
    blueprint = _paper(paper_id, seed)
    question = blueprint.questions[question_index]
    if question.parts:
        question = question.model_copy(
            update={"parts": [question.parts[0]], "marks": question.parts[0].marks}
        )
    reached = []

    class Reviewed:
        def model_dump(self, **_kwargs):
            return {"approved": True, "reached": "difficulty"}

    def difficulty(_client, **kwargs):
        reached.append(kwargs)
        return Reviewed()

    monkeypatch.setattr(subject, "require_difficulty_review", difficulty)
    client = Replay(CAPTURED[response_id])
    reviewed = subject.review_blueprint_difficulty(
        client,
        blueprint.model_copy(update={"questions": [question]}),
        load_syllabus(DATA),
    )

    evidence = (
        reviewed.questions[0].parts[0].difficulty_evidence
        if question.parts
        else reviewed.questions[0].difficulty_evidence
    )
    assert evidence == {"approved": True, "reached": "difficulty"}
    assert len(reached) == 1
    assert (
        candidate_review_content(reached[0]["candidate"])["stimulus"]["provenance"]
        == "illustrative-generated"
    )


@pytest.mark.parametrize("route", ["multipart", "standalone", "mcq"])
def test_blind_projection_uses_one_public_source_without_private_credit_or_key(route):
    if route == "standalone":
        question = _paper("paper_3", 26083051).questions[0]
        part = question
    else:
        question = _paper("paper_1", 26083049).questions[0]
        part = question.parts[1 if route == "mcq" else 0]
    source = question.source_instance.model_copy(deep=True)
    rows = copy.deepcopy(source.rows)
    rows[0][0] = rows[0][0].model_copy(update={"text": "Public credit column"})
    question = question.model_copy(
        update={"source_instance": source.model_copy(update={"rows": rows})}
    )
    projection = subject._question_solver_projection(question, part)
    private = "PRIVATE_F2_CREDIT"
    json_object(projection.item["assessment_contract"])["credit"] = [private]
    answer = projection.expected_choice or "A source-based explanation."
    response = complete_solver_response(
        {
            "steps": ["Use the public source."],
            "answer": answer,
            "mark_points": [answer],
            "evidence_ids": [projection.evidence[0].id],
        }
    )
    client = Replay(response)

    IndependentSolver(client).solve(projection.item, projection.evidence)

    payload = json.loads(client.prompts[0].split("\n", 1)[1])
    assert payload["item"]["stimulus"] == json.loads(payload["sources"][0]["text"])
    assert payload["sources"][0]["id"] == question.source_instance.source_id
    assert payload["item"]["stimulus"]["provenance"] == "illustrative-generated"
    assert "Public credit column" in payload["sources"][0]["text"]
    assert "assessment_contract" not in payload["item"]
    assert "correct_choice" not in payload["item"]
    assert private not in client.prompts[0]
    assert private not in payload["sources"][0]["text"]


def test_standalone_source_and_numeric_candidate_inputs_use_the_same_projection():
    question = forced_part("terms_of_trade_index_chart", "calculate", 2)
    part = question.parts[0]
    projection = subject._question_solver_projection(question, part)
    solution = IndependentSolver().solve(projection.item, projection.evidence)

    require_solution_matches_scheme(solution, projection.item)
    assert json.loads(projection.evidence[0].text) == projection.item["stimulus"]
    assert solution.solution_source == "deterministic-candidate-inputs"
    assert solution.integrity_version == NUMERIC_INTEGRITY_VERSION


def test_genuinely_source_free_item_keeps_empty_evidence_and_empty_citations(
    monkeypatch,
):
    question = QuestionBlueprint(
        section="A",
        number="1",
        marks=1,
        command_word="state",
        topic_id="1.1",
        prompt="State one economic agent.",
        stimulus_kind="written",
    )
    projection = subject._question_solver_projection(question, question)
    client = Replay(
        complete_solver_response(
            {
                "answer": "A household",
                "mark_points": ["A household"],
                "evidence_ids": [],
            }
        )
    )

    class Reviewed:
        def model_dump(self, **_kwargs):
            return {"approved": True}

    monkeypatch.setattr(
        subject,
        "require_difficulty_review",
        lambda *_args, **_kwargs: Reviewed(),
    )

    blueprint = _paper("paper_3", 1).model_copy(update={"questions": [question]})
    reviewed = subject.review_blueprint_difficulty(
        client, blueprint, load_syllabus(DATA)
    )

    assert projection.evidence == ()
    assert reviewed.questions[0].difficulty_evidence == {"approved": True}
    assert json.loads(client.prompts[0].split("\n", 1)[1])["sources"] == []


@pytest.mark.parametrize(
    "mutation",
    [
        "foreign-id",
        "changed-source",
        "stale-fingerprint",
        "duplicate-identity",
        "private-evidence",
    ],
)
def test_source_projection_rejects_foreign_stale_duplicate_or_private_evidence(
    mutation,
):
    question = _paper("paper_1", 26083049).questions[0]
    projection = subject._question_solver_projection(question, question.parts[0])
    item = copy.deepcopy(projection.item)
    evidence = list(projection.evidence)
    if mutation == "foreign-id":
        json_object(item["stimulus"])["source_id"] = "26083049-A-2"
    elif mutation == "changed-source":
        json_object(item["stimulus"])["rows"][1][1] = "Low"
    elif mutation == "stale-fingerprint":
        json_object(item["stimulus"])["source_fingerprint"] = "0" * 64
    elif mutation == "duplicate-identity":
        evidence.append(evidence[0])
    else:
        public = json.loads(evidence[0].text)
        public["assessment_contract"] = {"credit": ["PRIVATE"]}
        item["stimulus"] = public
        evidence = [EvidenceRecord(id=evidence[0].id, text=json.dumps(public))]

    with pytest.raises(ValueError):
        subject._validate_solver_projection(item, evidence)


@pytest.mark.parametrize("ids", [["invented"], ["26083049-A-1", "invented"]])
def test_solver_still_rejects_invented_and_mixed_citation_ids(ids):
    question = _paper("paper_1", 26083049).questions[0]
    projection = subject._question_solver_projection(question, question.parts[0])
    response = {**CAPTURED["p1"], "evidence_ids": ids}

    with pytest.raises(ValueError, match="unavailable evidence"):
        IndependentSolver(Replay(response)).solve(projection.item, projection.evidence)


@pytest.mark.parametrize(
    "mutation", ["empty-source-id", "missing-key", "duplicate-label"]
)
def test_projection_rejects_empty_source_or_non_unique_choice_identity(mutation):
    if mutation == "empty-source-id":
        question = _paper("paper_1", 26083049).questions[0]
        question = question.model_copy(
            update={
                "source_instance": question.source_instance.model_copy(
                    update={"source_id": ""}
                )
            }
        )
        part = question.parts[0]
    else:
        question = _paper("paper_2", 26083122).questions[0]
        part = question.parts[0]
        if mutation == "missing-key":
            part = part.model_copy(update={"correct_option": "Z"})
        else:
            options = list(part.options)
            options[1] = options[1].model_copy(
                update={"label": " " + options[0].label.casefold() + " "}
            )
            part = part.model_copy(update={"options": options})

    with pytest.raises(ValueError):
        subject._question_solver_projection(question, part)


def test_reordered_choice_resolves_one_key_and_wrong_key_still_fails_reconciliation():
    question = _paper("paper_2", 26083122).questions[0]
    part = question.parts[0]
    reordered = part.model_copy(update={"options": list(reversed(part.options))})
    projection = subject._question_solver_projection(question, reordered)
    answer = next(
        option.text
        for option in reordered.options
        if option.label == reordered.correct_option
    )
    solution = IndependentSolver(
        Replay(
            complete_solver_response(
                {"answer": answer, "mark_points": [answer], "evidence_ids": []}
            )
        )
    ).solve(projection.item, projection.evidence)

    require_solution_matches_scheme(
        solution, projection.item, expected_choice=projection.expected_choice
    )
    assert projection.item["correct_choice"] == 2
    wrong = copy.deepcopy(projection.item)
    wrong["correct_choice"] = 0
    with pytest.raises(ValueError, match="keyed option"):
        require_solution_matches_scheme(
            solution, wrong, expected_choice=projection.expected_choice
        )


def test_investment_share_answer_uses_the_printed_quarters_and_survives_choice_shuffle():
    from Backend.Core.subjects.edexcel_source_reasoning import INVESTMENT_FALL_SCOPE

    question = forced_part("investment_line_chart", "mcq", 1, "2.2")
    part = question.parts[0]
    projection = subject._question_solver_projection(question, part)
    solver = IndependentSolver()
    solution = solver.solve(projection.item, projection.evidence)
    assert solution.verified_scope == INVESTMENT_FALL_SCOPE
    assert solution.answer == projection.expected_choice == "3.4 percentage points"
    assert solution.evidence_ids == [projection.evidence[0].id]
    assert len(solution.steps) == 2

    shuffled = {
        **projection.item,
        "choices": list(reversed(json_array(projection.item["choices"]))),
    }
    assert solver.solve(shuffled, projection.evidence).answer == solution.answer
    with pytest.raises(ValueError, match="disagrees"):
        require_solution_matches_scheme(
            solution, {}, expected_choice="14.0 percentage points"
        )

    target = build_item_demand_target(
        subject._question_demand_items(question)[0],
        profile_for("pearson-edexcel/economics-a-2015", "2"),
    )
    client = Replay({"verdict": "pass", "failed_checks": []})
    client.compact_local_ollama = True
    args: DifficultyInputs = dict(
        item_id="1(a)",
        subject="Edexcel A-level Economics A",
        target=target,
        candidate=subject._difficulty_candidate(question, part),
        specification={},
    )
    receipt = require_difficulty_review(client, canonical_solution=solution, **args)
    assert receipt.reasoning_steps == 2 and "Quarter 7" in client.prompts[0]
    assert receipt.public_task_operation_evidence is not None
    assert "contextualise" in receipt.public_task_operation_evidence.verified_operations
    with pytest.raises(ValueError, match="verified workload trace"):
        require_difficulty_review(
            client,
            canonical_solution=solution.model_copy(update={"steps": ["guess"]}),
            **args,
        )
    client.response = {"verdict": "reject", "failed_checks": ["context"]}
    with pytest.raises(ValueError, match="context check failed"):
        require_difficulty_review(client, canonical_solution=solution, **args)


def test_quarter_comparison_declines_ambiguous_or_unrelated_sources_and_recomputes_values():
    from Backend.Core.subjects.edexcel_source_reasoning import printed_reasoning

    question = forced_part("investment_line_chart", "mcq", 1, "2.2")
    original = subject._question_solver_projection(question, question.parts[0]).item
    for first, last in [(28.5, 23.3), (30.4, 17.1), (21.4, 21.3)]:
        item = copy.deepcopy(original)
        source = item["stimulus"]
        assert isinstance(source, dict)
        assert isinstance(item["choices"], list)
        assert isinstance(item["prompt"], str)
        source["values"][3], source["values"][6] = first, last
        answer = f"{first - last:.1f} percentage points"
        assert printed_reasoning(item) is None
        index = item["choices"].index("3.4 percentage points")
        item["choices"][index] = answer
        assert required(printed_reasoning(item)).answer == answer
        for changes in [
            {"values": [first] * 11},
            {"values": source["values"][:6]},
            {"point_labels": list(reversed(source["point_labels"]))},
            {"unit": "£"},
            {"y_label": "growth"},
        ]:
            assert (
                printed_reasoning({**item, "stimulus": {**source, **changes}}) is None
            )
        assert printed_reasoning({**item, "choices": [answer] * 4}) is None
        assert (
            printed_reasoning({**item, "prompt": item["prompt"].replace("7", "8")})
            is None
        )


def test_investment_application_credit_uses_the_same_quarters_as_the_prompt():
    question = forced_part("investment_line_chart", "explain", 4, "2.2")
    part = question.parts[0]
    application = next(line for line in part.mark_scheme if line.startswith("AO2"))
    source = question.source_instance
    for index in (3, 6):
        assert source.labels[index] in part.prompt
        assert f"{source.labels[index]}: {source.values[index]} % GDP" in application
    assert "GDP and other components remained unchanged" in part.prompt
    assert "Withhold AO3 for the ratio change alone" in part.mark_scheme[-1]
    assert "both observations" in application
    assert "3.4 percentage points" in application
    assert [line.split()[0] for line in part.mark_scheme] == [
        "AO1",
        "AO1",
        "AO2",
        "AO3",
    ]
    assert "spending on capital goods" in part.mark_scheme[1]
    assert "Quarter 1:" not in application and "Quarter 11:" not in application
    projection = subject._question_solver_projection(question, part)
    solution = IndependentSolver().solve(projection.item, projection.evidence)
    assert "Quarter 4 as 24.2% of GDP and Quarter 7 as 20.8%" in solution.steps[0]
    assert "aggregate demand to the left" in solution.answer
    assert "21.6%" not in solution.answer
    changed = {
        **projection.item,
        "prompt": part.prompt.replace("Quarter 4", "Quarter 3"),
    }
    assert (
        IndependentSolver().solve_if_deterministic(changed, projection.evidence) is None
    )


def test_shutdown_analysis_is_bound_to_the_output_in_the_table():
    question = forced_part("shutdown_cost_table", "explain", 4, "3.3")
    part = question.parts[0]
    projection = subject._question_solver_projection(question, part)
    solution = IndependentSolver().solve(projection.item, projection.evidence)
    assert "£2,000" in solution.answer and "£4,000" in solution.answer
    changed = {
        **projection.item,
        "prompt": part.prompt.replace("500 units", "600 units"),
    }
    assert (
        IndependentSolver().solve_if_deterministic(changed, projection.evidence) is None
    )


def _reversed_public_choice(item: dict) -> dict:
    public = copy.deepcopy(item)
    for name in (
        "correct_choice",
        "correct_option",
        "mark_scheme",
        "indicative_content",
        "assessment_contract",
        "options",
    ):
        public.pop(name)
    public["choices"].reverse()
    return public


def test_terms_of_trade_choices_and_written_calculation_test_different_work():
    paper = _paper("paper_2", 2)
    question = paper.questions[0]
    assert question.stimulus_kind == "terms_of_trade_index_chart"
    choice, calculation, _ = question.parts
    assert (choice.marks, calculation.marks) == (1, 2)
    assert "base year" in choice.prompt
    assert "percentage increase" in calculation.prompt
    assert "13.1%" in calculation.mark_scheme[0]
    assert all("%" not in option.text for option in choice.options)
    projection = subject._question_solver_projection(question, choice)
    item = projection.item
    result = IndependentSolver().solve_if_deterministic(item, projection.evidence)
    assert result is not None
    require_solution_matches_scheme(result, item)
    stimulus = json_object(item["stimulus"])
    labels = stimulus["point_labels"]
    readings = stimulus["values"]
    base, target = re.findall(r"Year [0-9]+", choice.prompt)
    assert all(0 < labels.index(year) < len(labels) - 1 for year in (base, target))
    expected = (
        f"{100 * readings[labels.index(target)] / readings[labels.index(base)]:.1f}"
    )
    assert result.answer == projection.expected_choice == expected
    assert expected in choice.mark_scheme[0]

    public = _reversed_public_choice(item)
    assert (
        required(
            IndependentSolver().solve_if_deterministic(public, projection.evidence)
        ).answer
        == expected
    )
    public["choices"].remove(expected)
    with pytest.raises(ValueError, match="rebased index"):
        IndependentSolver().solve_if_deterministic(public, projection.evidence)


def test_rebased_index_requires_distinct_public_chart_values():
    from pastpapergen.selection_contracts import _rebased_index_options

    question = _paper("paper_2", 2).questions[0]
    source = required(question.source_instance)
    two_readings = source.model_copy(
        update={"values": source.values[:2], "labels": source.labels[:2]}
    )
    with pytest.raises(ValueError, match="five distinct"):
        _rebased_index_options(two_readings)


def test_rebased_index_must_not_reuse_the_written_endpoints():
    question = _paper("paper_2", 2).questions[0]
    source = required(question.source_instance)
    projection = subject._question_solver_projection(question, question.parts[0])
    item = projection.item
    assert isinstance(item["prompt"], str)
    changed = re.sub(r"Year [0-9]+", source.labels[0], item["prompt"], count=1)
    item["prompt"] = changed
    contract = json_object(item["authoring_context"])["economics_input_contract"]
    contract["requested_prompt"] = changed
    with pytest.raises(ValueError, match="rebased index years"):
        IndependentSolver().solve_if_deterministic(item, projection.evidence)


def test_rewriting_both_copies_of_the_prompt_cannot_reuse_a_calculation():
    question = _paper("paper_2", 2).questions[0]
    projection = subject._question_solver_projection(question, question.parts[1])
    item = projection.item
    contract = json_object(item["authoring_context"])["economics_input_contract"]
    item["prompt"] = contract["requested_prompt"] = "Calculate a different quantity."
    with pytest.raises(ValueError, match="numeric request changed"):
        IndependentSolver().solve_if_deterministic(item, projection.evidence)


@pytest.mark.parametrize(
    "number,index,answer",
    [
        (1, 1, "Cinema"),
        (2, 0, "The current account was in deficit in every year shown"),
    ],
)
def test_printed_data_choices_are_solved_blind_and_still_require_review(
    number, index, answer
):
    question = _paper(f"paper_{number}", 26080117 + number).questions[index]
    part = next(p for p in question.parts if p.options)
    projection = subject._question_solver_projection(question, part)
    public = _reversed_public_choice(projection.item)
    solver = IndependentSolver()
    solution = solver.solve(public, projection.evidence)
    assert solution.answer == answer == projection.expected_choice
    assert solution.evidence_ids == [projection.evidence[0].id]
    require_solution_matches_scheme(solution, projection.item)
    with pytest.raises(ValueError, match="printed source"):
        solver.solve(public, [])
    public["choices"][0] = "A different claim"
    assert solver.solve_if_deterministic(public, projection.evidence) is None

    target = build_item_demand_target(
        subject._question_demand_items(question)[question.parts.index(part)],
        profile_for("pearson-edexcel/economics-a-2015", str(number)),
    )
    client = Replay({"verdict": "reject", "failed_checks": ["shortcut"]})
    client.compact_local_ollama = True
    with pytest.raises(ValueError, match="shortcut check failed"):
        require_difficulty_review(
            client,
            item_id=solution.item_id,
            subject="Edexcel A-level Economics A",
            target=target,
            candidate=subject._difficulty_candidate(question, part),
            specification={},
            canonical_solution=solution,
        )
    (prompt,) = client.prompts
    packet = json.loads(prompt.rsplit("\n", 1)[1])
    assert packet["examiner_only_working"] == solution.steps
    assert packet["choices"] == projection.item["choices"]


def test_income_response_uses_the_named_column_and_requires_a_unique_maximum():
    from Backend.Core.subjects.edexcel_source_reasoning import printed_reasoning

    question = _paper("paper_1", 26080118).questions[1]
    item = subject._question_solver_projection(question, question.parts[1]).item
    assert printed_reasoning({**item, "command_word": "explain"}) is None
    rows = json_object(item["stimulus"])["rows"]
    rows[1][2] = "2.1"
    assert required(printed_reasoning(item)).answer == "Bus travel"
    rows[2][2] = "2.1"
    assert printed_reasoning(item) is None
    rows[0][1:] = ["YED", "PED"]
    assert printed_reasoning(item) is None


def test_deficit_choice_rejects_a_surplus_or_another_true_statement():
    from Backend.Core.subjects.edexcel_source_reasoning import printed_reasoning

    question = _paper("paper_2", 26080119).questions[0]
    item = subject._question_solver_projection(question, question.parts[0]).item
    chart = json_object(item["stimulus"])
    chart["values"][4] = 5.6
    assert printed_reasoning(item) is None
    chart["values"] = list(range(-1, -11, -1))
    assert printed_reasoning(item) is None
