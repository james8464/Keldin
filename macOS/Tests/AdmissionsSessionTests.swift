import CoreGraphics
import Foundation
import XCTest
@testable import Keldin

final class AdmissionsSessionTests: XCTestCase {
    func testReproducibleNumberedFormsAndStandaloneSections() throws {
        for exam in AdmissionsExam.allCases {
            let original = try AdmissionsPaper(exam: exam)
            XCTAssertEqual(original.form, "Form A")
            XCTAssertThrowsError(try AdmissionsPaper(exam: exam, variant: 0))
            XCTAssertThrowsError(try AdmissionsPaper(exam: exam, variant: -1))
            XCTAssertThrowsError(try AdmissionsPaper(exam: exam, variant: 1_000_000))
            for variant in [1, 2, 19, 5678, 999999] {
                let paper = try AdmissionsPaper(exam: exam, variant: variant)
                XCTAssertEqual(paper.form, "Form \(variant)")
                XCTAssertEqual(original.count, paper.count)
                for section in exam.sections {
                    let part = try AdmissionsPaper(exam: exam, section: section, variant: variant)
                    let selected = paper.modules.filter { $0.section == section }.flatMap(\.items)
                    XCTAssertEqual(selected.map(\.stem), part.modules.flatMap(\.items).map(\.stem))
                    XCTAssertEqual(selected.map(\.key), part.modules.flatMap(\.items).map(\.key))
                    XCTAssertEqual(selected.map(\.choices), part.modules.flatMap(\.items).map(\.choices))
                }
                let questions = paper.modules.flatMap(\.items)
                let old = Set(original.modules.flatMap(\.items).map(\.stem))
                XCTAssertGreaterThanOrEqual(questions.filter { !old.contains($0.stem) }.count, 4)
                XCTAssertTrue(questions.allSatisfy { $0.accepts($0.key) && !$0.accepts("") })
                XCTAssertEqual(questions.filter { $0.choices.isEmpty }.count, exam == .sat ? 10 : 0)
                for module in paper.modules {
                    XCTAssertTrue(module.items.allSatisfy { $0.valid(for: module.section) })
                }
            }
        }
        XCTAssertThrowsError(try AdmissionsPaper(exam: .esat, section: .applications))
    }

    func testGeneratedKeysFromPrintedQuantities() throws {
        for seed in 1...80 {
            let tmua = try AdmissionsPaper(exam: .tmua, variant: seed)
            let tsa = try AdmissionsPaper(exam: .tsa, variant: seed)
            let sat = try AdmissionsPaper(exam: .sat, variant: seed)
            func numbers(_ item: AdmissionsItem) -> [Int] {
                item.stem.matches(of: /[0-9]+/).compactMap { Int($0.output) }
            }
            func key(_ item: AdmissionsItem) throws -> Int {
                let letter = try XCTUnwrap(item.key.first)
                let index = try XCTUnwrap(Array("ABCDEFGH").firstIndex(of: letter))
                return try XCTUnwrap(Int(item.choices[index]))
            }
            let p = tmua.modules[0].items[0], polynomial = numbers(p)
            let secondPower = polynomial[0] * polynomial[0] - 2 * polynomial[1]
            XCTAssertEqual(try key(p), polynomial[0] * (secondPower - polynomial[1]))
            let induction = tmua.modules[1].items[10], inductionValues = numbers(induction)
            let base = inductionValues[1], step = inductionValues[0]
            XCTAssertTrue(induction.displayAnswer(induction.key).contains("\(base) through \(base + step - 1)"))
            let tickets = tsa.modules[0].items[1], costs = numbers(tickets)
            XCTAssertEqual(try key(tickets), (costs[1] - costs[0] * costs[3]) / (costs[2] - costs[3]))
            let cycles = numbers(tsa.modules[0].items[4])
            XCTAssertGreaterThan(cycles[1], cycles[0])
            let clock = tsa.modules[0].items[11], times = numbers(clock)
            XCTAssertEqual(try key(clock) * times[1], 60 * times[0])
            let cylinder = sat.modules[2].items[6], measures = numbers(cylinder)
            XCTAssertTrue(cylinder.accepts(String(measures[0] * measures[0] * measures[1])))
            let sector = sat.modules[3].items[6], angle = numbers(sector)
            XCTAssertTrue(sector.accepts(String(angle[0] * angle[0] * angle[1] / 360)))
        }
    }

