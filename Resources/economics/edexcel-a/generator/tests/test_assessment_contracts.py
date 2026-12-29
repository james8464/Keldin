import ast
import re
from decimal import Decimal
from io import BytesIO
from pathlib import Path

import pymupdf
import pytest
from pastpapergen.generator import build_paper_blueprint
from pastpapergen.ollama_client import _question_solver_item, _review_specification
from pastpapergen.paper_configs import load_builtin_paper_config
from pastpapergen.render_pdf import (
    _draw_paper_3_source_page,
    _draw_stimulus,
    _mark_scheme_rows,
    candidate_stimulus_data,
)
from pastpapergen.syllabus import load_syllabus
from reportlab.pdfgen.canvas import Canvas

from Backend.Core.independent_solver import (
    IndependentSolver,
    require_solution_matches_scheme,
)
from tests.generator_fixtures import (
    OfflineClient,
    json_array,
    json_object,
)
from tests.support.edexcel import forced_part


def paper(number, seed):
    return build_paper_blueprint(
        load_builtin_paper_config(f"paper_{number}"),
        load_syllabus(Path(__file__).parents[1] / "data/syllabus_seed.json"),
        seed,
    )


def test_contestability_credit_is_specific_and_has_one_consistent_budget():
    q = paper(1, 26083049).questions[0]
    part = q.parts[0]
    assert q.stimulus_kind == "contestability_barrier_table"
    assert part.assessment_objectives == {"AO1": 2, "AO2": 1, "AO3": 1}
    text = " ".join(part.mark_scheme + part.indicative_content).lower()
    assert "sunk" in text and "entry" in text
    assert "tesco" not in text and "defines market structures" not in text
    assert q.parts[1].marks == 1
    assert q.parts[1].prompt == (
        "Based on the table, which change directly reduces the barrier currently "
        "classified as High?"
    )
    assert any(cell.text == "High" for row in q.source_instance.rows for cell in row)
    keyed = next(
        option.text
        for option in q.parts[1].options
        if option.label == q.parts[1].correct_option
    )
    assert keyed == "Lower sunk costs"
    assert q.mark_scheme == []  # parent summaries cannot create duplicate credit


@pytest.mark.parametrize("seed", [26080118, 26091719])
def test_elasticity_table_explanation_has_one_explicit_income_task_and_all_valid_rows(
    seed,
):
    q = paper(1, seed).questions[1]
    part = q.parts[0]

    assert q.stimulus_kind == "elasticity_data_table"
    assert not q.source_instance.printed_givens()
    assert not candidate_stimulus_data(q)["givens"]
    assert part.prompt == (
        "Using the YED figures in the table, explain why an increase in consumer "
        "income is likely to raise demand for one of the goods shown."
    )
    scheme = " ".join(part.mark_scheme)
    assert "Bus travel (0.2), Cinema (1.8) or Fuel (0.1)" in scheme
    assert "positive YED identifies a normal good" in scheme
    assert "demand curve shifts right" in scheme
    assert "equilibrium price" not in scheme
    assert scheme.count("(1).") >= 2


@pytest.mark.parametrize(
    "number, seed, kind, expected, absent",
    [
        (
            1,
            26080118,
            "elasticity_data_table",
            "income elasticity of demand",
            "demand curves",
        ),
        (1, 7, "payoff_matrix", "Firm A chooses a row", "satisficing"),
        (2, 1, "production_possibility_frontier", "Good X and Good Y", "market report"),
        (2, 3, "household_savings_line_chart", "quarter", "uncertainty"),
        (2, 26080119, "current_account_line_chart", "GDP", "competitiveness"),
    ],
)
def test_section_a_caption_matches_the_source_without_supplying_an_explanation(
    number, seed, kind, expected, absent
):
    blueprint = paper(number, seed)
    q = next(item for item in blueprint.questions if item.stimulus_kind == kind)
    caption = q.source_text
    assert expected in caption
    assert absent not in caption.lower()
    assert (
        caption
        == q.source_instance.context
        == candidate_stimulus_data(q)["source_text"]
    )
    if kind == "current_account_line_chart":
        assert "import" not in caption.lower()
        assert "export" not in caption.lower()
        assert "imports" in " ".join(q.parts[-1].mark_scheme)


def test_inactivity_prompt_and_credit_assess_the_same_economic_effect():
    question = paper(2, 26080119).questions[2]
    part = question.parts[0]
    assert question.stimulus_kind == "labour_inactivity_context"
    assert "inactivity" in part.prompt
    assert "productive potential" in part.prompt
    assert "productive potential" in " ".join(part.mark_scheme)
    knowledge, definition, application, analysis = part.mark_scheme
    assert (
        knowledge.startswith("AO1 (1 mark):")
        and "outside the labour force" in knowledge
    )
    assert (
        definition.startswith("AO1 (1 mark):")
        and "maximum sustainable output" in definition
    )
    assert (
        question.source_text in application
        and "smaller proportion available" in application
    )
    assert (
        "headcount change" in application
        and "population and productivity unchanged" in analysis
    )


def test_expansion_credit_uses_the_output_index_in_the_cost_mechanism():
    question = paper(1, 26080118).questions[4]
    part = question.parts[0]
    concept, meaning, application, analysis, alternatives = part.mark_scheme
    assert "organic growth" in part.prompt and "motivate" in part.prompt
    assert "own factory" in question.prompt and "own factory" in question.source_text
    assert concept.startswith("AO1 (1 mark):") and "without a merger" in concept
    assert "internal economies" in meaning and "organic expansion" in alternatives
    assert meaning.startswith("AO1 (1 mark):") and "long-run average cost" in meaning
    assert application.startswith("AO2 (1 mark):")
    assert all(value in application for value in ("74.2", "88.0", "13.8 index points"))
    assert "quotation alone earns no credit" in application
    assert analysis.startswith("AO3 (1 mark):") and "output per worker" in analysis
    assert "average fixed cost" in analysis
    assert "Neither price competitiveness nor evaluation" in alternatives


