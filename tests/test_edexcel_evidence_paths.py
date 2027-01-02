"""Check compact Edexcel authoring and printed evidence without a live model."""

from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from pastpapergen import ollama_client as review
from pastpapergen import render_pdf as render
from pastpapergen.generator import build_paper_blueprint
from pastpapergen.paper_configs import load_builtin_paper_config
from pastpapergen.syllabus import load_syllabus
from reportlab.pdfgen.canvas import Canvas

from Backend.Core import pdf as documents
from tests.support.edexcel import economic_answer


@pytest.fixture(scope="module")
def syllabus():
    return load_syllabus(
        Path("Resources/economics/edexcel-a/generator/data/syllabus_seed.json")
    )


@pytest.fixture(scope="module")
def papers(syllabus):
    return {
        (number, seed): build_paper_blueprint(
            load_builtin_paper_config(f"paper_{number}"), syllabus, seed=seed
        )
        for number, seed in [
            (1, 2),
            (1, 5),
            (1, 13),
            (2, 2),
            (2, 3),
            (2, 5),
            (3, 1),
            (3, 2),
            (3, 6),
            (3, 26080120),
        ]
    }


class Editor:
    compact_local_ollama = True

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []

    def generate_request(self, request):
        self.requests.append(request)
        assert self.responses, "unexpected model call"
        result = self.responses.pop(0)
        if callable(result):
            result = result(request)
        assert set(result) == set(request.schema["properties"])
        return result


def wrong_answer(request):
    correct = economic_answer(request)["best_option"]
    return choice("B" if correct == "A" else "A")


def choice(letter):
    return {"best_option": letter, "wording_issue": ""}


@pytest.mark.parametrize(
    "number,seed,index,old,new,diagnostic",
    [
        (1, 5, 0, "-0.7", "-0.75", "printed coefficients"),
        (1, 2, 0, "£4 contribution", "£40 contribution", "printed amounts"),
        (1, 2, 0, "£4 contribution", "£4.50 contribution", "printed amounts"),
        (1, 2, 0, "£2,000", "£2,000,000", "printed amounts"),
        (3, 6, 0, "The 17 million", "The 18 million", "externality credit"),
        (3, 6, 0, "£6", "£60", "externality credit"),
        (3, 6, 1, "28%", "128%", "vacancy change"),
        (3, 6, 1, "28%", "-28%", "vacancy change"),
        (3, 26080120, 6, "14 weeks", "114 weeks", "vacancy change"),
        (3, 26080120, 6, "12%", "9%", "vacancy change"),
        (3, 26080120, 6, "9% wage", "12% wage", "vacancy change"),
        (3, 6, 5, "7%", "17%", "two figures"),
        (3, 6, 5, "7%", "0.7%", "two figures"),
    ],
)
def test_credit_requires_whole_printed_quantities(
    papers, number, seed, index, old, new, diagnostic
):
    q = papers[number, seed].questions[index].model_copy(deep=True)
    owner = q.parts[0] if q.parts else q
    assert old in " ".join(owner.mark_scheme)
    owner.mark_scheme = [line.replace(old, new) for line in owner.mark_scheme]
    client = Editor()
    check = (
        review._review_printed_source_parts
        if q.parts
        else review._compact_stem(q).review
    )
    with pytest.raises(ValueError, match=diagnostic):
        check(client, q)
    assert not client.requests


