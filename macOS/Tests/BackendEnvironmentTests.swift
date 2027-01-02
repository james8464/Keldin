import XCTest
@testable import Keldin

final class BackendEnvironmentTests: XCTestCase {
    func testStoreHelperInheritsSystemContextOnly() {
        let environment = BackendEnvironment.launch(
            command: "benchmark",
            inherited: [
                "HOME": "/container", "LC_ALL": "en_GB.UTF-8", "PATH": "/custom",
                "PYTHONPATH": "fixture", "KELDIN_APPLE_INTELLIGENCE_HELPER": "fixture",
                "HF_ENDPOINT": "fixture", "GITHUB_TOKEN": "fixture",
            ],
            overrides: ["KELDIN_API_KEY": "fixture"], offline: false, distributionMode: .appStore
        )
        XCTAssertFalse(environment.values.contains("fixture"))
        XCTAssertEqual(environment["HOME"], "/container")
        XCTAssertEqual(environment["LC_ALL"], "en_GB.UTF-8")
        XCTAssertEqual(environment["PATH"], "/usr/bin:/bin:/usr/sbin:/sbin")
    }

    func testOnlyExplicitGenerationKeyReachesProvider() {
        for mode in [DistributionMode.direct, .appStore] {
            for command in ["generate", "generate-assessment"] {
                let environment = BackendEnvironment.launch(
                    command: command,
                    inherited: ["OPENAI_API_KEY": "ambient", "HF_TOKEN": "ambient", "KELDIN_API_KEY": "ambient"],
                    overrides: ["KELDIN_API_KEY": "selected"], offline: false, distributionMode: mode
                )
                XCTAssertFalse(environment.values.contains("ambient"))
                XCTAssertEqual(environment["KELDIN_API_KEY"], "selected")
                XCTAssertEqual(environment["HF_HUB_DISABLE_TELEMETRY"], "1")
                XCTAssertEqual(environment["HF_HUB_DISABLE_IMPLICIT_TOKEN"], "1")
            }
        }
    }

    func testLocalProviderUsesOnlyLocalSettings() {
        let environment = BackendEnvironment.make(
            provider: .ollama,
            distributionMode: .direct,
            parallelLocalReviews: true,
            parallelMLXGeneration: false,
            hostedAPIKey: "unused-key"
        )

        XCTAssertEqual(environment["KELDIN_PARALLEL_LOCAL_REVIEWS"], "1")
        XCTAssertEqual(environment["KELDIN_PARALLEL_MLX_GENERATION"], "0")
        XCTAssertNil(environment["KELDIN_API_KEY"])
        XCTAssertNil(environment["HF_HOME"])
    }

    func testHostedProviderUsesTrimmedKeyAndRunMetadata() {
        let environment = BackendEnvironment.make(
            provider: .openAI,
            distributionMode: .direct,
            parallelLocalReviews: false,
            parallelMLXGeneration: false,
            hostedAPIKey: "  key-123  ",
            runMetadata: ["KELDIN_JOB_ID": "job-1"]
        )

        XCTAssertEqual(environment["KELDIN_API_KEY"], "key-123")
        XCTAssertEqual(environment["KELDIN_JOB_ID"], "job-1")
        XCTAssertEqual(environment["KELDIN_PARALLEL_LOCAL_REVIEWS"], "0")
    }

    func testAppleProviderUsesManagedCacheFolder() {
        let environment = BackendEnvironment.make(
            provider: .apple,
            distributionMode: .direct,
            parallelLocalReviews: false,
            parallelMLXGeneration: false,
            hostedAPIKey: ""
        )

        XCTAssertEqual(
            environment["HF_HOME"],
            AppDefaults.mlxCacheFolder().path
        )
        XCTAssertNil(environment["KELDIN_API_KEY"])
    }

    func testAvailabilityProbeInheritsOnlySystemContextAndForcesOffline() {
        let environment = AppleIntelligenceAvailability.probeEnvironment(inherited: [
            "PATH": "fixture", "HOME": "/container", "LC_ALL": "fr_FR.UTF-8",
            "HF_TOKEN": "fixture", "UNKNOWN_API_KEY": "fixture", "KELDIN_API_KEY": "fixture",
            "HTTPS_PROXY": "fixture", "KELDIN_APPLE_INTELLIGENCE_HELPER": "fixture",
            "KELDIN_OFFLINE": "0", "GITHUB_TOKEN": "fixture",
        ])
        XCTAssertFalse(environment.values.contains("fixture"))
        XCTAssertEqual(environment["PATH"], "/usr/bin:/bin:/usr/sbin:/sbin")
        XCTAssertEqual(environment["HOME"], "/container")
        XCTAssertEqual(environment["LC_ALL"], "fr_FR.UTF-8")
        XCTAssertEqual(environment["KELDIN_OFFLINE"], "1")
        XCTAssertEqual(environment["NO_PROXY"], "*")
    }

    func testAppleIntelligenceUsesDistributionHelperPath() {
        let environment = BackendEnvironment.make(
            provider: .appleIntelligence,
            distributionMode: .direct,
            parallelLocalReviews: false,
            parallelMLXGeneration: false,
            hostedAPIKey: ""
        )

        XCTAssertEqual(
            environment["KELDIN_APPLE_INTELLIGENCE_HELPER"],
            AppleIntelligenceAvailability.helperURL(distributionMode: .direct).path
        )
    }
}
