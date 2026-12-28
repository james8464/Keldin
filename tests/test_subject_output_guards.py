"""Boundaries for subject scoring, local evidence and printed output."""

import sqlite3
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from aqaaccountgen import render_pdf as accounting
from aqaaccountgen.case_data import ShareholderCase
from reportlab.graphics.shapes import Line, Rect, String
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas

from Backend.Core import credit_policy as credit
from Backend.Core import pdf
from Backend.Core.education_context import NSI_CONTEXT
from Backend.Core.exam_blueprints import GeneratedPaper, GeneratedQuestion
from Backend.Core.overlay.humanities import (
    MapFeature,
    MapSpec,
    TimelineEvent,
    TimelineSpec,
    map_diagram,
    timeline_diagram,
)
from Backend.Core.reportlab_theme import AnswerLineFlowable, AQAAnswerLines
from Backend.Core.scoped_references import EvidenceGap, ReferenceIndex, SourceDocument
from Backend.Core.subject_plugins import discover_subject_plugin


@pytest.mark.parametrize(
    ("subject", "visual"), [("biology", "graph"), ("accounting", "ledger")]
)
def test_subject_entry_points(subject: str, visual: str) -> None:
    plugin = discover_subject_plugin(subject)
    item = {
        "question": "Read the final value.",
        "marks": 1,
        "answer": 0,
        "canonical_solution": 0,
        "command": "Read",
    }
    assert not plugin.validate_item(None).passed
    assert not plugin.validate_item({**item, "marks": True}).passed
    assert plugin.solve(item) == 0
    assert plugin.validate_scheme(item, {"mark_points": ["Zero"]}).passed
    assert plugin.render_visual({"kind": visual}) == {"kind": visual}
    invalid_kinds: tuple[object, ...] = (None, "", " ", [], {})
    for bad in invalid_kinds:
        with pytest.raises(ValueError, match="kind"):
            plugin.render_visual({"kind": bad})
    features = plugin.calibration_features(item)
    assert features["subject"] == subject and features["marks"] == 1
    with pytest.raises(ValueError, match="canonical"):
        plugin.solve({"question": item["question"], "marks": 1})


def test_single_event_is_centred_and_labelled() -> None:
    drawing = timeline_diagram(TimelineSpec((TimelineEvent(1918, "Armistice"),)))
    labels = {
        node.text: node.x for node in drawing.contents if isinstance(node, String)
    }
    assert labels == {"1918": drawing.width / 2, "Armistice": drawing.width / 2}
    with pytest.raises(ValueError, match="at least one event"):
        timeline_diagram(TimelineSpec(()))
    with pytest.raises(ValueError, match="labels"):
        timeline_diagram(TimelineSpec((TimelineEvent(1918, " "),)))


def test_map_site_and_generic_feature_have_distinct_symbols() -> None:
    boundary = ((0, 0), (4, 0), (4, 4), (0, 4))
    site = MapFeature("Station", 1, 1, "site")
    cross = MapFeature("Survey", 3, 3, "observation")
    drawing = map_diagram(MapSpec(boundary, (site, cross), north=False))
    assert len([shape for shape in drawing.contents if isinstance(shape, Rect)]) == 1
    diagonals = [
        shape
        for shape in drawing.contents
        if isinstance(shape, Line) and shape.x1 != shape.x2 and shape.y1 != shape.y2
    ]
    assert len(diagonals) == 2
    assert {node.text for node in drawing.contents if isinstance(node, String)} == {
        "Station",
        "Survey",
        "1 km",
    }


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_map_rejects_nonfinite_geometry(value: float) -> None:
    with pytest.raises(ValueError, match="map coordinates"):
        map_diagram(MapSpec(((0, 0), (1, 0), (value, 1)), ()))
    with pytest.raises(ValueError, match="feature coordinates"):
        map_diagram(
            MapSpec(
                ((0, 0), (1, 0), (1, 1)), (MapFeature("Station", 1, value, "site"),)
            )
        )


