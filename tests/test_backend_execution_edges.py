"""Boundary behavior for the bridge, local records and qualification evidence."""

import os
import runpy
import signal
import sys
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from reportlab.pdfgen.canvas import Canvas

import bridge
from Backend.Core import (
    candidate_identity,
    events,
    exam_pages,
    fonts,
    legacy_migration,
    subject_contracts,
)
from Backend.Core.education_context import NSI_2027
from Backend.Core.paper_review_contract import BoundedStagedReview
from Backend.Core.qualification.manifest import EvidenceRecord, GateState
from tests.test_qualification_manifest import manifest


def test_bridge_help_and_compatibility_parser(monkeypatch, capsys):
    assert bridge.parse_json_object('{"a":1}') == {"a": 1}
    path = str(Path(bridge.__file__).resolve())
    monkeypatch.setattr(sys, "argv", [path, "--help"])
    with pytest.raises(SystemExit) as exc:
        runpy.run_path(path, run_name="__main__")
    assert exc.value.code == 0
    assert "generate-assessment" in capsys.readouterr().out


def test_setup_cancellation_while_reading_releases_child(monkeypatch):
    original = signal.getsignal(signal.SIGTERM)
    process = Mock()
    process.poll.return_value = None

    def lines():
        handler = signal.getsignal(signal.SIGTERM)
        assert callable(handler) and handler is not original
        handler(signal.SIGTERM, None)
        yield "unexpected progress"

    process.stdout = lines()
    monkeypatch.setattr(events.subprocess, "Popen", lambda *a, **k: process)
    with pytest.raises(SystemExit) as error:
        events.run_subprocess_json(["local-setup"], stage="loading")
    assert error.value.code == 128 + signal.SIGTERM
    assert signal.getsignal(signal.SIGTERM) == original
    process.terminate.assert_called_once()
    process.wait.assert_called_once()
    process.kill.assert_not_called()


