// Show benchmark progress and the measurements reported by the backend.

import Charts
import SwiftUI

enum BenchmarkAccessibility {
    static func chartSummary(
        title: String,
        unit: String,
        series: BenchmarkChartSeries,
        locale: Locale = .current
    ) -> String {
        let values = series.points.map(\.value)
        let displayUnit = NativeInterfaceCopy.benchmarkUnit(unit, locale: locale)
        guard let latest = values.last,
              let minimum = values.min(),
              let maximum = values.max() else {
            let resource: LocalizedStringResource = series.samples.isEmpty ? "%@. No samples." : "%@. Not measured."
            return String(
                format: String(localized: InterfaceText.localizedResource(resource, locale: locale)),
                locale: locale,
                title
            )
        }
        let value: (Double) -> String = {
            $0.formatted(.number.precision(.fractionLength(0...1)).locale(locale))
        }
        return String(
            format: String(localized: InterfaceText.localizedResource("%@. %lld samples. Latest %@ %@. Range %@ to %@ %@.", locale: locale)),
            locale: locale,
            title,
            Int64(values.count),
            value(latest),
            displayUnit,
            value(minimum),
            value(maximum),
            displayUnit
        )
    }
}

struct BenchmarkWorkspace: View {
    @EnvironmentObject private var application: ApplicationCoordinator
    @Environment(BenchmarkCoordinator.self) private var benchmark

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                if benchmark.isRunning || benchmark.verdict != nil || benchmark.errorMessage != nil
                    || !benchmark.samples.isEmpty || !benchmark.metrics.isEmpty {
                    BenchmarkOverviewPanel()
                    if !benchmark.samples.isEmpty { BenchmarkLiveCharts() }
                    if !benchmark.metrics.isEmpty { BenchmarkMetricGrid() }
                } else {
                    BenchmarkIntroduction()
                }
            }
            .padding(.horizontal, 32)
            .padding(.vertical, 24)
            .frame(maxWidth: 1160)
            .frame(maxWidth: .infinity)
        }
        .background(.background)
        .navigationTitle("Benchmark")
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                if benchmark.isRunning {
                    Button(role: .cancel, action: application.cancelBenchmark) {
                        Label("Cancel", systemImage: "xmark.circle")
                    }
                } else {
                    Button(action: application.startBenchmark) {
                        Label(
                            "Run \(Int(AppDefaults.benchmarkDurationSeconds)) Second Test",
                            systemImage: "play.fill"
                        )
                    }
                    .nativePrimaryActionStyle()
                    .disabled(application.isRunning || application.isImportingPreviousData || application.isObservingCustomPage)
                }
            }
        }
    }
}

private struct BenchmarkIntroduction: View {
    @EnvironmentObject private var application: ApplicationCoordinator

    var body: some View {
        VStack(alignment: .leading, spacing: 22) {
            Image(systemName: "gauge.with.dots.needle.67percent")
                .font(.system(size: 42, weight: .medium))
                .foregroundStyle(Color("ForegroundAccent"))
                .accessibilityHidden(true)
            Text("Mac Benchmark")
                .font(.largeTitle.bold())
            Text("Measure this Mac’s performance before creating a paper. Results describe the hardware and cannot predict question quality.")
                .font(.title3)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            Divider()
            Label("Processor speed, memory and thermal limits", systemImage: "cpu")
            Label("Disk performance and PDF rendering", systemImage: "doc.richtext")
            if application.offlineMode {
                Label("Local Ollama availability. Internet checks are off.", systemImage: "network.slash")
            } else {
                Label("Network latency and Ollama availability", systemImage: "network")
                Text("This test contacts www.apple.com to measure connection speed. Turn on Offline Mode in Privacy settings to skip it.")
                    .font(.callout)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Divider()
            Button(action: application.startBenchmark) {
                Label("Run \(Int(AppDefaults.benchmarkDurationSeconds)) Second Test", systemImage: "play.fill")
            }
            .nativePrimaryActionStyle()
            .controlSize(.large)
            .disabled(application.isRunning || application.isImportingPreviousData || application.isObservingCustomPage)
        }
        .frame(maxWidth: 500, alignment: .leading)
        .padding(.vertical, 36)
    }
}

private struct BenchmarkOverviewPanel: View {
    @Environment(\.locale) private var locale
    @EnvironmentObject private var application: ApplicationCoordinator
    @Environment(BenchmarkCoordinator.self) private var benchmark

