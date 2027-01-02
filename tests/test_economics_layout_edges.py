"""Edexcel Economics pagination, question selection and older source layouts."""

from decimal import Decimal
from io import BytesIO
from pathlib import Path
from random import Random

import pytest
from pastpapergen import generator as generate
from pastpapergen import render_pdf as render
from pastpapergen.models import QuestionBlueprint, QuestionPart, SyllabusTopic
from pastpapergen.paper_configs import load_builtin_paper_config
from pastpapergen.syllabus import load_syllabus
from reportlab.pdfgen.canvas import Canvas

from Backend.Core import pdf
from Backend.Core.subjects.economics_contracts import EconomicsSource


@pytest.fixture(scope="module")
def syllabus():
    return load_syllabus(
        Path("Resources/economics/edexcel-a/generator/data/syllabus_seed.json")
    )


@pytest.fixture(scope="module")
def paper(syllabus):
    return generate.build_paper_blueprint(
        load_builtin_paper_config("paper_1"), syllabus, seed=7
    )


def question(**overrides):
    fields = dict(
        section="B",
        number="6",
        marks=5,
        command_word="explain",
        topic_id="1.2.2",
        prompt="Explain the effect on prices.",
    )
    return QuestionBlueprint(**{**fields, **overrides})


def test_extract_keeps_its_typeface_across_page_breaks(syllabus, paper):
    q = question(source_text="income growth affects wages. " * 205)
    c = Canvas(BytesIO())
    render._draw_source_content_page(
        c, paper, syllabus, "B", [q], [q], include_title=False
    )
    with pdf.open(stream=c.getpdfdata()) as doc:
        assert len(doc) == 2
        fonts = set()
        for page in doc:
            spans = [
                span
                for block in page.get_text("dict")["blocks"]
                for line in block.get("lines", [])
                for span in line["spans"]
                if "growth" in span["text"]
            ]
            assert spans
            fonts.update((span["font"], span["size"]) for span in spans)
        assert len(fonts) == 1
        assert next(iter(fonts))[1] == 9


def test_selection_replays_random_seed_and_rejects_incomplete_choice(
    monkeypatch, syllabus, paper
):
    config = load_builtin_paper_config("paper_1")
    monkeypatch.setattr(generate.secrets, "randbits", lambda bits: 7)
    assert generate.build_paper_blueprint(config, syllabus) == paper
    with pytest.raises(ValueError, match="No syllabus topics"):
        generate.build_paper_blueprint(
            config, syllabus.model_copy(update={"topics": []})
        )
    with pytest.raises(ValueError, match="choice bundle"):
        generate._apply_candidate_plan(
            config, paper.model_copy(deep=True).questions[:-1]
        )


def test_empty_and_incompatible_section_pools():
    rng = Random(7)
    config = load_builtin_paper_config("paper_1")
    assert (
        generate._theme_plan(config.model_copy(update={"allowed_themes": set()}), rng)
        == {}
    )
    assert generate._theme_plan(config.model_copy(update={"id": "legacy"}), rng) == {}
    assert generate._choose_topic(rng, [], set()) is None
    section = config.sections[0].model_copy(
        update={"stimulus_slots": [], "stimulus_kinds": []}
    )
    assert all(kind == "" for _, _, kind in generate._section_templates(section, rng))
    section.stimulus_kinds = ["data_table", "bar_chart"]
    assert generate._section_template(section, [], 1) == ([], [], "bar_chart")
    topics = [
        SyllabusTopic(theme=1, id="1.1", title="Economic problems"),
        SyllabusTopic(theme=1, id="1.2.2", title="Demand"),
    ]
    assert (
        generate._topics_suitable_for_template(topics, ["draw"], "pes_data_table")
        == topics[1:]
    )
    assert (
        generate._topics_suitable_for_template(topics, ["explain"], "pes_data_table")
        == topics
    )
    assert (
        generate._compatible_stimulus_kind(
            ["ped_data_table"],
            ["explain"],
            topics,
            set(),
            "bar_chart",
            rng,
            {"bar_chart"},
        )
        == "ped_data_table"
    )
    assert (
        generate._compatible_stimulus_kind(
            ["context_extract"],
            ["explain"],
            topics,
            {"1.1", "1.2.2"},
            "context_extract",
            rng,
        )
        == "context_extract"
    )


