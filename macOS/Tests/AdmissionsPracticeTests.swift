import CoreGraphics
import Foundation
import XCTest
@testable import Keldin

final class AdmissionsPracticeTests: XCTestCase {
    func testBundledFormsMatchTheTimedSections() throws {
        let tmua = try AdmissionsPaper(exam: .tmua)
        let tsa = try AdmissionsPaper(exam: .tsa)
        let sat = try AdmissionsPaper(exam: .sat)
        XCTAssertEqual(tmua.modules.map(\.section), [.applications, .reasoning])
        XCTAssertEqual(tsa.modules.map(\.section), [.thinking])
        XCTAssertEqual(sat.modules.map(\.section), [.reading, .reading, .math, .math])
        XCTAssertEqual(sat.modules.map(\.number), [1, 2, 1, 2])
        XCTAssertEqual(sat.modules.map(\.section.minutes), [32, 32, 35, 35])
        XCTAssertEqual(sat.modules.map(\.items.count), [27, 27, 22, 22])
        XCTAssertEqual(tmua.modules.map(\.section.minutes), [75, 75])
        XCTAssertEqual(tsa.modules.map(\.section.minutes), [90])
        XCTAssertEqual([tmua.count, tsa.count, sat.count], [40, 50, 98])
        let questions = [tmua, tsa, sat].flatMap(\.modules).flatMap(\.items)
        XCTAssertEqual(Set(questions.map(\.stem)).count, 188)
        XCTAssertTrue(questions.allSatisfy { $0.explanation.count > 15 })
        XCTAssertEqual(questions.filter { $0.choices.isEmpty }.count, 10)
        XCTAssertTrue(tsa.modules[0].items.allSatisfy { $0.choices.count == 5 })
        let first = tmua.modules[0].items[0]
        XCTAssertEqual(first.key, "D")
        XCTAssertEqual(first.choices[3], "198")
        XCTAssertTrue(first.explanation.contains("198"))
    }

    func testRejectsWrongSectionBrokenKeyAndMissingContent() throws {
        XCTAssertThrowsError(try AdmissionsPaper(exam: .tmua, section: .math))
        XCTAssertThrowsError(try AdmissionsPaper(exam: .tsa, data: Data("{}".utf8)))
        let url = try XCTUnwrap(Bundle.main.url(forResource: "AdmissionsFormA", withExtension: "json"))
        var bank = try JSONDecoder().decode([String: [[AdmissionsItem]]].self, from: Data(contentsOf: url))
        let original = try XCTUnwrap(bank["reading"]?.first?.first)
        bank["reading"]?[0][0] = AdmissionsItem(stem: original.stem, choices: original.choices, key: "E", explanation: original.explanation)
        XCTAssertThrowsError(try AdmissionsPaper(exam: .sat, data: JSONEncoder().encode(bank)))
        bank["reading"]?[0][0] = original
        bank["math"]?[0].removeLast()
        XCTAssertThrowsError(try AdmissionsPaper(exam: .sat, data: JSONEncoder().encode(bank)))
    }

    func testEachSelectionWritesTwoReadablePDFsAndProtectsExistingFiles() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        for exam in AdmissionsExam.allCases {
            let full = try AdmissionsPaper(exam: exam)
            for section in [nil] + exam.sections.map(Optional.some) {
                let folder = root.appendingPathComponent(UUID().uuidString)
                let paper = try AdmissionsPaper(exam: exam, section: section)
                XCTAssertEqual(paper.modules.flatMap(\.items).map(\.stem),
                               full.modules.filter { section == nil || section == $0.section }.flatMap(\.items).map(\.stem))
                let files = try AdmissionsPDF.render(paper, in: folder)
                XCTAssertEqual(files.count, 2)
                for file in files {
                    let document = try XCTUnwrap(CGPDFDocument(file as CFURL))
                    XCTAssertGreaterThan(document.numberOfPages, paper.modules.count)
                    let cover = try XCTUnwrap(document.page(at: 1))
                    XCTAssertEqual(cover.getBoxRect(.mediaBox).width, exam == .sat ? 612 : 595.28, accuracy: 0.1)
                }
                let candidate = try Data(contentsOf: files[0])
                XCTAssertThrowsError(try AdmissionsPDF.render(paper, in: folder))
                XCTAssertEqual(try Data(contentsOf: files[0]), candidate)
            }
        }
    }

    @MainActor
    func testOfflinePracticeHasDistinctHistoryAndProvenance() {
        let record = GenerationJobRecord(
            configuration: GenerationConfiguration(boardID: "SAT", paperID: "Math", provider: "offline",
                model: "Form A", seed: nil, dryRun: false, educationSystem: "admissions",
                assessmentID: "math", documentLanguage: "en", authoringVersion: "original-v1"),
            provenance: GenerationProvenance(appVersion: "1", provider: "offline", model: "Form A"),
            state: .completed, artifacts: [],
            qualification: QualificationSnapshot(engineeringValidated: false, visuallyCalibrated: false, empiricallyCalibrated: false)
        )
        let locale = Locale(identifier: "en")
        XCTAssertTrue(HistoryFilter.admissions.includes(record, search: "sat math", locale: locale))
        XCTAssertFalse(HistoryFilter.admissions.includes(record, search: "TMUA", locale: locale))
        XCTAssertFalse(HistoryFilter.live.includes(record, search: "", locale: locale))
        XCTAssertFalse(HistoryFilter.previews.includes(record, search: "", locale: locale))
        XCTAssertTrue(record.provenanceSummary(locale: locale).contains("Raw marks"))
        XCTAssertEqual(record.historyPaperTitle(locale: Locale(identifier: "fr")), "Mathématiques")
    }
}
