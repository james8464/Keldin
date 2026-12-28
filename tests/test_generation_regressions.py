"""Check failure-event privacy and retained Edexcel marking layouts."""

import json
from argparse import Namespace
from collections import defaultdict
from pathlib import Path

import pytest
from pastpapergen.generator import build_paper_blueprint
from pastpapergen.paper_configs import load_builtin_paper_config
from pastpapergen.render_pdf import _mark_scheme_rows
from pastpapergen.syllabus import load_syllabus

from Backend.Core import generation


@pytest.mark.parametrize("debug", [False, True])
def test_exception_text_and_debug_causes_never_echo_credentials(
    tmp_path, monkeypatch, capsys, debug
):
    secret = "synthetic-provider-credential"

    def fail(*args, **kwargs):
        try:
            raise ValueError(f"Nested transport error {secret}")
        except ValueError as cause:
            raise RuntimeError(f"Model rejected {secret}") from cause

    monkeypatch.setattr(generation, "_invoke_plugin", fail)
    monkeypatch.setattr(
        generation,
        "environment_value",
        lambda name: "1" if name == "KELDIN_DEBUG" and debug else None,
    )
    request = Namespace(
        output=str(tmp_path),
        api_key=secret,
        model="test",
        subject="economics",
        paper="1",
        provider="ollama",
        dry_run=False,
        seed=7,
    )
    assert generation.handle_generate(request) == 1
    raw = capsys.readouterr().out
    assert secret not in raw
    event = json.loads(raw.splitlines()[-1])
    assert event["code"] == "generation_failed"
    assert "Model rejected [redacted]" in event["message"]
    assert ("Nested transport error [redacted]" in event["message"]) is debug


@pytest.mark.parametrize("paper", ["paper_1", "paper_2", "paper_3"])
@pytest.mark.parametrize("seed", [26083122, 6, 42])
def test_legacy_scheme_continuations_preserve_all_credit(paper, seed):
    syllabus = load_syllabus(
        Path("Resources/economics/edexcel-a/generator/data/syllabus_seed.json")
    )
    original = build_paper_blueprint(
        load_builtin_paper_config(paper), syllabus, seed=seed
    )
    # Simulate a retained layout without bound source metadata. Exercise the
    # renderer only. This must not qualify a historical paper for publication.
    legacy = original.model_copy(deep=True)
    expected = {}
    for question in legacy.questions:
        question.source_instance = None
        if question.parts:
            for part in question.parts:
                expected[f"{question.number}({part.label})"] = part.marks
        else:
            expected[question.number] = question.marks
    before = legacy.model_dump_json()
    totals = defaultdict(int)
    for row in _mark_scheme_rows(legacy, syllabus):
        owner = row["number"].removesuffix(" cont.").removesuffix(" continued")
        assert owner in expected
        assert row["answer_lines"] or "grid" in row
        if mark := row.get("mark"):
            totals[owner] += int(mark.strip("()"))
    assert totals == expected
    assert legacy.model_dump_json() == before


@pytest.mark.parametrize(
    "marks,allocation", [(True, 1), (1, True), (1, -1), (1, "1"), ("1", 1)]
)
def test_mark_allocations_require_nonnegative_integers(marks, allocation):
    from Backend.Core.assessment_contracts import AssessmentContract

    with pytest.raises(ValueError):
        AssessmentContract(
            item_id="1",
            marks=marks,
            assessment_objectives={
                "AO1": allocation,
                "AO2": 2 if allocation == -1 else 0,
            },
        )


@pytest.mark.parametrize("value", [False, float("inf"), float("nan"), "-1"])
def test_nonfinite_or_coerced_data_cannot_enter_graph_contracts(value):
    from Backend.Core.assessment_contracts import GeneratedNumericField, GraphContract

    with pytest.raises(ValueError):
        GraphContract(labels=["2025"], values=[value])
    with pytest.raises(ValueError):
        GraphContract(x_min=value)
    with pytest.raises(ValueError):
        GeneratedNumericField(name="test", minimum=0, maximum=value)
    with pytest.raises(ValueError):
        GeneratedNumericField(name="test", minimum=0, maximum=1).validate_value(value)


@pytest.mark.parametrize("bad_limit", [True, "4", 0.5, None])
def test_retrieval_limit_requires_an_integer(tmp_path, bad_limit):
    from Backend.Core.education_context import NSI_CONTEXT
    from Backend.Core.scoped_references import ReferenceIndex

    with (
        ReferenceIndex(tmp_path / "index.db") as index,
        pytest.raises(ValueError, match="limit"),
    ):
        index.retrieve(
            NSI_CONTEXT,
            "nsi-2019",
            "arbre",
            categories=("programme",),
            limit=bad_limit,
        )


def test_review_references_actual_figure_owner():
    from Backend.Core.assessment_package import _edexcel_paper_three_review_context
    from Backend.Core.subjects.economics_contracts import case_figure_title

    syllabus = load_syllabus(
        Path("Resources/economics/edexcel-a/generator/data/syllabus_seed.json")
    )
    data = build_paper_blueprint(
        load_builtin_paper_config("paper_3"), syllabus, seed=6
    ).model_dump(mode="json")
    first, second = data["questions"][:2]
    first["source_reference"] = "Figure 2"
    first["source_instance"] = None
    context = _edexcel_paper_three_review_context(data, "questions.0")
    assert context[0] == case_figure_title(2)
    second["source_instance"] = None
    assert _edexcel_paper_three_review_context(data, "questions.0") is None


