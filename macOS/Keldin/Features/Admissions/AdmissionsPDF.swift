// Measure each complete item before drawing it. Page breaks never separate
// choices from a stem or an explanation from its answer.
import CoreGraphics
import CoreText
import Foundation

final class AdmissionsPDF {
    private let paper: AdmissionsPaper
    private let answers: Bool
    private let pdf: CGContext
    private let width: CGFloat
    private let height: CGFloat
    private let margin: CGFloat = 48
    private var lineWidth: CGFloat { width - 2 * margin }
    private var twoColumns: Bool { paper.exam == .sat && !answers }
    private var columnWidth: CGFloat { twoColumns ? (lineWidth - 30) / 2 : lineWidth }
    private var columnX: CGFloat = 48
    private var page = 0
    private var y: CGFloat = 0
    private let serif: String
    private let ink = CGColor(gray: 0.08, alpha: 1)
    private let light = CGColor(gray: 0.90, alpha: 1)
    private let rule = CGColor(gray: 0.42, alpha: 1)

    private init(_ paper: AdmissionsPaper, answers: Bool, url: URL) throws {
        self.paper = paper
        self.answers = answers
        let sat = paper.exam == .sat
        width = sat ? 612 : 595.28
        height = sat ? 792 : 841.89
        serif = paper.exam == .tsa ? "ArialMT" : "TimesNewRomanPSMT"
        var box = CGRect(x: 0, y: 0, width: width, height: height)
        let info: [CFString: Any] = [
            kCGPDFContextAuthor: "Keldin",
            kCGPDFContextTitle: "\(paper.exam.rawValue) • \(paper.form) • \(paper.title) • \(answers ? "Worked answers" : "Question paper")"
        ]
        guard let context = CGContext(url as CFURL, mediaBox: &box, info as CFDictionary) else {
            throw CocoaError(.fileWriteUnknown)
        }
        pdf = context
    }

    static func render(_ paper: AdmissionsPaper, in folder: URL) throws -> [URL] {
        let manager = FileManager.default
        try manager.createDirectory(at: folder, withIntermediateDirectories: true)
        let files = ["question-paper", "mark-scheme"].map { role in
            folder.appendingPathComponent("\(paper.exam.rawValue.lowercased())-form-\(paper.variant.map(String.init) ?? "a")-\(role).pdf")
        }
        guard files.allSatisfy({ !manager.fileExists(atPath: $0.path) }) else {
            throw CocoaError(.fileWriteFileExists)
        }
        var created: [URL] = []
        do {
            for (index, url) in files.enumerated() {
                let renderer = try AdmissionsPDF(paper, answers: index == 1, url: url)
                created.append(url)
                try renderer.draw()
                guard let doc = CGPDFDocument(url as CFURL), doc.numberOfPages == renderer.page,
                      doc.numberOfPages > 1, !doc.isEncrypted else { throw CocoaError(.fileReadCorruptFile) }
            }
            return created
        } catch {
            for url in created { try? manager.removeItem(at: url) }
            throw error
        }
    }

    private func draw() throws {
        defer { pdf.closePDF() }
        cover()
        if !answers && paper.exam != .sat {
            if paper.exam == .esat {
                for module in paper.modules { responseSheet(for: module) }
            } else {
                responseSheet()
            }
        }
        for module in paper.modules {
            if !answers && module.section == .math && module.number == 1 { mathReference() }
            begin(module.title)
            label(module.title, margin, y, 16, bold: true)
            y += 24
            let description = answers
                ? "Award one point for each correct response. Give zero for a wrong or missing answer."
                : module.section.instructions
            y += try paragraph(description, x: margin, top: y, width: lineWidth, size: 11, draw: true, font: "ArialMT") + 30
            separator(y - 22)
            var top = y
            if twoColumns { columnDivider(from: top) }
            for (offset, item) in module.items.enumerated() {
                let number = offset + 1
                let block = try place(item, number: number, draw: false)
                let needsWorkingPage = !answers && paper.exam == .tmua && offset > 0
                let needsNewPair = !answers && (paper.exam == .tsa || paper.exam == .esat) && offset > 0 && offset.isMultiple(of: 2)
                if needsWorkingPage || needsNewPair || y + block > height - 61 {
                    if twoColumns && columnX == margin {
                        columnX = width - margin - columnWidth
                        y = top
                    } else {
                        begin(module.title)
                        top = y
                        if twoColumns { columnDivider(from: top) }
                    }
                }
                guard y + block <= height - 61 else { throw CocoaError(.fileWriteUnknown) }
                y += try place(item, number: number, draw: true)
                if offset + 1 < module.items.count {
                    if answers {
                        separator(y + 7, pale: true)
                        y += 22
                    } else if paper.exam == .tsa || paper.exam == .esat {
                        y = max(y + 48, 430)
                    } else {
                        y += 28
                    }
                }
            }
            let last = module.number == module.section.moduleCount
            let end = paper.exam == .tmua ? "END OF PAPER" : (last ? "END OF SECTION" : "STOP AT THE END OF THIS MODULE")
            if !answers { label(end, width - margin, height - 48, 9, bold: true, right: true) }
        }
        pdf.endPDFPage()
    }