def test_nested_migration_preserves_user_files(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    for root in (old, new):
        (root / "nested").mkdir(parents=True)
        (root / "nested" / "record").write_text(root.name)
    (old / "nested" / "missing").write_text("restore")
    legacy_migration.copy_missing_tree(old, new)
    assert (new / "nested" / "record").read_text() == "new"
    assert (new / "nested" / "missing").read_text() == "restore"


def test_manifest_rejects_untrusted_locations_and_unknown_gates():
    data = dict(sha256="a" * 64, reviewer_identity_class="internal_reviewer")
    with pytest.raises(ValueError, match="repository-relative"):
        EvidenceRecord(path="../outside.json", **data)
    record = EvidenceRecord(path="visual.json", **data)
    m = manifest()
    with pytest.raises(ValueError, match="unknown qualification"):
        m.record_evidence("typo", record, state=GateState.PASSED)
    with pytest.raises(ValueError, match="timezone"):
        type(m).model_validate(
            {**m.model_dump(), "created_at": m.created_at.replace(tzinfo=None)}
        )


def test_manifest_close_error_retains_original_failure(tmp_path):
    def fail(fd, *args, **kwargs):
        os.close(fd)
        raise OSError("stream failed after close")

    with (
        patch("Backend.Core.qualification.manifest.os.fdopen", side_effect=fail),
        pytest.raises(OSError, match="stream failed after close") as exc,
    ):
        manifest().save(tmp_path / "evidence.json")
    assert "descriptor cleanup failed" in exc.value.__notes__[0]
    assert not list(tmp_path.iterdir())


def test_technical_credit_does_not_substitute_for_language_or_total():
    with pytest.raises(ValueError, match="language credit"):
        NSI_2027.validate_credit(["6"] * 3, "1")
    with pytest.raises(ValueError, match="assessment credit"):
        replace(NSI_2027, total_points="19").validate_credit(["6"] * 3, "2")


def test_review_projection_and_budget_guards():
    with pytest.raises(TypeError, match="mapping"):
        candidate_identity._mapping(["prompt"])
    assert candidate_identity._without_evidence(({"value": 1},)) == [{"value": 1}]
    with pytest.raises(ValueError, match="budget"):
        BoundedStagedReview(payload_bytes=True)
    assert not subject_contracts.has_mark_points(["text"])


def test_page_components_preserve_print_intent(tmp_path):
    options = dict(font="Helvetica", bold_font="Helvetica-Bold")
    profile = exam_pages.ExamPageProfile("aqa", "123", "Extra space", "continuation")
    page = exam_pages.ExamPage(profile, **options)
    assert page.component.heading == "Extra space"
    canvas = Canvas(str(tmp_path / "page.pdf"))
    page.drawOn(canvas, 0, 0)
    canvas.save()
    assert page.draw() is None
    blank = exam_pages.ExamPage(replace(profile, variant="blank"), **options)
    assert blank.component.message == "Extra space"
    additional = exam_pages.ExamPage(replace(profile, variant="additional"), **options)
    assert additional.component.lines == 25


def test_bad_font_candidate_does_not_hide_next_font(tmp_path, monkeypatch):
    name = "ValidationItalic"
    assert fonts._standard_fallback(name, "Helvetica") == "Helvetica-Oblique"
    bad = tmp_path / "invalid.ttf"
    bad.write_bytes(b"invalid")
    good = next(
        path
        for candidates in fonts.FONT_CANDIDATES.values()
        for path, _ in candidates
        if path.endswith(".ttf") and Path(path).is_file()
    )
    monkeypatch.setitem(fonts.FONT_CANDIDATES, name, [(str(bad), 0), (good, 0)])
    registered = []
    monkeypatch.setattr(fonts.pdfmetrics, "registerFont", registered.append)
    assert fonts.register_font(name) == name
    assert len(registered) == 1 and isinstance(registered[0], fonts.TTFont)


def test_printed_task_semantics_follow_wording_and_context():
    from types import SimpleNamespace

    from Backend.Core.shared_source_scope import declared_context_figure_id
    from Backend.Core.solver_prompts import build_compact_written_solver_prompt
    from Backend.Core.topic_reference_evidence import task_context_complete
    from Backend.Core.topic_task_contract import derive_task_semantics

    assert (
        declared_context_figure_id(
            ["Figure 1"], {"figure": {"number": 1, "series": []}}
        )
        is None
    )
    assert derive_task_semantics(
        task_operation="retrieve", prompt="Select two records", options=["A", "B", "C"]
    ) == ("retrieve", "multi-selected")
    assert derive_task_semantics(task_operation="unknown", prompt="Read this.") is None
    for context in ("mapped xs = map double xs", ["mapped xs = map double xs"]):
        assert not task_context_complete(
            {"context": context, "prompt": "Complete a trace table for mapped."},
            "functional-evaluation",
        )
    prompt = build_compact_written_solver_prompt(
        {
            "subject": "computer_science_ocr",
            "prompt": "Discuss algorithm design and trace tables for this system.",
        },
        [SimpleNamespace(text="A record is duplicated.", id="case-1")],
    )
    assert "trace-table state" in prompt and "case-1" in prompt


def test_matching_contract_validates_question_references():
    from Backend.Core.assessment_contracts import AssessmentContract
    from tests.test_exam_blueprints import paper, rule, validate_generated_paper

    generated = paper()
    template = rule()
    validate_generated_paper(generated, template, {"a"})
    question = generated.sections[0].options[0].questions[0]
    question.contract = AssessmentContract(
        item_id="q",
        marks=10,
        assessment_objectives=template.sections[0].questions[0].assessment_objectives,
    )
    validate_generated_paper(generated, template, {"a"})


def test_levels_and_alternatives_do_not_imply_credit_limits():
    from tests.test_mark_scheme_quality import _item, validate_mark_scheme_item

    task = _item(
        marks=12,
        kind="extended_response",
        command_word="Assess",
        assessment_objectives={"AO1": 2, "AO2": 2, "AO3": 4, "AO4": 4},
        mark_scheme=[
            "AO1: explains the relevant concept accurately.",
            "AO2: applies the figures in the supplied context.",
            "AO3: develops a complete causal chain.",
            "AO4: reaches a supported judgement.",
            "Levels-based marking: use best fit across the whole response.",
            "Level 3 (9–12): sustained analysis and supported evaluation.",
            "Level 2 (5–8): some developed analysis with partial evaluation.",
            "Level 1 (1–4): isolated relevant points.",
            "Accept an equivalent valid analytical route.",
        ],
    )
    with pytest.raises(ValueError, match="credit limits"):
        validate_mark_scheme_item(task)


def test_edexcel_standalone_question_retains_its_public_projection():
    from Backend.Core.assessment_package import _export_difficulty_candidate_projection
    from tests.test_edexcel_trade_barrier_credit import paper

    q = next(q for q in paper(1, 1).questions if not q.parts)
    raw = q.model_dump(mode="json")
    item = {
        "difficulty_evidence": {"public_task_operation_evidence": {"schema_version": 4}}
    }
    exported = _export_difficulty_candidate_projection(
        raw=raw,
        parent=None,
        item=item,
        subject="economics",
        paper_number="1",
        path="questions.0",
    )
    assert exported.review_content["prompt"] == raw["prompt"]


def test_shared_question_without_difficulty_receipt_keeps_public_data():
    from Backend.Core.assessment_package import _export_difficulty_candidate_projection
    from tests.test_exam_blueprints import paper

    option = paper().sections[0].options[0].model_dump(mode="json")
    question = option["questions"][0]
    exported = _export_difficulty_candidate_projection(
        raw=question,
        parent=option,
        item={"difficulty_evidence": None},
        subject="accounting_aqa",
        paper_number="1",
        path="sections.0.options.0.questions.0",
    )
    assert exported.review_content["part"]["prompt"] == question["prompt"]


@pytest.mark.parametrize("field", ["prompt", "marking"])
def test_breadth_first_order_cannot_contradict_the_saved_answer(field):
    from Backend.Core.france.graph_tree_binding import bind_graph_tree_contract
    from tests.test_french_graph_tree_authoring import (
        PartClient,
        _setup,
        author_parts_without_draft,
    )

    task, contract = _setup()
    raw, _ = author_parts_without_draft(PartClient(), task, contract)
    item = next(q for q in raw["questions"] if q["id"] == "1d")
    order = contract.to_dict()["expected"]["1d"]["order"]
    # A second, conflicting statement must not be masked by the canonical answer.
    conflict = " Ordre BFS : " + ", ".join(reversed(order)) + "."
    if field == "prompt":
        item["prompt"] += conflict
    else:
        item["marking"][0]["criterion"] += conflict
    with pytest.raises(ValueError, match="contredit le graphe"):
        bind_graph_tree_contract(raw, contract)


def test_nonfinite_labour_geometry_is_rejected_before_plotting(monkeypatch):
    import numpy as np

    from Backend.Core.overlay import graphs

    monkeypatch.setattr(np, "linspace", lambda *args: np.asarray([0.0, np.nan, 2.0]))
    with pytest.raises(ValueError, match="geometry"):
        graphs.labour_market_diagram()


def test_credit_conversion_failure_preserves_cause(monkeypatch):
    from decimal import InvalidOperation

    from Backend.Core import education_context

    failure = InvalidOperation()
    monkeypatch.setattr(education_context, "Decimal", Mock(side_effect=failure))
    with pytest.raises(ValueError, match="Invalid points") as error:
        education_context.points("1.0")
    assert error.value.__cause__ is failure
