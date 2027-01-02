# Candidate-source, selected-credit and printed-source integrity regressions.

import ast
import json
import re
from decimal import Decimal
from pathlib import Path

import pymupdf
import pytest
from pastpapergen.generator import build_paper_blueprint
from pastpapergen.ollama_client import _question_solver_item
from pastpapergen.paper_configs import load_builtin_paper_config
from pastpapergen.render_pdf import (
    candidate_stimulus_data,
    render_mark_scheme,
    render_question_paper,
)
from pastpapergen.syllabus import load_syllabus

from Backend.Core.assessment_package import _extract_items, whole_paper_review_items
from Backend.Core.independent_solver import IndependentSolver
from Backend.Core.model_review import independent_review
from Backend.Core.pdf_validation import validate_pdf_for_release
from Backend.Core.subjects.economics_contracts import SourceCell, calculation_working
from tests.generator_fixtures import json_array, json_object, match_required
from tests.support.edexcel import forced_part
from tests.support.solver_responses import complete_solver_response


def paper(seed):
    return build_paper_blueprint(
        load_builtin_paper_config("paper_3"),
        load_syllabus(Path(__file__).parents[1] / "data/syllabus_seed.json"),
        seed,
    )


@pytest.mark.parametrize(("seed", "number"), [(2, "3"), (28, "5"), (123, "3")])
def test_aggregate_demand_case_separates_output_reasoning_from_spending_arithmetic(
    seed, number
):
    blueprint = build_paper_blueprint(
        load_builtin_paper_config("paper_2"),
        load_syllabus(Path("data/syllabus_seed.json")),
        seed,
    )
    question = next(q for q in blueprint.questions if q.number == number)
    written, choice = question.parts
    written_item = _question_solver_item(question, written)
    choice_item = _question_solver_item(question, choice)
    assert isinstance(written_item["prompt"], str)
    assert isinstance(choice_item["prompt"], str)
    assert isinstance(choice_item["choices"], list)
    assert type(choice_item["correct_choice"]) is int
    assert 0 <= choice_item["correct_choice"] < len(choice_item["choices"])
    source = choice_item["stimulus"]
    assert isinstance(source, dict)
    assert question.topic_id == "2.2"
    assert "short-run real output" in written_item["prompt"]
    assert "rise in investment" in written_item["prompt"]
    assert "spare productive capacity" in written_item["prompt"]
    assert "consumption" not in written_item["prompt"]
    assert "spare productive capacity" in source["source_text"]
    assert source == written_item["stimulus"]
    assert written.assessment_objectives == {"AO1": 2, "AO2": 1, "AO3": 1}
    knowledge, application, analysis, *_ = written.mark_scheme
    assert knowledge.startswith("AO1") and "capital goods" in knowledge
    assert knowledge.count("one mark") == 2
    assert application.startswith("AO2") and "spare productive capacity" in application
    assert analysis.startswith("AO3") and "aggregate demand" in analysis
    assert "before any multiplier" in choice_item["prompt"]
    assert choice.assessment_objectives == {"AO2": 1}
    header, investment, consumption = source["rows"]
    assert "£bn" in header[0]
    assert investment[0] == "Planned investment"
    assert consumption[0] == "Planned household consumption"
    total_change = sum(
        Decimal(row[2]) - Decimal(row[1]) for row in (investment, consumption)
    )
    expected = f"An increase of £{total_change:f} billion"
    assert choice_item["choices"][choice_item["correct_choice"]] == expected
    assert len(set(choice_item["choices"])) == 4
    assert len([line for line in choice.mark_scheme if line.startswith("Reject ")]) == 3
    assert question.marks == written.marks + choice.marks == 5
    assert blueprint.total_marks == 100


