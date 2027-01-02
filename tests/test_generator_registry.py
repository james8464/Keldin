from __future__ import annotations

import importlib
import json
import sys
from dataclasses import FrozenInstanceError
from typing import Any

import pytest

from Backend.Core.generator_registry import (
    REGISTRY_PATH,
    _capability,
    _paper_qualification,
    generator_capabilities,
    generator_capability,
    generator_subjects,
)
from Backend.Core.paths import REPO_ROOT


def test_registry_is_the_canonical_backend_subject_list() -> None:
    payload = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    advertised = [
        family["backend_subject"]
        for family in payload["families"]
        if family["advertised"]
    ]

    assert payload["schema_version"] == 5
    assert generator_subjects() == tuple(advertised)
    assert set(generator_capabilities()) == set(advertised)


def test_aqa_business_labels_identify_the_outgoing_specification() -> None:
    payload = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    business = next(
        family for family in payload["families"] if family["id"] == "aqa/business"
    )

    assert [paper["detail"] for paper in business["papers"]] == [
        f"Business {number} · 7132 · Exams through 2027" for number in (1, 2, 3)
    ]


@pytest.mark.parametrize(
    "blocked", [None, ["ollama", "ollama"], ["apple_intelligence"], ["deepseek"]]
)
def test_registry_refuses_malformed_paper_provider_restrictions(blocked) -> None:
    payload = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    family = next(item for item in payload["families"] if item["id"] == "aqa/economics")
    family["supported_providers"] = ["ollama"]
    family["papers"][0]["blocked_live_providers"] = blocked
    with pytest.raises(ValueError, match="invalid blocked providers"):
        _capability(family)


def test_registry_migrates_legacy_gates_without_false_empirical_readiness() -> None:
    readiness = _paper_qualification(
        {
            "gates": {
                "release": True,
                "visual": True,
                "difficulty": False,
            }
        }
    )

    assert readiness.engineering_validated is True
    assert readiness.visually_calibrated is True
    assert readiness.empirically_calibrated is False


@pytest.mark.parametrize(
    "engineering", ["passed", "failed", "not_run", "not_applicable"]
)
@pytest.mark.parametrize("visual", ["passed", "failed", "not_run", "not_applicable"])
@pytest.mark.parametrize("empirical", ["passed", "failed", "not_run", "not_applicable"])
def test_registry_distinguishes_completed_review_from_inapplicable_prerequisites(
    engineering: str, visual: str, empirical: str
) -> None:
    states = {"engineering": engineering, "visual": visual, "empirical": empirical}
    readiness = _paper_qualification(
        {
            "qualification": {
                name: {"state": state, "evidence": [f"evidence/{name}.md"]}
                for name, state in states.items()
            }
        }
    )

    engineering_satisfied = engineering in {"passed", "not_applicable"}
    visual_satisfied = visual in {"passed", "not_applicable"}
    assert readiness.engineering_validated is (engineering == "passed")
    assert readiness.visually_calibrated is (
        visual == "passed" and engineering_satisfied
    )
    assert readiness.empirically_calibrated is (
        empirical == "passed" and engineering_satisfied and visual_satisfied
    )
    assert readiness.evidence_by_level == {
        name: (f"evidence/{name}.md",) for name in states
    }


def test_schema_v3_family_metadata_migrates_deterministically() -> None:
    payload = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    legacy = dict(payload["families"][0])
    for field in (
        "manifest_version",
        "subject_plugin",
        "board_profile",
        "specification_version",
        "blueprint_version",
    ):
        legacy.pop(field)

    capability = _capability(legacy)

    assert capability.manifest_version == 1
    assert capability.subject_plugin == "accounting"
    assert capability.board_profile == "aqa"
    assert capability.specification_version == "legacy-registry-v3"
    assert capability.blueprint_version == "legacy-registry-v3"
    assert capability.entry_point_contract == "keywords-v1"


@pytest.mark.parametrize("contract", [True, None, "request-v2"])
def test_unrecognised_entry_point_contract_is_rejected(contract: object) -> None:
    payload = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    family = payload["families"][0] | {"entry_point_contract": contract}

    with pytest.raises(ValueError, match="unsupported generator entry-point contract"):
        _capability(family)


