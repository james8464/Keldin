import Foundation

/// Only reuse self-contained, single-mark questions from the same subject.
/// Source booklets, charts, dependent parts and free-form schemes need their original context.
enum PracticeQuestionImport {
    static func questions(_ data: Data, subject: String) throws -> [PracticeItem] {
        guard data.count <= 8_000_000,
              let package = try JSONSerialization.jsonObject(with: data) as? [String: Any],
              package["subject"] as? String == subject, let preview = package["preview"] as? Bool,
              let items = package["items"] as? [[String: Any]], items.count <= 250 else { throw PracticeIssue.invalid }
        let labels = ["A", "B", "C", "D"]
        var seen = Set<String>()
        var questions = [PracticeItem]()
        for part in items {
            guard part["marks"] as? Int == 1, let prompt = part["prompt"] as? String,
                  let choices = part["choices"] as? [String], choices.count == labels.count,
                  Set(choices.map { $0.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() }).count == choices.count,
                  choices.allSatisfy({ !$0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }),
                  let key = part["correct_choice"] as? Int, choices.indices.contains(key),
                  let scheme = part["mark_scheme"] as? [String], !scheme.isEmpty,
                  let context = part["context"] as? [String],
                  part["source_dependency"] == nil || ["none", "stem"].contains(part["source_dependency"] as? String ?? ""),
                  (part["chart_values"] as? [Any] ?? []).isEmpty,
                  prompt.range(of: #"\b(figure|table|chart|extract|diagram|above|below|source booklet)\b"#, options: [.regularExpression, .caseInsensitive]) == nil
            else { continue }
            let options = zip(labels, choices).map { "\($0)    \($1)" }
            let text = (context + [prompt] + options).joined(separator: "\n")
            let item = PracticeItem(topic: preview ? "Preview question" : "Generated question",
                                    prompt: text, answer: labels[key], hint: "",
                                    solution: scheme.joined(separator: "\n"), response: .choice, locked: true)
            if item.isValid && seen.insert(item.fingerprint).inserted { questions.append(item) }
        }
        guard !questions.isEmpty else { throw PracticeIssue.noChoices }
        return questions
    }
}