def test_aggregate_demand_table_labels_clear_the_numeric_columns(tmp_path):
    blueprint = build_paper_blueprint(
        load_builtin_paper_config("paper_2"),
        load_syllabus(Path("data/syllabus_seed.json")),
        123,
    )
    output = tmp_path / "questions.pdf"
    render_question_paper(blueprint, output)
    validate_pdf_for_release(
        output, subject="economics", paper_number="2", role="question_paper"
    )


@pytest.mark.parametrize(("seed", "number"), [(123, "1"), (2, "2"), (25, "5")])
def test_concentration_explanation_credits_rival_response_to_a_table_bound_price_cut(
    seed,
    number,
):
    blueprint = build_paper_blueprint(
        load_builtin_paper_config("paper_1"),
        load_syllabus(Path("data/syllabus_seed.json")),
        seed,
    )
    question = next(
        q for q in blueprint.questions if q.stimulus_kind == "concentration_ratio_table"
    )
    part = question.parts[0]
    item = _question_solver_item(question, part)
    assert question.number == number
    assert question.source_reference.startswith("Table ")
    assert isinstance(item["prompt"], str)
    assert f"Using {question.source_reference}" in item["prompt"]
    assert "price cut" in item["prompt"] and "market share" in item["prompt"]
    assert part.assessment_objectives == {"AO1": 2, "AO2": 1, "AO3": 1}
    knowledge, application, analysis, alternatives, *_ = json_array(
        part.assessment_contract["published_scheme"]
    )
    assert knowledge.startswith("AO1") and "interdependence" in knowledge
    assert "26.6%" not in knowledge and "19.5%" not in knowledge
    assert (
        application.startswith("AO2")
        and "26.6%" in application
        and "19.5%" in application
    )
    assert analysis.startswith("AO3") and "match" in analysis and "switch" in analysis
    assert "comparison is not required" in application
    assert "the same or another" in alternatives and "undercuts" in alternatives
    assert question.marks == sum(part.marks for part in question.parts) == 5
    assert blueprint.total_marks == 100


def test_concentration_table_source_describes_shares_not_unprinted_entry_conditions():
    blueprint = build_paper_blueprint(
        load_builtin_paper_config("paper_1"),
        load_syllabus(Path("data/syllabus_seed.json")),
        123,
    )
    question = blueprint.questions[0]
    assert "market shares and ranks" in question.prompt
    assert "barriers to entry" not in question.prompt
    assert question.source_instance is not None
    context = question.source_instance.context
    assert "same product market" in context
    assert "perfect competition" not in context and "monopoly" not in context


@pytest.mark.parametrize("seed", [123, 20, 22])
def test_concentration_selection_uses_the_two_largest_printed_shares(seed):
    blueprint = build_paper_blueprint(
        load_builtin_paper_config("paper_1"),
        load_syllabus(Path("data/syllabus_seed.json")),
        seed,
    )
    question = blueprint.questions[0]
    part = question.parts[1]
    item = _question_solver_item(question, part)
    shares = sorted(
        (
            Decimal(row[1].removesuffix("%"))
            for row in json_object(item["stimulus"])["rows"][1:]
        ),
        reverse=True,
    )

    assert question.stimulus_kind == "concentration_ratio_table"
    assert isinstance(item["prompt"], str)
    assert isinstance(item["choices"], list)
    assert type(item["correct_choice"]) is int
    assert 0 <= item["correct_choice"] < len(item["choices"])
    assert "Table 1" in item["prompt"] and "two-firm" in item["prompt"]
    assert item["choices"][item["correct_choice"]] == f"{sum(shares[:2]):f}%"
    assert set(item["choices"]) == {
        "26.6%",
        "32.2%",
        "39.3%",
        "46.1%",
    }
    credit = " ".join(json_array(part.assessment_contract["published_scheme"]))
    assert "26.6%" in credit and "19.5%" in credit and "46.1%" in credit
    assert part.assessment_objectives == {"AO2": 1} and part.marks == 1
    assert question.marks == sum(part.marks for part in question.parts) == 5
    assert blueprint.total_marks == 100