    private func cover() {
        begin(paper.form)
        let name = paper.exam.rawValue
        label(name, margin, 122, 38, bold: true)
        let subtitle = paper.exam == .sat && paper.modules.count == 4
            ? "Reading and Writing  /  Math" : paper.title
        label(subtitle, margin, 154, 17)
        if paper.exam == .tsa {
            label("Historical Oxford format", margin, 177, 11)
        } else if paper.exam == .esat {
            label(paper.modules.count == 1 ? "Single module practice" : "Time each module separately", margin, 177, 11)
        }
        separator(196)
        label(answers ? "Worked answers" : "Question paper", margin, 234, 21, bold: true)
        label("\(paper.count) questions", width - margin, 234, 13, bold: true, right: true)
        var row: CGFloat = 276
        for module in paper.modules {
            if paper.exam == .sat && module.section == .math && module.number == 1 && paper.modules.count == 4 {
                label("10-minute break", margin, row, 11, bold: true)
                row += 30
            }
            label(module.title, margin, row, 11, bold: true)
            label("\(module.items.count) questions    /    \(module.section.minutes) minutes",
                  width - margin, row, 10, right: true)
            separator(row + 10, pale: true)
            row += 39
        }
        label(answers ? "Marking" : "Instructions", margin, row + 12, 14, bold: true)
        let notes = answers
            ? ["Mark against the form and module shown at the top of each page.",
               "Add the correct responses for a raw score out of \(paper.count).",
               "A raw score cannot be converted into an official admissions score."]
            : ["Work through each part in order. Observe its time limit.",
               paper.exam == .sat ? "Circle one letter or enter a numerical answer. Attempt every question."
                   : paper.exam == .esat && paper.modules.count > 1
                   ? "Use the answer sheet for each module. Mark only one circle per question."
                   : "Use the answer sheet on the next page. Mark only one circle for each question.",
               paper.exam == .sat ? "Use a calculator only in the Math section. This paper is non-adaptive."
                   : "Do not use a calculator. Use the space alongside the questions for working.",
               "Check your work before the allotted time ends."]
        for (index, note) in notes.enumerated() {
            label("•   " + note, margin, row + 40 + CGFloat(index * 20), 11)
        }
        if !answers {
            label("Name", margin, height - 104, 11, bold: true)
            separator(height - 96)
        }
        label("Independent practice material. No affiliation with the test provider.", margin, height - 65, 10)
    }

