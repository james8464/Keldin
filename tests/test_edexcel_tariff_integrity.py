"""Keep Edexcel source references, credit routes and band totals consistent."""

from types import SimpleNamespace

import pytest
from pastpapergen import credit_contracts as credit
from pastpapergen.ollama_client import _matches_expected_question_style

from tests.test_edexcel_trade_barrier_credit import trade_question


@pytest.mark.parametrize("marks", [10, 12])
def test_whole_reference_and_alternative_extent_command(marks):
    q = trade_question(marks)
    q.source_reference = "Extract A"
    assert _matches_expected_question_style(
        q, "With reference to Extract A, to what extent is growth sustainable?"
    )
    assert not _matches_expected_question_style(
        q, "With reference to Extract AB, to what extent is growth sustainable?"
    )


@pytest.mark.parametrize(
    "marks,points",
    [
        (2, ["AO1: Knowledge.", "AO3: Knowledge."]),
        (4, ["First.", "Second."]),
        (5, ["First.", "Second.", "Third."]),
    ],
)
def test_no_empty_analysis_credit(marks, points):
    if marks == 5:
        q = trade_question(5)
        q.mark_scheme = points
        with pytest.raises(ValueError, match="requires two applications"):
            credit.extended_credit(q, credit.objective_budget(5, q.command_word))
    else:
        part = SimpleNamespace(marks=marks, mark_scheme=points, command_word="explain")
        with pytest.raises(ValueError, match="credit requires"):
            credit.short_credit(None, part, SimpleNamespace(kind="context_extract"))


def test_heading_only_and_duplicate_lines_are_not_distinct_evidence():
    assert credit.clean_points(
        ["AO1:", "Application:", " ", "AO3: Costs fall.", "Costs fall."]
    ) == ["Costs fall."]


@pytest.mark.parametrize(
    "kind", ["business_objective_context", "minimum_wage_context", "context_extract"]
)
def test_drawing_uses_one_credit_contract(kind):
    q = SimpleNamespace(stimulus_kind=kind, topic_id="1.2.2")
    part = SimpleNamespace(
        command_word="draw",
        prompt="Draw the change.",
        mark_scheme=["Correctly identifies or defines the concept."],
    )
    scheme = credit.short_credit(q, part, None)
    assert scheme == credit.drawing_contract(q, part)[1]
    assert [line[:3] for line in scheme] == ["AO1", "AO1", "AO2", "AO2"]


def test_unknown_drawing_has_no_generic_credit():
    q = SimpleNamespace(stimulus_kind="not-a-diagram")
    part = SimpleNamespace(
        command_word="draw",
        prompt="Draw.",
        mark_scheme=["Correctly identifies or defines the concept."],
    )
    with pytest.raises(ValueError, match="unsupported Edexcel drawing"):
        credit.short_credit(q, part, None)


def test_style_specific_consequence_does_not_need_a_topic_fallback():
    q = SimpleNamespace(topic_id="unmapped")
    part = SimpleNamespace(
        command_word="explain", marks=2, mark_scheme=["Correctly identifies or defines"]
    )
    scheme = credit.short_credit(
        q, part, SimpleNamespace(kind="marginal_utility_table")
    )
    assert "diminishing marginal utility" in scheme[0]
    assert "marginal cost" in scheme[1]


@pytest.mark.parametrize(
    ("marks", "change"),
    [(8, {"AO4": 1}), (10, {"AO4": 6}), (12, {"AO1": 2.0}), (25, {"AO2": 0})],
)
def test_bands_cannot_disagree_with_tariff(marks, change):
    q = trade_question(marks)
    with pytest.raises(ValueError, match=r"evaluation marks|tariff"):
        credit.extended_credit(
            q, {**credit.objective_budget(marks, q.command_word), **change}
        )


def test_nonstandard_extended_tariff_is_rejected():
    q = trade_question(10)
    q.marks = 11
    with pytest.raises(ValueError, match="Unsupported extended"):
        credit.extended_credit(q, {"AO4": 4})


def test_two_complete_routes_required_for_eight_marks():
    q = trade_question(8)
    q.mark_scheme = ["Correctly identifies or defines a concept."]
    with pytest.raises(ValueError, match="two complete"):
        credit.extended_credit(q, credit.objective_budget(8, q.command_word))


def test_diagram_cap_retains_full_band_range():
    q = trade_question(12)
    q.prompt = "Discuss whether trade benefits all countries. Use a diagram."
    scheme, contract = credit.extended_credit(
        q, credit.objective_budget(12, q.command_word)
    )
    assert any("requires a correct relevant diagram" in line for line in scheme)
    assert contract["kaa_bands"][-1][-1] + contract["evaluation_marks"] == 12