@pytest.mark.parametrize(
    "number,seed,index,focus,review_phrase",
    [
        (1, 13, 5, "influence", "binding price ceiling"),
        (1, 13, 6, "determining", "two distinct factors"),
        (1, 13, 7, "influence", "evaluation credit"),
        (1, 13, 8, "gains", "evaluation credit"),
        (1, 13, 9, "affect", "evaluation credit"),
        (1, 13, 10, "influence", "evaluation credit"),
        (2, 5, 5, "shape", "factory example"),
        (3, 1, 7, "can alter", "inspection fee"),
        (3, 2, 6, "affect", "two distinct factors"),
        (3, 6, 0, "releasing", "third-party cost"),
        (3, 6, 1, "capacity and costs", "conditions affecting retention"),
        (3, 26080120, 5, "releasing", "third-party cost"),
        (3, 26080120, 6, "capacity and costs", "conditions affecting retention"),
        (3, 6, 3, "impact", "top evaluation band"),
        (3, 6, 5, "responds weakly to a price rise", "Fixed capacity"),
    ],
)
def test_authoring_binds_stems_to_evidence_and_replays(
    papers, syllabus, number, seed, index, focus, review_phrase
):
    paper = papers[number, seed]
    original = paper.questions[index]
    component = "verb" if focus == "releasing" else "focus"
    preliminary = {
        "releasing": [{"cost_per_dose": 6}],
        "capacity and costs": [{"vacancies_percent": 28}],
        "impact": [economic_answer, economic_answer],
    }.get(focus, [])
    editor = Editor({component: focus}, *preliminary, economic_answer, economic_answer)
    authored = review._author_question(
        editor, paper, original, syllabus.get_topic(original.topic_id), ""
    )
    assert not editor.responses
    assert editor.requests[0].generation_seed == seed
    assert focus in editor.requests[0].schema["properties"][component]["enum"]
    assert review_phrase in editor.requests[-1].prompt
    assert focus in authored.prompt
    assert authored.source_text == original.source_text
    assert authored.mark_scheme == original.mark_scheme
    assert authored.assessment_contract == original.assessment_contract
    assert (
        review._resume_question(original, authored.model_dump(mode="json")) == authored
    )


@pytest.mark.parametrize(
    "seed,index,change",
    [
        (6, 0, "wrong_figure"),
        (26080120, 5, "truncated_cost"),
        (26080120, 5, "no_table"),
        (26080120, 5, "wrong_extract"),
        (6, 1, "no_table"),
        (6, 1, "swapped_rates"),
        (26080120, 6, "wrong_extract"),
        (26080120, 6, "unprinted_figure"),
        (26080120, 6, "missing_duration"),
        (26080120, 6, "no_barrier"),
    ],
)
def test_worked_answers_reject_mislabelled_or_conflicting_sources(
    papers, seed, index, change
):
    from Backend.Core.subjects.edexcel_source_reasoning import printed_reasoning

    question = papers[3, seed].questions[index]
    bound = review._compact_stem(question)
    stem = bound.frame.format(focus=bound.choices[0])
    authored = question.model_copy(
        update={"prompt": f"With reference to {question.source_reference}, {stem}"}
    )
    item = review._question_solver_item(question, authored)
    assert printed_reasoning(item) is not None
    source = item["stimulus"]
    if change == "wrong_figure":
        item["prompt"] = item["prompt"].replace("Figure 1", "Figure 3")
    elif change == "unprinted_figure":
        item["prompt"] = item["prompt"].replace("Extract E", "Figure 2 and Extract E")
    elif change == "wrong_extract":
        source["source_text"] = (
            source["source_text"]
            .replace("Extract D", "Extract A")
            .replace("Extract E", "Extract A")
        )
    elif change == "no_table":
        source["rows"] = []
    elif change == "truncated_cost":
        source["source_text"] = source["source_text"].replace("£6", "£60")
    elif change == "swapped_rates":
        source["rows"][3][1], source["rows"][4][1] = (
            source["rows"][4][1],
            source["rows"][3][1],
        )
    elif change == "no_barrier":
        source["source_text"] = source["source_text"].replace(
            "professional registration limits",
            "professional registration does not limit",
        )
    else:
        source["source_text"] = source["source_text"].replace("14 weeks", "a fortnight")
    assert printed_reasoning(item) is None


def test_missing_vacancy_duration_stops_review_before_a_model_call(papers, monkeypatch):
    question = papers[3, 26080120].questions[6]
    data = render.candidate_stimulus_data(question)
    data["source_text"] = data["source_text"].replace("14 weeks", "several weeks")
    monkeypatch.setattr(review, "candidate_stimulus_data", lambda _: data)
    with pytest.raises(ValueError, match="Missing specialist labour figures"):
        review._review_printed_labour_case(Editor(), question)