def test_business_expansion_short_credit_marks_one_complete_route():
    q = next(item for item in paper(1, 26091719).questions if item.number == "6(a)")

    assert q.prompt == (
        "With reference to Extract A, explain one way in which business expansion "
        "may affect a firm's average costs and, consequently, its consumers."
    )
    assert q.mark_scheme == [
        "AO1 (1 mark): Economies of scale arise when expansion lowers long-run average cost.",
        "AO1 (1 mark): The long run permits all factors of production to vary; short-run spare-capacity use alone is not an economy of scale.",
        "AO2 (1 mark): From Extract A: An expanding manufacturer negotiates bulk-input discounts.",
        "AO2 (1 mark): From Extract A: Specialist production lines can reduce unit labour costs.",
        "AO3 (1 mark): These cost savings lower long-run average cost and, if passed on, can lower prices for consumers.",
        "Alternatively, accept one coherent source-linked diseconomy route to higher average costs and higher consumer prices within the same five-mark tariff.",
    ]


@pytest.mark.parametrize("seed", [26083122, 26083123, 26083124, 26083159])
def test_live_calculation_has_source_bound_independent_solution(seed):
    q = paper(2, seed).questions[0]
    part = next(p for p in q.parts if p.command_word == "calculate")
    solution = IndependentSolver().solve(_question_solver_item(q, part), [])
    require_solution_matches_scheme(solution, _question_solver_item(q, part))
    assert solution.verified_scope == "declared-numeric-outputs-only"
    assert solution.numeric_checks
    assert candidate_stimulus_data(q)["values"] == [
        float(x) for x in q.source_instance.values
    ]


def test_seeded_sources_are_instances_not_style_constants():
    a = paper(2, 26083122).questions[0]
    b = paper(2, 26083159).questions[0]
    assert a.stimulus_kind == b.stimulus_kind == "household_savings_line_chart"
    assert a.source_instance.values != b.source_instance.values
    assert a.source_instance == paper(2, 26083122).questions[0].source_instance


def test_current_account_mcq_explains_each_rejected_chart_reading():
    part = paper(2, 26091701).questions[0].parts[0]

    assert part.correct_option == "D"
    assert part.mark_scheme[0] == (
        "The only correct answer is D: The current account was in deficit in every year shown"
    )
    assert any(line.startswith("Reject A:") for line in part.mark_scheme)
    assert any(line.startswith("Reject B:") for line in part.mark_scheme)
    assert any(line.startswith("Reject C:") for line in part.mark_scheme)


def test_line_source_numbers_and_time_labels_are_printed():
    q = paper(2, 26083122).questions[0]
    source = q.source_instance.model_copy(
        update={
            "values": [Decimal("-4.3"), Decimal("0"), Decimal("2.1")],
            "labels": ["Year 1", "Year 2", "Year 3"],
        }
    )
    data = BytesIO()
    canvas = Canvas(data)
    _draw_stimulus(canvas, q.stimulus_kind, 104, 700, source_instance=source)
    canvas.save()
    with pymupdf.open(stream=data.getvalue(), filetype="pdf") as document:
        text = " ".join(document[0].get_text().split())
    for label in ["-4.3", "0", "2.1", "Year 1", "Year 2", "Year 3"]:
        assert label in text


def test_review_does_not_claim_hidden_context_is_printed():
    q = paper(2, 26083122).questions[0]
    specification = _review_specification(
        load_syllabus(Path(__file__).parents[1] / "data/syllabus_seed.json").get_topic(
            q.topic_id
        ),
        q,
    )
    assert isinstance(specification["rendered_stimulus"], dict)
    assert (
        specification["rendered_stimulus"]["source_text"] == q.source_instance.context
    )
    assert (
        "complete stimulus/source text is rendered"
        not in specification["rendered_stimulus"]["placement"]
    )


def test_candidate_context_renderer_never_silently_elides_source_ending():
    from pastpapergen.render_pdf import _draw_context_box, _draw_inline_context

    text = (
        " ".join(["A producer has spare capacity and delayed contracts."] * 8)
        + " The tax is wholly absorbed by overseas suppliers."
    )
    for draw in (_draw_context_box, _draw_inline_context):
        output = BytesIO()
        canvas = Canvas(output)
        if draw is _draw_context_box:
            draw(canvas, 82, 760, text)
        else:
            _draw_inline_context(canvas, text, 80, 760)
        canvas.save()
        with pymupdf.open(stream=output.getvalue(), filetype="pdf") as document:
            printed = " ".join(document[0].get_text().split())
        assert "The tax is wholly absorbed by overseas suppliers." in printed


def test_section_heading_and_instructions_clear_the_answer_frame():
    from pastpapergen.render_pdf import (
        ANSWER_FRAME_H,
        ANSWER_FRAME_Y,
        _draw_section_intro,
        _prepare_answer_page,
    )

    output = BytesIO()
    canvas = Canvas(output)
    blueprint = paper(2, 26083031)
    y = _prepare_answer_page(canvas, blueprint, 2)
    _draw_section_intro(canvas, blueprint, "A", y)
    canvas.save()
    with pymupdf.open(stream=output.getvalue(), filetype="pdf") as document:
        page = document[0]
        frame_top = page.rect.height - ANSWER_FRAME_Y - ANSWER_FRAME_H
        assert page.search_for("SECTION A")[0].y0 >= frame_top + 26


