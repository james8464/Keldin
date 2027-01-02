import CryptoKit
import Foundation

/// A short, locally marked practice set is separate from the board's full-paper contract.
struct PracticeItem: Identifiable, Codable, Equatable, Sendable {
    enum Response: String, Codable { case number, text, choice }
    var id = UUID()
    var topic: String
    var prompt: String
    var answer: String
    var hint: String
    var solution: String
    var response: Response = .number
    var locked = false

    var fingerprint: String {
        SHA256.hash(data: Data(prompt.lowercased().utf8)).prefix(12).map { String(format: "%02x", $0) }.joined()
    }

    var isValid: Bool {
        guard ![topic, prompt, answer, solution].contains(where: { $0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }),
              topic.count <= 100, prompt.count <= 720, answer.count <= 100, hint.count <= 200, solution.count <= 660,
              !answer.contains(where: { $0.isNewline || $0 == "\t" }) else { return false }
        return accepts(answer)
    }

    func accepts(_ entry: String) -> Bool {
        let value = entry.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !value.isEmpty, value.count <= 100 else { return false }
        if response == .choice && !["A", "B", "C", "D"].contains(value.uppercased()) { return false }
        if response == .number {
            func number(_ string: String) -> Decimal? {
                let digits = string.replacingOccurrences(of: "−", with: "-")
                guard digits.range(of: #"^[+-]?[0-9]{1,14}(?:\.[0-9]{1,8})?$"#, options: .regularExpression) != nil else { return nil }
                return Decimal(string: digits, locale: Locale(identifier: "en_US_POSIX"))
            }
            guard let actual = number(value), let expected = number(answer) else { return false }
            return actual == expected
        }
        return value.caseInsensitiveCompare(answer.trimmingCharacters(in: .whitespacesAndNewlines)) == .orderedSame
    }

    static func gapFill(passage: String, term: String) throws -> Self {
        let word = term.trimmingCharacters(in: .whitespacesAndNewlines)
        let text = passage.split(whereSeparator: \.isWhitespace).joined(separator: " ")
        guard word.count >= 2, word.count <= 70, !word.contains("\n"), (12...520).contains(text.count),
              let range = text.range(of: word, options: .caseInsensitive),
              text[range.upperBound...].range(of: word, options: .caseInsensitive) == nil,
              text[..<range.lowerBound].last?.isLetter != true, text[range.upperBound...].first?.isLetter != true
        else { throw PracticeIssue.passage }
        let masked = text.replacingCharacters(in: range, with: "________")
        return PracticeItem(topic: "Source practice", prompt: "Supply the missing term.\n\(masked)",
                            answer: String(text[range]), hint: "The missing term contains \(word.count) characters.",
                            solution: text, response: .text, locked: true)
    }
}

enum PracticeIssue: Error, LocalizedError {
    case exhausted, invalid, passage, source, batch, layout, noChoices
    var errorDescription: String? {
        switch self {
        case .noChoices: String(localized: "No new standalone multiple-choice questions are available in this paper.")
        case .exhausted: String(localized: "Choose more topics or fewer questions to avoid repeats.")
        case .invalid: String(localized: "Check the question, answer and explanation. Questions must be unique.")
        case .passage: String(localized: "Select a short passage and a complete term that occurs exactly once.")
        case .source: String(localized: "Choose an unlocked local PDF with selectable text, up to 20 MB and 80 pages.")
        case .batch: String(localized: "Use the answer template for this form with a unique anonymous ID per row.")
        case .layout: String(localized: "A question or solution is too long to print. Shorten it and try again.")
        }
    }
}

struct PracticeSet: Codable, Equatable, Sendable {
    let board: String
    let level: PracticeLevel
    var minutes: Int
    var items: [PracticeItem]

    var formID: String {
        // Public identifier excludes the answer key. A change of question invalidates old response sheets.
        let text = ([board] + items.map { $0.id.uuidString + $0.prompt }).joined(separator: "\u{1e}")
        return "F" + SHA256.hash(data: Data(text.utf8)).prefix(6).map { String(format: "%02X", $0) }.joined()
    }

    var valid: Bool {
        (1...180).contains(minutes) && (1...60).contains(items.count) && items.allSatisfy(\.isValid)
            && Set(items.map(\.id)).count == items.count
            && Set(items.map(\.fingerprint)).count == items.count
    }

    static func build(board: String, topics: [PracticeTopic], level: PracticeLevel, count: Int,
                      minutes: Int, avoiding: Set<String> = []) throws -> Self {
        guard !topics.isEmpty, (1...60).contains(count) else { throw PracticeIssue.invalid }
        var seen = avoiding
        var questions = [PracticeItem]()
        for index in 0..<count {
            let topic = topics[index % topics.count]
            let item = try topic.fresh(level: level, avoiding: seen)
            seen.insert(item.fingerprint)
            questions.append(item)
        }
        let result = Self(board: board, level: level, minutes: minutes, items: questions)
        guard result.valid else { throw PracticeIssue.invalid }
        return result
    }

