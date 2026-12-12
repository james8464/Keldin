// Present the selected UK paper, model settings and generation progress.

import SwiftUI
import TipKit

struct GeneratorWorkspace: View {
    @Environment(\.locale) private var locale
    @EnvironmentObject private var application: ApplicationCoordinator
    @State private var showsQualityReview = false
    let board: ExamBoardOption
    let layoutMode: WorkspaceLayoutMode

    var body: some View {
        Group {
            if board.isReady {
                workspace
            } else {
                ContentUnavailableView {
                    Label("Coming soon", systemImage: "clock")
                } description: {
                    Text("\(board.subjectTitle) for \(board.title) is not available yet.")
                }
            }
        }
        .navigationTitle("\(board.subjectTitle) · \(board.shortTitle)")
        .focusedSceneValue(\.keldinCreationContext, KeldinCreationContext.board.presentingModal(showsQualityReview))
        .toolbar {
            ToolbarItemGroup(placement: .primaryAction) {
                if board.isReady {
                    Button {
                        showsQualityReview = true
                    } label: {
                        Label("Quality review", systemImage: "checklist")
                    }
                    .help("Review the quality evidence and its limits")

                    if application.isRunning {
                        Button(role: .cancel, action: application.cancelGeneration) {
                            Label("Cancel", systemImage: "xmark.circle")
                        }
                        .help("Cancel paper creation")
                    } else {
                        Button(action: application.generate) {
                            Label { Text(InterfaceText.localizedResource(createButtonTitle, locale: locale)) } icon: { Image(systemName: "doc.badge.plus") }
                        }
                        .nativePrimaryActionStyle()
                        .disabled(!application.canGenerate)
                        .help(generateHelp)
                        .accessibilityHint(generateHelp)
                    }
                }
            }
        }
        .sheet(isPresented: $showsQualityReview) {
            NavigationStack {
                QualityReviewView()
                    .frame(minWidth: layoutMode.qualityReviewWidth, minHeight: 480)
                    .navigationTitle("Quality review")
                    .toolbar {
                        ToolbarItem(placement: .cancellationAction) {
                            Button("Close") {
                                showsQualityReview = false
                            }
                            .keyboardShortcut(.cancelAction)
                        }
                    }
            }
            .environment(\.locale, locale)
        }
    }

    private var workspace: some View {
        VStack(spacing: 0) {
            PaperConfiguration(board: board)
                .frame(maxHeight: .infinity)

            Divider()

            RecentDocuments()
                .frame(maxWidth: .infinity)
        }
    }

    private var generateHelp: String {
        String(localized: InterfaceText.localizedResource(application.generationBlockerResource
            ?? "Create a new assessment, mark scheme, and validation package.", locale: locale))
    }

    private var createButtonTitle: LocalizedStringResource {
        NativeInterfaceCopy.creationTitle(for: application.selectedPaper.assessmentKind)
    }

}

private struct PaperConfiguration: View {
    @EnvironmentObject private var application: ApplicationCoordinator
    let board: ExamBoardOption

    var body: some View {
        Form {
            if board.usesAI,
               application.aiProvider == .ollama,
               !application.selectedModelIsRecommended {
                TipView(KeldinCreationTips.modelRecommendation)
            } else if application.generatedFiles.isEmpty {
                TipView(KeldinCreationTips.preview)
            }

            Section("Assessment") {
                if !board.fullPapers.isEmpty, !board.questionBanks.isEmpty {
                    Picker(
                        "Type",
                        selection: Binding(
                            get: { application.selectedPaper.assessmentKind },
                            set: { application.selectAssessmentKind($0) }
                        )
                    ) {
                        ForEach([AssessmentKind.fullPaper, .questionBank], id: \.self) { kind in
                            Text(kind.title).tag(kind)
                        }
                    }
                    .pickerStyle(.segmented)
                    .tint(Color("ControlAccent"))
                }

                Picker(
                    application.selectedPaper.assessmentKind == .questionBank
                        ? "Topic"
                        : "Paper",
                    selection: Binding(
                        get: { application.selectedPaperID },
                        set: { application.selectPaperID($0) }
                    )
                ) {
                    ForEach(visibleAssessments) { paper in
                        Text(paper.title).tag(paper.id)
                    }
                }
                .pickerStyle(.segmented)
                .tint(Color("ControlAccent"))

                LabeledContent("Assessment") {
                    Text(application.selectedPaperDetail)
                        .foregroundStyle(.secondary)
                        .multilineTextAlignment(.trailing)
                }
                // The native label can retain its first accessibility value.
                // Refresh this informational row without rebuilding either picker.
                .id(application.selectedPaperDetail)
            }

            GenerationSettingsSection(board: board)

            if !application.isRunning,
               application.lastQualityReport != nil || !application.currentGenerationFiles.isEmpty {
                PaperQualitySummarySection(report: application.lastQualityReport, frenchReport: application.lastFrenchDraftQualityReport)
            }

            if !application.isRunning {
                GenerationBlockerSection(blocker: application.generationBlockerResource)
            }
        }
        .formStyle(.grouped)
        .disabled(application.isRunning)
        .focusSection()
    }