def test_repeating_a_rejected_verb_cannot_override_a_negative_source_review(
    papers, syllabus
):
    paper = papers[3, 6]
    question = paper.questions[0]
    repeated = {"verb": "releasing"}
    editor = Editor(repeated, {"cost_per_dose": 6}, wrong_answer, repeated, repeated)
    with pytest.raises(ValueError, match="externality review failed"):
        review._author_question(
            editor, paper, question, syllabus.get_topic(question.topic_id), ""
        )
    assert not editor.responses
    assert all("externality review failed" in r.prompt for r in editor.requests[-2:])


@pytest.mark.parametrize(
    "number,seed,index,before,diagnostic",
    [
        (1, 13, 5, [], "price-ceiling"),
        (1, 13, 6, [], "factor review"),
        (1, 13, 7, [], "assessment review"),
        (2, 5, 5, [], "FDI review"),
        (3, 1, 7, [], "intervention review"),
        (3, 6, 0, [{"cost_per_dose": 6}], "externality review"),
        (3, 6, 1, [{"vacancies_percent": 28}], "labour-market review"),
        (3, 26080120, 5, [{"cost_per_dose": 6}], "externality review"),
        (3, 26080120, 6, [{"vacancies_percent": 28}], "labour-market review"),
        (3, 6, 3, [], "synoptic source"),
        (3, 6, 3, [economic_answer, economic_answer], "synoptic evaluation"),
        (3, 6, 5, [], "short-run supply"),
    ],
)
def test_independent_rejection_blocks_each_source_review(
    papers, number, seed, index, before, diagnostic
):
    question = papers[number, seed].questions[index]
    editor = Editor(*before, wrong_answer)
    with pytest.raises(ValueError, match=diagnostic):
        review._compact_stem(question).review(editor, question)
    assert not editor.responses


@pytest.mark.parametrize(
    "number,seed,index,diagnostic",
    [
        (1, 13, 5, "price-ceiling credit"),
        (2, 5, 5, "FDI marking"),
        (3, 1, 7, "intervention marking"),
        (3, 6, 0, "externality credit"),
        (3, 6, 1, "vacancy change"),
        (3, 6, 3, "both mark budgets"),
        (3, 6, 5, "supply credit"),
    ],
)
def test_empty_application_credit_fails_before_review(
    papers, number, seed, index, diagnostic
):
    original = papers[number, seed].questions[index]
    editor = Editor()
    with pytest.raises(ValueError, match=diagnostic):
        review._compact_stem(original).review(
            editor, original.model_copy(update={"mark_scheme": []})
        )
    assert not editor.requests


def test_diagram_review_keeps_both_parts_and_key(papers, syllabus):
    paper = papers[1, 2]
    question = paper.questions[2]
    keyed = next(part for part in question.parts if part.options)
    client = Editor(economic_answer, economic_answer, choice(keyed.correct_option))
    reviewed = review._review_immutable_question(
        client, paper, question, syllabus.get_topic(question.topic_id)
    )
    assert len(client.requests) == 3
    assert keyed.prompt in client.requests[2].prompt
    assert client.requests[2].prompt.splitlines()[-4:] == [
        f"{o.label}. {o.text}" for o in keyed.options
    ]
    assert reviewed.parts == question.parts
    assert reviewed.provenance == "reviewed-deterministic-contract"


@pytest.mark.parametrize(
    "number,seed,index,message",
    [(1, 2, 0, "shutdown option"), (2, 2, 4, "inactivity option")],
)
def test_semantic_approval_cannot_overrule_source_owned_choice(
    papers, number, seed, index, message
):
    q = papers[number, seed].questions[index].model_copy(deep=True)
    keyed = next(part for part in q.parts if part.options)
    keyed.correct_option = next(
        option.label for option in keyed.options if option.label != keyed.correct_option
    )
    client = Editor(economic_answer, economic_answer)
    with pytest.raises(ValueError, match=message):
        review._review_printed_source_parts(client, q)
    assert len(client.requests) == 2


