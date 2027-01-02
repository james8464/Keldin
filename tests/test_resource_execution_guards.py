"""Exercise AQA and OCR computer science generator boundaries offline."""

import random
import runpy
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from cspapergen import _cli_runtime, exam_dates, question_bank, topic_bank
from cspapergen import cli as aqa_cli
from cspapergen import render_pdf as aqa_pdf
from cspapergen.models import Stimulus, candidate_stimulus_data
from cspapergen.syllabus import load_syllabus
from ocrcsgen import cli as ocr_cli
from ocrcsgen import generator as ocr
from ocrcsgen import render_pdf as pdf
from ocrcsgen.configs import load_rule
from ocrcsgen.discussion_marking import record_discussion_levels
from ocrcsgen.syllabus import load_syllabus as ocr_syllabus

OCR_SOURCE = Path(ocr.__file__).parents[1] / "data/syllabus.json"


def test_aqa_module_propagates_exit_status(monkeypatch):
    monkeypatch.setattr(aqa_cli, "main", lambda: 4)
    with pytest.raises(SystemExit) as error:
        runpy.run_module("cspapergen.__main__", run_name="__main__")
    assert error.value.code == 4


def test_runtime_requires_complete_source_checkout(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.setattr(_cli_runtime.importlib.util, "find_spec", lambda _: None)
    source = Path(_cli_runtime.__file__)
    _cli_runtime._prepare_runtime()
    assert sys.path[0] == str(source.resolve().parents[5])
    monkeypatch.setattr(_cli_runtime, "__file__", str(tmp_path / source.name))
    with pytest.raises(RuntimeError, match="shared Keldin"):
        _cli_runtime._prepare_runtime()


def test_aqa_june_calendar():
    assert (
        exam_dates.formatted_paper1_exam_date(date(2026, 1, 1)) == "Monday 1 June 2026"
    )
    assert (
        exam_dates.formatted_paper1_exam_date(date(2027, 1, 1)) == "Monday 7 June 2027"
    )


def test_aqa_source_contract_and_syllabus_guards():
    with pytest.raises(KeyError, match="Unknown syllabus"):
        load_syllabus().get_topic("missing")
    with pytest.raises(ValueError, match="SQL source"):
        Stimulus(
            kind="code",
            code="ALTERED",
            sql_contract=question_bank.fitness_centre_sql_contract(),
        )
    network = candidate_stimulus_data(Stimulus(kind="network", diagram="private"))
    assert "diagram" not in network
    assert network["links"][-1] == ["Router", "Server"]
    assert (
        "laser" in candidate_stimulus_data(Stimulus(kind="optical"))["visible_labels"]
    )


def test_aqa_network_service_stays_within_budget():
    style = next(
        s for s in question_bank.styles_for_total(3) if s.id == "network_service_short"
    )
    question = question_bank.build_question(style, 1, 3, random.Random(1))
    assert "DNS" in question.parts[0].prompt
    with pytest.raises(ValueError, match="cannot be allocated"):
        question_bank.build_question(style, 1, 4, random.Random(1))


def test_aqa_tree_rotates_sorted_draw():
    rng = random.Random(2)
    original = rng.sample
    rng.sample = lambda seq, k: list(range(10, 17)) if k == 7 else original(seq, k)
    tree = topic_bank.build_reference_bank_questions("4.2", rng)[2]
    assert tree.stimulus.code.startswith("Root: 14")
    assert tree.parts[1].marking.closed_answers["visit-7"] == ["10"]


def test_aqa_rendering_routes_multiline_rows_and_guards_diagram(monkeypatch):
    assert aqa_pdf._bit_field_width(Stimulus(kind="table", rows=[["0"], ["1"]])) is None
    monkeypatch.setattr(
        aqa_pdf, "candidate_stimulus_data", lambda _: {"links": [], "lines": []}
    )
    with pytest.raises(ValueError, match="Incomplete classification"):
        aqa_pdf._draw_classification_diagram(
            Mock(), Stimulus(kind="classification"), 0, 0
        )


def test_ocr_cli_selects_live_builder_without_calling_provider(tmp_path, monkeypatch):
    dispatch = Mock(return_value={})
    monkeypatch.setattr(ocr_cli, "run_family_adapter", dispatch)
    ocr_cli.generate_package(
        paper="1", syllabus_path=OCR_SOURCE, output_dir=tmp_path, seed=4, dry_run=False
    )
    assert dispatch.call_args.args[0].build.keywords["mode"] == "live"


def test_ocr_duplicate_topic_id(tmp_path):
    syllabus = ocr_syllabus(OCR_SOURCE)
    syllabus.topics.append(syllabus.topics[0])
    path = tmp_path / "syllabus.json"
    path.write_text(syllabus.model_dump_json())
    with pytest.raises(ValueError, match="duplicate"):
        ocr_syllabus(path)


def test_ocr_unsupported_task_shapes():
    with pytest.raises(ValueError, match="unsupported OCR task command"):
        ocr._task_operation("Guess an output.")
    with pytest.raises(ValueError, match="Trace credit"):
        ocr._trace_groups(2, 4)
    with pytest.raises(ValueError, match="unsupported representation"):
        ocr._representation_calculation(100, marks=2, rng=random.Random(1))
    with pytest.raises(ValueError, match="unsupported OCR H446"):
        ocr._question(
            SimpleNamespace(kind="unknown"),
            "1",
            1,
            ocr_syllabus(OCR_SOURCE).topics[0],
            "a club",
            1,
            random.Random(1),
            None,
        )
    with pytest.raises(ValueError, match="three equal bands"):
        record_discussion_levels(
            10, "problem decomposition", "the school robotics club", "accuracy"
        )


def test_ocr_repeated_recall_replaces_duplicate_or_fails():
    questions = [
        SimpleNamespace(
            number=str(n),
            kind="short_answer",
            marks=2,
            prompt="State definitions.",
            authoring_context={
                "authoring_syllabus_point": "functions, procedures and recursion"
            },
        )
        for n in range(3)
    ]
    rng = Mock()
    rng.sample = lambda terms, n: list(terms[:n])
    section = SimpleNamespace(options=[SimpleNamespace(questions=questions)])
    with pytest.raises(ValueError, match="no distinct OCR recall key"):
        ocr._preview_questions([section], rng)
    assert questions[0].prompt != questions[1].prompt
    assert questions[0].mark_scheme != questions[1].mark_scheme


@pytest.fixture
def paper():
    return ocr.build_paper(load_rule("1"), ocr_syllabus(OCR_SOURCE), 42)


def test_ocr_missing_questions_cannot_be_paginated(paper):
    option = paper.sections[0].options[0]
    option.questions.clear()
    with pytest.raises(ValueError, match="page allocation"):
        pdf._question_group_pages(
            paper.paper_id, paper.paper_code, option, include_section_page=False
        )


def test_ocr_mark_scheme_without_objective_guidance(paper, tmp_path, monkeypatch):
    monkeypatch.setattr(pdf, "_assessment_objective_guidance", lambda _: ())
    path = tmp_path / "scheme.pdf"
    pdf.render_mark_scheme(paper, path)
    assert path.read_bytes().startswith(b"%PDF")


@pytest.mark.parametrize(
    ("words", "height", "message"),
    [(1200, 12, "cannot be split"), (6500, 440, "continuation budget")],
)
def test_ocr_overlong_single_marking_paragraph(
    paper, monkeypatch, words, height, message
):
    q = paper.sections[0].options[0].questions[0]
    monkeypatch.setattr(pdf, "_scheme_guidance", lambda *_: "evidence " * words)
    monkeypatch.setattr(pdf, "_scheme_maximum_body", lambda: height)
    with pytest.raises(pdf._SchemeOverflow, match=message):
        pdf._scheme_tables([(q, 1, 1)], 700)