    func testNumericAnswersRequireExactValues() {
        let item = AdmissionsItem(stem: "x", choices: [], key: "0.6", explanation: "3/5")
        for value in ["3/5", " 6 / 10 ", ".60", "00.600", "−3/-5", "0.6"] {
            XCTAssertTrue(item.accepts(value), value)
        }
        for value in ["", "0", "0.59999999999", "0.60000000001", "3/0", "3/", "3//5", "3/5x",
                      "0.6\n1", "1e2", "NaN", "inf", "0.6%", ".", "-", "0.60000000000000001"] {
            XCTAssertFalse(item.accepts(value), value)
        }
    }

    func testTimedExamLocksAtDeadlineAndProtectsIntermission() throws {
        let start = Date(timeIntervalSinceReferenceDate: 700)
        let paper = try AdmissionsPaper(exam: .sat, variant: 23)
        var attempt = AdmissionsSession(paper: paper, mode: .timed, now: start)
        attempt.hint()
        XCTAssertEqual(attempt.current.hints, 0)
        XCTAssertEqual(attempt.secondsRemaining(at: start), 1920)
        let end = start.addingTimeInterval(1920)
        attempt.answer("A", at: end.addingTimeInterval(-0.2))
        XCTAssertEqual(attempt.secondsRemaining(at: end.addingTimeInterval(-0.2)), 1)
        attempt.answer("B", at: end)
        XCTAssertEqual(attempt.current.response, "A")
        XCTAssertEqual(attempt.phase, .betweenModules)
        XCTAssertNil(attempt.deadline)
        attempt.go(to: 1)
        XCTAssertEqual(attempt.index, 0)
        attempt.beginNext(at: end)
        XCTAssertEqual(attempt.module, 1)
        let endReading = end.addingTimeInterval(1920)
        attempt.expire(at: endReading.addingTimeInterval(50))
        XCTAssertEqual(attempt.secondsRemaining(at: endReading.addingTimeInterval(50)), 550)
        XCTAssertEqual(attempt.phase, .betweenModules)
        let endBreak = endReading.addingTimeInterval(600)
        attempt.expire(at: endBreak)
        XCTAssertNil(attempt.deadline)
        attempt.beginNext(at: endBreak)
        XCTAssertEqual(attempt.secondsRemaining(at: endBreak), 2100)
        attempt.submit(at: endBreak.addingTimeInterval(90))
        XCTAssertNil(attempt.deadline)
        attempt.beginNext(at: endBreak.addingTimeInterval(100))
        attempt.expire(at: endBreak.addingTimeInterval(2400))
        XCTAssertEqual(attempt.phase, .review)
        XCTAssertNil(attempt.deadline)
        attempt.answer("A", at: endBreak)
        XCTAssertTrue(attempt.current.response.isEmpty)
    }

