// Decode backend records and represent the selections shown by the app.

// Hardware benchmark samples, metrics and verdicts.

import Foundation

struct BenchmarkSample: Identifiable, Equatable {
    let id = UUID()
    let elapsed: Double
    let cpuLoad: Double?
    let cpuThroughputMBs: Double?
    let memoryAvailableGB: Double?
    let memoryPressurePercent: Double?
    let swapUsedGB: Double?
    let diskWriteMBs: Double?
    let diskReadMBs: Double?
    let diskFreeGB: Double?
    let smallFileMS: Double?
    let networkLatencyMS: Double?
    let networkDownloadMBs: Double?
    let ollamaLatencyMS: Double?
    let thermalSpeedLimitPercent: Double?
    let pdfPagesPerSecond: Double?
}

struct BenchmarkChartSeries {
    struct Sample {
        let elapsed: Double
        let value: Double?
    }

    struct Point: Identifiable {
        let id: Int
        let segmentID: Int
        let elapsed: Double
        let value: Double
    }

    let samples: [Sample]
    let points: [Point]

    init(_ samples: [Sample]) {
        self.samples = samples
        var points: [Point] = []
        var segmentID = 0
        for (index, sample) in samples.enumerated() {
            guard let value = sample.value, value.isFinite else {
                segmentID = index + 1
                continue
            }
            points.append(Point(id: index, segmentID: segmentID, elapsed: sample.elapsed, value: value))
        }
        self.points = points
    }

    init(samples: [BenchmarkSample], reading: KeyPath<BenchmarkSample, Double?>) {
        self.init(samples.map { Sample(elapsed: $0.elapsed, value: $0[keyPath: reading]) })
    }
}

struct BenchmarkMetric: Identifiable, Equatable {
    let id = UUID()
    let name: String
    let value: Double?
    let unit: String?
    let detail: String?
    let score: Double?
    let usedFallback: Bool

    init(name: String, value: Double?, unit: String?, detail: String?, score: Double?, usedFallback: Bool = false) {
        self.name = name
        self.value = value
        self.unit = unit
        self.detail = detail
        self.score = score
        self.usedFallback = usedFallback
    }

    var displayValue: String {
        displayValue(locale: .current)
    }

    func displayValue(locale: Locale) -> String {
        if let value {
            let formatted = value.formatted(.number.precision(.fractionLength(0...2)).locale(locale))
            if let unit, !unit.isEmpty {
                return "\(formatted) \(NativeInterfaceCopy.benchmarkUnit(unit, locale: locale))"
            }
            return formatted
        }
        if usedFallback, unit != nil {
            return String(localized: InterfaceText.localizedResource("Not measured", locale: locale))
        }
        if let detail { return NativeInterfaceCopy.benchmarkText(detail, locale: locale) }
        return String(localized: InterfaceText.localizedResource("Unknown", locale: locale))
    }
}

struct BenchmarkVerdict: Equatable {
    let score: Double
    let verdict: String
    let detail: String

    var validatedScore: Double? {
        score.isFinite && (0 ... 1).contains(score) ? score : nil
    }

    static let invalidScoreMessage = "The benchmark returned an invalid score."
}
