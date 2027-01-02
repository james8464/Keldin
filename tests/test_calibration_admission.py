"""Calibration records, private assessment admission and CS publication gates."""

import json
import random
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from cspapergen import generator as gen
from cspapergen import objective_calibration as objectives
from cspapergen import render_pdf
from cspapergen.syllabus import load_syllabus
from reportlab.pdfgen.canvas import Canvas

from Backend.Core import calibration_store as calibration
from Backend.Core import computer_science_question_content as content
from Backend.Core import custom_assessment_evidence as custom
from Backend.Core.assessment_package import _extract_items
from Backend.Core.layout_master import LayoutConformanceError


@pytest.fixture
def metadata():
    return calibration.CalibrationMetadata(
        "aqa/economics", "1", "pilot", "v1", "Trial", "Lead", "2026-01-01", "Explicit"
    )


@pytest.fixture
def store(tmp_path):
    return calibration.CalibrationStore(tmp_path / "store", key=Fernet.generate_key())


@pytest.mark.parametrize(
    "change,error",
    [
        ({"consented": False}, "not consented"),
        ({"provenance": " "}, "provenance"),
        ({"candidate_id": "name@example.org"}, "pseudonym"),
        ({}, "duplicate consent"),
    ],
)
def test_consent_before_csv(store, metadata, tmp_path, change, error):
    record = calibration.ConsentRecord("p01", True, "2026-01-01", "Trial")
    with pytest.raises(ValueError, match=error):
        store.import_csv(
            tmp_path / "missing.csv",
            metadata=metadata,
            consents=[record, replace(record, **change)],
        )


def test_invalid_key_and_dataset_id(store, tmp_path):
    with pytest.raises(ValueError, match="key is invalid"):
        calibration.CalibrationStore(tmp_path / "invalid", key=b"bad")
    with pytest.raises(ValueError, match="dataset id"):
        store.dataset_path("../dataset")


@pytest.mark.parametrize(
    "fields,row,error",
    [
        ("item_id", "q1", "missing columns"),
        ("item_id,score,max_score,time_seconds", "", "no response rows"),
        ("item_id,score,max_score,time_seconds", " ,1,2,5", "blank item"),
        ("item_id,score,max_score,time_seconds", "q1,X,2,5", "non-numeric"),
        ("item_id,score,max_score,time_seconds", "q1,1,2,0", "invalid timing"),
        ("item_id,score,max_score,score", "q1,0,2,2", "duplicate column"),
        ("item_id,score,max_score", "q1,1,2,3", "column count"),
    ],
)
def test_bad_calibration_rows(tmp_path, metadata, fields, row, error):
    path = tmp_path / "trial.csv"
    path.write_text(
        f"candidate_id,specification_version,{fields}\n"
        + (f"p01,v1,{row}\n" if row else "")
    )
    with pytest.raises(ValueError, match=error):
        calibration._read_rows(path, metadata=metadata)


@pytest.mark.parametrize(
    "change,error",
    [({"dataset_id": "other"}, ValueError), ({"responses": None}, TypeError)],
)
def test_dataset_envelope_validation(store, change, error):
    identity = str(uuid4())
    data = {"schema_version": 1, "dataset_id": identity, "responses": [], **change}
    store.dataset_path(identity).write_bytes(
        store._cipher.encrypt(json.dumps(data).encode())
    )
    with pytest.raises(error):
        store._load(identity)


def test_dataset_link_is_not_followed(store, tmp_path):
    identity = str(uuid4())
    data = {"schema_version": 1, "dataset_id": identity, "responses": []}
    target = tmp_path / "other"
    target.write_bytes(store._cipher.encrypt(json.dumps(data).encode()))
    store.dataset_path(identity).symlink_to(target)
    with pytest.raises(OSError):
        store._load(identity)


def test_export_rejects_parent_entry(store, tmp_path):
    identity = str(uuid4())
    store.dataset_path(identity).write_bytes(b"fixture")
    with pytest.raises(ValueError, match="export filename"):
        store.export_encrypted(identity, tmp_path / "..")


def test_qualification_returns_independently_verified_report(store, monkeypatch):
    report = {"difficulty_independently_verified": True}
    monkeypatch.setattr(store, "aggregate", Mock(return_value=report))
    assert store.require_empirical_qualification(str(uuid4())) is report


@pytest.mark.parametrize(
    "role,count,error",
    [
        ("question-paper", 13, "Too many"),
        ("unknown", 3, "Unknown"),
        ("question-paper", 2, "at least three"),
    ],
)
def test_source_selection_rejected_before_open(tmp_path, role, count, error):
    with pytest.raises(ValueError, match=error):
        custom.inspect_custom_files([(role, tmp_path / "missing")] * count)


def test_invalid_source_roles(tmp_path):
    with pytest.raises(ValueError, match="Unknown"):
        custom.read_custom_source("unknown", tmp_path / "missing")
    with pytest.raises(ValueError, match="Unknown"):
        custom.build_custom_evidence([SimpleNamespace(role="unknown")])