    var body: some View {
        GroupBox {
            if benchmark.isRunning {
                ProgressView(value: benchmark.progress ?? 0) {
                    Text("Running CPU, memory, storage, PDF, network, power and Ollama checks")
                } currentValueLabel: {
                    Text((benchmark.progress ?? 0).formatted(.percent.precision(.fractionLength(0))))
                }
                .accessibilityLabel("Benchmark progress")
                .accessibilityValue(
                    (benchmark.progress ?? 0).formatted(
                        .percent.precision(.fractionLength(0))
                    )
                )
                .accessibilityAddTraits(.updatesFrequently)
                .progressViewStyle(.linear)
            } else if let error = benchmark.errorMessage {
                VStack(alignment: .leading, spacing: 10) {
                    Label("The benchmark couldn't finish", systemImage: "exclamationmark.triangle")
                    Text("Try again, or copy diagnostics from Tools if the problem continues.")
                    Text(NativeInterfaceCopy.benchmarkText(error, locale: locale)).font(.caption).foregroundStyle(.secondary)
                    if benchmark.errorCode == "benchmark_output_unusable" {
                        Text(benchmark.outputFolder.path).font(.caption.monospaced()).textSelection(.enabled)
                    }
                    Button("Try Again", action: application.startBenchmark)
                        .disabled(application.isRunning || application.isImportingPreviousData || application.isObservingCustomPage)
                }
            } else if let verdict = benchmark.verdict {
                BenchmarkVerdictSummary(verdict: verdict)
            } else {
                Text("The benchmark stopped before a final score was available.")
                    .foregroundStyle(.secondary)
            }
        } label: {
            Label("Diagnostic", systemImage: "gauge.with.dots.needle.67percent")
        }
    }
}

private struct BenchmarkVerdictSummary: View {
    @Environment(\.locale) private var locale
    let verdict: BenchmarkVerdict

    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(alignment: .center, spacing: 16) {
                scoreGauge
                verdictText
                Spacer()
            }

            VStack(alignment: .leading, spacing: 12) {
                scoreGauge
                verdictText
            }
        }
    }

    private var scoreGauge: some View {
        Gauge(value: verdict.score, in: 0...1) {
            Text("Score")
        } currentValueLabel: {
            Text(verdict.score.formatted(.percent.precision(.fractionLength(0)).locale(locale)))
                .font(.headline.monospacedDigit())
        }
        .gaugeStyle(.accessoryCircularCapacity)
        .tint(verdict.score >= 0.72 ? .green : .orange)
        .frame(width: 82, height: 82)
        .accessibilityLabel("Benchmark score")
    }

    private var verdictText: some View {
        VStack(alignment: .leading, spacing: 4) {
            Label {
                Text(NativeInterfaceCopy.benchmarkText(verdict.verdict, locale: locale)).foregroundStyle(.primary)
            } icon: {
                Image(systemName: verdict.score >= 0.72 ? "checkmark.circle.fill" : "exclamationmark.triangle.fill")
                    .foregroundStyle(verdict.score >= 0.72 ? .green : .orange)
            }
                .font(.headline)
                .symbolRenderingMode(.hierarchical)
            Text(NativeInterfaceCopy.benchmarkText(verdict.detail, locale: locale))
                .foregroundStyle(.secondary)
        }
    }
}

private struct BenchmarkLiveCharts: View {
    @Environment(BenchmarkCoordinator.self) private var benchmark

    var body: some View {
        ViewThatFits(in: .horizontal) {
                Grid(alignment: .topLeading, horizontalSpacing: 18, verticalSpacing: 18) {
                    GridRow {
                        cpuChart
                        cpuThroughputChart
                    }
                    GridRow {
                        memoryChart
                        memoryPressureChart
                    }
                    GridRow {
                        diskWriteChart
                        networkLatencyChart
                    }
                    GridRow {
                        pdfRenderChart
                        thermalChart
                    }
                }

            VStack(spacing: 18) {
                cpuChart
                cpuThroughputChart
                memoryChart
                memoryPressureChart
                diskWriteChart
                networkLatencyChart
                pdfRenderChart
                thermalChart
            }
        }
    }

    private var cpuChart: some View {
        BenchmarkChart(title: "CPU Load", unit: "%", samples: benchmark.samples, value: \.cpuLoad)
    }

    private var cpuThroughputChart: some View {
        BenchmarkChart(title: "CPU Throughput", unit: "MB/s", samples: benchmark.samples, value: \.cpuThroughputMBs)
    }

    private var memoryChart: some View {
        BenchmarkChart(title: "Free Memory", unit: "GB", samples: benchmark.samples, value: \.memoryAvailableGB)
    }

    private var memoryPressureChart: some View {
        BenchmarkChart(title: "Memory Pressure", unit: "%", samples: benchmark.samples, value: \.memoryPressurePercent)
    }

    private var diskWriteChart: some View {
        BenchmarkChart(title: "Disk Write", unit: "MB/s", samples: benchmark.samples, value: \.diskWriteMBs)
    }

    private var networkLatencyChart: some View {
        BenchmarkChart(title: "Network Latency", unit: "ms", samples: benchmark.samples, value: \.networkLatencyMS)
    }

    private var pdfRenderChart: some View {
        BenchmarkChart(title: "PDF Render", unit: "pages/s", samples: benchmark.samples, value: \.pdfPagesPerSecond)
    }

