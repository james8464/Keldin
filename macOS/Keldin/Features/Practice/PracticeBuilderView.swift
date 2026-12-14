import SwiftUI
import UniformTypeIdentifiers

struct PracticeBuilderView: View {
    @Environment(\.dismiss) private var dismiss
    @AppStorage("practice.saveProgress") private var saveProgress = false
    @AppStorage("practice.progress") private var progressData = Data()
    @State private var selected: Set<PracticeTopic>
    @State private var level = PracticeLevel.standard
    @State private var count = 10
    @State private var minutes = 15
    @State private var copies = 1
    @State private var form: PracticeSet
    @State private var edit: PracticeItem?
    @State private var source = false
    @State private var session: Session?
    @State private var message: String?
    @State private var confirmReset = false
    @State private var busy = false
    let board: ExamBoardOption
    let topics: [PracticeTopic]
    let package: URL?

    private struct Session: Identifiable {
        let id = UUID()
        let timed: Bool
    }

    init(board: ExamBoardOption, package: URL? = nil) {
        self.board = board
        self.package = package
        let topics = PracticeTopic.subjects(for: board.backendSubject ?? "")
        self.topics = topics
        _selected = State(initialValue: Set(topics))
        _form = State(initialValue: PracticeSet(board: board.id, level: .standard, minutes: 15, items: []))
    }

