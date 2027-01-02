// Launch the backend helper and decode its streamed events.

@preconcurrency import Foundation

enum BackendClientError: LocalizedError {
    case backendMissing
    case pythonMissing
    case pythonVenvUnreadable(String)
    case invalidProviderKey
    case shuttingDown

    var errorDescription: String? {
        switch self {
        case .backendMissing:
            "Keldin’s generation service is missing. Reinstall the app."
        case .pythonMissing:
            "Could not find a Python interpreter."
        case .invalidProviderKey:
            String(localized: "Check the provider API key and try again.")
        case .shuttingDown:
            String(localized: "Keldin is closing. No new generation tasks can start.")
        case let .pythonVenvUnreadable(path):
            """
            The local Python environment is not readable: \(path). \
            Use the direct development build or choose a Python environment the app can access.
            """
        }
    }
}

protocol BackendRunning: Sendable {
    func run(
        arguments: [String],
        environment: [String: String],
        onEvent: @escaping @Sendable @MainActor (BackendEvent) -> Void,
        onFinish: @escaping @Sendable @MainActor (Result<Int32, Error>) -> Void
    ) throws -> Process

    func collect(arguments: [String]) async throws -> [BackendEvent]
    func cancel(_ process: Process)
}

extension BackendRunning {
    // Injected backends can supply their own ownership-aware cancellation.
    func cancel(_ process: Process) { process.terminate() }
}

final class BackendClient: BackendRunning, @unchecked Sendable {
    private enum BackendFile {
        static let bundledExecutable = "Contents/Resources/KeldinBackend/KeldinBackend"
        static let bridgeScript = "bridge.py"
        static let localPython = ".venv/bin/python"
        static let localPythonConfig = ".venv/pyvenv.cfg"
        static let rootOverrideEnvironmentKey = "KELDIN_ROOT"
        static let bundleSearchDepth = 8
        static let pythonName = "python3"
        static let fallbackPythonDirectories = ["/usr/bin", "/opt/homebrew/bin", "/usr/local/bin"]
    }

    private let fileManager = FileManager.default
    private let bundleURL: URL
    private let distributionMode: DistributionMode
    private let developmentRoot: URL?
    private let lifecycle: BackendProcessLifecycle
    private let defaults: UserDefaults

    init(
        bundleURL: URL = Bundle.main.bundleURL,
        distributionMode: DistributionMode = .current,
        developmentRoot: URL? = nil,
        lifecycle: BackendProcessLifecycle = .shared,
        defaults: UserDefaults = .standard
    ) {
        self.bundleURL = bundleURL
        self.distributionMode = distributionMode
        self.developmentRoot = developmentRoot
        self.lifecycle = lifecycle
        self.defaults = defaults
    }

    func run(
        arguments: [String],
        environment: [String: String] = [:],
        onEvent: @escaping @Sendable @MainActor (BackendEvent) -> Void,
        onFinish: @escaping @Sendable @MainActor (Result<Int32, Error>) -> Void
    ) throws -> Process {
        let launch = try launchConfiguration(arguments: arguments)
        let process = Process()
        let pipe = Pipe()

        process.executableURL = launch.executable
        process.currentDirectoryURL = launch.workingDirectory
        var launchValues = launchEnvironment(command: arguments.first, overrides: environment)
        let key = launchValues.removeValue(forKey: "KELDIN_API_KEY") ?? ""
        let hasProviderKey = !key.isEmpty && !arguments.contains("--dry-run")
        process.environment = launchValues
        process.arguments = launch.arguments
        if hasProviderKey {
            process.standardInput = try Self.credentialPipe(key)
            process.arguments = launch.arguments + ["--api-key-stdin"]
        }
        let errorPipe = Pipe()
        process.standardOutput = pipe
        process.standardError = errorPipe

        try lifecycle.launch(process)

        Task.detached(priority: .userInitiated) {
            let errorTask = Task.detached {
                Self.readDiagnostic(errorPipe.fileHandleForReading)
            }

            let handle = pipe.fileHandleForReading
            var buffer = BackendEventLineBuffer()
            var reportedStructuredFailure = false
            while true {
                let data = handle.availableData
                if data.isEmpty { break }
                for line in buffer.append(data) {
                    if await Self.emitLine(line, key: key, onEvent: onEvent) {
                        reportedStructuredFailure = true
                    }
                }
            }
            if await Self.emitLine(buffer.finish(), key: key, onEvent: onEvent) {
                reportedStructuredFailure = true
            }

            process.waitUntilExit()
            self.lifecycle.finished(process)
            let stderr = await errorTask.value
            // Stderr is a fallback, not a second error that replaces a coded failure.
            if process.terminationStatus != 0, !reportedStructuredFailure, !stderr.isEmpty {
                // A provider library can include credentials or prompts in its traceback.
                let message = hasProviderKey
                    ? "The generation service stopped (exit code \(process.terminationStatus))."
                    : Self.displayMessage(forBackendError: stderr)
                await onEvent(.error(message: message))
            }
            await onFinish(.success(process.terminationStatus))
        }

        return process
    }

