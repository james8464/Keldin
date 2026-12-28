// Browse saved generation jobs and open their associated documents.

import SwiftUI

struct JobHistoryView: View {
    @Environment(\.locale) private var locale
    @EnvironmentObject private var application: ApplicationCoordinator
    @Bindable var store: RecentDocumentStore
    @State private var selection: GenerationJobRecord.ID?
    @State private var search = ""
    @State private var filter = HistoryFilter.all
    @State private var showsArtifactChecks = false
    @State private var showsCatalogueQualification = false

    var body: some View {
        let visibleRecords = store.records.filter { filter.includes($0, search: search, locale: locale) }
        let selectedRecord = selection.flatMap { id in visibleRecords.first { $0.id == id } }
        VStack(alignment: .leading, spacing: 0) {
            if store.records.isEmpty {
                ContentUnavailableView {
                    Label("No generation history", systemImage: "clock.arrow.circlepath")
                } description: {
                    Text("Completed, cancelled, and interrupted jobs will appear here.")
                } actions: {
                    Button("New Paper", action: application.showCreationWorkspace)
                        .nativePrimaryActionStyle()
                }
            } else {
                HStack(spacing: 14) {
                    TextField("Search papers, boards and models", text: $search)
                        .textFieldStyle(.roundedBorder)
                    Picker("Filter", selection: $filter) {
                        ForEach(HistoryFilter.allCases, id: \.self) { option in
                            Text(option.title).tag(option)
                        }
                    }
                    .labelsHidden()
                    .fixedSize()
                    Text(visibleRecords.count, format: .number)
                        .monospacedDigit()
                        .foregroundStyle(.secondary)
                }
                .padding(.horizontal, 18)
                .padding(.vertical, 12)
                .background(.bar)
                Divider()

                Table(visibleRecords, selection: $selection) {
                    TableColumn("Paper") { record in
                        VStack(alignment: .leading) {
                            Text(record.historyBoardTitle(locale: locale))
                                .fontWeight(.medium)
                                .lineLimit(1)
                            Text(record.historyPaperTitle(locale: locale))
                                .font(.caption)
                                .foregroundStyle(.secondary)
                                .lineLimit(1)
                        }
                    }
                    .width(min: 140, ideal: 220)
                    TableColumn("State") { record in
                        Label { Text(InterfaceText.localizedResource(record.historyStateTitle, locale: locale)) } icon: { Image(systemName: record.failureKind == .memoryPaused ? "pause.circle" : record.state.systemImage) }
                    }
                    TableColumn("Created") { record in
                        Text(record.createdAt, format: .dateTime.day().month().hour().minute())
                    }
                    TableColumn("Model") { record in
                        if record.isAdmissionsPractice {
                            Text(InterfaceText.localizedResource(record.admissionsFormLabel, locale: locale))
                        } else if record.configuration.dryRun {
                            Text("Layout preview")
                        } else {
                            Text(record.configuration.model)
                                .lineLimit(1)
                                .truncationMode(.middle)
                        }
                    }
                }
                .overlay {
                    if visibleRecords.isEmpty {
                        ContentUnavailableView {
                            Label("No matching papers", systemImage: "magnifyingglass")
                        } actions: {
                            Button("Clear filters") {
                                search = ""
                                filter = .all
                            }
                        }
                    }
                }
                .onChange(of: visibleRecords.map(\.id)) { _, ids in
                    if let selection, !ids.contains(selection) { self.selection = nil }
                }
                .contextMenu(forSelectionType: GenerationJobRecord.ID.self) { selected in
                    if let record = self.selectedRecord(from: selected) {
                        openPDFAction(for: record)
                        Divider()
                        Button("Duplicate Configuration") {
                            application.duplicateConfiguration(record)
                        }
                        .disabled(!canReuse(record))
                        Button("Create Again with New Questions") {
                            application.createAgainWithNewSeed(record)
                        }
                        .disabled(!canReuse(record))
                        Divider()
                        Button("Remove from History", role: .destructive) {
                            application.removeHistory(record)
                        }
                        .disabled(application.isImportingPreviousData || application.generationCoordinator.activeJob?.id == record.id)
                    }
                } primaryAction: { selected in
                    application.openHistoryPDF(from: selected)
                }
            }
            if let record = selectedRecord, let detail = record.failureDetailResource {
                Divider()
                VStack(alignment: .leading, spacing: 6) {
                    HStack {
                        Text(record.failureKind == .memoryPaused ? "Paused" : "Failure details")
                            .font(.headline)
                        Spacer()
                        if record.failureKind == .memoryPaused {
                            Button("Restore for Retry") { application.duplicateConfiguration(record) }
                                .disabled(!canReuse(record))
                        }
                    }
                    if let stage = record.failureKind?.stageResource {
                        Text(InterfaceText.localizedResource(stage, locale: locale))
                            .font(.subheadline)
                            .foregroundStyle(.secondary)
                    }
                    Text(InterfaceText.localizedResource(detail, locale: locale))
                        .font(.callout)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding()
            }
            if let record = selectedRecord, record.isAdmissionsPractice {
                Divider()
                Label("Original practice form with worked answers. Raw marks do not predict an official score.", systemImage: "info.circle")
                    .font(.callout)
                    .padding()
            } else if let record = selectedRecord {
                Divider()
                ScrollView {
                    VStack(alignment: .leading, spacing: 8) {
                        DisclosureGroup("Saved artifact checks", isExpanded: $showsArtifactChecks) {
                            ForEach(ArtifactCheck.displayed(forPreview: record.configuration.dryRun), id: \.self) { check in
                                LabeledContent {
                                    Text(InterfaceText.localizedResource(check.status(in: record.savedArtifactChecks), locale: locale))
                                } label: {
                                    Text(InterfaceText.localizedResource(check.title, locale: locale))
                                }
                            }
                        }
                        DisclosureGroup("Earlier catalogue checks", isExpanded: $showsCatalogueQualification) {
                            ForEach(CatalogueQualificationLevel.allCases, id: \.self) { level in
                                LabeledContent {
                                    Text(InterfaceText.localizedResource(CatalogueQualificationLevel.status(record.qualification[level]), locale: locale))
                                } label: {
                                    Text(InterfaceText.localizedResource(level.title, locale: locale))
                                }
                            }
                        }
                    }
                    .padding()
                }
                .frame(height: showsArtifactChecks || showsCatalogueQualification ? 180 : 72)
            }
            if !store.retentionFailureIDs.isEmpty {
                Divider()
                Label("Some older history items couldn't be removed. They remain listed. Keldin will retry when history is saved or Keldin is reopened.", systemImage: "exclamationmark.triangle")
                    .font(.callout)
                    .padding()
            }
        }
        .navigationTitle("History")
        .toolbar {
            ToolbarItemGroup {
                openPDFAction(for: selectedRecord)

                Button("Duplicate Configuration", systemImage: "doc.on.doc") {
                    if let record = selectedRecord {
                        application.duplicateConfiguration(record)
                    }
                }
                .disabled(!canReuse(selectedRecord))

                Button("Create Again with New Questions", systemImage: "arrow.clockwise") {
                    if let record = selectedRecord {
                        application.createAgainWithNewSeed(record)
                    }
                }
                .disabled(!canReuse(selectedRecord))
            }
        }
    }

    private func canReuse(_ record: GenerationJobRecord?) -> Bool {
        guard let record else { return false }
        return application.canReuseConfiguration(record)
    }

    private func openPDFAction(for record: GenerationJobRecord?) -> some View {
        let files = record.map { application.historyPDFs(for: $0.id) } ?? []
        return Menu {
            ForEach(files) { file in
                Button {
                    if let record { application.openHistoryPDF(from: [record.id], fileID: file.id) }
                } label: {
                    Text(verbatim: String(localized: InterfaceText.localizedResource(file.titleResource, locale: locale)) + " · " + file.url.lastPathComponent)
                }
            }
        } label: {
            Label("Open PDF", systemImage: "doc.richtext")
        } primaryAction: {
            if let record { application.openHistoryPDF(from: [record.id]) }
        }
        .disabled(files.isEmpty)
        .help("Open the selected history PDF in Documents.")
    }

    private func selectedRecord(
        from selection: Set<GenerationJobRecord.ID>
    ) -> GenerationJobRecord? {
        guard selection.count == 1, let id = selection.first else { return nil }
        return store.records.first { $0.id == id }
    }

}

enum HistoryFilter: CaseIterable {
    case all, live, admissions, previews, unfinished

