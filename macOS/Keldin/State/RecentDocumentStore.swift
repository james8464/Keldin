// Persist job history and resolve the document artifacts attached to each job.

import Foundation
import Observation

enum GenerationJobState: String, Codable, Equatable {
    case pending
    case running
    case completed
    case cancelled
    case failed
    case interrupted
    case missingArtifacts = "missing-artifacts"
}

struct GenerationConfiguration: Codable, Equatable, Hashable {
    let boardID: String
    let paperID: String
    let provider: String
    let model: String
    let seed: Int?
    let dryRun: Bool
    var educationSystem: String? = nil
    var assessmentID: String? = nil
    var documentLanguage: String? = nil
    var authoringVersion: String? = nil
    // Absent in older records, which never recorded the requested print size.
    var frenchLargePrint: Bool? = nil
}

struct GenerationProvenance: Codable, Equatable {
    let appVersion: String
    let provider: String
    let model: String
    var localReviewWorkers: Int? = nil
    // Requested cap; the provider may fall back to serial execution.
    var localGenerationWorkers: Int? = nil

    var effectiveLocalGenerationWorkers: Int {
        localGenerationWorkers ?? localReviewWorkers ?? 1
    }
}

struct QualificationSnapshot: Codable, Equatable {
    let engineeringValidated: Bool
    let visuallyCalibrated: Bool
    let empiricallyCalibrated: Bool

    subscript(level: CatalogueQualificationLevel) -> Bool {
        switch level {
        case .engineering: engineeringValidated
        case .visual: visuallyCalibrated
        case .empirical: empiricallyCalibrated
        }
    }
}

// Saved failure details contain only app-owned categories, never backend text.
enum GenerationFailureKind: String, Codable, CaseIterable, Hashable {
    case generationFailed = "generation-failed"
    case memoryPaused = "memory-paused"
    case frenchPaperFailed = "french-paper-failed"
    case qualityChecksFailed = "quality-checks-failed"
    case modelSetupRequired = "model-setup-required"
    case publicationFailed = "publication-failed"

    var stageResource: LocalizedStringResource {
        switch self {
        case .generationFailed: "Generation"
        case .memoryPaused: "Waiting for memory"
        case .frenchPaperFailed: "French assessment"
        case .qualityChecksFailed: "Paper checks"
        case .modelSetupRequired: "Model setup"
        case .publicationFailed: "Saving the paper"
        }
    }

    var detailResource: LocalizedStringResource {
        switch self {
        case .generationFailed:
            "The paper could not be completed."
        case .memoryPaused:
            "Keldin paused to protect this Mac’s memory. Close other apps, restore the configuration and create the paper again to reuse any saved work."
        case .frenchPaperFailed:
            "The French paper could not be completed. No successful French paper was recorded for this run."
        case .qualityChecksFailed:
            "The model's draft did not pass the paper checks. Try a stronger model before creating a new paper."
        case .modelSetupRequired:
            "The selected local model needs setup before it can create a paper."
        case .publicationFailed:
            "The paper could not be saved or its history could not be verified. Check storage and folder access before trying again."
        }
    }
}

struct GenerationJobRecord: Codable, Equatable, Identifiable {
    static let currentSchemaVersion = 2

    let schemaVersion: Int
    let id: UUID
    let configuration: GenerationConfiguration
    let provenance: GenerationProvenance
    var state: GenerationJobState
    var artifacts: [GeneratedFile]
    // Keep the historical coding key. These flags have always described the catalogue.
    let qualification: QualificationSnapshot
    var artifactChecks: ArtifactChecks?
    let createdAt: Date
    var updatedAt: Date
    var failureKind: GenerationFailureKind?

