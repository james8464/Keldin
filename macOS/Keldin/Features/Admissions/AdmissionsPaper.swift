// Original offline practice forms. No model, exam-board assets or scaled-score estimates.
import Foundation

enum AdmissionsExam: String, CaseIterable, Sendable {
    case tmua = "TMUA", tsa = "TSA", sat = "SAT", esat = "ESAT"

    var title: String {
        switch self {
        case .tmua: "Test of Mathematics for University Admission"
        case .tsa: "Thinking Skills Assessment"
        case .sat: "SAT"
        case .esat: "Engineering and Science Admissions Test"
        }
    }

    var sections: [AdmissionsSection] {
        switch self {
        case .tmua: [.applications, .reasoning]
        case .tsa: [.thinking]
        case .sat: [.reading, .math]
        case .esat: [.mathematics1]
        }
    }

    var guidance: LocalizedStringResource {
        switch self {
        case .tmua: "Two papers, 75 minutes each. Choose one answer per question without a calculator."
        case .tsa: "Historical Oxford Section 1. Practise critical thinking and problem solving without a calculator. Check current entry requirements with your university."
        case .sat: "Four timed modules with a 10-minute break between sections. This fixed paper cannot reproduce digital adaptive routing. A calculator is allowed for Math."
        case .esat: "Only the Mathematics 1 module is included. Answer 27 questions in 40 minutes without a calculator. Check which other modules your course requires."
        }
    }
}

enum AdmissionsSection: String, Codable, Sendable {
    case applications, reasoning, thinking, reading, math, mathematics1

    var title: String {
        switch self {
        case .applications: "Paper 1 · Applications of Mathematical Knowledge"
        case .reasoning: "Paper 2 · Mathematical Reasoning"
        case .thinking: "Section 1 · Thinking Skills"
        case .reading: "Reading and Writing"
        case .math: "Math"
        case .mathematics1: "Mathematics 1"
        }
    }

    var moduleCount: Int { self == .reading || self == .math ? 2 : 1 }

    var minutes: Int {
        switch self {
        case .applications, .reasoning: 75
        case .thinking: 90
        case .reading: 32
        case .math: 35
        case .mathematics1: 40
        }
    }

    var count: Int {
        switch self {
        case .applications, .reasoning: 20
        case .thinking: 50
        case .reading, .mathematics1: 27
        case .math: 22
        }
    }

    var instructions: String {
        switch self {
        case .applications, .reasoning, .mathematics1:
            "Select one answer for each question. You may use the space on the page for working. No calculator or dictionary."
        case .thinking:
            "Choose the best answer, A to E, for each question. Use only the information given. Work without a calculator."
        case .reading:
            "Read each passage and choose the best answer to the question. Each question has four choices."
        case .math:
            "A calculator is permitted. Choose one answer or write a numerical response where a box is provided. Equivalent exact values earn credit."
        }
    }
}

struct AdmissionsItem: Codable, Sendable {
    let stem: String
    let choices: [String]
    let key: String
    let explanation: String

    func valid(for section: AdmissionsSection) -> Bool {
        guard !stem.isEmpty, !explanation.isEmpty, Set(choices).count == choices.count,
              choices.allSatisfy({ !$0.isEmpty }) else { return false }
        if choices.isEmpty {
            return section == .math && Self.validNumber(key)
        }
        let counts: ClosedRange<Int> = switch section {
        case .math, .reading: 4...4
        case .thinking: 5...5
        case .applications, .reasoning, .mathematics1: 5...8
        }
        return counts.contains(choices.count) && key.count == 1 && "ABCDEFGH".prefix(choices.count).contains(key)
    }
}

struct AdmissionsModule: Sendable {
    let section: AdmissionsSection
    let number: Int
    let items: [AdmissionsItem]

    var title: String {
        section.moduleCount == 1 ? section.title : "\(section.title) · Module \(number)"
    }
}

struct AdmissionsPaper: Sendable {
    let exam: AdmissionsExam
    let modules: [AdmissionsModule]
    let title: String
    let variant: Int?
    var form: String { variant.map { "Form \($0)" } ?? "Form A" }
    var count: Int { modules.reduce(0) { $0 + $1.items.count } }

    init(exam: AdmissionsExam, section: AdmissionsSection? = nil, variant: Int? = nil, bundle: Bundle = .main) throws {
        if exam == .esat {
            try self.init(exam: exam, section: section, variant: variant, data: Data())
            return
        }
        guard let url = bundle.url(forResource: "AdmissionsFormA", withExtension: "json") else {
            throw CocoaError(.fileNoSuchFile)
        }
        try self.init(exam: exam, section: section, variant: variant, data: Data(contentsOf: url))
    }

    init(exam: AdmissionsExam, section: AdmissionsSection? = nil, variant: Int? = nil, data: Data) throws {
        if let variant, !(1...999999).contains(variant) { throw CocoaError(.fileReadCorruptFile) }
        self.variant = variant
        if let section, !exam.sections.contains(section) { throw CocoaError(.fileReadCorruptFile) }
        if exam == .esat {
            var generator = AdmissionsVariants(form: variant ?? 0, section: .mathematics1, module: 1)
            let items = generator.esatMathematics()
            guard items.count == AdmissionsSection.mathematics1.count,
                  items.allSatisfy({ $0.valid(for: .mathematics1) }),
                  Set(items.map(\.stem)).count == items.count else { throw CocoaError(.fileReadCorruptFile) }
            self.exam = exam
            modules = [AdmissionsModule(section: .mathematics1, number: 1, items: items)]
            title = AdmissionsSection.mathematics1.title
            return
        }
        let bank = try JSONDecoder().decode([String: [[AdmissionsItem]]].self, from: data)
        let selected = section.map { [$0] } ?? exam.sections
        var built: [AdmissionsModule] = []
        var stems = Set<String>()
        var sourceStems = Set<String>()
        for component in selected {
            guard let modules = bank[component.rawValue], modules.count == component.moduleCount else {
                throw CocoaError(.fileReadCorruptFile)
            }
            for (index, original) in modules.enumerated() {
                guard original.count == component.count,
                      original.allSatisfy({ $0.valid(for: component) && sourceStems.insert($0.stem).inserted }),
                      component != .math || original.filter({ $0.choices.isEmpty }).count == 5 else {
                    throw CocoaError(.fileReadCorruptFile)
                }
                var items = original
                if let variant {
                    var variants = AdmissionsVariants(form: variant, section: component, module: index + 1)
                    items = variants.apply(to: original, section: component, module: index + 1)
                }
                guard items.allSatisfy({ $0.valid(for: component) && stems.insert($0.stem).inserted }),
                      component != .math || items.filter({ $0.choices.isEmpty }).count == 5 else {
                    throw CocoaError(.fileReadCorruptFile)
                }
                built.append(AdmissionsModule(section: component, number: index + 1, items: items))
            }
        }
        self.exam = exam
        self.modules = built
        title = selected.count == 1 ? selected[0].title : "Complete practice test"
    }
}
