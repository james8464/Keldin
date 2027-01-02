// Edit generation preferences, provider settings and output-folder access.

import AppKit
import OSLog
import SwiftUI

struct SettingsPane: View {
    @EnvironmentObject private var application: ApplicationCoordinator
    @StateObject private var downloadPresentation = ModelDownloadPresentation()
    @AppStorage("interfaceLanguage") private var interfaceLanguage = "system"
    @AppStorage(AppStorageKey.settingsPane)
    private var selectedPane = SettingsPaneID.ai

    var body: some View {
        TabView(selection: $selectedPane) {
            AISettingsTab(presentation: application.settingsPresentation)
                .tabItem {
                    Label("AI", systemImage: "sparkles")
                }
                .tag(SettingsPaneID.ai)

            OutputSettingsTab()
                .tabItem {
                    Label("Output", systemImage: "folder")
                }
                .tag(SettingsPaneID.output)

            PrivacySettingsTab()
                .tabItem {
                    Label("Privacy", systemImage: "hand.raised")
                }
                .tag(SettingsPaneID.privacy)
        }
        .scenePadding()
        .frame(minWidth: 620, minHeight: 500)
        .navigationTitle(InterfaceText.resolve(selectedPane.title, language: interfaceLanguage))
        .background(SettingsWindowConfiguration(title: InterfaceText.resolve(selectedPane.title, language: interfaceLanguage)))
        .environment(\.locale, interfaceLanguage == "system" ? .current : Locale(identifier: interfaceLanguage))
        .environmentObject(downloadPresentation)
        .focusedSceneObject(downloadPresentation)
        .modifier(SettingsActionHost(presentation: application.settingsPresentation, download: downloadPresentation))
        .confirmationDialog(
            "Pull \(downloadPresentation.request?.model ?? "")?",
            isPresented: downloadConfirmationBinding,
            titleVisibility: .visible,
            presenting: downloadPresentation.request
        ) { request in
            Button("Pull Model") {
                guard let approved = downloadPresentation.consume(id: request.id) else { return }
                application.confirmPullModel(approved, presentation: application.settingsPresentation)
            }
            Button("Cancel", role: .cancel) { downloadPresentation.dismiss(id: request.id) }
        } message: { _ in
            Text("Ollama will download this model and make it available locally.")
        }
        .onDisappear {
            if let request = downloadPresentation.request { downloadPresentation.dismiss(id: request.id) }
        }
    }

    private var downloadConfirmationBinding: Binding<Bool> {
        let requestID = downloadPresentation.request?.id
        return Binding(
            get: { downloadPresentation.isPresented && downloadPresentation.request?.id == requestID },
            set: { visible in
                if !visible, let requestID { downloadPresentation.presentationDidDismiss(id: requestID) }
            }
        )
    }
}

private struct SettingsActionHost: ViewModifier {
    @EnvironmentObject private var application: ApplicationCoordinator
    @Environment(\.locale) private var locale
    @ObservedObject var presentation: SettingsActionPresentation
    @ObservedObject var download: ModelDownloadPresentation
    @State private var isAttached = false

    func body(content: Content) -> some View {
        content
            .focusedSceneObject(presentation)
            .alert(title, isPresented: presentedBinding, presenting: presentation.request) { request in
                switch request.kind {
                case let .hostedConsent(provider):
                    Button("Use Hosted AI") {
                        guard presentation.consume(id: request.id) != nil else { return }
                        application.acceptHostedAIConsent(for: provider, presentation: presentation)
                    }
                    Button("Cancel", role: .cancel) { presentation.dismiss(id: request.id) }
                case .error:
                    Button("OK", role: .cancel) { presentation.dismiss(id: request.id) }
                }
            } message: { request in
                switch request.kind {
                case let .hostedConsent(provider):
                    Text(InterfaceText.localizedResource(provider.hostedDisclosureResource, locale: locale))
                case let .error(message): Text(message)
                }
            }
            .onAppear {
                isAttached = true
                updateAvailability()
            }
            .onDisappear {
                isAttached = false
                presentation.deactivate()
            }
            .onChange(of: download.blocksCommands) { _, _ in updateAvailability() }
    }

