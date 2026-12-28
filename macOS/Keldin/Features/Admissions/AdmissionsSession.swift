// Attempt data lives only in the open practice sheet. Timed attempts lock
// completed modules, and solutions appear only after the final submission.
import Foundation

extension AdmissionsItem {
    // Decimal multiplication keeps 3/5 and 0.6 equivalent without rounding
    // nearby values onto the key. Restrict precision before Decimal arithmetic.
    private static func ratio(_ text: String) -> (Decimal, Decimal)? {
        let value = text.trimmingCharacters(in: .whitespacesAndNewlines)
            .replacingOccurrences(of: "−", with: "-")
        guard value.count <= 16 else { return nil }
        let parts = value.split(separator: "/", omittingEmptySubsequences: false)
        guard (1...2).contains(parts.count) else { return nil }
        func decimal(_ part: Substring) -> Decimal? {
            let digits = part.trimmingCharacters(in: .whitespaces)
            guard digits.wholeMatch(of: /[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)/) != nil else { return nil }
            return Decimal(string: digits, locale: Locale(identifier: "en_US_POSIX"))
        }
        guard let numerator = decimal(parts[0]) else { return nil }
        if parts.count == 1 { return (numerator, 1) }
        guard let denominator = decimal(parts[1]), denominator != 0 else { return nil }
        return (numerator, denominator)
    }

    static func validNumber(_ value: String) -> Bool { ratio(value) != nil }

    func accepts(_ response: String) -> Bool {
        if !choices.isEmpty { return response == key }
        guard let (a, b) = Self.ratio(response), let (x, y) = Self.ratio(key) else { return false }
        return a * y == x * b
    }

    func displayAnswer(_ value: String) -> String {
        if let position = "ABCDEFGH".firstIndex(of: value.first ?? " ") {
            let index = "ABCDEFGH".distance(from: "ABCDEFGH".startIndex, to: position)
            if choices.indices.contains(index) { return "\(value) · \(choices[index])" }
        }
        return value
    }
}

enum AdmissionsSkill: String, CaseIterable, Sendable {
    case algebra = "Algebra and functions"
    case geometry = "Geometry and trigonometry"
    case calculus = "Calculus"
    case cells = "Cells and transport"
    case genetics = "Genetics and variation"
    case physiology = "Enzymes and physiology"
    case ecology = "Ecology and sampling"
    case plants = "Plant physiology"
    case structure = "Atoms and bonding"
    case amounts = "Chemical calculations"
    case redox = "Redox and electrolysis"
    case separation = "Separating mixtures"
    case acids = "Acids and bases"
    case kinetics = "Rates and energetics"
    case circuits = "Circuits and fields"
    case mechanics = "Forces and motion"
    case matter = "Heat and matter"
    case waves = "Waves and optics"
    case decay = "Radioactive decay"
    case sequences = "Sequences and series"
    case data = "Probability and data"
    case reasoning = "Mathematical reasoning"
    case critical = "Critical thinking"
    case problem = "Problem solving"
    case craft = "Craft and structure"
    case evidence = "Information and ideas"
    case grammar = "Standard English conventions"
    case expression = "Expression of ideas"

