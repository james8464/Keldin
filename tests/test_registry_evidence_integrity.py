"""Ensure the CLI, registry and reference records agree on supported routes."""

import hashlib
import runpy
import sys
from argparse import Namespace
from unittest.mock import Mock

import pytest

from Backend.Core import cli
from Backend.Core import generator_registry as registry
from Backend.Core import reference_evidence as evidence
from Backend.Core.json_io import read_json
from Backend.Core.ollama_admission import ResourceAdmissionError


@pytest.fixture
def family():
    return next(
        f
        for f in read_json(registry.REGISTRY_PATH)["families"]
        if f["backend_subject"] == "computer_science"
    )


@pytest.mark.parametrize("version", [2, 3, 4, 5])
def test_versioned_registry_and_legacy_defaults(family, version, monkeypatch):
    for name in ("manifest_version", "specification_version", "blueprint_version"):
        family.pop(name)
    monkeypatch.setattr(
        registry,
        "read_json",
        lambda _: {"schema_version": version, "families": [family]},
    )
    capability = registry.generator_capabilities.__wrapped__()["computer_science"]
    assert capability.manifest_version == 1
    assert (
        capability.blueprint_version
        == capability.specification_version
        == "legacy-registry-v3"
    )
    with pytest.raises(ValueError, match="does not support paper"):
        capability.paper_for("undefined")


@pytest.mark.parametrize("version", [0, 2.0, "3", True])
def test_registry_version_must_be_supported_integer(monkeypatch, version):
    monkeypatch.setattr(registry, "read_json", lambda _: {"schema_version": version})
    with pytest.raises(ValueError, match="unsupported generator registry"):
        registry.generator_capabilities.__wrapped__()


@pytest.mark.parametrize(
    "problem,error",
    [
        ("duplicate", "duplicate backend"),
        ("empty", "no advertised"),
        ("string", "advertised"),
    ],
)
def test_registry_requires_unambiguous_advertised_families(
    monkeypatch, family, problem, error
):
    families = (
        [family] * 2
        if problem == "duplicate"
        else []
        if problem == "empty"
        else [{**family, "advertised": "false"}]
    )
    monkeypatch.setattr(
        registry, "read_json", lambda _: {"schema_version": 5, "families": families}
    )
    with pytest.raises(ValueError, match=error):
        registry.generator_capabilities.__wrapped__()


@pytest.mark.parametrize(
    "field,value,error",
    [
        ("backend_subject", "../foo", "backend subject"),
        ("backend_subject", None, "backend subject"),
        ("content_mode", "custom", "unsupported content"),
        ("supported_providers", ["unknown", "apple_intelligence"], "unknown providers"),
        ("content_mode", "deterministic", "disagree"),
        ("entry_point", "other.cli:generate_package", "invalid entry"),
        ("manifest_version", 2, "manifest version"),
        ("manifest_version", True, "manifest version"),
        ("manifest_version", 1.5, "manifest version"),
        ("reference_demand_profile", "", "missing its reference"),
        ("resource_path", None, "unsafe"),
        ("python_path", ".", "unsafe"),
        ("syllabus_path", "../outside", "unsafe"),
        ("specification_version", None, "incomplete"),
        ("blueprint_version", " ", "incomplete"),
        ("declared_papers", [], "declared papers"),
    ],
)
def test_family_metadata_boundaries(family, field, value, error):
    with pytest.raises(ValueError, match=error):
        registry._capability({**family, field: value})


def test_bad_paper_identifier(family):
    family["declared_papers"][0] = family["papers"][0]["id"] = "../outside"
    with pytest.raises(ValueError, match="invalid paper ID"):
        registry._capability(family)


@pytest.mark.parametrize(
    "level,error",
    [
        (None, "levels"),
        ("passed", "must be an object"),
        ({"state": "verified"}, "invalid state"),
        ({"state": "passed", "evidence": [1]}, "must be paths"),
    ],
)
def test_qualification_levels(family, level, error):
    qualification = family["papers"][0]["qualification"]
    if level is None:
        del qualification["engineering"]
    else:
        qualification["engineering"] = level
    with pytest.raises((ValueError, TypeError), match=error):
        registry._capability(family)


