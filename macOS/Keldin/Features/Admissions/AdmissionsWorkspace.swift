import SwiftUI

struct AdmissionsWorkspace: View {
    @EnvironmentObject private var application: ApplicationCoordinator
    @Environment(\.locale) private var locale
    @AppStorage("admissionsExam") private var exam: AdmissionsExam = .tmua
    @State private var section: AdmissionsSection?
    @State private var showsResources = false

    private var selected: [AdmissionsSection] {
        if let section, exam.sections.contains(section) { return [section] }
        return exam.sections
    }

    private var resources: [(String, LocalizedStringKey, String)] {
        [
            ("TMUA", "Mathematics", "https://esat-tmua.ac.uk/tmua-preparation-materials/"),
            ("TSA", "Oxford archive · 2022", "https://www.ox.ac.uk/sites/files/oxford/media_wysiwyg/687570-past-paper-tsa-oxford-2022-section-1.pdf"),
            ("SAT", "College Board practice", "https://satsuite.collegeboard.org/practice"),
            ("TARA", "Academic reasoning", "https://esat-tmua.ac.uk/tara-preparation-materials/"),
            ("UCAT", "Clinical aptitude", "https://www.ucat.ac.uk/prepare/practice-tests/"),
            ("LNAT", "Law", "https://lnat.ac.uk/how-to-prepare/")
        ]
    }

    var body: some View {
        VStack(spacing: 0) {
            Form {
                Section {
                    Picker("Test", selection: $exam) {
                        ForEach(AdmissionsExam.allCases, id: \.self) { option in
                            Text(verbatim: option.rawValue).tag(option)
                        }
                    }
                    .pickerStyle(.segmented)
                    .tint(Color("ControlAccent"))
                    .onChange(of: exam) { _, _ in section = nil }
                    VStack(alignment: .leading, spacing: 8) {
                        Text(verbatim: exam == .sat ? "SAT · Reading and Writing / Math" : exam.title)
                            .font(.system(.title2, design: .serif, weight: .semibold))
                        Text(InterfaceText.localizedResource(exam.guidance, locale: locale))
                            .foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(.vertical, 6)
                }

                Section("Practice paper") {
                    if exam.sections.count > 1 {
                        choice(nil, title: "Complete practice test")
                    }
                    ForEach(exam.sections, id: \.self) { option in
                        choice(option, title: LocalizedStringKey(option.title))
                    }
                }
                Section("Included files") {
                    Label("Question Paper", systemImage: "doc.text")
                    Label("Worked answers and raw marks", systemImage: "checklist")
                    Text("Original English-language practice, Form A. Recreating it gives the same questions. No AI or account is required. Scores are for practice only.")
                        .font(.callout)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Section {
                    DisclosureGroup("Official preparation resources", isExpanded: $showsResources) {
                        ForEach(resources, id: \.0) { resource in
                            if let url = URL(string: resource.2) {
                                Link(destination: url, label: { resourceLabel(resource) })
                                .foregroundStyle(Color("ForegroundAccent"))
                            }
                        }
                    }
                }
            }
            .formStyle(.grouped)
            .disabled(application.preparingAdmissions)
            Divider()
            HStack(spacing: 12) {
                if application.preparingAdmissions {
                    ProgressView().controlSize(.small)
                    Text("Preparing PDFs…")
                } else if !application.canPrepareAdmissions {
                    Text("Finish the current task before creating another paper.")
                        .foregroundStyle(.secondary)
                } else {
                    Image(systemName: "clock")
                    Text(summary(selected))
                        .monospacedDigit()
                }
                Spacer()
                Button {
                    let component = selected.count == 1 ? selected.first : nil
                    Task { await application.createAdmissionsPaper(exam: exam, section: component) }
                } label: {
                    Label("Create Practice Paper", systemImage: "doc.badge.plus")
                }
                .keyboardShortcut(.return, modifiers: [.command])
                .controlSize(.large)
                .nativePrimaryActionStyle()
                .disabled(!application.canPrepareAdmissions)
            }
            .padding(.horizontal, 20)
            .padding(.vertical, 14)
            .background(.bar)
        }
        .navigationTitle("Admissions Tests")
    }

    private func resourceLabel(_ resource: (String, LocalizedStringKey, String)) -> some View {
        HStack {
            Text(verbatim: resource.0).font(.headline).frame(width: 56, alignment: .leading)
            Text(resource.1).foregroundStyle(.primary)
            Spacer()
            Image(systemName: "arrow.up.right.square")
        }
        .contentShape(Rectangle())
    }

    private func summary(_ parts: [AdmissionsSection]) -> LocalizedStringKey {
        let count = parts.reduce(0) { $0 + $1.count * $1.moduleCount }
        let minutes = parts.reduce(0) { $0 + $1.minutes * $1.moduleCount }
        return "\(count) questions · \(minutes) min"
    }

    private func choice(_ option: AdmissionsSection?, title: LocalizedStringKey) -> some View {
        let active = exam.sections.count == 1 || option == section
        return Button {
            section = option
        } label: {
            HStack(spacing: 12) {
                Image(systemName: active ? "checkmark.circle.fill" : "circle")
                    .font(.title2)
                    .foregroundStyle(active ? Color("ForegroundAccent") : Color.secondary)
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 4) {
                    Text(title).font(.headline).fixedSize(horizontal: false, vertical: true)
                    Text(summary(option.map { [$0] } ?? exam.sections))
                        .foregroundStyle(.secondary)
                }
                Spacer(minLength: 0)
            }
            .padding(.vertical, 4)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(active ? .isSelected : [])
    }
}
