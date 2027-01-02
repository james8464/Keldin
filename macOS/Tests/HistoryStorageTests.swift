import CryptoKit
import Foundation
import XCTest
@testable import Keldin

final class HistoryStorageTests: XCTestCase {
    private var directory: URL!

    override func setUpWithError() throws {
        directory = FileManager.default.temporaryDirectory.appendingPathComponent("KeldinHistoryStorage-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
    }

    override func tearDownWithError() throws {
        if let directory { try FileManager.default.removeItem(at: directory) }
    }

    @MainActor
    func testLargeValidRecordLoadsAndOversizedRecordStaysRecoverable() throws {
        let job = record()
        let url = recordURL(job)
        var bytes = try encoded(job)
        bytes.append(Data(repeating: 32, count: 1024 * 1024))
        try bytes.write(to: url)
        let store = RecentDocumentStore(directory: directory, retentionLimit: 10)
        try store.load()
        XCTAssertEqual(store.records.map(\.id), [job.id])
        let prior = store.records

        bytes.append(Data(repeating: 32, count: 8 * 1024 * 1024))
        try bytes.write(to: url)
        XCTAssertThrowsError(try store.load()) { error in
            XCTAssertEqual((error as? CocoaError)?.code, .fileReadTooLarge)
        }
        XCTAssertEqual(store.records, prior)
        XCTAssertEqual(store.quarantinedRecordCount, 0)
        XCTAssertEqual(try Data(contentsOf: url), bytes)
    }

    @MainActor
    func testHistoryRejectsSymbolicLinksButQuarantinesEmptyFiles() throws {
        let job = record()
        let url = recordURL(job)
        let target = directory.appendingPathComponent("source")
        let bytes = try encoded(job)
        try bytes.write(to: target)
        try FileManager.default.createSymbolicLink(at: url, withDestinationURL: target)
        let store = RecentDocumentStore(directory: directory, retentionLimit: 10)
        XCTAssertThrowsError(try store.load())
        XCTAssertTrue(store.records.isEmpty)
        XCTAssertEqual(store.quarantinedRecordCount, 0)
        XCTAssertEqual(try Data(contentsOf: target), bytes)

        try FileManager.default.removeItem(at: url)
        try Data().write(to: url)
        try store.load()
        XCTAssertEqual(store.quarantinedRecordCount, 1)
    }

    @MainActor
    func testNoncanonicalValidRecordFailsClosedWithoutBeingQuarantinedOrRewritten() throws {
        let valid = record()
        let bytes = try encoded(valid)
        let unexpected = directory.appendingPathComponent("renamed.json")
        try bytes.write(to: unexpected)
        let store = RecentDocumentStore(directory: directory, retentionLimit: 10)

        XCTAssertThrowsError(try store.load()) { error in
            XCTAssertEqual(error as? RecentDocumentStoreError, .noncanonicalFileName)
        }

        XCTAssertEqual(try Data(contentsOf: unexpected), bytes)
        XCTAssertFalse(FileManager.default.fileExists(atPath: recordURL(valid).path))
        XCTAssertTrue(store.records.isEmpty)
        XCTAssertEqual(store.quarantinedRecordCount, 0)
        XCTAssertFalse(FileManager.default.fileExists(atPath: directory.appendingPathComponent("Quarantine").path))
    }

    @MainActor
    func testNoncanonicalRunningRecordCannotOverwriteItsCanonicalPeerOrPublishDuplicates() throws {
        let canonical = record()
        let canonicalBytes = try encoded(canonical)
        try canonicalBytes.write(to: recordURL(canonical))
        var writes = 0
        let store = RecentDocumentStore(directory: directory, retentionLimit: 10, recordWriter: { data, url in
            writes += 1
            try data.write(to: url, options: .atomic)
        })
        try store.load()
        let prior = store.records
        var duplicate = canonical
        duplicate.state = .running
        let duplicateBytes = try encoded(duplicate)
        let unexpected = directory.appendingPathComponent("copied-record.json")
        try duplicateBytes.write(to: unexpected)

        XCTAssertThrowsError(try store.load()) { error in
            XCTAssertEqual(error as? RecentDocumentStoreError, .noncanonicalFileName)
        }

        XCTAssertEqual(store.records, prior)
        XCTAssertEqual(writes, 0)
        XCTAssertEqual(try Data(contentsOf: recordURL(canonical)), canonicalBytes)
        XCTAssertEqual(try Data(contentsOf: unexpected), duplicateBytes)
        XCTAssertEqual(store.quarantinedRecordCount, 0)
    }

    @MainActor
    func testRunningRecordWriteFailurePreservesValidHistory() throws {
        try assertFailedLoadPreservesRecord(record(state: .running))
    }

    @MainActor
    func testSchemaMigrationWriteFailurePreservesValidHistory() throws {
        try assertFailedLoadPreservesRecord(record(schemaVersion: 0))
    }

    @MainActor
    func testMissingArtifactStateWriteFailurePreservesValidHistory() throws {
        let file = GeneratedFile(role: "question_paper", url: directory.appendingPathComponent("missing.pdf"))
        try assertFailedLoadPreservesRecord(record(artifacts: [file]))
    }

    @MainActor
    func testRelocatedArtifactWriteFailurePreservesValidHistory() throws {
        let oldRoot = directory.appendingPathComponent("legacy", isDirectory: true)
        let newRoot = directory.appendingPathComponent("migrated", isDirectory: true)
        try FileManager.default.createDirectory(at: oldRoot, withIntermediateDirectories: true)
        try FileManager.default.createDirectory(at: newRoot, withIntermediateDirectories: true)
        let originalPDF = Data("unchanged PDF bytes".utf8)
        try originalPDF.write(to: oldRoot.appendingPathComponent("question.pdf"))
        let newPDF = newRoot.appendingPathComponent("question.pdf")
        try originalPDF.write(to: newPDF)
        let defaults = isolatedDefaults()
        defaults.set(
            [oldRoot.standardizedFileURL.path: newRoot.standardizedFileURL.path],
            forKey: KeldinMigration.artifactMappingsKey
        )
        let file = GeneratedFile(role: "question_paper", url: oldRoot.appendingPathComponent("question.pdf"))

        try assertFailedLoadPreservesRecord(record(artifacts: [file]), defaults: defaults)

        XCTAssertEqual(try Data(contentsOf: newPDF), originalPDF)
    }

    @MainActor
    func testLegacyRunningRecordWithRelocationIsRewrittenOnce() throws {
        let oldRoot = directory.appendingPathComponent("legacy", isDirectory: true)
        let newRoot = directory.appendingPathComponent("migrated", isDirectory: true)
        try FileManager.default.createDirectory(at: oldRoot, withIntermediateDirectories: true)
        try FileManager.default.createDirectory(at: newRoot, withIntermediateDirectories: true)
        let newPDF = newRoot.appendingPathComponent("question.pdf")
        let pdfBytes = Data("preserved migrated PDF".utf8)
        try pdfBytes.write(to: oldRoot.appendingPathComponent("question.pdf"))
        try pdfBytes.write(to: newPDF)
        let defaults = isolatedDefaults()
        defaults.set(
            [oldRoot.standardizedFileURL.path: newRoot.standardizedFileURL.path],
            forKey: KeldinMigration.artifactMappingsKey
        )
        let artifact = GeneratedFile(
            role: "question_paper", url: oldRoot.appendingPathComponent("question.pdf"),
            createdAt: Date(timeIntervalSince1970: 100)
        )
        let original = record(schemaVersion: 0, state: .running, artifacts: [artifact])
        try encoded(original).write(to: recordURL(original))
        let now = Date(timeIntervalSince1970: 200)
        var rewrites: [GenerationJobRecord] = []
        let store = RecentDocumentStore(
            directory: directory, retentionLimit: 10,
            clock: HistoryStorageClock(now: now), defaults: defaults,
            recordWriter: { data, url in
                let decoder = JSONDecoder()
                decoder.dateDecodingStrategy = .iso8601
                rewrites.append(try decoder.decode(GenerationJobRecord.self, from: data))
                try data.write(to: url, options: [.atomic])
            }
        )

        try store.load()

        XCTAssertEqual(rewrites.count, 1)
        XCTAssertEqual(rewrites, store.records)
        let migrated = try XCTUnwrap(store.records.first)
        XCTAssertEqual(migrated.id, original.id)
        XCTAssertEqual(migrated.schemaVersion, GenerationJobRecord.currentSchemaVersion)
        XCTAssertEqual(migrated.state, .interrupted)
        XCTAssertEqual(migrated.updatedAt, now)
        XCTAssertEqual(migrated.createdAt, original.createdAt)
        XCTAssertEqual(migrated.artifacts.map(\.id), [artifact.id])
        XCTAssertEqual(migrated.artifacts.map(\.url), [newPDF])
        XCTAssertEqual(try Data(contentsOf: newPDF), pdfBytes)
    }

    @MainActor
    func testLegacyPreviewAndLivePreserveCatalogueFlagsAndOriginalPDFsWithoutAddingPasses() throws {
        let pdf = directory.appendingPathComponent("question.pdf")
        let pdfBytes = Data("preserved historical document".utf8)
        try pdfBytes.write(to: pdf)
        let artifact = GeneratedFile(role: "question_paper", url: pdf)
        let store = RecentDocumentStore(directory: directory, retentionLimit: 10, defaults: isolatedDefaults())
        for preview in [true, false] {
            let old = record(schemaVersion: 1, artifacts: [artifact], preview: preview, catalogueVisual: true)
            let bytes = try encoded(old)
            try bytes.write(to: recordURL(old))
            try store.load()

            let loaded = try XCTUnwrap(store.records.first { $0.id == old.id })
            XCTAssertTrue(loaded.qualification.visuallyCalibrated)
            XCTAssertNil(loaded.savedArtifactChecks)
            XCTAssertEqual(loaded.artifacts.first?.url, pdf)
            XCTAssertEqual(loaded.state, .completed)
            XCTAssertEqual(try Data(contentsOf: recordURL(old)), bytes)
            XCTAssertEqual(try Data(contentsOf: pdf), pdfBytes)
            let summary = loaded.provenanceSummary(locale: Locale(identifier: "en"))
            XCTAssertTrue(summary.contains("Visual qualification of this file: Not recorded"))
            XCTAssertTrue(summary.contains("Visual: Qualified"))
        }
    }

    @MainActor
    func testOnlyMatchingPublishedBytesAddArtifactChecks() throws {
        let store = RecentDocumentStore(directory: directory, retentionLimit: 10, defaults: isolatedDefaults())
        let coordinator = GenerationCoordinator(history: store)
        for preview in [true, false] {
            let job = record(state: .pending, preview: preview, catalogueVisual: true)
            let published = try writePackage(for: job)
            try coordinator.begin(job)
            XCTAssertNil(store.records.first { $0.id == job.id }?.savedArtifactChecks)
            let report = try XCTUnwrap(coordinator.complete(expectedJobID: job.id, artifacts: published))
            XCTAssertEqual(report.artifactChecks?[.pdf], .passed)
            try store.load()
            let completed = try XCTUnwrap(store.records.first { $0.id == job.id })
            XCTAssertEqual(completed.savedArtifactChecks?[.visual], .notRun)
            XCTAssertNil(store.duplicateConfiguration(of: completed).artifactChecks)
            let summary = completed.provenanceSummary(locale: Locale(identifier: "en"))
            XCTAssertTrue(summary.contains("PDF validation: Passed"))
            XCTAssertTrue(summary.contains("Visual qualification of this file: Not run"))
            XCTAssertTrue(summary.contains("Earlier catalogue checks"))
            XCTAssertTrue(summary.contains("Visual: Qualified"))
        }
        let validForAnotherJob = try writePackage(for: record(state: .pending))
        let second = record(state: .pending)
        try coordinator.begin(second)
        XCTAssertNil(try coordinator.complete(expectedJobID: second.id, artifacts: validForAnotherJob))
        XCTAssertNil(store.records.first { $0.id == second.id }?.savedArtifactChecks)

        let third = record(state: .pending)
        let replaced = try writePackage(for: third)
        try Data("tampered".utf8).write(to: replaced[0].url)
        try coordinator.begin(third)
        XCTAssertNil(try coordinator.complete(expectedJobID: third.id, artifacts: replaced))
        XCTAssertNil(store.records.first { $0.id == third.id }?.savedArtifactChecks)
    }

    @MainActor
    func testStagedArtifactChecksDoNotSurviveCancellationOrFailure() throws {
        let store = RecentDocumentStore(directory: directory, retentionLimit: 10, defaults: isolatedDefaults())
        let coordinator = GenerationCoordinator(history: store)
        for terminalState in [GenerationJobState.cancelled, .failed] {
            var job = record(state: .pending, preview: true, catalogueVisual: true)
            job.artifactChecks = ["pdf": .passed]
            let staged = try writePackage(for: job)
            try coordinator.begin(job)
            XCTAssertNil(coordinator.activeJob?.artifactChecks)
            for file in staged {
                coordinator.receive(.file(role: file.role, path: file.url.path), expectedJobID: job.id)
            }
            if terminalState == .cancelled {
                try coordinator.cancel(expectedJobID: job.id)
            } else {
                try coordinator.fail(message: "fixture failure", expectedJobID: job.id)
            }
            let saved = try XCTUnwrap(store.records.first { $0.id == job.id })
            XCTAssertEqual(saved.state, terminalState)
            XCTAssertNil(saved.artifactChecks)
            XCTAssertTrue(saved.artifacts.isEmpty)
        }
    }

    @MainActor
    func testReadFailureDoesNotQuarantineAHistoryEntry() throws {
        let entry = directory.appendingPathComponent("unreadable.json", isDirectory: true)
        try FileManager.default.createDirectory(at: entry, withIntermediateDirectories: true)
        let child = entry.appendingPathComponent("preserved.json")
        let original = Data("preserve this storage failure".utf8)
        try original.write(to: child)
        let store = RecentDocumentStore(directory: directory, retentionLimit: 10)

        XCTAssertThrowsError(try store.load())

        XCTAssertEqual(try? Data(contentsOf: child), original)
        XCTAssertFalse(FileManager.default.fileExists(atPath: directory.appendingPathComponent("Quarantine").path))
        XCTAssertEqual(store.quarantinedRecordCount, 0)
        XCTAssertTrue(store.records.isEmpty)
    }

    @MainActor
    func testCorruptJSONAndUnsupportedSchemaStillQuarantine() throws {
        let valid = record()
        try encoded(valid).write(to: recordURL(valid))
        let unsupported = record(schemaVersion: GenerationJobRecord.currentSchemaVersion + 1)
        let unsupportedBytes = try encoded(unsupported)
        try unsupportedBytes.write(to: recordURL(unsupported))
        let corruptURL = directory.appendingPathComponent("corrupt.json")
        let corruptBytes = Data("{broken JSON".utf8)
        try corruptBytes.write(to: corruptURL)
        let store = RecentDocumentStore(directory: directory, retentionLimit: 10)

        try store.load()

        XCTAssertEqual(store.records, [valid])
        XCTAssertEqual(store.quarantinedRecordCount, 2)
        XCTAssertFalse(FileManager.default.fileExists(atPath: recordURL(unsupported).path))
        XCTAssertFalse(FileManager.default.fileExists(atPath: corruptURL.path))
        let quarantined = try FileManager.default.contentsOfDirectory(
            at: directory.appendingPathComponent("Quarantine"), includingPropertiesForKeys: nil
        )
        XCTAssertEqual(quarantined.count, 2)
        let bytes = try quarantined.map { try Data(contentsOf: $0) }
        XCTAssertTrue(bytes.contains(corruptBytes))
        XCTAssertTrue(bytes.contains(unsupportedBytes))
    }

    @MainActor
    private func assertFailedLoadPreservesRecord(_ failing: GenerationJobRecord, defaults: UserDefaults? = nil) throws {
        let existing = record()
        try encoded(existing).write(to: recordURL(existing))
        var writeAttempts = 0
        let store = RecentDocumentStore(directory: directory, retentionLimit: 10, defaults: defaults ?? isolatedDefaults(), recordWriter: { _, _ in
            writeAttempts += 1
            throw InjectedHistoryFailure.write
        })
        try store.load()
        let previousRecords = store.records
        let original = try encoded(failing)
        let originalURL = recordURL(failing)
        try original.write(to: originalURL)

        XCTAssertThrowsError(try store.load()) { error in
            XCTAssertEqual(error as? InjectedHistoryFailure, .write)
        }

        XCTAssertEqual(writeAttempts, 1)
        XCTAssertEqual(try? Data(contentsOf: originalURL), original)
        XCTAssertEqual(store.records, previousRecords)
        XCTAssertEqual(store.quarantinedRecordCount, 0)
        XCTAssertFalse(FileManager.default.fileExists(atPath: directory.appendingPathComponent("Quarantine").path))
    }

    private func record(
        schemaVersion: Int = GenerationJobRecord.currentSchemaVersion,
        state: GenerationJobState = .completed,
        artifacts: [GeneratedFile] = [],
        preview: Bool = false,
        catalogueVisual: Bool = false
    ) -> GenerationJobRecord {
        let date = Date(timeIntervalSince1970: 100)
        return GenerationJobRecord(
            schemaVersion: schemaVersion,
            configuration: GenerationConfiguration(
                boardID: "economics-aqa", paperID: "1", provider: "ollama", model: "fixture", seed: 1, dryRun: preview
            ),
            provenance: GenerationProvenance(appVersion: "test", provider: "ollama", model: "fixture"),
            state: state, artifacts: artifacts,
            qualification: QualificationSnapshot(
                engineeringValidated: false, visuallyCalibrated: catalogueVisual, empiricallyCalibrated: false
            ),
            createdAt: date, updatedAt: date
        )
    }

    @MainActor
    func testRestoredFolderFollowsOnlyAnIntactPublicationAndKeepsHiddenRecents() throws {
        let (store, job, oldRoot, newRoot, defaults) = try movedPublication()
        let hidden = try XCTUnwrap(job.artifacts.first { $0.role == "question_paper" })
        defaults.set([hidden.url.path, "/unrelated"], forKey: AppStorageKey.hiddenRecentDocumentPaths)
        try store.load()
        XCTAssertEqual(store.records.first?.state, .missingArtifacts)
        try store.load(outputMove: OutputFolderMove(previous: oldRoot, restored: newRoot))
        let restored = try XCTUnwrap(store.records.first)
        XCTAssertEqual(restored.state, .completed)
        XCTAssertEqual(restored.artifacts.map(\.id), job.artifacts.map(\.id))
        let updated = try XCTUnwrap(restored.artifacts.first { $0.id == hidden.id })
        XCTAssertEqual(updated.url.deletingLastPathComponent().deletingLastPathComponent().path, newRoot.path)
        XCTAssertEqual(Set(defaults.stringArray(forKey: AppStorageKey.hiddenRecentDocumentPaths) ?? []),
                       [updated.url.path, "/unrelated"])
        XCTAssertNotNil(GenerationQualityReport.loadVerified(for: restored, artifacts: restored.artifacts))
        try store.load()
        XCTAssertEqual(store.records, [restored])
    }

    @MainActor
    func testRestoredFolderRefusesReplacedFilesAndSymlinkedPublication() throws {
        let (store, job, oldRoot, newRoot, _) = try movedPublication()
        let move = OutputFolderMove(previous: oldRoot, restored: newRoot)
        let original = try XCTUnwrap(job.artifacts.first { $0.role == "question_paper" })
        let published = newRoot.appendingPathComponent(original.url.deletingLastPathComponent().lastPathComponent)
        let paper = published.appendingPathComponent(original.url.lastPathComponent)
        let data = try Data(contentsOf: paper)
        try Data(repeating: 0, count: data.count).write(to: paper)
        try store.load(outputMove: move)
        XCTAssertEqual(store.records.first?.artifacts, job.artifacts)
        XCTAssertEqual(store.records.first?.state, .missingArtifacts)

        try data.write(to: paper)
        let outside = directory.appendingPathComponent("outside")
        try FileManager.default.moveItem(at: published, to: outside)
        try FileManager.default.createSymbolicLink(at: published, withDestinationURL: outside)
        try store.load(outputMove: move)
        XCTAssertEqual(store.records.first?.artifacts, job.artifacts)
        XCTAssertEqual(store.records.first?.state, .missingArtifacts)
    }

    @MainActor
    func testUnrelatedFolderAndUncommittedMoveCannotRedirectHistory() throws {
        let (store, job, oldRoot, newRoot, defaults) = try movedPublication()
        let unrelated = directory.appendingPathComponent("Other output")
        try store.load(outputMove: OutputFolderMove(previous: unrelated, restored: newRoot))
        XCTAssertEqual(store.records.first?.artifacts, job.artifacts)
        let original = try Data(contentsOf: recordURL(job))
        let hidden = try XCTUnwrap(job.artifacts.first { $0.role == "question_paper" }).url.path
        defaults.set([hidden], forKey: AppStorageKey.hiddenRecentDocumentPaths)
        let failing = RecentDocumentStore(directory: directory, retentionLimit: 10, defaults: defaults,
                                          recordWriter: { _, _ in throw InjectedHistoryFailure.write })
        XCTAssertThrowsError(try failing.load(outputMove: OutputFolderMove(previous: oldRoot, restored: newRoot)))
        XCTAssertEqual(try Data(contentsOf: recordURL(job)), original)
        XCTAssertEqual(defaults.stringArray(forKey: AppStorageKey.hiddenRecentDocumentPaths), [hidden])
    }

    @MainActor
    private func movedPublication() throws -> (RecentDocumentStore, GenerationJobRecord, URL, URL, UserDefaults) {
        let defaults = isolatedDefaults()
        let store = RecentDocumentStore(
            directory: directory, retentionLimit: 10,
            clock: HistoryStorageClock(now: Date(timeIntervalSince1970: 200)), defaults: defaults
        )
        var job = record(preview: true)
        let privateRoot = directory.appendingPathComponent("Generation records", isDirectory: true)
        try FileManager.default.createDirectory(at: privateRoot, withIntermediateDirectories: true)
        let files = try writePackage(for: job, root: privateRoot)
        let oldRoot = directory.appendingPathComponent("Original output", isDirectory: true)
        let newRoot = directory.appendingPathComponent("Moved output", isDirectory: true)
        let exported = try UKArtifactPublisher().publishUserDocuments(files, to: oldRoot)
        job.artifacts = files.map { file in exported.first { $0.id == file.id } ?? file }
        try store.save(job)
        try FileManager.default.moveItem(at: oldRoot, to: newRoot)
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .iso8601
        let persisted = try decoder.decode(GenerationJobRecord.self, from: Data(contentsOf: recordURL(job)))
        return (store, persisted, oldRoot, newRoot, defaults)
    }

    private func writePackage(for job: GenerationJobRecord, root: URL? = nil) throws -> [GeneratedFile] {
        let folder = (root ?? directory).appendingPathComponent(job.id.uuidString, isDirectory: true)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
        let bytes = Data("fixture!".utf8)
        let digest = SHA256.hash(data: bytes).map { String(format: "%02x", $0) }.joined()
        let board = try XCTUnwrap(ExamCatalog.board(id: job.configuration.boardID))
        let paper = try XCTUnwrap(board.papers.first { $0.id == job.configuration.paperID })
        var files: [GeneratedFile] = []
        var outputs: [String: Any] = [:]
        for role in paper.outputRoles.sorted() {
            let file = folder.appendingPathComponent(role + (role == "assessment_package" ? ".json" : ".pdf"))
            try bytes.write(to: file)
            outputs[role] = ["filename": file.lastPathComponent, "sha256": digest, "bytes": bytes.count]
            files.append(GeneratedFile(role: role, url: file))
        }
        var request: [String: Any] = [
            "subject": "economics_aqa", "paper": "1", "seed": 1, "preview_mode": job.configuration.dryRun,
        ]
        if !job.configuration.dryRun {
            request["provider"] = "ollama"
            request["model"] = "fixture"
        }
        let payload: [String: Any] = [
            "schema_version": 3, "job_id": job.id.uuidString, "request": request,
            "evidence": [
                "assessment_validation": ["fingerprints_verified": true],
                "novelty_validation": [:],
                "route_qualification": ["visually_calibrated": true],
                "artifact_checks": ["pdf": "passed", "visual": "not_run"],
            ],
            "outputs": outputs,
        ]
        let manifest = folder.appendingPathComponent("package.json")
        try JSONSerialization.data(withJSONObject: payload).write(to: manifest)
        return files + [GeneratedFile(role: "package_manifest", url: manifest)]
    }

    private func recordURL(_ record: GenerationJobRecord) -> URL {
        directory.appendingPathComponent("\(record.id.uuidString).json")
    }

    private func encoded(_ record: GenerationJobRecord) throws -> Data {
        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .iso8601
        return try encoder.encode(record)
    }
}

private enum InjectedHistoryFailure: Error, Equatable {
    case write
}

private struct HistoryStorageClock: AppClock {
    let now: Date
}