@pytest.mark.parametrize(
    "command,marks,phrase",
    [
        ("mcq", 1, "Which one of the following"),
        ("examine", 8, "Examine two"),
        ("discuss", 12, "Discuss whether"),
        ("discuss", 15, "Discuss the likely effects"),
        ("assess", 10, "Assess whether"),
    ],
)
def test_unpartitioned_group_uses_appropriate_command(command, marks, phrase):
    assert generate._group_prompt(command, marks, "Market failure", []).startswith(
        phrase
    )
    part = QuestionPart(label="a", marks=marks, command_word=command, prompt="Part A")
    assert "data relates to market failure" in generate._group_prompt(
        command, marks, "Market failure", [part]
    )


@pytest.mark.parametrize(
    "kind,label",
    [
        ("development_data_table", "two countries"),
        ("gdp_growth_bar_chart", "real GDP"),
        ("market_diagram", "demand and supply"),
        ("tax_incidence_diagram", "intervention"),
        ("perfect_competition_diagram", "perfect competition"),
        ("monopoly_diagram", "monopoly power"),
        ("monopsony_diagram", "monopsonist"),
        ("labour_market_diagram", "supply of labour"),
        ("unemployment_rate_bar_chart", "unemployment rates"),
        ("", "tax policy"),
    ],
)
def test_stems_identify_the_printed_graph(kind, label):
    assert label in generate._section_a_stem("Tax policy", kind)


@pytest.mark.parametrize(
    "marks,reference,phrase",
    [
        (5, "", "Explain one"),
        (8, "Extract A", "With reference to Extract A, examine two"),
        (10, "source material", "With reference to the source material, assess"),
        (12, "", "Discuss whether"),
        (15, "", "Discuss the likely effects"),
        (25, "", "Evaluate the view"),
    ],
)
def test_generic_source_prompts_do_not_invent_references(marks, reference, phrase):
    assert generate._source_question_prompt(
        "discuss", marks, "unfamiliar markets", reference
    ).startswith(phrase)


@pytest.mark.parametrize(
    "topic,phrase",
    [
        ("Market structures", "mergers"),
        ("Labour market", "National Minimum Wage"),
        ("Market failure", "government intervention"),
    ],
)
def test_extended_tasks_use_specific_policy(topic, phrase):
    assert phrase in generate._section_b_15_marker_prompt(topic)


def test_source_and_credit_without_specific_topic_contract():
    assert "external costs" in generate._section_a_context("Market failure", "tax", "")
    for kind, term in [("data_table", "over time"), ("context_extract", "consumers")]:
        source = generate._source_text(
            "1.1", "Price", ["commodity markets"], "D", 0, kind
        )
        assert "commodity markets" in source and term in source
    assert generate._part_mark_breakdown(1, "mcq") == "1 mark"
    assert "1 mark" in generate._mark_scheme("mcq", 1, "Price")[0]
    for cmd, category in [
        ("examine", "Examination"),
        ("evaluate", "Evaluation"),
        ("analyse", "Evaluation"),
    ]:
        assert any(
            f"AO4 ({category})" in point
            for point in generate._mark_scheme(cmd, 15, "Price")
        )


def test_extract_header_moves_with_first_line_after_long_source(syllabus, paper):
    c = Canvas(BytesIO())
    sources = [question(source_text="income growth affects wages. " * 174), question()]
    assert len(render._wrap(sources[0].source_text, 88)) == 58
    render._draw_source_content_page(
        c, paper, syllabus, "B", sources, sources, include_title=False
    )
    with pdf.open(stream=c.getpdfdata()) as doc:
        assert len(doc) == 2
        assert "Extract B" not in doc[0].get_text()
        assert "Extract B" in doc[1].get_text()
        assert "economic context in Question 6" in doc[1].get_text()


