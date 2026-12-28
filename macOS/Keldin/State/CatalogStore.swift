// Load available papers and keep the selected catalogue route consistent.

import Foundation
import Observation

@MainActor
@Observable
final class CatalogStore {
    var searchText = ""
    var selectedBoardID: String
    var selectedPaperID: String
    var sidebarSelection: SidebarItem? {
        didSet { persistNavigation() }
    }
    private(set) var favoriteIDs: Set<String>
    private(set) var recentConfigurationIDs: [String]
    let subjects: [CatalogSubject]
    private let distributionMode: DistributionMode

    @ObservationIgnored private let defaults: UserDefaults
    @ObservationIgnored private let maximumRecents: Int

    init(
        subjects: [CatalogSubject],
        defaults: UserDefaults = .standard,
        maximumRecents: Int = 8,
        distributionMode: DistributionMode = .current
    ) {
        self.distributionMode = distributionMode
        self.subjects = subjects
        self.defaults = defaults
        self.maximumRecents = max(1, maximumRecents)
        favoriteIDs = Set(defaults.stringArray(forKey: AppStorageKey.favoriteBoardIDs) ?? [])
        recentConfigurationIDs = defaults.stringArray(
            forKey: AppStorageKey.recentConfigurationIDs
        ) ?? []
        let requestedBoardID = defaults.string(forKey: AppStorageKey.selectedBoardID)
        let savedBoard = requestedBoardID.flatMap(distributionMode.visibleBoard(id:)) ?? ExamCatalog.defaultBoard
        let navigation = Self.restoredNavigation(
            defaults.string(forKey: AppStorageKey.sidebarSelection),
            fallbackBoardID: savedBoard.id, distributionMode: distributionMode
        )
        // Older versions persisted the sidebar before changing the generation target.
        let board = navigation.boardID.flatMap(ExamCatalog.board(id:)) ?? savedBoard
        let requestedPaperID = defaults.string(forKey: AppStorageKey.selectedPaperID)
        selectedBoardID = board.id
        selectedPaperID = board.id == savedBoard.id && board.papers.contains { $0.id == requestedPaperID }
            ? requestedPaperID ?? "unknown"
            : board.papers.first?.id ?? "unknown"
        sidebarSelection = navigation
        if board.id != savedBoard.id { persistSelection() }
    }

    var filteredSubjects: [CatalogSubject] {
        filteredSubjects(locale: .current)
    }

    func filteredSubjects(locale: Locale) -> [CatalogSubject] {
        let query = searchText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !query.isEmpty else {
            return subjects.compactMap { subject in
                let boards = subject.boards.filter { $0.isReady || (distributionMode.showsPlannedFeatures && $0.id == selectedBoardID) }
                guard !boards.isEmpty else { return nil }
                return CatalogSubject(
                    id: subject.id,
                    title: subject.title,
                    systemImage: subject.systemImage,
                    boards: boards
                )
            }
        }
        let terms = query.split(whereSeparator: \.isWhitespace).map(String.init)
        return subjects.compactMap { subject in
            let title = String(localized: InterfaceText.localizedResource(
                LocalizedStringResource(stringLiteral: subject.title), locale: locale
            ))
            let boards = subject.boards.filter { board in
                guard board.isReady || distributionMode.showsPlannedFeatures else { return false }
                let description = [title, subject.title, board.title, board.shortTitle].joined(separator: " ")
                return terms.allSatisfy { description.localizedStandardContains($0) }
            }
            guard !boards.isEmpty else { return nil }
            return CatalogSubject(
                id: subject.id,
                title: subject.title,
                systemImage: subject.systemImage,
                boards: boards
            )
        }
    }

    var selectedBoard: ExamBoardOption {
        ExamCatalog.board(id: selectedBoardID) ?? ExamCatalog.defaultBoard
    }

    var selectedPaper: PaperOption {
        selectedBoard.papers.first { $0.id == selectedPaperID }
            ?? selectedBoard.papers.first
            ?? PaperOption(
                id: "unknown",
                title: "Unknown",
                detail: "",
                readiness: QualificationReadiness(
                    engineeringValidated: false,
                    visuallyCalibrated: false,
                    empiricallyCalibrated: false
                )
            )
    }

