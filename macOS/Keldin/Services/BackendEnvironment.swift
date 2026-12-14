// Assemble the process environment shared by generation and French runs.

import Foundation

enum BackendEnvironment {
    static func launch(
        command: String?, inherited: [String: String], overrides: [String: String], offline: Bool
    ) -> [String: String] {
        var result = inherited.merging(overrides) { _, value in value }
        // Every private import gets its own local-only process, even when
        // the user has enabled hosted AI for unrelated generation jobs.
        let privateImport = command == "inspect-custom-assessment" || command == "inspect-custom-page-layout"
        if privateImport || offline || inherited["KELDIN_OFFLINE"] == "1" || result["KELDIN_OFFLINE"] == "1" {
            restrictToOffline(&result)
        }
        return result
    }

    /// Apply to the final, merged environment so inherited keys and proxies
    /// cannot override an offline run, including status and benchmark commands.
    static func restrictToOffline(_ environment: inout [String: String]) {
        for key in environment.keys where key.uppercased().hasSuffix("_API_KEY") {
            environment.removeValue(forKey: key)
        }
        for key in ["HF_TOKEN",
                    "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY",
                    "http_proxy", "https_proxy", "all_proxy"] {
            environment.removeValue(forKey: key)
        }
        environment["KELDIN_OFFLINE"] = "1"
        environment["HF_HUB_OFFLINE"] = "1"
        environment["HF_HUB_DISABLE_TELEMETRY"] = "1"
        environment["TRANSFORMERS_OFFLINE"] = "1"
        environment["NO_PROXY"] = "*"
        environment["no_proxy"] = "*"
    }

    /// Keys understood by the Python backend for a single run.
    ///
    /// Callers supply run metadata (job identity, timestamps) so this builder
    /// stays deterministic and testable.
    static func make(
        provider: AIProvider,
        distributionMode: DistributionMode,
        parallelLocalReviews: Bool,
        parallelMLXGeneration: Bool,
        hostedAPIKey: String,
        runMetadata: [String: String] = [:]
    ) -> [String: String] {
        var environment = [
            "KELDIN_PARALLEL_LOCAL_REVIEWS": parallelLocalReviews ? "1" : "0",
            "KELDIN_PARALLEL_MLX_GENERATION": parallelMLXGeneration ? "1" : "0",
        ]
        environment.merge(runMetadata) { _, supplied in supplied }
        switch provider {
        case .ollama:
            break
        case .openAI, .anthropic, .deepSeek:
            environment["KELDIN_API_KEY"] = hostedAPIKey.trimmingCharacters(
                in: .whitespacesAndNewlines
            )
        case .apple:
            environment["HF_HOME"] = AppDefaults.mlxCacheFolder().path
        case .appleIntelligence:
            environment["KELDIN_APPLE_INTELLIGENCE_HELPER"] =
                AppleIntelligenceAvailability.helperURL(
                    distributionMode: distributionMode
                ).path
        }
        return environment
    }
}
