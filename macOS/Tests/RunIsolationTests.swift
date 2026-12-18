import Combine
import CryptoKit
import Foundation
import PDFKit
import XCTest
@testable import Keldin

final class RunIsolationTests: XCTestCase {
    @MainActor
    func testLocalMemoryPressureCancelsOnlyItsOwnGenerationAndWaitsForExit() throws {
        let backend = ControlledRunBackend()
        let monitor = ControlledMemoryMonitor()
        let application = application(backend: backend, localPaperMemoryMonitor: monitor)
        application.selectBoard(try XCTUnwrap(ExamCatalog.readyBoards.first { $0.usesAI && $0.supports(.ollama) }))
        application.aiProvider = .ollama
        application.ollamaState = .init(installed: true, running: true, command: "ollama", message: "Available")
        application.modelCoordinator.receiveModels([application.selectedModel])
        application.setDryRun(false)
        application.generate()

        let firstProcess = try XCTUnwrap(backend.lastProcess)
        let firstRequest = try XCTUnwrap(backend.requests.first)
        let firstJob = try XCTUnwrap(application.generationCoordinator.activeJob)
        let signal = try XCTUnwrap(monitor.signals.first)
        let existing = (1...60).map {
            GeneratedFile(role: "question_paper", url: URL(fileURLWithPath: "/private/tmp/prior-memory-test-\($0).pdf"))
        }
        application.generatedFiles = existing
        firstRequest.onEvent(.file(role: "question_paper", path: "/private/tmp/staged-memory-test.pdf"))
        XCTAssertEqual(application.generatedFiles, existing)
        signal()
        signal()
        application.cancelGeneration()
        XCTAssertEqual(backend.cancelledProcessIDs, [ObjectIdentifier(firstProcess)])
        XCTAssertTrue(application.isRunning)
        XCTAssertTrue(application.errorMessage.contains("memory pressure"))
        XCTAssertTrue(application.currentGenerationFiles.isEmpty)
        XCTAssertEqual(application.generatedFiles, existing)
        firstRequest.onFinish(.success(0))
        XCTAssertFalse(application.isRunning)
        XCTAssertTrue(application.errorMessage.contains("memory pressure"))
        let failed = try XCTUnwrap(application.recentDocumentStore.records.first { $0.id == firstJob.id })
        XCTAssertEqual(failed.state, .failed)
        XCTAssertTrue(failed.artifacts.isEmpty)

        application.generate()
        let secondRequest = try XCTUnwrap(backend.requests.last)
        func value(_ option: String, _ arguments: [String]) throws -> String {
            let index = try XCTUnwrap(arguments.firstIndex(of: option))
            return arguments[index + 1]
        }
        XCTAssertEqual(try value("--seed", firstRequest.arguments), try value("--seed", secondRequest.arguments))
        XCTAssertEqual(try value("--checkpoint-root", firstRequest.arguments), try value("--checkpoint-root", secondRequest.arguments))
        XCTAssertNotEqual(try value("--output", firstRequest.arguments), try value("--output", secondRequest.arguments))
        XCTAssertEqual(monitor.signals.count, 2)
        signal()
        secondRequest.onEvent(.done(message: "Done"))
        monitor.signals.last?()
        XCTAssertEqual(backend.cancelledProcessIDs, [ObjectIdentifier(firstProcess)])
        XCTAssertTrue(application.isRunning)
        secondRequest.onFinish(.success(1))
    }

    @MainActor
    func testMLXPressureStopsTheHelperWithoutPublishingOrOfferingCheckpointRecovery() throws {
        let backend = ControlledRunBackend()
        let monitor = ControlledMemoryMonitor()
        let defaults = isolatedDefaults()
        let model = "fixture/prepared-model"
        defaults.set([model], forKey: AppStorageKey.preparedMLXModels)
        let application = application(backend: backend, defaults: defaults, localPaperMemoryMonitor: monitor)
        application.selectBoard(try XCTUnwrap(ExamCatalog.readyBoards.first { $0.usesAI && $0.supports(.apple) }))
        application.aiProvider = .apple
        application.appleModel = model
        application.setDryRun(false)
        application.generate()

        let request = try XCTUnwrap(backend.requests.first)
        let process = try XCTUnwrap(backend.lastProcess)
        let job = try XCTUnwrap(application.generationCoordinator.activeJob)
        XCTAssertEqual(request.arguments.first, "generate")
        XCTAssertFalse(request.arguments.contains("--checkpoint-root"))
        request.onEvent(.file(role: "question_paper", path: "/private/tmp/mlx-staged.pdf"))
        let signal = try XCTUnwrap(monitor.signals.first)
        signal()
        signal()
        XCTAssertEqual(backend.cancelledProcessIDs, [ObjectIdentifier(process)])
        XCTAssertTrue(application.isRunning)
        request.onFinish(.success(0))
        XCTAssertFalse(application.isRunning)
        XCTAssertTrue(application.errorMessage.contains("memory pressure"))
        XCTAssertTrue(application.currentGenerationFiles.isEmpty)
        let failed = try XCTUnwrap(application.recentDocumentStore.records.first { $0.id == job.id })
        XCTAssertEqual(failed.state, .failed)
        XCTAssertNotEqual(failed.failureKind, .memoryPaused)
        XCTAssertTrue(failed.artifacts.isEmpty)
    }

    @MainActor
    func testBackendMemoryPauseReusesSeedOnlyForTheSameSelection() throws {
        let backend = ControlledRunBackend()
        let application = application(backend: backend, localPaperMemoryMonitor: ControlledMemoryMonitor())
        let board = try XCTUnwrap(ExamCatalog.readyBoards.first { $0.usesAI && $0.supports(.ollama) && $0.fullPapers.count > 1 })
        application.selectBoard(board)
        application.aiProvider = .ollama
        application.ollamaState = .init(installed: true, running: true, command: "ollama", message: "Available")
        application.modelCoordinator.receiveModels([application.selectedModel])
        application.setDryRun(false)
        application.generate()

        let request = try XCTUnwrap(backend.requests.last)
        let original = try XCTUnwrap(application.generationCoordinator.activeJob)
        request.onEvent(.error(message: "Low headroom", code: "local_memory_paused"))
        request.onFinish(.success(1))
        XCTAssertEqual(application.pendingGenerationSeed, original.configuration.seed)
        XCTAssertTrue(application.errorMessage.contains("reuse any accepted work"))
        XCTAssertTrue(application.currentGenerationFiles.isEmpty)

        let replacement = try XCTUnwrap(board.fullPapers.first { $0.id != original.configuration.paperID })
        application.selectPaperID(replacement.id)
        application.generate()
        let newJob = try XCTUnwrap(application.generationCoordinator.activeJob)
        XCTAssertEqual(newJob.configuration.paperID, replacement.id)
        XCTAssertNotEqual(newJob.configuration.seed, original.configuration.seed)
        backend.requests.last?.onFinish(.success(1))
    }

    @MainActor
    func testFrenchLocalMemoryPressureDoesNotPublishPartialDocuments() throws {
        let backend = ControlledRunBackend()
        let monitor = ControlledMemoryMonitor()
        let application = application(backend: backend, localPaperMemoryMonitor: monitor)
        prepareFrenchOllama(application)
        // The UK preview choice does not make this separate French route offline.
        application.setDryRun(true)
        application.generateFrenchPaper(largePrint: false)

        let process = try XCTUnwrap(backend.lastProcess)
        let request = try XCTUnwrap(backend.requests.first)
        XCTAssertEqual(request.arguments.first, "generate-assessment")
        let job = try XCTUnwrap(application.generationCoordinator.activeJob)
        XCTAssertEqual(job.configuration.assessmentID, FrenchAssessmentRequest.assessmentID)
        let signal = try XCTUnwrap(monitor.signals.first)
        let existing = GeneratedFile(role: "question_paper", url: URL(fileURLWithPath: "/private/tmp/prior-french-memory-test.pdf"))
        application.generatedFiles = [existing]
        request.onEvent(.file(role: "question_paper", path: "/private/tmp/provisional-french-memory-test.pdf"))
        XCTAssertEqual(application.generatedFiles, [existing])

        signal()
        signal()
        application.generateFrenchPaper(largePrint: false)
        XCTAssertEqual(backend.requests.count, 1)
        XCTAssertEqual(backend.cancelledProcessIDs, [ObjectIdentifier(process)])
        XCTAssertTrue(application.isRunning)
        XCTAssertTrue(application.errorMessage.contains("memory pressure"))
        request.onFinish(.success(0))
        XCTAssertFalse(application.isRunning)
        XCTAssertEqual(application.generatedFiles, [existing])
        XCTAssertTrue(application.currentGenerationFiles.isEmpty)
        let failed = try XCTUnwrap(application.recentDocumentStore.records.first { $0.id == job.id })
        XCTAssertEqual(failed.state, .failed)
        XCTAssertTrue(failed.artifacts.isEmpty)
    }