    private var thermalChart: some View {
        BenchmarkChart(title: "Thermal Limit", unit: "%", samples: benchmark.samples, value: \.thermalSpeedLimitPercent)
    }
}

private struct BenchmarkChart: View {
    @Environment(\.locale) private var locale
    let title: LocalizedStringResource
    let unit: String
    let samples: [BenchmarkSample]
    let value: KeyPath<BenchmarkSample, Double?>

    var body: some View {
        let series = BenchmarkChartSeries(samples: samples, reading: value)
        GroupBox {
            VStack(alignment: .leading, spacing: 12) {
                if samples.isEmpty {
                    PanelEmptyState(title: "No Samples", message: "Start the benchmark to populate this chart.", systemImage: "chart.xyaxis.line")
                        .frame(height: 150)
                } else if let latest = series.points.last {
                    Text(latest.value.formatted(.number.precision(.fractionLength(0...1)).locale(locale)) + " \(NativeInterfaceCopy.benchmarkUnit(unit, locale: locale))")
                        .foregroundStyle(.secondary)
                        .monospacedDigit()
                        .frame(maxWidth: .infinity, alignment: .trailing)
                    chart(series)
                } else {
                    Text("Not measured")
                        .foregroundStyle(.secondary)
                        .frame(maxWidth: .infinity, minHeight: 150)
                }
            }
        } label: {
            Label { Text(InterfaceText.localizedResource(title, locale: locale)) } icon: { Image(systemName: "chart.xyaxis.line") }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(BenchmarkAccessibility.chartSummary(
            title: String(localized: InterfaceText.localizedResource(title, locale: locale)),
            unit: unit,
            series: series,
            locale: locale
        ))
        .accessibilityHint(
            series.points.isEmpty ? Text("") : Text("A time-series chart summarised by its latest, minimum and maximum values.")
        )
    }

    private func chart(_ series: BenchmarkChartSeries) -> some View {
        Chart(series.points) { point in
            let x = PlottableValue.value("Seconds", point.elapsed)
            let y = PlottableValue.value(unit, point.value)
            let segment = PlottableValue.value("Segment", point.segmentID)
            AreaMark(x: x, y: y, series: segment, stacking: .unstacked)
                .foregroundStyle(.tint.opacity(0.12))
            LineMark(x: x, y: y, series: segment)
                .foregroundStyle(.tint)
            // A one-point segment (including a genuine zero) has no line to draw.
            PointMark(x: x, y: y)
                .foregroundStyle(.tint)
                .symbolSize(14)
        }
        .tint(Color("ForegroundAccent"))
        .chartXScale(domain: 0...max(series.samples.map(\.elapsed).max() ?? 0, 0.001))
        .chartXAxisLabel("seconds")
        .chartYAxisLabel(NativeInterfaceCopy.benchmarkUnit(unit, locale: locale))
        .frame(height: 150)
    }
}

private struct BenchmarkMetricGrid: View {
    @Environment(\.locale) private var locale
    @Environment(BenchmarkCoordinator.self) private var benchmark

    var body: some View {
        GroupBox {
            if benchmark.metrics.isEmpty {
                PanelEmptyState(title: "No Results", message: "Metric results appear as the diagnostic runs.", systemImage: "speedometer")
                    .frame(maxWidth: .infinity, minHeight: 130)
            } else {
                VStack(alignment: .leading, spacing: 12) {
                    Table(benchmark.metrics) {
                        TableColumn("Metric") { metric in
                            Text(NativeInterfaceCopy.benchmarkText(metric.name, locale: locale))
                        }
                        TableColumn("Value") { metric in
                            Text(metric.displayValue(locale: locale))
                                .monospacedDigit()
                        }
                        TableColumn("Score") { metric in
                            if let score = metric.score {
                                Text(score.formatted(.percent.precision(.fractionLength(0)).locale(locale)))
                                    .monospacedDigit()
                            } else {
                                Text("Not available")
                                    .foregroundStyle(.secondary)
                            }
                        }
                        TableColumn("Detail") { metric in
                            Text(NativeInterfaceCopy.benchmarkText(metric.detail ?? "", locale: locale))
                                .foregroundStyle(.secondary)
                        }
                    }
                    .frame(minHeight: 230)

                    let estimated = benchmark.metrics.filter(\.usedFallback)
                    if !estimated.isEmpty {
                        VStack(alignment: .leading, spacing: 4) {
                            Label("Score components using fallback estimates", systemImage: "info.circle")
                            Text(estimated.map { NativeInterfaceCopy.benchmarkText($0.name, locale: locale) }
                                .formatted(.list(type: .and).locale(locale)))
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .accessibilityElement(children: .combine)
                    }
                }
            }
        } label: {
            Label("Results", systemImage: "list.bullet.rectangle")
        }
    }
}
