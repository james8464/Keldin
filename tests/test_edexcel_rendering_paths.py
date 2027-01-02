"""Offline checks of Edexcel PDF output and blind-review admission."""

from decimal import Decimal
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

import pytest
from pastpapergen import ollama_client as review
from pastpapergen import render_pdf as render
from pastpapergen.generator import build_paper_blueprint
from pastpapergen.paper_configs import load_builtin_paper_config
from pastpapergen.syllabus import load_syllabus
from pypdf import PdfReader
from reportlab.pdfgen.canvas import Canvas

from Backend.Core import pdf as documents
from Backend.Core.assessment_contracts import EvidenceRecord
from Backend.Core.subjects.economics_contracts import EconomicsSource
from tests.support.edexcel import economic_answer


@pytest.fixture(scope="module")
def syllabus():
    return load_syllabus(
        Path("Resources/economics/edexcel-a/generator/data/syllabus_seed.json")
    )


@pytest.fixture(scope="module")
def paper(syllabus):
    return build_paper_blueprint(load_builtin_paper_config("paper_3"), syllabus, seed=6)


def _printed(pdf):
    data = pdf.getpdfdata()
    assert len(PdfReader(BytesIO(data), strict=True).pages) == 1
    # Adjacent chart labels are separate draws even when pypdf infers a line.
    with documents.open(stream=data) as document:
        return document[0].get_text()


@pytest.mark.parametrize(
    ("section", "labels"),
    [
        ("A", ("Figure 1", "Figure 2", "Output index", "Investment index")),
        ("B", ("Figure 3", "2023", "2025", "Employment (000s)", "Extract D")),
    ],
)
def test_legacy_source_page_keeps_figure_labels(paper, section, labels):
    questions = [
        question.model_copy(update={"source_instance": None})
        for question in paper.questions
        if question.section == section
    ]
    pdf = Canvas(BytesIO())
    render._draw_paper_3_source_page(pdf, questions, section, 0, 780)
    text = _printed(pdf)
    for label in labels:
        assert label in text


def test_two_series_legend_is_printed_only_for_comparison():
    for comparison in (True, False):
        pdf = Canvas(BytesIO())
        render._draw_paper_3_line_figure(
            pdf, 60, 400, 430, 190, 1, "Production", "industry", two_series=comparison
        )
        text = _printed(pdf)
        assert "Figure 1: Production" in text
        assert ("Output index" in text) is comparison
        assert ("Investment index" in text) is comparison


def test_source_page_refuses_to_partially_print_an_oversized_extract():
    pdf = Mock(spec=Canvas)
    with pytest.raises(ValueError, match="refusing to truncate"):
        render._draw_paper_3_extracts(
            pdf, 60, 200, {"Extract A": "Prices.", "Extract B": "Revenue " * 90}, "AB"
        )
    pdf.drawString.assert_not_called()


@pytest.mark.parametrize(
    ("kind", "labels"),
    [
        ("market_share_bar_chart", ["Lloyds", "26.6%", "Santander", "10.9%"]),
        ("gdp_growth_bar_chart", ["Quarter", "A", "E"]),
        ("unemployment_rate_bar_chart", ["Economy", "UK", "FR", "ES", "US"]),
        ("bar_chart", ["Firms", "A", "D"]),
        ("inequality_line_chart", ["Gini coefficient", "Year"]),
        ("investment_line_chart", ["% GDP", "Quarter"]),
    ],
)
def test_legacy_axes_identify_the_series_and_categories(kind, labels):
    pdf = Canvas(BytesIO())
    draw = render._draw_bar_chart if "bar_chart" in kind else render._draw_line_graph
    bottom = draw(pdf, 70, 600, kind)
    assert 0 < bottom < 600
    lines = _printed(pdf).splitlines()
    for label in labels:
        assert label in lines


def test_payoff_matrix_preserves_row_and_column_payoffs():
    pdf = Canvas(BytesIO())
    bottom = render._draw_payoff_matrix(pdf, 70, 600)
    assert render._draw_context_box(pdf, 70, bottom, "Two firms compete.") < bottom
    lines = _printed(pdf).splitlines()
    assert [s for s in lines if "," in s and s[:1].isdigit()] == [
        "8, 8",
        "4, 10",
        "10, 4",
        "6, 6",
    ]
    assert "Two firms compete." in lines