    func testStudyScoresHintsFlagsRetryAndTopicRevision() throws {
        let paper = try AdmissionsPaper(exam: .tmua, section: .applications)
        var attempt = AdmissionsSession(paper: paper, mode: .study)
        XCTAssertNil(attempt.retryMissed())
        XCTAssertNil(attempt.deadline)
        attempt.flag()
        attempt.hint()
        attempt.hint()
        attempt.hint()
        XCTAssertEqual(attempt.current.hints, 2)
        XCTAssertFalse(attempt.current.secondHint.isEmpty)
        let skipped = attempt.current
        for index in 1..<attempt.currentSet.count {
            attempt.go(to: index)
            attempt.answer(attempt.current.item.key)
        }
        attempt.go(to: 0)
        XCTAssertTrue(attempt.current.flagged)
        attempt.submit()
        XCTAssertEqual(attempt.phase, .review)
        XCTAssertEqual(attempt.breakdown.reduce(0) { $0 + $1.correct }, 19)
        var retry = try XCTUnwrap(attempt.retryMissed())
        XCTAssertEqual(retry.all.count, 1)
        XCTAssertEqual(retry.current.id, skipped.id)
        XCTAssertFalse(retry.current.flagged)
        XCTAssertEqual(retry.current.hints, 0)
        XCTAssertTrue(retry.current.response.isEmpty)
        retry.answer(retry.current.item.key)
        retry.submit()
        XCTAssertNil(retry.retryMissed())
        let fresh = try AdmissionsPaper(exam: .tmua, section: .applications, variant: 12)
        let revision = try XCTUnwrap(attempt.revision(using: fresh))
        XCTAssertEqual(revision.mode, .study)
        XCTAssertTrue(revision.all.allSatisfy { $0.skill == skipped.skill })
        XCTAssertTrue(Set(revision.all.map(\.item.stem)).isDisjoint(with: attempt.all.map(\.item.stem)))
        XCTAssertNil(attempt.revision(using: try AdmissionsPaper(exam: .sat)))
    }

    func testQuickPracticeAndNumberedPDFs() throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: folder) }
        for exam in AdmissionsExam.allCases {
            let paper = try AdmissionsPaper(exam: exam, variant: 9123)
            let quick = AdmissionsSession(paper: paper, mode: .short)
            XCTAssertNil(quick.deadline)
            XCTAssertTrue(quick.finalModule)
            XCTAssertEqual(quick.all.count, 10)
            XCTAssertEqual(Set(quick.all.map(\.id)).count, 10)
            let files = try AdmissionsPDF.render(paper, in: folder)
            XCTAssertEqual(files.count, 2)
            for url in files {
                XCTAssertTrue(url.lastPathComponent.contains("form-9123"))
                let document = try XCTUnwrap(CGPDFDocument(url as CFURL))
                XCTAssertGreaterThan(document.numberOfPages, paper.modules.count)
            }
            try FileManager.default.removeItem(at: files[0])
            let scheme = try Data(contentsOf: files[1])
            XCTAssertThrowsError(try AdmissionsPDF.render(paper, in: folder))
            XCTAssertFalse(FileManager.default.fileExists(atPath: files[0].path))
            XCTAssertEqual(try Data(contentsOf: files[1]), scheme)
        }
    }
}

extension AdmissionsSessionTests {
    private func answerFirst(_ count: Int, in session: inout AdmissionsSession, at now: Date) {
        for index in 0..<count {
            session.go(to: index)
            session.answer(session.current.item.key, at: now)
        }
    }

    func testSATRoutesSectionsIndependentlyAndRetriesActualItems() throws {
        let start = Date(timeIntervalSinceReferenceDate: 700)
        let paper = try AdmissionsPaper(exam: .sat, variant: 17)
        for (reading, math) in [(17, 15), (18, 14)] {
            var session = AdmissionsSession(paper: paper, mode: .timed, now: start)
            XCTAssertTrue(session.routes.isEmpty)
            answerFirst(reading, in: &session, at: start)
            session.go(to: reading)
            let end = try XCTUnwrap(session.deadline)
            session.answer(session.current.item.key, at: end)
            XCTAssertEqual(session.phase, .betweenModules)
            XCTAssertTrue(session.current.response.isEmpty)
            XCTAssertEqual(session.routes[.reading], reading == 18 ? .advanced : .foundation)
            XCTAssertNil(session.routes[.math])
            XCTAssertEqual(session.sets[3].map(\.item.stem), paper.modules[3].items.map(\.stem))
            session.beginNext(at: end)
            XCTAssertEqual(session.secondsRemaining(at: end), 32 * 60)
            let readingItem = session.current
            session.submit(at: end)
            XCTAssertEqual(session.secondsRemaining(at: end), 600)
            session.beginNext(at: end)
            answerFirst(math, in: &session, at: end)
            session.submit(at: end)
            XCTAssertEqual(session.routes[.math], math == 15 ? .advanced : .foundation)
            XCTAssertEqual(session.routes[.reading], reading == 18 ? .advanced : .foundation)
            session.beginNext(at: end)
            XCTAssertEqual(session.secondsRemaining(at: end), 35 * 60)
            let mathItem = session.current
            session.submit(at: end)
            XCTAssertEqual(session.phase, .review)
            XCTAssertEqual(session.all.filter(\.correct).count, reading + math)
            let retry = try XCTUnwrap(session.retryMissed())
            XCTAssertFalse(retry.adaptive)
            XCTAssertTrue(retry.routes.isEmpty)
            XCTAssertEqual(retry.all.count, 98 - reading - math)
            for original in [readingItem, mathItem] {
                let question = try XCTUnwrap(retry.all.first { $0.id == original.id })
                XCTAssertEqual(question.item.stem, original.item.stem)
                XCTAssertEqual(question.item.choices, original.item.choices)
                XCTAssertEqual(question.item.key, original.item.key)
                XCTAssertTrue(question.response.isEmpty)
            }
        }
    }

