import Foundation

struct BackendEventLineBuffer {
    private let limit: Int
    private var buffer = Data()
    private var discarding = false

    init(limit: Int = 8 * 1024 * 1024) {
        self.limit = limit
    }

    mutating func append(_ data: Data) -> [String] {
        var lines: [String] = []
        var remaining = data
        while !remaining.isEmpty {
            let end = remaining.firstIndex(of: 0x0A) ?? remaining.endIndex
            let part = remaining[..<end]
            if !discarding {
                if part.count <= limit - buffer.count {
                    buffer.append(part)
                } else {
                    // Ignore the entire oversized event, including any suffix
                    // that looks like a valid JSON message.
                    discarding = true
                    buffer.removeAll()
                }
            }
            guard end != remaining.endIndex else { break }
            lines.append(finish())
            remaining = remaining[remaining.index(after: end)...]
        }
        return lines
    }

    mutating func finish() -> String {
        defer {
            buffer.removeAll(keepingCapacity: true)
            discarding = false
        }
        return discarding ? "\u{FFFD}" : decode(buffer)
    }

    private func decode(_ data: Data) -> String {
        // A pipe read may split a character. Decode only complete lines; invalid
        // UTF-8 becomes an unreadable event, never silently discarded content.
        String(data: data, encoding: .utf8) ?? "\u{FFFD}"
    }
}