@pytest.mark.parametrize(
    ("labels", "diagnostic"),
    [
        (["2025"], "distinct labels"),
        (["2025", "2025"], "distinct labels"),
        ([str(i) for i in range(50)], "overlap adjacent periods"),
    ],
)
def test_unreadable_chart_rejected(labels, diagnostic):
    source = EconomicsSource(
        source_id="chart",
        kind="investment_line_chart",
        labels=labels,
        values=[Decimal(1250 + i) for i in range(len(labels))],
    )
    with pytest.raises(ValueError, match=diagnostic):
        render._draw_instance_chart(Canvas(BytesIO()), 60, 650, source)


@pytest.mark.parametrize(
    ("prompt", "result"),
    [
        ("Cinema tickets falls by 5% given the PED value", "increases by 7%"),
        (
            "PES value for the rural market, quantity supplied increases by 3.6%",
            "price increases by 2.0%",
        ),
        ("Percentage change in the quantity demanded index", "increased by 18.6%"),
        (
            "Difference between the quantity demanded index and the average price index",
            "12.8 index points",
        ),
        ("Calculate the trade deficit in 2023", "gap between imports and exports"),
        ("Find the index-point increase", "measured in index points"),
        ("Calculate the HDI difference", "0.139"),
        ("Calculate change in exports", "units or direction"),
    ],
)
def test_calculation_guidance_identifies_the_expected_measure(prompt, result):
    lines = render._calculation_answer_lines(prompt)
    assert lines[0] == "Correct working:"
    assert result in lines[2]


_RECORD = EvidenceRecord(id="prices", text='{"source_id":"prices"}')


@pytest.mark.parametrize(
    ("stimulus", "records", "diagnostic"),
    [
        (None, [], "public mapping"),
        ({"rows": [{"mark_scheme": ["private"]}]}, [], "private assessment fields"),
        ({}, [_RECORD], "source-free"),
        ({"source_id": "   "}, [], "non-empty"),
        ({"source_id": "prices"}, [], "one unique"),
        ({"source_id": "prices"}, [_RECORD, _RECORD], "one unique"),
        ({"source_id": "costs"}, [_RECORD], "identity differs"),
        (
            {"source_id": "prices"},
            [EvidenceRecord(id="prices", text="invalid")],
            "public source JSON",
        ),
        (
            {"source_id": "prices", "amount": 2},
            [_RECORD],
            "differs from selected public",
        ),
        (
            {"source_id": "prices"},
            [EvidenceRecord(id="prices", text='{"rows":[{"correct_option":"A"}]}')],
            "private assessment fields",
        ),
    ],
)
def test_blind_solver_rejects_unusable_or_private_sources(
    stimulus, records, diagnostic
):
    with pytest.raises(ValueError, match=diagnostic):
        review._validate_solver_projection({"stimulus": stimulus}, records)


@pytest.mark.parametrize(
    ("change", "diagnostic"),
    [
        ({"marks": 50}, "immutable blueprint"),
        ({"source_text": "The opposite happened."}, "verified assessment data"),
        ({"mark_scheme": []}, "verified assessment data"),
        ({"prompt": "Evaluate " * 90}, "word stem word budget"),
    ],
)
def test_authored_candidate_must_retain_assessment_data(paper, change, diagnostic):
    original = paper.questions[0]
    with pytest.raises(ValueError, match=diagnostic):
        review._validate_ai_question(original, original.model_copy(update=change))


@pytest.mark.parametrize("field", ["mark_scheme", "indicative_content"])
def test_case_or_whitespace_does_not_create_additional_credit(field):
    items = ["Trade", "Wages", "Jobs", "Profits", "Capital"]
    content = {"mark_scheme": items, "indicative_content": items}
    content[field] = [*items[:-1], "   TRADE ", " "]
    with pytest.raises(ValueError, match="case-2 has insufficient"):
        review._validate_content_lists(5, item_id="case-2", **content)


class OfflineEditor:
    compact_local_ollama = True
    supports_parallel_generation = False

    def __init__(self, response):
        self.response = response
        self.requests = []

    def generate_request(self, request):
        self.requests.append(request)
        return self.response(request) if callable(self.response) else self.response

    def generate_json(self, prompt: str) -> dict[str, object]:
        raise AssertionError("Expected a structured review request")


