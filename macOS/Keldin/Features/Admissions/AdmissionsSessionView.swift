import SwiftUI

struct AdmissionsSessionView: View {
    @Environment(\.dismiss) private var dismiss
    @State var session: AdmissionsSession
    @State private var now = Date()
    @State private var confirmSubmit = false
    @State private var confirmExit = false
    @State private var revisionFailed = false

    var body: some View {
        VStack(spacing: 0) {
            header.padding()
            Divider()
            switch session.phase {
            case .answering:
                question
                Divider()
                navigation.padding()
            case .betweenModules:
                intermission
            case .review:
                review
            }
        }
        .frame(minWidth: 620, idealWidth: 790, minHeight: 450, idealHeight: 600)
        .interactiveDismissDisabled(session.phase != .review)
        .task(id: session.deadline) {
            guard session.deadline != nil else { return }
            while !Task.isCancelled {
                now = Date()
                session.expire(at: now)
                if session.phase != .answering { confirmSubmit = false }
                do { try await Task.sleep(for: .seconds(1)) } catch { return }
            }
        }
        .alert("Leave practice?", isPresented: $confirmExit) {
            Button("Leave", role: .destructive) { dismiss() }
            Button("Cancel", role: .cancel) {}
        } message: { Text("Your answers will be discarded.") }
        .alert("Submit your answers?", isPresented: $confirmSubmit) {
            Button("Submit") { session.submit() }
            Button("Cancel", role: .cancel) {}
        } message: {
            let blanks = session.currentSet.filter { $0.response.isEmpty }.count
            Text("Unanswered questions · \(blanks). You cannot change these answers after submission.")
        }
        .alert("This practice form could not be loaded.", isPresented: $revisionFailed) {}
    }

    private var header: some View {
        HStack(spacing: 16) {
            VStack(alignment: .leading, spacing: 4) {
                Text(verbatim: "\(session.paper.exam.rawValue) · \(session.paper.form)").font(.headline)
                switch session.phase {
                case .answering:
                    Text(verbatim: session.current.module).foregroundStyle(.secondary)
                case .betweenModules:
                    Text("Module complete").foregroundStyle(.secondary)
                case .review:
                    Text("Results and worked answers").foregroundStyle(.secondary)
                }
            }
            Spacer()
            if let seconds = session.secondsRemaining(at: now) {
                if session.phase == .betweenModules { Text("Optional break") }
                Label {
                    Text(verbatim: String(format: "%02d:%02d", seconds / 60, seconds % 60))
                        .monospacedDigit().font(.title3.bold())
                        .accessibilityLabel(Text("\(seconds) seconds remaining"))
                } icon: { Image(systemName: "timer") }
            }
            if session.phase == .review {
                Button("Done") { dismiss() }
            } else {
                Button("Leave practice") { confirmExit = true }
            }
        }
    }

