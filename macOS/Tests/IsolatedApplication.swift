import Foundation
import XCTest
@testable import Keldin

extension XCTestCase {
    func isolatedDefaults() -> UserDefaults {
        let suite = "KeldinTests.\(UUID().uuidString)"
        let defaults = UserDefaults(suiteName: suite)!
        // The synchronous XCTest overlay assumes its caller is on the main queue.
        // Async cleanup also works when a suite runs on a worker queue.
        addTeardownBlock { () async in
            UserDefaults(suiteName: suite)?.removePersistentDomain(forName: suite)
        }
        return defaults
    }

    @MainActor
    func isolatedApplication(
        defaults suppliedDefaults: UserDefaults? = nil, backend: any BackendRunning = BackendClient(),
        distributionMode: DistributionMode = .current, enablesArchivedFrenchFixtures: Bool = true
    ) -> ApplicationCoordinator {
        let suite = "KeldinTests.\(UUID().uuidString)"
        let defaults = suppliedDefaults ?? isolatedDefaults()
        let history = FileManager.default.temporaryDirectory
            .appendingPathComponent(suite, isDirectory: true)
        addTeardownBlock { () async throws in
            if FileManager.default.fileExists(atPath: history.path) {
                try FileManager.default.removeItem(at: history)
            }
        }
        let application = ApplicationCoordinator(
            defaults: defaults,
            secrets: IsolatedSecrets(),
            historyDirectory: history,
            backend: backend,
            distributionMode: distributionMode
        )
        application.enablesArchivedFrenchTestFixtures = enablesArchivedFrenchFixtures
        return application
    }
}

extension ApplicationCoordinator {
    /// Legacy isolation fixtures need an available model now that French drafts use an LLM.
    @MainActor
    func generateFrenchFixture(largePrint: Bool) {
        enablesArchivedFrenchTestFixtures = true
        if aiProvider == .ollama {
            ollamaState = OllamaState(installed: true, running: true, message: "Ready")
        }
        generateFrenchPaper(largePrint: largePrint)
    }
}

private final class IsolatedSecrets: SecretStoring {
    private var values: [String: String] = [:]

    func read(_ account: String) -> String { values[account] ?? "" }
    func save(_ value: String, account: String) { values[account] = value }
}