def test_size_limit_and_file_changed_during_read(monkeypatch, tmp_path):
    source = tmp_path / "paper.pdf"
    source.write_bytes(b"PDF")
    with pytest.raises(ValueError, match="size limit"):
        custom.read_custom_source("syllabus", source, remaining=2)
    monkeypatch.setattr(
        custom.os, "fstat", lambda fd: SimpleNamespace(st_mode=0o100600, st_size=2)
    )
    with pytest.raises(ValueError, match="changed during import"):
        custom.read_custom_source("syllabus", source)


def annotation(value):
    return Mock(get_object=Mock(return_value=value))


@pytest.mark.parametrize(
    "entries",
    [
        None,
        [annotation(1)],
        [annotation({"/Kids": "invalid"})],
        [annotation({"/Kids": [annotation({})]})],
    ],
)
def test_malformed_or_oversized_annotations(monkeypatch, entries):
    monkeypatch.setattr(custom, "_MAX_ANNOTATIONS", 1)
    with pytest.raises(ValueError):
        custom._check_annotations(entries)


def test_repeated_annotation_and_unreadable_or_active_catalogue():
    repeated = annotation({})
    custom._check_annotations([repeated, repeated])
    for reader in (
        None,
        SimpleNamespace(root_object={"/Names": {"/JavaScript": []}}),
        SimpleNamespace(root_object={"/AcroForm": {"/Fields": [None]}}),
    ):
        with pytest.raises(ValueError):
            custom.require_passive_pdf(SimpleNamespace(reader=reader))


@pytest.mark.parametrize("width,height", [(0, 0), (0, 200), (200, float("nan"))])
def test_scan_refuses_invalid_dimensions_before_raster(width, height):
    page = Mock(rect=SimpleNamespace(width=width, height=height))
    page.get_pixmap.side_effect = AssertionError("unexpected raster")
    with pytest.raises(ValueError, match="page dimensions"):
        custom._scan_fingerprint([page])


def test_scan_refuses_oversized_raster():
    page = Mock(rect=SimpleNamespace(width=200, height=200))
    page.get_pixmap.return_value = SimpleNamespace(width=513, height=200)
    with pytest.raises(ValueError, match="scan dimensions"):
        custom._scan_fingerprint([page])


@pytest.fixture
def paper():
    return gen.build_paper2_blueprint(load_syllabus(), seed=42)


def test_bank_plan_mismatch(monkeypatch):
    monkeypatch.setitem(gen.TOPIC_QUESTION_BANK_PLANS, "4.2", ())
    with pytest.raises(ValueError, match="declared plan"):
        gen.build_topic_question_bank(load_syllabus(), topic_id="4.2", seed=42)


@pytest.mark.parametrize(
    "case,error",
    [
        ("style", "missing"),
        ("target", "standardisation"),
        ("missing", "source"),
        ("extra", "source"),
    ],
)
def test_paper_two_never_invents_or_combines_parts(paper, case, error):
    question = paper.questions[0]
    marks = (2, 2, 4)
    if case == "style":
        question.style_id = "unknown"
    elif case == "target":
        marks = (4, 4)
    elif case == "missing":
        question.parts.pop()
    else:
        question.parts.append(question.parts[-1])
    with pytest.raises(ValueError, match=error):
        gen._repartition_paper2_question(question, marks, random.Random(1))


def test_grouped_sql_contract_required(paper):
    question = next(q for q in paper.questions if q.style_id == "sql_normalisation")
    question.stimulus.sql_contract.intents.pop("2")
    with pytest.raises(ValueError, match="grouped SELECT"):
        gen._paper2_sql_task(question, (1, 1, 2, 6, 2), random.Random(1))


@pytest.mark.parametrize(
    "case,error",
    [
        ("duration", "positive marks"),
        ("parts", "part structure"),
        ("marks", "tariff"),
        ("prompt", "no prompt"),
    ],
)
def test_calibration_preconditions(paper, case, error):
    if case == "duration":
        paper.duration_minutes = 0
    elif case == "parts":
        paper.questions[0].parts.pop()
    elif case == "marks":
        paper.questions[0].parts[0].marks = 3
    else:
        paper.questions[0].parts[0].prompt = " "
    with pytest.raises(ValueError, match=error):
        objectives.calibrate_blueprint(paper)


def test_unknown_task_semantics_not_promoted():
    bank = gen.build_topic_question_bank(load_syllabus(), topic_id="4.2", seed=42)
    q = bank.questions[0]
    part = q.parts[0]
    part.task_operation = "retrieve"
    part.prompt = "Explain this code."
    assert objectives._reference_task_contract(q, part) is None


@pytest.mark.parametrize("marks", [2, 5, 10])
def test_declared_bank_levels_must_fit_tariff(marks):
    bank = gen.build_topic_question_bank(load_syllabus(), topic_id="4.10", seed=42)
    part = bank.questions[0].parts[0]
    bank.total_marks += marks - part.marks
    part.marks = marks
    part.assessment_objectives = {"AO2": marks}
    part.marking.levels = ["declared"]
    if marks < 5:
        with pytest.raises(ValueError, match="levels"):
            objectives.calibrate_blueprint(bank)
    else:
        objectives.calibrate_blueprint(bank)
        assert part.marking.levels[0].startswith(
            "Level 4 (8–10)" if marks == 10 else "Level 3 (5–5)"
        )


