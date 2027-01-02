// Present navigation choices from the current catalogue and education context.

import SwiftUI

enum SidebarExpansionPolicy {
    static func isExpanded(
        subjectID: String,
        savedExpandedIDs: Set<String>,
        searchText: String
    ) -> Bool {
        !searchText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            || savedExpandedIDs.contains(subjectID)
    }
}

struct SidebarView: View {
    @Binding var selection: SidebarItem?
    @EnvironmentObject private var application: ApplicationCoordinator
    @AppStorage(AppStorageKey.expandedSubjectIDs)
    private var expandedSubjectIDs = ""

    var body: some View {
        CatalogSidebarSections(
            selection: $selection,
            store: application.catalogStore,
            expandedSubjectIDs: $expandedSubjectIDs
        )
        .navigationTitle("Keldin")
        .tint(Color("ControlAccent"))
        .frame(minWidth: 220)
        .onAppear(perform: expandSelectedSubject)
        .onChange(of: selection) { _, _ in expandSelectedSubject() }
    }

    private var expandedSubjects: Set<String> {
        Set(expandedSubjectIDs.split(separator: ",").map(String.init))
    }

    private func expandSelectedSubject() {
        guard let boardID = selection?.boardID,
              let board = ExamCatalog.board(id: boardID),
              !expandedSubjects.contains(board.subjectID) else {
            return
        }
        var values = expandedSubjects
        values.insert(board.subjectID)
        expandedSubjectIDs = values.sorted().joined(separator: ",")
    }
}

private struct CatalogSidebarSections: View {
    @Binding var selection: SidebarItem?
    @Environment(\.locale) private var locale
    @Bindable var store: CatalogStore
    @Binding var expandedSubjectIDs: String

    var body: some View {
        List(selection: $selection) {
            if let error = ExamCatalog.loadError {
                Section("Catalogue unavailable") {
                    Label(
                        error.localizedDescription,
                        systemImage: "exclamationmark.triangle.fill"
                    )
                    .font(.caption)
                    .foregroundStyle(.red)
                    .accessibilityLabel(
                        "Catalogue unavailable. \(error.localizedDescription)"
                    )
                }
            }

            Section("Library") {
                NavigationLink(value: SidebarItem.documents) {
                    Label("Documents", systemImage: "doc.richtext")
                }
                NavigationLink(value: SidebarItem.history) {
                    Label("History", systemImage: "clock.arrow.circlepath")
                }
            }

            if !searching, !favouriteBoards.isEmpty {
                Section("Favourites") {
                    ForEach(favouriteBoards) { board in
                        boardLink(board, placement: .favourite)
                    }
                }
            }

            Section("A-level subjects") {
                let subjects = store.filteredSubjects(locale: locale)
                if subjects.isEmpty, searching {
                    Text("No matching subjects or boards")
                        .foregroundStyle(.secondary)
                }
                ForEach(subjects) { subject in
                    DisclosureGroup(isExpanded: expansionBinding(for: subject.id)) {
                        ForEach(subject.boards) { board in
                            boardLink(board)
                        }
                    } label: {
                        Label(LocalizedStringKey(subject.title), systemImage: subject.systemImage)
                    }
                }
            }

            if !searching, !recentBoards.isEmpty {
                Section("Recent Boards") {
                    ForEach(recentBoards) { board in
                        boardLink(board, placement: .recent)
                    }
                }
            }

            Section("Tools") {
                NavigationLink(value: SidebarItem.benchmark) {
                    Label("Mac Benchmark", systemImage: "gauge.with.dots.needle.67percent")
                }
                NavigationLink(value: SidebarItem.admissionsTests) {
                    Label("Admissions Tests", systemImage: "checklist")
                }
                #if DEBUG
                NavigationLink(value: SidebarItem.customAssessmentPreview) {
                    Label("Custom Paper Preview", systemImage: "doc.badge.plus")
                }
                #endif
            }
        }
        .searchable(text: $store.searchText, placement: .sidebar, prompt: "Subjects and boards")
    }

    private var searching: Bool {
        !store.searchText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    private func expansionBinding(for subjectID: String) -> Binding<Bool> {
        Binding(
            get: {
                SidebarExpansionPolicy.isExpanded(
                    subjectID: subjectID,
                    savedExpandedIDs: expandedSubjects,
                    searchText: store.searchText
                )
            },
            set: { expanded in
                guard store.searchText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
                    return
                }
                var values = expandedSubjects
                if expanded {
                    values.insert(subjectID)
                } else {
                    values.remove(subjectID)
                }
                expandedSubjectIDs = values.sorted().joined(separator: ",")
            }
        )
    }

    private var expandedSubjects: Set<String> {
        Set(expandedSubjectIDs.split(separator: ",").map(String.init))
    }

    private var favouriteBoards: [ExamBoardOption] {
        ExamCatalog.readyBoards.filter { store.favoriteIDs.contains($0.id) }
    }

    private var recentBoards: [ExamBoardOption] {
        var seen: Set<String> = []
        return store.recentConfigurationIDs.compactMap { value in
            let boardID = value.components(separatedBy: "::").first ?? ""
            guard seen.insert(boardID).inserted else { return nil }
            return store.visibleBoard(id: boardID)
        }
    }

    private func boardLink(
        _ board: ExamBoardOption,
        placement: SidebarItem.ShortcutPlacement? = nil
    ) -> some View {
        let destination = placement.map { SidebarItem.boardShortcut(board.id, $0) } ?? .board(board.id)
        return NavigationLink(value: destination) {
            BoardRow(
                board: board,
                showsSubject: placement != nil,
                isFavourite: store.favoriteIDs.contains(board.id)
            ) {
                store.toggleFavourite(board.id)
            }
        }
    }
}

enum SidebarBoardLabel {
    static func title(_ board: ExamBoardOption, locale: Locale) -> String {
        let subject = String(localized: InterfaceText.localizedResource(
            LocalizedStringResource(stringLiteral: board.subjectTitle), locale: locale
        ))
        return "\(subject) · \(board.shortTitle)"
    }
}

private struct BoardRow: View {
    @Environment(\.locale) private var locale
    let board: ExamBoardOption
    let showsSubject: Bool
    let isFavourite: Bool
    let toggleFavourite: () -> Void

    var body: some View {
        HStack {
            Text(showsSubject ? SidebarBoardLabel.title(board, locale: locale) : board.shortTitle)
                .lineLimit(2)
                .accessibilityLabel(SidebarBoardLabel.title(board, locale: locale))
            Spacer()
            if board.isReady {
                Button(
                    isFavourite ? "Remove from Favourites" : "Add to Favourites",
                    systemImage: isFavourite ? "star.fill" : "star",
                    action: toggleFavourite
                )
                .buttonStyle(.plain)
                .labelStyle(.iconOnly)
                .foregroundStyle(isFavourite ? .primary : .tertiary)
                .help(isFavourite ? "Remove from Favourites" : "Add to Favourites")
            }
            if board.status == .placeholder {
                Label("Coming soon", systemImage: "clock")
                    .font(.caption)
                    .foregroundStyle(.tertiary)
            }
        }
    }
}