def test_chart_labels_preserve_periods_on_narrow_ticks():
    c = Canvas(BytesIO())
    periods = [f"September {year}" for year in range(2010, 2023)]
    values = list(map(Decimal, range(len(periods))))
    source = EconomicsSource(
        source_id="chart",
        values=values,
        labels=periods,
        kind="bar_chart",
        unit="%",
        y_label="Rate",
    )
    assert render._draw_instance_chart(c, 75, 650, source) < 650
    with pdf.open(stream=c.getpdfdata()) as doc:
        text = doc[0].get_text()
        assert text.count("September") == len(periods)
        assert all(label.split()[1] in text for label in periods)


@pytest.mark.parametrize(
    "title,theme,kind",
    [
        ("Labour market", 3, "labour_market_diagram"),
        ("Economic growth", 2, "ad_as_diagram"),
    ],
)
def test_diagram_credits_print_in_mark_scheme_row(title, theme, kind):
    topic = SyllabusTopic(id="sample", title=title, theme=theme)
    lines = render._paper_one_five_mark_diagram_lines(question(), topic)
    assert f"__ECONOMIC_DIAGRAM__:{kind}" in lines
    assert "supplied context" in lines[-1]
    c = Canvas(BytesIO(), pagesize=render.MS_PAGE_SIZE)
    render._draw_ms_row(c, 740, "6", lines, "(5)")
    with pdf.open(stream=c.getpdfdata()) as doc:
        assert "Application" in doc[0].get_text()
        assert "__ECONOMIC_DIAGRAM__" not in doc[0].get_text()
        assert doc[0].get_image_info()


def test_legacy_mark_scheme_retains_credit_without_source_or_title():
    topic = SyllabusTopic(id="sample", title="Retail exports", theme=1)
    q = question()
    part = QuestionPart(label="a", marks=4, command_word="explain", prompt=q.prompt)
    lines = render._paper_one_section_a_mark_scheme_lines(q, part, topic)
    assert any("supplied context" in line for line in lines)
    assert any("retail exports" in line for line in lines)
    assert "Evaluation 6" in render._paper_one_fifteen_mark_scheme_lines(q, topic)[0]
    assert "the case-study context" in " ".join(
        render._twenty_five_mark_scheme_lines(q, topic)
    )


def test_unfamiliar_level_scales_preserve_all_indicative_points():
    q = question(
        marks=15,
        scheme_mode="levels",
        mark_scheme=[
            " ",
            "Levels-based credit: unique scale",
            "Indicative content: market size",
        ],
    )
    rows = render._source_marking_rows("6", q)
    assert rows
    lines = [line for row in rows for line in row["answer_lines"]]
    assert not any(line == "● " for line in lines)
    assert any("market size" in line for line in lines)
    assert any("unique scale" in line for line in lines)


def test_legacy_section_b_without_subquestions():
    c = Canvas(BytesIO())
    y = render._draw_section_b_prompt_page(c, [question()], 700)
    render._draw_section_b_extract_block(c, [], [], y)
    render._draw_context_box(c, 80, 200)
    with pdf.open(stream=c.getpdfdata()) as doc:
        text = doc[0].get_text()
        assert "Explain the effect on prices" in text
        assert "Economic context" in text
        assert "short item of economic context" in text


def test_oversized_level_grid_preserves_every_criterion():
    scheme = ["Levels-based credit: best fit", "Knowledge (AO1): 0 no credit"]
    scheme.extend(
        f"KAA {i}: compare the costs of policy number {i} with those of the other options"
        for i in range(1, 33)
    )
    scheme.extend(
        [
            "Evaluation (AO4): 0 no credit",
            "Evaluation 1: weighs benefits",
            "Indicative content: market size",
        ]
    )
    q = question(marks=25, scheme_mode="levels", mark_scheme=scheme)
    rows = render._source_marking_rows("6", q)
    assert len(rows) > 1
    assert all("grid" not in row for row in rows)
    lines = [line.removeprefix("● ") for row in rows for line in row["answer_lines"]]
    assert all(point in lines for point in scheme)