@pytest.mark.parametrize("seed", [123, 1, 11])
def test_ppf_selection_uses_the_position_shown_in_the_printed_figure(seed):
    blueprint = build_paper_blueprint(
        load_builtin_paper_config("paper_2"),
        load_syllabus(Path("data/syllabus_seed.json")),
        seed,
    )
    question = blueprint.questions[3]
    part = question.parts[0]
    item = _question_solver_item(question, part)
    review = next(
        entry
        for entry in whole_paper_review_items(
            blueprint, subject="economics", paper_number="2"
        )
        if entry.id.endswith("@questions.3.parts.0")
    )

    assert question.stimulus_kind == "production_possibility_frontier"
    assert isinstance(item["prompt"], str)
    assert isinstance(item["choices"], list)
    assert type(item["correct_choice"]) is int
    assert 0 <= item["correct_choice"] < len(item["choices"])
    assert "Figure 1" in item["prompt"] and "point A" in item["prompt"]
    assert "point A on the frontier" in " ".join(
        json_object(item["stimulus"])["diagram"]["relationships"]
    )
    assert "productively efficient" in item["choices"][item["correct_choice"]]
    assert any("point A on the frontier" in text for text in review.context)
    assert "A lies on the frontier" in review.mark_scheme
    assert part.assessment_objectives == {"AO2": 1} and part.marks == 1
    assert question.marks == sum(part.marks for part in question.parts) == 5
    assert blueprint.total_marks == 100


@pytest.mark.parametrize("kind", ["multipart", "standalone", "mcq"])
def test_blind_solver_never_receives_private_credit_but_reviews_keep_it(kind):
    if kind == "standalone":
        question = paper(26083051).questions[0]
        part = question
    else:
        question = build_paper_blueprint(
            load_builtin_paper_config("paper_1"),
            load_syllabus(Path(__file__).parents[1] / "data/syllabus_seed.json"),
            26083049,
        ).questions[0]
        part = question.parts[1 if kind == "mcq" else 0]
    item = _question_solver_item(question, part)
    private_sentinel = "PRIVATE_MARKING_CONTRACT_SENTINEL_" + kind
    json_object(item["assessment_contract"])["private_regression_note"] = (
        private_sentinel
    )
    original_contract = json.loads(json.dumps(item["assessment_contract"]))
    json_object(item["stimulus"])["supplier_terms"] = {"credit": "30-day trade credit"}
    prompts = []

    class Client:
        def generate_json(self, prompt):
            prompts.append(prompt)
            answer = (
                json_array(item["choices"])[0]
                if item["choices"]
                else "Independent explanation from candidate evidence."
            )
            return complete_solver_response(
                {
                    "answer": answer,
                    "mark_points": [answer],
                    "steps": ["Use the candidate source."],
                    "evidence_ids": [],
                }
            )

    IndependentSolver(Client()).solve(item, [])
    blind = json.loads(prompts[0].split("\n", 1)[1])["item"]
    assert "assessment_contract" not in blind
    assert private_sentinel not in prompts[0]
    assert not any(statement in prompts[0] for statement in original_contract["credit"])
    assert blind["stimulus"] == item["stimulus"]
    assert blind["choices"] == item["choices"]
    assert blind["prompt"] == item["prompt"]
    assert blind["authoring_context"] == item["authoring_context"]
    assert item["assessment_contract"] == original_contract

    class Reviewer:
        def generate_json(self, prompt):
            prompts.append(prompt)
            return {
                "approved": True,
                "factual_issues": [],
                "marking_issues": [],
                "source_issues": [],
                "difficulty_issues": [],
                "ambiguity_issues": [],
            }

    independent_review(
        Reviewer(),
        item_id="captured-contract",
        subject="Edexcel Economics",
        blueprint=item,
        candidate=item,
        specification={"source": item["stimulus"]},
    )
    reviewed = json.loads(prompts[-1].split("\n", 1)[1])["candidate"]
    assert reviewed["assessment_contract"] == original_contract
    assert reviewed["mark_scheme"] == item["mark_scheme"]