    @MainActor
    func testFrenchZeroExitWithIncompleteArtifactsDoesNotExposeThem() throws {
        for endpoint in [AppDefaults.ollamaURL, "https://ollama.example.invalid"] {
            let backend = ControlledRunBackend()
            let history = try temporaryHistoryURL()
            let application = application(backend: backend, historyDirectory: history)
            application.ollamaURL = endpoint
            prepareFrenchOllama(application)
            let output = history.deletingLastPathComponent().appendingPathComponent("export")
            try FileManager.default.createDirectory(at: output, withIntermediateDirectories: true)
            application.outputFolder = output
            application.generateFrenchPaper(largePrint: false)

            let request = try XCTUnwrap(backend.requests.first)
            let jobID = try XCTUnwrap(application.generationCoordinator.activeJob?.id)
            let flag = try XCTUnwrap(request.arguments.firstIndex(of: "--output"))
            let root = URL(fileURLWithPath: request.arguments[flag + 1])
            let bundle = root.appendingPathComponent("incomplete")
            try FileManager.default.createDirectory(at: bundle, withIntermediateDirectories: true)
            let question = bundle.appendingPathComponent("sujet.pdf")
            let document = PDFDocument()
            document.insert(PDFPage(), at: 0)
            try XCTUnwrap(document.dataRepresentation()).write(to: question)
            let saved = GeneratedFile(role: "question_paper", url: URL(fileURLWithPath: "/private/tmp/already-saved-nsi-paper.pdf"))
            application.generatedFiles = [saved]

            request.onEvent(.file(role: "question_paper", path: question.path))
            XCTAssertEqual(application.generatedFiles, [saved], endpoint)
            request.onEvent(.done(message: "Done"))
            request.onFinish(.success(0))

            XCTAssertEqual(application.generatedFiles, [saved], endpoint)
            XCTAssertTrue(application.currentGenerationFiles.isEmpty)
            XCTAssertTrue(application.showError)
            XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: output.path), [])
            let failed = try XCTUnwrap(application.recentDocumentStore.records.first { $0.id == jobID })
            XCTAssertEqual(failed.state, .failed)
            XCTAssertTrue(failed.artifacts.isEmpty)
        }
    }

    @MainActor
    func testFrenchRemoteOllamaDoesNotSubscribeToLocalMemoryPressure() {
        let backend = ControlledRunBackend()
        let monitor = ControlledMemoryMonitor()
        let application = application(backend: backend, localPaperMemoryMonitor: monitor)
        application.ollamaURL = "https://ollama.example.invalid"
        prepareFrenchOllama(application)
        application.generateFrenchPaper(largePrint: true)

        XCTAssertEqual(backend.requests.first?.arguments.first, "generate-assessment")
        XCTAssertTrue(application.isRunning)
        XCTAssertTrue(monitor.signals.isEmpty)
        application.cancelGeneration()
    }

    @MainActor
    private func prepareFrenchOllama(_ application: ApplicationCoordinator) {
        application.aiProvider = .ollama
        application.ollamaState = .init(installed: true, running: true, command: "ollama", message: "Available")
        application.modelCoordinator.receiveModels([application.selectedModel])
    }

    @MainActor
    func testPreviewDoesNotSubscribeToLocalMemoryPressure() throws {
        let backend = ControlledRunBackend()
        let monitor = ControlledMemoryMonitor()
        let application = application(backend: backend, localPaperMemoryMonitor: monitor)
        application.selectBoard(try XCTUnwrap(ExamCatalog.readyBoards.first { $0.usesAI && $0.supports(.ollama) }))
        application.setDryRun(true)
        application.generate()
        XCTAssertTrue(application.isRunning)
        XCTAssertTrue(monitor.signals.isEmpty)
        application.cancelGeneration()
    }

    @MainActor
    func testLiveRemoteOllamaDoesNotSubscribeToLocalMemoryPressure() throws {
        let backend = ControlledRunBackend()
        let monitor = ControlledMemoryMonitor()
        let application = application(backend: backend, localPaperMemoryMonitor: monitor)
        application.selectBoard(try XCTUnwrap(ExamCatalog.readyBoards.first { $0.usesAI && $0.supports(.ollama) }))
        application.aiProvider = .ollama
        application.ollamaURL = "https://ollama.example.invalid"
        application.ollamaState = .init(installed: true, running: true, command: "ollama", message: "Available")
        application.modelCoordinator.receiveModels([application.selectedModel])
        application.setDryRun(false)
        application.generate()
        XCTAssertTrue(application.isRunning)
        XCTAssertTrue(monitor.signals.isEmpty)
        application.cancelGeneration()
    }

    @MainActor
    func testMemoryMonitoringRecognisesLoopbackWithoutMistakingRemoteHosts() {
        for endpoint in ["http://localhost:11434", "http://127.0.0.2:1234", "http://[::1]:11434", "http://[0:0:0:0:0:0:0:1]:11434"] {
            XCTAssertTrue(LocalPaperMemoryMonitor.watches(endpoint: endpoint), endpoint)
        }
        for endpoint in ["http://127.0.0.1.example.invalid", "https://localhost@ollama.example.invalid", "file://localhost/"] {
            XCTAssertFalse(LocalPaperMemoryMonitor.watches(endpoint: endpoint), endpoint)
        }
    }

    @MainActor
    func testMemoryPressureDoesNotCancelAnExitedHelperWithQueuedCompletion() throws {
        let backend = ControlledRunBackend()
        let monitor = ControlledMemoryMonitor()
        let application = application(backend: backend, localPaperMemoryMonitor: monitor)
        application.selectBoard(try XCTUnwrap(ExamCatalog.readyBoards.first { $0.usesAI && $0.supports(.ollama) }))
        application.aiProvider = .ollama
        application.ollamaState = .init(installed: true, running: true, command: "ollama", message: "Available")
        application.modelCoordinator.receiveModels([application.selectedModel])
        application.setDryRun(false)
        application.generate()

        let request = try XCTUnwrap(backend.requests.last)
        let process = try XCTUnwrap(backend.lastProcess as? ControlledProcess)
        let signal = try XCTUnwrap(monitor.signals.first)
        process.reportsRunning = false
        signal()
        XCTAssertTrue(backend.cancelledProcessIDs.isEmpty)
        XCTAssertFalse(application.errorMessage.contains("memory pressure"))
        request.onEvent(.done(message: "Done"))
        XCTAssertEqual(application.generationProgress, 1)
        request.onFinish(.success(1))
    }

    @MainActor
    func testGenerationCancellationUsesTheOwningBackend() throws {
        let backend = ControlledRunBackend()
        let application = application(backend: backend)
        let board = try XCTUnwrap(ExamCatalog.readyBoards.first { $0.usesAI })
        application.selectBoard(board)
        application.setDryRun(true)
        application.generate()
        let process = try XCTUnwrap(backend.lastProcess)

        application.cancelGeneration()
        application.cancelGeneration()

        XCTAssertEqual(backend.cancelledProcessIDs, [ObjectIdentifier(process)])
        XCTAssertFalse(application.isRunning)
    }

    @MainActor
    func testBenchmarkCancellationUsesTheOwningBackend() throws {
        let backend = ControlledRunBackend()
        let benchmark = BenchmarkCoordinator(backend: backend)
        benchmark.start(generationIsRunning: false)
        let process = try XCTUnwrap(backend.lastProcess)

        benchmark.cancel()
        benchmark.cancel()

        XCTAssertEqual(backend.cancelledProcessIDs, [ObjectIdentifier(process)])
        XCTAssertFalse(benchmark.isRunning)
    }

    @MainActor
    func testUKSuccessWithoutCurrentQuestionPaperCannotCompleteHistory() throws {
        for output in ["empty", "done-only", "private-json", "source-only"] {
            let backend = ControlledRunBackend()
            let history = try temporaryHistoryURL()
            let application = application(backend: backend, historyDirectory: history)
            application.outputFolder = history.deletingLastPathComponent().appendingPathComponent("exports")
            let older = history.deletingLastPathComponent().appendingPathComponent("older.pdf")
            let olderBytes = Data("preserved historical document".utf8)
            try olderBytes.write(to: older)
            application.apply(.file(role: "question_paper", path: older.path))
            application.setDryRun(true)
            application.generate()
            let request = try XCTUnwrap(backend.requests.first)
            let job = try XCTUnwrap(application.generationCoordinator.activeJob)
            let index = try XCTUnwrap(request.arguments.firstIndex(of: "--output"))
            let working = URL(fileURLWithPath: request.arguments[index + 1])
            if ["private-json", "source-only"].contains(output) {
                try FileManager.default.createDirectory(at: working, withIntermediateDirectories: true)
                if output == "private-json" {
                    let file = working.appendingPathComponent("assessment.json")
                    try Data("{}".utf8).write(to: file)
                    request.onEvent(.file(role: "assessment_package", path: file.path))
                } else {
                    let file = working.appendingPathComponent("source.pdf")
                    let pdf = PDFDocument()
                    pdf.insert(PDFPage(), at: 0)
                    XCTAssertTrue(pdf.write(to: file))
                    request.onEvent(.file(role: "source_booklet", path: file.path))
                }
            }
            if output != "empty" { request.onEvent(.done(message: "Done")) }
            request.onFinish(.success(0))

            XCTAssertFalse(application.isRunning, output)
            XCTAssertTrue(application.showError, output)
            XCTAssertNil(application.generationProgress, output)
            XCTAssertNil(application.generationCoordinator.activeJob, output)
            let failed = try XCTUnwrap(application.recentDocumentStore.records.first { $0.id == job.id })
            XCTAssertEqual(failed.state, .failed, output)
            XCTAssertFalse(application.recentDocumentStore.records.contains { $0.state == .completed }, output)
            XCTAssertFalse(FileManager.default.fileExists(atPath: application.outputFolder.path), output)
            XCTAssertNotEqual(application.sidebarSelection, .documents, output)
            XCTAssertEqual(try Data(contentsOf: older), olderBytes, output)
            XCTAssertTrue(application.generatedFiles.contains { $0.url == older }, output)
        }
    }

    @MainActor
    func testUKPublicationRejectsPaperWithoutItsCompanionDocuments() throws {
        let fixtures: [(subject: String, paper: String, visibleRoles: [String])] = [
            ("accounting_aqa", "2", ["question_paper"]),
            ("economics_aqa", "3", ["question_paper", "mark_scheme"]),
            ("computer_science", "1", ["question_paper", "mark_scheme"]),
        ]
        for fixture in fixtures {
            let backend = ControlledRunBackend()
            let history = try temporaryHistoryURL()
            let application = application(backend: backend, historyDirectory: history)
            application.outputFolder = history.deletingLastPathComponent().appendingPathComponent("exports")
            application.selectBoard(
                try XCTUnwrap(ExamCatalog.readyBoards.first { $0.backendSubject == fixture.subject })
            )
            application.selectPaperID(fixture.paper)
            application.setDryRun(true)
            application.generate()
            let request = try XCTUnwrap(backend.requests.first)
            let job = try XCTUnwrap(application.generationCoordinator.activeJob)
            let index = try XCTUnwrap(request.arguments.firstIndex(of: "--output"))
            let working = URL(fileURLWithPath: request.arguments[index + 1])
            try FileManager.default.createDirectory(at: working, withIntermediateDirectories: true)
            for role in fixture.visibleRoles {
                let path = working.appendingPathComponent(role + ".pdf")
                let pdf = PDFDocument()
                pdf.insert(PDFPage(), at: 0)
                XCTAssertTrue(pdf.write(to: path))
                request.onEvent(.file(role: role, path: path.path))
            }
            request.onEvent(.done(message: "Done"))
            request.onFinish(.success(0))

            let record = try XCTUnwrap(application.recentDocumentStore.records.first { $0.id == job.id })
            XCTAssertEqual(record.state, .failed, fixture.subject)
            XCTAssertTrue(application.showError, fixture.subject)
            XCTAssertTrue(application.generatedFiles.isEmpty, fixture.subject)
            XCTAssertFalse(FileManager.default.fileExists(atPath: application.outputFolder.path), fixture.subject)
        }
    }

    @MainActor
    func testUKPublicationRejectsInvalidPaperTraces() throws {
        let roles = ["question_paper", "mark_scheme", "assessment_package", "package_manifest"]
        for problem in ["no completion", "duplicate completion", "late file", "extra role", "duplicate role", "unreadable PDF", "wrong folder"] {
            let backend = ControlledRunBackend()
            let history = try temporaryHistoryURL()
            let application = application(backend: backend, historyDirectory: history)
            application.outputFolder = history.deletingLastPathComponent().appendingPathComponent("exports")
            application.selectBoard(try XCTUnwrap(ExamCatalog.readyBoards.first { $0.backendSubject == "accounting_aqa" }))
            application.selectPaperID("2")
            application.setDryRun(true)
            application.generate()
            let run = try XCTUnwrap(backend.requests.first)
            let job = try XCTUnwrap(application.generationCoordinator.activeJob)
            let index = try XCTUnwrap(run.arguments.firstIndex(of: "--output"))
            let working = URL(fileURLWithPath: run.arguments[index + 1], isDirectory: true)
            if problem == "late file" { run.onEvent(.done(message: "Done")) }
            if problem == "wrong folder" {
                try run.emitPaperFixture(roles: roles.filter { $0 != "package_manifest" })
                let outside = working.deletingLastPathComponent().appendingPathComponent("outside.json")
                try Data("{}".utf8).write(to: outside)
                run.onEvent(.file(role: "package_manifest", path: outside.path))
            } else {
                try run.emitPaperFixture(roles: roles)
            }
            if problem == "extra role" { try run.emitPaperFixture(roles: ["source_booklet"]) }
            if problem == "duplicate role" { try run.emitPaperFixture(roles: ["mark_scheme"]) }
            if problem == "unreadable PDF" {
                try Data("not a PDF".utf8).write(to: working.appendingPathComponent("mark_scheme.pdf"))
            }
            if problem != "no completion" && problem != "late file" { run.onEvent(.done(message: "Done")) }
            if problem == "duplicate completion" { run.onEvent(.done(message: "Done twice")) }
            run.onFinish(.success(0))

            XCTAssertEqual(application.recentDocumentStore.records.first { $0.id == job.id }?.state, .failed, problem)
            XCTAssertTrue(application.showError, problem)
            XCTAssertTrue(application.generatedFiles.isEmpty, problem)
            XCTAssertFalse(FileManager.default.fileExists(atPath: application.outputFolder.path), problem)
        }
    }

    @MainActor
    func testCompleteArtifactsPublishFullBankAndSourceRoutes() throws {
        let cases = [
            ("accounting_aqa", "2", ["question_paper", "mark_scheme"], true),
            ("computer_science", "bank-4.2", ["question_paper", "mark_scheme"], true),
            ("computer_science", "1", ["question_paper", "mark_scheme", "preliminary_material", "electronic_answer_document", "skeleton_program", "data_file"], true),
            ("economics_aqa", "3", ["question_paper", "mark_scheme", "source_booklet"], true),
            ("economics_aqa", "3", ["question_paper", "mark_scheme", "source_booklet"], false),
        ]
        for (subject, paper, roles, preview) in cases {
            let backend = ControlledRunBackend()
            let history = try temporaryHistoryURL()
            let application = application(backend: backend, historyDirectory: history)
            application.outputFolder = history.deletingLastPathComponent().appendingPathComponent("exports")
            application.selectBoard(try XCTUnwrap(ExamCatalog.readyBoards.first { $0.backendSubject == subject }))
            application.selectPaperID(paper)
            if !preview {
                application.aiProvider = .ollama
                application.ollamaState = .init(installed: true, running: true, command: "ollama", message: "Available")
                application.modelCoordinator.receiveModels([application.selectedModel])
            }
            application.setDryRun(preview)
            application.generate()
            let request = try XCTUnwrap(backend.requests.first)
            let job = try XCTUnwrap(application.generationCoordinator.activeJob)
            let fullRoles = roles + ["assessment_package", "package_manifest"]
            try request.emitPaperFixture(roles: fullRoles)
            request.onEvent(.done(message: "Done"))
            if !preview { XCTAssertTrue(application.generatedFiles.isEmpty) }
            request.onFinish(.success(0))
            XCTAssertFalse(application.isRunning)
            XCTAssertFalse(application.showError, application.errorMessage)
            let completed = try XCTUnwrap(application.recentDocumentStore.records.first { $0.id == job.id })
            XCTAssertEqual(completed.state, .completed)
            XCTAssertEqual(Set(completed.artifacts.map(\.role)), Set(fullRoles))
            XCTAssertEqual(application.sidebarSelection, .documents)
            XCTAssertEqual(application.generationProgress, 1)
        }
    }

    @MainActor
    func testHostedPreviewNeedsNoConsentWhileLiveGenerationStillRequiresIt() throws {
        for provider in [AIProvider.openAI, .anthropic] {
            for preview in [false, true] {
                let defaults = isolatedDefaults()
                defaults.set(provider.rawValue, forKey: AppStorageKey.aiProvider)
                let backend = ControlledRunBackend()
                let history = try temporaryHistoryURL()
                let application = application(backend: backend, defaults: defaults, historyDirectory: history)
                application.outputFolder = history.deletingLastPathComponent().appendingPathComponent("exports")
                try FileManager.default.createDirectory(at: application.outputFolder, withIntermediateDirectories: true)
                application.setDryRun(preview)
                XCTAssertFalse(application.hasHostedAIConsent)
                if !preview {
                    let blocker = try XCTUnwrap(application.generationBlockerResource)
                    XCTAssertEqual(InterfaceText.resolve(blocker, language: "en"), "Review and accept the hosted AI disclosure in Settings.")
                }

                application.generate()

                XCTAssertEqual(backend.requests.count, preview ? 1 : 0)
                XCTAssertFalse(application.hasHostedAIConsent)
                if preview {
                    XCTAssertFalse(application.showHostedAIConsent)
                    if let request = backend.requests.first {
                        XCTAssertTrue(request.arguments.contains("--dry-run"))
                        XCTAssertEqual(request.environment["KELDIN_API_KEY"] ?? "", "")
                    }
                } else {
                    XCTAssertNil(application.generationCoordinator.activeJob)
                    XCTAssertFalse(application.isRunning)
                }
                application.cancelGeneration()
            }
        }
    }

    @MainActor
    func testHostedConsentWithdrawalRespectsRunningJobAndBlocksLaterLiveGeneration() throws {
        let defaults = isolatedDefaults()
        defaults.set(AIProvider.openAI.rawValue, forKey: AppStorageKey.aiProvider)
        defaults.set(AppDefaults.openAIConsentVersion, forKey: AppStorageKey.openAIConsentVersion)
        let backend = ControlledRunBackend()
        let history = try temporaryHistoryURL()
        let application = application(backend: backend, defaults: defaults, historyDirectory: history)
        application.outputFolder = history.deletingLastPathComponent().appendingPathComponent("exports")
        try FileManager.default.createDirectory(at: application.outputFolder, withIntermediateDirectories: true)
        application.setDryRun(true)
        application.generate()
        XCTAssertTrue(application.isRunning)
        XCTAssertEqual(backend.requests.count, 1)

        application.withdrawHostedAIConsent(for: .openAI)
        XCTAssertTrue(application.hasHostedAIConsent)
        XCTAssertTrue(application.isRunning)
        application.cancelGeneration()
        application.withdrawHostedAIConsent(for: .openAI)
        XCTAssertFalse(application.hasHostedAIConsent)

        application.setDryRun(false)
        application.generate()
        XCTAssertEqual(backend.requests.count, 1)
        XCTAssertFalse(application.isRunning)

        application.cancelHostedAIConsent()
        application.setDryRun(true)
        application.generate()
        XCTAssertEqual(backend.requests.count, 2)
        XCTAssertTrue(backend.requests.last?.arguments.contains("--dry-run") == true)
        XCTAssertEqual(backend.requests.last?.environment["KELDIN_API_KEY"] ?? "", "")
        application.cancelGeneration()
    }

    @MainActor
    func testUnusableExportFolderRefusesUKAndFrenchBeforeBackendOrJobCreation() throws {
        for french in [false, true] {
            let defaults = isolatedDefaults()
            defaults.set(french ? "fr" : "en", forKey: "interfaceLanguage")
            let backend = ControlledRunBackend()
            let history = try temporaryHistoryURL()
            let application = application(backend: backend, defaults: defaults, historyDirectory: history)
            let sentinel = history.deletingLastPathComponent().appendingPathComponent("not-a-folder")
            let bytes = Data("preserve existing user file".utf8)
            try bytes.write(to: sentinel)
            application.outputFolder = sentinel
            application.setDryRun(true)
            let previous = pendingJob(seed: 73)
            try application.recentDocumentStore.save(previous)
            let records = application.recentDocumentStore.records
            let recordURL = history.appendingPathComponent("\(previous.id.uuidString).json")
            let recordBytes = try Data(contentsOf: recordURL)
            let seed = application.pendingGenerationSeed

            if french { application.generateFrenchFixture(largePrint: false) }
            else { application.generate() }

            XCTAssertTrue(backend.requests.isEmpty)
            XCTAssertFalse(application.isRunning)
            XCTAssertNil(application.generationCoordinator.activeJob)
            XCTAssertNil(application.generationEstimate)
            XCTAssertEqual(application.pendingGenerationSeed, seed)
            XCTAssertEqual(application.recentDocumentStore.records, records)
            XCTAssertEqual(try Data(contentsOf: recordURL), recordBytes)
            XCTAssertEqual(try Data(contentsOf: sentinel), bytes)
            XCTAssertTrue(application.showError)
            XCTAssertEqual(application.errorMessage, french
                ? "Keldin n’a pas pu utiliser le dossier de sortie sélectionné. Choisissez un autre dossier, puis réessayez."
                : "Keldin couldn't use the selected output folder. Choose another folder, then try again.")
            application.cancelGeneration()
        }
    }

    @MainActor
    func testExportAdmissionAllowsMissingDirectoriesWithoutCreatingThemAndPreservesExistingFolderAccess() throws {
        for existing in [false, true] {
            let backend = ControlledRunBackend()
            let defaults = isolatedDefaults()
            let history = try temporaryHistoryURL()
            let bookmark = Data("controlled bookmark".utf8)
            let application = application(backend: backend, defaults: defaults, historyDirectory: history,
                outputFolderBookmark: { _ in bookmark })
            let output = history.deletingLastPathComponent().appendingPathComponent("exports/nested")
            let retained = output.appendingPathComponent("older.pdf")
            let bytes = Data("preserve older user PDF".utf8)
            if existing {
                try FileManager.default.createDirectory(at: output, withIntermediateDirectories: true)
                try bytes.write(to: retained)
            }
            application.setOutputFolder(output)
            application.setDryRun(true)

            application.generate()

            XCTAssertEqual(backend.requests.count, 1)
            XCTAssertTrue(application.isRunning)
            var isDirectory = ObjCBool(false)
            XCTAssertEqual(FileManager.default.fileExists(atPath: output.path, isDirectory: &isDirectory), existing)
            XCTAssertEqual(isDirectory.boolValue, existing)
            XCTAssertEqual(application.outputFolder, output)
            XCTAssertEqual(defaults.data(forKey: AppStorageKey.outputFolderBookmark), bookmark)
            if existing { XCTAssertEqual(try Data(contentsOf: retained), bytes) }
            application.cancelGeneration()
        }
    }

    @MainActor
    func testCancellationHistoryWriteFailureStillStopsRunAndWarnsWithoutInventingSavedState() throws {
        for (language, warning) in [
            ("en", "The cancellation could not be saved in history. The job may still appear as running."),
            ("fr", "L’annulation n’a pas pu être enregistrée dans l’historique. La tâche peut encore apparaître comme en cours."),
        ] {
            let defaults = isolatedDefaults()
            defaults.set(language, forKey: "interfaceLanguage")
            let backend = ControlledRunBackend()
            let history = try temporaryHistoryURL()
            let application = application(backend: backend, defaults: defaults, historyDirectory: history)
            application.setDryRun(true)
            application.generate()
            let run = try XCTUnwrap(backend.requests.first)
            let process = try XCTUnwrap(backend.lastProcess as? ControlledProcess)
            let job = try XCTUnwrap(application.generationCoordinator.activeJob)
            let records = application.recentDocumentStore.records
            let filename = "\(job.id.uuidString).json"
            let original = try Data(contentsOf: history.appendingPathComponent(filename))
            let backup = history.deletingLastPathComponent().appendingPathComponent("preserved-history")
            try FileManager.default.moveItem(at: history, to: backup)
            try Data("not a directory".utf8).write(to: history)

            application.cancelGeneration()

            XCTAssertEqual(process.terminationRequests, 1)
            XCTAssertFalse(application.isRunning)
            XCTAssertNil(application.generationEstimate)
            XCTAssertNil(application.generationProgress)
            XCTAssertEqual(application.generationCoordinator.activeJob, job)
            XCTAssertEqual(application.recentDocumentStore.records, records)
            XCTAssertEqual(try Data(contentsOf: backup.appendingPathComponent(filename)), original)
            XCTAssertTrue(application.showError)
            XCTAssertEqual(application.errorMessage, warning)
            XCTAssertTrue(application.progressEntries.contains { $0.stage == "error" && $0.message == warning })
            XCTAssertTrue(application.progressEntries.contains { $0.stage == "history" && !$0.message.isEmpty })
            let message = application.errorMessage
            run.onEvent(.progress(stage: "late", message: "Late progress", progress: 0.9))
            run.onFinish(.success(0))
            XCTAssertEqual(application.errorMessage, message)
            XCTAssertNil(application.generationEstimate)
            XCTAssertEqual(application.generationCoordinator.activeJob, job)
            XCTAssertEqual(process.terminationRequests, 1)
        }
    }

    @MainActor
    func testRemovingAnOlderRecentCannotDropAPaperFromSuccessfulPublication() throws {
        let backend = ControlledRunBackend()
        let defaults = isolatedDefaults()
        let history = try temporaryHistoryURL()
        let application = application(backend: backend, defaults: defaults, historyDirectory: history)
        application.selectBoard(try XCTUnwrap(ExamCatalog.readyBoards.first { $0.backendSubject == "accounting_aqa" }))
        application.selectPaperID("2")
        application.outputFolder = history.deletingLastPathComponent().appendingPathComponent("exports")
        let older = GeneratedFile(role: "question_paper", url: history.deletingLastPathComponent().appendingPathComponent("older.pdf"))
        application.apply(.file(role: older.role, path: older.url.path))
        application.setDryRun(true)
        application.generate()
        let request = try XCTUnwrap(backend.requests.first)
        let outputIndex = try XCTUnwrap(request.arguments.firstIndex(of: "--output"))
        let working = URL(fileURLWithPath: request.arguments[outputIndex + 1])
        try FileManager.default.createDirectory(at: working, withIntermediateDirectories: true)
        for role in ["question_paper", "mark_scheme"] {
            let url = working.appendingPathComponent(role + ".pdf")
            let pdf = PDFDocument()
            pdf.insert(PDFPage(), at: 0)
            XCTAssertTrue(pdf.write(to: url))
            request.onEvent(.file(role: role, path: url.path))
        }
        let manifest = working.appendingPathComponent("manifest.json")
        try Data("{}".utf8).write(to: manifest)
        request.onEvent(.file(role: "package_manifest", path: manifest.path))
        try request.emitPaperFixture(roles: ["assessment_package"])
        let owned = application.generationCoordinator.generatedFiles
        let question = try XCTUnwrap(owned.first { $0.role == "question_paper" })
        let active = try XCTUnwrap(application.generationCoordinator.activeJob)

        let alias = GeneratedFile(role: question.role, url: question.url)
        XCTAssertTrue(application.canRemoveGeneratedFile(older))
        XCTAssertFalse(application.canRemoveGeneratedFile(question))
        XCTAssertFalse(application.canRemoveGeneratedFile(alias))
        application.removeGeneratedFile(older)
        application.removeGeneratedFile(question)
        application.removeGeneratedFile(alias)

        XCTAssertFalse(application.generatedFiles.contains { $0.url == older.url })
        XCTAssertEqual(application.generationCoordinator.generatedFiles, owned)
        XCTAssertTrue(application.currentGenerationFiles.isEmpty)
        XCTAssertEqual(application.generationCoordinator.activeJob, active)
        XCTAssertTrue(application.isRunning)
        XCTAssertFalse((defaults.stringArray(forKey: AppStorageKey.hiddenRecentDocumentPaths) ?? []).contains(question.url.standardizedFileURL.path))
        request.onEvent(.done(message: "Done"))
        request.onFinish(.success(0))

        XCTAssertFalse(application.showError, application.errorMessage)
        let completed = try XCTUnwrap(application.recentDocumentStore.records.first { $0.id == active.id })
        XCTAssertEqual(completed.state, .completed)
        XCTAssertEqual(completed.artifacts.first { $0.role == "package_manifest" }?.url, manifest)
        XCTAssertEqual(Set(completed.artifacts.filter { $0.url.pathExtension == "pdf" }.map(\.role)), ["question_paper", "mark_scheme"])
        let folders = try FileManager.default.contentsOfDirectory(at: application.outputFolder, includingPropertiesForKeys: nil)
        XCTAssertEqual(folders.count, 1)
        let published = try XCTUnwrap(folders.first)
        XCTAssertEqual(Set(try FileManager.default.contentsOfDirectory(atPath: published.path)), ["question_paper.pdf", "mark_scheme.pdf"])
        for artifact in completed.artifacts where artifact.url.pathExtension == "pdf" {
            XCTAssertEqual(artifact.url.deletingLastPathComponent().resolvingSymlinksInPath(), published.resolvingSymlinksInPath())
            XCTAssertTrue(artifact.exists)
        }
        let publishedQuestion = try XCTUnwrap(completed.artifacts.first { $0.role == "question_paper" })
        XCTAssertTrue(application.canRemoveGeneratedFile(publishedQuestion))
        application.removeGeneratedFile(publishedQuestion)
        XCTAssertFalse(application.generatedFiles.contains { $0.id == publishedQuestion.id })
        XCTAssertTrue(publishedQuestion.exists, "Removing a completed recent must not delete the user's PDF.")
    }

    @MainActor
    func testHistoryOpenBeyondRecentLimitRemainsFirstAndUnhiddenAfterRelaunch() throws {
        let defaults = isolatedDefaults()
        let history = try temporaryHistoryURL()
        let application = application(backend: ControlledRunBackend(), defaults: defaults, historyDirectory: history)
        var record = pendingJob(seed: 49)
        record.artifacts = (0 ..< 65).map { index in
            GeneratedFile(role: "question_paper", url: URL(fileURLWithPath: "/fixture/relaunch-\(index).pdf"), createdAt: Date(timeIntervalSince1970: 1000))
        }
        try application.recentDocumentStore.save(record)
        let chosen = try XCTUnwrap(record.artifacts.last)
        let hidden = try XCTUnwrap(record.artifacts.first)
        application.removeGeneratedFile(hidden)
        application.removeGeneratedFile(chosen)
        application.openHistoryPDF(from: [record.id], fileID: chosen.id)
        XCTAssertEqual(application.generatedFiles.first, chosen)

        let restored = self.application(backend: ControlledRunBackend(), defaults: defaults, historyDirectory: history)

        XCTAssertEqual(restored.generatedFiles.first, chosen)
        XCTAssertEqual(restored.generatedFiles.count, 60)
        XCTAssertFalse(restored.generatedFiles.contains { $0.id == hidden.id })
        XCTAssertEqual(defaults.stringArray(forKey: AppStorageKey.hiddenRecentDocumentPaths), [hidden.url.standardizedFileURL.path])
    }

    @MainActor
    func testSavedRecentPathsOnlyOrderAuthoritativeHistoryAndKeepIndependentActivities() throws {
        let defaults = isolatedDefaults()
        let history = try temporaryHistoryURL()
        let application = application(backend: ControlledRunBackend(), defaults: defaults, historyDirectory: history)
        let sharedURL = URL(fileURLWithPath: "/fixture/replaced.pdf")
        let stale = GeneratedFile(role: "mark_scheme", url: sharedURL, subject: "Stale metadata")
        let latest = GeneratedFile(role: "question_paper", url: sharedURL, createdAt: Date(timeIntervalSince1970: 1000), subject: "Latest metadata")
        let other = GeneratedFile(role: "mark_scheme", url: URL(fileURLWithPath: "/fixture/other.pdf"), createdAt: Date(timeIntervalSince1970: 1000))
        let unmatched = GeneratedFile(role: "question_paper", url: URL(fileURLWithPath: "/fixture/unmatched.pdf"))
        let independent = GeneratedFile(role: "question_paper", url: URL(fileURLWithPath: "/fixture/activity.pdf"), createdAt: Date(timeIntervalSince1970: 1000), subject: "Étude de cas Occitanie", paper: "Activité indépendante, sans note d’examen")
        let collision = GeneratedFile(role: "mark_scheme", url: sharedURL, subject: independent.subject, paper: independent.paper)
        var older = pendingJob(seed: 50, createdAt: Date(timeIntervalSince1970: 1))
        older.artifacts = [stale]
        var newer = pendingJob(seed: 51, createdAt: Date(timeIntervalSince1970: 2))
        newer.artifacts = [other, latest]
        try application.recentDocumentStore.save(older)
        try application.recentDocumentStore.save(newer)
        defaults.set(try JSONEncoder().encode([unmatched, collision, stale, independent, other]), forKey: AppStorageKey.recentDocuments)

        let restored = self.application(backend: ControlledRunBackend(), defaults: defaults, historyDirectory: history)

        XCTAssertEqual(restored.generatedFiles, [latest, independent, other])
        XCTAssertFalse(restored.generatedFiles.contains { $0.id == stale.id || $0.id == unmatched.id || $0.id == collision.id })
    }

    @MainActor
    func testHistoryBrowsingBeyondRecentLimitPreservesStreamedRunArtifacts() throws {
        let backend = ControlledRunBackend()
        let application = application(backend: backend)
        var record = pendingJob(seed: 47)
        record.artifacts = (0 ..< 65).map { index in
            GeneratedFile(role: "question_paper", url: URL(fileURLWithPath: "/fixture/history-\(index).pdf"))
        }
        try application.recentDocumentStore.save(record)
        application.setDryRun(true)
        application.generate()
        let request = try XCTUnwrap(backend.requests.first)
        request.onEvent(.file(role: "question_paper", path: "/fixture/streamed-question.pdf"))
        request.onEvent(.file(role: "mark_scheme", path: "/fixture/streamed-scheme.pdf"))
        let files = application.generationCoordinator.generatedFiles
        XCTAssertEqual(files.count, 2)
        XCTAssertTrue(application.currentGenerationFiles.isEmpty)
        let active = application.generationCoordinator.activeJob

        for file in record.artifacts {
            application.openHistoryPDF(from: [record.id], fileID: file.id)
        }

        XCTAssertEqual(application.generationCoordinator.generatedFiles, files)
        XCTAssertTrue(application.currentGenerationFiles.isEmpty)
        XCTAssertEqual(application.generatedFiles.count, 60)
        XCTAssertEqual(application.previewedFileID, record.artifacts.last?.id)
        XCTAssertEqual(application.generationCoordinator.activeJob, active)
        XCTAssertTrue(application.isRunning)
        XCTAssertEqual(backend.requests.count, 1)
        application.cancelGeneration()
    }

    @MainActor
    func testHistoryOpeningOwnedURLKeepsTheCompletedArtifactVisible() throws {
        let backend = ControlledRunBackend()
        let application = application(backend: backend)
        let historical = GeneratedFile(role: "question_paper", url: URL(fileURLWithPath: "/fixture/shared.pdf"))
        var record = pendingJob(seed: 48)
        record.artifacts = [historical]
        try application.recentDocumentStore.save(record)
        application.setDryRun(true)
        application.generate()
        let request = try XCTUnwrap(backend.requests.first)
        request.onEvent(.file(role: "question_paper", path: historical.url.path))
        request.onEvent(.file(role: "mark_scheme", path: "/fixture/owned-scheme.pdf"))
        let files = application.generationCoordinator.generatedFiles
        let owned = try XCTUnwrap(files.first { $0.url == historical.url })
        XCTAssertNotEqual(owned.id, historical.id)
        let active = application.generationCoordinator.activeJob

        application.openHistoryPDF(from: [record.id], fileID: historical.id)

        XCTAssertEqual(application.previewedFileID, historical.id)
        XCTAssertEqual(application.generationCoordinator.generatedFiles, files)
        XCTAssertTrue(application.currentGenerationFiles.isEmpty)
        XCTAssertEqual(application.generatedFiles.filter { $0.url == historical.url }, [historical])
        XCTAssertEqual(application.generationCoordinator.activeJob, active)
        XCTAssertTrue(application.isRunning)
        application.cancelGeneration()
    }

    @MainActor
    func testHistoryPDFChoicesPreferQuestionThenSchemeAndExcludeNonPDFs() throws {
        let application = application(backend: ControlledRunBackend())
        let question = GeneratedFile(role: "question_paper", url: URL(fileURLWithPath: "/fixture/question.PDF"))
        let scheme = GeneratedFile(role: "mark_scheme", url: URL(fileURLWithPath: "/fixture/scheme.pdf"))
        let other = GeneratedFile(role: "source_booklet", url: URL(fileURLWithPath: "/fixture/source.pdf"))
        let json = GeneratedFile(role: "assessment_package", url: URL(fileURLWithPath: "/fixture/assessment.json"))
        let remote = GeneratedFile(role: "question_paper", url: URL(string: "https://example.invalid/question.pdf")!)
        var record = pendingJob(seed: 41)
        record.artifacts = [other, json, scheme, question, remote, question]
        try application.recentDocumentStore.save(record)

        XCTAssertEqual(application.historyPDFs(for: record.id), [question, scheme, other])
        application.openHistoryPDF(from: [record.id])
        XCTAssertEqual(application.previewedFileID, question.id)
        XCTAssertEqual(application.catalogStore.sidebarSelection, .documents)
        application.openHistoryPDF(from: [record.id], fileID: scheme.id)
        XCTAssertEqual(application.previewedFileID, scheme.id)
        XCTAssertEqual(application.generatedFiles.map(\.id), [scheme.id, question.id])
    }

    @MainActor
    func testHistoryOpenRestoresOnlyChosenHiddenPDFAndPersistsAcrossRelaunch() throws {
        let defaults = isolatedDefaults()
        let history = try temporaryHistoryURL()
        let application = application(backend: ControlledRunBackend(), defaults: defaults, historyDirectory: history)
        let first = GeneratedFile(role: "question_paper", url: history.deletingLastPathComponent().appendingPathComponent("paper.pdf"), createdAt: Date(timeIntervalSince1970: 1000))
        let second = GeneratedFile(role: "mark_scheme", url: history.deletingLastPathComponent().appendingPathComponent("scheme.pdf"), createdAt: Date(timeIntervalSince1970: 1000))
        try Data("unchanged user file".utf8).write(to: first.url)
        var record = pendingJob(seed: 42)
        record.artifacts = [first, second]
        try application.recentDocumentStore.save(record)
        application.removeGeneratedFile(first)
        application.removeGeneratedFile(second)

        application.openHistoryPDF(from: [record.id], fileID: first.id)

        XCTAssertEqual(application.generatedFiles, [first])
        XCTAssertEqual(defaults.stringArray(forKey: AppStorageKey.hiddenRecentDocumentPaths), [second.url.standardizedFileURL.path])
        XCTAssertEqual(application.recentDocumentStore.records, [record])
        XCTAssertEqual(try Data(contentsOf: first.url), Data("unchanged user file".utf8))
        let restored = self.application(backend: ControlledRunBackend(), defaults: defaults, historyDirectory: history)
        XCTAssertEqual(restored.generatedFiles, [first])
        XCTAssertEqual(restored.recentDocumentStore.records.first?.artifacts, [first, second])
    }

    @MainActor
    func testHistoryOpenMissingPDFUsesExistingUnavailableFlowNotPreviousDocument() async throws {
        let defaults = isolatedDefaults()
        let application = application(backend: ControlledRunBackend(), defaults: defaults)
        let history = try temporaryHistoryURL()
        let readable = GeneratedFile(role: "question_paper", url: history.deletingLastPathComponent().appendingPathComponent("readable.pdf"))
        let pdf = PDFDocument()
        pdf.insert(PDFPage(), at: 0)
        XCTAssertTrue(pdf.write(to: readable.url))
        let missing = GeneratedFile(role: "mark_scheme", url: history.deletingLastPathComponent().appendingPathComponent("missing.pdf"))
        var record = pendingJob(seed: 43)
        record.artifacts = [readable, missing]
        try application.recentDocumentStore.save(record)
        let controller = DocumentActionController(access: PDFDocumentAccess(defaults: defaults))
        application.openHistoryPDF(from: [record.id], fileID: readable.id)
        controller.update(file: application.generatedFiles.first { $0.id == application.previewedFileID }, provenance: record)
        await controller.waitForPendingLoad()
        XCTAssertTrue(controller.canAccessDocument)

        application.openHistoryPDF(from: [record.id], fileID: missing.id)
        controller.update(file: application.generatedFiles.first { $0.id == application.previewedFileID }, provenance: record)
        await controller.waitForPendingLoad()

        XCTAssertEqual(application.previewedFileID, missing.id)
        XCTAssertEqual(application.catalogStore.sidebarSelection, .documents)
        XCTAssertEqual(controller.selectedFile?.id, missing.id)
        XCTAssertEqual(controller.loadFailure, .missing)
        XCTAssertNil(controller.loadedPDF)
        XCTAssertFalse(controller.canAccessDocument)
    }

    @MainActor
    func testHistoryOpenRequiresOneCurrentRecordAndItsOwnPDF() throws {
        let application = application(backend: ControlledRunBackend())
        let pdf = GeneratedFile(role: "question_paper", url: URL(fileURLWithPath: "/fixture/paper.pdf"))
        let json = GeneratedFile(role: "assessment_package", url: URL(fileURLWithPath: "/fixture/package.json"))
        var first = pendingJob(seed: 44)
        first.artifacts = [pdf, json]
        let second = pendingJob(seed: 45)
        try application.recentDocumentStore.save(first)
        try application.recentDocumentStore.save(second)
        application.showHistory()
        for selection: Set<UUID> in [[], [UUID()], [first.id, second.id], [second.id]] {
            application.openHistoryPDF(from: selection)
        }
        application.openHistoryPDF(from: [first.id], fileID: json.id)
        application.openHistoryPDF(from: [first.id], fileID: UUID())
        XCTAssertNil(application.previewedFileID)
        XCTAssertTrue(application.generatedFiles.isEmpty)
        XCTAssertEqual(application.catalogStore.sidebarSelection, .history)
        XCTAssertTrue(application.historyPDFs(for: second.id).isEmpty)
        application.removeHistory(first)
        XCTAssertTrue(application.historyPDFs(for: first.id).isEmpty)
        application.openHistoryPDF(from: [first.id])
        XCTAssertTrue(application.generatedFiles.isEmpty)
    }

    @MainActor
    func testHistoryOpenDoesNotMutateActiveJobConfigurationSeedOrArtifacts() throws {
        let backend = ControlledRunBackend()
        let application = application(backend: backend)
        var record = pendingJob(seed: 46)
        let file = GeneratedFile(role: "question_paper", url: URL(fileURLWithPath: "/fixture/older.pdf"))
        record.artifacts = [file]
        try application.recentDocumentStore.save(record)
        application.setDryRun(true)
        application.generate()
        let active = try XCTUnwrap(application.generationCoordinator.activeJob)
        let selectedBoard = application.selectedBoardID
        let selectedPaper = application.selectedPaper.id
        let status = application.status
        let entries = application.progressEntries

        application.openHistoryPDF(from: [record.id])

        XCTAssertEqual(application.previewedFileID, file.id)
        XCTAssertTrue(application.isRunning)
        XCTAssertEqual(application.generationCoordinator.activeJob, active)
        XCTAssertEqual(application.selectedBoardID, selectedBoard)
        XCTAssertEqual(application.selectedPaper.id, selectedPaper)
        XCTAssertEqual(application.status, status)
        XCTAssertEqual(application.progressEntries, entries)
        XCTAssertTrue(application.currentGenerationFiles.isEmpty)
        XCTAssertEqual(backend.requests.count, 1)
        application.cancelGeneration()
    }

    @MainActor
    func testMLXPreflightDisclosesModelSizeBeforeAnySetupLaunch() throws {
        let backend = ControlledRunBackend()
        let application = application(backend: backend)
        application.appleModel = "fixture/model"
        application.requestMLXDownloadInfo()
        let metadata = try XCTUnwrap(backend.requests.first)
        XCTAssertEqual(metadata.arguments, ["mlx-download-info", "--model", "fixture/model"])
        XCTAssertEqual(metadata.environment["HF_HOME"], AppDefaults.mlxCacheFolder().path)
        XCTAssertFalse(application.showMLXSetupConfirmation)
        metadata.onEvent(.mlxDownloadInfo(MLXDownloadInfo(model: "fixture/model", downloadBytes: 2_000_000_000, cached: false, revision: String(repeating: "a", count: 40))))
        XCTAssertFalse(application.showMLXSetupConfirmation)
        metadata.onFinish(.success(0))
        XCTAssertTrue(application.showMLXSetupConfirmation)
        XCTAssertTrue(application.mlxSetupExplanation.contains("fixture/model"))
        XCTAssertTrue(application.mlxSetupExplanation.contains("GB"))
        XCTAssertEqual(backend.requests.count, 1)
        application.confirmMLXSetup()
        XCTAssertEqual(backend.requests.last?.arguments, ["setup-mlx", "--model", "fixture/model", "--revision", String(repeating: "a", count: 40)])
        application.cancelGeneration()
    }

    @MainActor
    func testCachedMLXConsentRestrictsSetupToApprovedLocalData() throws {
        for (model, revision) in [("fixture/model", String(repeating: "a", count: 40) as String?), ("/fixture/local-model", nil)] {
            let backend = ControlledRunBackend()
            let application = application(backend: backend)
            application.appleModel = model
            application.requestMLXDownloadInfo()
            let metadata = try XCTUnwrap(backend.requests.last)
            metadata.onEvent(.mlxDownloadInfo(MLXDownloadInfo(model: model, downloadBytes: 0, cached: true, revision: revision)))
            metadata.onFinish(.success(0))
            application.confirmMLXSetup()
            var expected = ["setup-mlx", "--model", model, "--local-only"]
            if let revision { expected += ["--revision", revision] }
            XCTAssertEqual(backend.requests.last?.arguments, expected)
            application.cancelGeneration()
        }
    }

    @MainActor
    func testBrowsingDuringMLXMetadataCannotChangeTheRequestedGenerationTarget() throws {
        let backend = ControlledRunBackend()
        let application = application(backend: backend)
        let boards = ExamCatalog.readyBoards.filter { $0.usesAI && $0.supports(.apple) }
        let original = try XCTUnwrap(boards.first)
        let browsed = try XCTUnwrap(boards.first { $0.id != original.id })
        application.selectBoard(original)
        application.aiProvider = .apple
        application.appleModel = "fixture/model"
        application.generate()
        XCTAssertTrue(application.isRunning)
        application.selectBoard(browsed)
        XCTAssertEqual(application.selectedBoardID, browsed.id)
        try approveMLXMetadata(application, backend: backend)
        application.confirmMLXSetup()
        let setup = try XCTUnwrap(backend.requests.last)
        XCTAssertEqual(setup.arguments.first, "setup-mlx")
        setup.onFinish(.success(0))
        XCTAssertEqual(backend.requests.count, 2, "Metadata and model setup must not generate the newly browsed paper.")
        XCTAssertFalse(application.isRunning)
        XCTAssertNil(application.generationCoordinator.activeJob)
        XCTAssertEqual(application.selectedBoardID, browsed.id)
    }

    @MainActor
    func testMLXMetadataFailureCancellationOrModelChangeCannotAuthoriseDownload() throws {
        for outcome in ["missing", "error", "wrong-model", "change", "change-back", "cancel"] {
            let backend = ControlledRunBackend()
            let application = application(backend: backend)
            application.appleModel = "fixture/model"
            application.requestMLXDownloadInfo()
            let metadata = try XCTUnwrap(backend.requests.first)
            if outcome == "error" { metadata.onEvent(.error(message: "metadata unavailable", code: "mlx_download_info_failed")) }
            if outcome == "wrong-model" { metadata.onEvent(.mlxDownloadInfo(MLXDownloadInfo(model: "other/model", downloadBytes: 4, cached: false, revision: String(repeating: "a", count: 40)))) }
            if outcome == "change" || outcome == "change-back" {
                metadata.onEvent(.mlxDownloadInfo(MLXDownloadInfo(model: "fixture/model", downloadBytes: 4, cached: false, revision: String(repeating: "a", count: 40))))
                application.appleModel = "changed/model"
                if outcome == "change-back" { application.appleModel = "fixture/model" }
            }
            if outcome == "cancel" { application.cancelGeneration() }
            metadata.onFinish(.success(0))
            XCTAssertFalse(application.showMLXSetupConfirmation, outcome)
            XCTAssertFalse(backend.requests.contains { $0.arguments.first == "setup-mlx" }, outcome)
            XCTAssertTrue(application.recentDocumentStore.records.isEmpty)
        }
    }

    @MainActor
    func testChangingModelAfterSizeConsentInvalidatesApproval() throws {
        let backend = ControlledRunBackend()
        let application = application(backend: backend)
        application.appleModel = "fixture/model"
        try approveMLXMetadata(application, backend: backend)
        application.appleModel = "fixture/another-model"
        XCTAssertFalse(application.showMLXSetupConfirmation)
        application.confirmMLXSetup()
        XCTAssertEqual(backend.requests.last?.arguments, ["mlx-download-info", "--model", "fixture/another-model"])
        XCTAssertFalse(backend.requests.contains { $0.arguments.first == "setup-mlx" })
        application.cancelGeneration()
    }

    @MainActor
    func testMLXMetadataLaunchFailurePreservesInfrastructureErrorAndDiagnostics() {
        let backend = ControlledRunBackend()
        backend.launchError = BackendClientError.backendMissing
        let application = application(backend: backend)
        application.requestMLXDownloadInfo()
        XCTAssertEqual(application.errorMessage, BackendClientError.backendMissing.localizedDescription)
        XCTAssertTrue(application.progressEntries.contains { $0.message == BackendClientError.backendMissing.localizedDescription })
        XCTAssertFalse(application.showMLXSetupConfirmation)
        XCTAssertFalse(application.isRunning)
    }
    @MainActor
    func testMLXParallelSettingIsIndependentSavedAndCapturedBeforeAnActiveJob() throws {
        for enabled in [false, true] {
            let backend = ControlledRunBackend()
            let defaults = isolatedDefaults()
            let preparedModel = "fixture/parallel-model"
            defaults.set([preparedModel], forKey: AppStorageKey.preparedMLXModels)
            let application = application(backend: backend, defaults: defaults)
            XCTAssertFalse(application.settingsStore.parallelMLXGeneration)
            application.setParallelLocalReviews(true)
            application.setParallelMLXGeneration(enabled)
            XCTAssertEqual(defaults.bool(forKey: AppStorageKey.parallelMLXGeneration), enabled)
            let restored = self.application(backend: ControlledRunBackend(), defaults: defaults)
            XCTAssertEqual(restored.settingsStore.parallelMLXGeneration, enabled)
            application.aiProvider = .apple
            application.appleModel = preparedModel
            application.setDryRun(false)
            XCTAssertTrue(application.canGenerate)
            application.generate()
            let request = try XCTUnwrap(backend.requests.first)
            XCTAssertEqual(request.arguments.first, "generate")
            XCTAssertFalse(request.arguments.contains("--dry-run"))
            XCTAssertEqual(request.environment["KELDIN_PARALLEL_MLX_GENERATION"], enabled ? "1" : "0")
            XCTAssertEqual(request.environment["KELDIN_PARALLEL_LOCAL_REVIEWS"], "1")
            let provenance = try XCTUnwrap(application.generationCoordinator.activeJob?.provenance)
            XCTAssertNil(provenance.localReviewWorkers)
            XCTAssertEqual(provenance.localGenerationWorkers, enabled ? 2 : 1)
            application.setParallelMLXGeneration(!enabled)
            XCTAssertEqual(application.settingsStore.parallelMLXGeneration, enabled)
            application.cancelGeneration()
            application.setParallelMLXGeneration(!enabled)
            XCTAssertEqual(defaults.bool(forKey: AppStorageKey.parallelMLXGeneration), !enabled)
        }
    }

    @MainActor
    func testParallelReviewSettingIsSavedAndCapturedWithoutChangingAnActiveJob() throws {
        let backend = ControlledRunBackend()
        let defaults = isolatedDefaults()
        let application = application(backend: backend, defaults: defaults)
        XCTAssertFalse(application.settingsStore.parallelLocalReviews)
        application.setParallelLocalReviews(true)
        XCTAssertTrue(defaults.bool(forKey: AppStorageKey.parallelLocalReviews))
        application.ollamaState = OllamaState(installed: true, running: true, message: "Fixture")
        application.setDryRun(false)
        XCTAssertTrue(application.canGenerate)
        application.generate()
        let request = try XCTUnwrap(backend.requests.first)
        XCTAssertFalse(request.arguments.contains("--dry-run"))
        XCTAssertEqual(request.environment["KELDIN_PARALLEL_LOCAL_REVIEWS"], "1")
        XCTAssertEqual(application.generationCoordinator.activeJob?.provenance.localReviewWorkers, 2)
        XCTAssertEqual(application.generationCoordinator.activeJob?.provenance.localGenerationWorkers, 2)
        application.setParallelLocalReviews(false)
        XCTAssertTrue(application.settingsStore.parallelLocalReviews)
        application.cancelGeneration()
        application.setParallelLocalReviews(false)
        XCTAssertFalse(defaults.bool(forKey: AppStorageKey.parallelLocalReviews))
    }
    @MainActor
    func testBenchmarkRecordsDoNotFollowTheUserExportFolder() throws {
        let backend = ControlledRunBackend()
        let application = application(backend: backend)
        let privateFolder = application.benchmarkCoordinator.outputFolder
        application.setOutputFolder(FileManager.default.temporaryDirectory.appendingPathComponent("exports"))
        application.startBenchmark()
        let request = try XCTUnwrap(backend.requests.first)
        let index = try XCTUnwrap(request.arguments.firstIndex(of: "--output"))
        XCTAssertEqual(request.arguments[index + 1], privateFolder.path)
        XCTAssertNotEqual(privateFolder, application.outputFolder)
        application.benchmarkCoordinator.cancel()
    }

    @MainActor
    func testPaperGenerationUsesPrivateUniqueFoldersInsteadOfDownloads() throws {
        let backend = ControlledRunBackend()
        let application = application(backend: backend)
        application.outputFolder = FileManager.default.temporaryDirectory.appendingPathComponent("user-downloads")
        application.setDryRun(true)
        var folders = Set<String>()
        for french in [false, true] {
            if french { application.generateFrenchFixture(largePrint: false) }
            else { application.generate() }
            let request = try XCTUnwrap(backend.requests.last)
            let index = try XCTUnwrap(request.arguments.firstIndex(of: "--output"))
            let path = request.arguments[index + 1]
            XCTAssertNotEqual(path, application.outputFolder.path)
            XCTAssertFalse(path.hasPrefix(application.outputFolder.path + "/"))
            XCTAssertTrue(folders.insert(path).inserted)
            application.cancelGeneration()
        }
    }

    @MainActor
    func testBrowsingWhileGeneratingPreservesTheRunningPaper() throws {
        let backend = ControlledRunBackend()
        let application = application(backend: backend)
        application.generateFrenchFixture(largePrint: false)
        let original = try XCTUnwrap(application.generationCoordinator.activeJob)
        let status = application.status
        let other = try XCTUnwrap(ExamCatalog.readyBoards.first { $0.id != application.selectedBoardID })

        application.catalogStore.show(.history)
        XCTAssertEqual(application.sidebarSelection, .history)
        application.selectBoard(other)

        XCTAssertEqual(application.selectedBoardID, other.id)
        XCTAssertEqual(application.generationCoordinator.activeJob, original)
        XCTAssertEqual(application.status, status)
        XCTAssertEqual(backend.requests.count, 1)
        XCTAssertTrue(application.isRunning)
        application.cancelGeneration()
    }
    @MainActor
    func testBundledMLXSetupExplanationDescribesChecksAndModelPreparationInSelectedLanguage() throws {
        for (language, expected) in [
            ("en", "fixture/model-3B is already on this Mac. Keldin will check Apple MLX support and prepare it without downloading model data. Generation stays on this Mac."),
            ("fr", "fixture/model-3B est déjà sur ce Mac. Keldin vérifiera la prise en charge d’Apple MLX et le préparera sans télécharger les données du modèle. La génération reste sur ce Mac."),
        ] {
            let defaults = isolatedDefaults()
            defaults.set(language, forKey: "interfaceLanguage")
            let backend = ControlledRunBackend()
            let application = application(backend: backend, defaults: defaults)
            application.appleModel = "  fixture/model-3B  "
            try approveMLXMetadata(application, backend: backend, cached: true)

            // The same truthful explanation is used by bundled direct and
            // Store builds; neither installs a runtime in the running app.
            XCTAssertEqual(application.mlxSetupExplanation, expected)
            XCTAssertFalse(application.mlxSetupExplanation.contains("install"))
            XCTAssertFalse(application.mlxSetupExplanation.contains("Terminal"))
            XCTAssertFalse(application.mlxSetupExplanation.contains("password"))
            XCTAssertFalse(application.isRunning)
        }
    }

    @MainActor
    func testOutputFolderBookmarkFailureIsVisibleInSettings() throws {
        let defaults = isolatedDefaults()
        defaults.set("fr", forKey: "interfaceLanguage")
        let application = application(backend: ControlledRunBackend(), defaults: defaults, outputFolderBookmark: { _ in
            throw CocoaError(.fileWriteUnknown)
        })
        let owner = application.settingsPresentation
        owner.activate()
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent("bookmark-fixture")

        application.setOutputFolder(folder, presentation: owner)

        XCTAssertFalse(application.showError)
        guard case let .error(message) = owner.request?.kind else { return XCTFail("Expected Settings bookmark failure") }
        XCTAssertEqual(message, "Keldin n’a pas pu mémoriser l’accès à ce dossier. Sélectionnez-le à nouveau pour conserver l’accès après le redémarrage.")
        XCTAssertNil(defaults.data(forKey: AppStorageKey.outputFolderBookmark))
    }

    @MainActor
    func testOutputFolderBookmarkSuccessPreservesPathAndBookmark() {
        let defaults = isolatedDefaults()
        var requestedURLs: [URL] = []
        let data = Data("fixture bookmark".utf8)
        let application = application(backend: ControlledRunBackend(), defaults: defaults, outputFolderBookmark: { url in
            requestedURLs.append(url)
            return data
        })
        let owner = application.settingsPresentation
        owner.activate()
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent("bookmark-success")

        application.setOutputFolder(folder, presentation: owner)

        XCTAssertEqual(requestedURLs, [folder])
        XCTAssertEqual(application.outputFolder, folder)
        XCTAssertNotEqual(application.benchmarkCoordinator.outputFolder, folder)
        XCTAssertEqual(defaults.string(forKey: AppStorageKey.outputFolderPath), folder.path)
        XCTAssertEqual(defaults.data(forKey: AppStorageKey.outputFolderBookmark), data)
        XCTAssertNil(owner.request)
    }

    @MainActor
    func testSettingsConsentApprovalUsesCapturedProviderAndRechecksGeneration() throws {
        for busy in [false, true] {
            let backend = ControlledRunBackend()
            let application = application(backend: backend)
            let owner = application.settingsPresentation
            owner.activate()
            application.selectAIProvider(.openAI, presentation: owner)
            let request = try XCTUnwrap(owner.request)
            if busy { application.generateFrenchFixture(largePrint: false) }
            let originalProvider = application.aiProvider
            let originalJob = application.generationCoordinator.activeJob
            guard let approved = owner.consume(id: request.id), case let .hostedConsent(provider) = approved.kind else { return XCTFail("Expected owned consent") }

            application.acceptHostedAIConsent(for: provider, presentation: owner)

            XCTAssertEqual(application.hasHostedAIConsent, !busy)
            XCTAssertEqual(application.aiProvider, busy ? originalProvider : .openAI)
            XCTAssertEqual(application.generationCoordinator.activeJob, originalJob)
            XCTAssertFalse(application.showHostedAIConsent)
            if busy {
                XCTAssertTrue(application.isRunning)
                application.cancelGeneration()
            } else {
                XCTAssertEqual(application.modelCoordinator.provider, .openAI)
                XCTAssertTrue(backend.requests.isEmpty)
            }
        }
    }

    @MainActor
    func testSettingsDownloadFailureDoesNotOverwriteRetainedMainError() throws {
        let backend = ControlledRunBackend()
        let application = application(backend: backend)
        application.apply(.error(message: "Retained Main error", code: "fixture"))
        let mainMessage = application.errorMessage
        let owner = application.settingsPresentation
        owner.activate()
        backend.launchError = CocoaError(.executableLoad)

        application.confirmPullModel(ModelDownloadRequest(model: "fixture/model"), presentation: owner)

        XCTAssertTrue(application.showError)
        XCTAssertEqual(application.errorMessage, mainMessage)
        guard case .error = owner.request?.kind else { return XCTFail("Expected Settings error") }
        XCTAssertFalse(application.isRunning)
    }

    @MainActor
    func testLateSettingsRefreshErrorIsRetainedWithoutInvisiblePresentation() async throws {
        let backend = DeferredRefreshBackend()
        let application = application(backend: backend)
        let owner = application.settingsPresentation
        owner.activate()
        application.refreshOllama(presentation: owner)
        await fulfillment(of: [backend.statusStarted], timeout: 2)
        owner.deactivate()

        backend.resumeNext(.failure(CocoaError(.fileReadUnknown)))
        await waitForRefreshCompletion(application)

        XCTAssertFalse(application.showError)
        XCTAssertFalse(owner.blocksCommands)
        XCTAssertNil(owner.request)
        XCTAssertEqual(application.progressEntries.last?.stage, "error")
        owner.activate()
        guard case .error = owner.request?.kind else { return XCTFail("Expected retained Settings error") }
    }

    @MainActor
    func testMainRefreshFailureDoesNotBecomeSettingsOwnedWhenFocusChanges() async throws {
        let backend = DeferredRefreshBackend()
        let application = application(backend: backend)
        application.refreshOllama()
        await fulfillment(of: [backend.statusStarted], timeout: 2)
        application.settingsPresentation.activate()

        backend.resumeNext(.failure(CocoaError(.fileReadUnknown)))
        await waitForRefreshCompletion(application)

        XCTAssertTrue(application.showError)
        XCTAssertNil(application.settingsPresentation.request)
        XCTAssertFalse(application.settingsPresentation.blocksCommands)
        XCTAssertTrue(KeldinCreationContext.allowsNavigation(from: nil, applicationModal: application.hasCommandBlockingPresentation, mainSceneIsFocused: false))
    }

    @MainActor
    func testSettingsPersistenceErrorStaysWithItsExplicitOwner() {
        let backend = ControlledRunBackend()
        let application = application(backend: backend, secrets: FailingSettingsSecrets())
        let settings = application.settingsPresentation
        settings.activate()
        application.openAIAPIKey = "PRIVATE_TEST_KEY"

        application.saveAISettings(presentation: settings)

        XCTAssertFalse(application.showError)
        XCTAssertTrue(settings.blocksCommands)
        guard case let .error(message) = settings.request?.kind else { return XCTFail("Expected a Settings-owned error") }
        XCTAssertFalse(message.contains("PRIVATE_TEST_KEY"))
        settings.deactivate()
        XCTAssertFalse(settings.blocksCommands)
        settings.activate()
        XCTAssertEqual(settings.request?.kind, .error(message))
    }

    @MainActor
    func testSettingsConsentHasAnExplicitOwnerAndDoesNotPresentOnMain() {
        let application = application(backend: ControlledRunBackend())
        let settings = application.settingsPresentation
        settings.activate()
        let original = application.aiProvider

        application.selectAIProvider(.openAI, presentation: settings)

        XCTAssertFalse(application.showHostedAIConsent)
        XCTAssertEqual(settings.request?.kind, .hostedConsent(.openAI))
        XCTAssertEqual(application.aiProvider, original)
        settings.deactivate()
        XCTAssertFalse(settings.blocksCommands)
        XCTAssertNil(settings.request)
        XCTAssertFalse(application.hasHostedAIConsent)
        settings.activate()
        XCTAssertNil(settings.request)
    }

    @MainActor
    func testDownloadRequestDoesNotBlockAnUnrelatedWindowGlobally() {
        let application = application(backend: ControlledRunBackend())
        application.modelToPull = "fixture/model"

        let request = application.requestPullModel()

        XCTAssertEqual(request?.model, "fixture/model")
        XCTAssertFalse(application.hasCommandBlockingPresentation)
    }

    @MainActor
    func testDownloadUsesCapturedEndpointEvenIfSettingsChangeBeforeApproval() throws {
        let backend = ControlledRunBackend()
        let application = application(backend: backend)
        application.ollamaURL = "http://127.0.0.1:11435"
        application.modelToPull = "fixture/captured"
        let request = try XCTUnwrap(application.requestPullModel())
        XCTAssertEqual(request.endpoint, "http://127.0.0.1:11435")
        application.ollamaURL = "http://127.0.0.1:11436"

        application.confirmPullModel(request)

        let run = try XCTUnwrap(backend.requests.first)
        XCTAssertEqual(run.arguments, ["pull-model", "--model", "fixture/captured", "--ollama-url", "http://127.0.0.1:11435"])
        application.cancelGeneration()
    }

    @MainActor
    func testRecommendedDownloadRequestAndCancelPreserveTheSelectedModel() {
        let defaults = isolatedDefaults()
        defaults.set("fixture/previous-model", forKey: AppStorageKey.ollamaModel)
        let backend = ControlledRunBackend()
        let application = application(backend: backend, defaults: defaults)

        XCTAssertTrue(application.canRequestModelDownload)
        let presentation = ModelDownloadPresentation()
        presentation.present(application.requestRecommendedOllamaModel())

        XCTAssertEqual(application.modelToPull, application.ollamaRecommendation.model)
        XCTAssertTrue(presentation.isPresented)
        XCTAssertEqual(application.selectedModel, "fixture/previous-model")
        XCTAssertEqual(application.settingsStore.ollamaModel, "fixture/previous-model")
        XCTAssertEqual(defaults.string(forKey: AppStorageKey.ollamaModel), "fixture/previous-model")
        if let request = presentation.request { presentation.dismiss(id: request.id) }
        XCTAssertFalse(presentation.isPresented)
        XCTAssertEqual(application.selectedModel, "fixture/previous-model")
        XCTAssertEqual(defaults.string(forKey: AppStorageKey.ollamaModel), "fixture/previous-model")
        XCTAssertTrue(backend.requests.isEmpty)
    }

    @MainActor
    func testExplicitUseRecommendedModelStillPersistsWithoutDownloading() {
        let defaults = isolatedDefaults()
        defaults.set("fixture/previous-model", forKey: AppStorageKey.ollamaModel)
        let backend = ControlledRunBackend()
        let application = application(backend: backend, defaults: defaults)

        application.useRecommendedOllamaModel()

        XCTAssertEqual(application.selectedModel, application.ollamaRecommendation.model)
        XCTAssertEqual(application.settingsStore.ollamaModel, application.ollamaRecommendation.model)
        XCTAssertEqual(defaults.string(forKey: AppStorageKey.ollamaModel), application.ollamaRecommendation.model)
        XCTAssertFalse(application.hasCommandBlockingPresentation)
        XCTAssertTrue(backend.requests.isEmpty)
    }

    @MainActor
    func testModelDownloadRequestsDoNotChangeAnythingWhileWorkIsBusy() {
        for benchmark in [false, true] {
            let defaults = isolatedDefaults()
            defaults.set("fixture/previous-model", forKey: AppStorageKey.ollamaModel)
            let backend = ControlledRunBackend()
            let application = application(backend: backend, defaults: defaults)
            if benchmark { application.startBenchmark() }
            else { application.generateFrenchFixture(largePrint: false) }
            application.modelToPull = "fixture/draft-tag"
            XCTAssertFalse(application.canRequestModelDownload)

            XCTAssertNil(application.requestRecommendedOllamaModel())
            XCTAssertNil(application.requestPullModel())
            XCTAssertNil(application.pullSelectedModel())

            XCTAssertFalse(application.hasCommandBlockingPresentation)
            XCTAssertEqual(application.modelToPull, "fixture/draft-tag")
            XCTAssertEqual(application.selectedModel, "fixture/previous-model")
            XCTAssertEqual(defaults.string(forKey: AppStorageKey.ollamaModel), "fixture/previous-model")
            XCTAssertEqual(backend.requests.count, 1)
            if benchmark { application.cancelBenchmark() }
            else { application.cancelGeneration() }
        }
    }

    @MainActor
    func testRecommendedDownloadSelectsOnlyItsCapturedSuccessfulModel() throws {
        for outcome in ["success", "nonzero", "throw", "error", "cancel"] {
            let defaults = isolatedDefaults()
            defaults.set("fixture/previous-model", forKey: AppStorageKey.ollamaModel)
            let backend = ControlledRunBackend()
            let application = application(backend: backend, defaults: defaults)
            let request = try XCTUnwrap(application.requestRecommendedOllamaModel())
            let requested = request.model
            application.modelToPull = "fixture/changed-before-approval"
            application.confirmPullModel(request)
            let run = try XCTUnwrap(backend.requests.first)
            application.modelToPull = "fixture/later-draft"
            switch outcome {
            case "success": run.onFinish(.success(0))
            case "nonzero": run.onFinish(.success(7))
            case "throw": run.onFinish(.failure(CocoaError(.fileReadUnknown)))
            case "error":
                run.onEvent(.error(message: "Fixture download failure", code: "fixture"))
                run.onFinish(.success(0))
            default:
                application.cancelGeneration()
                run.onFinish(.success(0))
            }
            let expected = outcome == "success" ? requested : "fixture/previous-model"
            XCTAssertEqual(application.selectedModel, expected, outcome)
            XCTAssertEqual(defaults.string(forKey: AppStorageKey.ollamaModel), expected, outcome)
            XCTAssertFalse(application.isRunning)
        }
    }

    @MainActor
    func testDownloadApprovalIsConsumedOnceAndRechecksBusyOwnership() throws {
        let backend = ControlledRunBackend()
        let application = application(backend: backend)
        let presentation = ModelDownloadPresentation()
        application.modelToPull = "fixture/captured"
        presentation.present(application.requestPullModel())
        let request = try XCTUnwrap(presentation.request)
        if let approved = presentation.consume(id: request.id) { application.confirmPullModel(approved) }
        if let duplicate = presentation.consume(id: request.id) { application.confirmPullModel(duplicate) }
        XCTAssertEqual(backend.requests.count, 1)
        application.cancelGeneration()

        application.modelToPull = "fixture/next"
        presentation.present(application.requestPullModel())
        let next = try XCTUnwrap(presentation.request)
        application.startBenchmark()
        if let approved = presentation.consume(id: next.id) { application.confirmPullModel(approved) }
        XCTAssertEqual(backend.requests.count, 2) // One download, then one benchmark.
        XCTAssertFalse(application.isRunning)
        XCTAssertFalse(presentation.isPresented)
        application.cancelBenchmark()
    }

    @MainActor
    func testMLXSetupContinuesOnlyTheUnchangedLaunchTarget() throws {
        for change in ["none", "board", "paper", "provider", "model", "dryRun", "output"] {
            let backend = ControlledRunBackend()
            let application = application(backend: backend)
            application.duplicateConfiguration(pendingJob(seed: 73))
            let board = try XCTUnwrap(ExamCatalog.readyBoards.first { $0.usesAI && $0.supports(.apple) && $0.papers.count > 1 })
            application.selectBoard(board)
            application.aiProvider = .apple
            application.appleModel = "fixture/model"
            application.ollamaState = OllamaState(installed: true, running: true, command: nil, message: "Fixture")
            let originalPaperID = application.selectedPaperID
            let originalOutput = application.outputFolder
            application.generate()
            try approveMLXMetadata(application, backend: backend)
            XCTAssertTrue(application.showMLXSetupConfirmation)
            application.confirmMLXSetup()
            let setup = try XCTUnwrap(backend.requests.last)
            switch change {
            case "board":
                let other = try XCTUnwrap(ExamCatalog.readyBoards.first { $0.id != board.id })
                application.catalogStore.selectedBoardID = other.id
                application.catalogStore.selectedPaperID = try XCTUnwrap(other.papers.first).id
            case "paper":
                application.catalogStore.selectedPaperID = try XCTUnwrap(board.papers.first { $0.id != originalPaperID }).id
            case "provider": application.aiProvider = .ollama
            case "model": application.appleModel = "fixture/another-model"
            case "dryRun": application.dryRun = true
            case "output": application.outputFolder = originalOutput.appendingPathComponent("different-folder")
            default: break
            }
            let chosenBoard = application.selectedBoardID
            let chosenPaper = application.selectedPaperID
            let chosenProvider = application.aiProvider
            let chosenModel = application.appleModel
            let chosenOutput = application.outputFolder

            setup.onFinish(.success(0))

            if change == "none" {
                XCTAssertEqual(backend.requests.count, 3)
                let job = try XCTUnwrap(application.generationCoordinator.activeJob)
                XCTAssertEqual(job.configuration.boardID, board.id)
                XCTAssertEqual(job.configuration.paperID, originalPaperID)
                XCTAssertEqual(job.configuration.provider, "apple")
                XCTAssertEqual(job.configuration.model, "fixture/model")
                XCTAssertEqual(job.configuration.seed, 73)
                XCTAssertTrue(application.isRunning)
                application.cancelGeneration()
            } else {
                XCTAssertEqual(backend.requests.count, 2, change)
                XCTAssertFalse(application.isRunning, change)
                XCTAssertNil(application.generationCoordinator.activeJob, change)
                XCTAssertFalse(application.showMLXSetupConfirmation, change)
                XCTAssertEqual(application.status, "Apple MLX is ready", change)
            }
            XCTAssertEqual(application.selectedBoardID, chosenBoard)
            XCTAssertEqual(application.selectedPaperID, chosenPaper)
            XCTAssertEqual(application.aiProvider, chosenProvider)
            XCTAssertEqual(application.appleModel, chosenModel)
            XCTAssertEqual(application.outputFolder, chosenOutput)
        }
    }

    @MainActor
    func testGenerationMutationsRequireTheExactOwningJob() throws {
        let historyURL = try temporaryHistoryURL()
        let store = RecentDocumentStore(directory: historyURL, retentionLimit: 10)
        let coordinator = GenerationCoordinator(history: store)
        let old = pendingJob(seed: 1)
        let current = pendingJob(seed: 2)
        try coordinator.begin(old)
        try coordinator.begin(current)
        coordinator.receive(.progress(stage: "current", message: "Current", progress: 0.2), expectedJobID: current.id)
        let recordFile = historyURL.appendingPathComponent("\(current.id.uuidString).json")
        let bytes = try Data(contentsOf: recordFile)
        let entries = coordinator.progressEntries

        coordinator.receive(.file(role: "question_paper", path: "/stale.pdf"), expectedJobID: old.id)
        coordinator.receive(.done(message: "Old result"), expectedJobID: old.id)
        XCTAssertThrowsError(try coordinator.complete(expectedJobID: old.id, artifacts: [GeneratedFile(role: "question_paper", url: URL(fileURLWithPath: "/stale.pdf"))]))
        XCTAssertThrowsError(try coordinator.cancel(expectedJobID: old.id))
        XCTAssertThrowsError(try coordinator.fail(message: "Old failure", expectedJobID: old.id))

        XCTAssertEqual(coordinator.activeJob?.id, current.id)
        XCTAssertEqual(coordinator.progress, 0.2)
        XCTAssertEqual(coordinator.progressEntries, entries)
        XCTAssertTrue(coordinator.generatedFiles.isEmpty)
        XCTAssertEqual(try Data(contentsOf: recordFile), bytes)
        try coordinator.complete(expectedJobID: current.id, artifacts: [])
        XCTAssertNil(coordinator.activeJob)
        XCTAssertEqual(store.records.first(where: { $0.id == current.id })?.state, .completed)
    }

    @MainActor
    func testPaperArtifactsKeepTheirLaunchTargetAfterSelectionChanges() throws {
        let backend = ControlledRunBackend()
        let application = application(backend: backend)
        let board = try XCTUnwrap(ExamCatalog.readyBoards.first { $0.backendSubject == "economics_aqa" })
        application.selectBoard(board)
        application.selectPaperID("3")
        application.setDryRun(true)
        let originalPaper = application.selectedPaper
        application.generate()
        let job = try XCTUnwrap(application.generationCoordinator.activeJob)
        let run = try XCTUnwrap(backend.requests.first)
        let outputIndex = try XCTUnwrap(run.arguments.firstIndex(of: "--output"))
        let workingFolder = URL(fileURLWithPath: run.arguments[outputIndex + 1])
        application.outputFolder = workingFolder.deletingLastPathComponent().appendingPathComponent("exports")
        let other = try XCTUnwrap(ExamCatalog.readyBoards.first { $0.id != board.id })
        // Exercise the ownership boundary directly; normal UI changes are locked.
        application.catalogStore.selectedBoardID = other.id
        application.catalogStore.selectedPaperID = try XCTUnwrap(other.papers.first).id
        try run.emitPaperFixture(roles: [
            "question_paper", "mark_scheme", "source_booklet", "assessment_package", "package_manifest",
        ])
        run.onEvent(.done(message: "Done"))
        run.onFinish(.success(0))

        let file = try XCTUnwrap(application.currentGenerationFiles.first { $0.role == "question_paper" })
        XCTAssertEqual(file.subject, "\(board.subjectTitle) \(board.shortTitle)")
        XCTAssertEqual(file.paper, originalPaper.title)
        let saved = try XCTUnwrap(application.recentDocumentStore.records.first { $0.id == job.id })
        XCTAssertEqual(saved.artifacts.first { $0.role == "question_paper" }, file)
        XCTAssertEqual(saved.artifacts.count, 5)
        XCTAssertNil(application.generationCoordinator.activeJob)
        XCTAssertFalse(application.isRunning)
    }

    @MainActor
    func testFailedPaperBeginCannotFailAnOlderOwnedRecord() throws {
        let backend = ControlledRunBackend()
        let historyURL = try temporaryHistoryURL()
        let application = application(backend: backend, historyDirectory: historyURL)
        let prior = pendingJob(seed: 3)
        try application.generationCoordinator.begin(prior)
        let active = application.generationCoordinator.activeJob
        let backup = historyURL.deletingLastPathComponent().appendingPathComponent("backup")
        try FileManager.default.moveItem(at: historyURL, to: backup)
        try Data("temporary write blocker".utf8).write(to: historyURL)
        application.selectBoard(try XCTUnwrap(ExamCatalog.readyBoards.first { $0.usesAI }))
        application.setDryRun(true)

        application.generate()

        XCTAssertTrue(backend.requests.isEmpty)
        XCTAssertEqual(application.generationCoordinator.activeJob, active)
        XCTAssertFalse(application.isRunning)
        XCTAssertNil(application.pendingGenerationSeed)
        XCTAssertNil(application.generationEstimate)
    }

    @MainActor
    func testReferenceMaintenanceNeverMutatesAnUnrelatedPaperJob() throws {
        let outcomes: [Result<Int32, Error>?] = [
            .success(0), .success(1), .failure(CocoaError(.fileReadUnknown)), nil,
        ]
        for (isReview, outcome) in [false, true].flatMap({ review in outcomes.map { (review, $0) } }) {
            let backend = ControlledRunBackend()
            let history = try temporaryHistoryURL()
            let application = application(backend: backend, historyDirectory: history)
            application.selectBoard(try XCTUnwrap(ExamCatalog.readyBoards.first { $0.usesAI }))
            application.setDryRun(true)
            application.generate()
            let job = try XCTUnwrap(application.generationCoordinator.activeJob)
            let backup = history.deletingLastPathComponent().appendingPathComponent("history-backup")
            try FileManager.default.moveItem(at: history, to: backup)
            try Data("temporary write blocker".utf8).write(to: history)
            application.cancelGeneration()
            XCTAssertEqual(application.generationCoordinator.activeJob, job)
            try FileManager.default.removeItem(at: history)
            try FileManager.default.moveItem(at: backup, to: history)
            let originalRecords = application.recentDocumentStore.records
            let recordFile = history.appendingPathComponent("\(job.id.uuidString).json")
            let originalBytes = try Data(contentsOf: recordFile)
            let originalProgress = application.generationCoordinator.progress
            let originalFiles = application.generationCoordinator.generatedFiles

            if !isReview {
                application.prepareFrenchReferences()
            } else {
                let request = FrenchReviewRequest(
                    manifest: URL(fileURLWithPath: "/fixture/manifest.json"), reviewer: "Test fixture",
                    decision: .revise,
                    scores: Dictionary(uniqueKeysWithValues: FrenchReviewRequest.rubricKeys.map { ($0, 1) }),
                    notes: "Test fixture only."
                )
                XCTAssertEqual(application.submitFrenchReview(request), .submitted)
            }
            let maintenance = try XCTUnwrap(backend.requests.last)
            XCTAssertEqual(backend.requests.count, 2)
            maintenance.onEvent(.progress(stage: "references", message: "Reference fixture", progress: 0.8))
            maintenance.onEvent(.file(role: "reference_report", path: "/fixture/reference-report.json"))
            if let outcome {
                maintenance.onFinish(outcome)
            } else {
                application.cancelGeneration()
                maintenance.onFinish(.success(0))
            }

            XCTAssertFalse(application.isRunning)
            XCTAssertEqual(application.generationCoordinator.activeJob, job)
            XCTAssertEqual(application.generationCoordinator.progress, originalProgress)
            XCTAssertEqual(application.generationCoordinator.generatedFiles, originalFiles)
            XCTAssertEqual(application.recentDocumentStore.records, originalRecords)
            XCTAssertEqual(try Data(contentsOf: recordFile), originalBytes)
        }
    }

    @MainActor
    func testMaintenanceLaunchFailureCannotFailAnExistingPaper() throws {
        let backend = ControlledRunBackend()
        let application = application(backend: backend)
        let prior = pendingJob(seed: 9)
        try application.generationCoordinator.begin(prior)
        let active = application.generationCoordinator.activeJob
        let records = application.recentDocumentStore.records
        backend.launchError = CocoaError(.executableLoad)

        application.prepareFrenchReferences()

        XCTAssertFalse(application.isRunning)
        XCTAssertEqual(application.generationCoordinator.activeJob, active)
        XCTAssertEqual(application.recentDocumentStore.records, records)
        XCTAssertTrue(backend.requests.isEmpty)
        XCTAssertTrue(application.showError)
    }

    @MainActor
    func testModelManagementDoesNotCollectFilesOrDiscardLastPaperResults() throws {
        for setupMLX in [false, true] {
            let backend = ControlledRunBackend()
            let application = application(backend: backend)
            application.beginDocumentCollection()
            application.apply(.file(role: "question_paper", path: "/fixture/saved-paper.pdf"))
            let files = application.currentGenerationFiles
            application.modelToPull = "fixture-model"
            if setupMLX {
                try approveMLXMetadata(application, backend: backend)
                application.confirmMLXSetup()
            }
            else { application.confirmPullModel(ModelDownloadRequest(model: application.modelToPull)) }
            let run = try XCTUnwrap(backend.requests.last)

            run.onEvent(.file(role: "question_paper", path: "/fixture/not-a-paper.pdf"))
            XCTAssertEqual(application.currentGenerationFiles, files)
            XCTAssertTrue(application.canRemoveGeneratedFile(try XCTUnwrap(files.first)), "Model management must not lock previously completed papers.")
            application.cancelGeneration()
            run.onFinish(.success(0))

            XCTAssertEqual(application.currentGenerationFiles, files)
            XCTAssertEqual(application.generatedFiles, files)
            XCTAssertTrue(application.recentDocumentStore.records.isEmpty)
            XCTAssertFalse(application.isRunning)
        }
    }

    @MainActor
    func testReplacedJobRefusesCallbacksAndPublicationFromThePreviousRun() throws {
        let backend = ControlledRunBackend()
        let application = application(backend: backend)
        application.selectBoard(try XCTUnwrap(ExamCatalog.readyBoards.first { $0.usesAI }))
        application.setDryRun(true)
        application.generate()
        let prior = try XCTUnwrap(backend.requests.first)
        let replacement = pendingJob(seed: 10)
        try application.generationCoordinator.begin(replacement)
        let records = application.recentDocumentStore.records
        let active = application.generationCoordinator.activeJob

        prior.onEvent(.file(role: "question_paper", path: "/fixture/stale.pdf"))
        prior.onEvent(.progress(stage: "stale", message: "Stale", progress: 0.9))
        prior.onFinish(.success(0))

        XCTAssertEqual(application.recentDocumentStore.records, records)
        XCTAssertEqual(application.generationCoordinator.activeJob, active)
        XCTAssertTrue(application.generationCoordinator.generatedFiles.isEmpty)
        XCTAssertTrue(application.currentGenerationFiles.isEmpty)
        XCTAssertTrue(application.generatedFiles.isEmpty)
        XCTAssertTrue(application.showError)
        XCTAssertFalse(application.isRunning)
    }

    @MainActor
    func testBenchmarkZeroExitWithoutResultReportsFailureAndCanRetry() throws {
        for hasPartialMetrics in [false, true] {
            let backend = ControlledRunBackend()
            let benchmark = BenchmarkCoordinator(backend: backend)
            benchmark.start(generationIsRunning: false)
            let run = try XCTUnwrap(backend.requests.first)
            if hasPartialMetrics {
                run.onEvent(.benchmarkMetric(BenchmarkMetric(name: "CPU Cores", value: 8, unit: "cores", detail: nil, score: nil)))
            }
            run.onFinish(.success(0))

            XCTAssertFalse(benchmark.isRunning)
            XCTAssertNil(benchmark.verdict)
            XCTAssertNil(benchmark.progress)
            XCTAssertEqual(benchmark.errorMessage, "The benchmark finished without a result. Try again.")
            if let message = benchmark.errorMessage {
                XCTAssertEqual(NativeInterfaceCopy.benchmarkText(message, locale: Locale(identifier: "en")), "The benchmark finished without a result. Try again.")
                XCTAssertEqual(NativeInterfaceCopy.benchmarkText(message, locale: Locale(identifier: "fr")), "Le test s’est terminé sans résultat. Réessayez.")
            }

            benchmark.start(generationIsRunning: false)
            XCTAssertTrue(benchmark.isRunning)
            XCTAssertNil(benchmark.errorMessage)
            XCTAssertEqual(backend.requests.count, 2)
            XCTAssertTrue(benchmark.metrics.isEmpty)
            run.onEvent(.benchmarkDone(BenchmarkVerdict(score: 0.9, verdict: "Old", detail: "Late result")))
            run.onFinish(.success(0))
            XCTAssertNil(benchmark.verdict)
            XCTAssertTrue(benchmark.isRunning)
            backend.requests[1].onEvent(.benchmarkDone(BenchmarkVerdict(score: 0.8, verdict: "Ready", detail: "Fixture result")))
            backend.requests[1].onFinish(.success(0))
            XCTAssertFalse(benchmark.isRunning)
            XCTAssertEqual(benchmark.verdict?.score, 0.8)
            XCTAssertNil(benchmark.errorMessage)
        }
    }

    @MainActor
    func testBenchmarkZeroExitPreservesReportedBackendError() throws {
        let backend = ControlledRunBackend()
        let benchmark = BenchmarkCoordinator(backend: backend)
        benchmark.start(generationIsRunning: false)
        let run = try XCTUnwrap(backend.requests.first)
        run.onEvent(.error(message: "Fixture folder access failed.", code: "benchmark_failed"))
        run.onFinish(.success(0))
        XCTAssertFalse(benchmark.isRunning)
        XCTAssertNil(benchmark.verdict)
        XCTAssertEqual(benchmark.errorMessage, "Fixture folder access failed.")
    }

    @MainActor
    func testBenchmarkFailureRetainsItsActionableDetailAndCanRetry() throws {
        let failure = NSError(domain: "BenchmarkTransportFixture", code: 91)
        let results: [Result<Int32, Error>] = [.success(1), .failure(failure)]
        for result in results {
            let backend = ControlledRunBackend()
            let benchmark = BenchmarkCoordinator(backend: backend)
            benchmark.start(generationIsRunning: false)
            let failed = try XCTUnwrap(backend.requests.first)
            let message = "The benchmark needs a writable output folder. Check the folder and try again."
            failed.onEvent(.error(message: message, code: "benchmark_output_unusable"))
            failed.onFinish(result)

            XCTAssertFalse(benchmark.isRunning)
            XCTAssertEqual(benchmark.errorMessage, message)
            XCTAssertEqual(benchmark.errorCode, "benchmark_output_unusable")
            benchmark.start(generationIsRunning: false)
            XCTAssertTrue(benchmark.isRunning)
            XCTAssertNil(benchmark.errorMessage)
            XCTAssertNil(benchmark.errorCode)
            XCTAssertEqual(backend.requests.count, 2)
            benchmark.cancel()
        }
    }

    @MainActor
    func testBenchmarkResultKeepsProcessOwnershipUntilItsExit() throws {
        let backend = ControlledRunBackend()
        let benchmark = BenchmarkCoordinator(backend: backend)
        benchmark.start(generationIsRunning: false)
        let run = try XCTUnwrap(backend.requests.first)
        run.onEvent(.benchmarkDone(BenchmarkVerdict(score: 0.8, verdict: "Ready", detail: "Fixture result")))

        XCTAssertTrue(benchmark.isRunning)
        XCTAssertEqual(benchmark.progress, 1)
        benchmark.start(generationIsRunning: false)
        XCTAssertEqual(backend.requests.count, 1)

        run.onFinish(.success(0))
        XCTAssertFalse(benchmark.isRunning)
        benchmark.start(generationIsRunning: false)
        XCTAssertEqual(backend.requests.count, 2)
        benchmark.cancel()
    }

    @MainActor
    func testModelLaunchConfirmationsCannotInterruptBenchmarkOwnership() throws {
        let backend = ControlledRunBackend()
        let application = application(backend: backend)
        application.startBenchmark()
        let status = application.status
        application.modelToPull = "fixture-model"

        application.confirmPullModel(ModelDownloadRequest(model: application.modelToPull))
        application.confirmMLXSetup()

        XCTAssertEqual(backend.requests.count, 1)
        XCTAssertTrue(application.benchmarkCoordinator.isRunning)
        XCTAssertFalse(application.isRunning)
        XCTAssertEqual(application.status, status)
        XCTAssertNil(application.generationCoordinator.activeJob)
        application.cancelBenchmark()
    }

    @MainActor
    func testModelLaunchConfirmationsCannotReplaceGenerationOwnership() throws {
        let backend = ControlledRunBackend()
        let application = application(backend: backend)
        application.generateFrenchFixture(largePrint: false)
        let job = try XCTUnwrap(application.generationCoordinator.activeJob)
        let status = application.status
        application.modelToPull = "fixture-model"

        application.confirmPullModel(ModelDownloadRequest(model: application.modelToPull))
        application.confirmMLXSetup()

        XCTAssertEqual(backend.requests.count, 1)
        XCTAssertEqual(application.status, status)
        XCTAssertEqual(application.generationCoordinator.activeJob, job)
        XCTAssertTrue(application.isRunning)
        application.cancelGeneration()
    }

    @MainActor
    func testModelPullOutcomesNeverFinalizeAnUnrelatedGenerationHistory() throws {
        let outcomes: [Result<Int32, Error>] = [.success(0), .success(1), .failure(CocoaError(.fileReadUnknown))]
        for outcome in outcomes {
            let backend = ControlledRunBackend()
            let history = try temporaryHistoryURL()
            let application = application(backend: backend, historyDirectory: history)
            let board = try XCTUnwrap(ExamCatalog.readyBoards.first { $0.usesAI })
            application.selectBoard(board)
            application.setDryRun(true)
            application.generate()
            let job = try XCTUnwrap(application.generationCoordinator.activeJob)
            let backup = history.deletingLastPathComponent().appendingPathComponent("history-backup")
            try FileManager.default.moveItem(at: history, to: backup)
            try Data("temporary write blocker".utf8).write(to: history)
            application.cancelGeneration()
            XCTAssertEqual(application.generationCoordinator.activeJob, job)
            try FileManager.default.removeItem(at: history)
            try FileManager.default.moveItem(at: backup, to: history)
            let originalHistory = application.recentDocumentStore.records
            let historyFile = history.appendingPathComponent("\(job.id.uuidString).json")
            let originalBytes = try Data(contentsOf: historyFile)
            application.modelToPull = "fixture-model"

            application.confirmPullModel(ModelDownloadRequest(model: application.modelToPull))
            let pull = try XCTUnwrap(backend.requests.last)
            XCTAssertEqual(backend.requests.count, 2)
            pull.onFinish(outcome)

            XCTAssertFalse(application.isRunning)
            XCTAssertEqual(application.generationCoordinator.activeJob, job)
            XCTAssertEqual(application.recentDocumentStore.records, originalHistory)
            XCTAssertEqual(try Data(contentsOf: historyFile), originalBytes)
        }
    }

    @MainActor
    func testGuideDownloadDoesNotSelectOrSaveTheDownloadedModel() async throws {
        let backend = ControlledRunBackend()
        let defaults = isolatedDefaults()
        defaults.set("existing-model:latest", forKey: AppStorageKey.ollamaModel)
        let application = application(backend: backend, defaults: defaults)
        backend.modelGuideResponse = LocalModelGuidance(
            conditionsVerified: true,
            recommendations: [.init(model: "qwen3.5:2b-q4_K_M", estimatedFitNow: true)]
        )
        _ = try await application.localModelGuidance()
        let request = try XCTUnwrap(application.requestPullModel(model: "qwen3.5:2b-q4_K_M"))
        application.confirmPullModel(request)
        let pull = try XCTUnwrap(backend.requests.first)

        pull.onFinish(.success(0))

        XCTAssertEqual(application.selectedModel, "existing-model:latest")
        XCTAssertEqual(defaults.string(forKey: AppStorageKey.ollamaModel), "existing-model:latest")
    }

    @MainActor
    func testGuideRefusesPullAfterPreviouslyFittingModelNoLongerFits() async throws {
        let backend = ControlledRunBackend()
        let application = application(backend: backend)
        let model = "qwen3.5:9b-q4_K_M"
        backend.modelGuideResponse = LocalModelGuidance(
            conditionsVerified: true,
            recommendations: [.init(model: model, estimatedFitNow: true)]
        )
        let first = try await application.localModelGuidance()
        XCTAssertEqual(first?.fittingModels, [model])

        backend.modelGuideResponse = LocalModelGuidance(
            conditionsVerified: true,
            recommendations: [.init(model: model, estimatedFitNow: false)]
        )
        let second = try await application.localModelGuidance()
        XCTAssertEqual(second?.fittingModels, [])
        XCTAssertNil(application.requestPullModel(model: model))
        XCTAssertTrue(backend.requests.isEmpty)
    }

    @MainActor
    func testGuideReadinessRefusalsCannotReuseOrAuthoriseDownloads() async throws {
        let backend = ControlledRunBackend()
        let application = application(backend: backend)
        let model = "qwen3.5:9b-q4_K_M"
        let fitting = LocalModelGuidance.Recommendation(model: model, estimatedFitNow: true)
        for reason in LocalModelGuidance.ReasonCode.allCases {
            backend.modelGuideResponse = .init(conditionsVerified: true, recommendations: [fitting])
            let initial = try await application.localModelGuidance()
            XCTAssertEqual(initial?.fittingModels, [model])
            let pendingRequest = try XCTUnwrap(application.requestPullModel(model: model))

            // Contradictory fit flags may not turn a refusal into consent.
            backend.modelGuideResponse = .init(conditionsVerified: true, recommendations: [fitting], reasonCode: reason)
            let refusal = try await application.localModelGuidance()
            XCTAssertEqual(refusal?.reasonCode, reason)
            XCTAssertEqual(refusal?.fittingModels, [])
            XCTAssertNil(application.requestPullModel(model: model))
            application.confirmPullModel(pendingRequest)
            XCTAssertTrue(backend.requests.isEmpty)
        }
    }

    @MainActor
    func testGuideCannotUseAnEstimateForAnotherOllamaServer() async throws {
        let backend = ControlledRunBackend()
        let application = application(backend: backend)
        backend.modelGuideResponse = LocalModelGuidance(
            conditionsVerified: true,
            recommendations: [.init(model: "qwen3.5:2b-q4_K_M", estimatedFitNow: true)]
        )
        _ = try await application.localModelGuidance()
        let request = try XCTUnwrap(application.requestPullModel(model: "qwen3.5:2b-q4_K_M"))
        application.ollamaURL = "http://127.0.0.1:11435"

        XCTAssertNil(application.requestPullModel(model: "qwen3.5:2b-q4_K_M"))
        application.confirmPullModel(request)

        XCTAssertTrue(backend.requests.isEmpty)
    }

    @MainActor
    func testGuideCannotStartWhileAnotherProviderIsSelected() async throws {
        let backend = ControlledRunBackend()
        let application = application(backend: backend)
        backend.modelGuideResponse = LocalModelGuidance(
            conditionsVerified: true,
            recommendations: [.init(model: "qwen3.5:2b-q4_K_M", estimatedFitNow: true)]
        )
        application.aiProvider = .apple

        let guidance = try await application.localModelGuidance()
        XCTAssertNil(guidance)
        XCTAssertNil(application.requestPullModel(model: "qwen3.5:2b-q4_K_M"))
    }

    @MainActor
    func testProviderRoundTripInvalidatesPendingGuideDownload() async throws {
        let backend = ControlledRunBackend()
        let application = application(backend: backend)
        backend.modelGuideResponse = LocalModelGuidance(
            conditionsVerified: true,
            recommendations: [.init(model: "qwen3.5:2b-q4_K_M", estimatedFitNow: true)]
        )
        _ = try await application.localModelGuidance()
        let request = try XCTUnwrap(application.requestPullModel(model: "qwen3.5:2b-q4_K_M"))

        application.aiProvider = .apple
        application.aiProvider = .ollama
        application.confirmPullModel(request)

        XCTAssertTrue(backend.requests.isEmpty)
    }

    @MainActor
    func testCancelledGuideCheckCannotUseLateFittingResponse() async throws {
        let backend = DeferredRefreshBackend()
        let application = application(backend: backend)
        let model = "qwen3.5:2b-q4_K_M"
        let check = Task { try await application.localModelGuidance() }
        await fulfillment(of: [backend.guideStarted], timeout: 2)
        check.cancel()
        backend.resumeNext(.success([.localModelGuidance(.init(
            conditionsVerified: true, recommendations: [.init(model: model, estimatedFitNow: true)]
        ))]))

        let result = try await check.value
        XCTAssertNil(result)
        XCTAssertNil(application.requestPullModel(model: model))
        XCTAssertTrue(backend.runs.requests.isEmpty)
    }

    @MainActor
    func testProviderRoundTripRejectsFittingReplyFromSuspendedCheck() async throws {
        let backend = DeferredRefreshBackend()
        let application = application(backend: backend)
        let model = "qwen3.5:2b-q4_K_M"
        let check = Task { try await application.localModelGuidance() }
        await fulfillment(of: [backend.guideStarted], timeout: 2)
        application.aiProvider = .apple
        application.aiProvider = .ollama
        backend.resumeNext(.success([.localModelGuidance(.init(
            conditionsVerified: true, recommendations: [.init(model: model, estimatedFitNow: true)]
        ))]))

        let result = try await check.value
        XCTAssertNil(result)
        XCTAssertNil(application.requestPullModel(model: model))
        XCTAssertTrue(backend.runs.requests.isEmpty)
    }

    @MainActor
    func testFailedModelDownloadUsesTheSelectedFrenchMessage() throws {
        let backend = ControlledRunBackend()
        let defaults = isolatedDefaults()
        defaults.set("fr", forKey: "interfaceLanguage")
        let application = application(backend: backend, defaults: defaults)
        let originalModel = application.selectedModel
        application.modelToPull = "fixture-model"
        application.confirmPullModel(ModelDownloadRequest(model: application.modelToPull))
        let pull = try XCTUnwrap(backend.requests.first)

        pull.onFinish(.success(7))

        XCTAssertEqual(application.errorMessage, "Ollama a interrompu le téléchargement du modèle (code de sortie 7). Vérifiez Ollama, puis réessayez.")
        XCTAssertEqual(application.selectedModel, originalModel)
        XCTAssertFalse(application.isRunning)
        XCTAssertTrue(application.recentDocumentStore.records.isEmpty)
    }

    @MainActor
    func testCancellingModelPullDoesNotCancelAnUnrelatedGenerationJob() throws {
        let backend = ControlledRunBackend()
        let history = try temporaryHistoryURL()
        let defaults = isolatedDefaults()
        defaults.set("fr", forKey: "interfaceLanguage")
        let application = application(backend: backend, defaults: defaults, historyDirectory: history)
        let board = try XCTUnwrap(ExamCatalog.readyBoards.first { $0.usesAI })
        application.selectBoard(board)
        application.setDryRun(true)
        application.generate()
        let job = try XCTUnwrap(application.generationCoordinator.activeJob)
        let backup = history.deletingLastPathComponent().appendingPathComponent("history-backup")
        try FileManager.default.moveItem(at: history, to: backup)
        try Data("temporary write blocker".utf8).write(to: history)
        application.cancelGeneration()
        try FileManager.default.removeItem(at: history)
        try FileManager.default.moveItem(at: backup, to: history)
        let originalHistory = application.recentDocumentStore.records
        let historyFile = history.appendingPathComponent("\(job.id.uuidString).json")
        let originalBytes = try Data(contentsOf: historyFile)
        application.modelToPull = "fixture-model"
        application.confirmPullModel(ModelDownloadRequest(model: application.modelToPull))

        application.cancelGeneration()

        XCTAssertFalse(application.isRunning)
        XCTAssertEqual(application.generationCoordinator.activeJob, job)
        XCTAssertEqual(application.recentDocumentStore.records, originalHistory)
        XCTAssertEqual(try Data(contentsOf: historyFile), originalBytes)
        XCTAssertEqual(application.progressEntries.last?.message, "Téléchargement du modèle annulé.")
    }

    @MainActor
    func testHistoryBeginFailurePreservesThePreviousCoordinatorState() throws {
        for hasActiveJob in [false, true] {
            let historyURL = try temporaryHistoryURL()
            let history = RecentDocumentStore(directory: historyURL, retentionLimit: 10)
            let coordinator = GenerationCoordinator(history: history)
            if hasActiveJob {
                let job = pendingJob(seed: 1)
                try coordinator.begin(job)
                coordinator.receive(.progress(stage: "current", message: "Existing job", progress: 0.4), expectedJobID: job.id)
                coordinator.receive(.file(role: "question_paper", path: "/existing/question.pdf"), expectedJobID: job.id)
                try FileManager.default.moveItem(
                    at: historyURL,
                    to: historyURL.deletingLastPathComponent().appendingPathComponent("preserved-history")
                )
            }
            // A regular file at the directory path fails reliably, including for
            // privileged test runners, without changing filesystem permissions.
            try Data("not a directory".utf8).write(to: historyURL)
            let previousJob = coordinator.activeJob
            let previousStatus = coordinator.status
            let previousProgress = coordinator.progress
            let previousEntries = coordinator.progressEntries
            let previousFiles = coordinator.generatedFiles
            let previousHistory = history.records

            XCTAssertThrowsError(try coordinator.begin(pendingJob(seed: 2)))

            XCTAssertEqual(coordinator.activeJob, previousJob)
            XCTAssertEqual(coordinator.status, previousStatus)
            XCTAssertEqual(coordinator.progress, previousProgress)
            XCTAssertEqual(coordinator.progressEntries, previousEntries)
            XCTAssertEqual(coordinator.generatedFiles, previousFiles)
            XCTAssertEqual(history.records, previousHistory)
        }
    }

    @MainActor
    func testUKGenerationRefusesBackendLaunchWhenHistoryCannotBeSaved() throws {
        let backend = ControlledRunBackend()
        let history = try temporaryHistoryURL()
        try Data("not a directory".utf8).write(to: history)
        let application = application(backend: backend, historyDirectory: history)
        let board = try XCTUnwrap(ExamCatalog.readyBoards.first { $0.usesAI })
        application.selectBoard(board)
        application.setDryRun(true)

        application.generate()

        XCTAssertTrue(backend.requests.isEmpty)
        XCTAssertFalse(application.isRunning)
        XCTAssertTrue(application.showError)
        XCTAssertNil(application.generationCoordinator.activeJob)
        XCTAssertTrue(application.recentDocumentStore.records.isEmpty)
        XCTAssertNil(application.pendingGenerationSeed)
        XCTAssertNil(application.generationEstimate)
        application.cancelGeneration()
    }

    @MainActor
    func testFrenchGenerationHistoryFailureLeavesNoPhantomActiveJob() throws {
        let backend = ControlledRunBackend()
        let history = try temporaryHistoryURL()
        try Data("not a directory".utf8).write(to: history)
        let application = application(backend: backend, historyDirectory: history)

        application.generateFrenchFixture(largePrint: false)

        XCTAssertTrue(backend.requests.isEmpty)
        XCTAssertFalse(application.isRunning)
        XCTAssertTrue(application.showError)
        XCTAssertNil(application.generationCoordinator.activeJob)
        XCTAssertNil(application.pendingGenerationSeed)
    }

    @MainActor
    func testCancelledGenerationCannotChangeItsReplacement() throws {
        for french in [false, true] {
            let backend = ControlledRunBackend()
            let application = application(backend: backend)
            if french {
                application.generateFrenchFixture(largePrint: false)
            } else {
                let board = try XCTUnwrap(ExamCatalog.readyBoards.first { $0.usesAI })
                application.selectBoard(board)
                application.setDryRun(true)
                application.generate()
            }
            let cancelled = try XCTUnwrap(backend.requests.first)
            application.cancelGeneration()
            application.generateFrenchFixture(largePrint: true)
            XCTAssertEqual(backend.requests.count, 2)
            let replacementID = try XCTUnwrap(application.generationCoordinator.activeJob?.id)
            let replacementStatus = application.status

            cancelled.onEvent(.progress(stage: "late", message: "Cancelled progress", progress: 0.9))
            cancelled.onEvent(.file(role: "question_paper", path: "/cancelled/sujet.pdf"))
            cancelled.onEvent(.done(message: "Cancelled completion"))
            cancelled.onEvent(.error(message: "Cancelled error", code: "generation_failed"))
            cancelled.onFinish(.success(1))

            XCTAssertTrue(application.isRunning)
            XCTAssertEqual(application.status, replacementStatus)
            XCTAssertEqual(application.generationCoordinator.activeJob?.id, replacementID)
            XCTAssertTrue(application.currentGenerationFiles.isEmpty)
            XCTAssertFalse(application.showError)
            XCTAssertTrue(application.progressEntries.isEmpty)
            backend.requests[1].onEvent(.progress(stage: "current", message: "Current progress", progress: 0.2))
            XCTAssertEqual(application.generationProgress, 0.2)
            application.cancelGeneration()
        }
    }

    @MainActor
    func testSavedFrenchCancellationRecoversOnlyTheOriginalValidatedPDFs() throws {
        enum SavedState: CaseIterable { case intact, altered, missing, linked, wrongPrintSize }
        for savedState in SavedState.allCases {
            let backend = ControlledRunBackend()
            let history = try temporaryHistoryURL()
            let application = application(backend: backend, historyDirectory: history)
            let exportFolder = history.deletingLastPathComponent().appendingPathComponent("export", isDirectory: true)
            try FileManager.default.createDirectory(at: exportFolder, withIntermediateDirectories: true)
            application.outputFolder = exportFolder
            application.generateFrenchFixture(largePrint: false)
            let original = try XCTUnwrap(application.generationCoordinator.activeJob)
            let request = try XCTUnwrap(backend.requests.first)
            let outputFlag = try XCTUnwrap(request.arguments.firstIndex(of: "--output"))
            let root = URL(fileURLWithPath: request.arguments[outputFlag + 1], isDirectory: true)
            let seed = try XCTUnwrap(original.configuration.seed)
            let bundle = "nsi-2027-v36-\(seed)-0123456789ab"
            let directory = root.appendingPathComponent(bundle, isDirectory: true)
            try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
            let publishedLarge = savedState == .wrongPrintSize
            let identity: [String: Any] = [
                "provider": original.configuration.provider, "model": original.configuration.model, "seed": seed,
                "prompt_version": FrenchLLMAssessmentRequest.promptVersion,
                "print_policy": FrenchLLMAssessmentRequest.printPolicy,
                "layout_policy": FrenchLLMAssessmentRequest.layoutPolicy,
                "large_print": publishedLarge,
                "sql_source_policy": FrenchLLMAssessmentRequest.sqlSourcePolicy,
                "source_policy": FrenchLLMAssessmentRequest.sourcePolicy,
                "review_recovery_policy": FrenchLLMAssessmentRequest.reviewRecoveryPolicy,
            ]
            let pdf = PDFDocument()
            pdf.insert(PDFPage(), at: 0)
            let subject = try XCTUnwrap(pdf.dataRepresentation())
            pdf.insert(PDFPage(), at: 1)
            let files = [
                "question_paper": ("sujet.pdf", subject),
                "mark_scheme": ("corrige.pdf", try XCTUnwrap(pdf.dataRepresentation())),
                "assessment_package": ("assessment.json", try JSONSerialization.data(withJSONObject: ["identity": identity])),
            ]
            var artifacts: [String: [String: String]] = [:]
            for (role, (name, data)) in files {
                try data.write(to: directory.appendingPathComponent(name))
                artifacts[role] = ["file": name, "sha256": SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()]
            }
            let manifest: [String: Any] = [
                "schema_version": 1, "assessment": FrenchAssessmentRequest.assessmentID,
                "status": "unreviewed_draft", "generation_origin": "model_authored", "model_used": true,
                "teacher_review": "not_run", "empirical_calibration": "not_run", "identity": identity, "artifacts": artifacts,
                "large_print": publishedLarge,
            ]
            try JSONSerialization.data(withJSONObject: manifest).write(to: directory.appendingPathComponent("manifest.json"))
            let correction = directory.appendingPathComponent("corrige.pdf")
            switch savedState {
            case .intact, .wrongPrintSize: break
            case .altered: try Data("changed".utf8).write(to: correction)
            case .missing: try FileManager.default.removeItem(at: correction)
            case .linked:
                let outside = root.appendingPathComponent("outside.pdf")
                try FileManager.default.moveItem(at: correction, to: outside)
                try FileManager.default.createSymbolicLink(at: correction, withDestinationURL: outside)
            }

            application.cancelGeneration()
            application.generateFrenchFixture(largePrint: true)
            let replacement = try XCTUnwrap(application.generationCoordinator.activeJob)
            let status = application.status
            request.onEvent(.cancelledAfterSave(message: "Cancelled after save", bundle: bundle))
            request.onFinish(.success(130))
            let record = try XCTUnwrap(application.recentDocumentStore.records.first { $0.id == original.id })
            XCTAssertEqual(record.state, .cancelled)
            let expectedNames = savedState == .intact ? ["sujet.pdf", "corrige.pdf"] : []
            XCTAssertEqual(application.historyPDFs(for: original.id).map { $0.url.lastPathComponent }, expectedNames)
            XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: exportFolder.path), [])
            XCTAssertEqual(application.generationCoordinator.activeJob?.id, replacement.id)
            XCTAssertEqual(application.status, status)
            XCTAssertFalse(application.showError)
            XCTAssertTrue(application.currentGenerationFiles.isEmpty)
            application.cancelGeneration()
            if savedState == .intact {
                let correctionFile = try XCTUnwrap(application.historyPDFs(for: original.id).last)
                application.openHistoryPDF(from: [original.id], fileID: correctionFile.id)
                XCTAssertEqual(application.previewedFileID, correctionFile.id)
                XCTAssertEqual(PDFDocument(url: correctionFile.url)?.pageCount, 2)
            }
            let reopened = RecentDocumentStore(directory: history, retentionLimit: 20, defaults: isolatedDefaults())
            try reopened.load()
            let reopenedRecord = try XCTUnwrap(reopened.records.first { $0.id == original.id })
            XCTAssertEqual(reopenedRecord.state, .cancelled)
            XCTAssertEqual(reopenedRecord.artifacts.map { $0.url.lastPathComponent }, expectedNames)
        }
    }

    @MainActor
    func testCancelledGenerationIgnoresBufferedEventsBeforeAnotherRun() throws {
        let backend = ControlledRunBackend()
        let application = application(backend: backend)
        application.generateFrenchFixture(largePrint: false)
        let cancelled = try XCTUnwrap(backend.requests.first)
        application.cancelGeneration()
        let status = application.status
        let entries = application.progressEntries

        cancelled.onEvent(.progress(stage: "late", message: "Late progress", progress: 0.8))
        cancelled.onEvent(.file(role: "question_paper", path: "/cancelled/sujet.pdf"))
        cancelled.onEvent(.done(message: "Late completion"))
        cancelled.onFinish(.success(0))

        XCTAssertFalse(application.isRunning)
        XCTAssertEqual(application.status, status)
        XCTAssertEqual(application.progressEntries, entries)
        XCTAssertTrue(application.currentGenerationFiles.isEmpty)
        XCTAssertFalse(application.showError)
    }

    @MainActor
    func testFinishedGenerationIgnoresRepeatedCallbacks() throws {
        let backend = ControlledRunBackend()
        let application = application(backend: backend)
        application.generateFrenchFixture(largePrint: false)
        let finished = try XCTUnwrap(backend.requests.first)
        finished.onFinish(.success(1))
        let status = application.status
        let entries = application.progressEntries

        finished.onEvent(.file(role: "question_paper", path: "/finished/sujet.pdf"))
        finished.onEvent(.progress(stage: "late", message: "Late progress", progress: 0.8))
        finished.onFinish(.success(0))

        XCTAssertFalse(application.isRunning)
        XCTAssertEqual(application.status, status)
        XCTAssertEqual(application.progressEntries, entries)
        XCTAssertTrue(application.currentGenerationFiles.isEmpty)
    }

    @MainActor
    func testCancelledModelPullCannotSelectModelOrFinishReplacement() throws {
        let backend = ControlledRunBackend()
        let application = application(backend: backend)
        let originalModel = application.selectedModel
        application.modelToPull = "cancelled-model"
        application.confirmPullModel(ModelDownloadRequest(model: application.modelToPull))
        let cancelled = try XCTUnwrap(backend.requests.first)
        application.cancelGeneration()
        application.generateFrenchFixture(largePrint: false)
        let replacementID = try XCTUnwrap(application.generationCoordinator.activeJob?.id)

        cancelled.onFinish(.success(0))

        XCTAssertEqual(application.selectedModel, originalModel)
        XCTAssertTrue(application.isRunning)
        XCTAssertEqual(application.generationCoordinator.activeJob?.id, replacementID)
        XCTAssertEqual(backend.requests.count, 2)
        application.cancelGeneration()
    }

    @MainActor
    func testMLXCancellationWaitsForItsOwnExitWithoutRestartingGeneration() throws {
        let backend = ControlledRunBackend()
        let defaults = isolatedDefaults()
        let application = application(backend: backend, defaults: defaults)
        try approveMLXMetadata(application, backend: backend)
        application.confirmMLXSetup()
        let cancelled = try XCTUnwrap(backend.requests.last)
        application.cancelGeneration()
        XCTAssertTrue(application.isRunning)
        cancelled.onEvent(.error(message: "Cancelled setup", code: "mlx_setup_failed"))
        cancelled.onFinish(.success(0))

        XCTAssertFalse(application.isRunning)
        XCTAssertFalse(application.showError)
        XCTAssertEqual(backend.requests.count, 2)
        XCTAssertNil(defaults.object(forKey: AppStorageKey.preparedMLXModels))
        application.generateFrenchFixture(largePrint: false)
        let replacementID = try XCTUnwrap(application.generationCoordinator.activeJob?.id)
        cancelled.onFinish(.success(0))
        XCTAssertTrue(application.isRunning)
        XCTAssertEqual(application.generationCoordinator.activeJob?.id, replacementID)
        XCTAssertEqual(backend.requests.count, 3)
        application.cancelGeneration()
    }

    @MainActor
    func testSuccessfulMLXSetupHandsOwnershipToTheGenerationRun() throws {
        let backend = ControlledRunBackend()
        let application = application(backend: backend)
        let board = try XCTUnwrap(ExamCatalog.readyBoards.first { $0.usesAI && $0.supports(.apple) })
        application.selectBoard(board)
        application.aiProvider = .apple
        try approveMLXMetadata(application, backend: backend)
        application.confirmMLXSetup()
        let setup = try XCTUnwrap(backend.requests.last)
        setup.onFinish(.success(0))

        XCTAssertEqual(backend.requests.count, 3)
        XCTAssertTrue(application.isRunning)
        let generationID = try XCTUnwrap(application.generationCoordinator.activeJob?.id)
        setup.onEvent(.error(message: "Late setup error", code: "mlx_setup_failed"))
        setup.onFinish(.success(0))
        XCTAssertEqual(application.generationCoordinator.activeJob?.id, generationID)
        XCTAssertTrue(application.isRunning)
        XCTAssertFalse(application.showError)
        XCTAssertEqual(backend.requests.count, 3)
        application.cancelGeneration()
    }

    @MainActor
    func testCancelledBenchmarkCannotChangeItsReplacement() throws {
        let backend = ControlledRunBackend()
        let benchmark = BenchmarkCoordinator(backend: backend)
        benchmark.start(generationIsRunning: false)
        let cancelled = try XCTUnwrap(backend.requests.first)
        benchmark.cancel()
        benchmark.start(generationIsRunning: false)
        XCTAssertEqual(backend.requests.count, 2)

        cancelled.onEvent(.error(message: "Cancelled failure", code: "benchmark_failed"))
        cancelled.onEvent(.benchmarkDone(BenchmarkVerdict(score: 99, verdict: "Old", detail: "Old result")))
        cancelled.onFinish(.success(1))

        XCTAssertTrue(benchmark.isRunning)
        XCTAssertNil(benchmark.errorMessage)
        XCTAssertNil(benchmark.verdict)
        XCTAssertEqual(benchmark.progress, 0)
        backend.requests[1].onEvent(.benchmarkDone(BenchmarkVerdict(score: 0.8, verdict: "Current", detail: "Current result")))
        backend.requests[1].onFinish(.success(0))
        XCTAssertFalse(benchmark.isRunning)
        XCTAssertEqual(benchmark.verdict?.score, 0.8)
        XCTAssertNil(benchmark.errorMessage)
    }

    @MainActor
    func testBackgroundOllamaModelListFailureDoesNotBlockDocuments() async {
        let backend = DeferredRefreshBackend(defersModels: true)
        let application = application(backend: backend)
        application.modelCoordinator.receiveModels([application.selectedModel])
        application.refreshOllama(background: true)
        await fulfillment(of: [backend.statusStarted], timeout: 2)
        backend.resumeNext(.success([.ollamaStatus(installed: true, running: true, command: "ollama", message: "Available")]))
        await fulfillment(of: [backend.modelsStarted], timeout: 2)
        backend.resumeNext(.success([.error(message: "Raw list command failure", code: nil)]))
        await waitForRefreshCompletion(application)

        XCTAssertFalse(application.showError)
        XCTAssertFalse(application.hasCommandBlockingPresentation)
        XCTAssertTrue(application.ollamaState.installed)
        XCTAssertFalse(application.ollamaState.running)
        XCTAssertEqual(application.ollamaState.message, "Ollama is installed but not responding.")
        XCTAssertTrue(application.availableModels.isEmpty)
        XCTAssertFalse(application.hasLoadedOllamaModels)
    }

    @MainActor
    func testBackgroundOllamaRefreshWaitsForModelListBeforeEnablingGeneration() async throws {
        let backend = DeferredRefreshBackend(defersModels: true)
        let application = application(backend: backend)
        application.selectBoard(try XCTUnwrap(ExamCatalog.readyBoards.first { $0.usesAI && $0.supports(.ollama) }))
        application.dryRun = false
        application.aiProvider = .ollama
        let model = application.selectedModel
        application.modelCoordinator.receiveModels([model])
        application.refreshOllama(background: true)
        await fulfillment(of: [backend.statusStarted], timeout: 2)
        backend.resumeNext(.success([.ollamaStatus(installed: true, running: true, command: "ollama", message: "Available")]))
        await fulfillment(of: [backend.modelsStarted], timeout: 2)

        XCTAssertFalse(application.canGenerate)
        application.dryRun = true
        XCTAssertTrue(application.canGenerate)
        application.dryRun = false

        backend.resumeNext(.success([.models([model], message: nil)]))
        await waitForRefreshCompletion(application)
        XCTAssertTrue(application.canGenerate)
    }

    @MainActor
    func testPreviewPreemptingBackgroundOllamaRefreshLeavesNoUnverifiedModels() async throws {
        let backend = DeferredRefreshBackend(defersModels: true)
        let application = application(backend: backend)
        application.selectBoard(try XCTUnwrap(ExamCatalog.readyBoards.first { $0.usesAI && $0.supports(.ollama) }))
        application.aiProvider = .ollama
        application.ollamaState = .init(installed: true, running: true, command: "ollama", message: "Available")
        application.modelCoordinator.receiveModels([application.selectedModel])
        application.refreshOllama(background: true)
        await fulfillment(of: [backend.statusStarted], timeout: 2)
        backend.resumeNext(.success([.ollamaStatus(installed: true, running: true, command: "ollama", message: "Available")]))
        await fulfillment(of: [backend.modelsStarted], timeout: 2)

        application.setDryRun(true)
        application.generate()
        XCTAssertTrue(application.isRunning)
        application.cancelGeneration()
        application.setDryRun(false)
        let previewStatus = application.status

        backend.resumeNext(.success([.error(message: "Late model list failure")]))
        await waitForRefreshCompletion(application)
        XCTAssertFalse(application.canGenerate)
        XCTAssertFalse(application.ollamaState.running)
        XCTAssertTrue(application.availableModels.isEmpty)
        XCTAssertFalse(application.hasLoadedOllamaModels)
        XCTAssertEqual(application.status, previewStatus)
    }

    @MainActor
    func testIncompleteBackgroundOllamaReplyCannotEnableGeneration() async throws {
        let backend = DeferredRefreshBackend(defersModels: true)
        let application = application(backend: backend)
        application.selectBoard(try XCTUnwrap(ExamCatalog.readyBoards.first { $0.usesAI && $0.supports(.ollama) }))
        application.aiProvider = .ollama
        application.dryRun = false
        application.refreshOllama(background: true)
        await fulfillment(of: [backend.statusStarted], timeout: 2)
        backend.resumeNext(.success([.ollamaStatus(installed: true, running: true, command: "ollama", message: "Available")]))
        await fulfillment(of: [backend.modelsStarted], timeout: 2)
        backend.resumeNext(.success([]))
        await waitForRefreshCompletion(application)

        XCTAssertFalse(application.canGenerate)
        XCTAssertFalse(application.ollamaState.running)
        XCTAssertFalse(application.hasCommandBlockingPresentation)
    }

    @MainActor
    func testIncompatibleBackgroundOllamaHelperDoesNotBlockDocuments() async {
        let backend = DeferredRefreshBackend()
        let application = application(backend: backend)
        application.refreshOllama(background: true)
        await fulfillment(of: [backend.statusStarted], timeout: 2)
        backend.resumeNext(.success([.hello(protocolVersion: 1, backendVersion: "old", capabilities: [])]))
        await waitForRefreshCompletion(application)

        XCTAssertFalse(application.hasCommandBlockingPresentation)
        XCTAssertTrue(application.errorMessage.isEmpty)
        XCTAssertEqual(application.ollamaState, OllamaState())
    }

    @MainActor
    func testOllamaRefreshCapturesConfiguredEndpointForStatusAndModels() async {
        let backend = DeferredRefreshBackend(defersModels: true)
        let application = application(backend: backend)
        application.ollamaURL = "http://127.0.0.1:11435"
        application.refreshOllama()
        await fulfillment(of: [backend.statusStarted], timeout: 2)
        backend.resumeNext(.success([]))
        await fulfillment(of: [backend.modelsStarted], timeout: 2)
        backend.resumeNext(.success([.models(["fixture:latest"], message: nil)]))
        await waitForRefreshCompletion(application)
        XCTAssertEqual(backend.collectionArguments, [
            ["ollama-status", "--ollama-url", "http://127.0.0.1:11435"],
            ["list-models", "--ollama-url", "http://127.0.0.1:11435"]
        ])
        XCTAssertEqual(application.availableModels, ["fixture:latest"])
    }

    @MainActor
    func testEndpointChangeInvalidatesDiscoveryAndInFlightStatusEvenIfChangedBack() async {
        let backend = DeferredRefreshBackend()
        let application = application(backend: backend)
        application.ollamaURL = "http://127.0.0.1:11435"
        application.availableModels = ["previous:latest"]
        application.hasLoadedOllamaModels = true
        application.refreshOllama()
        await fulfillment(of: [backend.statusStarted], timeout: 2)
        application.ollamaURL = "http://127.0.0.1:11436"
        application.ollamaURL = "http://127.0.0.1:11435"
        backend.resumeNext(.success([.ollamaStatus(installed: true, running: true, command: nil, message: "Stale endpoint")]))
        await waitForRefreshCompletion(application)
        XCTAssertTrue(application.availableModels.isEmpty)
        XCTAssertFalse(application.hasLoadedOllamaModels)
        XCTAssertFalse(application.ollamaState.running)
        XCTAssertEqual(backend.collectionArguments.count, 1)
    }

    @MainActor
    func testEndpointChangeRejectsInFlightModelsAndKeepsCapturedRequestURL() async {
        let backend = DeferredRefreshBackend(defersModels: true)
        let application = application(backend: backend)
        application.ollamaURL = "http://127.0.0.1:11435"
        application.refreshOllama()
        await fulfillment(of: [backend.statusStarted], timeout: 2)
        backend.resumeNext(.success([]))
        await fulfillment(of: [backend.modelsStarted], timeout: 2)
        application.ollamaURL = "http://127.0.0.1:11436"
        backend.resumeNext(.success([.models(["stale:latest"], message: nil)]))
        await waitForRefreshCompletion(application)
        XCTAssertTrue(application.availableModels.isEmpty)
        XCTAssertFalse(application.hasLoadedOllamaModels)
        XCTAssertEqual(backend.collectionArguments.last, ["list-models", "--ollama-url", "http://127.0.0.1:11435"])
    }

    @MainActor
    func testLateOllamaStatusCannotPoisonModelFreeFrenchGeneration() async throws {
        let backend = DeferredRefreshBackend()
        let application = application(backend: backend)
        application.refreshOllama()
        await fulfillment(of: [backend.statusStarted], timeout: 2)
        application.generateFrenchFixture(largePrint: false)
        let status = application.status
        let jobID = try XCTUnwrap(application.generationCoordinator.activeJob?.id)

        backend.resumeNext(.success([.error(message: "Stale Ollama status", code: "ollama_failed")]))
        await waitForRefreshCompletion(application)

        XCTAssertTrue(application.isRunning)
        XCTAssertEqual(application.status, status)
        XCTAssertEqual(application.generationCoordinator.activeJob?.id, jobID)
        XCTAssertFalse(application.showError)
        XCTAssertTrue(application.progressEntries.isEmpty)
        XCTAssertEqual(backend.collectionArguments, [["ollama-status", "--ollama-url", AppDefaults.ollamaURL]])
        application.cancelGeneration()
    }

    @MainActor
    func testLateOllamaModelsCannotPoisonFrenchGeneration() async throws {
        let backend = DeferredRefreshBackend(defersModels: true)
        let application = application(backend: backend)
        application.refreshOllama()
        await fulfillment(of: [backend.statusStarted], timeout: 2)
        backend.resumeNext(.success([]))
        await fulfillment(of: [backend.modelsStarted], timeout: 2)
        application.generateFrenchFixture(largePrint: true)
        let status = application.status

        backend.resumeNext(.success([.error(message: "Stale Ollama models", code: "ollama_failed")]))
        await waitForRefreshCompletion(application)

        XCTAssertTrue(application.isRunning)
        XCTAssertEqual(application.status, status)
        XCTAssertFalse(application.showError)
        XCTAssertTrue(application.progressEntries.isEmpty)
        application.cancelGeneration()
    }

    @MainActor
    func testLateOllamaCollectionFailureCannotPoisonFrenchGeneration() async throws {
        let backend = DeferredRefreshBackend()
        let application = application(backend: backend)
        application.refreshOllama()
        await fulfillment(of: [backend.statusStarted], timeout: 2)
        application.generateFrenchFixture(largePrint: false)
        let status = application.status

        backend.resumeNext(.failure(CocoaError(.fileReadUnknown)))
        await waitForRefreshCompletion(application)

        XCTAssertTrue(application.isRunning)
        XCTAssertEqual(application.status, status)
        XCTAssertFalse(application.showError)
        XCTAssertTrue(application.progressEntries.isEmpty)
        application.cancelGeneration()
    }

    @MainActor
    func testRefreshStaysObsoleteAfterTheNewRunFinishes() async throws {
        let backend = DeferredRefreshBackend()
        let application = application(backend: backend)
        application.refreshOllama()
        await fulfillment(of: [backend.statusStarted], timeout: 2)
        application.generateFrenchFixture(largePrint: false)
        let generation = try XCTUnwrap(backend.runs.requests.first)
        generation.onFinish(.success(1))
        XCTAssertFalse(application.isRunning)
        let error = application.errorMessage
        let entries = application.progressEntries

        backend.resumeNext(.success([.error(message: "Stale refresh after completion", code: "ollama_failed")]))
        await waitForRefreshCompletion(application)

        XCTAssertEqual(application.errorMessage, error)
        XCTAssertEqual(application.progressEntries, entries)
        XCTAssertEqual(backend.collectionArguments, [["ollama-status", "--ollama-url", AppDefaults.ollamaURL]])
    }

    @MainActor
    func testLateOllamaRefreshCannotChangeAnActiveBenchmark() async {
        let backend = DeferredRefreshBackend()
        let application = application(backend: backend)
        application.refreshOllama()
        await fulfillment(of: [backend.statusStarted], timeout: 2)
        application.startBenchmark()
        let status = application.status

        backend.resumeNext(.success([.error(message: "Stale refresh during benchmark", code: "ollama_failed")]))
        await waitForRefreshCompletion(application)

        XCTAssertTrue(application.benchmarkCoordinator.isRunning)
        XCTAssertEqual(application.status, status)
        XCTAssertFalse(application.showError)
        XCTAssertNil(application.benchmarkCoordinator.errorMessage)
        XCTAssertEqual(backend.collectionArguments, [["ollama-status", "--ollama-url", AppDefaults.ollamaURL]])
        application.cancelBenchmark()
    }

    @MainActor
    private func waitForRefreshCompletion(_ application: ApplicationCoordinator) async {
        let finished = expectation(description: "Ollama refresh finished")
        let subscription = application.$isRefreshingOllama
            .filter { !$0 }
            .prefix(1)
            .sink { _ in finished.fulfill() }
        await fulfillment(of: [finished], timeout: 2)
        subscription.cancel()
    }

    @MainActor
    private func approveMLXMetadata(_ application: ApplicationCoordinator, backend: ControlledRunBackend, cached: Bool = false) throws {
        if !application.isRunning { application.requestMLXDownloadInfo() }
        let request = try XCTUnwrap(backend.requests.last)
        XCTAssertEqual(request.arguments.first, "mlx-download-info")
        request.onEvent(.mlxDownloadInfo(MLXDownloadInfo(
            model: application.appleModel.trimmingCharacters(in: .whitespacesAndNewlines),
            downloadBytes: cached ? 0 : 1024, cached: cached, revision: String(repeating: "a", count: 40)
        )))
        request.onFinish(.success(0))
        XCTAssertTrue(application.showMLXSetupConfirmation)
    }

    @MainActor
    private func application(
        backend: any BackendRunning, defaults: UserDefaults? = nil, historyDirectory: URL? = nil,
        secrets: any SecretStoring = RunIsolationSecrets(),
        localPaperMemoryMonitor: any LocalPaperMemoryMonitoring = ControlledMemoryMonitor(),
        outputFolderBookmark: @escaping (URL) throws -> Data = { url in
            try url.bookmarkData(options: .withSecurityScope, includingResourceValuesForKeys: nil, relativeTo: nil)
        }
    ) -> ApplicationCoordinator {
        let defaults = defaults ?? isolatedDefaults()
        defaults.set(true, forKey: AppStorageKey.hasSeenWelcome)
        defaults.set(false, forKey: AppStorageKey.notificationsEnabled)
        let history = historyDirectory ?? FileManager.default.temporaryDirectory.appendingPathComponent("KeldinRunIsolation-\(UUID().uuidString)")
        addTeardownBlock { try? FileManager.default.removeItem(at: history) }
        let app = ApplicationCoordinator(
            defaults: defaults, secrets: secrets, historyDirectory: history, backend: backend,
            outputFolderBookmark: outputFolderBookmark, localPaperMemoryMonitor: localPaperMemoryMonitor
        )
        app.enablesArchivedFrenchTestFixtures = true
        return app
    }

    private func temporaryHistoryURL() throws -> URL {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent("KeldinHistoryFailure-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        addTeardownBlock { try? FileManager.default.removeItem(at: root) }
        return root.appendingPathComponent("history")
    }

    private func pendingJob(seed: Int, createdAt: Date = Date()) -> GenerationJobRecord {
        GenerationJobRecord(
            configuration: GenerationConfiguration(
                boardID: "economics-aqa", paperID: "1", provider: "ollama",
                model: "fixture", seed: seed, dryRun: false
            ),
            provenance: GenerationProvenance(appVersion: "test", provider: "ollama", model: "fixture"),
            state: .pending, artifacts: [],
            qualification: QualificationSnapshot(
                engineeringValidated: false, visuallyCalibrated: false, empiricallyCalibrated: false
            ),
            createdAt: createdAt
        )
    }
}

