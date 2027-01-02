import Foundation
import XCTest
@testable import Keldin

final class ModelQualityGuidanceTests: XCTestCase {
    func testUnverifiedModelWarnsAboutQuestionAndAnswerAccuracy() {
        let advice = ModelQualityAdvice.forModel(provider: .ollama, model: "unfamiliar:latest")
        XCTAssertEqual(
            InterfaceText.resolve(advice.detail, language: "en"),
            "This model has not been verified for live papers. Questions or answers may be inaccurate."
        )
        XCTAssertEqual(
            InterfaceText.resolve(advice.detail, language: "fr"),
            "Ce modèle n’a pas été vérifié en génération réelle. Les questions ou les réponses peuvent contenir des erreurs."
        )
    }

    func testMacGuidanceDecodesWithoutOverwritingDiscoveredModels() throws {
        let event = try BackendEvent(jsonLine: """
        {"type":"model_guidance","conditions_verified":true,"recommendations":[{"model":"large:model","estimated_fit_now":false},{"model":"small:model","estimated_fit_now":true}]}
        """)
        guard case let .localModelGuidance(guidance) = event else {
            return XCTFail("Expected local model guidance")
        }
        XCTAssertEqual(guidance.fittingModels, ["small:model"])
    }

    func testMissingGuideDefaultsToTheCompactOptionWithoutClaimingQuality() throws {
        let guide = try OllamaModelGuide.load(bundle: .main)
        let compact = guide.recommendation(physicalMemoryBytes: 8 * 1_073_741_824)
        let fallback = OllamaModelGuideDocument.fallback
        XCTAssertEqual(fallback.defaultModel, compact.model)
        for gigabytes: UInt64 in [8, 16, 32] {
            let option = fallback.recommendation(physicalMemoryBytes: gigabytes * 1_073_741_824)
            XCTAssertEqual(option.model, compact.model)
            XCTAssertEqual(option.downloadSizeGB, compact.downloadSizeGB)
            XCTAssertEqual(option.appContextWindow, compact.appContextWindow)
            XCTAssertFalse(option.validatedForFullMatrix)
        }
    }

    func testGuideKeepsAFittingChoiceOrSuggestsTheSmallestVerifiedAlternative() throws {
        let guide = try OllamaModelGuide.load(bundle: .main)
        let compact = "qwen3.5:2b-q4_K_M"
        let small = "qwen3.5:4b-q4_K_M"
        let estimates: [LocalModelGuidance.Recommendation] = [
            .init(model: "unknown", estimatedFitNow: true),
            .init(model: small, estimatedFitNow: true),
            .init(model: compact, estimatedFitNow: true),
            .init(model: "gemma4:12b", estimatedFitNow: false)
        ]
        let checked = LocalModelGuidance(conditionsVerified: true, recommendations: estimates)
        XCTAssertEqual(guide.fittingModel(selected: small, guidance: checked), small)
        XCTAssertEqual(guide.fittingModel(selected: "gemma4:12b", guidance: checked), compact)
        XCTAssertEqual(guide.fittingModel(guidance: checked, installed: [small, compact]), compact)
        XCTAssertEqual(guide.fittingModel(guidance: checked, installed: ["unknown", small]), small)
        XCTAssertEqual(guide.fittingModel(guidance: checked, installed: ["gemma4:12b"]), compact)
        XCTAssertEqual(guide.fittingModel(selected: compact, guidance: checked, installed: [small]), compact)
        let refused = LocalModelGuidance(conditionsVerified: true, recommendations: estimates, reasonCode: .memoryPressureHigh)
        XCTAssertNil(guide.fittingModel(selected: small, guidance: refused))
        let unchecked = LocalModelGuidance(conditionsVerified: false, recommendations: estimates)
        XCTAssertNil(guide.fittingModel(selected: compact, guidance: unchecked))
    }