    private var question: some View {
        let attempt = session.current
        return ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                HStack {
                    Text("Question \(session.index + 1) of \(session.currentSet.count)").font(.headline)
                    Spacer()
                    Toggle(isOn: Binding(get: { attempt.flagged }, set: { _ in session.flag() })) {
                        Label("Flag for review", systemImage: attempt.flagged ? "flag.fill" : "flag")
                    }
                    .toggleStyle(.button)
                }
                ProgressView(value: Double(session.index + 1), total: Double(session.currentSet.count))
                if attempt.section == .math {
                    DisclosureGroup("Math reference") {
                        Grid(alignment: .leading, horizontalSpacing: 20, verticalSpacing: 6) {
                            ForEach(AdmissionsPDF.mathReferenceRows, id: \.0) { name, formula in
                                GridRow {
                                    Text(verbatim: name).bold()
                                    Text(verbatim: formula)
                                }
                            }
                        }
                        .padding(.vertical, 8)
                    }
                }
                Text(verbatim: attempt.item.stem)
                    .font(.system(.title3, design: .serif))
                    .lineSpacing(4)
                    .textSelection(.enabled)
                if attempt.item.choices.isEmpty {
                    TextField("Numerical answer", text: Binding(
                        get: { session.current.response }, set: { session.answer($0) }
                    ))
                    .textFieldStyle(.roundedBorder)
                    if !attempt.response.isEmpty && !AdmissionsItem.validNumber(attempt.response) {
                        Text("Use a number or fraction, for example 0.6 or 3/5.").foregroundStyle(.secondary)
                    }
                } else {
                    ForEach(attempt.item.choices.indices, id: \.self) { position in
                        let letter = String(Array("ABCDEFGH")[position])
                        let selected = attempt.response == letter
                        Button {
                            session.answer(letter)
                        } label: {
                            HStack(alignment: .firstTextBaseline, spacing: 12) {
                                Image(systemName: selected ? "checkmark.circle.fill" : "circle")
                                    .foregroundStyle(selected ? Color("ForegroundAccent") : Color.secondary)
                                    .accessibilityHidden(true)
                                Text(verbatim: attempt.item.displayAnswer(letter)).font(.body)
                            }
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .padding(10)
                            .background(.quaternary.opacity(selected ? 1 : 0.3), in: .rect(cornerRadius: 8))
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                        .accessibilityAddTraits(selected ? .isSelected : [])
                    }
                }
                HStack {
                    if session.mode != .timed && attempt.hints < 2 {
                        Button("Show hint", systemImage: "lightbulb") { session.hint() }
                    }
                    Spacer()
                    Button("Clear answer") { session.answer("") }.disabled(attempt.response.isEmpty)
                }
                if attempt.hints > 0 { Text(verbatim: attempt.skill.strategy) }
                if attempt.hints > 1 { Text(verbatim: attempt.secondHint) }
            }
            .fixedSize(horizontal: false, vertical: true)
            .padding(24)
        }
        .id(attempt.id)
    }

    private var navigation: some View {
        HStack {
            Button("Previous") { session.go(to: session.index - 1) }.disabled(session.index == 0)
            Menu("Questions") {
                ForEach(session.currentSet.indices, id: \.self) { index in
                    let attempt = session.currentSet[index]
                    Button {
                        session.go(to: index)
                    } label: {
                        Label {
                            Text("Question \(index + 1)")
                            if attempt.flagged { Text("Flagged") }
                        } icon: {
                            Image(systemName: attempt.response.isEmpty ? "circle" : "checkmark.circle")
                        }
                    }
                }
            }
            .fixedSize()
            Button("Next") { session.go(to: session.index + 1) }
                .disabled(session.index + 1 == session.currentSet.count)
            Spacer()
            Button("Submit") { confirmSubmit = true }.nativePrimaryActionStyle()
        }
    }

    private var intermission: some View {
        let next = session.sets[session.module + 1][0]
        return VStack(spacing: 18) {
            Text("Up next").foregroundStyle(.secondary)
            Text(verbatim: next.module).font(.title2.bold())
            if session.mode == .timed {
                Text("\(session.sets[session.module + 1].count) questions · \(next.section.minutes) min")
                Text("The timer starts when you begin the next module.").foregroundStyle(.secondary)
            }
            Button("Begin next module") { session.beginNext() }.nativePrimaryActionStyle()
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    private var review: some View {
        let all = session.all
        let correct = all.filter(\.correct).count
        return ScrollView {
            LazyVStack(alignment: .leading, spacing: 16) {
                Text("Raw marks · \(correct) / \(all.count)").font(.title.bold())
                Text("Practice only. Each correct answer earns one mark. Starting another set replaces this review.")
                    .foregroundStyle(.secondary)
                if session.adaptive {
                    Text("Each section uses a harder second module from 65% correct on the first. This practice rule does not predict an official score.")
                        .font(.callout).foregroundStyle(.secondary)
                }
                if session.sets.count > 1 {
                    ForEach(session.paper.modules.filter { $0.number == 1 }, id: \.section) { source in
                        let attempts = all.filter { $0.section == source.section }
                        HStack {
                            Text(verbatim: source.section.title).bold()
                            if let route = session.routes[source.section] {
                                if route == .advanced { Text("Module 2 · Advanced") }
                                else { Text("Module 2 · Foundation") }
                            }
                            Spacer()
                            Text(verbatim: "\(attempts.filter(\.correct).count) / \(attempts.count)").monospacedDigit()
                        }
                    }
                    Divider()
                }
                ForEach(session.breakdown) { row in
                    HStack {
                        VStack(alignment: .leading, spacing: 2) {
                            if session.paper.exam == .esat && session.paper.modules.count > 1 {
                                Text(verbatim: row.section.title).font(.caption).foregroundStyle(.secondary)
                            }
                            Text(verbatim: row.skill.rawValue)
                        }
                        .frame(width: 230, alignment: .leading)
                        ProgressView(value: Double(row.correct), total: Double(row.total))
                        Text(verbatim: "\(row.correct) / \(row.total)").monospacedDigit()
                    }
                }
                if correct < all.count {
                    HStack {
                        Button("Retry missed questions") {
                            if let retry = session.retryMissed() { session = retry }
                        }
                        Button("Practise weakest topic", action: revise)
                    }
                }
                Divider()
                ForEach(all) { attempt in
                    DisclosureGroup {
                        VStack(alignment: .leading, spacing: 10) {
                            Text(verbatim: attempt.item.stem).font(.headline)
                            if attempt.response.isEmpty {
                                Text("Unanswered")
                            } else {
                                Text("Your answer · \(attempt.item.displayAnswer(attempt.response))")
                            }
                            Text("Correct answer · \(attempt.item.displayAnswer(attempt.item.key))").bold()
                            Text(verbatim: attempt.item.explanation)
                        }
                        .textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(.vertical, 10)
                    } label: {
                        HStack {
                            Image(systemName: attempt.correct ? "checkmark.circle" : "xmark.circle")
                                .accessibilityLabel(attempt.correct ? Text("Correct") : Text("Incorrect"))
                            Text(verbatim: "\(attempt.module) · \(attempt.number)")
                            Spacer()
                            if attempt.hints > 0 { Text("Hint used").foregroundStyle(.secondary) }
                            if attempt.flagged { Image(systemName: "flag.fill").accessibilityLabel("Flagged") }
                        }
                    }
                }
            }
            .padding(24)
        }
    }

    private func revise() {
        let sections = session.paper.modules.map(\.section)
        let variant = Int.random(in: 1...999999)
        do {
            let next = try session.paper.exam == .esat
                ? AdmissionsPaper(esatSections: sections, variant: variant)
                : AdmissionsPaper(exam: session.paper.exam, section: Set(sections).count == 1 ? sections.first : nil,
                                  variant: variant)
            if let revision = session.revision(using: next) {
                session = revision
            } else { revisionFailed = true }
        } catch { revisionFailed = true }
    }
}