def test_missing_credit_does_not_turn_into_literal_none():
    from Backend.Core.assessment_package import _scheme_text

    assert _scheme_text({"mark_scheme": [None, "earned", None]}) == ["earned"]
    assert _scheme_text({"marking": {"points": [None]}, "mark_breakdown": None}) == []


def test_specialist_authoring_requires_reviewer_before_request(tmp_path):
    from dataclasses import replace

    from pastpapergen.cli import ADAPTER

    from Backend.Core.family_adapter import run_family_adapter

    def unexpected(*args):
        pytest.fail("authoring ran before checking review configuration")

    adapter = replace(ADAPTER, improve=unexpected, calibrate_difficulty=None)
    with pytest.raises(ValueError, match="reference-demand reviewer"):
        run_family_adapter(
            adapter,
            paper="2",
            syllabus_path=Path(
                "Resources/economics/edexcel-a/generator/data/syllabus_seed.json"
            ),
            output_dir=tmp_path,
            seed=123,
            model="test",
            client=object(),
            dry_run=False,
        )
    assert not list(tmp_path.iterdir())


def test_pdf_inspection_bounds_are_cumulative():
    from types import SimpleNamespace

    from pdfminer.pdfinterp import PDFResourceManager

    from Backend.Core.pdf.layout import Layout

    bounds = (0, 0, 595, 842)
    layout = Layout(
        PDFResourceManager(), SimpleNamespace(cropbox=bounds, mediabox=bounds)
    )
    assert layout.search("") == []
    layout.path_segments = 1_000_000
    with pytest.raises(ValueError, match="drawing operations"):
        layout.paint_path(None, False, False, False, [("m", 0, 0)])
    layout.operations = [None] * 100_000
    with pytest.raises(ValueError, match="drawing operations"):
        layout.render_image("image", None)
    for _ in range(1024):
        layout.begin_tag("span")
    with pytest.raises(ValueError, match="nesting"):
        layout.begin_tag("span")


@pytest.mark.parametrize("invalid", [True, -2, "2", float("inf"), float("nan")])
def test_reference_target_rejects_invalid_timing_and_allocation(invalid):
    from Backend.Core.reference_demand import build_item_demand_target, profile_for

    item = {
        "id": "q1",
        "marks": 2,
        "kind": "short_answer",
        "command_word": "State",
        "assessment_objectives": {"AO1": 2},
        "context": [],
    }
    profile = profile_for("aqa/economics", "1")
    with pytest.raises(ValueError, match="minutes"):
        build_item_demand_target(dict(item, expected_minutes=invalid), profile)
    with pytest.raises(ValueError, match="objective marks"):
        build_item_demand_target(
            dict(item, assessment_objectives={"AO1": invalid}), profile
        )


@pytest.mark.parametrize("values", [[True], [float("nan")], ["12"]])
def test_printed_evidence_rejects_coerced_numbers(values):
    from types import SimpleNamespace

    from Backend.Core.assessment_prompts import _printed_figure_text

    option = SimpleNamespace(chart_labels=["2025"], chart_title="Index")
    with pytest.raises(ValueError, match="finite numbers"):
        _printed_figure_text({"number": 1, "series": [{"values": values}]}, option)
    with pytest.raises(ValueError, match="one or two"):
        _printed_figure_text({"number": 1, "series": [{"values": [5]}] * 3}, option)


def test_unknown_path_allocations_remain_unknown():
    from Backend.Core.candidate_paths import path_metrics

    items = [
        {"marks": 2, "assessment_objectives": {"AO1": amount}} for amount in (2, "2")
    ]
    assert path_metrics(items)["assessment_objectives"] is None


def test_map_boundary_requires_area_and_preserves_shape():
    from Backend.Core.overlay.humanities import MapSpec, map_diagram

    with pytest.raises(ValueError, match="area"):
        map_diagram(MapSpec(((0, 0), (1, 1), (2, 2)), ()))
    drawing = map_diagram(MapSpec(((0, 0), (1, 0), (1, 1), (0, 1)), ()))
    x0, y0, x1, _, _, y1, *_ = drawing.contents[0].points
    assert x1 - x0 == y1 - y0 == 160


@pytest.mark.parametrize(
    "payload", [{"text": "   "}, {"text": "response", "available_mark_points": 99}]
)
def test_simulator_cannot_assign_its_own_available_credit(payload):
    from types import SimpleNamespace

    from Backend.Core.response_simulation import ResponseSimulator

    client = SimpleNamespace(
        generate_json=lambda prompt: {"responses": [{"band": "weak", **payload}]}
    )
    with pytest.raises(ValueError, match="Simulated responses"):
        ResponseSimulator(client).responses({"item": "question"}, bands=["weak"])


@pytest.mark.parametrize(
    "kind,left,right",
    [("cell", 4, 5), ("ammeter", 15, 15), ("voltmeter", 15, 15), ("resistor", 18, 18)],
)
def test_top_rail_joins_each_terminal(kind, left, right):
    from reportlab.graphics.shapes import Line

    from Backend.Core.overlay.science import (
        CircuitComponent,
        CircuitSpec,
        circuit_diagram,
    )

    drawing = circuit_diagram(
        CircuitSpec((CircuitComponent(kind), CircuitComponent("resistor")))
    )
    wires = [
        line
        for line in drawing.contents
        if isinstance(line, Line) and line.y1 == line.y2 == 130
    ]
    assert wires[0].x2 == 105 - left
    assert wires[1].x1 == 105 + right
    assert wires[1].x2 == wires[2].x1