def test_framework_identifier_does_not_authorise_unknown_policy(monkeypatch):
    monkeypatch.setattr(
        registry,
        "read_json",
        lambda _: {
            "schema_version": 5,
            "assessment_frameworks": [{"id": "unknown", "policy": "fr-nsi-written-v1"}],
        },
    )
    with pytest.raises(ValueError, match="Unrecognised assessment policy"):
        registry.assessment_framework("unknown")


@pytest.fixture
def profiles():
    return {
        p["paper_id"]: Namespace(**p)
        for p in read_json(
            registry.REGISTRY_PATH.with_name("reference-demand-profiles.json")
        )["profiles"]
        if p["family_id"] == "aqa/computer-science"
    }


@pytest.mark.parametrize(
    "problem,error",
    [
        ("scheme", "filename needs"),
        ("unverified", "published objective evidence"),
        ("objectives", "objective evidence basis"),
        ("credit", "objective marks do not reconcile"),
        ("unknown", "declarations are incomplete"),
        ("identity", "path identity"),
        ("path-marks", "path objective marks"),
        ("path-basis", "path objective basis"),
        ("section", "section feature"),
        ("distribution", "total one"),
        ("demand", "must remain unknown"),
    ],
)
def test_full_paper_evidence_reconciliation(profiles, problem, error):
    form = profiles["2"].reference_forms[0]
    item = form["items"][0]
    path = form["paths"][0]
    if problem == "scheme":
        form["scheme_sha256"] = None
    elif problem == "unverified":
        form.update(
            scheme_file=None,
            scheme_sha256=None,
            objective_basis="reconciled-published-aggregate",
        )
    elif problem == "objectives":
        item["objective_basis"] = "published-item-allocation"
    elif problem == "credit":
        item.update(
            objective_basis="published-item-allocation",
            assessment_objectives={"AO1": item["marks"] + 1},
        )
    elif problem == "unknown":
        form["non_comparable_features"].clear()
    elif problem == "identity":
        path["id"] = "other"
    elif problem.startswith("path-"):
        path["assessment_objectives"] = {
            "AO1": path["marks"] + (problem == "path-marks")
        }
    elif problem == "section":
        path["section_features"].clear()
    elif problem == "distribution":
        path["observed"]["command_word_distribution"] = {"describe": 0.2}
    else:
        path["observed"]["demand_distribution"] = {"high": 1.0}
    with pytest.raises(ValueError, match=error):
        evidence.SourceForm.model_validate(form)


def test_quarantined_form_needs_reason():
    with pytest.raises(ValueError, match="needs its reason"):
        evidence.QuarantinedForm.model_validate(
            dict(
                id="test",
                year=2024,
                source_sha256="a" * 64,
                status="quarantined",
                objective_basis="unknown",
                paths=[],
            )
        )


@pytest.mark.parametrize(
    "field,value,error",
    [
        ("id", "unknown", "identity/cluster"),
        ("context_complete", False, "context status"),
        ("objective_basis", "unknown", "objective basis"),
        ("marks", 999, "objective marks"),
        ("operation", "unknown", "unknown task features"),
    ],
)
def test_topic_record_reconciliation(profiles, field, value, error):
    record = profiles["bank-4.10"].topic_records[0]
    with pytest.raises(ValueError, match=error):
        evidence.TopicRecord.model_validate({**record, field: value})


@pytest.mark.parametrize(
    "problem,error",
    [
        ("mixed", "full-paper H3"),
        ("duplicate", "edition identity"),
        ("family", "topology policy"),
        ("missing", "topic H3"),
        ("topic", "identity is incomplete"),
        ("inventory", "inventory differs"),
    ],
)
def test_profile_integrity(profiles, problem, error):
    paper = profiles["2"]
    bank = profiles["bank-4.10"]
    if problem == "mixed":
        paper.topic_records = bank.topic_records
    elif problem == "duplicate":
        paper.reference_forms.append(paper.reference_forms[0])
    elif problem == "family":
        paper.family_id = "ocr/computer-science"
    elif problem == "missing":
        bank.evidence_gaps = []
    elif problem == "topic":
        bank.paper_id = "bank-4.12"
    else:
        bank.topic_records.pop()
    with pytest.raises(ValueError, match=error):
        evidence.validate_profile_payload(
            paper if problem in {"mixed", "duplicate", "family"} else bank
        )