    var title: LocalizedStringResource {
        switch self {
        case .all: "All jobs"
        case .live: "Live papers"
        case .admissions: "Admissions Tests"
        case .previews: "Layout previews"
        case .unfinished: "Needs attention"
        }
    }

    func includes(_ record: GenerationJobRecord, search: String, locale: Locale) -> Bool {
        switch self {
        case .all: break
        case .live: guard !record.configuration.dryRun, !record.isAdmissionsPractice else { return false }
        case .admissions: guard record.isAdmissionsPractice else { return false }
        case .previews: guard record.configuration.dryRun else { return false }
        case .unfinished:
            guard [.cancelled, .failed, .interrupted, .missingArtifacts].contains(record.state) else { return false }
        }
        let terms = search.split(whereSeparator: \.isWhitespace)
        guard !terms.isEmpty else { return true }
        let configuration = record.configuration
        let text = [
            record.historyBoardTitle(locale: locale), configuration.boardID,
            record.historyPaperTitle(locale: locale), configuration.paperID,
            configuration.dryRun ? "" : configuration.model,
            configuration.dryRun ? "" : configuration.provider,
            String(localized: InterfaceText.localizedResource(record.historyStateTitle, locale: locale)),
        ].joined(separator: " ")
        return terms.allSatisfy { text.localizedStandardContains(String($0)) }
    }
}

extension GenerationJobRecord {
    func historyBoardTitle(locale: Locale) -> String {
        if configuration.boardID == "fr-national-nsi" { return "Baccalauréat · NSI" }
        guard let board = ExamCatalog.board(id: configuration.boardID) else { return configuration.boardID }
        return SidebarBoardLabel.title(board, locale: locale)
    }

    func historyPaperTitle(locale: Locale) -> String {
        if isAdmissionsPractice {
            return String(localized: InterfaceText.localizedResource(LocalizedStringResource(stringLiteral: configuration.paperID), locale: locale))
        }
        let paper = ExamCatalog.board(id: configuration.boardID)?.papers.first { $0.id == configuration.paperID }
        let resource: LocalizedStringResource
        if configuration.boardID == "fr-national-nsi" {
            resource = "Written assessment"
        } else if let paper {
            resource = LocalizedStringResource(stringLiteral: paper.title)
        } else {
            resource = "Paper \(configuration.paperID)"
        }
        return String(localized: InterfaceText.localizedResource(resource, locale: locale))
    }
}

private extension GenerationJobState {
    var systemImage: String {
        switch self {
        case .pending: "clock"
        case .running: "progress.indicator"
        case .completed: "checkmark.circle"
        case .cancelled: "xmark.circle"
        case .failed: "exclamationmark.triangle"
        case .interrupted: "pause.circle"
        case .missingArtifacts: "doc.badge.ellipsis"
        }
    }
}
