import Darwin
import Foundation
import XCTest
@testable import Keldin

final class OfflinePrivacyTests: XCTestCase {
    @MainActor
    func testModePersistsWithoutErasingConsentOrSecretsAndBlocksDownloads() throws {
        let defaults = isolatedDefaults()
        defaults.set("accepted", forKey: AppStorageKey.openAIConsentVersion)
        let backend = ControlledRunBackend()
        let app = isolatedApplication(defaults: defaults, backend: backend, distributionMode: .direct)
        app.openAIAPIKey = "fixture"
        app.modelToPull = "example:tiny"
        let pending = try XCTUnwrap(app.requestPullModel())
        app.setOfflineMode(true)
        XCTAssertTrue(app.offlineMode)
        XCTAssertFalse(app.canRequestModelDownload)
        XCTAssertNil(app.pullSelectedModel())
        app.confirmPullModel(pending)
        app.requestMLXDownloadInfo()
        app.confirmMLXSetup()
        app.prepareFrenchReferences()
        XCTAssertTrue(backend.requests.isEmpty)
        XCTAssertEqual(app.openAIAPIKey, "fixture")
        XCTAssertEqual(defaults.string(forKey: AppStorageKey.openAIConsentVersion), "accepted")
        let restarted = isolatedApplication(defaults: defaults, backend: backend, distributionMode: .direct)
        XCTAssertTrue(restarted.offlineMode)
        XCTAssertFalse(restarted.cleanOldCheckpoints)
        restarted.setOfflineMode(false)
        XCTAssertTrue(restarted.canRequestModelDownload)
    }

