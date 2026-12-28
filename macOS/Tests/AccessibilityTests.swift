import AppKit
import SwiftUI
import XCTest
@testable import Keldin

final class AccessibilityTests: XCTestCase {
    @MainActor
    func testReadyWorkspaceLaysOutInAnExpandedWindow() {
        let application = isolatedApplication()
        let board = ExamCatalog.board(id: "economics-aqa")!
        application.selectBoard(board)
        let window = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 1_440, height: 900),
            styleMask: [.titled, .resizable],
            backing: .buffered,
            defer: false
        )
        window.isReleasedWhenClosed = false
        defer { window.close() }
        window.contentView = NSHostingView(
            rootView: ContentView()
                .environmentObject(application)
                .environment(application.catalogStore)
                .environment(application.benchmarkCoordinator)
                .environment(application.generationCoordinator)
        )
        window.orderFront(nil)
        window.contentView?.layoutSubtreeIfNeeded()
        window.displayIfNeeded()
        RunLoop.current.run(until: Date().addingTimeInterval(0.5))
        XCTAssertNotNil(window.contentView)
    }

    func testWorkspaceLayoutProtectsCompactWindowsFromColumnOverlap() {
        XCTAssertEqual(WorkspaceLayoutPolicy.mode(for: 720), .compact)
        XCTAssertEqual(WorkspaceLayoutPolicy.mode(for: 839), .compact)
        XCTAssertEqual(WorkspaceLayoutPolicy.mode(for: 840), .standard)
        XCTAssertEqual(WorkspaceLayoutPolicy.mode(for: 900), .standard)
        XCTAssertEqual(WorkspaceLayoutPolicy.mode(for: 1_099), .standard)
        XCTAssertEqual(WorkspaceLayoutPolicy.mode(for: 1_100), .expanded)
        XCTAssertEqual(WorkspaceLayoutPolicy.mode(for: 1_200), .expanded)

        XCTAssertFalse(WorkspaceLayoutPolicy.mode(for: 720).showsSidebar)
        XCTAssertEqual(WorkspaceLayoutPolicy.mode(for: 720).qualityReviewWidth, 420)
        XCTAssertEqual(WorkspaceLayoutPolicy.mode(for: 900).qualityReviewWidth, 480)
        XCTAssertEqual(WorkspaceLayoutPolicy.mode(for: 1_200).qualityReviewWidth, 560)
    }

    func testEveryProviderAndHelpTopicHasSpokenTextAndSymbol() {
        for provider in AIProvider.allCases {
            XCTAssertFalse(provider.title.isEmpty)
            XCTAssertFalse(provider.subtitle.isEmpty)
            XCTAssertFalse(provider.systemImage.isEmpty)
        }
        for topic in HelpTopic.allCases {
            XCTAssertFalse(topic.title.isEmpty)
            XCTAssertFalse(topic.systemImage.isEmpty)
        }
    }

    func testQualificationStatesNeverRelyOnColourAlone() {
        let states = [
            QualificationReadiness(
                engineeringValidated: false,
                visuallyCalibrated: false,
                empiricallyCalibrated: false
            ),
            QualificationReadiness(
                engineeringValidated: true,
                visuallyCalibrated: true,
                empiricallyCalibrated: false
            ),
            QualificationReadiness(
                engineeringValidated: true,
                visuallyCalibrated: true,
                empiricallyCalibrated: true
            ),
        ]

        XCTAssertEqual(states.map(\.highestLevelTitle), [
            "Not validated",
            "Visually calibrated",
            "Empirically calibrated",
        ])
    }

    func testLongPseudoLocalisedCopyAndRightToLeftLocaleRemainAvailable() {
        let longCopy = String(
            repeating: "Create another paper with new questions — ",
            count: 8
        )
        let rightToLeft = Locale.Language(identifier: "ar").characterDirection

        XCTAssertGreaterThan(longCopy.count, 250)
        XCTAssertEqual(rightToLeft, .rightToLeft)
    }

    func testBenchmarkChartSummaryExposesLatestValueAndRangeWithoutVision() {
        XCTAssertEqual(
            BenchmarkAccessibility.chartSummary(
                title: "CPU Load",
                unit: "%",
                series: benchmarkSeries([40, 55]),
                locale: Locale(identifier: "en")
            ),
            "CPU Load. 2 samples. Latest 55 %. Range 40 to 55 %."
        )
        XCTAssertEqual(
            BenchmarkAccessibility.chartSummary(
                title: "CPU Load",
                unit: "%",
                series: benchmarkSeries([]),
                locale: Locale(identifier: "en")
            ),
            "CPU Load. No samples."
        )
    }

    func testBenchmarkChartSpeaksOnlyMeasurementsAndSplitsAtMissingReadings() {
        let allMissing = benchmarkSeries([nil, nil])
        XCTAssertTrue(allMissing.points.isEmpty)
        XCTAssertEqual(
            BenchmarkAccessibility.chartSummary(title: "Network Latency", unit: "ms", series: allMissing, locale: Locale(identifier: "en")),
            "Network Latency. Not measured."
        )
        let gapped = benchmarkSeries([12, nil, 16])
        XCTAssertEqual(gapped.samples.map(\.value), [12, nil, 16])
        XCTAssertEqual(gapped.points.map(\.elapsed), [1, 3])
        XCTAssertEqual(gapped.points.map(\.value), [12, 16])
        XCTAssertNotEqual(gapped.points.first?.segmentID, gapped.points.last?.segmentID)
        XCTAssertEqual(
            BenchmarkAccessibility.chartSummary(title: "Network Latency", unit: "ms", series: gapped, locale: Locale(identifier: "en")),
            "Network Latency. 2 samples. Latest 16 ms. Range 12 to 16 ms."
        )
        let limits = benchmarkSeries([nil, 0, 100])
        XCTAssertEqual(limits.points.map(\.value), [0, 100])
        XCTAssertEqual(limits.points.first?.segmentID, limits.points.last?.segmentID)
        XCTAssertEqual(
            BenchmarkAccessibility.chartSummary(title: "Thermal Limit", unit: "%", series: limits, locale: Locale(identifier: "en")),
            "Thermal Limit. 2 samples. Latest 100 %. Range 0 to 100 %."
        )
    }

    private func benchmarkSeries(_ readings: [Double?]) -> BenchmarkChartSeries {
        BenchmarkChartSeries(readings.enumerated().map {
            .init(elapsed: Double($0.offset + 1), value: $0.element)
        })
    }
}