private final class FailingSettingsSecrets: SecretStoring {
    func read(_ account: String) -> String { "" }
    func save(_ value: String, account: String) throws { throw SecretStoreError.unexpected(operation: .write) }
}

// Each instance is driven synchronously by one main-actor test. Captured callbacks
// retain the production main-actor contract without launching a helper or model.
final class ControlledRunBackend: BackendRunning, @unchecked Sendable {
    struct Request {
        let arguments: [String]
        let environment: [String: String]
        let onEvent: @Sendable @MainActor (BackendEvent) -> Void
        let onFinish: @Sendable @MainActor (Result<Int32, Error>) -> Void

        @MainActor
        func emitPaperFixture(roles: [String]) throws {
            let index = try XCTUnwrap(arguments.firstIndex(of: "--output"))
            let root = URL(fileURLWithPath: arguments[index + 1], isDirectory: true)
            try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
            for role in roles {
                let ext = switch role {
                case "package_manifest", "assessment_package": "json"
                case "skeleton_program": "py"
                case "data_file": "txt"
                default: "pdf"
                }
                let url = root.appendingPathComponent(role + "." + ext)
                if ext == "pdf" {
                    let document = PDFDocument()
                    document.insert(PDFPage(), at: 0)
                    XCTAssertTrue(document.write(to: url))
                } else {
                    try Data((ext == "json" ? "{}" : "fixture").utf8).write(to: url)
                }
                onEvent(.file(role: role, path: url.path))
            }
        }
    }

