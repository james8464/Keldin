import Combine
import SwiftUI

struct PracticeAttempt {
    let paper: PracticeSet
    let deadline: Date?
    enum Review: Hashable { case all, missed, flagged, unanswered }

    private(set) var answers: [String]
    private(set) var flagged = Set<Int>()
    private(set) var results: [Bool]?

    init(paper: PracticeSet, timed: Bool, now: Date = Date()) {
        self.paper = paper
        deadline = timed ? now.addingTimeInterval(Double(paper.minutes * 60)) : nil
        answers = Array(repeating: "", count: paper.items.count)
    }

    private func canEdit(_ index: Int, now: Date) -> Bool {
        results == nil && answers.indices.contains(index) && (deadline.map { now < $0 } ?? true)
    }

    mutating func flag(_ value: Bool, at index: Int, now: Date) {
        guard canEdit(index, now: now) else { return }
        if value { flagged.insert(index) } else { flagged.remove(index) }
    }

    func isBlank(_ index: Int) -> Bool {
        answers[index].allSatisfy(\.isWhitespace)
    }

    func indices(_ scope: Review) -> [Int] {
        switch scope {
        case .all: Array(answers.indices)
        case .unanswered: answers.indices.filter(isBlank)
        case .flagged: flagged.sorted()
        case .missed: answers.indices.filter { results?[$0] == false }
        }
    }

    // Wrap once, skipping the current question even if it's the only match.
    func next(_ scope: Review, after current: Int) -> Int? {
        let matches = indices(scope).filter { $0 != current }
        return matches.first { $0 > current } ?? matches.first
    }

    mutating func enter(_ answer: String, at index: Int, now: Date) {
        guard canEdit(index, now: now) else { return }
        answers[index] = String(answer.prefix(100))
    }

    mutating func submit() -> [Bool]? {
        guard results == nil, let marks = try? paper.mark(answers) else { return nil }
        results = marks
        return marks
    }

    func retry(_ scope: Review) -> PracticeSet? {
        guard results != nil else { return nil }
        let selected = indices(scope)
        guard !selected.isEmpty else { return nil }
        var retry = paper
        retry.items = selected.map { paper.items[$0] }
        return retry
    }

    var missed: PracticeSet? { retry(.missed) }
}

struct PracticeRunView: View {
    @Environment(\.dismiss) private var dismiss
    @State private var run: PracticeAttempt
    @State private var index = 0
    @State private var hint = false
    @State private var scope = PracticeAttempt.Review.all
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
        } message: {
            Text("Unanswered questions · \(run.indices(.unanswered).count). You cannot change these answers after submission.")
        }
    }

    private var navigation: some View {
        let blank = run.indices(.unanswered).count
        let nextBlank = run.next(.unanswered, after: index)
        let nextFlag = run.next(.flagged, after: index)
        let flagged = run.flagged.contains(index)
        return HStack {
            Toggle(isOn: Binding(get: { run.flagged.contains(index) }, set: {
                run.flag($0, at: index, now: Date())
            })) {
                Label("Flag for review", systemImage: flagged ? "flag.fill" : "flag")
            }
            .toggleStyle(.button)
            Spacer()
            Button("Next blank · \(blank)") {
                if let nextBlank { index = nextBlank }
            }.disabled(nextBlank == nil)
            Button("Next flag · \(run.flagged.count)") {
                if let nextFlag { index = nextFlag }
            }.disabled(nextFlag == nil)
        }
    }

    private var attempt: some View {
        let item = run.paper.items[index]
        return VStack(alignment: .leading, spacing: 15) {
            ProgressView(value: Double(run.answers.count - run.indices(.unanswered).count), total: Double(run.answers.count))
            navigation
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
                        let status = run.isBlank(i) ? "○" : "✓"
                        Text(verbatim: "\(i + 1)  \(status)\(run.flagged.contains(i) ? " ⚑" : "")").tag(i)
                    }
                }.fixedSize()
                Button("Next") { index += 1 }.disabled(index == run.answers.count - 1)
                Spacer()
                Button("Submit") { confirmSubmit = true }.nativePrimaryActionStyle()
            }
        }
        .onChange(of: index) { _, _ in hint = false; typing = true }
    }

    private func review(_ results: [Bool]) -> some View {
        let missed = run.indices(.missed).count
        let blanks = run.indices(.unanswered).count
        return VStack {
            Picker("Review questions", selection: $scope) {
                Text("All · \(results.count)").tag(PracticeAttempt.Review.all)
                if missed > 0 { Text("Missed · \(missed)").tag(PracticeAttempt.Review.missed) }
                if blanks > 0 { Text("Blank · \(blanks)").tag(PracticeAttempt.Review.unanswered) }
                if !run.flagged.isEmpty { Text("Flagged · \(run.flagged.count)").tag(PracticeAttempt.Review.flagged) }
            }
            .pickerStyle(.segmented)
            .tint(Color("ControlAccent"))
            List(run.indices(scope), id: \.self) { i in
                let item = run.paper.items[i]
                VStack(alignment: .leading, spacing: 7) {
                    Label {
                        Text(verbatim: "\(i + 1)   \(item.prompt)").font(.headline)
                    } icon: {
                        Image(systemName: results[i] ? "checkmark.circle.fill" : "xmark.circle.fill")
                            .foregroundStyle(results[i] ? Color.green : Color.red)
                            .accessibilityLabel(results[i] ? Text("Correct") : Text("Incorrect"))
                    }
                    if run.flagged.contains(i) { Label("Flagged", systemImage: "flag.fill") }
                    if run.isBlank(i) {
                        Text("Unanswered").foregroundStyle(.secondary)
                    } else if !results[i] {
                        Text("Your answer  \(run.answers[i])").foregroundStyle(.secondary)
                    }
                    Text("Answer  \(item.answer)").bold()
                    Text(verbatim: item.solution).textSelection(.enabled)
                }
                .padding(.vertical, 7)
            }
            HStack {
                Spacer()
                if scope == .all, let retry = run.missed {
                    Button("Study missed questions") { study(retry) }
                } else if scope != .all, let retry = run.retry(scope) {
                    Button("Study these questions") { study(retry) }
                }
                Button("Finish") { dismiss() }.keyboardShortcut(.defaultAction)
            }
        }
    }

    private func study(_ paper: PracticeSet) {
        index = 0
        hint = false
        scope = .all
        run = PracticeAttempt(paper: paper, timed: false)
    }
}
