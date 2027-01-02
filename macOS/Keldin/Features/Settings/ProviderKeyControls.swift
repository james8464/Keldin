import SwiftUI

struct ProviderKeyEditor: View {
    @EnvironmentObject private var application: ApplicationCoordinator
    let provider: AIProvider
    @State private var draft = ""

    var body: some View {
        HStack {
            SecureField("API key", text: $draft)
                .onDisappear { draft = "" }
            Button("Save Key") {
                if application.updateHostedKey(draft, for: provider) { draft = "" }
            }
            .disabled(draft.isEmpty || application.isImportingPreviousData)
        }
        if let message = application.providerKeyFailure(for: provider) {
            Label(message, systemImage: "exclamationmark.triangle")
        } else if application.canRemoveKey(for: provider) {
            Label("Key saved in Keychain. Manage saved keys in Privacy settings.", systemImage: "checkmark.circle")
                .foregroundStyle(.secondary)
        }
    }
}

struct RemoveProviderKeyButton: View {
    @EnvironmentObject private var application: ApplicationCoordinator
    let provider: AIProvider
    @State private var confirming = false

    var body: some View {
        Button("Remove Key") { confirming = true }
            .disabled(application.isRunning || application.isImportingPreviousData)
            .confirmationDialog("Remove this API key from Keychain?", isPresented: $confirming) {
                Button("Remove Key", role: .destructive) {
                    _ = application.updateHostedKey(nil, for: provider)
                }
            } message: {
                Text(provider.title)
            }
    }
}
