import Combine
import Foundation
import Observation
import XCTest
@testable import Keldin

final class ModelDiscoveryOwnershipTests: XCTestCase {
    @MainActor
    func testForegroundRefreshRejectsIncompleteOrFailedModelLists() async throws {
        let models = BackendEvent.models(["fixture"], message: nil)
        let oldVersion = BackendEvent.hello(protocolVersion: 1, backendVersion: "old", capabilities: [])
        for events: [BackendEvent] in [[], [models, .error(message: "List failed")], [oldVersion, models]] {
            let app = isolatedApplication(backend: DiscoveryBackend(events: events))
            app.dismissWelcome()
            app.selectBoard(try XCTUnwrap(ExamCatalog.readyBoards.first { $0.usesAI && $0.supports(.ollama) }))
            app.aiProvider = .ollama
            app.dryRun = false
            app.selectedModel = "fixture"
            app.ollamaState = .init(installed: true, running: true, message: "Ready")
            app.modelCoordinator.receiveModels(["fixture"])
            XCTAssertTrue(app.canGenerate)

            app.refreshOllama()
            let finished = expectation(description: "Refresh finished")
            let subscription = app.$isRefreshingOllama.filter { !$0 }.prefix(1).sink { _ in finished.fulfill() }
            await fulfillment(of: [finished], timeout: 2)
            subscription.cancel()
            XCTAssertTrue(app.showError)
            XCTAssertFalse(app.canGenerate)
            XCTAssertFalse(app.ollamaState.running)
            XCTAssertFalse(app.hasLoadedOllamaModels)
            XCTAssertTrue(app.availableModels.isEmpty)
        }
    }