REFERENCES = {
    "1(a)": {"Figure 1", "Extract A"},
    "1(b)": {"Figure 2", "Extract A"},
    "1(c)": {"Extract B"},
    "1(d)": {"Extract C"},
    "1(e)": {"Extract C"},
    "2(a)": {"Figure 3", "Extract D"},
    "2(b)": {"Extract E"},
    "2(c)": {"Extract E"},
    "2(d)": {"Extract E"},
    "2(e)": {"Extract F"},
}


def test_all_eight_selected_case_variants_bind_credit_to_both_source_groups():
    seen = set()
    for seed in range(80):
        blueprint = paper(seed)
        for q in blueprint.questions:
            seen.add((q.section, q.source_title))
            credit = " ".join(q.mark_scheme)
            refs = set(re.findall(r"Figure \d+|Extract [A-F]", credit))
            assert refs <= REFERENCES[q.number], (seed, q.number, refs)
            if q.topic_id in {"1.3", "1.4"} and q.marks == 12:
                price = match_required(
                    r"prices changed by (\d+)%", q.source_text
                ).group(1)
                assert set(re.findall(r"\b\d+%", credit)) == {price + "%"}
            if "Healthcare" not in q.source_title:
                assert not any(
                    word in credit.casefold()
                    for word in ("pharmaceutical", "patients", "medicine", "healthcare")
                ) or (q.topic_id == "1.3" and q.marks == 5)
            if "energy and utilities" not in q.source_title:
                assert not any(
                    word in credit.casefold()
                    for word in (
                        "energy-sector",
                        "energy prices",
                        "energy supply",
                        "generation or network capacity",
                        "sector-sector",
                    )
                )
    assert len(seen) == 16  # all eight case selections in each of A and B


@pytest.mark.parametrize(
    "seed,number,required,forbidden",
    [
        (
            26083051,
            "1(a)",
            ("Figure 1", "Extract A", "117", "100", "£6"),
            ("Figure 3", "Extract D"),
        ),
        (
            26083051,
            "1(b)",
            ("Extract A", "28%", "14 weeks", "12%", "9%"),
            ("Extract E",),
        ),
        (26083051, "1(c)", ("Extract B", "13%"), ("Extract E", "28%")),
        (26083052, "2(c)", ("Extract E",), ("Extract B", "energy output")),
        (
            26083052,
            "2(d)",
            ("Extract E", "transport"),
            ("Extract C", "sector-sector", "energy", "generation or network capacity"),
        ),
    ],
)
def test_actual_exported_and_printed_credit_contains_selected_instance_facts(
    tmp_path, seed, number, required, forbidden
):
    blueprint = paper(seed)
    items = _extract_items(
        blueprint.model_dump(mode="json"), subject="economics", paper_number="3"
    )
    item = next(item for item in items if item["id"].split("@")[0] == number)
    credit = " ".join(item["mark_scheme"])
    for text in required:
        assert text.casefold() in credit.casefold()
    for text in forbidden:
        assert text.casefold() not in credit.casefold()
    output = tmp_path / "scheme.pdf"
    render_mark_scheme(
        blueprint,
        load_syllabus(Path(__file__).parents[1] / "data/syllabus_seed.json"),
        output,
    )
    with pymupdf.open(output) as document:
        printed = " ".join(" ".join(page.get_text() for page in document).split())
    for line in item["mark_scheme"]:
        assert " ".join(line.split()) in printed


def concentration_item(shares):
    q = forced_part("concentration_ratio_table", "calculate", 4)
    source = q.source_instance.model_copy(deep=True)
    source = source.model_copy(
        update={
            "rows": [
                source.rows[0][:2],
                *[
                    [
                        SourceCell(text=f"Firm {index}"),
                        SourceCell(number=Decimal(str(value)), unit="%"),
                    ]
                    for index, value in enumerate(shares)
                ],
            ]
        }
    )
    q = q.model_copy(update={"source_instance": source})
    return q, _question_solver_item(q, q.parts[0])


