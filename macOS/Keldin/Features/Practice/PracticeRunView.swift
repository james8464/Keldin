import Combine
import SwiftUI

struct PracticeAttempt {
    let paper: PracticeSet
    let deadline: Date?
    var answers: [String]
    private(set) var results: [Bool]?

    init(paper: PracticeSet, timed: Bool, now: Date = Date()) {
        self.paper = paper
        deadline = timed ? now.addingTimeInterval(Double(paper.minutes * 60)) : nil
        answers = Array(repeating: "", count: paper.items.count)
    }

    mutating func enter(_ answer: String, at index: Int, now: Date) {
        guard results == nil, answers.indices.contains(index), deadline.map({ now < $0 }) ?? true else { return }
        answers[index] = String(answer.prefix(100))
    }

    mutating func submit() -> [Bool]? {
        guard results == nil, let marks = try? paper.mark(answers) else { return nil }
        results = marks
        return marks
    }

    var missed: PracticeSet? {
        guard let results, results.contains(false) else { return nil }
        var retry = paper
        retry.items = paper.items.indices.filter { !results[$0] }.map { paper.items[$0] }
        return retry
    }
}

struct PracticeRunView: View {
    @Environment(\.dismiss) private var dismiss
    @State private var run: PracticeAttempt
    @State private var index = 0
    @State private var hint = false
    @State private var now = Date()
    @State private var confirmExit = false
    @State private var confirmSubmit = false
    @FocusState private var typing: Bool
    let record: (PracticeSet, [Bool]) -> Void
    private let ticks = Timer.publish(every: 1, on: .main, in: .common).autoconnect()

    init(paper: PracticeSet, timed: Bool, record: @escaping (PracticeSet, [Bool]) -> Void) {
        _run = State(initialValue: PracticeAttempt(paper: paper, timed: timed))
        self.record = record
    }

    private func submit() {
        if let marks = run.submit() { record(run.paper, marks) }
    }

    var body: some View {
        VStack(spacing: 17) {
            HStack {
                if let results = run.results {
                    Text("Score \(results.filter { $0 }.count) / \(results.count)").font(.title2.bold())
                } else {
                    Text("Question \(index + 1) of \(run.paper.items.count)").font(.title2.bold())
                    if let deadline = run.deadline {
                        let remaining = max(0, Int(ceil(deadline.timeIntervalSince(now))))
                        Text(verbatim: String(format: "%02d:%02d", remaining / 60, remaining % 60))
                            .font(.title3.monospacedDigit()).foregroundStyle(remaining < 60 ? Color.red : Color.primary)
                    }
                }
                Spacer()
                Button("Close") {
                    if run.results != nil { dismiss() } else { confirmExit = true }
                }.keyboardShortcut(.cancelAction)
            }
            Divider()
            if let results = run.results {
                review(results)
            } else {
                attempt
            }
        }
        .padding(22)
        .frame(width: 675, height: 495)
        .interactiveDismissDisabled(run.results == nil)
        .onReceive(ticks) { date in
            guard let deadline = run.deadline, run.results == nil else { return }
            now = date
            if date >= deadline {
                confirmExit = false
                confirmSubmit = false
                submit()
            }
        }
        .confirmationDialog("Discard this attempt?", isPresented: $confirmExit) {
            Button("Discard", role: .destructive) { dismiss() }
        }
        .confirmationDialog("Submit your answers now?", isPresented: $confirmSubmit) {
            Button("Submit") { submit() }
        }
    }

    private var attempt: some View {
        let item = run.paper.items[index]
        return VStack(alignment: .leading, spacing: 15) {
            ProgressView(value: Double(run.answers.filter { !$0.isEmpty }.count), total: Double(run.answers.count))
            ScrollView {
                VStack(alignment: .leading, spacing: 18) {
                    Text(verbatim: item.prompt).font(.title3).textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading)
                    if run.deadline == nil && !item.hint.isEmpty {
                        DisclosureGroup("Hint", isExpanded: $hint) { Text(verbatim: item.hint).padding(.top, 5) }
                    }
                }
            }
            if item.response == .number { Text("Enter a number without units.").foregroundStyle(.secondary) }
            if item.response == .choice { Text("Enter A, B, C or D.").foregroundStyle(.secondary) }
            TextField("Your answer", text: Binding(get: { run.answers[index] }, set: {
                run.enter($0, at: index, now: Date())
            }))
            .focused($typing)
            .textFieldStyle(.roundedBorder)
            .controlSize(.large)
            .onSubmit { if index < run.answers.count - 1 { index += 1 } else { confirmSubmit = true } }
            .onAppear { typing = true }
            HStack {
                Button("Back") { index -= 1 }.disabled(index == 0)
                Picker("Question", selection: $index) {
                    ForEach(run.answers.indices, id: \.self) { i in
                        Text(verbatim: "\(i + 1)  \(run.answers[i].isEmpty ? "○" : "✓")").tag(i)
                    }
                }.fixedSize()
                Button("Next") { index += 1 }.disabled(index == run.answers.count - 1)
                Spacer()
                Button("Submit") { confirmSubmit = true }.buttonStyle(.borderedProminent)
            }
        }
        .onChange(of: index) { _, _ in hint = false; typing = true }
    }

    private func review(_ results: [Bool]) -> some View {
        VStack {
            List(run.paper.items.indices, id: \.self) { i in
                let item = run.paper.items[i]
                VStack(alignment: .leading, spacing: 7) {
                    Label {
                        Text(verbatim: "\(i + 1)   \(item.prompt)").font(.headline)
                    } icon: {
                        Image(systemName: results[i] ? "checkmark.circle.fill" : "xmark.circle.fill")
                            .foregroundStyle(results[i] ? Color.green : Color.red)
                            .accessibilityLabel(results[i] ? Text("Correct") : Text("Incorrect"))
                    }
                    if !results[i] { Text("Your answer  \(run.answers[i])").foregroundStyle(.secondary) }
                    Text("Answer  \(item.answer)").bold()
                    Text(verbatim: item.solution).textSelection(.enabled)
                }
                .padding(.vertical, 7)
            }
            HStack {
                Spacer()
                if let retry = run.missed {
                    Button("Study missed questions") {
                        index = 0
                        hint = false
                        run = PracticeAttempt(paper: retry, timed: false)
                    }
                }
                Button("Finish") { dismiss() }.keyboardShortcut(.defaultAction)
            }
        }
    }
}