    // Pre-fill a bounded pipe before launch. The child sees only the read end,
    // and launch failures never leave a writer waiting for a consumer.
    private static func credentialPipe(_ key: String) throws -> Pipe {
        guard ProviderKey.isValid(key) else {
            throw BackendClientError.invalidProviderKey
        }
        let pipe = Pipe()
        try pipe.fileHandleForWriting.write(contentsOf: Data(key.utf8))
        try pipe.fileHandleForWriting.close()
        return pipe
    }

    private func launchEnvironment(command: String?, overrides: [String: String] = [:]) -> [String: String] {
        BackendEnvironment.launch(
            command: command,
            inherited: ProcessInfo.processInfo.environment,
            overrides: overrides,
            offline: defaults.bool(forKey: AppStorageKey.offlineMode),
            distributionMode: distributionMode
        )
    }

    func collect(arguments: [String]) async throws -> [BackendEvent] {
        try await Task.detached(priority: .userInitiated) {
            let launch = try self.launchConfiguration(arguments: arguments)
            let process = Process()
            let pipe = Pipe()
            let errorPipe = Pipe()

            process.executableURL = launch.executable
            process.currentDirectoryURL = launch.workingDirectory
            process.arguments = launch.arguments
            process.environment = self.launchEnvironment(command: arguments.first)
            process.standardOutput = pipe
            process.standardError = errorPipe

            try self.lifecycle.launch(process)

            // Drain both pipes while the helper is running. Reading them one after
            // another can deadlock if the helper fills stderr before stdout closes.
            let outputTask = Task.detached {
                Self.readBounded(pipe.fileHandleForReading, limit: 16 * 1024 * 1024)
            }
            let errorTask = Task.detached {
                Self.readDiagnostic(errorPipe.fileHandleForReading)
            }
            process.waitUntilExit()
            self.lifecycle.finished(process)
            let output = await outputTask.value
            let stderr = await errorTask.value
            guard !output.truncated else {
                return [BackendEvent.error(message: "Backend returned unreadable output.")]
            }
            let data = output.data

            var buffer = BackendEventLineBuffer()
            let lines = buffer.append(data) + [buffer.finish()]
            var events = lines.compactMap(Self.event)
            if process.terminationStatus != 0, !events.contains(where: Self.isFailure) {
                let message = stderr.isEmpty
                    ? "The generation service stopped (exit code \(process.terminationStatus))."
                    : Self.displayMessage(forBackendError: stderr)
                events.append(.error(message: message))
            }
            return events
        }.value
    }

    func cancel(_ process: Process) {
        lifecycle.cancel(process)
    }

    struct LaunchConfiguration {
        let executable: URL
        let workingDirectory: URL
        let arguments: [String]
    }

    func launchConfiguration(arguments: [String]) throws -> LaunchConfiguration {
        let bundledExecutable = bundleURL.appendingPathComponent(BackendFile.bundledExecutable)
        if fileManager.isExecutableFile(atPath: bundledExecutable.path) {
            return LaunchConfiguration(
                executable: bundledExecutable,
                workingDirectory: bundledExecutable.deletingLastPathComponent(),
                arguments: arguments
            )
        }

        // Store builds must use their signed, bundled service. A local checkout
        // or environment override is only a development convenience.
        guard distributionMode == .direct else { throw BackendClientError.backendMissing }

        let root = try repositoryRoot()
        return LaunchConfiguration(
            executable: try pythonExecutable(root: root),
            workingDirectory: root,
            arguments: [root.appendingPathComponent(BackendFile.bridgeScript).path] + arguments
        )
    }

    @MainActor
    private static func emitLine(
        _ line: String,
        key: String,
        onEvent: @escaping @Sendable @MainActor (BackendEvent) -> Void
    ) -> Bool {
        if !key.isEmpty && containsCredential(line, key: key) {
            onEvent(.error(message: "Backend returned unreadable output."))
            return true
        }
        guard let event = event(from: line) else { return false }
        onEvent(event)
        return isFailure(event)
    }