@pytest.mark.parametrize(
    "seed,row,column,replacement,message",
    [
        (2, 0, 2, "Marginal cost", "printed output"),
        (2, 1, 1, "£12", "continuing production"),
        (5, 1, 0, "Students", "age groups"),
        (5, 1, 1, "-0.1", "stated comparison"),
    ],
)
def test_invalid_printed_table_fails_before_model_call(
    papers, monkeypatch, seed, row, column, replacement, message
):
    original = papers[1, seed].questions[0]
    data = render.candidate_stimulus_data(original)
    data["rows"][row][column] = replacement
    monkeypatch.setattr(review, "candidate_stimulus_data", lambda _: data)
    with pytest.raises(ValueError, match=message):
        review._review_printed_source_parts(Editor(), original)


def test_external_cost_requires_a_public_sentence_even_with_givens(papers, monkeypatch):
    q = papers[3, 6].questions[0]
    data = render.candidate_stimulus_data(q)
    data["source_text"] = "The production of medicine affects neighbours."
    monkeypatch.setattr(review, "candidate_stimulus_data", lambda _: data)
    with pytest.raises(ValueError, match="Missing printed"):
        review._review_printed_externality(Editor(), q)


def test_missing_supply_comparison_rejected(papers):
    q = (
        papers[3, 6]
        .questions[5]
        .model_copy(update={"source_text": "Prices increased."})
    )
    with pytest.raises(ValueError, match="both printed changes"):
        review._review_bound_short_run_supply(Editor(), q)


@pytest.mark.parametrize(
    "source,expected",
    [
        (
            "Higher rates reduce borrowing. Consumer spending falls.",
            "Higher rates reduce borrowing.",
        ),
        ("", "This question concerns Lending."),
    ],
)
def test_multipart_stem_uses_supplied_case_only(papers, source, expected):
    original = papers[1, 2].questions[0]
    q = original.model_copy(
        update={"section": "B", "source_text": source, "source_title": "Lending"}
    )
    assert review._bound_source_stem(q) is None
    assert review._merge_question_text(q, "An invented fact.") == expected


def test_intervention_prompt_allows_both_costs_and_benefits(papers, syllabus):
    paper = papers[3, 1]
    q = paper.questions[7]
    prompt = review.build_question_prompt(
        q, syllabus.get_topic(q.topic_id), paper.paper_id
    )
    assert "covering both producers and consumers" in prompt
    assert "assume incentives improve" in prompt
    assert "AR, MR, AC and MC" in review._stimulus_description("cost_revenue_graph")


@pytest.mark.parametrize(
    "number,seed,index,break_page,extra",
    [
        (1, 2, 0, True, 1),
        (1, 13, 8, True, 2),
        (3, 6, 0, True, 0),
        (3, 6, 3, True, 6),
        (3, 6, 4, False, 5),
    ],
)
def test_answer_pages_respect_alternative_questions(
    papers, number, seed, index, break_page, extra
):
    paper = papers[number, seed]
    q = paper.questions[index]
    assert render._force_new_page_after_question(paper.paper_id, q) is break_page
    assert render._extra_answer_pages(paper.paper_id, q) == extra


@pytest.mark.parametrize(
    "paper,section,expected",
    [
        ("paper_1", "A", "30 minutes"),
        ("paper_2", "B", "Question 6"),
        ("paper_3", "A", "EITHER Question 1(d) OR 1(e)"),
        ("paper_3", "B", "EITHER Question 2(d) OR 2(e)"),
    ],
)
def test_section_instructions_match_source_booklet(paper, section, expected):
    assert expected in render._section_instruction(paper, section)
    if paper == "paper_3":
        number = 1 if section == "A" else 2
        assert f"Question {number}." in render._source_reading_prompt(paper, section)


def test_empty_source_section_has_no_invented_extracts(syllabus):
    assert render._section_b_extracts([]) == []
    assert render._source_title([], syllabus) == "Economic context"


@pytest.mark.parametrize(
    "marks,lines", [(5, 10), (8, 18), (10, 25), (15, 31), (25, 38)]
)
def test_answer_space_for_each_tariff(marks, lines):
    assert render._answer_line_count(marks) == lines


@pytest.mark.parametrize(
    "prompt,labels",
    [
        ("Draw the effects on aggregate demand", ("Price level", "Real output")),
        ("Draw a PPC", ("Good Y", "Good X")),
    ],
)
def test_draw_task_axes_match_prompt(prompt, labels):
    assert render._axis_labels_for_draw_prompt(prompt) == labels