    @MainActor
    func testUnsupportedProtocolCannotPublishEvenAfterSuccessfulExit() throws {
        let backend = ControlledRunBackend()
        let app = isolatedApplication(backend: backend)
        app.dismissWelcome()
        app.notificationsEnabled = false
        app.selectBoard(try XCTUnwrap(ExamCatalog.readyBoards.first { $0.backendSubject == "accounting_aqa" }))
        app.selectPaperID("2")
        app.dryRun = true
        app.outputFolder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: app.outputFolder) }
        app.generate()
        let request = try XCTUnwrap(backend.requests.first)
        request.onEvent(.hello(protocolVersion: 1, backendVersion: "old", capabilities: []))
        try request.emitPaperFixture(roles: ["question_paper", "mark_scheme", "assessment_package", "package_manifest"])
        request.onEvent(.done(message: "Done"))
        request.onFinish(.success(0))
        XCTAssertTrue(app.showError)
        XCTAssertEqual(app.recentDocumentStore.records.first?.state, .failed)
        XCTAssertTrue(app.generatedFiles.isEmpty)
        XCTAssertFalse(FileManager.default.fileExists(atPath: app.outputFolder.path))
    }

    @MainActor
    func testMissingPreparedMLXModelClosesHistoryBeforeRecovery() throws {
        let defaults = isolatedDefaults()
        let model = "fixture/missing"
        defaults.set([model], forKey: AppStorageKey.preparedMLXModels)
        let backend = ControlledRunBackend()
        let app = isolatedApplication(defaults: defaults, backend: backend)
        app.dismissWelcome()
        app.notificationsEnabled = false
        app.selectBoard(try XCTUnwrap(ExamCatalog.readyBoards.first { $0.usesAI && $0.supports(.apple) }))
        app.aiProvider = .apple
        app.appleModel = model
        app.dryRun = false
        app.generate()
        let request = try XCTUnwrap(backend.requests.first)
        let jobID = try XCTUnwrap(app.generationCoordinator.activeJob?.id)
        request.onEvent(.error(message: "Prepare the model again.", code: "mlx_setup_required"))
        request.onFinish(.success(1))
        XCTAssertEqual(backend.requests.last?.arguments.first, "mlx-download-info")
        XCTAssertNil(app.generationCoordinator.activeJob)
        let job = try XCTUnwrap(app.recentDocumentStore.records.first { $0.id == jobID })
        XCTAssertEqual(job.state, .failed)
        XCTAssertEqual(job.failureKind, .modelSetupRequired)
        app.cancelGeneration()
        XCTAssertFalse(app.isRunning)
    }

    @MainActor
    func testDiscoveryOwnerStillInvalidatesObservationReaders() async {
        let application = isolatedApplication(backend: ControlledRunBackend())
        let invalidated = expectation(description: "Observation reader invalidated")
        withObservationTracking {
            _ = application.modelCoordinator.availableModels
        } onChange: {
            invalidated.fulfill()
        }
        application.modelCoordinator.receiveModels(["observed-model"])
        await fulfillment(of: [invalidated], timeout: 1)
        XCTAssertEqual(application.availableModels, ["observed-model"])
    }

    @MainActor
    func testBackendDiscoveryEventSendsOneLegacyNotificationForItsAtomicUpdate() {
        let application = isolatedApplication(backend: ControlledRunBackend())
        var notifications = 0
        let subscription = application.objectWillChange.sink { notifications += 1 }
        application.apply(.models(["installed-model"], message: nil))
        XCTAssertEqual(notifications, 1)
        XCTAssertEqual(application.availableModels, application.modelCoordinator.availableModels)
        XCTAssertEqual(application.hasLoadedOllamaModels, application.modelCoordinator.hasLoadedModels)
        XCTAssertNotNil(application.modelCoordinator.lastRefreshDate)
        subscription.cancel()
    }

    @MainActor
    func testDiscoveryOwnerUpdatesReachApplicationAndItsLegacyChangePublisher() {
        let application = isolatedApplication(backend: ControlledRunBackend())
        var snapshots: [[String]] = []
        let subscription = application.objectWillChange.sink {
            snapshots.append(application.availableModels)
        }
        XCTAssertFalse(application.hasLoadedOllamaModels)
        application.modelCoordinator.receiveModels(["installed-model"])
        XCTAssertEqual(application.availableModels, ["installed-model"])
        XCTAssertTrue(application.hasLoadedOllamaModels)
        XCTAssertEqual(snapshots.count, 1)
        XCTAssertEqual(snapshots.first, [])
        subscription.cancel()
    }

    @MainActor
    func testCompatibilitySettersDoNotInventACompletedDiscoveryOrChangeSelection() {
        let application = isolatedApplication(backend: ControlledRunBackend())
        let selected = application.selectedModel
        application.availableModels = ["manual-model"]
        XCTAssertEqual(application.modelCoordinator.availableModels, ["manual-model"])
        XCTAssertFalse(application.hasLoadedOllamaModels)
        XCTAssertNil(application.modelCoordinator.lastRefreshDate)
        application.hasLoadedOllamaModels = true
        XCTAssertTrue(application.modelCoordinator.hasLoadedModels)
        XCTAssertNil(application.modelCoordinator.lastRefreshDate)
        application.hasLoadedOllamaModels = false
        XCTAssertFalse(application.modelCoordinator.hasLoadedModels)
        XCTAssertEqual(application.availableModels, ["manual-model"])
        XCTAssertEqual(application.selectedModel, selected)
    }

    @MainActor
    func testEmptyDiscoveryAndStatusHaveOneOwnerInBothCallDirections() {
        let application = isolatedApplication(backend: ControlledRunBackend())
        application.modelCoordinator.receiveModels([])
        XCTAssertTrue(application.hasLoadedOllamaModels)
        let first = OllamaState(installed: true, running: false, message: "Owner update")
        application.modelCoordinator.receiveOllamaState(first)
        XCTAssertEqual(application.ollamaState, first)
        let replacement = OllamaState(installed: true, running: true, message: "Application update")
        application.ollamaState = replacement
        XCTAssertEqual(application.modelCoordinator.ollamaState, replacement)
    }

    @MainActor
    func testOptionsUseCurrentSelectionAndStableDeduplicationAfterOwnerRefresh() {
        let application = isolatedApplication(backend: ControlledRunBackend())
        let suggested = application.ollamaRecommendation.model
        application.selectedModel = "chosen-model"
        application.modelCoordinator.receiveModels(["z", "", "z", suggested, "chosen-model", "a"])
        XCTAssertEqual(application.ollamaModelOptions, ["chosen-model", suggested, "z", "a"])
        application.selectedModel = "a"
        XCTAssertEqual(application.ollamaModelOptions, ["a", suggested, "z", "chosen-model"])
        XCTAssertEqual(application.selectedModel, "a")
    }
}

private struct DiscoveryBackend: BackendRunning {
    let events: [BackendEvent]

    func collect(arguments: [String]) async throws -> [BackendEvent] {
        if arguments.first == "ollama-status" {
            return [.ollamaStatus(installed: true, running: true, command: nil, message: "Ready")]
        }
        return events
    }

    func run(
        arguments: [String], environment: [String: String],
        onEvent: @escaping @Sendable @MainActor (BackendEvent) -> Void,
        onFinish: @escaping @Sendable @MainActor (Result<Int32, Error>) -> Void
    ) throws -> Process {
        throw CocoaError(.executableLoad)
    }
}
