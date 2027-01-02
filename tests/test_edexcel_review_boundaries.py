"""Review the same printed quantities, tasks and credit across authoring and replay."""

import json
from pathlib import Path

import pytest
from pastpapergen import ollama_client as review
from pastpapergen.generator import build_paper_blueprint
from pastpapergen.models import GraphParams, QuestionBlueprint, QuestionPart
from pastpapergen.paper_configs import load_builtin_paper_config
from pastpapergen.syllabus import load_syllabus

from Backend.Core.model_review import independent_review
from tests.support.edexcel import economic_answer


@pytest.fixture(scope="module")
def syllabus():
    return load_syllabus(
        Path("Resources/economics/edexcel-a/generator/data/syllabus_seed.json")
    )


class Examiner:
    compact_local_ollama = True

    def __init__(self, *responses):
        self.responses = iter(responses)
        self.prompts = []

    def generate_json(self, prompt: str) -> dict[str, object]:
        raise AssertionError("The editor must receive a structured request.")

    def generate_request(self, request):
        self.prompts.append(request.prompt)
        answer = next(self.responses)
        return answer(request) if callable(answer) else answer


def verdict(issues):
    return dict(
        approved=not issues,
        factual_issues=[],
        marking_issues=[],
        source_issues=issues,
        difficulty_issues=[],
        ambiguity_issues=[],
    )


@pytest.mark.parametrize(
    "paper_id,seed,index", [("paper_1", 26080118, 1), ("paper_2", 26080119, 0)]
)
def test_fixed_question_preserves_printed_figures_and_negative_verdict(
    syllabus, paper_id, seed, index
):
    paper = build_paper_blueprint(
        load_builtin_paper_config(paper_id), syllabus, seed=seed
    )
    q = paper.questions[index]
    expected = review._multipart_review_view(q).model_dump(mode="json")
    topic = next(t for t in syllabus.topics if t.id == q.topic_id)
    client = Examiner(verdict(["Check the coefficient"]))
    with pytest.raises(ValueError, match="Check the coefficient"):
        review._review_immutable_question(client, paper, q, topic)
    (prompt,) = client.prompts
    data = json.loads(prompt.rsplit("\n", 1)[1])
    assert data["candidate_is_blueprint"] is True and "candidate" not in data
    assert review._multipart_review_view(q).model_dump(mode="json") == expected
    for part in expected["parts"]:
        scheme = part["mark_scheme"]
        assert scheme and part.pop("indicative_content") == scheme
        contract = part["assessment_contract"]
        assert contract.pop("credit") == contract.pop("published_scheme") == scheme
    assert data["blueprint"] == expected
    source = data["specification"]["rendered_stimulus"]
    working = data["specification"]["independent_working_by_part"]
    if paper_id == "paper_1":
        assert list(working) == ["b"]
        assert "Cinema" in working["b"] and "1.8" in working["b"]
        assert source["rows"][0] == ["Good", "PED", "YED"]
        assert ["Cinema", "-1.4", "1.8"] in source["rows"]
    else:
        assert list(working) == ["a", "b"]
        assert "deficit" in working["a"]
        assert "|-5.1| − |-4.2| = 0.9 percentage points" in working["b"]
        assert source["values"][0] == -4.2 and source["values"][-1] == -5.1
    assert "dimensionless" in prompt


@pytest.mark.parametrize(
    "fault,error",
    [
        ("key", "keyed option"),
        ("prompt", "printed data"),
        ("calculation", "reconciliation"),
    ],
)
def test_fixed_chart_errors_fail_before_editor_dispatch(syllabus, fault, error):
    paper = build_paper_blueprint(
        load_builtin_paper_config("paper_2"), syllabus, seed=26080119
    )
    question = paper.questions[0]
    choice, calculation, _ = question.parts
    if fault == "key":
        choice.correct_option = "A"
    elif fault == "prompt":
        choice.prompt = "Which statement is incorrect?"
    else:
        calculation.mark_scheme[0] = "Increase in deficit size: -0.9 percentage points"
    client = Examiner()
    with pytest.raises(ValueError, match=error):
        review._review_immutable_question(
            client, paper, question, syllabus.get_topic(question.topic_id)
        )
    assert not client.prompts