    /// Retain the order, topic and difficulty of each slot. Never silently unlock teacher edits.
    func variant(replacing id: UUID? = nil, avoiding: Set<String> = []) throws -> Self {
        var next = self
        var seen = avoiding.union(items.map(\.fingerprint))
        var changed = false
        for (index, item) in items.enumerated() where !item.locked && (id == nil || id == item.id) {
            guard let topic = PracticeTopic(rawValue: item.topic) else { continue }
            let candidate = try topic.fresh(level: level, avoiding: seen)
            next.items[index] = candidate
            seen.insert(candidate.fingerprint)
            changed = true
        }
        guard changed, next.valid else { throw PracticeIssue.exhausted }
        return next
    }

    func mark(_ answers: [String]) throws -> [Bool] {
        guard valid, answers.count == items.count else { throw PracticeIssue.invalid }
        return zip(items, answers).map { $0.accepts($1) }
    }

    var answerTemplate: String {
        (["ID", "Form"] + items.indices.map { "Q\($0 + 1)" }).joined(separator: "\t") + "\n"
            + (["S001", formID] + Array(repeating: "", count: items.count)).joined(separator: "\t") + "\n"
    }

    /// Strict tabular input keeps anonymous identifiers separate from student answers.
    func markClass(_ tsv: String) throws -> String {
        guard tsv.utf8.count <= 1_000_000 else { throw PracticeIssue.batch }
        let rows = tsv.drop(while: { $0 == "\u{feff}" }).split(whereSeparator: \.isNewline).map(String.init)
        guard (2...501).contains(rows.count), rows.first == answerTemplate.components(separatedBy: "\n").first else {
            throw PracticeIssue.batch
        }
        var ids = Set<String>()
        var correct = Array(repeating: 0, count: items.count)
        var lines = ["ID\tScore\tMarks\tQuestions to revisit"]
        for row in rows.dropFirst() {
            let cells = row.components(separatedBy: "\t")
            guard cells.count == items.count + 2, cells[1] == formID,
                  cells[0].range(of: #"^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$"#, options: .regularExpression) != nil,
                  ids.insert(cells[0].lowercased()).inserted else { throw PracticeIssue.batch }
            let results = try mark(Array(cells.dropFirst(2)))
            for index in items.indices where results[index] { correct[index] += 1 }
            let missed = items.indices.filter { !results[$0] }.map { String($0 + 1) }
            lines.append([cells[0], String(items.count - missed.count), String(items.count), missed.joined(separator: ", ")].joined(separator: "\t"))
        }
        lines.append("\nQuestion\tCorrect\tAttempts")
        lines += correct.enumerated().map { "Q\($0.offset + 1)\t\($0.element)\t\(ids.count)" }
        return lines.joined(separator: "\n") + "\n"
    }
}

/// Opt-in device-only practice history stores aggregate performance and prompt hashes.
struct PracticeProgress: Codable {
    struct Topic: Codable {
        var correct = 0
        var attempts = 0
        var streak = 0
        var due = Date.distantPast
    }
    var topics: [String: Topic] = [:]
    var recent: [String] = []

    mutating func record(_ paper: PracticeSet, results: [Bool], at now: Date) {
        guard paper.items.count == results.count else { return }
        var missed = Set<String>()
        for (question, passed) in zip(paper.items, results) {
            let key = question.topic
            guard PracticeTopic(rawValue: key) != nil else { continue }
            // Recover only the damaged topic if an old defaults record has invalid counters.
            if let value = topics[key],
               value.attempts < 0 || value.attempts == Int.max || value.correct < 0
                || value.correct > value.attempts || !(0...4).contains(value.streak) {
                topics[key] = Topic()
            }
            topics[key, default: Topic()].attempts += 1
            if passed { topics[key, default: Topic()].correct += 1 } else { missed.insert(key) }
            recent.append(question.fingerprint)
        }
        recent = Array(recent.suffix(180))
        for key in Set(paper.items.map(\.topic)) where PracticeTopic(rawValue: key) != nil {
            guard var summary = topics[key] else { continue }
            summary.streak = missed.contains(key) ? 0 : min(summary.streak + 1, 4)
            let days = [1, 3, 7, 14, 30][summary.streak]
            summary.due = Calendar.current.date(byAdding: .day, value: days, to: now) ?? now
            topics[key] = summary
        }
    }
}
