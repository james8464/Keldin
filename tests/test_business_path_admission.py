"""Candidate path integrity and Business marking credit admission."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from aqabizgen.configs import load_rule
from aqabizgen.generator import build_paper
from aqabizgen.syllabus import load_syllabus
from reportlab.pdfgen.canvas import Canvas

from Backend.Core import business_scheme_content as scheme
from Backend.Core import candidate_paths as paths
from Backend.Core.assessment_package import _extract_items
from Backend.Core.exam_blueprints import MarkSchemePoint
from Backend.Core.layout_master import LayoutConformanceError
from Backend.Core.reference_demand import profile_for


def topology(count=1):
    options = [dict(id=str(n), item_ids=[f"q{n}"]) for n in range(count)]
    return dict(
        policy_id="test",
        total_marks=1,
        duration_minutes=1,
        sections=[dict(id="A", candidate_marks=1, answer_options=1, options=options)],
    )


def test_path_count_limit():
    paths.CandidateTopology.model_validate(topology(paths.MAX_PATHS))
    with pytest.raises(ValueError, match="bound exceeded"):
        paths.CandidateTopology.model_validate(topology(paths.MAX_PATHS + 1))


def test_duplicate_options_and_mutated_choice_count():
    raw = topology(2)
    raw["sections"][0]["options"][1]["id"] = "0"
    with pytest.raises(ValueError, match="duplicate option"):
        paths.CandidateTopology.model_validate(raw)
    model = paths.CandidateTopology.model_validate(topology())
    model.sections[0].answer_options = 2
    with pytest.raises(ValueError, match="selection count"):
        paths.enumerate_candidate_paths(model, [dict(id="q0", marks=1)])


@pytest.mark.parametrize(
    "marks,error",
    [([1, 1], "duplicate printed"), ([True], "invalid leaf"), ([2], "wrong leaf")],
)
def test_leaf_admission(marks, error):
    with pytest.raises(ValueError, match=error):
        paths.enumerate_candidate_paths(
            topology(), [dict(id="q0", marks=m) for m in marks]
        )


def test_path_and_section_timing_are_independently_enforced():
    item = dict(
        id="q0",
        marks=1,
        expected_minutes=3,
        assessment_objectives={"AO1": 1},
        command_word="Explain",
        intended_demand="standard",
    )
    report = paths.audit_candidate_paths(
        [item], topology(), profile_for("aqa/business", "2")
    )
    assert {"allocated_timing_budget", "section_timing_budget:A"} <= set(
        report["failed_paths"][0]["failed_checks"]
    )


def test_unknown_family_and_absent_edexcel_rules():
    for family, error in [
        ("unknown", "no all-items fallback"),
        ("pearson-edexcel/economics-a-2015", "unknown Edexcel"),
    ]:
        with pytest.raises(ValueError, match=error):
            paths.topology_from_blueprint({}, [], family)


@pytest.mark.parametrize(
    "problem,error",
    [
        ("context", "saved selection"),
        ("parent", "parent marks"),
        ("groups", "choice membership"),
        ("identity", "bundle identities"),
    ],
)
def test_edexcel_path_integrity(problem, error):
    group = {"choice": {"option_ids": ["1"], "answer_options": 1, "candidate_marks": 1}}
    question = dict(number="1", section="A", marks=1, choice_group="choice", parts=[{}])
    context = dict(section_id="A", groups=group, question_ids=["1"])
    question["choice_selection_context"] = context
    if problem == "context":
        context["section_id"] = "B"
    elif problem == "parent":
        question["marks"] = 2
    elif problem == "groups":
        question["choice_group"] = "different"
    else:
        group["choice"]["option_ids"] = ["2"]
    blueprint = dict(
        candidate_path_rules=[dict(id="A", choice_groups=group)], questions=[question]
    )
    with pytest.raises(ValueError, match=error):
        paths.topology_from_blueprint(
            blueprint,
            [dict(id="questions.0.parts.0", marks=1)],
            "pearson-edexcel/economics-a-2015",
        )


@pytest.fixture
def business():
    return build_paper(
        load_rule("2"),
        load_syllabus(Path("Resources/business/aqa/generator/data/syllabus.json")),
        129,
    )


def test_selection_context_does_not_coerce_booleans(business):
    raw = business.model_dump(mode="json")
    items = _extract_items(raw, subject="business_aqa", paper_number="2")
    section = raw["sections"][0]
    assert section["answer_options"] == 1
    section["options"][0]["selection_context"]["answer_options"] = True
    with pytest.raises(ValueError, match="selection context"):
        paths.topology_from_blueprint(raw, items, "aqa/business")


def test_single_and_empty_objective_summary(business):
    question = business.sections[1].options[0].questions[0]
    assert scheme.business_ao_summary(question) == "Marks for this question: AO1 = 3"
    question.assessment_objectives.clear()
    with pytest.raises(ValueError, match="objective"):
        scheme.business_ao_summary(question)


def test_legacy_synoptic_bands_precede_indicative_credit(business):
    question = business.sections[0].options[0].questions[-1]
    question.authoring_context[scheme.BUSINESS_CASE_SOURCE_REVISION] = (
        scheme.BUSINESS_PAPER_THREE_CASE_MARKING
    )
    question.mark_scheme = ["Example", "Levels-based marking", "Level 1 (1–2): Basic"]
    assert scheme.business_printed_credit_lines(question)[:3] == [
        "Levels-based marking",
        "Level 1 (1–2): Basic",
        "Example",
    ]


@pytest.mark.parametrize(
    "fault,error", [("count", "render budget"), ("size", "A4 portrait")]
)
def test_render_limits(tmp_path, monkeypatch, fault, error):
    path = tmp_path / "paper.pdf"
    canvas = Canvas(str(path), pagesize=(100, 100))
    canvas.drawString(20, 20, "Test")
    canvas.save()
    if fault == "count":
        monkeypatch.setattr(scheme, "_MAX_PAGES", 0)
    with pytest.raises(LayoutConformanceError, match=error):
        scheme._fingerprints(path)


@pytest.mark.parametrize(
    "owner,marks,error",
    [("02", 1, "forged"), ("01", 2, "printed marks"), ("03", 1, "reordered question")],
)
def test_independent_credit_reader_detects_ownership_and_marks(
    tmp_path, owner, marks, error
):
    path = tmp_path / "credit.pdf"
    canvas = Canvas(str(path))
    canvas.drawString(50, 680, owner)
    canvas.drawString(110, 680, "Question")
    canvas.drawString(510, 680, str(marks))
    canvas.save()
    questions = [
        SimpleNamespace(number=n, prompt="Question", authoring_context={}, marks=1)
        for n in ("01", "03")
    ]
    with pytest.raises(LayoutConformanceError, match=error):
        scheme._printed_credit(path, questions, number_pattern=r"\d{2}")


@pytest.mark.parametrize(
    "fault,error",
    [
        ("input", "input budget"),
        ("owner", "forged question"),
        ("count", "complete assessed"),
        ("budget", "public-content render budget"),
        ("altered_credit", "calculation differs from the printed sales series"),
        ("conditions", "public-content render budget"),
    ],
)
def test_package_admission_checks_before_render(
    business, tmp_path, monkeypatch, fault, error
):
    path = tmp_path / "scheme.pdf"
    path.touch()
    package = tmp_path / "assessment.json"
    if fault == "input":
        monkeypatch.setattr(scheme, "_MAX_PACKAGE_BYTES", 1)
    elif fault == "budget":
        monkeypatch.setattr(scheme, "_MAX_RENDERED_CHARACTERS", 1)
    elif fault in {"conditions", "altered_credit"}:
        business.sections[0].options[0].questions[0].structured_mark_scheme.append(
            MarkSchemePoint(
                text="Condition",
                credit_type="guidance",
                marks=0,
                depends_on=["x" * 100001],
            )
        )
        if fault == "conditions":
            # Only credit that matches the owned calculation reaches the render
            # budget. A change to the submitted package alone must fail earlier.
            baseline = business.model_copy(deep=True)
            monkeypatch.setattr(
                "aqabizgen.generator.build_paper", lambda *a, **kw: baseline
            )
    else:
        baseline = business.model_copy(deep=True)
        if fault == "owner":
            baseline.sections[0].options[0].questions[0].topic_id = "other"
        else:
            for paper in (baseline, business):
                option = paper.sections[-1].options[0]
                option.questions.pop()
                option.selection_context["question_ids"].pop()
            monkeypatch.setattr("aqabizgen.generator.validate_paper", lambda *_: None)
        monkeypatch.setattr(
            "aqabizgen.generator.build_paper", lambda *a, **kw: baseline
        )
    raw = business.model_dump(mode="json")
    items = _extract_items(raw, subject="business_aqa", paper_number="2")
    package.write_text(
        json.dumps(
            dict(
                subject="business_aqa",
                paper="2",
                preview=True,
                blueprint=raw,
                items=items,
            )
        )
    )
    with pytest.raises(LayoutConformanceError, match=error):
        scheme.verify_business_paper_two_scheme(path, package, 20)


def test_synoptic_questions_are_bound_to_owned_case(tmp_path, monkeypatch):
    paper = build_paper(
        load_rule("3"),
        load_syllabus(Path("Resources/business/aqa/generator/data/syllabus.json")),
        129,
    )
    raw = paper.model_dump(mode="json")
    items = _extract_items(raw, subject="business_aqa", paper_number="3")
    package = tmp_path / "assessment.json"
    package.write_text(
        json.dumps(
            dict(
                subject="business_aqa",
                paper="3",
                preview=True,
                blueprint=raw,
                items=items,
            )
        )
    )
    paper.sections[0].options[0].questions[0].prompt = "A different task"
    monkeypatch.setattr("aqabizgen.generator.build_paper", lambda *a, **kw: paper)
    path = tmp_path / "scheme.pdf"
    path.touch()
    with pytest.raises(LayoutConformanceError, match="synoptic question"):
        scheme.verify_business_paper_three_scheme(path, package, 20)