    private var title: LocalizedStringKey {
        if case .hostedConsent = presentation.request?.kind { return "Hosted AI Disclosure" }
        return "Couldn't complete the action"
    }

    private var presentedBinding: Binding<Bool> {
        let id = presentation.request?.id
        return Binding(
            get: { presentation.blocksCommands && presentation.request?.id == id },
            set: { visible in
                if !visible, let id { presentation.presentationDidDismiss(id: id) }
            }
        )
    }

    private func updateAvailability() {
        if isAttached && !download.blocksCommands { presentation.activate() }
        else { presentation.deactivate() }
    }
}

enum SettingsPaneID: String {
    case ai
    case output
    case privacy

    var title: LocalizedStringResource {
        switch self {
        case .ai: "AI Settings"
        case .output: "Output Settings"
        case .privacy: "Privacy Settings"
        }
    }
}

private struct SettingsWindowConfiguration: NSViewRepresentable {
    let title: String

    func makeNSView(context: Context) -> NSView {
        let view = NSView()
        DispatchQueue.main.async { configure(view.window) }
        return view
    }

    func updateNSView(_ view: NSView, context: Context) {
        DispatchQueue.main.async { configure(view.window) }
    }

    private func configure(_ window: NSWindow?) {
        window?.title = title
        window?.standardWindowButton(.miniaturizeButton)?.isEnabled = false
        window?.standardWindowButton(.zoomButton)?.isEnabled = false
    }
}

private struct AISettingsTab: View {
    private struct GuideCheck: Identifiable {
        let id = UUID()
        let downloadModel: String?
    }

    @State private var localGuidance: LocalModelGuidance?
    @State private var guideSelection: String?
    @State private var guideSuggestion: String?
    @State private var guideCheck: GuideCheck?
    @State private var checkedLocalGuidance = false
    @ObservedObject var presentation: SettingsActionPresentation
    @Environment(\.openWindow) private var openWindow
    @Environment(\.locale) private var locale
    @EnvironmentObject private var application: ApplicationCoordinator
    @EnvironmentObject private var downloadPresentation: ModelDownloadPresentation