@pytest.mark.parametrize("number", [1, 2, 3])
def test_all_seeded_styles_have_contract_credit_not_topic_note_filler(number):
    for seed in range(20):
        for q in paper(number, seed).questions:
            for part in q.parts or [q]:
                contract = part.assessment_contract
                assert sum(part.assessment_objectives.values()) == part.marks
                assert contract["credit"]
                assert contract["assessment_objectives"] == part.assessment_objectives
                text = " ".join(part.mark_scheme + part.indicative_content)
                for filler in [
                    "Correctly identifies or defines",
                    "Connects the analysis back to the syllabus framework",
                    "syllabus alignment",
                    "Tesco",
                ]:
                    assert filler not in text
                if part.marks in {10, 12, 15, 25}:
                    assert contract["scheme_mode"] == "levels"
                    assert (
                        contract["evaluation_marks"]
                        == part.assessment_objectives["AO4"]
                    )
                    assert "not additive" in text


@pytest.mark.parametrize("mutation", ["prompt", "visible_source", "unit", "marks"])
def test_numeric_contract_rejects_changed_candidate_request_or_source(mutation):
    q = paper(2, 26083122).questions[0]
    item = _question_solver_item(q, q.parts[1])
    if mutation == "prompt":
        item["prompt"] = "Calculate the mean saving rate."
    elif mutation == "visible_source":
        json_object(item["stimulus"])["values"][0] = 999
    elif mutation == "unit":
        json_object(item["authoring_context"])["economics_input_contract"]["source"][
            "unit"
        ] = "index"
    else:
        item["marks"] = 4
    with pytest.raises(ValueError):
        IndependentSolver().solve(item, [])


def test_extended_instance_never_credits_another_instances_numbers():
    q = paper(3, 1).questions[0]
    assert "17%" in q.source_text
    text = " ".join(q.mark_scheme)
    assert "15% price" not in text and "6% output" not in text
    assert "17%" in text
    knowledge = [point for point in q.mark_scheme if point.startswith("AO1")]
    assert len(knowledge) == 2
    assert "responsiveness" in knowledge[0]
    assert "less than" in knowledge[1] and "proportional" in knowledge[1]
    assert not any(point.startswith("AO1 (1 mark): Identify ") for point in knowledge)


def test_eight_mark_credit_is_two_point_routes_with_separate_evaluation():
    q = paper(3, 1).questions[1]
    assert q.marks == 8
    assert q.assessment_contract["scheme_mode"] == "points"
    text = " ".join(q.mark_scheme)
    assert "KAA band" not in text
    assert "AO4" in text and "two distinct" in text and "developed" in text
    for objective in ("AO1", "AO2", "AO3"):
        assert sum(f"{objective} (1 mark)" in line for line in q.mark_scheme) == 2
    assert "diagram" not in text.casefold()


@pytest.mark.parametrize("marks", [10, 12, 15, 25])
def test_actual_level_tariffs_have_distinct_usable_band_descriptors(marks):
    q = next(
        q for p in [paper(1, 1), paper(3, 1)] for q in p.questions if q.marks == marks
    )
    for name in ("kaa", "evaluation"):
        bands = q.assessment_contract[name + "_bands"]
        descriptors = q.assessment_contract[name + "_descriptors"]
        assert len(descriptors) == len(bands)
        assert len(set(descriptors)) == len(descriptors)
        assert all(len(descriptor.split()) >= 12 for descriptor in descriptors)
        assert all(descriptor in " ".join(q.mark_scheme) for descriptor in descriptors)


def test_fallback_credit_addresses_requested_cause_not_a_different_topic_chain():
    q = paper(1, 1).questions[5]
    assert "own-brand" in q.prompt
    text = " ".join(q.mark_scheme).casefold()
    assert "own-brand" in text
    assert "real income" in text or "substitute" in text
    assert "investment spending" not in text


def test_paper_three_regional_sources_identify_markets_and_do_not_copy_answer_conclusions():
    blueprint = paper(3, 1)
    for q in blueprint.questions:
        assert "regional economy" in q.source_title
    food, labour = blueprint.questions[5:7]
    assert "Household food purchases" in food.source_text
    assert "own-brand" in food.prompt
    assert "hospitality" in labour.source_text
    assert "professional registration" not in labour.source_text
    assert "healthcare" not in " ".join(labour.mark_scheme)
    assert "treatment capacity" not in " ".join(labour.mark_scheme)
    assert "later twelve-month period" in blueprint.questions[2].source_text
    assert "The policy and market debate" not in blueprint.questions[3].source_text
    assert (
        "average real GDP growth need not improve every household's welfare"
        not in blueprint.questions[3].source_text
    )


@pytest.mark.parametrize("seed", [1, 26083031, 26083032, 26083033])
def test_every_paper_three_source_path_requires_inference(seed):
    for q in paper(3, seed).questions:
        for shortcut in (
            "Economists linked",
            "shift short-run aggregate supply",
            "could increase long-run aggregate supply",
            "The scale of the effect depended",
            "The final welfare effect depended",
        ):
            assert shortcut not in q.source_text
        assert q.source_text.count("eligible households do not claim") <= 1


def test_hdi_difference_uses_higher_minus_lower_even_when_rows_are_reversed():
    from Backend.Core.subjects.economics_contracts import (
        calculation,
        calculation_working,
    )

    source = forced_part(
        "development_data_table", "calculate", 2
    ).source_instance.model_copy(deep=True)
    source.rows[1][1], source.rows[2][1] = source.rows[2][1], source.rows[1][1]
    assert next(iter(calculation(source, 2)["answer"].values())) == "0.139"
    assert calculation_working(source, 2).startswith(str(source.rows[2][1].number))