    func testOnlyTimedSATUsesAdaptiveQuestionsAndFixedModeMatchesPrint() throws {
        for exam in AdmissionsExam.allCases {
            let paper = try AdmissionsPaper(exam: exam)
            for mode in AdmissionsSession.Mode.allCases {
                let session = AdmissionsSession(paper: paper, mode: mode)
                XCTAssertEqual(session.adaptive, mode == .timed && exam == .sat)
            }
            for mode in [AdmissionsSession.Mode.timed, .study] {
                var fixed = AdmissionsSession(paper: paper, mode: mode, adaptive: mode == .study)
                for _ in paper.modules {
                    fixed.submit()
                    fixed.beginNext()
                }
                XCTAssertEqual(fixed.phase, .review)
                XCTAssertTrue(fixed.routes.isEmpty)
                XCTAssertEqual(fixed.all.map(\.item.stem), paper.modules.flatMap(\.items).map(\.stem))
                XCTAssertEqual(fixed.all.map(\.item.key), paper.modules.flatMap(\.items).map(\.key))
            }
        }
    }

    func testAdaptiveSATRetainsBlueprintAndStandaloneReproducibility() throws {
        let now = Date()
        for seed in [nil, 1, 200, 999999] {
            let paper = try AdmissionsPaper(exam: .sat, variant: seed)
            for advanced in [true, false] {
                var full = AdmissionsSession(paper: paper, mode: .timed, now: now)
                for section in AdmissionsExam.sat.sections {
                    let one = try AdmissionsPaper(exam: .sat, section: section, variant: seed)
                    var part = AdmissionsSession(paper: one, mode: .timed, now: now)
                    let original = part.sets[1]
                    let hits = advanced ? section.count : 0
                    answerFirst(hits, in: &part, at: now)
                    answerFirst(hits, in: &full, at: now)
                    part.submit(at: now)
                    full.submit(at: now)
                    part.beginNext(at: now)
                    full.beginNext(at: now)
                    let routed = part.currentSet
                    XCTAssertEqual(routed.map(\.item.stem), full.currentSet.map(\.item.stem))
                    XCTAssertEqual(routed.map(\.item.choices), full.currentSet.map(\.item.choices))
                    XCTAssertEqual(routed.map(\.item.key), full.currentSet.map(\.item.key))
                    XCTAssertEqual(routed.map(\.skill), original.map(\.skill))
                    XCTAssertEqual(routed.map(\.item.choices.count), original.map(\.item.choices.count))
                    let changed = zip(routed, original).filter { $0.item.stem != $1.item.stem }
                    XCTAssertGreaterThan(changed.count, section.count / 2)
                    XCTAssertEqual(Set(changed.map { $0.0.skill }), Set(original.map(\.skill)))
                    XCTAssertTrue(routed.allSatisfy { $0.item.valid(for: section) && !$0.item.explanation.isEmpty })
                    full.submit(at: now)
                    full.beginNext(at: now)
                }
                XCTAssertEqual(Set(full.all.map(\.item.stem)).count, 98)
                XCTAssertEqual(full.all.filter { $0.item.choices.isEmpty }.count, 10)
            }
        }
    }

