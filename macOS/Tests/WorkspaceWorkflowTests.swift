import Foundation
import XCTest
@testable import Keldin

final class WorkspaceWorkflowTests: XCTestCase {
    private let english = Locale(identifier: "en")
    private let french = Locale(identifier: "fr")

    @MainActor
    func testRestoredBoardAndPaperCannotDisagreeWithTheVisibleBoard() throws {
        let defaults = isolatedDefaults()
        defaults.set("economics-aqa", forKey: AppStorageKey.selectedBoardID)
        defaults.set("3", forKey: AppStorageKey.selectedPaperID)
        defaults.set("board:accounting-aqa", forKey: AppStorageKey.sidebarSelection)
        let model = isolatedApplication(defaults: defaults)
        XCTAssertEqual(model.selectedBoardID, "accounting-aqa")
        XCTAssertEqual(model.selectedPaperID, "1")
        XCTAssertEqual(defaults.string(forKey: AppStorageKey.selectedBoardID), model.selectedBoardID)
        model.navigate(to: .boardShortcut("economics-ocr", .recent))
        XCTAssertEqual(model.selectedBoardID, "economics-ocr")
        XCTAssertEqual(model.sidebarSelection, .boardShortcut("economics-ocr", .recent))
        model.navigate(to: .history)
        model.navigate(to: nil)
        XCTAssertEqual(model.sidebarSelection, .history)
        XCTAssertEqual(model.selectedBoardID, "economics-ocr")
    }

    @MainActor
    func testCatalogueMatchesMultipleTermsAndLocalisedTitles() {
        let store = CatalogStore(subjects: ExamCatalog.subjects, defaults: isolatedDefaults())
        store.searchText = "  comptabilite   AQA "
        XCTAssertEqual(store.filteredSubjects(locale: french).flatMap(\.boards).map(\.id), ["accounting-aqa"])
        store.searchText = "OCR computer science"
        XCTAssertEqual(store.filteredSubjects(locale: english).flatMap(\.boards).map(\.id), ["computer-science-ocr"])
    }

    @MainActor
    func testEverySummaryHasExactlyThePublicOutputsForItsRoute() throws {
        XCTAssertFalse(ExamCatalog.readyBoards.isEmpty)
        for paper in ExamCatalog.readyBoards.flatMap(\.papers) {
            XCTAssertEqual(Set(paper.includedRoles), paper.outputRoles.subtracting(["assessment_package"]))
            XCTAssertEqual(Array(paper.includedRoles.prefix(2)), ["question_paper", "mark_scheme"])
        }
        let board = try XCTUnwrap(ExamCatalog.board(id: "computer-science-aqa"))
        XCTAssertTrue(board.fullPapers[0].includedRoles.contains("skeleton_program"))
        XCTAssertEqual(board.questionBanks[0].includedRoles, ["question_paper", "mark_scheme"])
    }

    @MainActor
    func testConfigurationIsOnlyReusableForAnAvailableRouteAndItsSeedStaysScoped() throws {
        let backend = ControlledRunBackend()
        let app = isolatedApplication(backend: backend)
        var record = topic(provider: "ollama")
        record.state = .failed
        record.failureKind = .memoryPaused
        app.catalogStore.searchText = "accounting"
        app.duplicateConfiguration(record)
        XCTAssertEqual(app.selectedPaperID, "bank-4.2")
        XCTAssertEqual(app.aiProvider, .ollama)
        XCTAssertEqual(app.modelCoordinator.provider, .ollama)
        XCTAssertEqual(app.pendingGenerationSeed, 123)
        XCTAssertTrue(app.catalogStore.searchText.isEmpty)
        XCTAssertTrue(backend.requests.isEmpty)
        XCTAssertEqual(InterfaceText.resolve(app.creationActionTitle, language: "en"), "Create Practice Set")
        app.setDryRun(true)
        XCTAssertEqual(InterfaceText.resolve(app.creationActionTitle, language: "fr"), "Créer un aperçu")
        app.selectPaperID("1")
        XCTAssertNil(app.pendingGenerationSeed)
        app.duplicateConfiguration(topic(paper: "1"))
        XCTAssertEqual(app.aiProvider, .openAI)
        XCTAssertEqual(app.modelCoordinator.provider, .openAI)
        XCTAssertEqual(app.pendingGenerationSeed, 123)
        XCTAssertTrue(backend.requests.isEmpty)
        XCTAssertFalse(app.canReuseConfiguration(topic(paper: "retired")))
        app.duplicateConfiguration(topic(paper: "retired"))
        XCTAssertEqual(app.selectedPaperID, "1")
    }