def test_five_mark_monetary_application_uses_two_actual_source_details():
    q = next(
        q
        for seed in range(60)
        for q in paper(2, seed).questions
        if q.marks == 5 and q.topic_id == "2.6" and not q.parts
    )
    assert q.marks == 5 and q.topic_id == "2.6"
    applications = [p for p in q.mark_scheme if p.startswith("AO2")]
    assert "5.25%" in applications[0]
    assert "mortgage" in applications[1].lower() and "mortgage" in q.source_text.lower()
    assert "borrowing or debt-servicing costs" not in applications[1]


def test_five_mark_trade_barrier_credit_does_not_reward_unrequested_exchange_rates():
    q = paper(2, 0).questions[5]
    assert "trade barriers" in q.prompt
    knowledge = " ".join(p for p in q.mark_scheme if p.startswith("AO1"))
    assert "appreciation" not in knowledge.casefold()
    assert "tariff" in knowledge.casefold() and "trade barrier" in knowledge.casefold()


def test_unreviewed_blueprint_does_not_claim_reviewed_provenance():
    for q in paper(2, 1).questions:
        assert q.provenance == "deterministic-contract"
        assert all(p.provenance == "deterministic-contract" for p in q.parts)


def test_export_retains_instance_credit_and_passes_shared_marking_checks():
    from Backend.Core.assessment_package import _extract_items
    from Backend.Core.mark_scheme_quality import validate_mark_scheme_item

    for n in (1, 2, 3):
        blueprint = paper(n, 26083049)
        items = _extract_items(
            blueprint.model_dump(mode="json"), subject="economics", paper_number=str(n)
        )
        assert items
        for item in items:
            assert item["assessment_contract"]["version"] == "edexcel-instance-v1"
            assert (
                item["assessment_contract"]["published_scheme"] == item["mark_scheme"]
            )
            validate_mark_scheme_item(item)


@pytest.mark.parametrize("number", [1, 2, 3])
def test_generated_scheme_pagination_checks_content_not_official_page_count(
    tmp_path, number
):
    import json

    from pastpapergen.render_pdf import render_mark_scheme

    from Backend.Core.assessment_package import _extract_items
    from Backend.Core.layout_conformance import conform_generated_documents

    blueprint = paper(number, 26083122)
    raw = blueprint.model_dump(mode="json")
    scheme = tmp_path / "scheme.pdf"
    assessment = tmp_path / "assessment.json"
    assessment.write_text(
        json.dumps(
            {
                "subject": "economics",
                "paper": str(number),
                "blueprint": raw,
                "items": _extract_items(
                    raw, subject="economics", paper_number=str(number)
                ),
            }
        ),
        encoding="utf-8",
    )
    render_mark_scheme(
        blueprint,
        load_syllabus(Path(__file__).parents[1] / "data/syllabus_seed.json"),
        scheme,
    )
    result = conform_generated_documents(
        "economics",
        str(number),
        {"mark_scheme": scheme, "assessment_package": assessment},
    )
    policy = result["mark_scheme"]
    assert policy["policy"] == "generated-edexcel-mark-scheme-content-v1"
    assert policy["reference_page_count"] == {1: 29, 2: 36, 3: 31}[number]
    assert policy["checked_parts"] == sum(
        len(q.parts) or 1 for q in blueprint.questions
    )
    assert policy["complete_printed_credit"] is True
    from pastpapergen.render_pdf import MS_CONTENT_BOTTOM, MS_CONTENT_TOP

    # Ownership labels are below the grid's top edge, not printer furniture.
    with pymupdf.open(scheme) as document:
        for page in list(document)[3:]:
            body = pymupdf.Rect(
                0, MS_CONTENT_TOP, page.rect.width, page.rect.height - MS_CONTENT_BOTTOM
            )
            for line in page.get_text().splitlines():
                if re.fullmatch(r"\d+(?:\([a-z]\))?(?: cont\.)?", line):
                    assert all(body.contains(rect) for rect in page.search_for(line))


@pytest.mark.parametrize(
    "mutation",
    [
        "omit_part",
        "omit_credit",
        "truncate_credit",
        "blank_padding",
        "duplicate_page",
        "duplicate_continuation",
        "duplicate_renumbered_footer",
    ],
)
def test_content_driven_scheme_policy_rejects_missing_printed_assessment(
    tmp_path, mutation
):
    import json

    from pastpapergen.render_pdf import render_mark_scheme

    from Backend.Core.assessment_package import _extract_items
    from Backend.Core.layout_conformance import conform_generated_documents
    from Backend.Core.layout_master import LayoutConformanceError

    blueprint = paper(2, 26083122)
    raw = blueprint.model_dump(mode="json")
    scheme, assessment = tmp_path / "scheme.pdf", tmp_path / "assessment.json"
    assessment.write_text(
        json.dumps(
            {
                "subject": "economics",
                "paper": "2",
                "blueprint": raw,
                "items": _extract_items(raw, subject="economics", paper_number="2"),
            }
        ),
        encoding="utf-8",
    )
    changed = blueprint.model_copy(deep=True)
    if mutation == "omit_part":
        changed.questions[0].parts.pop(1)
    elif mutation == "omit_credit":
        changed.questions[0].parts[1].mark_scheme.pop(2)
    elif mutation == "truncate_credit":
        changed.questions[0].parts[1].mark_scheme[2] = (
            changed.questions[0].parts[1].mark_scheme[2][:-3]
        )
    render_mark_scheme(
        changed,
        load_syllabus(Path(__file__).parents[1] / "data/syllabus_seed.json"),
        scheme,
    )
    if mutation == "blank_padding":
        with pymupdf.open(scheme) as document:
            document.new_page(pno=4)
            document.saveIncr()
    elif mutation.startswith("duplicate_"):
        with pymupdf.open(scheme) as document:
            original = (
                next(page.number for page in document if " cont." in page.get_text())
                if mutation == "duplicate_continuation"
                else 3
            )
            insertion = len(document) - 1
            document.fullcopy_page(original, to=insertion)
            if mutation == "duplicate_renumbered_footer":
                page = document[insertion]
                page.insert_text((50, page.rect.height - 25), "Page 999")
            document.saveIncr()
    with pytest.raises(
        LayoutConformanceError,
        match=r"blank padding|omits or truncates|repeated assessed page",
    ):
        conform_generated_documents(
            "economics", "2", {"mark_scheme": scheme, "assessment_package": assessment}
        )


