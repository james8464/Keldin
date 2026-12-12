import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "macOS/Keldin"


def test_uk_model_accessibility_refresh_is_scoped_to_the_read_only_row():
    workspace = (APP / "Features/Generation/GeneratorWorkspaceView.swift").read_text()
    model_row = workspace.split('LabeledContent("Model") {', 1)[1].split(
        "if board.usesAI && !application.dryRun", 1
    )[0]
    assert ".id(" not in model_row
    assert "Text(application.activeModelName)" in model_row
    assert ".help(application.activeModelName)" in model_row
    assert 'Text("From model guide")' in model_row
    assert 'Text("Memory fit")' not in model_row
    assert ".accessibilityElement(children: .ignore)" in model_row
    assert '.accessibilityLabel("Model")' in model_row
    assert ".accessibilityValue(Text(verbatim: modelAccessibilityValue))" in model_row
    assert (
        'InterfaceText.localizedResource("From model guide", locale: locale)'
        in workspace
    )
    assert (
        "guard application.aiProvider == .ollama, application.selectedModelIsRecommended"
        in workspace
    )
    assert "get: { application.dryRun }" in workspace
    assert "set: { application.setDryRun($0) }" in workspace
    assert "Form {\n" in workspace
    assert ".formStyle(.grouped)\n        .disabled(application.isRunning)" in workspace


def test_uk_provider_picker_does_not_advertise_retired_deepseek():
    workspace = (APP / "Features/Generation/GeneratorWorkspaceView.swift").read_text()
    assert "DeepSeek" not in workspace
    assert ".tag(AIProvider.deepSeek)" not in workspace
    assert "ForEach(board.supportedProviders)" in workspace


def test_hosted_provider_label_and_disclosure_summary_have_french_copy():
    catalog = json.loads((APP / "Localizable.xcstrings").read_text())["strings"]
    for key, expected in (
        ("AI provider", "Fournisseur d’IA"),
        (
            "Prompts and subject context may be sent to the selected provider.",
            "Les consignes et le contexte de la matière peuvent être transmis au fournisseur sélectionné.",
        ),
    ):
        unit = catalog[key]["localizations"]["fr"]["stringUnit"]
        assert unit["state"] == "translated"
        assert unit["value"] == expected


def test_model_quality_guidance_is_separate_from_memory_suggestions():
    policy = (APP / "Domain/PaperQualityGuidance.swift").read_text()
    assert "llama-3.2-3b-instruct-4bit" in policy
    assert "gemma4:12b" in policy
    for evidence in [
        "answerChecksFailed",
        "accountingFalseAcceptance",
        "unverified",
    ]:
        assert evidence in policy
    assert "case passed" not in policy
    for relative in [
        "Features/Settings/SettingsPane.swift",
        "Features/Generation/GeneratorWorkspaceView.swift",
    ]:
        source = (APP / relative).read_text()
        assert "ModelQualityAdviceView(" in source
        assert "application.activeModelName" in source
    workspace = (APP / "Features/Generation/GeneratorWorkspaceView.swift").read_text()
    settings = (APP / "Features/Settings/SettingsPane.swift").read_text()
    assert 'Text("From model guide")' in workspace
    assert 'Text("Recommended")' not in workspace
    assert 'Picker("Model guide option"' in settings
    assert 'LabeledContent("Estimated to fit now"' in settings
    assert 'Label("Recommended model selected"' not in settings


def test_suggested_download_waits_for_the_same_models_current_estimate():
    settings = (APP / "Features/Settings/SettingsPane.swift").read_text()
    assert (
        "localGuidance?.fittingModels.contains(guideOption.model) == true" in settings
    )
    suggested = settings.split('Button("Download this model…")', 1)[1].split(
        'Button("Open Model Guide")', 1
    )[0]
    assert (
        "!application.canRequestModelDownload || !canDownloadSuggestedModel"
        in suggested
    )
    assert "checkLocalGuide(downloadModel: guideOption.model)" in suggested
    assert 'Button("Check this Mac")' in settings
    assert (
        '!checkedLocalGuidance {\n                    Text("Check this Mac before downloading a guide model.")'
        in settings
    )
    assert 'Button("Download")' in settings  # The manual path remains available.
    help_view = (APP / "Features/Onboarding/WelcomeHelpViews.swift").read_text()
    assert 'GroupBox("Model guide suggestion")' in help_view
    assert "Check this Mac" in help_view


