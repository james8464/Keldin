from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from Backend.Core.generator_entry_points import (
    FamilyGenerationRequest,
    load_generator_entry_point,
)
from Backend.Core.paths import REPO_ROOT
from tools.scaffold_generator_family import ScaffoldRequest, scaffold_family
from tools.validate_generator_migration import MigrationValidator


def test_all_current_families_pass_declarative_migration_validation() -> None:
    validator = MigrationValidator(REPO_ROOT)

    reports = validator.validate_all()

    expected_ids = {
        capability["id"] for capability in validator.advertised_capabilities()
    }
    assert expected_ids
    assert {report.family_id for report in reports} == expected_ids
    assert len(reports) == len(expected_ids)
    assert all(report.passed for report in reports), {
        report.family_id: [issue.code for issue in report.issues]
        for report in reports
        if report.issues
    }

    for capability in validator.advertised_capabilities():
        source = validator.entry_point_source(capability)
        assert "Backend.Core.family_adapter" in source
        assert "HostedLLMClient" not in source
        assert "AssessmentCheckpointStore" not in source
        assert "render_pdf_atomically" not in source


def test_broken_fixture_reports_every_onboarding_surface(tmp_path: Path) -> None:
    resources = tmp_path / "Resources"
    family = resources / "example" / "missing-board"
    (family / "generator").mkdir(parents=True)
    (resources / "generator-registry.json").write_text(
        json.dumps(
            {
                "schema_version": 4,
                "qualification": "a-level",
                "families": [
                    {
                        "manifest_version": 1,
                        "id": "missing-board/example",
                        "board": "missing-board",
                        "subject": "example",
                        "app_subject": "example",
                        "app_board": "missing-board",
                        "backend_subject": "example_missing",
                        "resource_path": "example/missing-board",
                        "python_path": "example/missing-board/generator",
                        "package": "examplegen",
                        "entry_point": "examplegen.cli:generate_package",
                        "syllabus_path": "example/missing-board/generator/data/syllabus.json",
                        "subject_plugin": "missing-plugin",
                        "board_profile": "missing-profile",
                        "specification_version": "test",
                        "blueprint_version": "test",
                        "content_mode": "ai-assisted",
                        "supported_providers": ["ollama"],
                        "advertised": True,
                        "declared_papers": ["1"],
                        "outputs_by_paper": {"1": ["question_paper"]},
                        "papers": [],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    report = MigrationValidator(tmp_path).validate(family)

    codes = {issue.code for issue in report.issues}
    assert {
        "schema",
        "catalog",
        "package",
        "paper-mapping",
        "syllabus",
        "blueprint",
        "subject-plugin",
        "output-role",
        "layout-profile",
        "fidelity-threshold",
        "matrix",
        "packaging",
        "swift-decoding",
        "backend-dispatch",
    } <= codes


def test_scaffold_emits_complete_unadvertised_family_and_refuses_overwrite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    request = ScaffoldRequest(
        subject="geology",
        board="aqa",
        papers=("1", "2"),
        destination=tmp_path,
    )

    root = scaffold_family(request)

    assert (root / "generator" / "capability.json").is_file()
    assert (root / "generator" / "data" / "syllabus.json").is_file()
    assert (root / "generator" / "geologyaqagen" / "cli.py").is_file()
    assert (root / "generator" / "tests" / "test_preview.py").is_file()
    payload = json.loads((root / "generator" / "capability.json").read_text())
    assert payload["advertised"] is False
    assert payload["declared_papers"] == ["1", "2"]
    assert payload["entry_point_contract"] == "request-v1"

    output = tmp_path / "export"
    generation = FamilyGenerationRequest(
        paper="1",
        syllabus_path=tmp_path / payload["syllabus_path"],
        output_dir=output,
        seed=1,
        model="preview-only",
        ollama_url="http://localhost:11434",
        dry_run=True,
    )
    monkeypatch.syspath_prepend(str(root / "generator"))
    try:
        entry_point = load_generator_entry_point(
            root / "generator", payload["entry_point"]
        )
        with pytest.raises(RuntimeError, match=r"Paper 1.*not qualified"):
            entry_point(generation)
        assert not output.exists()
    finally:
        for module in (payload["package"], f"{payload['package']}.cli"):
            sys.modules.pop(module, None)

    with pytest.raises(FileExistsError, match="already exists"):
        scaffold_family(request)


def test_migration_requires_one_target_and_confines_module_paths(tmp_path):
    from tools.validate_generator_migration import build_parser

    parser = build_parser()
    for argv in ([], ["--all", "family"]):
        with pytest.raises(SystemExit) as failure:
            parser.parse_args(argv)
        assert failure.value.code == 2
    assert parser.parse_args(["--all"]).all
    assert parser.parse_args(["family"]).family == Path("family")
    validator = MigrationValidator(tmp_path)
    with pytest.raises(ValueError, match="under Resources"):
        validator.entry_point_source(
            {"python_path": "../outside", "entry_point": "mod:run"}
        )