def test_every_current_paper_has_truthful_qualification_levels() -> None:
    readiness = {
        (capability.id, paper): capability.paper_for(paper).qualification
        for capability in generator_capabilities().values()
        for paper in capability.papers
    }

    assert len(readiness) == 21
    assert all(value.engineering_validated for value in readiness.values())
    assert all(not value.empirically_calibrated for value in readiness.values())
    assert all(
        value.visually_calibrated
        for (_family, paper), value in readiness.items()
        if not paper.startswith("bank-")
    )
    assert all(
        not value.visually_calibrated
        for (_family, paper), value in readiness.items()
        if paper.startswith("bank-")
    )


def test_every_advertised_generator_creates_unique_ai_content() -> None:
    for capability in generator_capabilities().values():
        assert capability.uses_ai
        assert capability.reference_demand_profile == "reference-demand-profiles.json"
        assert set(capability.supported_providers) == {
            "ollama",
            "openai",
            "anthropic",
            "apple",
            "apple_intelligence",
        }


def test_every_paper_declares_complete_output_roles() -> None:
    for capability in generator_capabilities().values():
        for paper in capability.papers:
            roles = capability.paper_for(paper).output_roles
            assert "question_paper" in roles
            assert "mark_scheme" in roles
            assert "assessment_package" in roles
            assert len(roles) == len(set(roles))


def test_cached_paper_contract_cannot_be_changed_between_jobs() -> None:
    def setitem(mapping: Any, key: str, value: object) -> None:
        mapping[key] = value

    families = generator_capabilities()
    capability = next(iter(families.values()))
    paper_id = capability.papers[0]
    paper = capability.paper_for(paper_id)

    with pytest.raises(TypeError):
        setitem(families, capability.backend_subject, None)
    with pytest.raises(TypeError):
        setitem(capability.paper_contracts, paper_id, None)
    attribute = "output_roles"
    with pytest.raises(FrozenInstanceError):
        setattr(paper, attribute, ())
    with pytest.raises(TypeError):
        setitem(paper.gates, "release", False)
    with pytest.raises(TypeError):
        setitem(paper.qualification.evidence_by_level, "engineering", ())

    assert generator_capability(capability.backend_subject).paper_for(paper_id) is paper


@pytest.mark.parametrize(
    ("problem", "message"),
    [
        ("duplicate-paper", "duplicate paper"),
        ("extra-output", "match paper records"),
        ("missing-output", "match paper records"),
        ("duplicate-role", "invalid output roles"),
        ("truthy-gate", "boolean gate"),
    ],
)
def test_family_rejects_inconsistent_paper_contract(problem, message) -> None:
    payload = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    raw = next(family for family in payload["families"] if family["advertised"])
    paper = raw["papers"][0]
    roles = raw["outputs_by_paper"]
    if problem == "duplicate-paper":
        raw["papers"].append(paper)
        raw["declared_papers"].append(paper["id"])
    elif problem == "extra-output":
        roles["not-a-paper"] = roles[paper["id"]]
    elif problem == "missing-output":
        roles.pop(paper["id"])
    elif problem == "duplicate-role":
        roles[paper["id"]].append(roles[paper["id"]][0])
    elif problem == "truthy-gate":
        paper["checks"]["release"] = "false"

    with pytest.raises(ValueError, match=message):
        _capability(raw)


def test_checkpoint_namespace_is_declared_by_the_family() -> None:
    policies = {
        family.backend_subject: family.checkpoint_namespace
        for family in generator_capabilities().values()
        if family.checkpoint_namespace is not None
    }
    assert set(policies) == {
        "accounting_aqa",
        "business_aqa",
        "computer_science",
        "computer_science_ocr",
        "economics",
        "economics_aqa",
        "economics_ocr",
    }
    accounting = policies["accounting_aqa"]
    assert accounting.identity_key == "aqa_accounting_source_binding_version"
    assert accounting.version == "aqa-accounting-citations-v6"
    business = policies["business_aqa"]
    assert business.identity_key == "aqa_business_source_binding_version"
    assert business.version == "aqa-business-forecast-v12"
    policy = policies["economics"]
    assert policy.identity_key == "economics_source_binding_version"
    assert policy.version == "edexcel-source-checks-v10"
    aqa_economics = policies["economics_aqa"]
    assert aqa_economics.identity_key == "aqa_economics_source_binding_version"
    assert aqa_economics.version == "aqa-economics-diagram-review-v11"
    ocr_economics = policies["economics_ocr"]
    assert ocr_economics.identity_key == "ocr_economics_extract_source_binding_version"
    assert ocr_economics.version == "ocr-economics-diagram-credit-v11"
    ocr_science = policies["computer_science_ocr"]
    assert ocr_science.identity_key == "ocr_cs_source_binding_version"
    assert ocr_science.version == "ocr-cs-recall-v9"
    science = policies["computer_science"]
    assert science.identity_key == "aqa_cs_source_binding_version"
    assert science.version == "aqa-cs-weighted-trace-v3"