    // Offsets are for the source module. A variant must preserve its slot's skill.
    static func skill(section: AdmissionsSection, module: Int, index: Int) -> Self {
        switch section {
        case .applications:
            switch index {
            case 3, 7, 12, 14: .geometry
            case 5, 10, 15, 19: .calculus
            case 8, 18: .data
            default: .algebra
            }
        case .reasoning: .reasoning
        case .mathematics1:
            switch index {
            case 0...6: .problem
            case 7...14: .algebra
            case 15...21: .geometry
            default: .data
            }
        case .mathematics2:
            switch index {
            case 6...8, 10: .sequences
            case 11...16: .geometry
            case 19...24: .calculus
            default: .algebra
            }
        case .biology:
            switch index {
            case 0...5: .cells
            case 6...13: .genetics
            case 14...20: .physiology
            case 21...23: .ecology
            default: .plants
            }
        case .chemistry:
            switch index {
            case 0...3, 12, 13, 24: .structure
            case 11, 22: .redox
            case 14, 15: .separation
            case 16, 17: .acids
            case 18...21: .kinetics
            default: .amounts
            }
        case .physics:
            switch index {
            case 0...6: .circuits
            case 7...13: .mechanics
            case 14...19: .matter
            case 20...24: .waves
            default: .decay
            }
        case .thinking: index.isMultiple(of: 2) ? .critical : .problem
        case .reading:
            switch index {
            case 0...7: .craft
            case 8...14: .evidence
            case 15...21: .grammar
            default: .expression
            }
        case .math:
            switch (module, index) {
            case (1, 6), (1, 10), (1, 14), (2, 6), (2, 9), (2, 20): .geometry
            case (1, 2), (1, 4), (1, 7), (1, 13), (1, 17), (2, 2), (2, 4), (2, 10), (2, 15), (2, 17): .data
            default: .algebra
            }
        }
    }

    var strategy: String {
        switch self {
        case .algebra: "Isolate the unknown or compare coefficients. Check the original restrictions on possible solutions."
        case .geometry: "Sketch the figure. Label the known lengths and angles before selecting a formula."
        case .calculus: "Identify the quantity you need. A derivative gives a slope and a definite integral gives signed area."
        case .cells: "Sketch the cell boundary. Compare the scale, the concentrations and what can cross the membrane."
        case .genetics: "Track one round of copying or inheritance at a time. Distinguish single copies of a gene from pairs."
        case .physiology: "Identify the process and its input and output. For a rate, check what happens in one unit of time."
        case .ecology: "Write down the fraction transferred or sampled at each stage. Identify the whole that each fraction refers to."
        case .plants: "Trace the movement of water, gases or sugars. Decide which tissues supply each substance and which use it."
        case .structure: "Track the outer electrons. Relate their arrangement and mobility to the properties of the material."
        case .amounts: "Convert the quantities to a common basis. Use the formula or balanced equation to set up a ratio."
        case .redox: "Balance the charges. Track the number of electrons lost or gained per atom or ion."
        case .separation: "Identify the property that makes one component travel faster or evaporate more readily than another."
        case .acids: "Distinguish concentration from amount. Check whether the question needs a pH change or a mole ratio."
        case .kinetics: "Sketch the change between the starting and final states. Separate the size of the change from how fast it occurs."
        case .circuits: "Draw the circuit or mark the field directions. Identify which quantities stay fixed when the arrangement changes."
        case .mechanics: "Draw the forces and mark the direction of motion. Choose a relation for the quantity that changes or is conserved."
        case .matter: "Separate properties of a material from the amount present. Check the units of mass, volume, area and energy."
        case .waves: "Sketch the wave or ray path. Mark one full cycle or the relevant angles and distances."
        case .decay: "Write a row for each half-life. Track the source activity separately from any background count."
        case .sequences: "List the first few terms. Decide whether the same number is added, a factor is applied or an earlier term is needed."
        case .data: "Identify the group or quantity that supplies the denominator. Check your units."
        case .reasoning: "Write down what is known and what must follow. Test a boundary case or look for a counterexample."
        case .critical: "Separate the claim from the evidence. What would have to be true for one to support the other?"
        case .problem: "Translate each constraint into an equation or a small table. Check the units of the requested answer."
        case .craft: "Reread the sentences around the target word or idea. Identify the role it plays in the passage."
        case .evidence: "Use only the supplied evidence. Look for an answer that explains every observation."
        case .grammar: "Identify the subject, verb and clause boundaries. Read the sentence without optional modifiers."
        case .expression: "Decide what the writer wants to emphasize. Retain details that directly serve that goal."
        }
    }
}