def test_archived_french_probe_does_not_drive_uk_model_guidance():
    source = (APP / "Domain/PaperQualityGuidance.swift").read_text()
    catalog = json.loads((APP / "Localizable.xcstrings").read_text())["strings"]
    archived_message = (
        "A tested revision returned wrong answers in a small NSI reasoning probe "
        "with reasoning off. Full-paper quality remains unverified."
    )
    assert "nsiProbeFailed" not in source
    assert archived_message not in source
    assert archived_message not in catalog
    assert "Wrong answers in an NSI probe" not in catalog

    message = (
        "This model has not been verified for live papers. "
        "Questions or answers may be inaccurate."
    )
    assert message in source
    assert (
        catalog[message]["localizations"]["fr"]["stringUnit"]["state"] == "translated"
    )


def test_gemma_accounting_false_acceptance_warning_has_exact_provider_model_scope():
    source = (APP / "Domain/PaperQualityGuidance.swift").read_text()
    assert (
        'provider == .ollama, model == "gemma4:12b" { return .accountingFalseAcceptance }'
        in source
    )
    assert "Known issue in an Accounting test" in source
    assert (
        "One tested revision produced an ambiguous Accounting question with an "
        "unsupported answer key. Automated checks accepted it."
    ) in source
    assert 'model.contains("gemma' not in source
    assert "reviewIncomplete" not in source
    assert "case passed" not in source


def test_gemma_accounting_warning_uses_bounded_french_copy_and_keeps_old_keys():
    catalog = json.loads((APP / "Localizable.xcstrings").read_text())["strings"]
    for key, expected in (
        (
            "Known issue in an Accounting test",
            "Problème constaté lors d’un test de comptabilité",
        ),
        (
            "One tested revision produced an ambiguous Accounting question with an unsupported answer key. Automated checks accepted it.",
            "Une version testée a produit une question de comptabilité ambiguë, avec une réponse attendue non justifiée par l’énoncé. Les contrôles automatiques l’ont acceptée.",
        ),
    ):
        assert catalog[key]["localizations"]["fr"]["stringUnit"] == {
            "state": "translated",
            "value": expected,
        }
    assert "Paper-quality review incomplete" in catalog
    assert (
        "Paper-quality evidence for this model is incomplete. A memory-fit suggestion does not mean its papers passed."
        in catalog
    )


def test_last_result_summary_uses_reported_evidence_without_an_all_clear():
    source = (APP / "Domain/PaperQualityGuidance.swift").read_text()
    view = (APP / "Features/Generation/GenerationGuidanceViews.swift").read_text()
    assert "GenerationIssueSummary" in source
    assert "report.referenceDemandFailedChecks" in source
    assert "report.evidenceGaps" in source
    assert "report.artifactChecks?[check]" in source
    assert ".visual, .expertReview, .studentCalibration" in source
    assert "report.routeQualification" not in source
    for label in ["Reported issues", "Warnings", "Not checked"]:
        assert label in view
    assert "selectedPaper.readiness" not in view
    assert "All checks passed" not in view
    assert ".foregroundStyle(.primary)" in view


def test_quality_guidance_copy_has_french_translations():
    catalog = json.loads((APP / "Localizable.xcstrings").read_text())["strings"]
    for key in [
        "Known answer-check failure",
        "Paper-quality review incomplete",
        "Paper quality unverified",
        "From model guide",
        "Model guide suggestion",
        "Model from the guide selected",
        "Check this Mac before downloading the suggested model.",
        "Reported issues",
        "Warnings",
        "Not checked",
        "No quality record is available for this result.",
        "This Apple MLX model failed answer checks in an Accounting test. Memory fit does not establish paper quality.",
    ]:
        value = catalog[key]["localizations"]["fr"]["stringUnit"]["value"]
        assert value and value != key
        assert "—" not in value and "–" not in value


def test_help_does_not_present_memory_fit_as_paper_qualification():
    help_view = (APP / "Features/Onboarding/WelcomeHelpViews.swift").read_text()
    catalog = json.loads((APP / "Localizable.xcstrings").read_text())["strings"]
    assert "retry once with the recommended model" not in help_view.casefold()
    assert "exact recommended tag" not in help_view
    for key in (
        "If a model is missing, use the Model Guide in AI Settings to check what fits this Mac. Download it in Ollama, then check again.",
        "The Model Guide estimates memory fit. If a model keeps failing content checks, try another and review its questions and answers before using them.",
    ):
        assert key in help_view
        assert (
            catalog[key]["localizations"]["fr"]["stringUnit"]["state"] == "translated"
        )