    var body: some View {
        let check = guideCheck
        Form {
            Section("Provider") {
                Picker("Provider", selection: Binding(
                    get: { presentation.providerSelection(active: application.aiProvider) },
                    set: { application.selectAIProvider($0, presentation: presentation) }
                )) {
                    ForEach(AIProvider.allCases.filter { $0 != .deepSeek }) { provider in
                        Text(InterfaceText.localizedResource(LocalizedStringResource(stringLiteral: provider.title), locale: locale)).tag(provider)
                    }
                }
                .pickerStyle(.menu)
                .tint(Color("ControlAccent"))

                Text(InterfaceText.localizedResource(application.aiProvider.subtitleResource, locale: locale))
                    .foregroundStyle(.secondary)

                if application.aiProvider.sendsPromptsOffDevice {
                    Label(
                        "Prompts and subject context may be sent to the selected provider.",
                        systemImage: "network"
                    )
                    .foregroundStyle(.secondary)
                    Text("An API key is required. Check the provider’s billing and limits before generating; a chat subscription does not guarantee API credit.")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
            }

            providerSettings

            Section("Paper quality") {
                ModelQualityAdviceView(provider: application.aiProvider, model: application.activeModelName)
            }

        }
        .formStyle(.grouped)
        .disabled(application.isRunning)
        .task(id: check?.id) {
            if let check { await finishLocalGuide(check) }
        }
        .onDisappear { clearLocalGuide() }
        .onChange(of: application.aiProvider) { _, _ in clearLocalGuide() }
        .onChange(of: application.ollamaURL) { _, _ in clearLocalGuide() }
        .onChange(of: application.isRunning) { _, running in
            if running { clearLocalGuide() }
        }
        .onChange(of: application.selectedModel) { _, _ in application.saveAISettings(presentation: application.settingsPresentation) }
        .onChange(of: application.openAIModel) { _, _ in application.saveAISettings(presentation: application.settingsPresentation) }
        .onChange(of: application.anthropicModel) { _, _ in application.saveAISettings(presentation: application.settingsPresentation) }
        .onChange(of: application.deepSeekModel) { _, _ in application.saveAISettings(presentation: application.settingsPresentation) }
        .onChange(of: application.appleModel) { _, _ in application.saveAISettings(presentation: application.settingsPresentation) }
    }

    private var guideOption: OllamaModelRecommendation {
        OllamaModelGuide.document.tiers.first { $0.model == (guideSelection ?? guideSuggestion) }
            ?? application.ollamaRecommendation
    }

    private var canDownloadSuggestedModel: Bool {
        application.canUseLocalModelGuide && !checkingLocalGuidance
            && localGuidance?.fittingModels.contains(guideOption.model) == true
    }

    private var checkingLocalGuidance: Bool { guideCheck != nil }

    private func checkLocalGuide(downloadModel: String? = nil) {
        guard !checkingLocalGuidance, application.canUseLocalModelGuide else { return }
        localGuidance = nil
        guideCheck = GuideCheck(downloadModel: downloadModel)
    }

    private func clearLocalGuide() {
        guideCheck = nil
        localGuidance = nil
        guideSuggestion = nil
        checkedLocalGuidance = false
        if let request = downloadPresentation.request, !request.selectAfterDownload {
            downloadPresentation.dismiss(id: request.id)
        }
    }

    private func finishLocalGuide(_ check: GuideCheck) async {
        guard !Task.isCancelled, guideCheck?.id == check.id else { return }
        let endpoint = application.ollamaURL
        defer {
            if guideCheck?.id == check.id { guideCheck = nil }
        }
        let result = try? await application.localModelGuidance()
        guard !Task.isCancelled, guideCheck?.id == check.id,
              application.canUseLocalModelGuide, application.ollamaURL == endpoint
        else { return }
        localGuidance = result
        checkedLocalGuidance = true
        if check.downloadModel == nil {
            guideSuggestion = result.flatMap {
                OllamaModelGuide.document.fittingModel(guidance: $0, installed: application.availableModels)
            }
        }
        if let reason = result?.reasonCode {
            let environment = application.distributionMode.rawValue
            Logger(subsystem: "com.jamesdurup.Keldin", category: "LocalModelReadiness")
                .notice("reason=\(reason.rawValue, privacy: .public) environment=\(environment, privacy: .public)")
        }
        if let model = check.downloadModel, guideOption.model == model,
           result?.fittingModels.contains(model) == true {
            downloadPresentation.present(application.requestPullModel(model: model))
        }
    }

    @ViewBuilder
    private var providerSettings: some View {
        switch application.aiProvider {
        case .ollama:
            Section("Local model") {
                if !application.canUseLocalModelGuide && OllamaModelGuide.isAvailable {
                    Text("The model guide checks the default local Ollama server only.")
                        .foregroundStyle(.secondary)
                } else if !OllamaModelGuide.isAvailable {
                    Text("The local model guide is unavailable.")
                        .foregroundStyle(.secondary)
                }
                Button("Check this Mac") {
                    checkLocalGuide()
                }
                .disabled(checkingLocalGuidance || !application.canUseLocalModelGuide)
                if checkingLocalGuidance {
                    ProgressView("Checking memory and disk space…")
                } else if checkedLocalGuidance {
                    if let localGuidance, let model = OllamaModelGuide.document.fittingModel(
                        selected: guideOption.model, guidance: localGuidance, installed: application.availableModels
                    ) {
                        if model != guideOption.model {
                            Text("The selected guide model does not fit the current estimate.")
                        }
                        LabeledContent("Estimated to fit now", value: model)
                        Text("This is a memory and disk estimate with parallel generation off. Paper quality is unverified.")
                            .foregroundStyle(.secondary)
                    } else {
                        Text(InterfaceText.localizedResource(
                            localGuidance?.unavailableResource ?? LocalModelGuidance.unverifiedResource,
                            locale: locale
                        ))
                        .fixedSize(horizontal: false, vertical: true)
                    }
                }
                if OllamaModelGuide.isAvailable {
                    Picker("Model guide option", selection: Binding(
                        get: { guideOption.model },
                        set: { guideSelection = $0 }
                    )) {
                        ForEach(OllamaModelGuide.document.tiers) { option in
                            let title = InterfaceText.localizedResource(option.titleResource, locale: locale)
                            Text("\(option.model) · \(String(localized: title))").tag(option.model)
                        }
                    }
                    Text(guideOption.downloadResource(locale: locale))
                        .font(.caption)
                        .foregroundStyle(.secondary)

                    Text(InterfaceText.localizedResource(guideOption.detailResource, locale: locale))
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }

                HStack {
                    if application.canUseLocalModelGuide && application.availableModels.contains(guideOption.model) {
                        Button("Use this model") {
                            application.selectedModel = guideOption.model
                        }
                        .disabled(application.selectedModel == guideOption.model)
                    } else if application.canUseLocalModelGuide && application.distributionMode.canManageOllama {
                        Button("Download this model…") {
                            checkLocalGuide(downloadModel: guideOption.model)
                        }
                            .disabled(!application.canRequestModelDownload || !canDownloadSuggestedModel)
                    }

                    Button("Open Model Guide") {
                        MainWindowRouting.navigate(.help(.choosingAModel), application: application) {
                            openWindow(id: MainWindowRouting.sceneID, value: $0)
                        }
                    }
                }

                if application.canUseLocalModelGuide,
                   !application.availableModels.contains(guideOption.model),
                   application.distributionMode.canManageOllama,
                   !checkingLocalGuidance,
                   !checkedLocalGuidance {
                    Text("Check this Mac before downloading a guide model.")
                        .foregroundStyle(.secondary)
                }

                Divider()

                Picker("Model", selection: $application.selectedModel) {
                    ForEach(application.ollamaModelOptions, id: \.self) { model in
                        if OllamaModelGuide.isAvailable,
                           OllamaModelGuide.document.tiers.contains(where: { $0.model == model }) {
                            Text("\(model) (from model guide)").tag(model)
                        } else {
                            Text(model).tag(model)
                        }
                    }
                }

                Toggle("Parallel Ollama generation", isOn: Binding(
                    get: { application.settingsStore.parallelLocalReviews },
                    set: { application.setParallelLocalReviews($0) }
                ))
                Text("For supported UK papers, work on two question groups at once. Ollama must allow two parallel requests. Leave this off to use less memory and enable compact mode for small models.")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                Link("Configure parallel requests in Ollama", destination: URL(string: "https://docs.ollama.com/faq")!)
                    .foregroundStyle(Color("ForegroundAccent"))

                if application.selectedModelIsRecommended {
                    Label("Model from the guide selected", systemImage: "memorychip")
                        .foregroundStyle(.primary)
                } else {
                    Label {
                        Text(InterfaceText.localizedResource(OllamaModelGuide.document.otherModelWarningResource, locale: locale))
                    } icon: {
                        Image(systemName: "exclamationmark.triangle.fill")
                    }
                    .foregroundStyle(.primary)
                    .fixedSize(horizontal: false, vertical: true)
                }

                HStack {
                    Button("Check Again") {
                        application.refreshOllama(presentation: application.settingsPresentation)
                    }
                        .disabled(application.isRefreshingOllama || application.isImportingPreviousData)
                    Spacer()
                    Text(InterfaceText.localizedResource(application.ollamaState.messageResource, locale: locale))
                        .foregroundStyle(.secondary)
                }

                if application.distributionMode.canManageOllama {
                    LabeledContent("Download model") {
                        HStack {
                            TextField("Model name", text: $application.modelToPull)
                                .frame(minWidth: 190)
                            Button("Download") {
                                downloadPresentation.present(application.requestPullModel())
                            }
                                .disabled(application.modelToPull.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || !application.canRequestModelDownload)
                        }
                    }
                } else {
                    Text("Models are managed in Ollama. Once a model is installed, choose Check Again.")
                        .foregroundStyle(.secondary)
                }
            }

        case .openAI:
            Section("OpenAI") {
                TextField("Model", text: $application.openAIModel)
                HostedModelCandidatesView(provider: .openAI, model: $application.openAIModel)
                ProviderKeyEditor(provider: .openAI)
            }

        case .anthropic:
            Section("Anthropic") {
                TextField("Model", text: $application.anthropicModel)
                HostedModelCandidatesView(provider: .anthropic, model: $application.anthropicModel)
                ProviderKeyEditor(provider: .anthropic)
            }

        case .deepSeek:
            EmptyView()

        case .apple:
            Section("Local models (MLX)") {
                if application.distributionMode == .appStore {
                    TextField("Hugging Face model ID", text: $application.appleModel)
                } else {
                    TextField("Model ID or path", text: $application.appleModel)
                }
                if application.appleModel == AppDefaults.appleModel,
                   let licence = URL(string: "https://huggingface.co/meta-llama/Llama-3.2-3B-Instruct/blob/main/LICENSE.txt") {
                    Link("Built with Llama · Llama 3.2", destination: licence)
                        .foregroundStyle(Color("ForegroundAccent"))
                }
                Toggle("Parallel MLX generation", isOn: Binding(
                    get: { application.settingsStore.parallelMLXGeneration },
                    set: { application.setParallelMLXGeneration($0) }
                ))
                Text("For supported UK papers, run up to two MLX tasks together with one model. Uses more memory; unsupported models run one task at a time.")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                if application.distributionMode == .appStore {
                    Text("Use a Hugging Face model ID such as owner/model. Keldin prepares models in its own storage. External model folders are not supported in the App Store version.")
                        .foregroundStyle(.secondary)
                } else {
                    Text("Use a Hugging Face model ID or the path to a model already on this Mac. Keldin offers guided setup before the first live generation with each model.")
                        .foregroundStyle(.secondary)
                }
                Text("Setup checks that a model can run, not paper quality. Generation stops if the model changes source data or fails answer and marking checks.")
                    .foregroundStyle(.secondary)
                Text("Checking a model's download size contacts Hugging Face. No prompts are sent. Model data is downloaded only after you confirm.")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
        case .appleIntelligence:
            Section("Apple Intelligence") {
                Text("Uses Apple's on-device system model. No external model download or API key is needed.")
                Button("Check availability") { application.refreshAppleIntelligenceAvailability() }
                    .disabled(application.isRefreshingAppleIntelligence || application.isImportingPreviousData)
                if application.isRefreshingAppleIntelligence { ProgressView().controlSize(.small) }
                else if application.appleIntelligenceAvailability.checked {
                    Label {
                        Text(InterfaceText.localizedResource(application.appleIntelligenceAvailability.available ? "Available on this Mac" : "Unavailable on this Mac", locale: locale))
                    } icon: {
                        Image(systemName: application.appleIntelligenceAvailability.available ? "checkmark.circle" : "exclamationmark.triangle")
                    }.foregroundStyle(.primary)
                }
                Text("Requires a compatible Mac, enabled Apple Intelligence and macOS 26.4 or later.")
                    .foregroundStyle(.secondary)
                Text("Availability depends on this Mac and System Settings. Paper quality has not been verified. Requests that exceed the system model's context stop without omitting content or switching providers.")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                if application.distributionMode.showsPlannedFeatures {
                    Label {
                        Text(InterfaceText.localizedResource(AppleCloudPlaceholder.title, locale: locale))
                    } icon: {
                        Image(systemName: "cloud").accessibilityHidden(true)
                    }
                    .foregroundStyle(.secondary)
                    Text(InterfaceText.localizedResource(AppleCloudPlaceholder.detail, locale: locale))
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .task {
                if !application.appleIntelligenceAvailability.checked { application.refreshAppleIntelligenceAvailability() }
            }
        }
    }
}

enum AppleCloudPlaceholder {
    static let title: LocalizedStringResource = "Apple cloud models (planned)"
    // Eligibility: https://developer.apple.com/private-cloud-compute/
    static let detail: LocalizedStringResource = "Not available in Keldin. Access requires Apple Developer Program membership, App Store Small Business Program enrolment, fewer than 2 million first-time app downloads and Apple's Private Cloud Compute entitlement."
}

private struct OutputSettingsTab: View {
    @EnvironmentObject private var application: ApplicationCoordinator

    var body: some View {
        Form {
            Section("Folder") {
                LabeledContent("Output") {
                    HStack {
                        Text(application.outputFolderDisplayPath)
                            .foregroundStyle(.secondary)
                            .lineLimit(1)
                            .truncationMode(.middle)
                        Button("Choose…") { application.chooseOutputFolder(presentation: application.settingsPresentation) }
                    }
                }
            }

            Section("Previous app data") {
                Button("Import previous app data…") {
                    application.importPreviousAppData(presentation: application.settingsPresentation)
                }
                    .disabled(!application.canImportPreviousData)
                if application.isImportingPreviousData {
                    ProgressView("Importing previous app data")
                        .controlSize(.small)
                }
                Text("Use this if your earlier papers or history were not imported automatically. Choose the former app's Application Support folder. You may need to choose your output folder again or re-enter API keys.")
                    .foregroundStyle(.secondary)
            }

            Section("Preview Mode") {
                Toggle(
                    "Create a layout preview",
                    isOn: Binding(
                        get: { application.dryRun },
                        set: { application.setDryRun($0, presentation: application.settingsPresentation) }
                    )
                )
                Text(
                    "Creates sample PDFs without contacting an AI provider. "
                    + "Preview questions are placeholders and are not release-ready."
                )
                    .foregroundStyle(.secondary)
            }

            Section("Notifications") {
                Toggle(
                    "Notify when generation starts and finishes",
                    isOn: Binding(
                        get: { application.notificationsEnabled },
                        set: { application.setNotificationsEnabled($0, presentation: application.settingsPresentation) }
                    )
                )
                Text("Keldin only sends notifications about work you start.")
                    .foregroundStyle(.secondary)
            }

            Section("History") {
                Stepper(
                    "Keep \(application.settingsStore.historyRetentionLimit) jobs",
                    value: Binding(
                        get: { application.settingsStore.historyRetentionLimit },
                        set: { application.setHistoryRetentionLimit($0, presentation: application.settingsPresentation) }
                    ),
                    in: 10 ... 500,
                    step: 10
                )
                .disabled(application.isImportingPreviousData)
                Text("History stores configuration and provenance. Generated PDFs remain in the folder you chose.")
                    .foregroundStyle(.secondary)
                if !application.recentDocumentStore.retentionFailureIDs.isEmpty {
                    Label("Some older history items couldn't be removed. They remain listed in History until cleanup succeeds.", systemImage: "exclamationmark.triangle")
                }
            }
        }
        .formStyle(.grouped)
        .disabled(application.isRunning)
    }
}

enum PrivacySettingsText {
    static let accounts: LocalizedStringResource = "Not required"

    static func hostedConsent(accepted: Bool) -> LocalizedStringResource {
        accepted ? "Accepted" : "Not accepted"
    }
}

private struct PrivacySettingsTab: View {
    @EnvironmentObject private var application: ApplicationCoordinator
    @Environment(\.locale) private var locale

    private var hostedProviders: [AIProvider] {
        AIProvider.allCases.filter { provider in
            provider.sendsPromptsOffDevice && (
                provider != .deepSeek || application.distributionMode.canGenerateFrenchNSI
                    || application.hasHostedAIConsent(for: provider) || application.canRemoveKey(for: provider)
            )
        }
    }

    var body: some View {
        Form {
            Section("Network access") {
                Toggle("Offline mode", isOn: Binding(
                    get: { application.offlineMode },
                    set: { application.setOfflineMode($0) }
                ))
                .disabled(!application.canChangeOfflineMode)
                if !application.canChangeOfflineMode {
                    Text("Wait for active tasks to finish before changing offline mode.")
                        .foregroundStyle(.secondary)
                }
                Text("Use previews, installed Ollama models and prepared Apple MLX models. Offline mode blocks hosted AI, remote servers, downloads and internet speed tests. Web links open separately in your browser.")
                    .foregroundStyle(.secondary)
            }

            RecoveryStorageSection()

            Section("Privacy") {
                LabeledContent("Distribution") {
                    Text(InterfaceText.localizedResource(application.distributionMode.titleResource, locale: locale))
                }
                LabeledContent("Accounts") {
                    Text(InterfaceText.localizedResource(PrivacySettingsText.accounts, locale: locale))
                }
                LabeledContent("API keys", value: "Keychain")
                ForEach(hostedProviders.filter { application.canRemoveKey(for: $0) }) { provider in
                    LabeledContent {
                        RemoveProviderKeyButton(provider: provider)
                    } label: {
                        Text(provider.title)
                    }
                }
                Link("Privacy Policy", destination: AppLinks.privacyPolicy)
                    .foregroundStyle(Color("ForegroundAccent"))
                Text("When online, hosted providers receive prompts only after you grant consent.")
                    .foregroundStyle(.secondary)
            }

            Section("Hosted AI consent") {
                ForEach(hostedProviders) { provider in
                    let accepted = application.hasHostedAIConsent(for: provider)
                    LabeledContent {
                        HStack {
                            Text(InterfaceText.localizedResource(PrivacySettingsText.hostedConsent(accepted: accepted), locale: locale))
                            if accepted {
                                Button("Withdraw Consent") {
                                    application.withdrawHostedAIConsent(for: provider)
                                }
                                .disabled(application.isRunning)
                            } else if provider == application.aiProvider,
                                      provider != .deepSeek || application.distributionMode.canGenerateFrenchNSI {
                                Button("Review Disclosure") {
                                    application.reviewHostedAIConsent(for: provider)
                                }
                                .disabled(application.isRunning || application.isImportingPreviousData)
                            }
                        }
                    } label: {
                        Text(provider.title)
                    }
                }
                Text("Cancel any running generation before withdrawing consent. This does not delete data already sent to a provider.")
                    .foregroundStyle(.secondary)
            }

            Section {
                Text("Unofficial practice material. Not affiliated with Pearson, Edexcel, AQA, or any exam board.")
                    .foregroundStyle(.secondary)
            }
        }
        .formStyle(.grouped)
    }
}

private struct RecoveryStorageSection: View {
    @EnvironmentObject private var application: ApplicationCoordinator
    @State private var confirmRemoval = false

    var body: some View {
        Section("Local data") {
            LabeledContent("History records", value: application.recentDocumentStore.records.count.formatted())
            if let summary = application.checkpointSummary {
                LabeledContent("Recovery files", value: summary.count.formatted())
                LabeledContent("Recovery storage", value: ByteCountFormatter.string(fromByteCount: summary.bytes, countStyle: .file))
                LabeledContent("Older than 30 days", value: summary.stale.formatted())
                if summary.removed > 0 {
                    LabeledContent("Removed", value: summary.removed.formatted())
                }
                if summary.incomplete {
                    Text("Some recovery folders could not be checked.").foregroundStyle(.secondary)
                }
            }
            HStack {
                Button("Refresh") { application.refreshCheckpoints() }
                Button("Remove old recovery files…", role: .destructive) {
                    confirmRemoval = true
                }
                .disabled(!application.canImportPreviousData || (application.checkpointSummary?.stale ?? 0) == 0)
                .confirmationDialog("Remove recovery files older than 30 days?", isPresented: $confirmRemoval) {
                    Button("Remove old files", role: .destructive) {
                        application.refreshCheckpoints(removeStale: true)
                    }
                } message: {
                    Text("You will lose the saved progress for these interrupted runs. This cannot be undone.")
                }
            }
            .disabled(application.checkingCheckpoints || application.isImportingPreviousData)
            Toggle("Remove old recovery files at launch", isOn: Binding(
                get: { application.cleanOldCheckpoints },
                set: { application.setCleanOldCheckpoints($0) }
            ))
            Text("Recovery files may contain unfinished questions and answers. Cleanup skips active or unverified files and keeps your PDFs, history, models and API keys.")
                .foregroundStyle(.secondary)
        }
        .onAppear { application.refreshCheckpoints() }
    }
}
