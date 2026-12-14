import AppKit
import PDFKit

enum PracticeFiles {
    static func read(_ url: URL, maxBytes: Int) throws -> Data {
        guard url.isFileURL else { throw PracticeIssue.invalid }
        let values = try url.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey, .fileSizeKey])
        guard values.isRegularFile == true, values.isSymbolicLink != true, let size = values.fileSize,
              (1...maxBytes).contains(size) else { throw PracticeIssue.invalid }
        let input = try FileHandle(forReadingFrom: url)
        defer { try? input.close() }
        guard let data = try input.read(upToCount: maxBytes + 1), data.count == size else { throw PracticeIssue.invalid }
        return data
    }

    static func readPages(_ url: URL) throws -> [String] {
        guard let data = try? read(url, maxBytes: 20_000_000),
              let document = PDFDocument(data: data), !document.isLocked,
              (1...80).contains(document.pageCount) else { throw PracticeIssue.source }
        let pages = (0..<document.pageCount).map { index in
            String((document.page(at: index)?.string ?? "").prefix(12_000))
        }
        guard pages.contains(where: { !$0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }) else { throw PracticeIssue.source }
        return pages
    }

    static func openForm(_ url: URL, board: String) throws -> PracticeSet {
        let data = try read(url, maxBytes: 1_000_000)
        guard let form = try? JSONDecoder().decode(PracticeSet.self, from: data),
              form.board == board, form.valid else { throw PracticeIssue.invalid }
        return form
    }

    /// Commit only a complete pack. Never replace a teacher's existing files.
    static func export(_ forms: [PracticeSet], title: String, to parent: URL) throws -> URL {
        guard (1...6).contains(forms.count), forms.allSatisfy(\.valid),
              Set(forms.map(\.formID)).count == forms.count else { throw PracticeIssue.invalid }
        let manager = FileManager.default
        let key = UUID().uuidString
        let stage = parent.appendingPathComponent(".practice-\(key)", isDirectory: true)
        let destination = parent.appendingPathComponent("Practice \(forms[0].formID) \(key.prefix(6))", isDirectory: true)
        try manager.createDirectory(at: stage, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
        defer { try? manager.removeItem(at: stage) }
        let student = stage.appendingPathComponent("Student", isDirectory: true)
        let teacher = stage.appendingPathComponent("Teacher", isDirectory: true)
        for directory in [student, teacher] {
            try manager.createDirectory(at: directory, withIntermediateDirectories: false)
        }
        for form in forms {
            let code = form.formID
            let paper = try pdf(form, title: title, solutions: false)
            let key = try pdf(form, title: title, solutions: true)
            try paper.write(to: student.appendingPathComponent("Questions \(code).pdf"))
            try key.write(to: teacher.appendingPathComponent("Solutions \(code).pdf"))
            try JSONEncoder().encode(form).write(to: teacher.appendingPathComponent("Form \(code).json"))
            try form.answerTemplate.write(to: teacher.appendingPathComponent("Answers \(code).tsv"), atomically: true, encoding: .utf8)
        }
        try manager.moveItem(at: stage, to: destination)
        return destination
    }

    static func pdf(_ form: PracticeSet, title: String, solutions: Bool) throws -> Data {
        guard form.valid else { throw PracticeIssue.invalid }
        let data = NSMutableData()
        var bounds = CGRect(x: 0, y: 0, width: 595, height: 842)
        guard let consumer = CGDataConsumer(data: data as CFMutableData),
              let context = CGContext(consumer: consumer, mediaBox: &bounds, nil) else { throw PracticeIssue.layout }
        let ink = NSColor(white: 0.1, alpha: 1), secondary = NSColor(white: 0.31, alpha: 1)
        func text(_ string: String, _ size: CGFloat = 12, bold: Bool = false, secondary muted: Bool = false) -> NSAttributedString {
            let style = NSMutableParagraphStyle()
            style.lineSpacing = 3
            return NSAttributedString(string: string, attributes: [
                .font: NSFont.systemFont(ofSize: size, weight: bold ? .semibold : .regular),
                .foregroundColor: muted ? secondary : ink, .paragraphStyle: style,
            ])
        }
        let options: NSString.DrawingOptions = [.usesLineFragmentOrigin, .usesFontLeading]
        func height(_ value: NSAttributedString, width: CGFloat = 450) -> CGFloat {
            ceil(value.boundingRect(with: NSSize(width: width, height: .greatestFiniteMagnitude), options: options).height) + 3
        }
        func rule(_ y: CGFloat, from x: CGFloat = 48, to end: CGFloat = 547) {
            context.setStrokeColor(gray: 0.58, alpha: 1)
            context.setLineWidth(0.55)
            context.move(to: CGPoint(x: x, y: y))
            context.addLine(to: CGPoint(x: end, y: y))
            context.strokePath()
        }
        var page = 0, y: CGFloat = 0
        let code = form.formID
        func begin() {
            page += 1
            context.beginPDFPage(nil)
            context.translateBy(x: 0, y: bounds.height)
            context.scaleBy(x: 1, y: -1)
            NSGraphicsContext.saveGraphicsState()
            NSGraphicsContext.current = NSGraphicsContext(cgContext: context, flipped: true)
            text(solutions ? "WORKED SOLUTIONS" : "INDEPENDENT PRACTICE", 10, bold: true).draw(at: CGPoint(x: 48, y: 37))
            text("FORM   \(code)", 10, bold: true).draw(at: CGPoint(x: 405, y: 37))
            rule(57)
            let heading = text(title, 18, bold: true)
            let h = height(heading, width: 495)
            heading.draw(with: CGRect(x: 48, y: 68, width: 495, height: h), options: options)
            y = 73 + h
            let instructions = "\(form.minutes) min    •    \(form.items.count) marks    •    One mark each    •    Give numbers without units"
            text(instructions, 10.5, secondary: true).draw(at: CGPoint(x: 48, y: y))
            y += 30
            if !solutions && page == 1 {
                text("Name", 11).draw(at: CGPoint(x: 48, y: y))
                rule(y + 15, from: 92)
                y += 35
            }
            rule(782)
            text("Keldin     /     Unofficial practice material", 10, secondary: true).draw(at: CGPoint(x: 48, y: 794))
            text("Page \(page)", 10).draw(at: CGPoint(x: 487, y: 794))
        }
        func end() {
            NSGraphicsContext.restoreGraphicsState()
            context.endPDFPage()
        }
        begin()
        for (index, item) in form.items.enumerated() {
            let prompt = text(solutions ? "Answer  \(item.answer)" : item.prompt, bold: solutions)
            let solution = text(item.solution, 11, secondary: true)
            let h = height(prompt)
            let total = h + (solutions ? height(solution) + 8 : 42)
            if y + total > 762 { end(); begin() }
            guard y + total <= 762 else {
                end()
                context.closePDF()
                throw PracticeIssue.layout
            }
            text("\(index + 1)", 12, bold: true).draw(at: CGPoint(x: 48, y: y))
            prompt.draw(with: CGRect(x: 91, y: y, width: 450, height: h), options: options)
            if solutions {
                solution.draw(with: CGRect(x: 91, y: y + h + 5, width: 450, height: height(solution)), options: options)
            } else {
                text("Answer", 10, secondary: true).draw(at: CGPoint(x: 91, y: y + h + 15))
                rule(y + h + 29, from: 140)
            }
            y += total + 21
        }
        end()
        context.closePDF()
        guard PDFDocument(data: data as Data)?.pageCount == page else { throw PracticeIssue.layout }
        return data as Data
    }
}