    init(
        schemaVersion: Int = currentSchemaVersion,
        id: UUID = UUID(),
        configuration: GenerationConfiguration,
        provenance: GenerationProvenance,
        state: GenerationJobState,
        artifacts: [GeneratedFile],
        qualification: QualificationSnapshot,
        createdAt: Date = Date(),
        updatedAt: Date = Date(),
        failureKind: GenerationFailureKind? = nil,
        artifactChecks: ArtifactChecks? = nil
    ) {
        self.schemaVersion = schemaVersion
        self.id = id
        self.configuration = configuration
        self.provenance = provenance
        self.state = state
        self.artifacts = artifacts
        self.qualification = qualification
        self.createdAt = createdAt
        self.updatedAt = updatedAt
        self.failureKind = failureKind
        self.artifactChecks = artifactChecks
    }

    private enum CodingKeys: String, CodingKey {
        case schemaVersion
        case id
        case configuration
        case provenance
        case state
        case artifacts
        case qualification
        case createdAt
        case updatedAt
        case failureKind
        case artifactChecks
    }

    init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        schemaVersion = try values.decodeIfPresent(Int.self, forKey: .schemaVersion) ?? 0
        id = try values.decode(UUID.self, forKey: .id)
        configuration = try values.decode(GenerationConfiguration.self, forKey: .configuration)
        provenance = try values.decode(GenerationProvenance.self, forKey: .provenance)
        state = try values.decode(GenerationJobState.self, forKey: .state)
        artifacts = try values.decode([GeneratedFile].self, forKey: .artifacts)
        qualification = try values.decode(QualificationSnapshot.self, forKey: .qualification)
        createdAt = try values.decode(Date.self, forKey: .createdAt)
        updatedAt = try values.decode(Date.self, forKey: .updatedAt)
        failureKind = try values.decodeIfPresent(GenerationFailureKind.self, forKey: .failureKind)
        if schemaVersion >= 2 {
            artifactChecks = try values.decodeIfPresent([String: String].self, forKey: .artifactChecks)?
                .compactMapValues(ArtifactCheckState.init(rawValue:))
        } else {
            artifactChecks = nil
        }
    }

    var isAdmissionsPractice: Bool { configuration.educationSystem == "admissions" }

    var historyStateTitle: LocalizedStringResource {
        state == .failed && failureKind == .memoryPaused ? "Paused" : state.titleResource
    }

    var failureDetailResource: LocalizedStringResource? {
        guard state == .failed else { return nil }
        return failureKind?.detailResource ?? "Failure details were not recorded for this run."
    }

    var missingArtifactCount: Int {
        artifacts.lazy.filter { !$0.exists }.count
    }

    var savedArtifactChecks: ArtifactChecks? {
        switch state {
        case .completed, .missingArtifacts: artifactChecks
        default: nil
        }
    }

    var admissionsFormLabel: LocalizedStringResource {
        if let seed = configuration.seed { return "Form \(String(seed)) · Offline" }
        return "Form A · Offline"
    }

    var provenanceSummary: String { provenanceSummary(locale: .current) }

    func provenanceSummary(locale: Locale) -> String {
        func text(_ resource: LocalizedStringResource) -> String {
            String(localized: InterfaceText.localizedResource(resource, locale: locale))
        }
        if isAdmissionsPractice {
            return [
                "\(configuration.boardID) · \(historyPaperTitle(locale: locale)) · \(text(admissionsFormLabel))",
                text("Original practice form with worked answers. Raw marks do not predict an official score."),
                "Keldin \(provenance.appVersion)",
            ].joined(separator: "\n")
        }
        let provider = AIProvider(backendID: configuration.provider)?.title
            ?? configuration.provider
        let seed = configuration.seed.map(String.init) ?? text("Not recorded")
        let source = configuration.dryRun
            ? text("Offline layout preview") : "\(provider) · \(configuration.model)"
        // Labels and states are shared with History and Quality Review.
        let artifactLines = ArtifactCheck.displayed(forPreview: configuration.dryRun).map { check in
            "\(text(check.title)): \(text(check.status(in: savedArtifactChecks)))"
        }
        let catalogueLines = CatalogueQualificationLevel.allCases.map { level in
            "\(text(level.title)): \(text(CatalogueQualificationLevel.status(qualification[level])))"
        }
        return [
            "\(configuration.boardID) · Paper \(configuration.paperID)",
            "\(source) · Seed \(seed)",
            "App version: \(provenance.appVersion)",
            text("Saved artifact checks"),
        ].joined(separator: "\n")
            + "\n" + artifactLines.joined(separator: "\n")
            + "\n" + text("Earlier catalogue checks")
            + "\n" + catalogueLines.joined(separator: "\n")
    }
}

