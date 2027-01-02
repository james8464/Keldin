# Publish no French workspace while preserving historical job provenance.

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "macOS" / "Keldin"


def test_retired_french_workspace_has_no_navigation_entry():
    assert not (ROOT / "Features/Generation/FrenchAssessmentWorkspace.swift").exists()
    sidebar = (ROOT / "Navigation/SidebarView.swift").read_text()
    assert ".frenchBaccalaureat" not in sidebar
    assert ".admissionsTests" in sidebar


def test_public_french_request_uses_model_without_family_fallback_and_verifies_identity():
    request = (ROOT / "Domain/FrenchLLMAssessmentRequest.swift").read_text()
    application = (ROOT / "State/ApplicationCoordinator.swift").read_text()
    public = application.split("func generateFrenchPaper", 1)[1].split(
        "func savedFrenchFamilies", 1
    )[0]
    for flag in ('"--provider"', '"--model"', '"--authoring-version", "v36"'):
        assert flag in request
    assert "savedFrenchFamilies" not in public
    assert "excludedFamilies" not in public
    # The French path resolves its hosted credential and the shared builder
    # exports it as KELDIN_API_KEY.
    assert "BackendEnvironment.make(" in public
    assert "hostedAPIKey: hostedAPIKey(for: request.provider)" in public
    environment = (ROOT / "Services/BackendEnvironment.swift").read_text()
    assert '"KELDIN_API_KEY"' in environment
    assert "--api-key" not in request
    for field in ("provider", "model", "seed"):
        assert f"publication.identity.{field} == configuration.{field}" in request
    assert 'generationOrigin == "model_authored"' in request
    assert "publication.modelUsed" in request
    assert "target.frenchLargePrint" in application
    assert "metadata.artifacts[artifact.role]" in request
    assert "hash == record.sha256" in request
    assert "packageIdentity" in request and "manifestIdentity" in request
    assert "record.file == artifact.url.lastPathComponent" in request
    publisher = (ROOT / "Services/UKArtifactPublisher.swift").read_text()
    assert "try fileHash(copy) == sourceHash" in publisher


def test_french_review_discloses_model_and_contract_limits_with_question_warnings():
    source = (ROOT / "Features/Generation/GenerationGuidanceViews.swift").read_text()
    report = (ROOT / "Domain/FrenchDraftQualityReport.swift").read_text()
    catalogue = json.loads((ROOT / "Localizable.xcstrings").read_text())["strings"]
    for key in (
        "Model review is not proof. Executable contract checks do not certify the printed answers.",
        "Printed-answer correctness, difficulty and completion time are not certified.",
        "No entries in this part of the record. This is not an all-clear.",
    ):
        assert key in source
        assert catalogue[key]["localizations"]["fr"]["stringUnit"]["value"]
    assert 'package["checks"]' in report
    assert 'package["reviews"]' in report
    assert 'package["warnings"]' in report
    assert "for (key, finding) in expected where !checked.contains(key)" in report
    assert "notChecked.append(finding)" in report
    assert '"sql", "python_trace", "shortest_path"' in report
    assert 'findings("Not checked", report.notChecked)' in source


def test_french_local_progress_has_selected_language_copy():
    source = (ROOT / "Domain/GenerationPresentation.swift").read_text()
    assert '"Construction des exercices vérifiés, sans appel à un modèle."' in source
    key = "Preparing the practice paper."
    assert key in source
    catalog = json.loads((ROOT / "Localizable.xcstrings").read_text())["strings"]
    assert (
        catalog[key]["localizations"]["fr"]["stringUnit"]["value"]
        == "Préparation du sujet d’entraînement."
    )


def test_model_draft_statuses_and_parallel_limits_have_bilingual_copy():
    catalog = json.loads((ROOT / "Localizable.xcstrings").read_text())["strings"]
    presentation = (ROOT / "Domain/GenerationPresentation.swift").read_text()
    for key in (
        "Drafting exercise %@",
        "Solving and checking exercise %@",
        "Formatting and checking the document",
        "NSI draft created by the model. Read the warnings before use.",
    ):
        assert catalog[key]["localizations"]["fr"]["stringUnit"]["value"]
    assert "Brouillon NSI généré par le modèle." in presentation
    settings = (ROOT / "Features/Settings/SettingsPane.swift").read_text()
    for key in (
        "For supported UK papers, work on two question groups at once. Ollama must allow two parallel requests. Leave this off to use less memory and enable compact mode for small models.",
        "For supported UK papers, run up to two MLX tasks together with one model. Uses more memory; unsupported models run one task at a time.",
    ):
        assert key in settings
        assert catalog[key]["localizations"]["fr"]["stringUnit"]["value"]