    func testAppleSystemPaperEvidenceDoesNotApplyToOtherModelsOrMLX() {
        let advice = ModelQualityAdvice.forModel(provider: .appleIntelligence, model: "apple-system-on-device")
        XCTAssertEqual(InterfaceText.resolve(advice.title, language: "en"), "Full-paper checks did not pass")
        XCTAssertEqual(InterfaceText.resolve(advice.title, language: "fr"), "Les sujets complets n’ont pas passé les contrôles")
        XCTAssertEqual(InterfaceText.resolve(advice.detail, language: "en"), "In one test run, none of the 21 UK paper and topic bank routes passed with Apple Intelligence. For a full paper, try another model or provider in Settings.")
        XCTAssertEqual(InterfaceText.resolve(advice.detail, language: "fr"), "Lors d’un test avec Apple Intelligence, aucun des 21 parcours de création de sujets et de banques de questions britanniques n’a passé les contrôles. Pour créer un sujet complet, essayez un autre modèle ou fournisseur dans Réglages.")
        XCTAssertEqual(ModelQualityAdvice.forModel(provider: .appleIntelligence, model: "future-system-model"), .unverified)
        XCTAssertEqual(ModelQualityAdvice.forModel(provider: .apple, model: "apple-system-on-device"), .unverified)
        XCTAssertEqual(ModelQualityAdvice.forModel(provider: .apple, model: "mlx-community/Llama-3.2-3B-Instruct-4bit"), .answerChecksFailed)
    }

    func testModelEvidenceIsScopedToExactProviderAndModelNotMemoryOrParameterCount() {
        XCTAssertEqual(ModelQualityAdvice.forModel(provider: .apple, model: "mlx-community/Llama-3.2-3B-Instruct-4bit"), .answerChecksFailed)
        XCTAssertEqual(ModelQualityAdvice.forModel(provider: .ollama, model: "gemma4:12b"), .accountingFalseAcceptance)
        XCTAssertEqual(ModelQualityAdvice.forModel(provider: .apple, model: "qwen3.5:9b"), .unverified)
        XCTAssertEqual(ModelQualityAdvice.forModel(provider: .ollama, model: "qwen3.5:27b"), .unverified)
        XCTAssertEqual(ModelQualityAdvice.forModel(provider: .anthropic, model: "claude-sonnet-4-20250514"), .retiredModel)
        XCTAssertEqual(ModelQualityAdvice.forModel(provider: .openAI, model: "claude-sonnet-4-20250514"), .unverified)
        XCTAssertEqual(InterfaceText.resolve(ModelQualityAdvice.retiredModel.title, language: "fr"), "Ce modèle a été retiré")
        for (provider, model) in [(AIProvider.ollama, "llama3.2:3b"), (.ollama, "qwen2.5:7b"), (.apple, "/private/model-cache"), (.apple, "other/Model-120B"), (.openAI, "future-model"), (.anthropic, "future-model")] {
            XCTAssertEqual(ModelQualityAdvice.forModel(provider: provider, model: model), .unverified)
        }
        XCTAssertEqual(InterfaceText.resolve(ModelQualityAdvice.unverified.title, language: "fr"), "Qualité des sujets non vérifiée")
        XCTAssertEqual(InterfaceText.resolve(ModelQualityAdvice.answerChecksFailed.title, language: "en"), "Known answer-check failure")
    }

    func testArchivedFrenchProbeDoesNotStandInForUKPaperEvidence() {
        let advice = ModelQualityAdvice.forModel(provider: .ollama, model: "qwen3.5:9b")
        XCTAssertEqual(advice, .unverified)
        XCTAssertEqual(
            InterfaceText.resolve(advice.detail, language: "en"),
            "This model has not been verified for live papers. Questions or answers may be inaccurate."
        )
    }

    func testGemmaAccountingFalseAcceptanceEvidenceIsBoundedAndLocalized() {
        let advice = ModelQualityAdvice.forModel(provider: .ollama, model: "gemma4:12b")
        XCTAssertEqual(advice, .accountingFalseAcceptance)
        XCTAssertEqual(InterfaceText.resolve(advice.title, language: "en"), "Known issue in an Accounting test")
        XCTAssertEqual(InterfaceText.resolve(advice.detail, language: "en"), "One tested revision produced an ambiguous Accounting question with an unsupported answer key. Automated checks accepted it.")
        XCTAssertEqual(InterfaceText.resolve(advice.title, language: "fr"), "Problème constaté lors d’un test de comptabilité")
        XCTAssertEqual(InterfaceText.resolve(advice.detail, language: "fr"), "Une version testée a produit une question de comptabilité ambiguë, avec une réponse attendue non justifiée par l’énoncé. Les contrôles automatiques l’ont acceptée.")
        XCTAssertEqual(ModelQualityAdvice.forModel(provider: .ollama, model: " Gemma4:12B \n"), advice)
        for provider in [AIProvider.apple, .appleIntelligence, .openAI, .anthropic, .deepSeek] {
            XCTAssertEqual(ModelQualityAdvice.forModel(provider: provider, model: "gemma4:12b"), .unverified)
        }
        for model in ["gemma4:27b", "gemma3:12b", "gemma4:12b-q4_K_M", "library/gemma4:12b"] {
            XCTAssertEqual(ModelQualityAdvice.forModel(provider: .ollama, model: model), .unverified)
        }
    }