    @MainActor
    func testOfflineProviderSelectionPreservesPreviewsAndLocalModels() throws {
        let defaults = isolatedDefaults()
        defaults.set(true, forKey: AppStorageKey.hasSeenWelcome)
        defaults.set(true, forKey: AppStorageKey.offlineMode)
        defaults.set(false, forKey: AppStorageKey.notificationsEnabled)
        defaults.set(["example/ready"], forKey: AppStorageKey.preparedMLXModels)
        let backend = ControlledRunBackend()
        let app = isolatedApplication(defaults: defaults, backend: backend, distributionMode: .direct)
        let output = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: output, withIntermediateDirectories: false)
        defer { try? FileManager.default.removeItem(at: output) }
        app.outputFolder = output
        app.selectBoard(try XCTUnwrap(ExamCatalog.readyBoards.first {
            $0.usesAI && $0.supports(.ollama) && $0.supports(.apple)
        }))
        app.setDryRun(false)
        app.aiProvider = .ollama
        app.ollamaURL = "https://example.invalid"
        app.refreshOllama(background: true)
        XCTAssertFalse(app.canGenerate)
        XCTAssertFalse(app.isRefreshingOllama)
        app.ollamaURL = AppDefaults.ollamaURL
        app.ollamaState = .init(installed: true, running: true, command: "ollama", message: "Ready")
        app.modelCoordinator.receiveModels([app.selectedModel])
        XCTAssertTrue(app.canGenerate)
        app.aiProvider = .apple
        app.appleModel = "example/missing"
        XCTAssertFalse(app.canGenerate)
        app.appleModel = "example/ready"
        XCTAssertTrue(app.canGenerate)
        app.aiProvider = .openAI
        app.generate()
        XCTAssertFalse(app.canGenerate)
        XCTAssertFalse(app.showHostedAIConsent)
        XCTAssertTrue(backend.requests.isEmpty)
        app.setDryRun(true)
        XCTAssertTrue(app.canGenerate)
        app.generate()
        let request = try XCTUnwrap(backend.requests.last, app.errorMessage)
        XCTAssertEqual(request.environment["KELDIN_OFFLINE"], "1")
        XCTAssertNil(request.environment["KELDIN_API_KEY"])
        XCTAssertTrue(request.arguments.contains("--dry-run"))
        app.setOfflineMode(false)
        XCTAssertTrue(app.offlineMode)
        app.cancelGeneration()
    }

    func testImportProcessesStayOfflineWithOnlineGenerationEnabled() {
        for command in ["inspect-custom-assessment", "inspect-custom-page-layout"] {
            let environment = BackendEnvironment.launch(
                command: command, inherited: ["OPENAI_API_KEY": "fixture"],
                overrides: ["KELDIN_API_KEY": "fixture"], offline: false
            )
            XCTAssertNil(environment["OPENAI_API_KEY"])
            XCTAssertNil(environment["KELDIN_API_KEY"])
            XCTAssertEqual(environment["KELDIN_OFFLINE"], "1")
        }
    }

    func testOfflineEnvironmentDoesNotInheritCredentialsOrProxies() {
        var environment = [
            "KELDIN_API_KEY": "fixture",
            "PAPER_CREATOR_API_KEY": "fixture",
            "OPENAI_API_KEY": "fixture",
            "HF_TOKEN": "fixture",
            "https_proxy": "fixture",
            "HTTPS_PROXY": "fixture",
            "HF_HOME": "/cache",
        ]
        BackendEnvironment.restrictToOffline(&environment)
        XCTAssertFalse(environment.values.contains("fixture"))
        XCTAssertEqual(environment["KELDIN_OFFLINE"], "1")
        XCTAssertEqual(environment["HF_HUB_OFFLINE"], "1")
        XCTAssertEqual(environment["TRANSFORMERS_OFFLINE"], "1")
        XCTAssertEqual(environment["NO_PROXY"], "*")
        XCTAssertEqual(environment["HF_HOME"], "/cache")
    }

    func testCleanupSkipsFreshAndActiveJobsAndKeepsLockFiles() throws {
        let root = try temporaryRoot()
        let old = try checkpoint(root, index: 1)
        let fresh = try checkpoint(root, index: 2, stale: false)
        let busy = try checkpoint(root, index: 3)
        let nested = try checkpoint(root.appendingPathComponent(UUID().uuidString), index: 4)
        let lock = open(busy.path + ".job.lock", O_RDWR)
        guard lock >= 0 else { return XCTFail("Could not open fixture lock") }
        defer { close(lock) }
        XCTAssertEqual(flock(lock, LOCK_EX | LOCK_NB), 0)
        let initial = CheckpointPrivacy.scan(root: root)
        XCTAssertEqual(initial.count, 4)
        XCTAssertEqual(initial.stale, 3)
        XCTAssertEqual(initial.removed, 0)
        let summary = CheckpointPrivacy.scan(root: root, removeStale: true)
        XCTAssertEqual(summary.count, 2)
        XCTAssertEqual(summary.stale, 1)
        XCTAssertEqual(summary.removed, 2)
        XCTAssertFalse(summary.incomplete)
        XCTAssertFalse(FileManager.default.fileExists(atPath: old.path))
        XCTAssertFalse(FileManager.default.fileExists(atPath: nested.path))
        for path in [old.path + ".lock", old.path + ".job.lock", fresh.path, busy.path] {
            XCTAssertTrue(FileManager.default.fileExists(atPath: path))
        }
    }

    func testCleanupSkipsLinksUnrecognizedFilesAndMissingLocks() throws {
        let root = try temporaryRoot()
        let external = try checkpoint(root.appendingPathComponent("outside"), index: 1)
        let missingLock = try checkpoint(root, index: 2)
        try FileManager.default.removeItem(atPath: missingLock.path + ".lock")
        let folder = missingLock.deletingLastPathComponent()
        let link = folder.appendingPathComponent(external.lastPathComponent)
        try FileManager.default.createSymbolicLink(at: link, withDestinationURL: external)
        let unknown = folder.appendingPathComponent("document.pdf")
        try Data("fixture".utf8).write(to: unknown)
        try FileManager.default.createSymbolicLink(
            at: root.appendingPathComponent(UUID().uuidString),
            withDestinationURL: root.appendingPathComponent("outside")
        )
        let summary = CheckpointPrivacy.scan(root: root, removeStale: true)
        XCTAssertEqual(summary.count, 1)
        XCTAssertEqual(summary.removed, 0)
        for url in [external, missingLock, link, unknown] {
            XCTAssertTrue(FileManager.default.fileExists(atPath: url.path))
        }
    }

    private func temporaryRoot() throws -> URL {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: false)
        addTeardownBlock { try FileManager.default.removeItem(at: root) }
        return root
    }

    private func checkpoint(_ root: URL, index: Int, stale: Bool = true) throws -> URL {
        let folder = root.appendingPathComponent(".keldin-checkpoints")
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let file = folder.appendingPathComponent("aqa-cs-v2.computer_science-paper-bank-4.2-1234567890123456789\(index).json")
        try Data("fixture".utf8).write(to: file)
        if stale {
            try FileManager.default.setAttributes(
                [.modificationDate: Date().addingTimeInterval(-31 * 86_400)], ofItemAtPath: file.path
            )
        }
        try Data().write(to: file.appendingPathExtension("lock"))
        try Data().write(to: file.appendingPathExtension("job.lock"))
        return file
    }
}