    func testAdaptiveSATMathKeysFromPrintedQuantities() throws {
        let paper = try AdmissionsPaper(exam: .sat, section: .math)
        for seed in 0...80 {
            for advanced in [true, false] {
                var generator = AdmissionsVariants(form: seed, section: .math, module: 3)
                let items = generator.secondModule(paper.modules[1], advanced: advanced).items
                XCTAssertTrue(items.allSatisfy { $0.valid(for: .math) })
                func quantities(_ index: Int) -> [Int] {
                    items[index].stem.matches(of: /[0-9]+/).compactMap { Int($0.output) }
                }
                func answer(_ index: Int) throws -> Int {
                    let item = items[index]
                    if item.choices.isEmpty { return try XCTUnwrap(Int(item.key)) }
                    let letter = try XCTUnwrap(item.key.first)
                    let offset = try XCTUnwrap(Array("ABCD").firstIndex(of: letter))
                    return try XCTUnwrap(Int(item.choices[offset]))
                }
                let costs = quantities(0), line = quantities(1), survey = quantities(2), rolls = quantities(4)
                let area = quantities(6), roots = quantities(8), similar = quantities(9), powers = quantities(11)
                let maximum = quantities(12), speed = quantities(17), graph = quantities(19), triangle = quantities(20)
                if advanced {
                    let hours = try answer(0)
                    XCTAssertEqual(costs[0] + costs[1] * (hours - 1), costs[2] + hours * costs[3])
                    XCTAssertEqual(try answer(1) * line[3], line[0] * line[2])
                    XCTAssertEqual(try answer(2) * (survey[0] - survey[1]), 100 * (survey[2] - survey[3]))
                    XCTAssertEqual(try answer(4) * 3 * rolls[1], rolls[0] * 5 * rolls[2])
                    XCTAssertEqual(try answer(6) * area[0] * area[0], 360 * area[1])
                    let k = try answer(8), length = try answer(9)
                    XCTAssertGreaterThan(k, 0)
                    XCTAssertEqual(k * k + 4 * roots[0], roots[2] * roots[2])
                    XCTAssertEqual(length * length * similar[0], similar[2] * similar[2] * similar[1])
                    let x = try answer(11)
                    XCTAssertEqual(2 * (x + powers[1]), 3 * (x - powers[3]))
                    XCTAssertEqual(8 * (maximum[2] - (try answer(12))), maximum[1] * maximum[1])
                    XCTAssertEqual(try answer(17) * (speed[1] + speed[2]), 120 * speed[0])
                    let slope = graph[0] + graph[2]
                    XCTAssertEqual(4 * (graph[1] - (try answer(19))), slope * slope)
                    let sum = triangle[0] - triangle[1]
                    XCTAssertEqual(try answer(20) * 4, sum * sum - triangle[1] * triangle[1])
                } else {
                    XCTAssertEqual(try answer(0), costs[0] + costs[1] * costs[2])
                    XCTAssertEqual(try answer(1), line[0])
                    XCTAssertEqual(try answer(2) * survey[0], 100 * survey[1])
                    XCTAssertEqual(try answer(4), rolls[0] * rolls[1])
                    XCTAssertEqual(try answer(6) * 2, area[0] * area[0])
                    XCTAssertEqual(try answer(8), roots[0])
                    XCTAssertEqual(try answer(9), similar[0] * similar[1])
                    XCTAssertEqual(try answer(11) * 2, powers[2])
                    XCTAssertEqual(try answer(12), maximum[2])
                    XCTAssertEqual(try answer(17) * 60, speed[0] * speed[1])
                    XCTAssertEqual(try answer(19), graph[0])
                    XCTAssertEqual(try answer(20) * 2, triangle[0] * triangle[1])
                }
            }
        }
    }
}
