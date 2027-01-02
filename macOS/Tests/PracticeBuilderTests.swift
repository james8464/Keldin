import Foundation
import PDFKit
import XCTest
@testable import Keldin

final class PracticeBuilderTests: XCTestCase {
    private func sample() throws -> PracticeSet {
        try PracticeSet.build(board: "cs", topics: [.binary, .storage, .addressing, .algorithms],
                              level: .standard, count: 10, minutes: 15)
    }

    private func tempFolder() throws -> URL {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: url, withIntermediateDirectories: false)
        addTeardownBlock { try? FileManager.default.removeItem(at: url) }
        return url
    }

    @MainActor
    func testEveryReadyBoardOffersPracticeAndEquivalentTopicSlots() throws {
        for board in ExamCatalog.readyBoards {
            let topics = PracticeTopic.subjects(for: board.backendSubject ?? "")
            XCTAssertFalse(topics.isEmpty, board.id)
            for level in PracticeLevel.allCases {
                let set = try PracticeSet.build(board: board.id, topics: topics, level: level, count: 30, minutes: 45)
                let variant = try set.variant()
                XCTAssertEqual(set.items.map(\.topic), variant.items.map(\.topic))
                XCTAssertTrue(Set(set.items.map(\.prompt)).isDisjoint(with: variant.items.map(\.prompt)))
                XCTAssertEqual(try set.mark(set.items.map(\.answer)), Array(repeating: true, count: 30))
                XCTAssertTrue(set.items.allSatisfy { !$0.hint.isEmpty && !$0.solution.isEmpty })
                XCTAssertEqual(variant.minutes, 45)
                XCTAssertNotEqual(set.formID, variant.formID)
            }
        }
    }

    func testBinaryAnswersDerivedFromPrintedBits() throws {
        for level in [PracticeLevel.foundation, .standard] {
            for _ in 0..<24 {
                let item = try PracticeTopic.binary.fresh(level: level, avoiding: [])
                let byte = try XCTUnwrap(UInt8(item.prompt.split(separator: " ")[1], radix: 2))
                let expected = level == .foundation ? Int(byte) : Int(Int8(bitPattern: byte))
                XCTAssertEqual(item.answer, String(expected))
                XCTAssertTrue(item.accepts("\(expected).00"))
                XCTAssertFalse(item.accepts("\(expected)units"))
                XCTAssertFalse(item.accepts("\(expected)e0"))
            }
        }
    }

    func testTeacherQuestionsAndVariantsRemainBoundToForm() throws {
        var paper = try sample()
        let fixed = try PracticeItem.gapFill(passage: "An algorithm is a finite sequence of steps.", term: "algorithm")
        XCTAssertFalse(fixed.prompt.contains("algorithm"))
        XCTAssertTrue(fixed.accepts("  ALGORITHM "))
        XCTAssertThrowsError(try PracticeItem.gapFill(passage: "Data and more data.", term: "Data"))
        XCTAssertThrowsError(try PracticeItem.gapFill(passage: "Data structures.", term: "struct"))
        paper.items[0].locked = true
        paper.items.append(fixed)
        let another = try paper.variant()
        XCTAssertEqual(paper.items[0], another.items[0])
        XCTAssertEqual(paper.items.last, another.items.last)
        XCTAssertThrowsError(try paper.variant(replacing: paper.items[0].id))
        XCTAssertThrowsError(try another.markClass(paper.answerTemplate))
        XCTAssertThrowsError(try paper.mark([]))
        let columns = (["S001", paper.formID] + paper.items.map(\.answer)).joined(separator: "\t")
        let scores = try paper.markClass(paper.answerTemplate.replacingOccurrences(of: "S001", with: "S002") + columns + "\r\n")
        XCTAssertTrue(scores.contains("S001\t11\t11"))
        XCTAssertTrue(scores.contains("S002\t0\t11"))
        XCTAssertTrue(scores.contains("Q11\t1\t2"))
        XCTAssertThrowsError(try paper.markClass(paper.answerTemplate + columns))
        XCTAssertThrowsError(try paper.markClass(paper.answerTemplate.replacingOccurrences(of: "S001", with: "=1+2")))
    }

    func testTimedAttemptCutoffAndReviewSchedule() throws {
        let paper = try sample(), now = Date()
        var run = PracticeAttempt(paper: paper, timed: true, now: now)
        let deadline = try XCTUnwrap(run.deadline)
        for i in paper.items.indices {
            run.enter(paper.items[i].answer, at: i, now: i == 0 ? deadline : deadline.addingTimeInterval(-1))
        }
        let answers = try XCTUnwrap(run.submit())
        XCTAssertFalse(answers[0])
        XCTAssertNil(run.submit())
        XCTAssertEqual(run.missed?.items, [paper.items[0]])
        var history = PracticeProgress()
        history.record(paper, results: answers, at: now)
        let failed = try XCTUnwrap(history.topics[paper.items[0].topic])
        let passed = try XCTUnwrap(history.topics[paper.items[1].topic])
        XCTAssertLessThan(failed.due, passed.due)
        XCTAssertEqual(history.recent, paper.items.map(\.fingerprint))
        XCTAssertFalse(String(decoding: try JSONEncoder().encode(history), as: UTF8.self).contains(paper.items[0].prompt))
    }

    func testDamagedPracticeHistoryCannotOverflowOrIndexOutsideSchedule() throws {
        let paper = try sample()
        let key = paper.items[0].topic
        let expected = paper.items.filter { $0.topic == key }.count
        for invalid in [PracticeProgress.Topic(streak: -3), .init(streak: Int.max), .init(attempts: Int.max)] {
            var progress = PracticeProgress(topics: [key: invalid])
            progress.record(paper, results: Array(repeating: true, count: paper.items.count), at: Date())
            XCTAssertEqual(progress.topics[key]?.attempts, expected)
            XCTAssertEqual(progress.topics[key]?.correct, expected)
            XCTAssertEqual(progress.topics[key]?.streak, 1)
        }
    }

    func testNavigationWrapsAndSkipsTheCurrentQuestion() throws {
        let paper = try sample(), now = Date()
        var run = PracticeAttempt(paper: paper, timed: false)
        for i in paper.items.indices {
            run.enter(i == 7 ? " \t " : paper.items[i].answer, at: i, now: now)
        }
        XCTAssertEqual(run.indices(.unanswered), [7])
        XCTAssertEqual(run.next(.unanswered, after: 8), 7)
        XCTAssertNil(run.next(.unanswered, after: 7))
        for index in [7, 2, 7, 60, -1] { run.flag(true, at: index, now: now) }
        XCTAssertEqual(run.indices(.flagged), [2, 7])
        XCTAssertEqual(run.next(.flagged, after: 7), 2)
        XCTAssertEqual(run.next(.flagged, after: 2), 7)
        run.flag(false, at: 7, now: now)
        XCTAssertNil(run.next(.flagged, after: 2))
        XCTAssertNil(run.retry(.flagged))
        XCTAssertTrue(run.indices(.missed).isEmpty)
    }

    func testAFlaggedCorrectAnswerCanBeStudiedAgainWithoutChangingTheScore() throws {
        let paper = try sample(), now = Date()
        var run = PracticeAttempt(paper: paper, timed: true, now: now)
        let deadline = try XCTUnwrap(run.deadline)
        for i in paper.items.indices where i != 3 {
            run.enter(i == 1 ? "wrong" : paper.items[i].answer, at: i, now: now)
        }
        run.flag(true, at: 2, now: now)
        run.flag(true, at: 1, now: now)
        run.flag(false, at: 2, now: deadline)
        run.flag(true, at: 3, now: deadline)
        let scores = try XCTUnwrap(run.submit())
        XCTAssertEqual(scores.filter { $0 }.count, 8)
        run.flag(false, at: 2, now: now)
        run.enter("wrong", at: 2, now: now)
        XCTAssertEqual(run.answers[2], paper.items[2].answer)
        XCTAssertEqual(run.indices(.flagged), [1, 2])
        XCTAssertEqual(run.indices(.missed), [1, 3])
        XCTAssertEqual(run.retry(.unanswered)?.items, [paper.items[3]])
        let retry = try XCTUnwrap(run.retry(.flagged))
        XCTAssertEqual(retry.items, [paper.items[1], paper.items[2]])
        let next = PracticeAttempt(paper: retry, timed: false)
        XCTAssertTrue(next.flagged.isEmpty)
        XCTAssertEqual(next.answers, ["", ""])
        XCTAssertNil(next.deadline)
        XCTAssertEqual(run.results, scores)
    }

    func testPerfectScoreWithoutFlagsHasNoFocusedRetry() throws {
        let paper = try sample(), now = Date()
        var run = PracticeAttempt(paper: paper, timed: false)
        for i in paper.items.indices { run.enter(paper.items[i].answer, at: i, now: now) }
        XCTAssertNotNil(run.submit())
        XCTAssertEqual(run.indices(.all), Array(paper.items.indices))
        XCTAssertNil(run.retry(.flagged))
        XCTAssertNil(run.retry(.unanswered))
        XCTAssertNil(run.missed)
    }

    func testImportKeepsOnlyStandaloneQuestionsFromSameBoard() throws {
        let valid: [String: Any] = [
            "marks": 1, "prompt": "Which option is an even number?", "choices": ["3", "7", "8", "9"],
            "context": [String](), "correct_choice": 2, "source_dependency": "none",
            "mark_scheme": ["C. Eight is divisible by two."],
        ]
        var figure = valid, invalid = valid
        figure["prompt"] = "Read Figure 1 to find the price."
        invalid["correct_choice"] = 4
        let data = try JSONSerialization.data(withJSONObject: [
            "subject": "accounting_aqa", "preview": true, "items": [valid, valid, figure, invalid],
        ])
        XCTAssertThrowsError(try PracticeQuestionImport.questions(data, subject: "economics_aqa"))
        let questions = try PracticeQuestionImport.questions(data, subject: "accounting_aqa")
        XCTAssertEqual(questions.count, 1)
        let first = try XCTUnwrap(questions.first)
        XCTAssertTrue(first.locked)
        XCTAssertEqual(first.topic, "Preview question")
        XCTAssertTrue(first.accepts("c"))
        XCTAssertFalse(first.accepts("2"))
        XCTAssertTrue(first.prompt.contains("C    8"))
    }

    func testImportRejectsAmbiguousJSONTypesAndEmptyQuestions() throws {
        let question: [String: Any] = [
            "marks": 1, "prompt": "Which option is an even number?", "choices": ["3", "7", "8", "9"],
            "context": [String](), "correct_choice": 2, "chart_values": [Int](),
            "mark_scheme": ["C. Eight is divisible by two."],
        ]
        func load(_ item: [String: Any], preview: Any = false) throws -> [PracticeItem] {
            let data = try JSONSerialization.data(withJSONObject: [
                "subject": "accounting_aqa", "preview": preview, "items": [item],
            ])
            return try PracticeQuestionImport.questions(data, subject: "accounting_aqa")
        }
        XCTAssertEqual(try load(question).count, 1)
        XCTAssertThrowsError(try load(question, preview: 1))
        let malformed: [String: Any] = [
            "marks": true, "correct_choice": false, "chart_values": "missing", "prompt": "   ",
        ]
        for (field, value) in malformed {
            var item = question
            item[field] = value
            XCTAssertThrowsError(try load(item), field)
        }
    }

    func testPracticeReadsRespectTheOpenedFileAndByteLimit() throws {
        let root = try tempFolder()
        let file = root.appendingPathComponent("practice.json")
        let bytes = Data("abcd".utf8)
        try bytes.write(to: file)
        XCTAssertEqual(try PracticeFiles.read(file, maxBytes: 4), bytes)
        XCTAssertThrowsError(try PracticeFiles.read(file, maxBytes: 3))
        XCTAssertThrowsError(try PracticeFiles.read(root, maxBytes: 1024))
        let link = root.appendingPathComponent("practice-link")
        try FileManager.default.createSymbolicLink(at: link, withDestinationURL: file)
        XCTAssertThrowsError(try PracticeFiles.read(link, maxBytes: 4))
    }

    func testPracticeImportRejectsAnUnlockedPDFThatForbidsCopying() throws {
        let url = try tempFolder().appendingPathComponent("restricted.pdf")
        let bytes = try PracticeFiles.pdf(sample(), title: "Computing", solutions: false)
        let source = try XCTUnwrap(PDFDocument(data: bytes))
        XCTAssertTrue(source.write(to: url, withOptions: [
            .ownerPasswordOption: "fixture-owner",
            .accessPermissionsOption: 0,
        ]))
        let restricted = try XCTUnwrap(PDFDocument(url: url))
        XCTAssertFalse(restricted.isLocked)
        XCTAssertFalse(restricted.allowsCopying)
        XCTAssertThrowsError(try PracticeFiles.readPages(url))
    }

    func testPacksRoundTripWithoutExposingSolutions() throws {
        var form = try sample()
        let root = try tempFolder()
        form.items.append(try .gapFill(passage: "A private keyword is kiwi.", term: "kiwi"))
        let dir = try PracticeFiles.export([form, form.variant()], title: "Computing", to: root)
        let files = try FileManager.default.contentsOfDirectory(atPath: dir.appendingPathComponent("Student").path)
        XCTAssertEqual(files.count, 2)
        XCTAssertTrue(files.allSatisfy { $0.hasSuffix(".pdf") })
        let questions = dir.appendingPathComponent("Student/Questions \(form.formID).pdf")
        let key = dir.appendingPathComponent("Teacher/Solutions \(form.formID).pdf")
        let student = try PracticeFiles.readPages(questions).joined()
        XCTAssertFalse(student.contains("kiwi"))
        XCTAssertTrue(student.contains(form.formID))
        XCTAssertTrue(try PracticeFiles.readPages(key).joined().contains("kiwi"))
        let json = dir.appendingPathComponent("Teacher/Form \(form.formID).json")
        XCTAssertEqual(try PracticeFiles.openForm(json, board: "cs"), form)
        XCTAssertThrowsError(try PracticeFiles.openForm(json, board: "other"))
        XCTAssertThrowsError(try PracticeFiles.readPages(json))
        let link = root.appendingPathComponent("link")
        try FileManager.default.createSymbolicLink(at: link, withDestinationURL: questions)
        XCTAssertThrowsError(try PracticeFiles.readPages(link))
        form.items[0].prompt = String(repeating: "A\n", count: 90)
        XCTAssertThrowsError(try PracticeFiles.export([form], title: "Computing", to: root))
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: root.path).count, 2)
    }

    @MainActor
    func testSeriesAdvancesOnlyOnSuccessfulPublicationWithMatchingSettings() throws {
        let board = try XCTUnwrap(ExamCatalog.readyBoards.first { $0.backendSubject == "accounting_aqa" })
        for mode in ["success", "failure", "changed"] {
            let backend = ControlledRunBackend()
            let defaults = isolatedDefaults()
            defaults.set(true, forKey: AppStorageKey.hasSeenWelcome)
            defaults.set(false, forKey: AppStorageKey.notificationsEnabled)
            let app = isolatedApplication(defaults: defaults, backend: backend)
            app.outputFolder = try tempFolder()
            app.selectBoard(board)
            app.setDryRun(true)
            XCTAssertTrue(app.canGenerateSeries, app.generationBlocker ?? "Expected two complete papers")
            app.generateSeries()
            XCTAssertEqual(backend.requests.count, 1)
            for (index, paper) in board.fullPapers.enumerated() {
                let request = try XCTUnwrap(backend.requests.last)
                XCTAssertEqual(app.selectedPaperID, paper.id)
                if mode == "failure" { request.onFinish(.success(1)); break }
                if mode == "changed" { app.outputFolder = try tempFolder() }
                try request.emitPaperFixture(roles: ["question_paper", "mark_scheme", "assessment_package", "package_manifest"])
                request.onEvent(.done(message: "Done"))
                request.onFinish(.success(0))
                if mode == "changed" { break }
                XCTAssertFalse(app.showError, app.errorMessage)
                XCTAssertEqual(backend.requests.count, min(index + 2, board.fullPapers.count))
            }
            XCTAssertFalse(app.isRunning)
            XCTAssertEqual(backend.requests.count, mode == "success" ? board.fullPapers.count : 1)
        }
    }
}