@pytest.mark.parametrize("figure", ["vector", "image"])
def test_same_words_with_a_different_assessed_figure_are_not_duplicate_pages(
    tmp_path, figure
):
    import json

    from pastpapergen.render_pdf import render_mark_scheme

    from Backend.Core.assessment_package import _extract_items
    from Backend.Core.layout_conformance import conform_generated_documents

    blueprint = paper(2, 26083122)
    raw = blueprint.model_dump(mode="json")
    scheme, assessment = tmp_path / "scheme.pdf", tmp_path / "assessment.json"
    assessment.write_text(
        json.dumps(
            {
                "subject": "economics",
                "paper": "2",
                "blueprint": raw,
                "items": _extract_items(raw, subject="economics", paper_number="2"),
            }
        )
    )
    render_mark_scheme(
        blueprint,
        load_syllabus(Path(__file__).parents[1] / "data/syllabus_seed.json"),
        scheme,
    )
    with pymupdf.open(scheme) as document:
        insertion = len(document) - 1
        original_text = document[3].get_text()
        document.fullcopy_page(3, to=insertion)
        page = document[insertion]
        rect = pymupdf.Rect(15, 150, 45, 180)
        if figure == "vector":
            page.draw_rect(rect, color=(0, 0, 0), fill=(0.2, 0.4, 0.8))
        else:
            image = pymupdf.Pixmap(pymupdf.csRGB, (0, 0, 10, 10), False)
            image.clear_with(90)
            page.insert_image(rect, pixmap=image)
        assert page.get_text() == original_text
        document.saveIncr()
    report = conform_generated_documents(
        "economics", "2", {"mark_scheme": scheme, "assessment_package": assessment}
    )
    assert report["mark_scheme"]["complete_printed_credit"] is True


def test_assessed_page_fingerprint_retains_the_question_owner():
    from Backend.Core.layout_conformance import _edexcel_assessed_page_fingerprint

    with pymupdf.open() as document:
        for owner in ("1(a)", "1(b)"):
            page = document.new_page(width=595.44, height=841.68)
            page.insert_text((86, 140), owner)
            page.insert_text((160, 140), "The same credit text")
            page.draw_rect(pymupdf.Rect(160, 170, 200, 210))
        assert _edexcel_assessed_page_fingerprint(
            document[0]
        ) != _edexcel_assessed_page_fingerprint(document[1])


def test_content_driven_policy_is_reproducible_and_does_not_reclassify_other_documents():
    import json

    from Backend.Core.layout_conformance import REGISTRY_PATH, runtime_page_count_policy

    registry = json.loads(REGISTRY_PATH.read_text())
    for number in (1, 2, 3):
        record = registry["papers"][f"economics:{number}"]
        scheme = record["mark-scheme"]
        assert scheme["page_count_policy"] == runtime_page_count_policy(
            record["family"], "mark-scheme", scheme["page_count"]
        )
        assert record["question-paper"]["page_count_policy"]["kind"] == "exact"
    assert runtime_page_count_policy("aqa-accounting", "mark-scheme", 12) == {
        "kind": "exact",
        "minimum": 12,
        "maximum": 12,
    }


@pytest.mark.parametrize("number", [1, 2, 3])
def test_printed_scheme_is_the_contract_not_renderer_reconstructed_credit(number):
    blueprint = paper(number, 26083122)
    syllabus = load_syllabus(Path(__file__).parents[1] / "data/syllabus_seed.json")
    rows = _mark_scheme_rows(blueprint, syllabus)
    printed = " ".join(line for row in rows for line in json_array(row["answer_lines"]))
    for q in blueprint.questions:
        for item in q.parts or [q]:
            for point in item.mark_scheme:
                assert point in printed


def test_paper_three_figure_prints_its_source_values_not_hash_noise():
    questions = [q for q in paper(3, 1).questions if q.section == "A"]
    data = BytesIO()
    canvas = Canvas(data)
    _draw_paper_3_source_page(canvas, questions, "A", 0, 787)
    canvas.save()
    with pymupdf.open(stream=data.getvalue(), filetype="pdf") as document:
        text = " ".join(document[0].get_text().split())
    assert "17%" in text
    assert "8%" in text
    assert "Quantity supplied" in text


def test_legacy_paper_three_text_figure_still_prints_and_reviews_as_saved():
    from Backend.Core.assessment_package import whole_paper_review_items

    saved = paper(3, 26080120)
    first = saved.questions[0]
    # Earlier packages stored this figure as prose without a table.
    source = first.source_instance.model_copy(update={"rows": [], "givens": {}})
    saved.questions[0] = first.model_copy(update={"source_instance": source})
    data = BytesIO()
    canvas = Canvas(data)
    _draw_paper_3_source_page(canvas, saved.questions[:5], "A", 0, 787)
    canvas.save()
    with pymupdf.open(stream=data.getvalue(), filetype="pdf") as document:
        text = " ".join(document[0].get_text().split())
    assert source.context in text
    items = whole_paper_review_items(
        saved.model_dump(mode="json"), subject="economics", paper_number="3"
    )
    item = next(item for item in items if item.id.startswith("1(a)@"))
    assert source.context in item.context