@pytest.mark.parametrize("coordinate", [1e308, 10**400, None, True])
def test_map_rejects_unprintable_feature_coordinates(coordinate: Any) -> None:
    feature = MapFeature("Station", coordinate, 0, "site")
    with pytest.raises(ValueError, match="feature coordinates"):
        map_diagram(MapSpec(((0, 0), (1, 0), (1, 1)), (feature,)))


def test_advisory_caps_and_dependencies_do_not_replace_source_rules() -> None:
    source = {"text": "Correct substitution", "cap": 1, "dependencies": ["method"]}
    advice = {"text": "Correct substitution", "cap": 3, "dependencies": []}
    field = "partial_credit_boundaries"
    rules, warnings = credit.collect_credit_rules(
        {field: [source]},
        {field: [advice], "alternatives": None},
        closed=False,
        marks=2,
    )
    assert [(rule.origin, rule.cap, rule.dependencies) for rule in rules] == [
        ("source-declared", 1, ["method"]),
        ("model-advisory", 3, []),
    ]
    assert len(warnings) == 2
    assert "exceeds the item tariff" in warnings[0]
    assert "contradicts a declared rule" in warnings[1]
    with pytest.raises(ValueError, match="must be a list"):
        credit.collect_credit_rules({}, {"alternatives": "yes"}, closed=False, marks=2)


@pytest.mark.parametrize(
    ("text", "marks", "expected"),
    [
        ("Method", 1, True),
        ("Method", True, False),
        ("Method", 1.0, False),
        ("", 1, False),
        ("  ", 1, False),
    ],
)
def test_legacy_scoring_needs_nonempty_condition_and_integer_marks(
    text: str, marks: Any, expected: bool
) -> None:
    rule = credit.credit_rule(
        "partial_credit_boundaries", "source-declared", {"condition": text, "score": 1}
    )
    assert (
        credit.declared_rule_metadata_present(
            rule, {}, [{"text": "Method: substitution", "marks": marks}]
        )
        is expected
    )


