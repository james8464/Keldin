import Foundation
import PDFKit
import XCTest
@testable import Keldin

final class AdmissionsESATTests: XCTestCase {
    func testMathematicsOneHasTwentySevenVerifiedQuestions() throws {
        var unique = Set<String>()
        for variant in [nil, 999999] + (1...48).map(Optional.some) {
            let paper = try AdmissionsPaper(exam: .esat, variant: variant)
            XCTAssertEqual(paper.modules.map(\.section), [.mathematics1])
            XCTAssertEqual(paper.count, 27)
            XCTAssertEqual(paper.modules[0].section.minutes, 40)
            let items = paper.modules[0].items
            let inputs = items.enumerated().map { index, item in
                if index == 3 {
                    return item.stem.matches(of: /10([⁰¹²³⁴⁵⁶⁷⁸⁹]+)/).compactMap {
                        Int(String($0.1).precomposedStringWithCompatibilityMapping)
                    }
                }
                return item.stem.matches(of: /[0-9]+/).compactMap { Int($0.output) }
            }
            XCTAssertEqual(inputs[3].count, 2)
            guard inputs[3].count == 2 else { return }
            XCTAssertTrue(items[3].stem.contains("10ⁿ"))
            for (index, item) in items.enumerated() {
                let key = try XCTUnwrap(Array("ABCDEFGH").firstIndex(of: try XCTUnwrap(item.key.first)))
                XCTAssertTrue(item.choices.indices.contains(key))
                XCTAssertEqual(Int(item.choices[key]), solve(index, inputs[index]), item.stem)
                XCTAssertGreaterThan(item.explanation.count, 40)
                unique.insert(item.stem)
            }
        }
        XCTAssertGreaterThan(unique.count, 400)
    }

    // Reconstruct each answer from the printed quantities. These checks do
    // not share the generator's hidden input values or its answer index.
    private func solve(_ index: Int, _ n: [Int]) -> Int {
        switch index {
        case 0: return 2 * n[1] * n[2] / (n[1] + n[2])
        case 1: return 1_000_000 * n[1] / (n[0] * n[0] * n[0])
        case 2: return (1...1000).first { $0 % n[0] == 0 && $0 % n[1] == 0 } ?? 0
        case 3: return 2 * n[0] - n[1]
        case 4: return n[2] * 10000 / ((100 + n[0]) * (100 - n[1]))
        case 5: return n[0] * (n[1] - n[3]) / (n[3] - n[2])
        case 6: return n[0] * n[1] * n[1] / (n[2] * n[2])
        case 7:
            let x = (3 * n[5] - 2 * n[2]) / 5
            let y = (3 * n[2] - 2 * n[5]) / 5
            return x * x - y * y
        case 8: return n[0] * n[0] - 2 * n[1]
        case 9: return (1...150).first { ($0 + n[0]) * n[3] == ($0 - n[1]) * n[2] } ?? 0
        case 10: return n[1] + n[0] / n[2]
        case 11:
            return (-50...50).filter { x in x * x - n[0] * x + n[1] < n[2] }.count
        case 12:
            var result = n[1], difference = n[1] - n[0]
            for _ in 3...n[4] {
                difference += n[2] - 2 * n[1] + n[0]
                result += difference
            }
            return result
        case 13: return (n[2] - n[1] * (n[0] + 1)) / (n[0] * n[0])
        case 14: return (n[0] / 2) * (n[0] / 2) - 2 * n[1]
        case 15: return 2 * Int(Double(n[0] * n[0] - n[1] * n[1]).squareRoot())
        case 16: return n[0] * n[1] / 360
        case 17: return 360 / (180 - n[0]) - 3
        case 18: return (n[0] + n[1] + 2 * (n[2] + n[3])) / 3
        case 19: return n[2] * 27 / 8 - n[2]
        case 20: return (3 * n[0] + n[1]) * n[2] / 8
        case 21: return (n[2] / 3) * (n[2] / 4) / 2
        case 22: return ((n[0] + n[2]) * n[3] - n[0] * n[1]) / n[2]
        case 23:
            let largest = n[1] + n[2]
            return n[2] + n[0] - 1 + n[0] + largest - 1 + largest
        case 24: return n[2] - n[0] * (n[0] - 1) - n[1] * (n[1] - 1)
        case 25: return n[1] + n[2] + n[3] - n[0]
        default: return 3 * n[1] * n[1] - 3 * n[1] + 1
        }
    }
}