    private static func containsCredential(_ line: String, key: String) -> Bool {
        if line.contains(key) { return true }
        // A JSON writer can escape quotes, slashes or Unicode scalars in a secret.
        // Screen decoded strings before any event can reach UI or diagnostics.
        guard line.contains("\\") else { return false }
        guard let payload = try? JSONSerialization.jsonObject(with: Data(line.utf8)) else { return true }
        func containsKey(_ value: Any) -> Bool {
            if let text = value as? String { return text.contains(key) }
            if let array = value as? [Any] { return array.contains(where: containsKey) }
            if let object = value as? [String: Any] {
                return object.contains { $0.key.contains(key) || containsKey($0.value) }
            }
            return false
        }
        return containsKey(payload)
    }

    private static func isFailure(_ event: BackendEvent) -> Bool {
        switch event {
        case .error, .cancelledAfterSave: true
        default: false
        }
    }

    private static func event(from line: String) -> BackendEvent? {
        let trimmed = line.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }
        return (try? BackendEvent(jsonLine: trimmed)) ?? .error(message: "Backend returned unreadable output.")
    }

    private func repositoryRoot() throws -> URL {
        if let developmentRoot {
            guard hasBackendScript(in: developmentRoot) else { throw BackendClientError.backendMissing }
            return developmentRoot
        }
        let environment = ProcessInfo.processInfo.environment
        if let override = KeldinMigration.environmentValue(BackendFile.rootOverrideEnvironmentKey, environment: environment) {
            let url = URL(fileURLWithPath: override)
            if hasBackendScript(in: url) {
                return url
            }
        }

        var sourceRoot = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
        while sourceRoot.path != "/" {
            if hasBackendScript(in: sourceRoot) { return sourceRoot }
            sourceRoot.deleteLastPathComponent()
        }

        var candidate = bundleURL
        for _ in 0..<BackendFile.bundleSearchDepth {
            if hasBackendScript(in: candidate) {
                return candidate
            }
            candidate.deleteLastPathComponent()
        }

        throw BackendClientError.backendMissing
    }

    private func pythonExecutable(root: URL) throws -> URL {
        let localPython = root.appendingPathComponent(BackendFile.localPython)
        if fileManager.isExecutableFile(atPath: localPython.path) {
            let venvConfig = root.appendingPathComponent(BackendFile.localPythonConfig)
            if fileManager.fileExists(atPath: venvConfig.path),
               !fileManager.isReadableFile(atPath: venvConfig.path) {
                if let systemPython = executable(named: BackendFile.pythonName) {
                    return systemPython
                }
                throw BackendClientError.pythonVenvUnreadable(venvConfig.path)
            }
            return localPython
        }

        if let systemPython = executable(named: BackendFile.pythonName) {
            return systemPython
        }

        throw BackendClientError.pythonMissing
    }

    private func hasBackendScript(in root: URL) -> Bool {
        fileManager.fileExists(atPath: root.appendingPathComponent(BackendFile.bridgeScript).path)
    }

    private func executable(named name: String) -> URL? {
        let environmentPaths = ProcessInfo.processInfo.environment["PATH"]?
            .split(separator: ":")
            .map(String.init) ?? []
        let searchPaths = environmentPaths + BackendFile.fallbackPythonDirectories

        for directory in searchPaths {
            let candidate = URL(fileURLWithPath: directory).appendingPathComponent(name)
            if fileManager.isExecutableFile(atPath: candidate.path) {
                return candidate
            }
        }

        return nil
    }

    // Keep draining after the limit so the helper can finish. Diagnostics
    // can use the prefix, but incomplete command responses must be rejected.
    private static func readBounded(_ handle: FileHandle, limit: Int) -> (data: Data, truncated: Bool) {
        var data = Data()
        var truncated = false
        while true {
            let chunk = handle.availableData
            if chunk.isEmpty { return (data, truncated) }
            let available = limit - data.count
            if chunk.count > available { truncated = true }
            data.append(chunk.prefix(available))
        }
    }

    private static func readDiagnostic(_ handle: FileHandle) -> String {
        let prefix = readBounded(handle, limit: 8 * 1024).data
        return String(decoding: prefix, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
    }

    private static func displayMessage(forBackendError error: String) -> String {
        let trimmed = error.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmed.contains("init_import_site"),
           trimmed.contains("pyvenv.cfg"),
           trimmed.contains("Operation not permitted") {
            return "Python could not read the project virtual environment. In Xcode, use the Direct build settings, then run again."
        }

        let maximumLength = 1_200
        guard trimmed.count > maximumLength else { return trimmed }
        return String(trimmed.prefix(maximumLength)) + "\n..."
    }
}