@pytest.fixture(scope="module")
def paper_one(tmp_path_factory):
    path = tmp_path_factory.mktemp("cs-admission") / "paper.pdf"
    blueprint, _ = gen.build_paper1_blueprint(load_syllabus(), seed=42)
    render_pdf.render_question_paper(blueprint, path)
    return blueprint, path


@pytest.mark.parametrize(
    "problem,error",
    [
        ("budget", "public-content budget"),
        ("unsupported", "no adapter"),
        ("missing", "Skeleton Program"),
        ("unequal", "Skeleton Program"),
    ],
)
def test_required_skeleton_and_source_budget(
    problem, error, paper_one, tmp_path, monkeypatch
):
    blueprint, path = paper_one
    raw = blueprint.model_dump(mode="json")
    questions = raw["questions"]
    if problem == "budget":
        monkeypatch.setattr(content, "_MAX_SOURCE_CHARACTERS", 10)
    elif problem == "unsupported":
        questions[2]["stimulus"]["kind"] = "unknown"
    elif problem == "missing":
        for question in questions[-2:]:
            question["stimulus"] = None
    else:
        questions[-1]["stimulus"]["title"] = "different"
    items = _extract_items(raw, subject="computer_science", paper_number="1")
    package = tmp_path / "assessment.json"
    package.write_text(
        json.dumps(
            dict(subject="computer_science", paper="1", blueprint=raw, items=items)
        )
    )
    with pytest.raises(LayoutConformanceError, match=error):
        content._checked_blueprint(path, package)


@pytest.mark.parametrize(
    "problem,error",
    [
        ("pages", "page budget"),
        ("cover", "cover identity"),
        ("owner", "unassessed printed owner"),
    ],
)
def test_printed_paper_identity(problem, error, paper_one, tmp_path):
    blueprint, _ = paper_one
    path = tmp_path / "identity.pdf"
    canvas = Canvas(str(path), pagesize=(595.32, 841.92))
    canvas.drawString(
        100,
        700,
        "Incorrect" if problem == "cover" else "7517/1 Paper 1 COMPUTER SCIENCE 100",
    )
    canvas.showPage()
    if problem != "pages":
        canvas.drawString(55, 680, "9")
        canvas.drawString(72, 680, "9")
        canvas.showPage()
    canvas.save()
    with pytest.raises(LayoutConformanceError, match=error):
        content._read_printed_paper(path, blueprint, {1: ["example"]})


@pytest.fixture(scope="module")
def printed(paper_one):
    blueprint, path = paper_one
    sources = {
        q.number: [
            content._normalise(q.stem),
            *[content._normalise(p.prompt) for p in q.parts],
        ]
        for q in blueprint.questions
    }
    return content._read_printed_paper(path, blueprint, sources)


@pytest.mark.parametrize(
    "problem,error",
    [
        ("owner", "missing or duplicated"),
        ("end", "end marker"),
        ("section", "section headings"),
        ("time", "section timing"),
        ("order", "omits/truncates source prompt"),
        ("code", "undeclared code"),
        ("title", "material title"),
    ],
)
def test_printed_source_reconciliation(problem, error, paper_one, printed, monkeypatch):
    from copy import deepcopy

    blueprint, path = paper_one
    paper = deepcopy(printed)
    title, timing = next(iter(render_pdf.PAPER1_SECTIONS.values()))
    if problem == "owner":
        paper.starts.pop()
    elif problem == "end":
        paper.body_text.append("END OF QUESTIONS")
    elif problem == "section":
        paper.body_text[0] += title
    elif problem == "time":
        paper.body_text[0] += timing
    elif problem == "order":
        question = blueprint.questions[0]
        paper.printed[1] = [
            question.stem,
            *[part.prompt for part in reversed(question.parts)],
        ]
    elif problem == "code":
        paper.code[1] = ["undeclared"]
    else:
        heading = blueprint.questions[2].stimulus.title
        paper.printed[3] = [line.replace(heading, "") for line in paper.printed[3]]
    monkeypatch.setattr(
        content, "_checked_blueprint", lambda *_: (blueprint, len(paper.parts))
    )
    monkeypatch.setattr(content, "_read_printed_paper", lambda *_: paper)
    with pytest.raises(LayoutConformanceError, match=error):
        content.verify_cs_paper1_questions(path, None, 24)


def test_bank_uses_reviewed_objective_plan_when_allocation_missing():
    bank = gen.build_topic_question_bank(load_syllabus(), topic_id="4.10", seed=42)
    question = next(q for q in bank.questions if q.style_id == "erd_keys")
    for part in question.parts:
        part.assessment_objectives.clear()
    objectives.calibrate_blueprint(bank)
    assert [part.assessment_objectives for part in question.parts] == [{"AO2": 2}] * 4