def test_noncompact_draw_then_choice_uses_the_following_page(paper):
    parts = [
        QuestionPart(
            label="a",
            marks=4,
            command_word="draw",
            prompt="Draw a diagram showing the labour market.",
        ),
        QuestionPart(
            label="b",
            marks=1,
            command_word="mcq",
            prompt="Which policy? A Tax; B Subsidy; C Grant; D Tariff.",
        ),
    ]
    q = question(section="A", number="1", parts=parts, source_text="Wages rose.")
    c = Canvas(BytesIO())
    page, _ = render._draw_section_a_question(c, paper, q, 2, 76, 730)
    assert page == 4
    with pdf.open(stream=c.getpdfdata()) as doc:
        assert "labour market" in doc[0].get_text()
        assert "Which policy?" not in doc[0].get_text()
        assert "Which policy?" in doc[1].get_text()
        assert "Tariff" in doc[1].get_text()


def test_source_free_cost_graph_keeps_inline_explanation():
    c = Canvas(BytesIO())
    q = question(
        section="A",
        number="1",
        source_text="Marginal costs rise.",
        stimulus_kind="cost_revenue_graph",
    )
    render._draw_section_a_stimulus(c, q, 76, 730)
    with pdf.open(stream=c.getpdfdata()) as doc:
        assert "Marginal costs rise" in doc[0].get_text()
        assert doc[0].get_image_info()


def test_legacy_diagram_description_matches_relationship():
    data = render.candidate_stimulus_data(
        question(stimulus_kind="poverty_trap_diagram")
    )
    assert "low savings" in " ".join(data["diagram"]["relationships"])


def test_mark_scheme_padding_and_page_breaks(tmp_path, monkeypatch, paper, syllabus):
    def rows(*args):
        for i in range(12):
            yield {
                "number": str(i + 1),
                "mark": "(5)",
                "answer_lines": [f"Credit for solution {i + 1}."] * 8,
                "blank_page_before": "header" if i == 2 else "",
            }

    monkeypatch.setattr(render, "_mark_scheme_rows", rows)
    blueprint = paper.model_copy(update={"questions": [question()]})
    target = tmp_path / "mark_scheme.pdf"
    render.render_mark_scheme(blueprint, syllabus, target)
    with pdf.open(target) as doc:
        assert len(doc) == render.MARK_SCHEME_MIN_PAGES[blueprint.paper_id]
        pages = [page.get_text() for page in doc]
        assert any(
            text.split() == ["Question", "Number", "Answer", "Mark"] for text in pages
        )
        for i in range(1, 13):
            assert sum(f"Credit for solution {i}." in page for page in pages) == 1


def test_legacy_paper_flows_short_answers_across_sections(paper):
    questions = [
        question(number=str(i + 1), section="D" if i < 6 else "E", marks=5)
        for i in range(7)
    ]
    blueprint = paper.model_copy(update={"paper_id": "legacy", "questions": questions})
    c = Canvas(BytesIO())
    render._draw_question_pages(c, blueprint)
    with pdf.open(stream=c.getpdfdata()) as doc:
        assert len(doc) >= 3
        assert "SECTION D" in doc[0].get_text()
        assert "SECTION E" in doc[-1].get_text()
        assert sum(page.get_text().count("Explain the effect") for page in doc) == len(
            questions
        )


def test_calculations_skip_text_only_sources():
    demand = SyllabusTopic(id="1.2.2", title="Demand", theme=1)
    assert (
        generate._compatible_stimulus_kind(
            ["ped_data_table"],
            ["calculate"],
            [demand],
            set(),
            "context_extract",
            Random(7),
        )
        == "ped_data_table"
    )


