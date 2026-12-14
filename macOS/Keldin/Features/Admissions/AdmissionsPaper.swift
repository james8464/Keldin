// Offline, original fixed forms. No model, exam-board assets or scaled-score estimates.
import Foundation

enum AdmissionsExam: String, CaseIterable, Sendable {
    case tmua = "TMUA", tsa = "TSA", sat = "SAT"

    var title: String {
        switch self {
        case .tmua: "Test of Mathematics for University Admission"
        case .tsa: "Thinking Skills Assessment"
        case .sat: "SAT"
        }
    }

    var sections: [AdmissionsSection] {
        switch self {
        case .tmua: [.applications, .reasoning]
        case .tsa: [.thinking]
        case .sat: [.reading, .math]
        }
    }

    var guidance: LocalizedStringResource {
        switch self {
        case .tmua: "Two papers, 75 minutes each. Choose one answer per question without a calculator."
        case .tsa: "Historical Oxford Section 1. Practise critical thinking and problem solving without a calculator. Check current entry requirements with your university."
        case .sat: "Four timed modules with a 10-minute break between sections. This fixed paper cannot reproduce digital adaptive routing. A calculator is allowed for Math."
        }
    }
}

enum AdmissionsSection: String, Codable, Sendable {
    case applications, reasoning, thinking, reading, math

    var title: String {
        switch self {
        case .applications: "Paper 1 · Applications of Mathematical Knowledge"
        case .reasoning: "Paper 2 · Mathematical Reasoning"
        case .thinking: "Section 1 · Thinking Skills"
        case .reading: "Reading and Writing"
        case .math: "Math"
        }
    }

    var moduleCount: Int { self == .reading || self == .math ? 2 : 1 }

    var minutes: Int {
        switch self {
        case .applications, .reasoning: 75
        case .thinking: 90
        case .reading: 32
        case .math: 35
        }
    }

    var count: Int {
        switch self {
        case .applications, .reasoning: 20
        case .thinking: 50
        case .reading: 27
        case .math: 22
        }
    }

    var instructions: String {
        switch self {
        case .applications, .reasoning:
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
            return section == .math && Double(key)?.isFinite == true
        }
        let counts: ClosedRange<Int> = switch section {
        case .math, .reading: 4...4
        case .thinking: 5...5
        case .applications, .reasoning: 5...8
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
    var count: Int { modules.reduce(0) { $0 + $1.items.count } }

    init(exam: AdmissionsExam, section: AdmissionsSection? = nil, bundle: Bundle = .main) throws {
        guard let url = bundle.url(forResource: "AdmissionsFormA", withExtension: "json") else {
            throw CocoaError(.fileNoSuchFile)
        }
        try self.init(exam: exam, section: section, data: Data(contentsOf: url))
    }

    init(exam: AdmissionsExam, section: AdmissionsSection? = nil, data: Data) throws {
        if let section, !exam.sections.contains(section) { throw CocoaError(.fileReadCorruptFile) }
        let bank = try JSONDecoder().decode([String: [[AdmissionsItem]]].self, from: data)
        let selected = section.map { [$0] } ?? exam.sections
        var built: [AdmissionsModule] = []
        var stems = Set<String>()
        for component in selected {
            guard let modules = bank[component.rawValue], modules.count == component.moduleCount else {
                throw CocoaError(.fileReadCorruptFile)
            }
            for (index, items) in modules.enumerated() {
                guard items.count == component.count,
                      items.allSatisfy({ $0.valid(for: component) && stems.insert($0.stem).inserted }),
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