enum RecentDocumentStoreError: LocalizedError, Equatable {
    case unsupportedSchema(Int)
    case noncanonicalFileName

    var errorDescription: String? {
        switch self {
        case let .unsupportedSchema(version):
            "This history item uses unsupported schema version \(version)."
        case .noncanonicalFileName:
            CocoaError(.fileReadInvalidFileName).localizedDescription
        }
    }
}

// Only a successfully restored folder bookmark supplies a move. Picking a
// different output folder must never redirect an existing history entry.
struct OutputFolderMove {
    let previous: URL
    let restored: URL

    func verifiedArtifacts(for job: GenerationJobRecord, history: URL) -> [GeneratedFile]? {
        guard job.state == .completed || job.state == .missingArtifacts,
              previous.isFileURL, restored.isFileURL,
              previous.standardizedFileURL.path != restored.standardizedFileURL.path,
              let paper = job.artifacts.first(where: { $0.role == "question_paper" }) else { return nil }

        let source = paper.url.deletingLastPathComponent()
        let name = source.lastPathComponent
        guard name.hasPrefix("Keldin-"), UUID(uuidString: String(name.dropFirst("Keldin-".count))) != nil,
              source.deletingLastPathComponent().standardizedFileURL.path == previous.standardizedFileURL.path else { return nil }
        let destination = restored.appendingPathComponent(name, isDirectory: true)
        let records = history.appendingPathComponent("Generation records", isDirectory: true)
        let privateFolder = records.appendingPathComponent(job.id.uuidString, isDirectory: true)
        guard [destination, records, privateFolder].allSatisfy(Self.isDirectory) else { return nil }

        var candidates: [GeneratedFile] = []
        for file in job.artifacts {
            guard file.url.isFileURL else { return nil }
            let parent = file.url.deletingLastPathComponent().standardizedFileURL.path
            if file.role == "package_manifest" || file.role == "assessment_package" {
                guard parent == privateFolder.standardizedFileURL.path else { return nil }
                candidates.append(file)
            } else {
                guard parent == source.standardizedFileURL.path else { return nil }
                let url = destination.appendingPathComponent(file.url.lastPathComponent)
                candidates.append(GeneratedFile(id: file.id, role: file.role, url: url,
                    createdAt: file.createdAt, subject: file.subject, paper: file.paper))
            }
        }
        // The private manifest binds this exact job to every public file.
        // Never reconnect part of a paper or match a PDF on name alone.
        guard GenerationQualityReport.loadVerified(for: job, artifacts: candidates) != nil else { return nil }
        return candidates
    }

    private static func isDirectory(_ url: URL) -> Bool {
        let values = try? url.resourceValues(forKeys: [.isDirectoryKey, .isSymbolicLinkKey])
        return values?.isDirectory == true && values?.isSymbolicLink == false
    }
}

@MainActor
@Observable
final class RecentDocumentStore {
    private static let recordByteLimit = 8 * 1024 * 1024

    private(set) var records: [GenerationJobRecord] = []
    private(set) var quarantinedRecordCount = 0
    private(set) var retentionFailureIDs: [UUID] = []
    private(set) var retentionLimit: Int

    @ObservationIgnored private let directory: URL
    @ObservationIgnored private let fileManager: FileManager
    @ObservationIgnored private let clock: AppClock
    @ObservationIgnored private let defaults: UserDefaults
    @ObservationIgnored private let recordWriter: (Data, URL) throws -> Void
    @ObservationIgnored private let recordRemover: (URL) throws -> Void