struct AdmissionsAttempt: Identifiable, Sendable {
    let item: AdmissionsItem
    let module: String
    let section: AdmissionsSection
    let number: Int
    let skill: AdmissionsSkill
    var response = ""
    var flagged = false
    var hints = 0

    var id: String { "\(module)-\(number)" }
    var correct: Bool { item.accepts(response) }

    var secondHint: String {
        if let wrong = "ABCDEFGH".prefix(item.choices.count).last(where: { String($0) != item.key }) {
            return "Rule out choice \(wrong). Test the remaining options against the question."
        }
        // Only Math has written responses. Hints cover both Form A and the variants.
        switch number {
        case 3: return "Multiply the number of inches by the miles represented by each inch."
        case 4: return "Substitute the new x-coordinate into the shifted function before adding the vertical translation."
        case 7: return item.stem.contains("cylinder")
            ? "Start with the area πr² of the circular base and multiply by the height."
            : "Multiply the area πr² by the fraction of a full turn covered by the sector."
        case 11: return "Find the hypotenuse first. Sine is the ratio of the opposite leg to the hypotenuse."
        case 12: return "Express both sides as powers of 2 and equate the exponents."
        case 16: return item.stem.contains("garden")
            ? "Set width times length equal to area and solve for the positive width."
            : "Assume 100 tickets were sold. Count the balcony tickets in each group before finding the fraction."
        case 21 where item.stem.contains("perimeter"):
            return "Subtract the hypotenuse from the perimeter to get a + b. Expand (a + b)² and use Pythagoras to find the product ab."
        default: return item.stem.contains("disk")
            ? "Area scales with the square of the radius. Take the square root of the growth factor."
            : "Use the two perpendicular legs as the base and height of the right triangle."
        }
    }
}

struct AdmissionsSession: Identifiable {
    enum Mode: String, CaseIterable { case timed, study, short }
    enum Phase: Equatable { case answering, betweenModules, review }
    enum Route { case foundation, advanced }

    let id = UUID()
    let paper: AdmissionsPaper
    let mode: Mode
    let adaptive: Bool
    private(set) var routes: [AdmissionsSection: Route] = [:]
    private(set) var sets: [[AdmissionsAttempt]]
    private(set) var phase: Phase = .answering
    private(set) var module = 0
    private(set) var index = 0
    private(set) var deadline: Date?

    private static func attempts(for source: AdmissionsModule) -> [AdmissionsAttempt] {
        source.items.enumerated().map { index, item in
            AdmissionsAttempt(item: item, module: source.title, section: source.section, number: index + 1,
                              skill: .skill(section: source.section, module: source.number, index: index))
        }
    }

    init(paper: AdmissionsPaper, mode: Mode, adaptive: Bool = true, now: Date = Date()) {
        self.paper = paper
        self.mode = mode
        self.adaptive = adaptive && mode == .timed && paper.exam == .sat
        let modules = paper.modules.map(Self.attempts)
        if mode == .short {
            let all = modules.flatMap { $0 }
            let start = (paper.variant ?? 0) % all.count
            sets = [(0..<10).map { all[(start + $0 * all.count / 10) % all.count] }]
        } else {
            sets = modules
        }
        if mode == .timed { deadline = now.addingTimeInterval(Double(paper.modules[0].section.minutes * 60)) }
    }

    private init(paper: AdmissionsPaper, revision: [AdmissionsAttempt]) {
        self.paper = paper
        mode = .study
        adaptive = false
        sets = [revision]
    }

    var currentSet: [AdmissionsAttempt] { sets[module] }
    var current: AdmissionsAttempt { currentSet[index] }
    var all: [AdmissionsAttempt] { sets.flatMap { $0 } }
    var finalModule: Bool { module == sets.count - 1 }

    func secondsRemaining(at now: Date) -> Int? {
        deadline.map { max(0, Int(ceil($0.timeIntervalSince(now)))) }
    }

    mutating func expire(at now: Date) {
        if secondsRemaining(at: now) == 0 {
            if phase == .answering { submit(at: now) }
            else { deadline = nil }
        }
    }

