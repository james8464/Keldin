import SwiftUI

struct AdmissionsWorkspace: View {
    @EnvironmentObject private var application: ApplicationCoordinator
    @Environment(\.locale) private var locale
    @AppStorage("admissionsExam") private var exam: AdmissionsExam = .tmua
    @State private var section: AdmissionsSection?
    @State private var showsResources = false
    @State private var adaptive = true
    @State private var singleModule: AdmissionsSection = .mathematics1
    @State private var combined = false
    @State private var additionalModules: Set<AdmissionsSection> = [.physics, .mathematics2]
    @State private var numbered = true
    @State private var formText = String(Int.random(in: 1...999999))
    @State private var mode: AdmissionsSession.Mode = .timed
    @State private var practice: AdmissionsSession?
    @State private var loadFailed = false

    private var component: AdmissionsSection? { selected.count == 1 ? selected.first : nil }
    private var variant: Int? {
        guard numbered, formText.wholeMatch(of: /[1-9][0-9]{0,5}/) != nil else { return nil }
        return Int(formText)
    }
    private var invalidForm: Bool { numbered && variant == nil }

    private var selected: [AdmissionsSection] {
        if exam == .esat {
            return combined ? AdmissionsExam.esatOptions.filter {
                $0 == .mathematics1 || additionalModules.contains($0)
            } : [singleModule]
        }
        if let section, exam.sections.contains(section) { return [section] }
        return exam.sections
    }

    private var resources: [(String, LocalizedStringKey, String)] {
        [
            ("TMUA", "Mathematics", "https://esat-tmua.ac.uk/tmua-preparation-materials/"),
            ("TSA", "Oxford archive · 2022", "https://www.ox.ac.uk/sites/files/oxford/media_wysiwyg/687570-past-paper-tsa-oxford-2022-section-1.pdf"),
            ("SAT", "College Board practice", "https://satsuite.collegeboard.org/practice"),
            ("ESAT", "Mathematics and sciences", "https://esat-tmua.ac.uk/esat-preparation-materials/"),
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
                    if exam == .esat {
                        esatPicker
                    } else {
                        if exam.sections.count > 1 {
                            choice(nil, title: "Complete practice test")
                        }
                        ForEach(exam.sections, id: \.self) { option in
                            choice(option, title: LocalizedStringKey(option.title))
                        }
                    }
                    Toggle("Numbered form", isOn: $numbered)
                    if numbered {
                        HStack {
                            TextField("Form number", text: $formText)
                            Button("Randomise", systemImage: "shuffle") {
                                formText = String(Int.random(in: 1...999999))
                            }
                        }
                        if invalidForm {
                            Text("Enter a number from 1 to 999999.").foregroundStyle(.secondary)
                        }
                    }
                    Text("Each number varies some questions and keeps others from Form A. Use the same number to repeat a paper. All practice is in English and works offline.")
                        .font(.callout)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Section("On-screen practice") {
                    Picker("Mode", selection: $mode) {
                        Text("Timed exam").tag(AdmissionsSession.Mode.timed)
                        Text("Study with hints").tag(AdmissionsSession.Mode.study)
                        Text("Quick practice · 10 questions").tag(AdmissionsSession.Mode.short)
                    }
                    if exam == .sat && mode == .timed {
                        Toggle("Adaptive second modules", isOn: $adaptive)
                        if adaptive {
                            Text("Each section uses a harder second module from 65% correct on the first. This practice rule does not predict an official score.")
                                .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    Button("Start practice", systemImage: "play.fill") {
                        do {
                            let paper = try exam == .esat
                                ? AdmissionsPaper(esatSections: selected, variant: variant)
                                : AdmissionsPaper(exam: exam, section: component, variant: variant)
                            practice = AdmissionsSession(paper: paper, mode: mode, adaptive: adaptive)
                        } catch { loadFailed = true }
                    }
                    .disabled(invalidForm)
                    Text("Review your raw marks and retry missed questions before closing. Answers stay in this session only.")
                        .font(.callout)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Section("Included files") {
                    Label("Question Paper", systemImage: "doc.text")
                    Label("Worked answers and raw marks", systemImage: "checklist")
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
                    Task { await application.createAdmissionsPaper(exam: exam, section: component, variant: variant,
                                                                   esatSections: exam == .esat ? selected : nil) }
                } label: {
                    Label("Create Practice Paper", systemImage: "doc.badge.plus")
                }
                .keyboardShortcut(.return, modifiers: [.command])
                .controlSize(.large)
                .nativePrimaryActionStyle()
                .disabled(!application.canPrepareAdmissions || invalidForm)
            }
            .padding(.horizontal, 20)
            .padding(.vertical, 14)
            .background(.bar)
        }
        .navigationTitle("Admissions Tests")
        .sheet(item: $practice) { initial in AdmissionsSessionView(session: initial) }
        .alert("This practice form could not be loaded.", isPresented: $loadFailed) {}
    }

    @ViewBuilder
    private var esatPicker: some View {
        Toggle("Combine modules", isOn: $combined)
        if combined {
            Text("Mathematics 1 is included. Select one or two more modules.")
                .font(.callout).foregroundStyle(.secondary)
            ForEach(AdmissionsExam.esatOptions.dropFirst(), id: \.self) { option in
                let selected = additionalModules.contains(option)
                Toggle(LocalizedStringKey(option.title), isOn: Binding(
                    get: { additionalModules.contains(option) },
                    set: { enabled in
                        if enabled { additionalModules.insert(option) }
                        else { additionalModules.remove(option) }
                    }
                ))
                .toggleStyle(.checkbox)
                .disabled(selected ? additionalModules.count == 1 : additionalModules.count == 2)
            }
        } else {
            Picker("Single module", selection: $singleModule) {
                ForEach(AdmissionsExam.esatOptions, id: \.self) { option in
                    Text(LocalizedStringKey(option.title)).tag(option)
                }
            }
        }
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