def test_memory_refusal_is_reported_without_retry(monkeypatch):
    source = Namespace(content=b"paper")
    monkeypatch.setattr(
        "Backend.Core.custom_assessment_evidence.read_custom_source", lambda *_: source
    )
    analysis = Mock(side_effect=ResourceAdmissionError("Memory pressure"))
    monkeypatch.setattr(
        "Backend.Core.custom_assessment_vision.analyze_custom_source_page", analysis
    )
    emit = Mock()
    monkeypatch.setattr(cli, "emit", emit)
    args = Namespace(
        source=("question_paper", "paper.pdf"),
        page=1,
        model="local",
        sha256=hashlib.sha256(source.content).hexdigest(),
    )
    assert cli.handle_custom_page_layout(args) == 1
    assert emit.call_args.kwargs["code"] == "local_memory_unavailable"
    analysis.assert_called_once()


@pytest.mark.parametrize(
    "result,code",
    [
        ({"failures": []}, None),
        ({"failures": [{"error": "offline"}]}, "french_sources_incomplete"),
        (OSError("No access"), "french_sources_failed"),
    ],
)
def test_french_reference_status(monkeypatch, tmp_path, result, code):
    ingest = Mock(side_effect=[result])
    monkeypatch.setattr("Backend.Core.france.corpus.ingest", ingest)
    emit = Mock()
    monkeypatch.setattr(cli, "emit", emit)
    assert cli.handle_french_references(Namespace(output=tmp_path)) == int(bool(code))
    assert emit.call_args.kwargs.get("code") == code
    assert ingest.call_args.args[1] == tmp_path


def test_french_review_dispatch(monkeypatch):
    handler = Mock(return_value=1)
    monkeypatch.setattr(
        "Backend.Core.france.teacher_review.handle_record_review", handler
    )
    args = Namespace()
    assert cli.handle_french_review(args) == 1
    handler.assert_called_once_with(args)


def test_bundle_reports_missing_syllabus(monkeypatch):
    family = Namespace(
        python_path="generator",
        entry_point="cli:generate",
        subject_plugin="computer-science",
        syllabus_path="missing.json",
        backend_subject="computer_science",
    )
    monkeypatch.setattr(
        cli, "generator_capabilities", lambda: {"computer_science": family}
    )
    monkeypatch.setattr(cli, "load_generator_entry_point", Mock())
    monkeypatch.setattr(cli, "_check_archived_french_catalogue", lambda: (0, "test"))
    emit = Mock()
    monkeypatch.setattr(cli, "emit", emit)
    assert cli.handle_bundle_check(Namespace()) == 1
    assert not emit.call_args.kwargs["healthy"]
    assert "missing syllabus" in emit.call_args.kwargs["errors"][0]


def test_script_entrypoint_restricts_private_pdf_inspection(monkeypatch):
    restrict = Mock()
    monkeypatch.setattr("Backend.Core.offline.restrict_bridge_process", restrict)
    monkeypatch.setattr("Backend.Core.offline.offline_mode", lambda: False)
    monkeypatch.setattr(
        "Backend.Core.custom_assessment_evidence.inspect_custom_files",
        Mock(return_value=[]),
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["keldin", "inspect-custom-assessment", "--source", "paper", "paper.pdf"],
    )
    with pytest.raises(SystemExit) as result:
        runpy.run_path(cli.__file__, run_name="__main__")
    assert result.value.code == 0
    restrict.assert_called_once()


def test_bundle_reports_all_advertised_generators(monkeypatch):
    monkeypatch.setattr(cli, "_check_archived_french_catalogue", lambda: (0, "test"))
    emit = Mock()
    monkeypatch.setattr(cli, "emit", emit)
    assert cli.handle_bundle_check(Namespace()) == 0
    status = emit.call_args.kwargs
    expected = list(registry.generator_subjects())
    assert status["healthy"]
    assert status["generators"] == expected
    assert status["message"] == f"Loaded {len(expected)} generator families."
