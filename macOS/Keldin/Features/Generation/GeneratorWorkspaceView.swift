// Present the selected UK paper, model settings and generation progress.

import SwiftUI

struct GeneratorWorkspace: View {
    @Environment(\.locale) private var locale
    @EnvironmentObject private var application: ApplicationCoordinator
    @State private var showsQualityReview = false
    @State private var showsPractice = false
    @State private var confirmsSeries = false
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
        .navigationTitle(SidebarBoardLabel.title(board, locale: locale))
        .focusedSceneValue(\.keldinCreationContext, KeldinCreationContext.board.presentingModal(showsQualityReview || showsPractice || confirmsSeries))
        .sheet(isPresented: $showsPractice) {
            PracticeBuilderView(board: board, package: lastPackage).environment(\.locale, locale)
        }
        .confirmationDialog("Create the full exam series?", isPresented: $confirmsSeries) {
            Button("Create series", action: application.generateSeries)
            Button("Cancel", role: .cancel) {}
        } message: {
            if application.dryRun {
                Text("Preview all \(board.fullPapers.count) papers in order, without using a model. Cancelling stops the queue.")
            } else {
                Text("Create all \(board.fullPapers.count) papers in order with \(application.activeModelName). Hosted providers may charge for each paper. Cancelling stops the queue.")
            }
        }
        .toolbar {
            ToolbarItemGroup(placement: .primaryAction) {
                if board.isReady {
                    Button {
                        showsQualityReview = true
                    } label: {
                        Label("Quality review", systemImage: "checklist")
                    }
                    .help("Review the quality evidence and its limits")

                    Button {
                        application.catalogStore.toggleFavourite(board.id)
                    } label: {
                        let favourite = application.catalogStore.favoriteIDs.contains(board.id)
                        Label(favourite ? "Remove from Favourites" : "Add to Favourites",
                              systemImage: favourite ? "star.fill" : "star")
                    }
                    AISettingsButton()
                        .labelStyle(.iconOnly)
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

    private var lastPackage: URL? {
        let current = Set(application.currentGenerationFiles.map(\.id))
        return application.recentDocumentStore.records.first {
            $0.state == .completed && $0.configuration.boardID == board.id &&
            $0.artifacts.contains { $0.role == "assessment_package" && current.contains($0.id) }
        }?.artifacts.first { $0.role == "assessment_package" }?.url
    }

    private var workspace: some View {
        VStack(spacing: 0) {
            GeometryReader { proxy in
                let wide = proxy.size.width >= 800
                HStack(spacing: 0) {
                    PaperConfiguration(board: board, showsSummary: !wide, showsPractice: $showsPractice, confirmsSeries: $confirmsSeries)
                        .frame(maxWidth: .infinity)
                    if wide {
                        Divider()
                        ScrollView {
                            PaperSummary(board: board, paper: application.selectedPaper, preview: application.dryRun)
                                .padding(24)
                        }
                        .frame(width: min(332, proxy.size.width * 0.35))
                        .background(.quaternary.opacity(0.35))
                    }
                }
            }

            Divider()
            HStack(spacing: 16) {
                RecentDocuments()
                if !application.isRunning {
                    Button(action: application.generate) {
                        Label {
                            Text(InterfaceText.localizedResource(application.creationActionTitle, locale: locale))
                        } icon: {
                            Image(systemName: application.dryRun ? "doc.text.magnifyingglass" : "doc.badge.plus")
                        }
                    }
                    .controlSize(.large)
                    .nativePrimaryActionStyle()
                    .disabled(!application.canGenerate)
                    .help(generateHelp)
                    .accessibilityHint(generateHelp)
                }
            }
            .padding(.horizontal, 20)
            .padding(.vertical, 12)
            .background(.bar)
        }
    }

    private var generateHelp: String {
        String(localized: InterfaceText.localizedResource(application.generationBlockerResource
            ?? (application.dryRun ? "Check the layout without contacting a model." : "Create a new assessment, mark scheme, and validation package."), locale: locale))
    }
}

private struct PaperConfiguration: View {
    @EnvironmentObject private var application: ApplicationCoordinator
    let board: ExamBoardOption
    let showsSummary: Bool
    @Binding var showsPractice: Bool
    @Binding var confirmsSeries: Bool

    var body: some View {
        Form {
            Section("Assessment") {
                if !board.fullPapers.isEmpty, !board.questionBanks.isEmpty {
                    Picker(
                        "Type",
                        selection: Binding(
                            get: { application.selectedPaper.assessmentKind },
                            set: { application.selectAssessmentKind($0) }
                        )
                    ) {
                        Text("Full Paper").tag(AssessmentKind.fullPaper)
                        Text("Topic Practice").tag(AssessmentKind.questionBank)
                    }
                    .pickerStyle(.segmented)
                    .tint(Color("ControlAccent"))
                }
                ForEach(visibleAssessments) { paper in
                    PaperChoice(paper: paper, selected: application.selectedPaperID == paper.id) {
                        application.selectPaperID(paper.id)
                    }
                }
            }

            Section {
                Button { showsPractice = true } label: {
                    Label("Build a practice set", systemImage: "list.bullet.clipboard")
                }
                .help("Choose topics, practise offline or export classroom variants.")
                if board.fullPapers.count > 1 {
                    Button { confirmsSeries = true } label: {
                        Label("Create full series", systemImage: "square.stack.3d.up")
                    }
                    .disabled(!application.canGenerateSeries)
                    .help("Includes all full papers. Complete model setup and consent before using live generation.")
                }
            }

            GenerationSettingsSection(board: board)

            if !application.isRunning {
                GenerationBlockerSection(blocker: application.generationBlockerResource)
            }

            if showsSummary {
                Section("Included files") {
                    PaperContents(paper: application.selectedPaper)
                }
            }

            if !application.isRunning,
               application.lastQualityReport != nil || !application.currentGenerationFiles.isEmpty {
                PaperQualitySummarySection(report: application.lastQualityReport, frenchReport: application.lastFrenchDraftQualityReport)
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

private struct PaperChoice: View {
    let paper: PaperOption
    let selected: Bool
    let choose: () -> Void

    var body: some View {
        Button(action: choose) {
            HStack(spacing: 12) {
                Image(systemName: selected ? "checkmark.circle.fill" : "circle")
                    .font(.title2)
                    .foregroundStyle(selected ? Color("ForegroundAccent") : Color.secondary)
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 3) {
                    Text(LocalizedStringKey(paper.title))
                        .font(.headline)
                    Text(LocalizedStringKey(paper.detail))
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: 0)
            }
            .padding(.vertical, 5)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(selected ? .isSelected : [])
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
                Spacer(minLength: 0)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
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

            Section("Earlier catalogue checks") {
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
            Picker("Mode", selection: Binding(
                get: { application.dryRun },
                set: { application.setDryRun($0) }
            )) {
                Text("Live paper").tag(false)
                Text("Layout preview").tag(true)
            }
            .pickerStyle(.segmented)
            .tint(Color("ControlAccent"))

            if application.dryRun {
                Label("Check pagination and answer space with sample questions. No model or API key is needed.",
                      systemImage: "doc.text.magnifyingglass")
                    .fixedSize(horizontal: false, vertical: true)
            } else if board.usesAI {
                Picker(
                    "AI provider",
                    selection: Binding(
                        get: { application.aiProvider },
                        set: { application.selectAIProvider($0) }
                    )
                ) {
                    ForEach(board.supportedProviders) { provider in
                        Label(LocalizedStringKey(provider.title), systemImage: provider.systemImage)
                            .tag(provider)
                            .disabled(application.selectedPaper.blockedLiveProviders.contains(provider))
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

                if application.aiProvider == .ollama {
                    HStack {
                        if application.hasLoadedOllamaModels, !application.availableModels.isEmpty {
                            Menu("Installed models") {
                                ForEach(application.availableModels, id: \.self) { name in
                                    Button {
                                        application.selectInstalledModel(name)
                                    } label: {
                                        if name == application.selectedModel {
                                            Label(name, systemImage: "checkmark")
                                        } else {
                                            Text(name)
                                        }
                                    }
                                }
                            }
                            .fixedSize()
                            .disabled(application.isRefreshingOllama)
                        }
                        Spacer()
                        Button("Check Again", systemImage: "arrow.clockwise") {
                            application.refreshOllama()
                        }
                        .disabled(application.isRefreshingOllama || application.isImportingPreviousData
                                  || application.benchmarkCoordinator.isRunning)
                    }
                }

                if board.usesAI && !application.dryRun {
                    ModelQualityAdviceView(
                        provider: application.aiProvider,
                        model: application.activeModelName
                    )
                }
            }
        }

        Section("Output") {
            LabeledContent("Save to") {
                HStack(spacing: 8) {
                    Text(application.outputFolderDisplayPath)
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                        .truncationMode(.middle)
                        .help(application.outputFolderDisplayPath)
                    Button("Open Output Folder", systemImage: "folder", action: application.openOutputFolder)
                        .labelStyle(.iconOnly)
                        .help("Open Output Folder")
                    Button("Choose…", action: application.chooseOutputFolder)
                        .accessibilityLabel("Choose a folder")
                        .accessibilityValue(Text(verbatim: application.outputFolderDisplayPath))
                }
            }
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
    @EnvironmentObject private var application: ApplicationCoordinator
    let blocker: LocalizedStringResource?

    var body: some View {
        if let blocker {
            Section("Action required") {
                HStack(alignment: .firstTextBaseline, spacing: 10) {
                    Image(systemName: "exclamationmark.triangle.fill")
                        .foregroundStyle(.orange)
                        .accessibilityHidden(true)
                    Text(InterfaceText.localizedResource(blocker, locale: locale))
                        .fixedSize(horizontal: false, vertical: true)
                    Spacer()
                    if !application.dryRun && !application.benchmarkCoordinator.isRunning
                        && !application.isImportingPreviousData && !application.isObservingCustomPage {
                        AISettingsButton()
                    }
                }
            }
        }
    }
}

struct AISettingsButton: View {
    @Environment(\.openSettings) private var openSettings
    @AppStorage(AppStorageKey.settingsPane) private var pane = SettingsPaneID.ai

    var body: some View {
        Button {
            pane = .ai
            openSettings()
        } label: {
            Label { Text("Open Settings…") } icon: { Image(systemName: "gearshape") }
        }
        .help("AI Settings")
    }
}