    mutating func answer(_ value: String, at now: Date = Date()) {
        expire(at: now)
        guard phase == .answering else { return }
        sets[module][index].response = String(value.prefix(64))
    }

    mutating func flag() {
        guard phase == .answering else { return }
        sets[module][index].flagged.toggle()
    }

    mutating func hint() {
        guard phase == .answering, mode != .timed, current.hints < 2 else { return }
        sets[module][index].hints += 1
    }

    mutating func go(to target: Int) {
        guard phase == .answering, currentSet.indices.contains(target) else { return }
        index = target
    }

    mutating func submit(at now: Date = Date()) {
        guard phase == .answering else { return }
        if adaptive && !finalModule && paper.modules[module].number == 1 {
            let next = paper.modules[module + 1]
            // Practice rule only. Each section starts afresh and unanswered items
            // stay in the denominator, even when the clock submits the module.
            let advanced = currentSet.filter(\.correct).count * 100 >= currentSet.count * 65
            var generator = AdmissionsVariants(form: paper.variant ?? 0, section: next.section, module: 3)
            let routed = generator.secondModule(next, advanced: advanced)
            sets[module + 1] = Self.attempts(for: routed)
            routes[next.section] = advanced ? .advanced : .foundation
        }
        let finished = min(deadline ?? now, now)
        deadline = nil
        phase = finalModule ? .review : .betweenModules
        if mode == .timed && !finalModule && current.section == .reading && sets[module + 1][0].section == .math {
            let end = finished.addingTimeInterval(600)
            if end > now { deadline = end }
        }
    }

    mutating func beginNext(at now: Date = Date()) {
        guard phase == .betweenModules else { return }
        module += 1
        index = 0
        phase = .answering
        deadline = mode == .timed ? now.addingTimeInterval(Double(current.section.minutes * 60)) : nil
    }

    struct TopicScore: Identifiable {
        let section: AdmissionsSection
        let skill: AdmissionsSkill
        let correct: Int
        let total: Int

        var id: String { "\(section.rawValue)-\(skill.rawValue)" }
    }

    var breakdown: [TopicScore] {
        let sections = Dictionary(grouping: all, by: \.section)
        return paper.modules.filter { $0.number == 1 }.flatMap { source -> [TopicScore] in
            guard let attempts = sections[source.section] else { return [] }
            let groups = Dictionary(grouping: attempts, by: \.skill)
            return AdmissionsSkill.allCases.compactMap { skill in
                guard let group = groups[skill] else { return nil }
                return TopicScore(section: source.section, skill: skill,
                                  correct: group.filter(\.correct).count, total: group.count)
            }
        }
    }

    func retryMissed() -> Self? {
        guard phase == .review else { return nil }
        let missed = all.filter { !$0.correct }.map { attempt in
            AdmissionsAttempt(item: attempt.item, module: attempt.module, section: attempt.section,
                              number: attempt.number, skill: attempt.skill)
        }
        return missed.isEmpty ? nil : Self(paper: paper, revision: missed)
    }

    // Keep overlapping skills (e.g. Mathematics 1 and 2) in their own section.
    // Repeat items only when there are no fresh questions on this topic.
    func revision(using next: AdmissionsPaper) -> Self? {
        guard phase == .review, next.exam == paper.exam,
              let weakest = breakdown.filter({ $0.correct < $0.total }).min(by: {
                  $0.correct * $1.total < $1.correct * $0.total
              }) else { return nil }
        let seen = Set(all.map(\.item.stem))
        let eligible = Self(paper: next, mode: .study).all.filter {
            $0.section == weakest.section && $0.skill == weakest.skill
        }
        let fresh = eligible.filter { !seen.contains($0.item.stem) }
        let chosen = Array((fresh.isEmpty ? eligible : fresh).prefix(10))
        return chosen.isEmpty ? nil : Self(paper: next, revision: chosen)
    }
}
