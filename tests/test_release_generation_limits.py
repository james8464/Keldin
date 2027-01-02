"""Guard generation staging and the PDF release criteria at their boundaries."""

from argparse import Namespace
from collections import Counter
from contextlib import nullcontext
from dataclasses import replace
from unittest.mock import Mock

import pytest
from PIL import Image
from reportlab.pdfgen.canvas import Canvas

from Backend.Core import generation as jobs
from Backend.Core import pdf_validation as pdf

Rect = pdf.pdf_engine.Rect


@pytest.fixture
def job(tmp_path):
    return Namespace(
        subject="computer_science",
        paper="2",
        provider="ollama",
        model="local",
        api_key="",
        dry_run=False,
        seed=42,
        output=str(tmp_path),
        notes="",
        ollama_url="http://localhost:11434",
    )


@pytest.fixture
def capability(job):
    return jobs.generator_capability(job.subject)


@pytest.mark.parametrize(
    "field,value,error",
    [
        ("paper", "0", "does not support"),
        ("provider", "missing", "not supported"),
        ("model", "", "Choose a model"),
        ("provider", "anthropic", "Anthropic API key"),
        ("provider", "openai", "OpenAI API key"),
    ],
)
def test_reject_incomplete_requests(job, capability, field, value, error):
    setattr(job, field, value)
    assert error in jobs._validate_request(job, capability)


@pytest.mark.parametrize("stage", [True, False])
def test_unwritable_output_never_dispatches(job, stage, monkeypatch):
    emit = Mock()
    monkeypatch.setattr(jobs, "emit", emit)
    action = "mkdtemp" if stage else "TemporaryFile"
    monkeypatch.setattr(
        jobs.tempfile, action, Mock(side_effect=PermissionError("Denied"))
    )
    assert jobs.handle_generate(job) == 2
    assert emit.call_args.kwargs["code"] == "output_unusable"


def test_cancel_deterministic_job_removes_staging(
    job, capability, tmp_path, monkeypatch
):
    monkeypatch.setattr(
        jobs,
        "generator_capability",
        lambda _: replace(capability, content_mode="deterministic"),
    )

    def cancel(*args, **kwargs):
        jobs._cancel_generation(15, None)

    monkeypatch.setattr(jobs, "_invoke_plugin", cancel)
    assert jobs.handle_generate(job) == 130
    assert not list(tmp_path.glob(".keldin-computer_science-*"))


def test_deterministic_generator_must_return_paths(
    job, capability, tmp_path, monkeypatch
):
    monkeypatch.setattr(jobs, "load_generator_entry_point", Mock())
    monkeypatch.setattr(
        jobs, "bind_generator_entry_point", Mock(return_value=lambda: [])
    )
    with pytest.raises(TypeError, match="document paths"):
        jobs._invoke_plugin(
            replace(capability, content_mode="deterministic"),
            job,
            tmp_path,
            checkpoint_path=tmp_path / "checkpoint.json",
        )


@pytest.fixture
def staged(tmp_path, capability, job):
    stage = tmp_path / "staging"
    stage.mkdir()
    paths = {
        role: stage / (role + (".json" if role == "assessment_package" else ".pdf"))
        for role in capability.paper_for(job.paper).output_roles
    }
    for path in paths.values():
        path.touch()
    return dict(
        args=job,
        capability=capability,
        staging_dir=stage,
        output_dir=tmp_path,
        paths=paths,
    )


@pytest.mark.parametrize(
    "fault,error",
    [
        ("roles", "produced roles"),
        ("missing", "do not exist"),
        ("outside", "outside its transaction"),
        ("package", "did not return an assessment package"),
    ],
)
def test_staging_contract(staged, capability, fault, error):
    paths = staged["paths"]
    if fault == "roles":
        paths.pop("mark_scheme")
    elif fault == "missing":
        paths["question_paper"].unlink()
    elif fault == "outside":
        paths["question_paper"] = paths["question_paper"].rename(
            staged["output_dir"] / "outside.pdf"
        )
    else:
        paths.pop("assessment_package")
        paper = replace(capability.paper_for("2"), output_roles=tuple(paths))
        staged["capability"] = replace(capability, paper_contracts={"2": paper})
    with pytest.raises(RuntimeError, match=error):
        jobs.finalize_generated_documents(**staged)