@pytest.mark.parametrize(
    "field",
    ["source_instance", "assessment_objectives", "assessment_contract", "scheme_mode"],
)
def test_resume_guards_new_source_and_credit_fields(field):
    from pastpapergen.ollama_client import _validate_ai_question

    q = paper(2, 1).questions[5]
    change: dict | None = None if field == "source_instance" else {}
    candidate = q.model_copy(
        update={
            field: change,
            "prompt": "Explain how economic growth increases living standards.",
        }
    )
    with pytest.raises(ValueError, match="verified assessment data"):
        _validate_ai_question(q, candidate)


def test_fixed_review_uses_printed_multipart_projection_and_truthful_provenance(
    monkeypatch,
):
    from pastpapergen import ollama_client

    full = paper(2, 26083122)
    q = full.questions[0].model_copy(
        update={"mark_scheme": ["Not printed parent summary"]}
    )
    seen = []
    monkeypatch.setattr(
        ollama_client,
        "require_independent_review",
        lambda *args, **kwargs: seen.append(kwargs),
    )
    result = ollama_client.generate_questions_with_ollama(
        OfflineClient(),
        full.model_copy(update={"questions": [q]}),
        load_syllabus(Path(__file__).parents[1] / "data/syllabus_seed.json"),
    )
    assert seen[0]["candidate"].mark_scheme == []
    assert seen[0]["candidate"].parts == q.parts
    assert result.questions[0].provenance == "reviewed-deterministic-contract"


@pytest.mark.parametrize(
    "kind,expected",
    [
        ("market_share_bar_chart", "26.6%"),
        ("opportunity_cost_ppc_table", "25 consumer goods"),
        ("business_objective_context", "MR = 0"),
        ("investment_line_chart", "3.4 percentage points"),
    ],
)
def test_source_reading_keys_are_derived_from_actual_task(kind, expected):
    q = forced_part(kind, "mcq", 1)
    part = q.parts[0]
    answer = next(o.text for o in part.options if o.label == part.correct_option)
    assert expected in answer


@pytest.mark.parametrize(
    "kind,marks,expected",
    [
        ("pes_data_table", 4, "2.0%"),
        ("data_table", 2, "12.8 index points"),
        ("data_table", 4, "18.6%"),
        ("elasticity_data_table", 4, "7.0%"),
        ("concentration_ratio_table", 4, "58.8%"),
        ("opportunity_cost_ppc_table", 4, "25 consumer units"),
        ("shutdown_cost_table", 4, "−£2,000.00"),
        ("wage_rate_table", 4, "16.7%"),
        ("inflation_index_table", 2, "16.0 index points"),
        ("inflation_index_table", 4, "16.0%"),
        ("development_data_table", 2, "0.139"),
        ("income_tax_schedule_table", 2, "£80.00"),
        ("public_spending_pie_table", 2, "11.0 percentage points"),
        ("gdp_growth_bar_chart", 2, "−0.3 percentage points"),
        ("inequality_line_chart", 2, "0.09"),
        ("inequality_line_chart", 4, "21.4%"),
    ],
)
def test_complete_declared_numeric_operations_have_literal_answers(
    kind, marks, expected
):
    q = forced_part(kind, "calculate", marks)
    item = _question_solver_item(q, q.parts[0])
    solution = IndependentSolver().solve(item, [])
    require_solution_matches_scheme(solution, item)
    assert list(ast.literal_eval(solution.answer).values()) == [expected]


def test_declared_calculation_inventory_is_exhaustive_and_latent_gaps_fail_closed():
    from pastpapergen.generator import _STIMULUS_PART_PROMPTS

    from Backend.Core.subjects.economics_contracts import (
        SUPPORTED_CALCULATIONS,
        UNSUPPORTED_CALCULATIONS,
    )

    declared = {
        (style, marks)
        for style, entries in _STIMULUS_PART_PROMPTS.items()
        for (_, command, marks) in entries
        if command == "calculate"
    }
    assert len(declared) == 31  # 32 keys, with two equivalent inactivity keys
    assert declared == SUPPORTED_CALCULATIONS | UNSUPPORTED_CALCULATIONS.keys()
    for style, marks in UNSUPPORTED_CALCULATIONS:
        with pytest.raises(ValueError, match="unsupported Edexcel calculation"):
            forced_part(style, "calculate", marks)


@pytest.mark.parametrize(
    "kind,row,column,replacement",
    [
        ("data_table", 0, 1, "Household income index"),
        ("pes_data_table", 2, 0, "Coastal"),
        ("elasticity_data_table", 0, 1, "YED"),
        ("shutdown_cost_table", 0, 3, "Total cost"),
    ],
)
def test_numeric_roles_are_not_inferred_from_unlabelled_column_positions(
    kind, row, column, replacement
):
    from Backend.Core.subjects.economics_contracts import SourceCell, calculation

    q = forced_part(kind, "calculate", 4)
    source = q.source_instance.model_copy(deep=True)
    source.rows[row][column] = SourceCell(text=replacement)
    with pytest.raises(ValueError, match=r"source.*role"):
        calculation(source, 4)


@pytest.mark.parametrize(
    "suffix",
    [
        "%",
        "index points",
        "percentage points million",
        "percentage points e6",
        "percentage points to 999",
    ],
)
def test_percentage_point_answer_rejects_wrong_units_scale_or_extra_endpoint(suffix):
    q = forced_part("public_spending_pie_table", "calculate", 2)
    item = _question_solver_item(q, q.parts[0])
    solution = IndependentSolver().solve(item, [])
    item["mark_scheme"] = [
        line.replace("11.0 percentage points", "11.0 " + suffix)
        for line in json_array(item["mark_scheme"])
    ]
    with pytest.raises(ValueError):
        require_solution_matches_scheme(solution, item)