    @discardableResult
    func selectBoard(_ board: ExamBoardOption, isLocked: Bool) -> Bool {
        guard !isLocked, board.isReady || distributionMode.showsPlannedFeatures else { return false }
        let currentPaperIsValid = board.papers.contains { $0.id == selectedPaperID }
        guard selectedBoardID != board.id || !currentPaperIsValid else { return false }
        selectedBoardID = board.id
        selectedPaperID = board.papers.first?.id ?? "unknown"
        if sidebarSelection?.boardID != board.id {
            sidebarSelection = .board(board.id)
        }
        persistSelection()
        return true
    }

    @discardableResult
    func selectPaperID(_ paperID: String, isLocked: Bool) -> Bool {
        guard !isLocked, selectedBoard.papers.contains(where: { $0.id == paperID }) else {
            return false
        }
        guard selectedPaperID != paperID else {
            defaults.set(paperID, forKey: AppStorageKey.selectedPaperID)
            return false
        }
        selectedPaperID = paperID
        defaults.set(paperID, forKey: AppStorageKey.selectedPaperID)
        return true
    }

    func visibleBoard(id: String) -> ExamBoardOption? {
        distributionMode.visibleBoard(id: id)
    }

    func show(_ item: SidebarItem) {
        if let id = item.boardID, visibleBoard(id: id) == nil { return }
        sidebarSelection = item
    }

    private func persistNavigation() {
        let value: String
        switch sidebarSelection {
        case let .board(id), let .boardShortcut(id, _): value = "board:\(id)"
        case .benchmark: value = "benchmark"
        case .documents: value = "documents"
        case .history: value = "history"
        case .customAssessmentPreview: return
        case .admissionsTests: value = "admissions-tests"
        case nil: value = ""
        }
        defaults.set(value, forKey: AppStorageKey.sidebarSelection)
    }

    private static func restoredNavigation(
        _ value: String?,
        fallbackBoardID: String,
        distributionMode: DistributionMode
    ) -> SidebarItem {
        switch value {
        case "benchmark": return .benchmark
        case "documents": return .documents
        case "history": return .history
        case "admissions-tests": return .admissionsTests
        case let value? where value.hasPrefix("board:"):
            let id = String(value.dropFirst("board:".count))
            return distributionMode.visibleBoard(id: id).map { .board($0.id) }
                ?? .board(fallbackBoardID)
        default:
            return .board(fallbackBoardID)
        }
    }

    private func persistSelection() {
        defaults.set(selectedBoardID, forKey: AppStorageKey.selectedBoardID)
        defaults.set(selectedPaperID, forKey: AppStorageKey.selectedPaperID)
    }

    func toggleFavourite(_ boardID: String) {
        if !favoriteIDs.insert(boardID).inserted {
            favoriteIDs.remove(boardID)
            if sidebarSelection == .boardShortcut(boardID, .favourite) {
                sidebarSelection = .board(boardID)
            }
        }
        defaults.set(favoriteIDs.sorted(), forKey: AppStorageKey.favoriteBoardIDs)
    }

    func recordRecentConfiguration(boardID: String, paperID: String) {
        let id = "\(boardID)::\(paperID)"
        recentConfigurationIDs.removeAll { $0 == id }
        recentConfigurationIDs.insert(id, at: 0)
        recentConfigurationIDs = Array(recentConfigurationIDs.prefix(maximumRecents))
        if case let .boardShortcut(selectedID, .recent) = sidebarSelection,
           !recentConfigurationIDs.contains(where: { $0.hasPrefix("\(selectedID)::") }) {
            sidebarSelection = .board(selectedID)
        }
        defaults.set(
            recentConfigurationIDs,
            forKey: AppStorageKey.recentConfigurationIDs
        )
    }
}

private extension DistributionMode {
    func visibleBoard(id: String) -> ExamBoardOption? {
        guard let board = ExamCatalog.board(id: id), board.isReady || showsPlannedFeatures else { return nil }
        return board
    }
}