    private var visibleAssessments: [PaperOption] {
        application.selectedPaper.assessmentKind == .questionBank
            ? board.questionBanks
            : board.fullPapers
    }

}

private struct RecentDocuments: View {
    @EnvironmentObject private var application: ApplicationCoordinator
    @State private var isExpanded = false

    var body: some View {
        let files = application.recentPDFDocuments
        DisclosureGroup(isExpanded: $isExpanded) {
            GeneratedFilesTable(files: files)
                .frame(height: 160)
        } label: {
            HStack {
                Text("Recent Documents")
                    .font(.headline)
                if !files.isEmpty {
                    Text(files.count, format: .number)
                        .foregroundStyle(.secondary)
                        .accessibilityLabel("\(files.count) documents")
                }
                Spacer()
                Button("Open Output Folder", action: application.openOutputFolder)
            }
        }
        .padding(.horizontal, 20)
        .padding(.vertical, 12)
        .focusSection()
    }
}

private struct QualityReviewView: View {
    @Environment(\.locale) private var locale
    @EnvironmentObject private var application: ApplicationCoordinator

    var body: some View {
        Form {
            PaperQualitySummarySection(report: application.lastQualityReport, frenchReport: application.lastFrenchDraftQualityReport)
            Section("Saved artifact checks") {
                if let report = application.lastQualityReport {
                    ForEach(ArtifactCheck.displayed(forPreview: report.savedMode == .preview), id: \.self) { check in
                        LabeledContent {
                            Text(InterfaceText.localizedResource(check.status(in: report.artifactChecks), locale: locale))
                        } label: {
                            Text(InterfaceText.localizedResource(check.title, locale: locale))
                        }
                    }
                } else {
                    Text("No quality record is available for this result.")
                        .foregroundStyle(.secondary)
                }
            }

            Section("Catalogue qualification") {
                ForEach(CatalogueQualificationLevel.allCases, id: \.self) { level in
                    LabeledContent {
                        Text(InterfaceText.localizedResource(CatalogueQualificationLevel.status(catalogueValue(for: level)), locale: locale))
                    } label: {
                        Text(InterfaceText.localizedResource(level.title, locale: locale))
                    }
                }
            }

            if let report = application.lastQualityReport {
                LatestPackageQualitySection(report: report)
            }

            if application.isRunning || !application.progressEntries.isEmpty {
                Section("Activity") {
                    ForEach(application.progressEntries.suffix(6)) { entry in
                        Text(entry.message)
                            .lineLimit(3)
                    }
                }
            }

            Section {
                Text("Unofficial practice material. Review the questions and reference permissions before sharing.")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
        }
        .formStyle(.grouped)
        .navigationTitle("Quality")
    }

    private func catalogueValue(for level: CatalogueQualificationLevel) -> Bool? {
        if let report = application.lastQualityReport {
            return report.routeQualification[level.rawValue]
        }
        let readiness = application.selectedPaper.readiness
        switch level {
        case .engineering: return readiness.engineeringValidated
        case .visual: return readiness.visuallyCalibrated
        case .empirical: return readiness.empiricallyCalibrated
        }
    }
}

private struct LatestPackageQualitySection: View {
    @Environment(\.locale) private var locale
    let report: GenerationQualityReport