    private(set) var requests: [Request] = []
    private(set) var lastProcess: Process?
    private(set) var cancelledProcessIDs: [ObjectIdentifier] = []
    var launchError: Error?
    var modelGuideResponse: LocalModelGuidance?

    func run(
        arguments: [String], environment: [String: String],
        onEvent: @escaping @Sendable @MainActor (BackendEvent) -> Void,
        onFinish: @escaping @Sendable @MainActor (Result<Int32, Error>) -> Void
    ) throws -> Process {
        if let launchError { throw launchError }
        requests.append(Request(arguments: arguments, environment: environment, onEvent: onEvent, onFinish: onFinish))
        let process = ControlledProcess()
        lastProcess = process
        return process
    }

    func collect(arguments: [String]) async throws -> [BackendEvent] {
        if arguments == ["local-model-guidance"], let modelGuideResponse {
            return [.localModelGuidance(modelGuideResponse)]
        }
        return []
    }

    func cancel(_ process: Process) {
        cancelledProcessIDs.append(ObjectIdentifier(process))
        process.terminate()
    }
}

@MainActor
private final class ControlledMemoryMonitor: LocalPaperMemoryMonitoring {
    private(set) var signals: [@MainActor @Sendable () -> Void] = []
    func start(_ onPressure: @escaping @MainActor @Sendable () -> Void) { signals.append(onPressure) }
    func stop() {}
}