@pytest.fixture
def paper():
    from pastpapergen.paper_configs import load_builtin_paper_config
    from pastpapergen.syllabus import load_syllabus

    from tests.test_edexcel_trade_barrier_credit import FAMILY
    from tests.test_edexcel_trade_barrier_credit import paper as seeded_paper

    return (
        seeded_paper(1, 1),
        load_builtin_paper_config("paper_1"),
        load_syllabus(FAMILY / "data/syllabus_seed.json"),
    )


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("number", " ", "numbers"),
        ("marks", 0, "invalid marks"),
        ("topic_id", "missing", "unknown topic"),
        ("marks", 15, "part marks"),
        ("mark_scheme", ["Credit twice"], "duplicate part credit"),
    ],
)
def test_publication_checks_question_metadata(paper, field, value, reason):
    from pastpapergen.validation import validate_blueprint

    setattr(paper[0].questions[0], field, value)
    with pytest.raises(ValueError, match=reason):
        validate_blueprint(*paper)


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [("questions", [], "no questions"), ("paper_code", "other", "code mismatch")],
)
def test_empty_and_unrelated_papers(paper, field, value, reason):
    from pastpapergen.validation import validate_blueprint

    setattr(paper[0], field, value)
    with pytest.raises(ValueError, match=reason):
        validate_blueprint(*paper)


def test_removing_an_entire_item_leaves_incomplete_tariff(paper):
    from pastpapergen.validation import validate_blueprint

    paper[0].questions.pop(0)
    with pytest.raises(ValueError, match="Answerable marks"):
        validate_blueprint(*paper)


def test_unequal_choice_marks_rejected_even_when_total_is_unchanged(paper):
    from pastpapergen.validation import validate_blueprint

    items = [q for q in paper[0].questions if q.choice_group]
    items[-1].marks += 1
    with pytest.raises(ValueError, match="equal marks"):
        validate_blueprint(*paper)


@pytest.mark.parametrize("mutation", ["repeat", "blank", "boolean"])
def test_parts_require_unique_labels_text_and_integer_marks(paper, mutation):
    from pastpapergen.validation import validate_blueprint

    first, second = paper[0].questions[0].parts
    if mutation == "blank":
        first.prompt = " "
    elif mutation == "repeat":
        second.label = first.label.upper() + " "
    else:
        next(p for p in (first, second) if p.marks == 1).marks = True
    with pytest.raises(ValueError, match=r"duplicated part|invalid part marks"):
        validate_blueprint(*paper)


@pytest.mark.parametrize(
    ("points", "reason"),
    [
        (["  "], "no mark scheme"),
        (["A", " a "], "repeats"),
        (["One."], "enough traceable"),
    ],
)
def test_legacy_items_require_real_distinct_points(points, reason):
    from pastpapergen.validation import _validate_scheme

    with pytest.raises(ValueError, match=reason):
        _validate_scheme("1", points, 4)


def test_rejection_of_same_answer_cannot_identify_key(paper):
    from pastpapergen.validation import _validate_choice

    q = paper[0].questions[0]
    part = next(p for p in q.parts if p.options)
    answer = next(o.text for o in part.options if o.label == part.correct_option)
    q.source_instance = None
    _validate_choice(q, part)
    part.mark_scheme = [f"Reject {part.correct_option}: {answer}"]
    with pytest.raises(ValueError, match="identify"):
        _validate_choice(q, part)


@pytest.mark.parametrize("field", ["marks", "task", "credit", "scheme_mode"])
def test_bound_part_checks_complete_contract(paper, field):
    from pastpapergen.validation import validate_blueprint

    part = next(p for p in paper[0].questions[0].parts if p.marks == 1)
    part.assessment_contract[field] = True
    with pytest.raises(ValueError, match="contract changed"):
        validate_blueprint(*paper)


@pytest.mark.parametrize(
    ("title", "focus"),
    [
        ("Aggregate trade decisions", "illustrative economy"),
        ("Consumer incentives", "fictional UK consumer survey"),
    ],
)
def test_fallback_does_not_attribute_synthetic_evidence_to_public_bodies(title, focus):
    from pastpapergen.source_cases import data_response_extract

    extract = data_response_extract(title, ["prices", "productivity", "wages"], 0)
    assert focus in extract and "prices" in extract
    assert "ONS" not in extract and "CMA" not in extract