@pytest.mark.parametrize(
    "shares,want,working",
    [
        ([10, 5, 20, 30, 35], "85.0%", "35 + 30 + 20"),
        ([35, 10, 30, 5, 20], "85.0%", "35 + 30 + 20"),
        ([20, 20, 20, 20, 20], "60.0%", "20 + 20 + 20"),
        ([1, 2, 3, 4, 90], "97.0%", "90 + 4 + 3"),
    ],
)
def test_candidate_boundary_selects_three_largest_valid_shares(shares, want, working):
    q, item = concentration_item(shares)
    result = IndependentSolver().solve(item, [])
    assert ast.literal_eval(result.answer) == {"result": want}
    assert calculation_working(q.source_instance, 4) == working


@pytest.mark.parametrize(
    "mutation",
    [
        "negative",
        "over100",
        "total",
        "few",
        "duplicate",
        "unit",
        "missing",
        "nan",
        "stale",
        "candidate",
        "prompt",
    ],
)
def test_concentration_candidate_boundary_rejects_malformed_or_stale_inputs(mutation):
    q, item = concentration_item([10, 5, 20, 30, 35])
    source = q.source_instance.model_copy(deep=True)
    if mutation in {"negative", "over100", "total"}:
        source.rows[-1][1] = SourceCell(
            number=Decimal({"negative": -1, "over100": 101, "total": 40}[mutation]),
            unit="%",
        )
    elif mutation == "few":
        source = source.model_copy(update={"rows": source.rows[:3]})
    elif mutation == "duplicate":
        source.rows[2][0] = source.rows[1][0]
    elif mutation == "unit":
        source.rows[1][1] = SourceCell(number=Decimal(10), unit="1")
    elif mutation == "missing":
        source.rows[1][1] = SourceCell(text="Not supplied")
    elif mutation == "nan":
        source.rows[1][1] = source.rows[1][1].model_copy(
            update={"number": Decimal("NaN")}
        )
    elif mutation == "stale":
        source.rows[1][1] = SourceCell(number=Decimal(11), unit="%")
    contract = item["authoring_context"]["economics_input_contract"]
    contract["source"] = source.model_dump(mode="json")
    if mutation != "stale":
        contract["source_fingerprint"] = source.fingerprint()
    candidate = q.model_copy(update={"source_instance": source})
    if mutation == "nan":
        # The renderer now refuses the invalid value before the solver sees it.
        # Independently exercise the solver with a forged printed row.
        with pytest.raises(ValueError, match="printable decimal range"):
            candidate_stimulus_data(candidate)
        item["stimulus"]["rows"][1][1] = "NaN%"
    else:
        item["stimulus"] = candidate_stimulus_data(candidate)
    if mutation == "candidate":
        item["stimulus"]["rows"][1][1] = "99%"
    if mutation == "prompt":
        item["prompt"] = "Calculate the two-firm concentration ratio."
    with pytest.raises(ValueError):
        IndependentSolver().solve(item, [])


def test_all_paper_three_source_page_headings_are_inside_frame(tmp_path):
    output = tmp_path / "questions.pdf"
    render_question_paper(paper(26083051), output)
    with pymupdf.open(output) as document:
        assert "Annual staff turnover" in document[1].get_text()
        for page_index, label in [
            (1, "SECTION A"),
            (2, "Extract A"),
            (3, "Extract C"),
            (17, "SECTION B"),
            (18, "Extract E"),
            (19, "Extract F"),
        ]:
            page = document[page_index]
            hits = page.search_for(label)
            assert hits, (page_index, label)
            assert hits[0].y0 >= page.rect.height - 808 + 26, (
                page_index,
                label,
                hits[0],
            )