    @MainActor
    func testRunningJobCannotBeRemovedOrReplacedFromHistory() throws {
        let defaults = isolatedDefaults()
        defaults.set(true, forKey: AppStorageKey.hasSeenWelcome)
        defaults.set(false, forKey: AppStorageKey.notificationsEnabled)
        let backend = ControlledRunBackend()
        let app = isolatedApplication(defaults: defaults, backend: backend)
        app.setDryRun(true)
        app.generate()
        let job = try XCTUnwrap(app.generationCoordinator.activeJob)
        XCTAssertFalse(app.canReuseConfiguration(topic()))
        app.removeHistory(job)
        XCTAssertEqual(app.recentDocumentStore.records.first?.id, job.id)
        app.cancelGeneration()
    }

    @MainActor
    func testOnlyDiscoveredModelsCanBeSelectedAndTheChoicePersists() {
        let defaults = isolatedDefaults()
        let model = isolatedApplication(defaults: defaults)
        model.modelCoordinator.receiveModels(["local:model"])
        model.selectInstalledModel("unavailable")
        XCTAssertNotEqual(model.selectedModel, "unavailable")
        model.selectInstalledModel("local:model")
        XCTAssertEqual(model.selectedModel, "local:model")
        XCTAssertEqual(isolatedApplication(defaults: defaults).selectedModel, "local:model")
    }

    func testHistoryFindsTopicNamesAndDistinguishesPausedJobsAndPreviews() {
        var job = topic()
        XCTAssertTrue(HistoryFilter.live.includes(job, search: "aqa structures", locale: english))
        XCTAssertFalse(HistoryFilter.previews.includes(job, search: "", locale: english))
        XCTAssertTrue(HistoryFilter.previews.includes(topic(preview: true), search: "données", locale: french))
        XCTAssertFalse(HistoryFilter.unfinished.includes(job, search: "", locale: english))
        job.state = .failed
        job.failureKind = GenerationPresentation.failureKind(for: "private details", code: "local_memory_paused")
        XCTAssertEqual(job.failureKind, .memoryPaused)
        XCTAssertTrue(HistoryFilter.unfinished.includes(job, search: "paused", locale: english))
        XCTAssertEqual(InterfaceText.resolve(job.historyStateTitle, language: "fr"), "En pause")
    }

    @MainActor
    func testRestoredFilesClearMissingStateOnRelaunch() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let store = RecentDocumentStore(directory: root, retentionLimit: 5, defaults: isolatedDefaults())
        let url = root.appendingPathComponent("paper.pdf")
        var job = topic()
        job.artifacts = [GeneratedFile(role: "question_paper", url: url)]
        try store.save(job)
        try store.load()
        XCTAssertEqual(store.records.first?.state, .missingArtifacts)
        try Data("restored file".utf8).write(to: url)
        try store.load()
        XCTAssertEqual(store.records.first?.state, .completed)
    }

    private func topic(
        paper: String = "bank-4.2", preview: Bool = false, provider: String = "openai"
    ) -> GenerationJobRecord {
        GenerationJobRecord(
            configuration: GenerationConfiguration(boardID: "computer-science-aqa", paperID: paper,
                provider: provider, model: "fixture", seed: 123, dryRun: preview),
            provenance: GenerationProvenance(appVersion: "test", provider: provider, model: "fixture"),
            state: .completed, artifacts: [],
            qualification: QualificationSnapshot(engineeringValidated: false,
                visuallyCalibrated: false, empiricallyCalibrated: false)
        )
    }
}