def test_fixed_review_preserves_disagreeing_credit_without_mutating_input():
    part = {
        "mark_scheme": ["Income rises", "Demand rises"],
        "indicative_content": ["Income rises", "Demand falls"],
        "assessment_contract": {
            "credit": ["Demand rises", "Income rises"],
            "published_scheme": ["Income rises", "Demand rises"],
        },
    }
    missing_scheme = {"indicative_content": ["Check the supplied chart."]}
    item = {"parts": [part, missing_scheme]}
    before = json.dumps(item)
    client = Examiner(verdict(["Conflicting credit"]))
    result = independent_review(
        client,
        item_id="a",
        subject="Edexcel A-level Economics A",
        blueprint=item,
        candidate=item,
        specification={},
    )
    assert not result.approved and json.dumps(item) == before
    sent, unchanged = json.loads(client.prompts[0].rsplit("\n", 1)[1])["blueprint"][
        "parts"
    ]
    assert unchanged == missing_scheme
    assert sent["mark_scheme"] == part["mark_scheme"]
    assert sent["indicative_content"] == part["indicative_content"]
    assert sent["assessment_contract"] == {"credit": ["Demand rises", "Income rises"]}


def test_different_numeric_types_are_never_collapsed():
    client = Examiner(verdict([]))
    independent_review(
        client,
        item_id="a",
        subject="Edexcel A-level Economics A",
        blueprint={"marks": 1},
        candidate={"marks": True},
        specification={},
    )
    data = json.loads(client.prompts[0].rsplit("\n", 1)[1])
    assert data["candidate"]["marks"] is True
    assert type(data["blueprint"]["marks"]) is int


def shutdown(syllabus):
    paper = build_paper_blueprint(
        load_builtin_paper_config("paper_1"), syllabus, seed=2
    )
    return next(q for q in paper.questions if q.stimulus_kind == "shutdown_cost_table")


@pytest.mark.parametrize("replacement", [" ", "repeat", "label", "key"])
def test_invalid_choice_stops_before_review(syllabus, replacement):
    q = shutdown(syllabus)
    part = next(p for p in q.parts if p.options)
    if replacement == "label":
        part.options[0].label = "B"
    elif replacement == "key":
        part.correct_option = "E"
    elif replacement == "repeat":
        part.options[0].text = part.options[1].text.upper().replace(" ", "   ")
    else:
        part.options[0].text = replacement
    with pytest.raises(ValueError, match="A-D"):
        review._review_printed_source_parts(Examiner(), q)
    with pytest.raises(ValueError, match="invalid multiple-choice"):
        review._validate_question_credit(q)


def test_cost_review_checks_each_column_against_source(syllabus):
    q = shutdown(syllabus)
    review._validate_question_credit(q)
    _, price, avc, ac = review.candidate_stimulus_data(q)["rows"][1]
    amounts = dict(price=int(price[1:]), avc=int(avc[1:]), ac=int(ac[1:]))
    client = Examiner(economic_answer, economic_answer, amounts)
    review._review_printed_source_parts(client, q)
    assert len(client.prompts) == 3
    for label, value in amounts.items():
        assert (
            f"{label.upper() if label != 'price' else 'Price'}: £{value}"
            in client.prompts[-1]
        )


@pytest.fixture
def question():
    return QuestionBlueprint(
        number="5",
        section="B",
        marks=1,
        command_word="state",
        topic_id="1.1",
        prompt="State a factor affecting production costs.",
        mark_scheme=["Wages"],
        assessment_contract={"value": 1},
    )


@pytest.mark.parametrize(
    "change",
    [
        {"assessment_contract": {"value": True}},
        {"assessment_contract": {"value": 1.0}},
        {"provenance": "reviewed-deterministic-contract"},
        {"expected_minutes": 8.0},
        {"difficulty_evidence": {"reviewed": True}},
        {"choice_selection_context": {"total": 2}},
        {
            "parts": [
                QuestionPart(
                    label="a", marks=1, prompt="State a factor.", command_word="state"
                )
            ]
        },
    ],
)
def test_stem_edit_cannot_change_hidden_evidence(question, change):
    with pytest.raises(ValueError, match="verified assessment"):
        review._validate_ai_question(question, question.model_copy(update=change))


@pytest.mark.parametrize(
    ("price", "quantity"), [(19, 40), (201, 45), (100, 29), (100, 301)]
)
def test_invalid_equilibrium_is_rejected(question, price, quantity):
    question.stimulus_kind = "market"
    question.graph_params = GraphParams(
        kind="market", eq_price=price, eq_quantity=quantity
    )
    with pytest.raises(ValueError, match="out-of-range"):
        review._validate_question_credit(question)


