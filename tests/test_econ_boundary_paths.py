"""Check economics source, marking and cache boundaries without live inference."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from aqaecongen import generator as aqa
from ocregen import generator as ocr
from pastpapergen import generator as edexcel
from pastpapergen import ollama_client as review
from pastpapergen.paper_configs import load_builtin_paper_config
from pastpapergen.selection_contracts import selection_contract
from pastpapergen.syllabus import load_syllabus
from pastpapergen.validation import validate_blueprint

from tests.support.edexcel import economic_answer, forced_part
from tests.support.fixtures import RequestOnlyClient


def paper(number, seed):
    config = load_builtin_paper_config(f"paper_{number}")
    syllabus = load_syllabus(
        Path("Resources/economics/edexcel-a/generator/data/syllabus_seed.json")
    )
    result = edexcel.build_paper_blueprint(config, syllabus, seed)
    validate_blueprint(result, config, syllabus)
    return result, config, syllabus


@pytest.mark.parametrize(
    "builder", [aqa.build_paper, ocr.build_paper, edexcel.build_paper_blueprint]
)
@pytest.mark.parametrize("seed", [True, False, 1.5, "7"])
def test_seed_must_be_replayable_as_an_integer(builder, seed):
    with pytest.raises(ValueError, match="seed"):
        builder(None, None, seed)


@pytest.mark.parametrize(
    "end,term",
    [(20, "unchanged"), (25, "an increase of 5.0"), (10, "a decrease of 10.0")],
)
def test_unbound_index_direction(end, term):
    rule = SimpleNamespace(id="relationship_3", command_word="Compare")
    _, credit = ocr._data_response(
        rule, "growth", "the extract", None, [20, end], {}, []
    )
    assert term in credit[1]


@pytest.mark.parametrize(
    "mutation", ["key", "duplicate", "reordered", "blank", "substitution"]
)
def test_edexcel_mcq_key_requires_the_printed_option(mutation):
    result, config, syllabus = paper(1, 5)
    part = next(p for p in result.questions[0].parts if p.options)
    if mutation == "key":
        part.correct_option = next(
            o.label for o in part.options if o.label != part.correct_option
        )
    elif mutation == "duplicate":
        part.options[0].text = "  " + part.options[1].text.upper() + " "
    elif mutation == "reordered":
        part.options.reverse()
    elif mutation == "blank":
        part.options[0].text = "   "
    else:
        next(
            o for o in part.options if o.label == part.correct_option
        ).text = "A different answer"
    with pytest.raises(ValueError, match="MCQ"):
        validate_blueprint(result, config, syllabus)


@pytest.mark.parametrize("mutation", ["missing", "extra", "duplicate", "unknown"])
def test_selection_rejects_malformed_option_sets(mutation):
    question = forced_part("market_share_bar_chart", "mcq", 1)
    part = question.parts[0]
    if mutation == "missing":
        part.options.pop()
    elif mutation == "extra":
        part.options.append(part.options[0])
    elif mutation == "duplicate":
        part.options[0].label = part.options[1].label
    else:
        part.correct_option = "X"
    with pytest.raises(ValueError, match="distinct options"):
        selection_contract(part, question.source_instance)


@pytest.mark.parametrize(
    "field,value",
    [
        ("expected_minutes", 90),
        ("marks", True),
        ("provenance", "raw"),
        ("number", "2"),
        ("unexpected", 1),
    ],
)
def test_resume_checks_raw_values_before_model_coercion(field, value):
    question = forced_part("market_share_bar_chart", "mcq", 1)
    data = question.model_dump(mode="json")
    data["provenance"] = "reviewed-deterministic-contract"
    assert review._resume_question(question, data).prompt == question.prompt
    data[field] = value
    with pytest.raises(ValueError, match="reviewed contract"):
        review._resume_question(question, data)


class Replies(RequestOnlyClient):
    compact_local_ollama = True
    supports_parallel_generation = False

    def __init__(self, *answers):
        self.answers = list(answers)
        self.requests = []

    def generate_request(self, request):
        self.requests.append(request)
        assert self.answers, "unexpected inference"
        answer = self.answers.pop(0)
        return answer(request) if callable(answer) else answer


@pytest.mark.parametrize(
    "number,field,choices,budget",
    [
        ("1(a)", "verb", ["discharging", "releasing"], 96),
        ("1(b)", "focus", ["staffing and operating costs", "capacity and costs"], 64),
        ("1(c)", "focus", ["could reshape", "can alter"], 64),
    ],
)
def test_compact_source_selects_only_printed_choices_and_exhausts_retries(
    number, field, choices, budget
):
    blueprint, _, syllabus = paper(3, 0)
    q = next(q for q in blueprint.questions if q.number == number)
    topic = syllabus.get_topic(q.topic_id)
    client = Replies(*[{field: "unknown"}] * 3)
    with pytest.raises(ValueError, match="Choose"):
        review._author_question(client, blueprint, q, topic, "")
    assert len(client.requests) == 3
    for attempt, request in enumerate(client.requests, 1):
        assert request.output_budget == budget
        assert request.attempt == attempt
        assert request.schema["properties"][field]["enum"] == choices
        assert ("Previous attempt rejected" in request.prompt) == (attempt > 1)


@pytest.mark.parametrize(
    "number,seed,position", [(1, 2, 1), (1, 3, 4), (1, 5, 1), (2, 2, 5), (2, 3, 3)]
)
def test_review_cannot_override_the_printed_credit(number, seed, position):
    blueprint, _, _ = paper(number, seed)
    q = blueprint.questions[position - 1]
    client = Replies({"best_option": "none", "wording_issue": "Ambiguous outcome"})
    with pytest.raises(ValueError, match="failed printed source and credit review"):
        review._review_printed_source_parts(client, q)
    assert len(client.requests) == 1


def test_partial_source_review_requires_both_parts():
    q = forced_part("imperfect_information_context", "mcq", 1)
    with pytest.raises(ValueError, match="written"):
        review._review_printed_source_parts(Replies(), q)


@pytest.mark.parametrize(
    "primary,comparison,expected",
    [
        ([100, 100], [10, 10], "Neither index"),
        ([100, 110], [10, 10], "Only one index"),
        ([100, 110], [10, 20], "same direction"),
        ([100, 110], [10, 9], "opposite directions"),
    ],
)
def test_paired_index_relationship(primary, comparison, expected):
    figure: dict[str, Any] = {
        "number": "2.1",
        "labels": ["2021", "2022"],
        "series": [
            {"label": "Export volume index", "values": primary},
            {"label": "Freight cost index", "values": comparison},
        ],
    }
    context: dict[str, object] = {}
    references: list[str] = []
    rule = SimpleNamespace(id="extract_2_compare", command_word="Compare")
    prompt, scheme = ocr._data_response(
        rule, "exports", "Extract 2", figure, primary, context, references
    )
    assert "2021 to 2022" in prompt
    assert expected in scheme[-1]
    assert references == ["Figure 2.1"]
    assert context["required_prompt_terms"] == [
        "Export volume index",
        "Freight cost index",
    ]


@pytest.mark.parametrize(
    "bad",
    [
        "empty",
        "missing",
        "label",
        "length",
        "boolean",
        "infinite",
        "mismatch",
        "duplicate",
    ],
)
def test_inconsistent_index_comparisons_are_refused_before_binding(bad):
    rule = SimpleNamespace(id="extract_2_compare", command_word="Compare")
    values = [100, 105]
    figure: dict[str, Any] = {
        "number": "2.1",
        "labels": ["2021", "2022"],
        "series": [
            {"label": "Export volume index", "values": values.copy()},
            {"label": "Freight cost index", "values": [80, 93]},
        ],
    }
    if bad == "empty":
        values.clear()
    elif bad == "label":
        figure["series"][1]["label"] = "Unknown"
    elif bad == "length":
        figure["labels"].pop()
    elif bad == "boolean":
        values[0] = True
    elif bad == "infinite":
        figure["series"][0]["values"][0] = float("inf")
    elif bad == "mismatch":
        values[0] = 99
    elif bad == "duplicate":
        figure["series"][1]["label"] = "Export volume index"
    context: dict[str, object] = {}
    references: list[str] = []
    with pytest.raises(ValueError):
        ocr._data_response(
            rule,
            "exports",
            "Extract 2",
            None if bad == "missing" else figure,
            values,
            context,
            references,
        )
    assert not context and not references


@pytest.mark.parametrize(
    "number,seed,position", [(1, 3, 4), (1, 5, 1), (2, 2, 5), (2, 3, 3)]
)
def test_specialist_review_accepts_agreement_on_both_parts(number, seed, position):
    blueprint, _, _ = paper(number, seed)
    question = blueprint.questions[position - 1]
    key = next(part.correct_option for part in question.parts if part.options)
    answers = [economic_answer, economic_answer]
    if question.stimulus_kind != "labour_inactivity_context":
        answers.append({"best_option": key, "wording_issue": ""})
    client = Replies(*answers)
    review._review_printed_source_parts(client, question)
    assert not client.answers


@pytest.mark.parametrize("number,seed,position", [(1, 3, 4), (1, 5, 1), (2, 3, 3)])
def test_specialist_review_rejects_ambiguous_choices(number, seed, position):
    blueprint, _, _ = paper(number, seed)
    question = blueprint.questions[position - 1]
    client = Replies(
        economic_answer,
        economic_answer,
        {"best_option": "multiple", "wording_issue": ""},
    )
    with pytest.raises(ValueError, match="failed printed choice review"):
        review._review_printed_source_parts(client, question)


@pytest.mark.parametrize("bad", [True, 0, 1.5, "1"])
def test_printed_amount_reviews_refuse_wrong_types_and_values(bad):
    from decimal import Decimal

    client = Replies({"cost": bad})
    with pytest.raises(ValueError, match="recover"):
        review._verify_printed_amounts(
            client, "Recover the cost", {"cost": Decimal("1")}
        )


@pytest.mark.parametrize(
    "seed,market",
    [
        (6, "electric vehicles and battery production"),
        (8, "housing and construction"),
        (10, "the energy and utilities market"),
    ],
)
def test_compact_supply_keeps_the_market_in_the_selected_extract(seed, market):
    blueprint, _, syllabus = paper(3, seed)
    question = next(q for q in blueprint.questions if q.number == "2(a)")
    assert market in question.source_text
    topic = syllabus.get_topic(question.topic_id)
    client = Replies(
        {"focus": "responds weakly to a price rise"},
        economic_answer,
        economic_answer,
    )
    candidate = review._author_question(client, blueprint, question, topic, "")
    assert market in candidate.prompt
    data = candidate.model_dump(mode="json")
    assert review._resume_question(question, data).prompt == candidate.prompt
    data["prompt"] = candidate.prompt.replace(market, "another market")
    with pytest.raises(ValueError, match="scope term"):
        review._resume_question(question, data)


@pytest.mark.parametrize("workers", [1, 2])
def test_edexcel_difficulty_reports_each_question_once(monkeypatch, workers):
    blueprint, _, syllabus = paper(3, 6)
    question = blueprint.questions[5]
    assert question.number == "2(a)"
    selected = blueprint.model_copy(update={"questions": [question]})
    client = SimpleNamespace(parallel_review_workers=workers)
    monkeypatch.setattr(review.IndependentSolver, "solve", lambda *args: {})
    monkeypatch.setattr(review, "require_solution_matches_scheme", lambda *a, **k: None)
    monkeypatch.setattr(
        review,
        "require_difficulty_review",
        lambda *a, **k: SimpleNamespace(model_dump=lambda **kw: {}),
    )
    messages = []
    review.review_blueprint_difficulty(client, selected, syllabus, messages.append)
    assert messages == ["Calibrating difficulty 1/1: 2(a)"]


@pytest.mark.parametrize(
    "seed,vertical,horizontal",
    [
        (1, "Price", "Quantity"),
        (2, "Marginal costs/benefits", "Output"),
        (19, "Average cost", "Output"),
    ],
)
def test_edexcel_printed_axes_match_first_draw_criterion(seed, vertical, horizontal):
    from pastpapergen.render_pdf import _axis_labels_for_draw_prompt

    blueprint, _, _ = paper(1, seed)
    part = next(
        part
        for question in blueprint.questions
        for part in question.parts
        if part.command_word == "draw"
    )
    assert f"{vertical} and {horizontal.lower()} axes" in part.mark_scheme[0]
    assert _axis_labels_for_draw_prompt(part.prompt) == (vertical, horizontal)