    init(
        directory: URL,
        retentionLimit: Int,
        fileManager: FileManager = .default,
        clock: AppClock = SystemAppClock(),
        defaults: UserDefaults = .standard,
        recordRemover: @escaping (URL) throws -> Void = { url in
            try FileManager.default.removeItem(at: url)
        },
        recordWriter: @escaping (Data, URL) throws -> Void = { data, url in
            try data.write(to: url, options: [.atomic])
        }
    ) {
        self.directory = directory
        self.retentionLimit = max(1, retentionLimit)
        self.fileManager = fileManager
        self.clock = clock
        self.defaults = defaults
        self.recordWriter = recordWriter
        self.recordRemover = recordRemover
    }

    func load(outputMove: OutputFolderMove? = nil) throws {
        try fileManager.createDirectory(at: directory, withIntermediateDirectories: true)
        let urls = try fileManager.contentsOfDirectory(
            at: directory,
            includingPropertiesForKeys: nil
        ).filter { $0.pathExtension == "json" }
        var loaded: [GenerationJobRecord] = []
        quarantinedRecordCount = 0
        for url in urls {
            // Access failures do not make a record corrupt. Keep reads and
            // migration writes outside the structural-validation catch.
            let data = try BoundedFileReader.read(url, maxBytes: Self.recordByteLimit)
            var record: GenerationJobRecord
            do {
                record = try JSONDecoder.keldin.decode(GenerationJobRecord.self, from: data)
                if !(0 ... GenerationJobRecord.currentSchemaVersion).contains(record.schemaVersion) {
                    throw RecentDocumentStoreError.unsupportedSchema(record.schemaVersion)
                }
            } catch is DecodingError {
                try quarantine(url)
                continue
            } catch RecentDocumentStoreError.unsupportedSchema(_) {
                try quarantine(url)
                continue
            }
            guard url.lastPathComponent == fileURL(for: record.id).lastPathComponent else {
                // A valid record under another name must not overwrite its
                // canonical peer or reappear after removal. Keep it untouched.
                throw RecentDocumentStoreError.noncanonicalFileName
            }
            let original = record.artifacts
            let moved = outputMove?.verifiedArtifacts(for: record, history: directory)
            let relocated = moved ?? original.map { KeldinMigration.relocatedArtifact($0, defaults: defaults) }
            var needsWrite = relocated != record.artifacts
            record.artifacts = relocated
            if record.schemaVersion == 0 {
                record = GenerationJobRecord(
                    id: record.id,
                    configuration: record.configuration,
                    provenance: record.provenance,
                    state: record.state,
                    artifacts: record.artifacts,
                    qualification: record.qualification,
                    createdAt: record.createdAt,
                    updatedAt: record.updatedAt,
                    failureKind: record.failureKind
                )
                needsWrite = true
            }
            if record.state == .running {
                record.state = .interrupted
                record.updatedAt = clock.now
                needsWrite = true
            } else if (record.state == .completed || record.state == .missingArtifacts),
                      !record.artifacts.isEmpty {
                // External volumes and folder permissions can return between launches.
                let current: GenerationJobState = record.missingArtifactCount > 0 ? .missingArtifacts : .completed
                if current != record.state {
                    record.state = current
                    record.updatedAt = clock.now
                    needsWrite = true
                }
            }
            if needsWrite {
                try write(record)
                if moved != nil { updateHiddenPaths(from: original, to: relocated) }
            }
            loaded.append(record)
        }
        records = loaded.sorted(by: Self.newestFirst)
        enforceRetention()
    }

    private func updateHiddenPaths(from original: [GeneratedFile], to moved: [GeneratedFile]) {
        let key = AppStorageKey.hiddenRecentDocumentPaths
        guard let paths = defaults.stringArray(forKey: key), !paths.isEmpty else { return }
        var hidden = Set(paths)
        for (old, new) in zip(original, moved) where old.url != new.url {
            if hidden.remove(old.url.standardizedFileURL.path) != nil {
                hidden.insert(new.url.standardizedFileURL.path)
            }
        }
        if hidden != Set(paths) { defaults.set(hidden.sorted(), forKey: key) }
    }