@pytest.mark.parametrize(
    "namespace",
    [
        {},
        {"identity_key": "paper", "version": "v2"},
        {"identity_key": "example_source_version", "version": "../v2"},
    ],
)
def test_family_checkpoint_namespace_refuses_invalid_metadata(namespace):
    payload = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    raw = next(family for family in payload["families"] if family["advertised"])
    raw["checkpoint_namespace"] = namespace
    with pytest.raises(ValueError, match="checkpoint namespace"):
        _capability(raw)


def test_every_entry_point_and_declared_resource_is_loadable() -> None:
    for capability in generator_capabilities().values():
        generator_root = REPO_ROOT / "Resources" / capability.python_path
        syllabus = REPO_ROOT / "Resources" / capability.syllabus_path
        assert generator_root.is_dir()
        assert syllabus.is_file()
        sys.path.insert(0, str(generator_root))
        try:
            module_name, function_name = capability.entry_point.split(":", 1)
            function = getattr(importlib.import_module(module_name), function_name)
            assert callable(function)
        finally:
            sys.path.remove(str(generator_root))


def test_backend_bundle_script_is_registry_driven() -> None:
    script = (REPO_ROOT / "macOS" / "scripts" / "build_backend.sh").read_text()
    assert "generator_capabilities" in script
    assert "--hidden-import" in script
    assert "bundle-check" in script
    for capability in generator_capabilities().values():
        assert f"--collect-submodules {capability.package}" not in script


def test_backend_bundle_includes_declarative_profile_resources() -> None:
    script = (REPO_ROOT / "macOS" / "scripts" / "build_backend.sh").read_text()

    assert "generator-capability.schema.json" in script
    assert "empirical-calibration-policy.json" in script
    assert "reference-demand-profiles.json" in script
    assert (
        '--add-data "$ROOT_DIR/Resources/level-of-response-policies.json:Resources"'
        in script
    )
    assert "Resources/board-profiles:Resources/board-profiles" in script


def test_backend_collects_pdfium_without_the_test_reader() -> None:
    script = (REPO_ROOT / "macOS" / "scripts" / "build_backend.sh").read_text()
    assert "--collect-all pypdfium2_raw" in script
    assert "--exclude-module pymupdf" in script
    assert "--exclude-module fitz" in script


def test_backend_bundle_does_not_ship_archived_french_correction_source() -> None:
    script = (REPO_ROOT / "macOS" / "scripts" / "build_backend.sh").read_text()
    assert ":Backend/Core/france" not in script
    assert ":Resources/france" not in script


def test_build_and_test_use_the_same_qualified_pdf_engine() -> None:
    for filename in ("requirements-build.txt", "requirements-test.txt"):
        packages = (REPO_ROOT / filename).read_text().splitlines()
        assert {
            "pypdf==7.4.2",
            "pypdfium2==5.15.2",
            "pdfplumber==0.11.11",
            "pdfminer.six==20260107",
        } <= set(packages)
        if filename == "requirements-build.txt":
            assert not any(
                package.lower().startswith("pymupdf") for package in packages
            )


def test_build_and_test_declare_the_material_serialization_dependency_floor() -> None:
    # Field(exclude_if=...) preserves historical records only on Pydantic 2.12+.
    for filename in ("requirements-build.txt", "requirements-test.txt"):
        assert "pydantic>=2.12,<3" in (REPO_ROOT / filename).read_text().splitlines()