    func testMissingReportDoesNotBecomeAnAllClear() {
        let summary = GenerationIssueSummary(report: nil)
        XCTAssertTrue(summary.issues.isEmpty)
        XCTAssertEqual(summary.notChecked.map(\.id), ["no-record"])
    }

    func testPreviewAndUncalibratedFieldsRemainVisibleWithoutInventingFailure() throws {
        let summary = GenerationIssueSummary(report: try report(preview: true))
        XCTAssertTrue(summary.issues.isEmpty)
        XCTAssertTrue(summary.warnings.map(\.id).contains("preview"))
        XCTAssertTrue(summary.notChecked.map(\.id).contains("preview-authoring"))
        XCTAssertTrue(summary.notChecked.map(\.id).contains("visual"))
        XCTAssertTrue(summary.notChecked.map(\.id).contains("empirical"))
        XCTAssertTrue(summary.notChecked.map(\.id).contains("engineering"))
    }

    func testPreviewUsesTheRecordedCheckStateRatherThanRouteQualification() throws {
        let report = try report(preview: true, checks: [
            "assessment_package": "passed", "pdf": "passed", "visual": "not_run",
            "expert_review": "not_run", "student_calibration": "not_run",
        ])
        let summary = GenerationIssueSummary(report: report)
        XCTAssertEqual(report.routeQualification["visually_calibrated"], true)
        XCTAssertFalse(summary.notChecked.map(\.id).contains("pdf"))
        XCTAssertFalse(summary.notChecked.map(\.id).contains("engineering"))
        XCTAssertTrue(summary.notChecked.map(\.id).contains("visual"))
        XCTAssertTrue(summary.notChecked.map(\.id).contains("expert_review"))
        XCTAssertTrue(summary.notChecked.map(\.id).contains("empirical"))
        XCTAssertEqual(InterfaceText.resolve(ArtifactCheck.visual.status(in: report.artifactChecks), language: "en"), "Not run")
        XCTAssertEqual(InterfaceText.resolve(ArtifactCheck.visual.status(in: report.artifactChecks), language: "fr"), "Non effectué")
    }

    func testExplicitReportFailuresAndGapsStaySeparateFromNotCheckedFields() throws {
        let summary = GenerationIssueSummary(report: try report(
            reference: ["passed": false, "failed_checks": ["q02 check failed", "q02 check failed"], "topic_evidence": ["gaps": ["Missing topic context", "Missing topic context"]]],
            novelty: ["passed": false, "within_paper_passed": false]
        ))
        XCTAssertEqual(Set(summary.issues.map(\.id)), ["reference-checks", "originality", "within-paper"])
        XCTAssertEqual(summary.failureDetails, ["q02 check failed"])
        XCTAssertEqual(summary.warningDetails, ["Missing topic context"])
        XCTAssertTrue(summary.notChecked.map(\.id).contains("empirical"))
    }

    private func report(preview: Bool = false, reference: [String: Any] = [:], novelty: [String: Any] = [:], checks: [String: String]? = nil) throws -> GenerationQualityReport {
        var evidence: [String: Any] = [
            "assessment_validation": ["item_count": 1, "reference_demand": reference],
            "novelty_validation": novelty,
            checks == nil ? "qualification_levels" : "route_qualification": [
                "engineering_validated": true, "visually_calibrated": true, "empirically_calibrated": false,
            ],
        ]
        evidence["artifact_checks"] = checks
        let payload: [String: Any] = [
            "schema_version": checks == nil ? 2 : 3,
            "request": ["preview_mode": preview],
            "evidence": evidence,
            "outputs": [:],
        ]
        let file = FileManager.default.temporaryDirectory.appendingPathComponent("KeldinQualityGuidance-\(UUID().uuidString).json")
        defer { try? FileManager.default.removeItem(at: file) }
        try JSONSerialization.data(withJSONObject: payload).write(to: file)
        return try XCTUnwrap(GenerationQualityReport.load(from: file))
    }
}