def test_inflation_task_requires_effect_and_outcome(question):
    question.topic_id = "2.6"
    question.marks = 5
    for text in (
        "Explain one likely effect on wages.",
        "Explain the impact on inflation.",
    ):
        with pytest.raises(ValueError, match="effect-on-inflation"):
            review._validate_ai_question(
                question, question.model_copy(update={"prompt": text})
            )


@pytest.mark.parametrize(
    ("reference", "command", "marks", "verb"),
    [
        ("Source material", "discuss", 12, "discuss whether"),
        ("Local survey", "assess", 10, "assess the"),
        ("Table 3", "discuss", 15, "discuss"),
    ],
)
def test_reference_must_belong_to_the_printed_source(
    question, reference, command, marks, verb
):
    question.source_reference = reference
    question.command_word = command
    question.marks = marks
    assert review._bound_source_stem(question) is None
    assert review._matches_expected_question_style(
        question, f"With reference to {reference}, {verb} costs increase."
    )
    assert not review._matches_expected_question_style(
        question, f"With reference to Figure 9, {verb} costs increase."
    )


@pytest.mark.parametrize(
    ("marks", "phrase"), [(10, "assess the"), (12, "discuss the extent")]
)
def test_alternative_command_forms_preserve_reference(question, marks, phrase):
    question.marks = marks
    question.source_reference = "Extract B"
    assert review._matches_expected_question_style(
        question, f"With reference to Extract B, {phrase} impact on the economy."
    )


def test_reworded_multipart_stem_keeps_each_part_and_its_credit(question):
    question.prompt = "An industrial plant buys components for domestic manufacture."
    question.parts = [
        QuestionPart(
            label="a",
            marks=1,
            command_word="state",
            prompt="State one input.",
            mark_scheme=["Raw materials"],
            indicative_content=["Steel"],
        )
    ]
    candidate = question.model_copy(
        update={"prompt": "A factory purchases supplies to produce goods locally."}
    )
    review._validate_ai_question(question, candidate)


def test_compact_effect_checks_the_link_then_reviews_the_full_question(syllabus):
    paper = build_paper_blueprint(
        load_builtin_paper_config("paper_3"), syllabus, seed=26080120
    )
    original = paper.questions[0]
    topic = syllabus.get_topic(original.topic_id)

    def wording(request):
        assert request.operation == "authoring_component"
        assert request.schema["required"] == ["focus"]
        assert request.schema["additionalProperties"] is False
        assert request.output_budget == 64
        links = request.schema["properties"]["focus"]["enum"]
        assert links == ["impact on", "consequence for"]
        return {"focus": links[-1]}

    client = Examiner(
        {"focus": "increase in"},
        {"focus": "impact on"},
        verdict(["Check the source"]),
        wording,
        verdict([]),
    )
    result = review._author_question(client, paper, original, topic, "")
    first, retry, rejected, repair, accepted = client.prompts
    assert len(first.encode()) < 512
    assert original.prompt not in first
    assert "Previous attempt rejected" in retry
    assert "explain one likely impact on demand for own-brand food" in rejected
    assert "Check the source" in repair
    assert result.prompt == (
        "With reference to Figure 1 and Extract A, explain one likely consequence for "
        "demand for own-brand food arising from a fall in real household incomes."
    )
    data = json.loads(accepted.rsplit("\n", 1)[1])
    assert data["candidate_prompt"] == result.prompt
    assert data["blueprint"]["mark_scheme"] == original.mark_scheme
    assert data["blueprint"]["prompt"] == original.prompt
    assert data["blueprint"]["source_text"] == original.source_text
    assert review._resume_question(original, result.model_dump(mode="json")) == result


@pytest.mark.parametrize("revised", [False, True])
def test_repeated_compact_stem_cannot_get_a_second_vote(syllabus, revised):
    paper = build_paper_blueprint(
        load_builtin_paper_config("paper_3"), syllabus, seed=26080120
    )
    question = paper.questions[0]
    topic = syllabus.get_topic(question.topic_id)
    rejected = {"focus": "impact on"}
    client = Examiner(
        rejected,
        verdict(["Check the source"]),
        rejected,
        {"focus": "consequence for"} if revised else rejected,
        verdict([]),
    )
    if revised:
        result = review._author_question(client, paper, question, topic, "")
        assert "consequence for" in result.prompt
        assert result.prompt in client.prompts[-1]
    else:
        with pytest.raises(ValueError, match="Check the source"):
            review._author_question(client, paper, question, topic, "")
    assert len(client.prompts) == (5 if revised else 4)
    for retry in client.prompts[2:4]:
        assert "Check the source" in retry
        assert "Choose a different focus" in retry