    var body: some View {
        Section("Latest package") {
            LabeledContent("Items", value: "\(report.itemCount)")
            LabeledContent("Saved mode", value: text(report.savedMode.titleResource))
            if let subject = report.identity.subject,
               let paper = report.identity.paper {
                LabeledContent("Saved target", value: "\(subject) · \(paper)")
            }
            if let seed = report.identity.seed {
                LabeledContent("Saved seed", value: "\(seed)")
            }
            if let jobID = report.identity.jobID {
                LabeledContent("Saved job", value: jobID)
            }
            if let formID = report.identity.formID {
                LabeledContent("Saved form", value: formID)
            }
            if let generatorID = report.identity.generatorID {
                let value = [generatorID, report.identity.generatorVersion]
                    .compactMap { $0 }
                    .joined(separator: " · ")
                LabeledContent("Saved generator", value: value)
            }
            LabeledContent(
                "Fingerprints",
                value: text(report.fingerprintsVerified ? "Verified" : "Failed")
            )
            LabeledContent("History checks", value: "\(report.historicComparisons)")
            if let nearest = report.nearestSimilarity {
                LabeledContent(
                    "Nearest match",
                    value: nearest.formatted(.percent.precision(.fractionLength(1)))
                )
            }
            LabeledContent("Validated PDFs", value: "\(report.pdfCount)")
            if let count = report.candidatePathCount {
                LabeledContent("Legal candidate paths", value: "\(count)")
            }
            if let marks = report.candidateMarkRange, marks.count == 2 {
                LabeledContent("Candidate marks") {
                    Text("\(marks[0]) to \(marks[1])")
                }
            }
            if let marks = report.printedMarks {
                LabeledContent("Printed marks (all alternatives)", value: "\(marks)")
            }
            if report.referenceDemandItems > 0 {
                LabeledContent(
                    "Demand evidence",
                    value: "\(report.referenceDemandItems) items · \(report.referenceDemandDocuments) reference papers"
                )
            }
            if let distance = report.referenceDemandMaxDistance {
                LabeledContent(
                    "Maximum demand drift",
                    value: distance.formatted(.number.precision(.fractionLength(2)))
                )
            }
            if report.difficultyReviewedItems > 0 {
                LabeledContent(
                    "Independent item reviews",
                    value: "\(report.difficultyReviewedItems) of \(report.referenceDemandItems)"
                )
                LabeledContent(
                    "Reasoning range",
                    value: fitCount(
                        report.difficultyReasoningFitItems,
                        reviewed: report.difficultyReviewedItems
                    )
                )
                LabeledContent(
                    "Context use",
                    value: fitCount(
                        report.difficultyContextFitItems,
                        reviewed: report.difficultyReviewedItems
                    )
                )
                LabeledContent(
                    "Shortcut resistance",
                    value: fitCount(
                        report.difficultyShortcutFitItems,
                        reviewed: report.difficultyReviewedItems
                    )
                )
            }
            if let coverage = report.referenceDemandExtractionCoverage {
                LabeledContent(
                    "Reference extraction",
                    value: coverage.formatted(.percent.precision(.fractionLength(0)))
                )
            }
        }
    }

    private func fitCount(_ count: Int?, reviewed: Int) -> String {
        count.map { text("\($0) of \(reviewed)") } ?? text("Unknown")
    }

    private func text(_ resource: LocalizedStringResource) -> String {
        String(localized: InterfaceText.localizedResource(resource, locale: locale))
    }
}

private struct GenerationSettingsSection: View {
    @Environment(\.locale) private var locale
    @EnvironmentObject private var application: ApplicationCoordinator
    let board: ExamBoardOption

    var body: some View {
        Section("Generation") {
            Picker(
                "AI provider",
                selection: Binding(
                    get: { application.aiProvider },
                    set: { application.selectAIProvider($0) }
                )
            ) {
                ForEach(board.supportedProviders) { provider in
                    Label(provider.title, systemImage: provider.systemImage)
                        .tag(provider)
                }
            }
            .pickerStyle(.menu)

            LabeledContent("Model") {
                HStack(spacing: 8) {
                    Text(application.activeModelName)
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                        .truncationMode(.middle)
                        .help(application.activeModelName)
                    if application.aiProvider == .ollama
                        && application.selectedModelIsRecommended {
                        Text("From model guide")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                }
            }
            // LabeledContent does not expose every Text child in this row on macOS.
            .accessibilityElement(children: .ignore)
            .accessibilityLabel("Model")
            .accessibilityValue(Text(verbatim: modelAccessibilityValue))

            if board.usesAI && !application.dryRun {
                ModelQualityAdviceView(
                    provider: application.aiProvider,
                    model: application.activeModelName
                )
            }

            LabeledContent("Save to") {
                HStack(spacing: 8) {
                    Text(application.outputFolderDisplayPath)
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                        .truncationMode(.middle)
                        .help(application.outputFolderDisplayPath)
                    Button("Choose…", action: application.chooseOutputFolder)
                }
            }

            Toggle(
                "Create a layout preview",
                isOn: Binding(
                    get: { application.dryRun },
                    set: { application.setDryRun($0) }
                )
            )
            .help("Preview layout without contacting an AI provider. Preview questions are not release output.")
        }
    }

    private var modelAccessibilityValue: String {
        guard application.aiProvider == .ollama, application.selectedModelIsRecommended else {
            return application.activeModelName
        }
        let guideLabel = String(localized: InterfaceText.localizedResource("From model guide", locale: locale))
        return "\(application.activeModelName), \(guideLabel)"
    }
}

private struct GenerationBlockerSection: View {
    @Environment(\.locale) private var locale
    let blocker: LocalizedStringResource?

    var body: some View {
        if let blocker {
            Section("Action required") {
                HStack(alignment: .firstTextBaseline, spacing: 10) {
                    Image(systemName: "exclamationmark.triangle.fill")
                        .foregroundStyle(.orange)
                        .accessibilityHidden(true)
                    Text(InterfaceText.localizedResource(blocker, locale: locale))
                    Spacer()
                    SettingsLink {
                        Text("Open Settings…")
                    }
                }
                .accessibilityElement(children: .combine)
            }
        }
    }
}