    private func responseSheet(for module: AdmissionsModule? = nil) {
        let heading = module.map { "Answer sheet   /   \($0.title)" } ?? "Answer sheet"
        begin(heading)
        label(heading, margin, y, 18, bold: true)
        label("Use a pencil. Fill one circle per row and erase any changes completely.", margin, y + 24, 11)
        let groups: [(String, ArraySlice<AdmissionsItem>)]
        if paper.exam == .tsa || paper.exam == .esat {
            let items = module?.items ?? paper.modules[0].items
            let split = (items.count + 1) / 2
            groups = [("Questions 1 to \(split)", items.prefix(split)),
                      ("Questions \(split + 1) to \(items.count)", items.dropFirst(split))]
        } else {
            groups = paper.modules.map { ($0.section == .applications ? "Paper 1" : "Paper 2", $0.items[...]) }
        }
        let groupWidth = (lineWidth - 28) / 2
        for (index, group) in groups.enumerated() {
            let left = margin + CGFloat(index) * (groupWidth + 28)
            label(group.0, left, 139, 12, bold: true)
            for (row, item) in group.1.enumerated() {
                let baseline = 166 + CGFloat(row * 24)
                label(String(group.1.startIndex + row + 1), left, baseline, 11, bold: true)
                for (offset, letter) in "ABCDEFGH".prefix(item.choices.count).enumerated() {
                    let cx = left + 36 + CGFloat(offset) * 26
                    pdf.setStrokeColor(rule)
                    pdf.setLineWidth(0.65)
                    pdf.strokeEllipse(in: CGRect(x: cx - 8, y: height - baseline - 4.5, width: 16, height: 16))
                    label(String(letter), cx - 3.2, baseline, 9)
                }
            }
        }
    }

    static let mathReferenceRows = [
        ("Circle", "Area = πr²     Circumference = 2πr     Diameter = 2r"),
        ("Rectangle", "Area = length × width"),
        ("Triangle", "Area = base × perpendicular height / 2"),
        ("Right triangle", "a² + b² = c², where c is the hypotenuse"),
        ("45°, 45°, 90° triangle", "Side lengths in increasing order are x, x, x√2."),
        ("30°, 60°, 90° triangle", "Side lengths in increasing order are x, x√3, 2x."),
        ("Rectangular prism", "Volume = length × width × height"),
        ("Right circular cylinder", "Volume = πr²h"),
        ("Sphere", "Volume = 4πr³ / 3"),
        ("Right circular cone", "Volume = πr²h / 3"),
        ("Pyramid", "Volume = base area × perpendicular height / 3"),
        ("Angles", "A full turn is 360° or 2π radians. Triangle angles total 180°.")
    ]

    private func mathReference() {
        begin("Math reference")
        label("Math reference", margin, y, 18, bold: true)
        label("Use these relationships in either Math module.", margin, y + 26, 12)
        for (index, row) in Self.mathReferenceRows.enumerated() {
            let baseline = 150 + CGFloat(index * 47)
            separator(baseline - 24, pale: true)
            label(row.0, margin, baseline, 11, bold: true)
            label(row.1, margin + 158, baseline, 12)
        }
    }

    private func columnDivider(from top: CGFloat) {
        pdf.saveGState()
        pdf.setStrokeColor(rule)
        pdf.setLineWidth(0.6)
        pdf.setLineDash(phase: 0, lengths: [1, 3])
        pdf.move(to: CGPoint(x: width / 2, y: height - top + 12))
        pdf.addLine(to: CGPoint(x: width / 2, y: 62))
        pdf.strokePath()
        pdf.restoreGState()
    }

    private func begin(_ title: String) {
        columnX = margin
        if page > 0 { pdf.endPDFPage() }
        page += 1
        pdf.beginPDFPage(nil)
        pdf.setFillColor(ink)
        label("\(paper.exam.rawValue)   /   \(answers ? "Worked answers" : "Practice")",
              margin, 36, 10, bold: true)
        label(title, width - margin, 36, 10, right: true)
        separator(47)
        separator(height - 39)
        label("Keldin    /    Unofficial practice    /    \(paper.form)", margin, height - 22, 9)
        label(String(page), width - margin, height - 22, 10, bold: true, right: true)
        y = 75
    }