    private var title: String { "\(board.subjectTitle) · \(board.shortTitle)" }
    private var progress: PracticeProgress {
        guard saveProgress else { return PracticeProgress() }
        return (try? JSONDecoder().decode(PracticeProgress.self, from: progressData)) ?? PracticeProgress()
    }
    private var due: [PracticeTopic] {
        let stats = progress.topics
        return topics.filter { (stats[$0.rawValue]?.due ?? .distantFuture) <= Date() }
    }

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                VStack(alignment: .leading, spacing: 3) {
                    Text("Practice builder").font(.title2.bold())
                    Text(verbatim: title).foregroundStyle(.secondary)
                }
                Spacer()
                Button("Open form…") { openForm() }
                Button("Close") { dismiss() }.keyboardShortcut(.cancelAction)
            }
            .padding()
            Divider()
            HStack(spacing: 0) {
                settings.frame(width: 290)
                Divider()
                editor
            }
            Divider()
            HStack {
                Menu("Classroom") {
                    Button("Export practice pack…") { export() }
                    Button("Mark answer sheet…") { markSheet() }
                }
                .fixedSize()
                .disabled(form.items.isEmpty)
                Stepper("Forms \(copies)", value: $copies, in: 1...6)
                    .fixedSize().disabled(!form.items.contains { !$0.locked })
                Spacer()
                if busy { ProgressView().controlSize(.small) }
                Button("Study") { session = Session(timed: false) }
                    .disabled(form.items.isEmpty)
                Button("Timed practice") { session = Session(timed: true) }
                    .buttonStyle(.borderedProminent).disabled(form.items.isEmpty)
            }
            .padding()
        }
        .frame(minWidth: 775, idealWidth: 900, minHeight: 535, idealHeight: 665)
        .disabled(busy)
        .interactiveDismissDisabled(busy)
        .sheet(item: $edit) { item in
            PracticeItemEditor(item: item, existing: form.items) { update($0) }
        }
        .sheet(isPresented: $source) {
            PracticeSourceView(existing: form.items) { update($0) }
        }
        .sheet(item: $session) { current in
            PracticeRunView(paper: form, timed: current.timed) { paper, results in
                guard saveProgress else { return }
                var history = progress
                history.record(paper, results: results, at: Date())
                progressData = (try? JSONEncoder().encode(history)) ?? progressData
            }
        }
        .confirmationDialog("Replace the current practice set, including locked questions?", isPresented: $confirmReset) {
            Button("Replace set", role: .destructive) { build() }
        }
        .alert("Practice builder", isPresented: Binding(get: { message != nil }, set: { if !$0 { message = nil } })) {
            Button("OK") { message = nil }
        } message: { Text(verbatim: message ?? "") }
        .onChange(of: form.items.contains(where: { !$0.locked })) { _, editable in
            if !editable { copies = 1 }
        }
    }

    private var settings: some View {
        Form {
            if !topics.isEmpty {
                Section("Topics") {
                    let stats = progress.topics
                    ForEach(topics, id: \.self) { topic in
                        Toggle(isOn: Binding(get: { selected.contains(topic) }, set: { on in
                            if on { selected.insert(topic) } else { selected.remove(topic) }
                        })) {
                            Text(verbatim: topic.rawValue)
                            if let score = stats[topic.rawValue] {
                                Text("\(score.correct)/\(score.attempts) · Review \(score.due, format: .dateTime.day().month())")
                                    .font(.caption).foregroundStyle(.secondary)
                            }
                        }
                        .toggleStyle(.checkbox)
                    }
                    if !due.isEmpty {
                        Button("Select due topics") { selected = Set(due) }
                    }
                }
                Section("New set") {
                    Picker("Level", selection: $level) {
                        ForEach(PracticeLevel.allCases, id: \.self) { Text(LocalizedStringKey($0.rawValue)).tag($0) }
                    }
                    Stepper("Questions \(count)", value: $count, in: 1...30)
                    Button("Build set") {
                        if form.items.contains(where: \.locked) { confirmReset = true } else { build() }
                    }
                    .disabled(selected.isEmpty || count < selected.count)
                }
            }
            if let package, let subject = board.backendSubject {
                Section {
                    Button("Add choices from last paper") {
                        busy = true
                        Task {
                            defer { busy = false }
                            do {
                                let questions = try await Task.detached(priority: .userInitiated) {
                                    try PracticeQuestionImport.questions(PracticeFiles.read(package, maxBytes: 8_000_000), subject: subject)
                                }.value
                                let known = Set(form.items.map(\.fingerprint))
                                let additions = questions.filter { !known.contains($0.fingerprint) }
                                guard !additions.isEmpty else { throw PracticeIssue.noChoices }
                                form.items.append(contentsOf: additions.prefix(60 - form.items.count))
                            } catch { message = error.localizedDescription }
                        }
                    }
                    .disabled(form.items.count == 60)
                } footer: {
                    Text("Adds standalone questions only. Check preview content and answers before use.")
                }
            }
            Section {
                Toggle("Remember progress", isOn: $saveProgress)
                if !progressData.isEmpty {
                    Button("Clear practice history", role: .destructive) { progressData = Data() }
                }
            } footer: {
                Text("Keep topic scores, review dates and recent question hashes on this Mac. Answers are never saved.")
            }
        }
        .formStyle(.grouped)
    }

    private var editor: some View {
        VStack(spacing: 0) {
            HStack {
                Text("\(form.items.count) marks").bold()
                if !form.items.isEmpty { Text(verbatim: form.formID).font(.caption.monospaced()).textSelection(.enabled) }
                Spacer()
                Stepper("\(form.minutes) min", value: $form.minutes, in: 1...180).fixedSize()
            }
            .padding()
            Divider()
            if form.items.isEmpty {
                ContentUnavailableView {
                    Label("Build a practice set", systemImage: "list.bullet.clipboard")
                } description: {
                    Text("Build short one-mark exercises or add your own. Practice sets are independent of the full exam format.")
                }
            } else {
                List {
                    ForEach(Array(form.items.enumerated()), id: \.element.id) { index, item in
                        VStack(alignment: .leading, spacing: 7) {
                            HStack {
                                Text(verbatim: "\(index + 1)   \(item.topic)").font(.headline)
                                Spacer()
                                if PracticeTopic(rawValue: item.topic) != nil {
                                    Button(item.locked ? "Unlock" : "Lock", systemImage: item.locked ? "lock.fill" : "lock.open") {
                                        form.items[index].locked.toggle()
                                    }
                                    Button("Replace", systemImage: "arrow.triangle.2.circlepath") { replace(item.id) }
                                        .disabled(item.locked)
                                }
                                Button("Edit", systemImage: "pencil") { edit = item }
                                Button("Remove", systemImage: "minus.circle", role: .destructive) { form.items.remove(at: index) }
                            }
                            .buttonStyle(.borderless)
                            .labelStyle(.iconOnly)
                            Text(verbatim: item.prompt).fixedSize(horizontal: false, vertical: true)
                        }
                        .padding(.vertical, 7)
                    }
                    .onMove { from, to in form.items.move(fromOffsets: from, toOffset: to) }
                }
            }
            Divider()
            HStack {
                Button("Add question") {
                    edit = PracticeItem(topic: "Teacher question", prompt: "", answer: "", hint: "", solution: "", response: .text, locked: true)
                }
                .disabled(form.items.count >= 60)
                Button("From a source…") { source = true }.disabled(form.items.count >= 60)
                Spacer()
                Button("New variant") { replace(nil) }.disabled(!form.items.contains { !$0.locked })
            }
            .padding()
        }
    }

    private func build() {
        do {
            form = try PracticeSet.build(board: board.id, topics: topics.filter { selected.contains($0) }, level: level,
                                         count: count, minutes: form.minutes, avoiding: Set(progress.recent))
        } catch { message = error.localizedDescription }
    }

    private func replace(_ id: UUID?) {
        do { form = try form.variant(replacing: id, avoiding: Set(progress.recent)) }
        catch { message = error.localizedDescription }
    }

    private func update(_ item: PracticeItem) {
        var proposal = form
        if let index = form.items.firstIndex(where: { $0.id == item.id }) {
            var changed = item
            changed.id = UUID()
            proposal.items[index] = changed
        } else {
            proposal.items.append(item)
        }
        if proposal.valid { form = proposal } else { message = PracticeIssue.invalid.localizedDescription }
    }

    private func openForm() {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.json]
        guard panel.runModal() == .OK, let url = panel.url else { return }
        do {
            form = try PracticeFiles.openForm(url, board: board.id)
            level = form.level
            copies = 1
        } catch { message = error.localizedDescription }
    }

    private func markSheet() {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.tabSeparatedText]
        guard panel.runModal() == .OK, let url = panel.url else { return }
        do {
            let raw = try PracticeFiles.read(url, maxBytes: 1_000_000)
            guard let text = String(data: raw, encoding: .utf8) else { throw PracticeIssue.batch }
            let scores = try form.markClass(text)
            let save = NSSavePanel()
            save.nameFieldStringValue = "Results \(form.formID).tsv"
            save.allowedContentTypes = [.tabSeparatedText]
            guard save.runModal() == .OK, let destination = save.url else { return }
            try scores.write(to: destination, atomically: true, encoding: .utf8)
        } catch { message = error.localizedDescription }
    }

    private func export() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.canCreateDirectories = true
        guard panel.runModal() == .OK, let directory = panel.url else { return }
        let current = form, caption = title, number = copies, avoid = Set(progress.recent)
        busy = true
        Task {
            defer { busy = false }
            do {
                let folder = try await Task.detached(priority: .userInitiated) {
                    var pack = [current]
                    var seen = avoid
                    for _ in 1..<number {
                        let next = try current.variant(avoiding: seen)
                        seen.formUnion(next.items.map(\.fingerprint))
                        pack.append(next)
                    }
                    return try PracticeFiles.export(pack, title: caption, to: directory)
                }.value
                NSWorkspace.shared.activateFileViewerSelecting([folder])
            } catch { message = error.localizedDescription }
        }
    }
}