def test_preview_presentation_attached_to_each_pdf(staged, job, monkeypatch):
    job.dry_run = True
    for name in (
        "validate_assessment_package",
        "validate_pdf_for_release",
    ):
        monkeypatch.setattr(jobs, name, lambda *args, **kwargs: {})
    roles = ("question_paper", "mark_scheme")
    pagination = {role: {"pages": i} for i, role in enumerate(roles, 1)}
    monkeypatch.setattr(
        jobs, "conform_generated_documents", Mock(return_value=pagination)
    )
    monkeypatch.setattr(
        jobs, "validate_preview_pdf", lambda path: {"checked": path.name}
    )
    manifest = Mock(return_value=staged["staging_dir"] / "manifest.json")
    monkeypatch.setattr(jobs, "_write_package_manifest", manifest)
    monkeypatch.setattr(jobs, "publish_new_document_set", Mock())
    jobs.finalize_generated_documents(**staged)
    assert manifest.call_args.kwargs["pdf_validation"] == {
        role: {
            "presentation": {"checked": role + ".pdf"},
            "pagination_policy": pagination[role],
        }
        for role in roles
    }


@pytest.mark.parametrize("revision", ["a" * 40, ""])
def test_development_provenance_strips_git_output(revision, tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    monkeypatch.setattr(jobs, "REPO_ROOT", tmp_path)
    git = Mock(return_value=Mock(stdout=f"{revision}\n"))
    monkeypatch.setattr(jobs.subprocess, "run", git)

    assert jobs._repository_commit() == (revision or None)
    assert git.call_args.kwargs["cwd"] == tmp_path


def test_provenance_without_tool_or_generator_metadata(
    capability, tmp_path, monkeypatch
):
    monkeypatch.setattr(jobs, "REPO_ROOT", tmp_path)
    (tmp_path / ".git").mkdir()
    monkeypatch.setattr(
        jobs.subprocess, "run", Mock(side_effect=OSError("Unavailable"))
    )
    assert jobs._repository_commit() is None
    assert jobs._generator_version(capability) is None


def test_empty_evidence_and_asymmetric_comparison():
    scores = pdf.compare_page_evidence(
        {}, {"mark_positions": [(0.2, 0.5)], "minimum_rule_width": 0.1}
    )
    assert scores["font_identity"] == 1
    assert scores["minimum_rule_width"] == scores["mark_box_placement"] == 0
    assert pdf._contrast_against_white(0) == 21
    assert pdf._contrast_against_white(0xFFFFFF) == 1
    assert pdf._text_occupancy([], Rect(0, 0, 0, 0)) == 0
    assert not pdf._is_decorative_bleed(Rect(0, 0, 0, 0), Rect(0, 0, 100, 100))
    assert pdf._font_embedding(Mock(), 0, "ttf") == (False, None)


def test_empty_text_and_nontext_evidence():
    page = Mock(number=0, cropbox=Rect(0, 0, 200, 200))
    page.get_text.side_effect = [
        {
            "blocks": [
                {"type": 1, "bbox": (20, 20, 60, 60)},
                {"type": 1, "bbox": (0, 0, 200, 200)},
            ]
        },
        [],
    ]
    page.get_texttrace.return_value = [{"type": 3}]
    page.get_image_info.return_value = [
        {"bbox": (20, 20, 60, 60), "width": 100, "height": 100}
    ]
    page.get_drawings.return_value = []
    metrics = pdf._page_print_evidence(page, margin_points=10, maximum_glyphs=0)
    assert metrics["content_box"] == (20, 20, 60, 60)
    assert metrics["glyph_count"] == 0


@pytest.mark.parametrize(
    "change,error",
    [
        ({"text": "\ufffd"}, "replacement character"),
        ({"size": float("inf")}, "non-finite font size"),
        ({"size": 4.5}, "illegibly small"),
        ({"bbox": (-3, 10, 50, 30)}, "outside the page box"),
    ],
)
def test_release_text_filters_whitespace_then_rejects_invalid_spans(change, error):
    page = Mock()
    spans = [
        {"text": " "},
        {"text": "Example", "size": 10, "bbox": (10, 10, 50, 30), **change},
    ]
    page.get_text.return_value = {"blocks": [{"lines": [{"spans": spans}]}]}
    with pytest.raises(ValueError, match=error):
        pdf._release_text_spans(
            page, Rect(0, 0, 200, 200), "fixture", Counter(), Counter()
        )


@pytest.mark.parametrize(
    "problem,error",
    [
        ("empty", "contains no pages"),
        ("box", "invalid page box"),
        ("annotation", "contains an annotation"),
        ("font", "uncontrolled font"),
    ],
)
def test_release_document_checks(tmp_path, monkeypatch, problem, error):
    page = Mock(
        rect=Rect(0, 0, 0 if problem == "box" else 200, 200),
        cropbox=Rect(0, 0, 200, 200),
        first_annot=object() if problem == "annotation" else None,
    )
    page.get_text.return_value = {
        "blocks": [
            {
                "lines": [
                    {
                        "spans": [
                            {
                                "text": "A full page",
                                "font": "Uncontrolled",
                                "size": 12,
                                "bbox": (10, 10, 120, 24),
                            }
                        ]
                    }
                ]
            }
        ]
    }
    page.widgets.return_value = []
    page.get_image_info.return_value = []
    page.get_bboxlog.return_value = []
    monkeypatch.setattr(pdf, "_page_has_visible_marks", lambda page: True)
    document = Mock(
        metadata={"title": "Test"}, page_count=0 if problem == "empty" else 1
    )
    document.__iter__ = Mock(return_value=iter([page]))

    monkeypatch.setattr(pdf.pdf_engine, "open", lambda path: nullcontext(document))
    with pytest.raises(ValueError, match=error):
        pdf.validate_pdf_for_release(tmp_path / "paper.pdf", subject="computer_science")


def test_image_inside_printer_margin_is_unsafe_and_low_dpi(tmp_path):
    image = tmp_path / "diagram.png"
    Image.new("RGB", (48, 48), "black").save(image)
    path = tmp_path / "paper.pdf"
    canvas = Canvas(str(path), pagesize=(200, 200))
    canvas.setTitle("Image evidence")
    canvas.drawImage(str(image), 2, 50, width=72, height=72)
    canvas.save()
    with pytest.raises(ValueError, match="below 150 DPI"):
        pdf.validate_pdf_for_release(path, subject="computer_science")
    page = pdf.extract_pdf_evidence(path)["pages"][0]
    assert page["safe_print"] is False
    assert page["content_box"] == (2, 78, 74, 150)


def test_full_page_background_does_not_expand_content_box(tmp_path):
    image = tmp_path / "background.png"
    Image.new("RGB", (200, 200), "grey").save(image)
    path = tmp_path / "background.pdf"
    canvas = Canvas(str(path), pagesize=(200, 200))
    canvas.drawImage(str(image), 0, 0, width=200, height=200)
    canvas.save()
    page = pdf.extract_pdf_evidence(path)["pages"][0]
    assert page["content_box"] is None
    assert page["safe_print"] is True


@pytest.mark.parametrize(
    "profiles,error",
    [
        ({}, "no typography profile"),
        (
            {("aqa", "computer-science"): {"fonts": [{"family": "Arial", "size": 10}]}},
            "board size",
        ),
    ],
)
def test_question_paper_profile_is_required(monkeypatch, profiles, error):
    monkeypatch.setattr(pdf, "_layout_profiles", lambda: profiles)
    with pytest.raises(ValueError, match=error):
        pdf._validate_typography_profile(
            subject="computer_science",
            role="question_paper",
            font_characters=Counter({"Arial": 30}),
            font_sizes=Counter({6: 30}),
            filename="paper.pdf",
        )


def test_profile_schema_must_be_supported(monkeypatch):
    monkeypatch.setattr(pdf, "read_json", lambda path: {"schema_version": 0})
    with pytest.raises(ValueError, match="unsupported layout profile"):
        pdf._layout_profiles.__wrapped__()


def test_symlinked_artifacts_refused_before_validation(staged, monkeypatch):
    package = staged["paths"]["assessment_package"]
    target = package.rename(staged["output_dir"] / "other.json")
    package.symlink_to(target)
    validate = Mock()
    monkeypatch.setattr(jobs, "validate_assessment_package", validate)
    with pytest.raises(RuntimeError, match="outside its transaction"):
        jobs.finalize_generated_documents(**staged)
    validate.assert_not_called()


@pytest.mark.parametrize("symlink", [False, True])
def test_manifest_cannot_overwrite_another_file(staged, job, capability, symlink):
    path = staged["staging_dir"] / "computer-science-paper-2-package.json"
    target = staged["output_dir"] / "other.json" if symlink else path
    target.write_bytes(b"preserve")
    if symlink:
        path.symlink_to(target)
    with pytest.raises(FileExistsError):
        jobs._write_package_manifest(
            args=job,
            capability=capability,
            paper=capability.paper_for("2"),
            staging_dir=staged["staging_dir"],
            paths=staged["paths"],
            pdf_validation={},
            assessment_validation={},
            novelty_validation={},
        )
    assert target.read_bytes() == b"preserve"