extension AdmissionsESATTests {
    func testESATModuleChoicesPreserveQuestionsKeysAndTiming() throws {
        for section in AdmissionsExam.esatOptions.dropFirst() {
            for variant in [nil, 999999] + (1...40).map(Optional.some) {
                let single = try AdmissionsPaper(exam: .esat, section: section, variant: variant)
                let pair = try AdmissionsPaper(esatSections: [.mathematics1, section], variant: variant)
                XCTAssertEqual(pair.modules.map(\.section), [.mathematics1, section])
                XCTAssertEqual(pair.count, 54)
                XCTAssertEqual(single.modules[0].items.map(\.stem), pair.modules[1].items.map(\.stem))
                XCTAssertEqual(single.modules[0].items.map(\.key), pair.modules[1].items.map(\.key))
                for (index, item) in single.modules[0].items.enumerated() {
                    let pos = try XCTUnwrap(Array("ABCDEFGH").firstIndex(of: try XCTUnwrap(item.key.first)))
                    XCTAssertEqual(item.choices, pair.modules[1].items[index].choices)
                    XCTAssertTrue((5...8).contains(item.choices.count))
                    let n = item.stem.matches(of: /[0-9]+/).compactMap { Int($0.output) }
                    if let expected = solution(section, index, n) {
                        XCTAssertEqual(Int(item.choices[pos]), expected, item.stem)
                    }
                }
            }
        }
        let invalid: [[AdmissionsSection]] = [
            [], [.chemistry, .biology], [.physics, .mathematics1], [.mathematics1, .mathematics1],
            [.mathematics1, .reading], [.mathematics1, .biology, .chemistry, .physics]
        ]
        for group in invalid { XCTAssertThrowsError(try AdmissionsPaper(esatSections: group, variant: nil)) }
    }

    func testScienceTopicsGuideHintsAndTargetedRevision() throws {
        for (section, topics) in [
            (AdmissionsSection.biology, [6, 8, 7, 3, 3]),
            (.chemistry, [7, 10, 2, 2, 2, 4]),
            (.physics, [7, 7, 6, 5, 2])
        ] {
            let paper = try AdmissionsPaper(exam: .esat, section: section)
            let session = AdmissionsSession(paper: paper, mode: .study)
            XCTAssertEqual(session.breakdown.map(\.total), topics)
            XCTAssertEqual(Set(session.all.map(\.skill.strategy)).count, topics.count)
        }
        let sections: [AdmissionsSection] = [.mathematics1, .physics, .mathematics2]
        let paper = try AdmissionsPaper(esatSections: sections, variant: 17)
        let next = try AdmissionsPaper(esatSections: sections, variant: 49)
        for (section, skill) in [(AdmissionsSection.physics, AdmissionsSkill.decay), (.mathematics2, .geometry)] {
            var session = AdmissionsSession(paper: paper, mode: .study)
            for module in paper.modules.indices {
                if module > 0 { session.beginNext() }
                for index in session.currentSet.indices {
                    session.go(to: index)
                    if session.current.section == section && session.current.skill == skill { continue }
                    session.answer(session.current.item.key)
                }
                session.submit()
            }
            let revision = try XCTUnwrap(session.revision(using: next))
            XCTAssertFalse(revision.all.isEmpty)
            XCTAssertTrue(revision.all.allSatisfy { $0.skill == skill && $0.section == section })
            XCTAssertEqual(revision.breakdown.count, 1)
        }
    }

