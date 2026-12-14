import SwiftUI
import UniformTypeIdentifiers

struct PracticeItemEditor: View {
    @Environment(\.dismiss) private var dismiss
    @State var item: PracticeItem
    let existing: [PracticeItem]
    let save: (PracticeItem) -> Void

    var body: some View {
        VStack {
            Form {
                Section("Question") {
                    TextField("Prompt", text: $item.prompt, axis: .vertical).lineLimit(3...7)
                    Picker("Answer type", selection: $item.response) {
                        Text("Number").tag(PracticeItem.Response.number)
                        Text("Exact text").tag(PracticeItem.Response.text)
                        Text("Option letter").tag(PracticeItem.Response.choice)
                    }
                    TextField("Answer", text: $item.answer)
                }
                Section("Review") {
                    TextField("Hint", text: $item.hint, axis: .vertical).lineLimit(1...3)
                    TextField("Worked solution", text: $item.solution, axis: .vertical).lineLimit(2...5)
                }
            }
            .formStyle(.grouped)
            HStack {
                Text("Edited questions stay fixed across variants.").font(.caption).foregroundStyle(.secondary)
                Spacer()
                Button("Cancel") { dismiss() }.keyboardShortcut(.cancelAction)
                Button("Save") {
                    item.locked = true
                    item.topic = "Teacher question"
                    save(item)
                    dismiss()
                }
                .keyboardShortcut(.defaultAction)
                .disabled(!item.isValid || existing.contains { $0.id != item.id && $0.fingerprint == item.fingerprint })
            }
            .padding()
        }
        .frame(width: 545, height: 465)
    }
}

struct PracticeSourceView: View {
    @Environment(\.dismiss) private var dismiss
    @State private var passage = ""
    @State private var term = ""
    @State private var pages = [String]()
    @State private var page = 0
    @State private var busy = false
    @State private var errorText: String?
    let existing: [PracticeItem]
    let save: (PracticeItem) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 15) {
            Text("Missing term").font(.title2.bold())
            Text("Paste a passage or choose a PDF. Only the passage you keep appears in the exercise and the teacher files. Processing stays on this Mac.")
                .fixedSize(horizontal: false, vertical: true)
            HStack {
                Button("Choose PDF…") {
                    let panel = NSOpenPanel()
                    panel.allowedContentTypes = [.pdf]
                    guard panel.runModal() == .OK, let url = panel.url else { return }
                    busy = true
                    errorText = nil
                    Task {
                        defer { busy = false }
                        do {
                            pages = try await Task.detached(priority: .userInitiated) { try PracticeFiles.readPages(url) }.value
                            page = pages.firstIndex(where: { !$0.isEmpty }) ?? 0
                            passage = pages[page]
                        } catch { errorText = error.localizedDescription }
                    }
                }
                if !pages.isEmpty {
                    Picker("Page", selection: $page) {
                        ForEach(pages.indices, id: \.self) { Text(String($0 + 1)).tag($0) }
                    }
                    .frame(width: 130)
                    .onChange(of: page) { _, selected in passage = pages[selected] }
                }
                Spacer()
                if busy { ProgressView().controlSize(.small) }
                Text("\(passage.count) characters").foregroundStyle(.secondary)
            }
            if let errorText { Text(verbatim: errorText).foregroundStyle(.red) }
            TextEditor(text: $passage).font(.body).frame(minHeight: 125).accessibilityLabel("Passage")
            TextField("Term to hide", text: $term)
            let item = try? PracticeItem.gapFill(passage: passage, term: term)
            ScrollView {
                if let item { Text(verbatim: item.prompt).frame(maxWidth: .infinity, alignment: .leading) }
                else { Text("Keep 12 to 520 characters and enter a complete term that occurs once.").foregroundStyle(.secondary) }
            }.frame(height: 110)
            HStack {
                Spacer()
                Button("Cancel") { dismiss() }.keyboardShortcut(.cancelAction)
                Button("Add question") {
                    if let item { save(item); dismiss() }
                }
                .disabled(item == nil || existing.contains { $0.fingerprint == item?.fingerprint })
                .keyboardShortcut(.defaultAction)
            }
        }
        .padding(22)
        .disabled(busy)
        .frame(width: 565, height: 545)
    }
}