@pytest.mark.parametrize("paper_id,seed", [("paper_1", 13), ("paper_2", 5)])
def test_compact_effect_keeps_the_existing_source_specific_review(
    syllabus, paper_id, seed
):
    paper = build_paper_blueprint(load_builtin_paper_config(paper_id), syllabus, seed)
    question = next(q for q in paper.questions if q.number == "6(a)")
    assert review._open_effect(question)
    bound = review._bound_source_stem(question)
    assert bound is not None and bound.review is not None
    assert review._compact_stem(question) == bound


def test_neutral_links_do_not_replace_the_inflation_task(question):
    scenario = review.SCENARIOS["2.6"]
    question.topic_id = "2.6"
    question.marks = 5
    question.command_word = "explain"
    question.source_reference = "Extract A"
    question.prompt = (
        f"With reference to Extract A, explain one likely effect of {scenario.event} "
        f"on {scenario.outcome}."
    )
    assert review._open_effect(question)
    assert review._compact_stem(question) is None


def test_compact_effect_review_keeps_actual_question_sources_and_veto(syllabus):
    paper = build_paper_blueprint(
        load_builtin_paper_config("paper_3"), syllabus, 26080120
    )
    original = paper.questions[0]
    candidate = original.model_copy(
        update={
            "prompt": (
                "With reference to Figure 1 and Extract A, explain how demand for own-brand food "
                "might change following a fall in real household incomes."
            )
        }
    )
    spec = review._review_specification(
        syllabus.get_topic(candidate.topic_id), candidate, paper
    )
    client = Examiner(verdict(["Missing reference"]))
    result = independent_review(
        client,
        item_id="1(a)",
        subject="Edexcel A-level Economics A",
        blueprint=original,
        candidate=candidate,
        specification=spec,
    )
    assert not result.approved and result.issues == ["Missing reference"]
    (prompt,) = client.prompts
    data = json.loads(prompt.rsplit("\n", 1)[1])
    assert data["candidate_prompt"] == candidate.prompt
    assert data["blueprint"]["prompt"] == original.prompt
    assert data["specification"] == json.loads(json.dumps(spec))
    assert data["blueprint"]["mark_scheme"] == original.mark_scheme
    assert data["blueprint"]["assessment_objectives"] == original.assessment_objectives
    assert data["blueprint"]["source_instance"] == original.source_instance.model_dump(
        mode="json"
    )
    assert "candidate" not in data
    assert "no student response" in prompt


@pytest.mark.parametrize("compact, same_credit", [(True, False), (False, True)])
def test_changed_credit_or_full_review_includes_both_complete_items(
    compact, same_credit
):
    client = Examiner(verdict([]))
    client.compact_local_ollama = compact
    original = {"prompt": "Explain X.", "parts": [], "mark_scheme": ["X."]}
    candidate = {**original, "prompt": "Explain the meaning of X."}
    if not same_credit:
        candidate["mark_scheme"] = ["Y."]
    independent_review(
        client,
        item_id="1(a)",
        subject="Edexcel A-level Economics A",
        blueprint=original,
        candidate=candidate,
        specification={},
    )
    data = json.loads(client.prompts[0].rsplit("\n", 1)[1])
    assert data["blueprint"] == original
    assert data["candidate"] == candidate


@pytest.mark.parametrize("kind", ["context_capacity", "provider_capability"])
def test_editor_capacity_failure_stops_authoring_immediately(syllabus, kind):
    paper = build_paper_blueprint(
        load_builtin_paper_config("paper_3"), syllabus, seed=26080120
    )
    question = paper.questions[0]
    topic = syllabus.get_topic(question.topic_id)
    problem = review.GenerationEvidenceError("Cannot review", details={"kind": kind})

    def unavailable(request):
        raise problem

    client = Examiner({"focus": "impact on"}, unavailable)
    with pytest.raises(review.GenerationEvidenceError) as caught:
        review._author_question(client, paper, question, topic, "")
    assert caught.value is problem
    assert len(client.prompts) == 2