    private func place(_ item: AdmissionsItem, number: Int, draw: Bool) throws -> CGFloat {
        let indent: CGFloat = twoColumns ? 0 : 34
        let x = columnX + indent
        let available = columnWidth - indent
        let size: CGFloat = paper.exam == .tmua ? 14 : 12
        var distance: CGFloat = twoColumns ? 24 : 0
        if draw {
            if paper.exam == .sat {
                if twoColumns {
                    pdf.setFillColor(light)
                    pdf.fill(CGRect(x: columnX, y: height - y - 5, width: columnWidth, height: 18))
                }
                pdf.setFillColor(ink)
                pdf.fill(CGRect(x: columnX, y: height - y - 5, width: 25, height: 18))
            }
            label(String(number), columnX + 5, y, 11, bold: true, inverse: paper.exam == .sat)
        }
        if answers {
            let answer = item.choices.isEmpty ? "Answer: " + item.key : item.key
            if draw { label(answer, x, y, 12, bold: true) }
            let inset: CGFloat = item.choices.isEmpty ? 0 : 30
            if item.choices.isEmpty { distance += 20 }
            distance += try paragraph(item.explanation, x: x + inset, top: y + distance,
                                      width: available - inset, size: 12, draw: draw)
        } else {
            distance += try paragraph(item.stem, x: x, top: y + distance, width: available, size: size, draw: draw)
            distance += paper.exam == .tmua ? 24 : 10
            if item.choices.isEmpty {
                if draw {
                    label("Answer", x, y + distance + 8, 11, bold: true)
                    pdf.setStrokeColor(ink)
                    pdf.stroke(CGRect(x: x + 56, y: height - y - distance - 15, width: 120, height: 24))
                }
                distance += 27
            } else {
                for (letter, choice) in zip("ABCDEFGH", item.choices) {
                    if draw { label(String(letter) + (twoColumns ? ")" : ""), x, y + distance, 11, bold: !twoColumns) }
                    let offset: CGFloat = twoColumns ? 19 : 28
                    distance += try paragraph(choice, x: x + offset, top: y + distance,
                                              width: available - offset, size: size, draw: draw)
                    distance += twoColumns ? 1 : (paper.exam == .tmua ? 18 : 8)
                }
            }
        }
        return distance
    }

    private func separator(_ at: CGFloat, pale: Bool = false) {
        pdf.setLineWidth(pale ? 0.8 : 0.65)
        pdf.setStrokeColor(pale ? light : rule)
        pdf.move(to: CGPoint(x: margin, y: height - at))
        pdf.addLine(to: CGPoint(x: width - margin, y: height - at))
        pdf.strokePath()
    }

    // Keep each face and size alive until the document closes. Under memory
    // pressure Quartz can otherwise embed a separate subset for every label.
    private var fonts: [String: [CGFloat: CTFont]] = [:]

    private func string(_ value: String, _ font: String, _ size: CGFloat, inverse: Bool = false) -> NSAttributedString {
        let face: CTFont
        if let cached = fonts[font]?[size] {
            face = cached
        } else {
            face = CTFontCreateWithName(font as CFString, size, nil)
            fonts[font, default: [:]][size] = face
        }
        return NSAttributedString(string: value, attributes: [
            .init(kCTFontAttributeName as String): face,
            .init(kCTForegroundColorAttributeName as String): inverse ? CGColor(gray: 1, alpha: 1) : ink
        ])
    }

    private func label(_ value: String, _ x: CGFloat, _ top: CGFloat, _ size: CGFloat,
                       bold: Bool = false, right: Bool = false, inverse: Bool = false) {
        let line = CTLineCreateWithAttributedString(string(value, bold ? "Arial-BoldMT" : "ArialMT", size, inverse: inverse))
        let shift = right ? CTLineGetTypographicBounds(line, nil, nil, nil) : 0
        pdf.textPosition = CGPoint(x: x - shift, y: height - top)
        CTLineDraw(line, pdf)
    }

    private func paragraph(_ value: String, x: CGFloat, top: CGFloat, width: CGFloat,
                           size: CGFloat, draw: Bool, font: String? = nil) throws -> CGFloat {
        let text = string(value, font ?? serif, size)
        let typesetter = CTTypesetterCreateWithAttributedString(text)
        var offset = 0
        var advance: CGFloat = 0
        while offset < text.length {
            let count = CTTypesetterSuggestLineBreak(typesetter, offset, width)
            guard count > 0 else { throw CocoaError(.fileWriteUnknown) }
            if draw {
                let line = CTTypesetterCreateLine(typesetter, CFRange(location: offset, length: count))
                pdf.textPosition = CGPoint(x: x, y: height - top - advance)
                CTLineDraw(line, pdf)
            }
            offset += count
            advance += size * 1.32
        }
        return advance
    }
}