    func save(_ record: GenerationJobRecord) throws {
        var record = record
        record.updatedAt = max(record.updatedAt, record.createdAt)
        try fileManager.createDirectory(at: directory, withIntermediateDirectories: true)
        try write(record)
        records.removeAll { $0.id == record.id }
        records.append(record)
        records.sort(by: Self.newestFirst)
        enforceRetention()
    }

    func remove(_ record: GenerationJobRecord) throws {
        try removeRecordFile(for: record.id)
        records.removeAll { $0.id == record.id }
        retentionFailureIDs.removeAll { $0 == record.id }
    }

    func updateRetentionLimit(_ value: Int) {
        retentionLimit = max(1, value)
        enforceRetention()
    }

    func duplicateConfiguration(
        of record: GenerationJobRecord,
        newSeed: Int? = nil
    ) -> GenerationJobRecord {
        let configuration = GenerationConfiguration(
            boardID: record.configuration.boardID,
            paperID: record.configuration.paperID,
            provider: record.configuration.provider,
            model: record.configuration.model,
            seed: newSeed ?? record.configuration.seed,
            dryRun: record.configuration.dryRun,
            educationSystem: record.configuration.educationSystem,
            assessmentID: record.configuration.assessmentID,
            documentLanguage: record.configuration.documentLanguage,
            authoringVersion: record.configuration.authoringVersion,
            frenchLargePrint: record.configuration.frenchLargePrint
        )
        return GenerationJobRecord(
            configuration: configuration,
            provenance: record.provenance,
            state: .pending,
            artifacts: [],
            qualification: record.qualification,
            createdAt: clock.now,
            updatedAt: clock.now
        )
    }

    private func write(_ record: GenerationJobRecord) throws {
        let data = try JSONEncoder.keldin.encode(record)
        guard data.count <= Self.recordByteLimit else { throw CocoaError(.fileReadTooLarge) }
        try recordWriter(data, fileURL(for: record.id))
    }

    private func enforceRetention() {
        retentionFailureIDs = []
        guard records.count > retentionLimit else { return }
        var removed = Set<UUID>()
        for record in records.dropFirst(retentionLimit) {
            do {
                try removeRecordFile(for: record.id)
                removed.insert(record.id)
            } catch {
                retentionFailureIDs.append(record.id)
            }
        }
        // Saving a new record has already committed. Cleanup failures must not
        // turn that successful save into a failed generation start.
        records.removeAll { removed.contains($0.id) }
    }

    private func removeRecordFile(for id: UUID) throws {
        do {
            try recordRemover(fileURL(for: id))
        } catch let error as CocoaError where error.code == .fileNoSuchFile {
            // Another process or the user may already have removed the item.
        }
    }

    private func quarantine(_ url: URL) throws {
        let quarantineDirectory = directory.appendingPathComponent(
            "Quarantine",
            isDirectory: true
        )
        try fileManager.createDirectory(
            at: quarantineDirectory,
            withIntermediateDirectories: true
        )
        let destination = quarantineDirectory.appendingPathComponent(
            "\(url.deletingPathExtension().lastPathComponent)-\(UUID().uuidString).json"
        )
        try fileManager.moveItem(at: url, to: destination)
        quarantinedRecordCount += 1
    }

    private func fileURL(for id: UUID) -> URL {
        directory.appendingPathComponent("\(id.uuidString).json")
    }

    private static func newestFirst(
        _ lhs: GenerationJobRecord,
        _ rhs: GenerationJobRecord
    ) -> Bool {
        if lhs.createdAt == rhs.createdAt {
            return lhs.id.uuidString < rhs.id.uuidString
        }
        return lhs.createdAt > rhs.createdAt
    }
}

private extension JSONEncoder {
    static var keldin: JSONEncoder {
        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .iso8601
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
        return encoder
    }
}

private extension JSONDecoder {
    static var keldin: JSONDecoder {
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .iso8601
        return decoder
    }
}