def test_elasticity_choice_requires_comparing_the_actual_table():
    q = paper(1, 26080118).questions[1]
    part = q.parts[1]
    assert part.assessment_objectives == {"AO2": 1}
    assert "Using the table" in part.prompt
    assert "1% rise in income" in part.prompt
    assert (
        next(o.text for o in part.options if o.label == part.correct_option) == "Cinema"
    )
    assert "Cinema" in part.mark_scheme[0]


def test_current_account_credit_accepts_valid_non_trade_causes():
    part = paper(2, 26080119).questions[0].parts[2]
    assert part.assessment_objectives == {"AO1": 1, "AO3": 1}
    scheme = " ".join(part.mark_scheme)
    assert "any other economically valid cause" in scheme
    assert "net primary income outflows" in scheme


def test_source_bound_effect_can_change_sentence_order_without_losing_scope():
    from pastpapergen.ollama_client import (
        _merge_question_text,
        _validate_ai_question,
        build_question_prompt,
    )

    question = paper(3, 26080120).questions[0]
    syllabus = load_syllabus(Path(__file__).parents[1] / "data/syllabus_seed.json")
    topic = next(t for t in syllabus.topics if t.id == question.topic_id)
    instruction = build_question_prompt(question, topic)
    assert "one likely change" in instruction
    assert (
        "Put the outcome 'demand for own-brand food' before the cause 'a fall in real household incomes'"
        in instruction
    )
    stem = _merge_question_text(
        question,
        "With reference to Figure 1 and Extract A, explain how demand for own-brand food is likely to change following a fall in real household incomes.",
    )
    _validate_ai_question(question, question.model_copy(update={"prompt": stem}))
    with pytest.raises(ValueError, match="only a paraphrase"):
        _validate_ai_question(question, question)


def test_bakery_application_uses_both_wages_and_credits_one_mechanism():
    q = paper(1, 26080118).questions[3]
    explanation, choice = q.parts
    assert "packers" in q.source_text and "£13" in q.source_text
    assert "bakery" in explanation.prompt
    assert "£1 extra per packing hour" in explanation.mark_scheme[2]
    assert "automate packing" in explanation.mark_scheme[3]
    assert (
        next(o.text for o in choice.options if o.label == choice.correct_option)
        == "It narrows from £2 to £1"
    )


@pytest.mark.parametrize(
    ("label", "positions"),
    [("Extract A", (0, 1)), ("Extract C", (3, 4)), ("Extract E", (6, 7, 8))],
)
def test_shared_extract_identifies_each_paragraph_without_changing_saved_receipts(
    label, positions
):
    from Backend.Core.assessment_package import whole_paper_review_items

    blueprint = paper(3, 26080120)
    syllabus = load_syllabus(Path(__file__).parents[1] / "data/syllabus_seed.json")
    items = whole_paper_review_items(blueprint, subject="economics", paper_number="3")
    paragraphs = [blueprint.questions[i].source_text for i in positions]
    for number, index in enumerate(positions, 1):
        question = blueprint.questions[index]
        spec = _review_specification(
            syllabus.get_topic(question.topic_id), question, blueprint
        )
        assert spec["printed_sources"][label].splitlines() == paragraphs
        placement = spec["rendered_stimulus"]["placement"]
        assert f"paragraph {number} of {len(positions)}" in placement
        # Published whole-paper receipts hash the space-separated source.
        assert f"{label}: {' '.join(paragraphs)}" in items[index].context


def test_shared_extract_starts_the_second_passage_on_a_new_printed_line():
    questions = paper(3, 26094620).questions[:5]
    data = BytesIO()
    canvas = Canvas(data)
    _draw_paper_3_source_page(canvas, questions, "A", 1, 787)
    canvas.save()
    with pymupdf.open(stream=data.getvalue(), filetype="pdf") as document:
        lines = document[0].get_text().splitlines()
    start = " ".join(questions[1].source_text.split()[:6])
    assert any(line.startswith(start) for line in lines)


def test_paper_three_review_contains_printed_figure_and_shared_extract():
    blueprint = paper(3, 26080120)
    q, second = blueprint.questions[:2]
    topic = load_syllabus(
        Path(__file__).parents[1] / "data/syllabus_seed.json"
    ).get_topic(q.topic_id)
    sources = _review_specification(topic, q, blueprint)["printed_sources"]
    rows = q.source_instance.printed_case_rows()
    assert rows == [
        ("Indicator", "Value"),
        ("Annual change in real household income", "-4%"),
        ("Own-brand food per 500 g", "£1.80"),
        ("Premium food per 500 g", "£2.40"),
    ]
    assert sources == {
        "Figure 1: illustrative case information": rows,
        "Extract A": f"{q.source_text}\n{second.source_text}",
    }
    assert "Quoting the bills increase alone earns no mark" in q.mark_scheme[2]
    assert "price gap for equal weights" in q.mark_scheme[2]
    assert "A quotation alone earns no mark" in q.mark_scheme[3]


@pytest.mark.parametrize("seed", [2, 5, 42, 123, 26080120])
def test_paper_three_cases_have_distinct_tasks_and_structured_figures(seed):
    questions = paper(3, seed).questions
    stems = [re.sub(r"^With reference to .*?, ", "", q.prompt) for q in questions]
    assert len(set(stems)) == len(questions)
    assert len({q.source_text for q in questions}) == len(questions)
    figures = [q for q in questions if "Figure" in q.source_reference]
    assert len(figures) == 3
    for q in figures:
        source = q.source_instance
        header, *data = source.printed_case_rows()
        assert header == ("Indicator", "Value")
        assert len(data) >= 2
        assert data == [(name, cell.printed()) for name, cell in source.givens.items()]
        if q.topic_id in {"3.3", "3.4"}:
            assert any(
                "Figure 2" in line and line.startswith("AO2") for line in q.mark_scheme
            )