def test_embedded_choices_keep_order_and_remove_repeated_labels():
    part = SimpleNamespace(
        prompt="Question 5 (b) (b) b. Which type? A exports; B imports; C tariffs; D quotas.",
        label="b",
        options=[],
    )
    assert render._mcq_choices(part) == (
        "Which type?",
        [("A", "exports"), ("B", "imports"), ("C", "tariffs"), ("D", "quotas")],
    )


@pytest.mark.parametrize("line", ["", "• Advantage", "As a result", "Opaque claim"])
def test_empty_and_context_free_credit_is_discarded(line):
    assert render._normalise_mark_point(line) == ""


def test_concentration_credit_preserves_calculation_and_answer():
    work = render._calculation_answer_lines(
        "Calculate the three-firm concentration ratio."
    )
    assert work[1] == "24.6% + 19.5% + 7.7% = 51.8%"
    assert work[2].endswith("51.8%.")


def test_blank_scheme_pages_have_no_spurious_credit_or_extra_page():
    canvas = Canvas(BytesIO(), pagesize=render.MS_PAGE_SIZE)
    render._draw_ms_blank_page(canvas, "header")
    canvas.showPage()
    render._draw_ms_blank_page(canvas, "grid")
    canvas.showPage()
    render._pad_mark_scheme_pages(canvas, 4)
    with documents.open(stream=canvas.getpdfdata()) as document:
        assert len(document) == 4
        assert document[0].get_text().split() == [
            "Question",
            "Number",
            "Answer",
            "Mark",
        ]
        assert document[1].get_drawings()
        assert all(not document[i].get_text().strip() for i in (1, 2, 3))


@pytest.mark.parametrize(
    "kind,label",
    [
        ("shutdown_cost_table", "AVC"),
        ("market_share_bar_chart", "Lloyds"),
        ("inequality_line_chart", "Gini coefficient"),
        ("payoff_matrix", "10, 4"),
    ],
)
def test_legacy_stimulus_dispatch_preserves_public_labels(kind, label):
    canvas = Canvas(BytesIO())
    bottom = render._draw_stimulus(canvas, kind, 70, 650)
    assert 0 < bottom < 650
    with documents.open(stream=canvas.getpdfdata()) as doc:
        assert label in doc[0].get_text()


def test_payoff_projection_preserves_player_order(papers):
    q = (
        papers[1, 2]
        .questions[0]
        .model_copy(update={"stimulus_kind": "payoff_matrix", "source_instance": None})
    )
    data = render.candidate_stimulus_data(q)
    assert data["row_player"] == "Firm A"
    assert data["column_player"] == "Firm B"
    assert data["payoffs_A_B"] == [[[8, 8], [4, 10]], [[10, 4], [6, 6]]]


@pytest.mark.parametrize("index", [0, 5])
def test_question_body_prints_tariff_and_prompt(papers, index):
    q = papers[1, 2].questions[index]
    canvas = Canvas(BytesIO())
    bottom = render._draw_question(canvas, q, 55, 790)
    assert 0 < bottom < 790
    with documents.open(stream=canvas.getpdfdata()) as doc:
        text = " ".join(doc[0].get_text().split())
        assert q.prompt[:24] in text
        for part in q.parts or [q]:
            assert f"({part.marks})" in text
            assert part.prompt[:20] in text


@pytest.mark.parametrize(
    "broken",
    [
        [],
        [
            "Instructions",
            "Knowledge (AO1): full",
            "KAA 1: point",
            "Evaluation (AO4): 0 none",
            "Evaluation 1: credit",
        ],
        [
            "Instructions",
            "Knowledge (AO1): 0 none",
            "Unlabelled: point",
            "Evaluation (AO4): 0 none",
            "Evaluation 1: credit",
        ],
    ],
)
def test_partial_grids_are_not_displayed_as_complete_scales(broken):
    assert render._level_grid("7", broken) is None