@pytest.mark.parametrize(
    "response",
    [
        {},
        {"avc": True},
        {"avc": "1"},
        {"avc": 1.01},
        {"avc": 1, "hidden": 1},
    ],
)
def test_printed_amounts_require_exact_numeric_values_and_keys(response):
    client = OfflineEditor(response)
    with pytest.raises(ValueError, match="printed amounts"):
        review._verify_printed_amounts(client, "AVC £1", {"avc": Decimal(1)})
    assert len(client.requests) == 1
    assert client.requests[0].output_budget == 64


def test_decimal_prices_can_be_verified_in_a_different_order():
    client = OfflineEditor({"avc": 2.4, "price": 3})
    review._verify_printed_amounts(
        client, "Price £3, AVC £2.4", {"price": Decimal(3), "avc": Decimal("2.40")}
    )
    assert client.requests[0].schema["required"] == ["price", "avc"]


def test_compact_generation_stops_after_three_invalid_choices(paper, syllabus):
    client = OfflineEditor({"focus": "unrelated"})
    question = paper.questions[0]
    topic = syllabus.get_topic(question.topic_id)
    frame = review._compact_stem(question)
    assert frame is not None
    with pytest.raises(ValueError, match="question-1"):
        review._author_question(client, paper, question, topic, "")
    assert [r.attempt for r in client.requests] == [1, 2, 3]
    assert {r.generation_seed for r in client.requests} == {paper.seed}
    assert frame.feedback in client.requests[-1].prompt


def test_unapproved_source_change_is_not_applied_after_retries(paper, syllabus):
    client = OfflineEditor({"source_text": "Unverified source changes."})
    client.compact_local_ollama = False
    original = paper.questions[0]
    before = original.model_dump(mode="json")
    with pytest.raises(
        ValueError,
        match=r"failed after 3 authoring attempts: .*verified assessment data",
    ):
        review._author_question(
            client, paper, original, syllabus.get_topic(original.topic_id), ""
        )
    assert len(client.requests) == 3
    assert original.model_dump(mode="json") == before


@pytest.mark.parametrize(
    ("item_id", "reason"),
    [
        ("1@questions.0.parts.1", "cannot rewrite"),
        ("1@questions.99", "could not locate"),
        ("missing", "could not locate"),
    ],
)
def test_selective_repair_rejects_fixed_or_unknown_items(syllabus, item_id, reason):
    config = load_builtin_paper_config("paper_1")
    full = build_paper_blueprint(config, syllabus, seed=6)
    client = OfflineEditor({})
    with pytest.raises(ValueError, match=reason):
        review.repair_edexcel_question(
            full, full, syllabus, config, client, None, item_id, ()
        )
    assert not client.requests


def test_unknown_topic_stops_before_authoring(paper, syllabus):
    question = paper.questions[0].model_copy(update={"topic_id": "missing"})
    invalid = paper.model_copy(update={"questions": [question]})
    client = OfflineEditor({})
    with pytest.raises(ValueError, match="unknown topic 'missing'"):
        review.generate_questions_with_ollama(client, invalid, syllabus)
    assert not client.requests


@pytest.mark.parametrize(
    ("section", "generated"),
    [
        ("A", " "),
        ("A", "the evidence may include evidence from households"),
        ("A", "a | b | c"),
        ("A", "--- drafting note ---"),
        ("A", "household income " * 20),
        ("B", "Too short for the full extract."),
        ("C", "This source concerns employment."),
    ],
)
def test_malformed_generated_sources_revert_to_printed_material(
    paper, section, generated
):
    question = paper.questions[0].model_copy(
        update={"section": section, "stimulus_kind": ""}
    )
    assert review._merge_source_text(generated, "Printed.", question) == "Printed."


def test_generated_context_strips_editor_leadin_and_normalises_spaces(paper):
    text = " This source concerns   households   and firms. "
    assert (
        review._merge_source_text(text, "Printed.", paper.questions[0])
        == "Households and firms."
    )