private final class ControlledProcess: Process, @unchecked Sendable {
    private(set) var terminationRequests = 0
    var reportsRunning = true
    override var isRunning: Bool { reportsRunning }
    override func terminate() { terminationRequests += 1 }
}

// Continuations may be installed on a background executor. Protect their queue
// while tests drive the public refresh and generation actions on the main actor.
private final class DeferredRefreshBackend: BackendRunning, @unchecked Sendable {
    let runs = ControlledRunBackend()
    let statusStarted = XCTestExpectation(description: "Ollama status collection started")
    let modelsStarted = XCTestExpectation(description: "Ollama models collection started")
    let guideStarted = XCTestExpectation(description: "Ollama guide collection started")
    private let lock = NSLock()
    private let defersModels: Bool
    private var arguments: [[String]] = []
    private var continuations: [CheckedContinuation<[BackendEvent], Error>] = []

    init(defersModels: Bool = false) {
        self.defersModels = defersModels
    }

    var collectionArguments: [[String]] { lock.withLock { arguments } }

    func run(
        arguments: [String], environment: [String: String],
        onEvent: @escaping @Sendable @MainActor (BackendEvent) -> Void,
        onFinish: @escaping @Sendable @MainActor (Result<Int32, Error>) -> Void
    ) throws -> Process {
        try runs.run(arguments: arguments, environment: environment, onEvent: onEvent, onFinish: onFinish)
    }

    func collect(arguments: [String]) async throws -> [BackendEvent] {
        lock.withLock { self.arguments.append(arguments) }
        let isStatus = arguments.first == "ollama-status"
        let isGuide = arguments == ["local-model-guidance"]
        guard isGuide || isStatus || defersModels else { return [] }
        return try await withCheckedThrowingContinuation { continuation in
            lock.withLock { continuations.append(continuation) }
            (isGuide ? guideStarted : isStatus ? statusStarted : modelsStarted).fulfill()
        }
    }

    func resumeNext(_ result: Result<[BackendEvent], Error>) {
        let continuation = lock.withLock { continuations.removeFirst() }
        continuation.resume(with: result)
    }
}

private struct RunIsolationSecrets: SecretStoring {
    func read(_ account: String) -> String { "" }
    func save(_ value: String, account: String) {}
}