def test_short_paper_three_stems_leave_separate_answer_space():
    questions = [
        question(number=f"1({letter})", prompt=prompt)
        for letter, prompt in zip(
            "ab", ["Calculate cost.", "Explain output."], strict=True
        )
    ]
    c = Canvas(BytesIO())
    render._draw_paper_3_question_summary(c, questions, 700)
    with pdf.open(stream=c.getpdfdata()) as doc:
        first = doc[0].search_for("Calculate cost")[0]
        second = doc[0].search_for("Explain output")[0]
        assert second.y0 - first.y0 >= 42


def test_section_b_always_begins_on_target_page_even_without_section_a(paper):
    questions = [q for q in paper.questions if q.section == "B"]
    c = Canvas(BytesIO())
    render._draw_question_pages(c, paper.model_copy(update={"questions": questions}))
    with pdf.open(stream=c.getpdfdata()) as doc:
        first = next(i for i, page in enumerate(doc) if "SECTION B" in page.get_text())
        assert first == 8


def test_old_choice_fallback_is_not_a_valid_assessment():
    from pastpapergen.validation import _validate_choice

    part = QuestionPart(
        label="a", marks=1, command_word="mcq", prompt="Choose one option"
    )
    with pytest.raises(ValueError, match="choices"):
        render._mcq_choices(part)
    with pytest.raises(ValueError, match="printed order"):
        _validate_choice(question(parts=[part]), part)


def test_unrecognised_graph_is_visible_in_legacy_output():
    c = Canvas(BytesIO())
    bottom = render._draw_economics_graph(c, 85, 460, "unknown_figure")
    assert bottom < 460
    with pdf.open(stream=c.getpdfdata()) as doc:
        assert "[unknown figure]" in doc[0].get_text()


def test_legacy_single_written_part_keeps_continuation_and_total(paper):
    part = QuestionPart(
        label="a", marks=5, command_word="explain", prompt="Explain price effects."
    )
    q = question(section="A", number="1", parts=[part])
    c = Canvas(BytesIO())
    render._draw_section_a_question(c, paper, q, 2, 76, 730)
    with pdf.open(stream=c.getpdfdata()) as doc:
        assert "Explain price effects" in doc[0].get_text()
        assert "Total for Question 1" in doc[1].get_text()


@pytest.mark.parametrize(
    "token",
    ["W" * 85, "https://example.test/" + "i" * 275 + "X" * 211],
    ids=["wide-capitals", "long-url"],
)
def test_extract_width_preserves_entire_long_tokens_and_line_number_gutter(
    syllabus, paper, token
):
    c = Canvas(BytesIO())
    q = question(source_text=" ".join([token] * 5))
    render._draw_source_content_page(
        c, paper, syllabus, "B", [q], [q], include_title=False
    )
    with pdf.open(stream=c.getpdfdata()) as doc:
        spans = [
            span
            for page in doc
            for block in page.get_text("dict")["blocks"]
            for line in block.get("lines", [])
            for span in line["spans"]
            if span["size"] == 9 and "Extract" not in span["text"]
        ]
        assert "".join(span["text"] for span in spans) == token * 5
        assert all(len(span["text"]) <= 88 for span in spans)
        assert all(span["bbox"][2] <= render.A4[0] - 112 for span in spans)


@pytest.mark.parametrize("first_marks", [1, 2, 4])
def test_legacy_written_parts_never_acquire_choice_options(paper, first_marks):
    parts = [
        QuestionPart(
            label="a",
            marks=first_marks,
            command_word="explain",
            prompt="Explain price effects.",
        ),
        QuestionPart(
            label="b",
            marks=5 - first_marks,
            command_word="explain",
            prompt="Explain supply effects.",
        ),
    ]
    c = Canvas(BytesIO())
    render._draw_section_a_question(
        c, paper, question(section="A", number="1", parts=parts), 2, 76, 730
    )
    with pdf.open(stream=c.getpdfdata()) as doc:
        text = " ".join(page.get_text() for page in doc)
        assert "Statement one" not in text
        assert (
            text.count("Explain price effects.")
            == text.count("Explain supply effects.")
            == 1
        )
        assert f"({5 - first_marks})" in doc[1].get_text()
        assert "Total for Question 1" in doc[1].get_text()