@pytest.mark.parametrize(
    ("marks", "reference", "command"),
    [
        (5, "Table 2", "explain a change in prices"),
        (8, "Figure 1", "examine two causes of inflation"),
        (10, "Extract B", "assess whether intervention is necessary"),
        (12, "Extract C", "discuss the extent of government failure"),
        (15, "Extract D", "discuss the causes of unemployment"),
    ],
)
def test_generated_prompt_must_use_the_assigned_reference(
    paper, marks, reference, command
):
    original = paper.questions[0].model_copy(
        update={"section": "B", "marks": marks, "source_reference": reference}
    )
    expected = f"With reference to {reference}, {command}."
    assert (
        review._merge_question_text(original, expected + f" [{marks} marks]")
        == expected
    )
    assert review._merge_question_text(original, command) == original.prompt


def test_editor_cannot_replace_section_a_stimulus_or_multipart_stem(syllabus):
    original = build_paper_blueprint(
        load_builtin_paper_config("paper_1"), syllabus, seed=6
    ).questions[0]
    assert original.parts and original.stimulus_kind
    assert (
        review._merge_source_text("Replace data", original.source_text, original)
        == original.source_text
    )
    assert review._merge_question_text(original, "Replace question") == original.prompt


_PRINTED_CASES = [
    (1, 5, "ped_data_table", "printed coefficients"),
    (1, 2, "shutdown_cost_table", "printed amounts"),
    (1, 3, "imperfect_information_context", "printed quality problem"),
    (2, 2, "labour_inactivity_context", "printed labour-force change"),
    (2, 3, "financial_market_context", "printed bank example"),
]


def _printed_question(syllabus, number, seed, kind):
    config = load_builtin_paper_config(f"paper_{number}")
    full = build_paper_blueprint(config, syllabus, seed=seed)
    return next(q for q in full.questions if q.stimulus_kind == kind)


@pytest.mark.parametrize(("number", "seed", "kind", "reason"), _PRINTED_CASES)
def test_missing_source_application_stops_before_semantic_review(
    syllabus, number, seed, kind, reason
):
    question = _printed_question(syllabus, number, seed, kind)
    written = next(part for part in question.parts if not part.options)
    written.mark_scheme = ["AO2: A generic example without printed facts."]
    client = OfflineEditor({})
    with pytest.raises(ValueError, match=reason):
        review._review_printed_source_parts(client, question)
    assert not client.requests


@pytest.mark.parametrize(
    ("number", "seed", "kind"),
    [(n, s, k) for n, s, k, _ in _PRINTED_CASES],
)
def test_ambiguous_credit_blocks_the_choice_review(syllabus, number, seed, kind):
    question = _printed_question(syllabus, number, seed, kind)
    client = OfflineEditor(
        {"best_option": "multiple", "wording_issue": "Ambiguous credit"}
    )
    with pytest.raises(
        ValueError, match=r"failed printed source and credit review.*Ambiguous credit"
    ):
        review._review_printed_source_parts(client, question)
    assert len(client.requests) == 1
    written = next(part for part in question.parts if not part.options)
    assert written.prompt in client.requests[0].prompt


@pytest.mark.parametrize("kind", ["shutdown_cost_table", "labour_inactivity_context"])
def test_wrong_choice_key_is_rejected_even_when_written_credit_is_approved(
    syllabus, kind
):
    question = _printed_question(
        syllabus, 1 if kind == "shutdown_cost_table" else 2, 2, kind
    )
    choice = next(part for part in question.parts if part.options)
    choice.correct_option = next(
        label for label in "ABCD" if label != choice.correct_option
    )
    client = OfflineEditor(economic_answer)
    with pytest.raises(ValueError, match="option"):
        review._review_printed_source_parts(client, question)
    assert len(client.requests) == 2


@pytest.mark.parametrize(
    "encoded",
    [
        '{"source_id":"prices","amount":true}',
        '{"source_id":"prices","amount":2,"amount":1}',
        '{"source_id":"prices","amount":Infinity}',
    ],
)
def test_solver_source_preserves_exact_numeric_evidence(encoded):
    item = {"stimulus": {"source_id": "prices", "amount": 1}}
    with pytest.raises(ValueError, match="public source"):
        review._validate_solver_projection(
            item, [EvidenceRecord(id="prices", text=encoded)]
        )


def test_private_fields_in_tuple_are_rejected_before_json_conversion():
    with pytest.raises(ValueError, match="private assessment fields"):
        review._validate_solver_projection(
            {"stimulus": {"rows": ({"mark_scheme": "private"},)}}, []
        )