    func testDistractorsIncludeCalculationErrorsAcrossForms() throws {
        for variant in 1...20 {
            let physics = try AdmissionsPaper(exam: .esat, section: .physics, variant: variant)
            let charge = physics.modules[0].items[0]
            let n = charge.stem.matches(of: /[0-9]+/).compactMap { Int($0.output) }
            XCTAssertTrue(charge.choices.contains(String(n[0] * n[1]))) // minutes used as seconds
            let echo = physics.modules[0].items[21]
            let ms = try XCTUnwrap(echo.stem.matches(of: /[0-9]+/).first.flatMap { Int($0.output) })
            XCTAssertTrue(echo.choices.contains(String(ms * 34))) // return journey counted twice
            let biology = try AdmissionsPaper(exam: .esat, section: .biology, variant: variant)
            let codons = biology.modules[0].items[11]
            let bases = try XCTUnwrap(codons.stem.matches(of: /[0-9]+/).first.flatMap { Int($0.output) })
            XCTAssertTrue(codons.choices.contains(String(bases / 3))) // stop counted as an amino acid
        }
    }

    func testThreeModulesHaveSeparateTimersAndAnswerSheets() throws {
        let sections: [AdmissionsSection] = [.mathematics1, .biology, .chemistry]
        let paper = try AdmissionsPaper(esatSections: sections, variant: 17)
        XCTAssertEqual(paper.count, 81)
        var now = Date(timeIntervalSinceReferenceDate: 100)
        var session = AdmissionsSession(paper: paper, mode: .timed, now: now)
        for (index, section) in sections.enumerated() {
            if index > 0 { session.beginNext(at: now) }
            XCTAssertEqual(session.current.section, section)
            XCTAssertEqual(session.secondsRemaining(at: now), 2400)
            now.addTimeInterval(2400)
            session.expire(at: now)
            XCTAssertEqual(session.phase, index == 2 ? .review : .betweenModules)
            XCTAssertNil(session.deadline)
        }
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: folder) }
        let urls = try AdmissionsPDF.render(paper, in: folder)
        let questions = try XCTUnwrap(PDFDocument(url: urls[0]))
        let scheme = try XCTUnwrap(PDFDocument(url: urls[1])?.string)
        for (index, section) in sections.enumerated() {
            let sheet = try XCTUnwrap(questions.page(at: index + 1)?.string)
            XCTAssertTrue(sheet.contains("Answer sheet") && sheet.contains(section.title))
            XCTAssertTrue(scheme.contains(section.title))
            let first = paper.modules[index].items[0]
            XCTAssertTrue(scheme.contains(first.displayAnswer(first.key)), first.stem)
        }
    }

    // Use the quantities in the printed stems, without access to the generator seed.
    private func solution(_ section: AdmissionsSection, _ i: Int, _ n: [Int]) -> Int? {
        switch (section, i) {
        case (.mathematics2, 0): return n[0] * n[0] / 4
        case (.mathematics2, 1): return n[0] * (n[0] * 2 + n[1]) + n[1]
        case (.mathematics2, 2): return n[0...1].map { Int(Double($0 / 3).squareRoot()) }.reduce(0, +)
        case (.mathematics2, 3): return ((-n[0] + 1)..<n[1]).count
        case (.mathematics2, 4): return 8 - 2 * n[0] + n[1]
        case (.mathematics2, 5): return n[0] * n[0] - 2 * n[1]
        case (.mathematics2, 6): return n[1] + (n[1] - n[0]) * 2 / 3
        case (.mathematics2, 7): return (n[0] / 5 - n[1]) / 2
        case (.mathematics2, 8): return n[0...2].reduce(0, +) * 9
        case (.mathematics2, 9): return 6 * n[1] * n[1]
        case (.mathematics2, 10): return (0..<3).reduce(n[0]) { a, _ in 2 * a + n[2] }
        case (.mathematics2, 11): return n[1] + (n[4] - n[0]) * n[3]
        case (.mathematics2, 12): return 25
        case (.mathematics2, 13): return 2 * (n[0] + n[1]) + 1
        case (.mathematics2, 14): return n[0] * n[1] / 4
        case (.mathematics2, 15): return n[0] * n[0] + n[1] * n[1] - n[0] * n[1]
        case (.mathematics2, 16): return n[2] * 2
        case (.mathematics2, 17): return 3 * n[4] - 2 * n[3]
        case (.mathematics2, 18): return 2 * n[0] + n[1]
        case (.mathematics2, 19): return 3 * n[1] * n[1] - n[0]
        case (.mathematics2, 20): return n[0] / 2
        case (.mathematics2, 21): return n[3] + 4 * n[0]
        case (.mathematics2, 22): return 2 * (n[0] + n[1]) + 3
        case (.mathematics2, 23): return 7 * n[0] / 3
        case (.mathematics2, 24): return Int(Double(2 * n[2] / n[0]).squareRoot())
        case (.mathematics2, 25): return n[0] + n[2]
        case (.mathematics2, 26): return 2
        case (.physics, 0): return 60 * n[0] * n[1]
        case (.physics, 1): return (n[0] + n[1]) * n[2]
        case (.physics, 2): return 2 * n[1] / n[0]
        case (.physics, 3): return n[0] * n[1] * n[2]
        case (.physics, 4): return n[0] * n[0]
        case (.physics, 7): return 2 * n[0] + 2 * (n[1] - n[0]) / 3
        case (.physics, 8): return (n[1] - n[2]) / n[0]
        case (.physics, 9): return n[0] * n[1] / (n[0] + n[2])
        case (.physics, 10): return n[0] * (16 - 4) / 2
        case (.physics, 11): return n[0] * n[1] * 10 / n[2]
        case (.physics, 12): return n[0] * n[1] / n[2]
        case (.physics, 13): return n[2] * n[0] / n[1]
        case (.physics, 14): return n[2] * 1000 / (n[0] * n[1])
        case (.physics, 15): return n[1] / n[0]
        case (.physics, 16): return (2 * n[0] + n[1]) / 3
        case (.physics, 17): return n[0] / (n[2] - n[1])
        case (.physics, 18): return 10 * n[0] / n[1]
        case (.physics, 20): return n[0] * n[1] / 100
        case (.physics, 21): return n[1] * n[0] / 20
        case (.physics, 22): return n[0] / (2 * n[1])
        case (.physics, 24): return 2 * n[0]
        case (.physics, 25): return ((n[0] - n[1]) >> n[2]) + n[1]
        case (.physics, 26): return 3 * n[0]
        case (.biology, 0): return n[1] * 1000 / n[0]
        case (.biology, 1): return n[0] / n[1]
        case (.biology, 4): return 100 * (n[0] - n[1]) / n[0]
        case (.biology, 6): return n[0]
        case (.biology, 7): return 3 << n[0]
        case (.biology, 9): return n[0] / 4
        case (.biology, 10): return (100 - 2 * n[0]) / 2
        case (.biology, 11): return n[0] / 3 - 1
        case (.biology, 15): return n[1] / n[0]
        case (.biology, 16): return 4 * n[0] * n[1] / 1000
        case (.biology, 17): return 5 * n[0] * (n[1] - n[2]) / 1000
        case (.biology, 21): return n[2] / 50
        case (.biology, 22): return 30 * n[2]
        case (.biology, 23): return n[0] * n[1] / 5
        case (.biology, 25): return n[0] + n[1]
        case (.chemistry, 0): return n[0] - 2 * n[1] + 2
        case (.chemistry, 1): return 20 + n[2]
        case (.chemistry, 4): return 2 * n[0] + 2
        case (.chemistry, 6): return 120 * n[1] / (18 * (n[0] - n[1]))
        case (.chemistry, 7): return n[0] * n[1] / n[2]
        case (.chemistry, 8): return 100 * (n[1] + n[2]) / n[0]
        case (.chemistry, 9): return n[0] / 2
        case (.chemistry, 10): return n[3] - 2 * n[4] / 3
        case (.chemistry, 14): return n[4] / 2
        case (.chemistry, 16): return 100
        case (.chemistry, 17): return n[2]
        case (.chemistry, 18): return (n[2] - n[0]) * 60 / (n[3] - n[1])
        case (.chemistry, 20): return n[0] + n[1]
        case (.chemistry, 21): return n[0] * n[1] * 4 / 1000
        case (.chemistry, 22): return n[0] / 3
        case (.chemistry, 23): return n[0] / 14
        case (.chemistry, 25): return n[0] * n[1] / n[2]
        case (.chemistry, 26): return n[0] * 4 / 5
        default: return nil // Conceptual multiple-choice item
        }
    }
}
