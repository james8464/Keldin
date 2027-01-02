// Connect the sidebar selection to the appropriate workspace and shared panels.

import SwiftUI

struct ContentView: View {
    @EnvironmentObject private var application: ApplicationCoordinator
    @Environment(CatalogStore.self) private var catalog
    @AppStorage(AppStorageKey.navigationColumnVisibility)
    private var navigationColumnVisibility = "automatic"
    @AppStorage("interfaceLanguage") private var interfaceLanguage = "system"

    private var interfaceLocale: Locale {
        interfaceLanguage == "system" ? .current : Locale(identifier: interfaceLanguage)
    }

    var body: some View {
        // Native split-view tables need reserved space, not a bottom safe-area overlay.
        VStack(spacing: 0) {
            GeometryReader { geometry in
                let layoutMode = WorkspaceLayoutPolicy.mode(for: geometry.size.width)

                NavigationSplitView(columnVisibility: columnVisibility(for: layoutMode)) {
                    SidebarView(selection: Binding(
                        get: { catalog.sidebarSelection },
                        set: { application.navigate(to: $0) }
                    ))
                    .navigationSplitViewColumnWidth(min: 220, ideal: 242, max: 320)
                } detail: {
                    switch catalog.sidebarSelection ?? .board(catalog.selectedBoardID) {
                    case let .board(id), let .boardShortcut(id, _):
                        if let board = catalog.visibleBoard(id: id) {
                            GeneratorWorkspace(board: board, layoutMode: layoutMode)
                        } else {
                            ContentUnavailableView("Exam board not found", systemImage: "questionmark.folder")
                        }
                    case .benchmark:
                        BenchmarkWorkspace()
                    case .admissionsTests:
                        AdmissionsWorkspace()
                    case .customAssessmentPreview:
                        #if DEBUG
                        CustomAssessmentPreview()
                        #else
                        ContentUnavailableView("Custom papers are not available in this build.", systemImage: "doc.badge.plus")
                        #endif
                    case .documents:
                        DocumentPreviewView(
                            files: application.generatedFiles,
                            selectedID: application.previewedFileID
                        )
                    case .history:
                        JobHistoryView(store: application.recentDocumentStore)
                    }
                }
                .navigationSplitViewStyle(.balanced)
            }
            if application.isRunning {
                GenerationProgress()
                    .padding(.horizontal, 20)
                    .padding(.vertical, 12)
                    .background(.bar)
            }
        }
        .frame(minWidth: 720, minHeight: 560)
        .alert("Couldn't complete the action", isPresented: $application.showError) {
            Button("OK", role: .cancel) { }
        } message: {
            Text(application.errorMessage)
        }
        .alert("Hosted AI Disclosure", isPresented: $application.showHostedAIConsent) {
            Button("Use Hosted AI", action: application.acceptHostedAIConsent)
            Button("Cancel", role: .cancel, action: application.cancelHostedAIConsent)
        } message: {
            Text(InterfaceText.localizedResource(application.pendingHostedDisclosureResource, locale: interfaceLocale))
        }
        .confirmationDialog(
            "Set Up Apple MLX?",
            isPresented: $application.showMLXSetupConfirmation,
            titleVisibility: .visible
        ) {
            Button("Set Up and Continue", action: application.confirmMLXSetup)
            Button("Cancel", role: .cancel, action: application.cancelMLXSetup)
        } message: {
            Text(application.mlxSetupExplanation)
        }
        .sheet(isPresented: $application.showWelcome) {
            WelcomeSheet()
                .environmentObject(application)
                .environment(\.locale, interfaceLocale)
        }
        .sheet(isPresented: $application.showHelp) {
            HelpSheet()
                .environmentObject(application)
                .environment(\.locale, interfaceLocale)
        }
        .task(id: shouldDiscoverModels) {
            if shouldDiscoverModels, !application.hasLoadedOllamaModels {
                application.refreshOllama(background: true)
            }
        }
        .environment(\.locale, interfaceLocale)
        .focusedSceneValue(\.keldinMainWindowIdentity, .primary)
    }

    private func columnVisibility(
        for layoutMode: WorkspaceLayoutMode
    ) -> Binding<NavigationSplitViewVisibility> {
        WorkspaceSidebarPolicy.columnVisibility(for: layoutMode, preference: $navigationColumnVisibility)
    }

    private var shouldDiscoverModels: Bool {
        guard catalog.sidebarSelection?.boardID != nil else { return false }
        return application.selectedBoard.usesAI && application.aiProvider == .ollama
            && !application.dryRun && !application.isImportingPreviousData
            && !application.showWelcome && !application.isRunning
            && !application.benchmarkCoordinator.isRunning
    }

}

#if DEBUG
private struct ContentViewPreview: PreviewProvider {
    static var previews: some View {
        let model = ApplicationCoordinator()
        ContentView()
            .environmentObject(model)
            .environment(model.catalogStore)
            .environment(model.benchmarkCoordinator)
            .environment(model.generationCoordinator)
    }
}
#endif