def test_paper_three_investment_direction_is_in_the_printed_extract():
    q = paper(3, 22).questions[8]
    assert q.topic_id == "2.3"
    change = q.source_instance.givens["Planned investment change"].printed()
    assert change == "9%"
    assert f"increased planned investment by {change}" in q.source_text
    assert any(
        f"{change} planned-investment increase" in line for line in q.mark_scheme
    )


def test_vegetable_shortage_credit_requires_application_and_both_sides():
    q = next(x for x in paper(1, 26080118).questions if x.number == "6(a)")
    assert q.assessment_objectives == {"AO1": 2, "AO2": 2, "AO3": 1}
    first, second, chain = q.mark_scheme[2:]
    assert "weather-damaged harvest" in first and "at each price" in first
    assert "draw down stocks" in q.source_text
    assert "stocks or replacement deliveries" in second
    assert "Quotation alone earns neither mark" in second
    assert "Both groups are required" in chain
    assert "consumer surplus" in chain and "receipts per unit" in chain


def test_transport_development_credit_goes_beyond_copying_the_cost_change():
    q = paper(2, 26080119).questions[4]
    assert "distribution costs" in q.source_text
    assert "no loading facilities" in q.source_text
    mcq = q.parts[1]
    assert "obstacle" in mcq.prompt
    assert [o.text for o in mcq.options if o.label == mcq.correct_option] == [
        "Building a rail freight terminal"
    ]
    assert "existing railway" in mcq.mark_scheme[1]
    theory, meaning, application, analysis = q.parts[0].mark_scheme
    assert theory.startswith("AO1 (1 mark):") and "physical capital" in theory
    assert meaning.startswith("AO1 (1 mark):") and "living standards" in meaning
    assert "distribution costs" in application and "distant customers" in application
    assert "schooling or healthcare" in analysis


def test_food_demand_credit_allows_equivalent_knowledge_but_requires_direction():
    q = paper(3, 26080120).questions[0]
    assert q.number == "1(a)"
    knowledge, alternative, first, second, analysis = q.mark_scheme
    assert "purchasing power" in knowledge
    assert "inferior good" in alternative and "income elasticity" in alternative
    assert "movement along demand" in alternative
    assert "essential bills" in first and "substitutes" in second
    assert (
        "source-supported chain only if" in analysis and "rightward shift" in analysis
    )


def test_trade_application_requires_two_distinct_uses_of_the_manufacturing_case():
    question = paper(2, 26080119).questions[5]
    assert question.number == "6(a)" and "trade barriers" in question.prompt
    assert "one chain of effects" in question.prompt
    assert "firms, consumers and the wider economy" in question.prompt
    _, _, first, second, analysis = question.mark_scheme
    assert first.startswith("AO2 (1 mark):") and "imported parts" in first
    assert second.startswith("AO2 (1 mark):") and "pass these savings" in second
    assert "not for quotation alone" in second
    assert "firms, consumers and the wider economy" in analysis
    assert "inflationary pressure" in analysis


def test_harvest_factors_have_distinct_applied_routes_and_conditional_judgements():
    q = next(x for x in paper(1, 26080118).questions if x.number == "6(b)")
    assert q.assessment_objectives == {"AO1": 2, "AO2": 2, "AO3": 2, "AO4": 2}
    assert "two distinct factors" in q.mark_scheme[0]
    first, second = [p for p in q.mark_scheme if p.startswith("AO2")]
    assert "smaller harvest loss" in first and "Quotation alone" in first
    assert "import delay" in second and "switch" in second
    assert "import" not in first and "harvest loss" not in second
    guidance, heating, imports = q.mark_scheme[-4:-1]
    assert "Award 1 for one" in guidance and "Award 2 for two" in guidance
    assert "relative effects on consumers and producers" in guidance
    assert "protected growers' extra heating bills" in heating
    assert "consumers paying more" in heating and "Exposed farms" in heating
    assert "quality requirements" in imports and "price relief" in imports


def test_vegetable_credit_uses_only_evidence_in_each_printed_extract():
    questions = [x for x in paper(1, 26080118).questions if x.number.startswith("6(")]
    assert [q.marks for q in questions] == [5, 8, 10, 12, 15]
    for q in questions:
        credit = " ".join(q.mark_scheme + q.indicative_content)
        assert "higher unit costs can reduce other growers" not in credit
        assert "later harvests" not in credit
        if q.marks in {8, 10, 12}:
            for term in ("heating bills", "quality requirements"):
                assert term in q.source_text and term in credit
        if q.marks == 12:
            assert "Weigh any gains" in credit
        if q.marks == 15:
            assert (
                "heating bills" not in credit and "quality requirements" not in credit
            )
            assert "next growing season" in q.source_text
            assert "switch of land next season" in credit


def test_current_account_deficit_calculation_requires_and_marks_units():
    q = paper(2, 26080119).questions[0]
    part = next(part for part in q.parts if part.command_word == "calculate")
    assert "State the unit." in part.prompt
    assert "0.9 percentage points" in part.mark_scheme[0]
    assert "Full 2 marks" in part.mark_scheme[1]
    assert (
        "1 AO2 mark only for the correct number with an omitted or incorrect unit"
        in part.mark_scheme[1]
    )
    assert "correct source substitution and operation" in part.mark_scheme[-1]


def test_intervention_judgement_requires_sector_incentives():
    q = next(x for x in paper(3, 26080120).questions if x.number == "1(c)")
    scheme = " ".join(q.mark_scheme)
    assert (
        "whether and how far intervention changes incentives in tourism and hospitality"
        in scheme
    )
    assert "consumption, production or investment" in scheme
    assert "welfare or distribution alone is insufficient" in scheme