TEXT = "Arbres binaires et parcours."
SOURCE = SourceDocument(
    id="practice",
    context=NSI_CONTEXT,
    curriculum_version="2019",
    category="programme",
    authority="Ministry",
    url="https://example.org/curriculum",
    retrieved_at="2026-01-02T10:00:00+01:00",
    sha256=sha256(TEXT.encode()).hexdigest(),
    session=2026,
    centre="national",
    rights="reference-only",
    split="reference",
)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("context", None, "context"),
        ("authority", " ", "authority"),
        ("category", "other", "category"),
        ("split", "training", "split"),
        ("sha256", "invalid", "hash"),
        ("url", "http://example.org", "HTTPS"),
        ("retrieved_at", "2026-01-02T10:00:00", "timezone"),
        ("session", True, "session"),
    ],
)
def test_reference_identity_must_be_complete(
    field: str, value: Any, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        replace(SOURCE, **{field: value})


def test_unrecognised_database_version_is_never_updated(tmp_path: Path) -> None:
    path = tmp_path / "future.sqlite"
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA user_version=999")
    original = path.read_bytes()
    for read_only in (True, False):
        with pytest.raises(ValueError, match="Unsupported reference index"):
            ReferenceIndex(path, read_only=read_only)
    assert path.read_bytes() == original


def test_invalid_reference_pages_and_empty_queries(tmp_path: Path) -> None:
    with ReferenceIndex(tmp_path / "fixtures.sqlite") as index:
        with pytest.raises(ValueError, match="numbered"):
            index.add(SOURCE, TEXT, [(0, TEXT)])
        with pytest.raises(ValueError, match="Duplicate"):
            index.add(SOURCE, TEXT, [(1, TEXT), (1, TEXT)])
        index.add(SOURCE, TEXT, [(1, TEXT)])
        with pytest.raises(ValueError, match="scope"):
            index.retrieve(NSI_CONTEXT, " ", "arbres", categories=("programme",))
        with pytest.raises(EvidenceGap):
            index.retrieve(NSI_CONTEXT, "2019", "?!", categories=("programme",))


@pytest.mark.parametrize("count", [0, -1, True])
def test_answer_area_needs_positive_line_count(count: int) -> None:
    with pytest.raises(ValueError, match="positive count"):
        AnswerLineFlowable(count)


@pytest.mark.parametrize("value", [-1, float("nan"), float("inf")])
def test_answer_area_rejects_invalid_geometry(value: float) -> None:
    with pytest.raises(ValueError, match="geometry"):
        AnswerLineFlowable(1, width_mm=value)
    with pytest.raises(ValueError, match="reserve and gutter"):
        AQAAnswerLines(gutter=value)


@pytest.mark.parametrize("dashed", [True, False])
def test_rendered_answer_lines_keep_spacing_and_width(dashed: bool) -> None:
    output = BytesIO()
    canvas = Canvas(output, pagesize=(300, 200))
    block = AnswerLineFlowable(3, width_mm=80, spacing_mm=6, dashed=dashed)
    block.drawOn(canvas, 20, 30)
    canvas.save()
    with pdf.open(stream=output.getvalue()) as document:
        lines = document[0].get_drawings()
        assert len(lines) == 3
        assert [line["rect"].width for line in lines] == pytest.approx([80 * mm] * 3)
        assert [line["rect"].y0 for line in lines] == pytest.approx(
            [170 - i * 6 * mm for i in (2, 1, 0)]
        )
        content = document[0].read_contents()
        assert (b"[1 1.7]" in content) is dashed
        if dashed:
            assert b"[] 0 d" in content


@pytest.fixture
def question() -> GeneratedQuestion:
    return GeneratedQuestion(
        rule_id="decision_2",
        number="17",
        marks=25,
        kind="extended_response",
        command_word="Advise",
        topic_id="finance",
        prompt="Advise the investor.",
        mark_scheme=[],
    )


def test_incomplete_accounting_paper_cannot_supply_verification_pages() -> None:
    paper = GeneratedPaper(
        paper_id="paper_2",
        paper_code="7127/2",
        title="Accounting",
        total_marks=120,
        duration_minutes=180,
        sections=[],
        seed=1,
    )
    with pytest.raises(ValueError, match="12 source-verification"):
        accounting._mark_scheme_extension_pages(paper)


def test_nested_verification_rows_keep_labels_and_public_order(
    question: GeneratedQuestion,
) -> None:
    question.authoring_context["source_data"] = {
        "sales": [{"years": [2024, 2025]}, {"years": [2026, 2027]}]
    }
    assert accounting._candidate_verification_rows(question) == [
        ["source_data.sales[1].years", "2024, 2025"],
        ["source_data.sales[2].years", "2026, 2027"],
    ]


def test_accounting_decisions_require_candidate_visible_facts(
    question: GeneratedQuestion,
) -> None:
    for make_table in (
        accounting._accounting_system_case,
        accounting._shareholder_case,
    ):
        with pytest.raises(ValueError, match="candidate-visible"):
            make_table(question)
    with pytest.raises(ValueError, match="business_form"):
        accounting._source_text({"business_form": " "}, "business_form")


@pytest.mark.parametrize("evidence", [None, [], [None], ["Valid", " "]])
def test_shareholder_case_needs_readable_evidence(
    question: GeneratedQuestion, evidence: Any
) -> None:
    source = ShareholderCase.from_chart_values("Lane", [100.0] * 5).candidate_source()
    question.authoring_context["candidate_source"] = {
        **source,
        "qualitative_evidence": evidence,
    }
    with pytest.raises(ValueError, match="qualitative evidence"):
        accounting._shareholder_case(question)