def test_aggregate_demand_review_rejects_inconsistent_credit(papers, syllabus):
    paper = papers[2, 3]
    question = paper.questions[3].model_copy(deep=True)
    assert question.stimulus_kind == "ad_as_diagram"
    written = next(part for part in question.parts if not part.options)
    written.prompt = (
        "Explain conflicts between inflation and employment after interest rates rise."
    )
    written.mark_scheme = ["Higher borrowing costs do not affect spending."]
    client = Editor(wrong_answer)
    with pytest.raises(ValueError, match="failed printed source and credit"):
        review._review_immutable_question(
            client, paper, question, syllabus.get_topic(question.topic_id)
        )
    assert "higher borrowing costs" in client.requests[0].prompt
    assert written.mark_scheme[0] in client.requests[0].prompt


def test_synoptic_assessment_must_check_both_market_scales(papers):
    original = papers[3, 6].questions[3]
    q = original.model_copy(update={"prompt": "Describe one market."})
    assert review._bound_source_stem(q) is None


def test_generic_prompt_respects_source_reference_and_command(papers):
    original = papers[3, 6].questions[3]
    q = original.model_copy(
        update={
            "marks": 6,
            "source_reference": "Source material",
            "command_word": "Analyse",
        }
    )
    assert not review._matches_expected_question_style(q, "Analyse the market.")
    assert review._matches_expected_question_style(
        q, "With reference to the source material, analyse the market."
    )
    assert not review._matches_expected_question_style(
        q, "With reference to the source material, draw a graph."
    )


def test_diagram_marking_criteria_include_axes_and_annotation(papers, syllabus):
    q = papers[1, 2].questions[2]
    lines = render._part_mark_scheme_lines(
        q, q.parts[0], syllabus.get_topic(q.topic_id)
    )
    assert "1 mark for correctly labelled axes or curves." in lines
    assert "1 mark for accurate annotation or explanation of the final effect." in lines


def test_legacy_marking_fallback_keeps_explicit_tariff(papers, syllabus):
    q = papers[1, 2].questions[0]
    part = q.parts[0].model_copy(
        update={
            "command_word": "identify",
            "mark_breakdown": "Knowledge 1, Application 3",
        }
    )
    lines = render._part_mark_scheme_lines(q, part, syllabus.get_topic(q.topic_id))
    assert part.mark_breakdown in lines
    assert "Knowledge 2, Application 2" not in lines


@pytest.mark.parametrize("letter", "ABCD")
def test_source_review_cannot_pass_by_always_picking_one_letter(papers, letter):
    question = papers[1, 13].questions[5]
    editor = Editor(choice(letter), choice(letter))
    with pytest.raises(ValueError, match="price-ceiling"):
        review._compact_stem(question).review(editor, question)


@pytest.mark.parametrize(
    "second",
    [
        wrong_answer,
        choice("multiple"),
        choice("none"),
        {"best_option": "A", "wording_issue": "The ceiling is not binding."},
    ],
)
def test_reordered_probe_can_veto_a_correct_first_decision(papers, second):
    question = papers[1, 13].questions[5]
    editor = Editor(economic_answer, second)
    with pytest.raises(ValueError, match="price-ceiling"):
        review._compact_stem(question).review(editor, question)
    assert not editor.responses
    assert len(editor.requests) == 2


def test_contrast_review_moves_every_option_without_changing_the_stem():
    choices = [
        "A smaller effective labour supply",
        "A new hiring subsidy",
        "A rise in productivity",
        "A change in exports",
    ]
    original = list(choices)
    positions = set()
    for index in range(24):
        stem = f"Case {index}. Which effect follows from increased inactivity?"
        editor = Editor(economic_answer, economic_answer)
        assert review._review_contrasts(editor, stem=stem, choices=choices).approved
        first, second = editor.requests
        left = first.prompt.splitlines()
        right = second.prompt.splitlines()
        assert left[:-4] == right[:-4]
        assert left[-5] == stem
        left_text = [option[3:] for option in left[-4:]]
        right_text = [option[3:] for option in right[-4:]]
        assert sorted(left_text) == sorted(choices)
        assert right_text == left_text[::-1]
        positions.add(economic_answer(first)["best_option"])
        assert economic_answer(first) != economic_answer(second)
    assert positions == set("ABCD")
    assert choices == original
