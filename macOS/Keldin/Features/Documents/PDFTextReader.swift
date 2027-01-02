import AppKit
import PDFKit
import SwiftUI

/// Extract from a private PDFKit instance so the displayed document stays on the main thread.
struct PDFReadingText: Sendable {
    let text: String
    let ranges: [NSRange]
    let locale: Locale

    var accessibilityLabel: String {
        String(localized: LocalizedStringResource("PDF text", locale: locale))
    }

    nonisolated init?(bytes: Data, locale: Locale) {
        guard let document = PDFDocument(data: bytes), !document.isLocked,
              document.allowsCopying, (1...1000).contains(document.pageCount) else { return nil }
        let fallback = String(localized: LocalizedStringResource(
            "This page has no extractable text.", locale: locale
        ))
        var output = ""
        var pages: [NSRange] = []
        var offset = 0
        for index in 0..<document.pageCount {
            guard !Task.isCancelled, let page = document.page(at: index) else { return nil }
            let heading = String(localized: LocalizedStringResource(
                "Page \(index + 1) of \(document.pageCount)", locale: locale
            ))
            let body = page.string?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
            let section = heading + "\n" + (body.isEmpty ? fallback : body)
            let separator = index == 0 ? "" : "\n\n"
            let start = offset + separator.utf16.count
            let length = section.utf16.count
            guard start + length <= 4_000_000 else { return nil }
            pages.append(NSRange(location: start, length: length))
            output += separator
            output += section
            offset = start + length
        }
        self.locale = locale
        text = output
        ranges = pages
    }

    func page(_ index: Int) -> String? {
        guard ranges.indices.contains(index) else { return nil }
        return (text as NSString).substring(with: ranges[index])
    }
}

struct PDFTextReader: View {
    let bytes: Data
    @Environment(\.dismiss) private var dismiss
    @Environment(\.locale) private var locale
    @State private var reading: PDFReadingText?
    @State private var loading = true
    @State private var page = 0
    @Environment(\.accessibilityVoiceOverEnabled) private var voiceOver

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("PDF text").font(.headline)
                Spacer()
                Button("Done") { dismiss() }.keyboardShortcut(.cancelAction)
            }
            if let reading {
                Text("Check the PDF for diagrams and table layout.").foregroundStyle(.secondary)
                ContinuousPDFText(reading: reading, page: page)
                    .id(reading.locale)
                HStack {
                    Button("Previous page") { page -= 1 }.disabled(page == 0)
                    Text("Page \(page + 1) of \(reading.ranges.count)").monospacedDigit()
                    Button("Next page") { page += 1 }.disabled(page + 1 >= reading.ranges.count)
                    Spacer()
                    if voiceOver {
                        Button("Read page with VoiceOver") {
                            guard let text = reading.page(page) else { return }
                            AccessibilityNotification.Announcement(text).post()
                        }
                    }
                }
            } else if loading {
                ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                Text("Text is unavailable for this document.").frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
        .padding(20)
        .frame(minWidth: 620, idealWidth: 710, minHeight: 380, idealHeight: 520)
        .task(id: locale) {
            loading = true
            reading = nil
            let task = Task.detached(priority: .userInitiated) { [bytes, locale] in
                PDFReadingText(bytes: bytes, locale: locale)
            }
            let result = await withTaskCancellationHandler { await task.value } onCancel: { task.cancel() }
            guard !Task.isCancelled else { return }
            reading = result
            loading = false
        }
    }
}

/// A single native text area lets VoiceOver read across page boundaries.
private struct ContinuousPDFText: NSViewRepresentable {
    let reading: PDFReadingText
    let page: Int

    func makeNSView(context: Context) -> NSScrollView {
        let scroll = NSTextView.scrollableTextView()
        if let view = scroll.documentView as? NSTextView {
            view.isEditable = false
            view.isSelectable = true
            view.isRichText = false
            view.font = .preferredFont(forTextStyle: .body)
            view.textContainerInset = NSSize(width: 12, height: 12)
            view.string = reading.text
            view.setAccessibilityLabel(reading.accessibilityLabel)
        }
        return scroll
    }

    func updateNSView(_ scroll: NSScrollView, context: Context) {
        guard page != context.coordinator.page, let view = scroll.documentView as? NSTextView else { return }
        context.coordinator.page = page
        let insertion = NSRange(location: reading.ranges[page].location, length: 0)
        view.setSelectedRange(insertion)
        view.scrollRangeToVisible(insertion)
    }

    final class Coordinator { var page: Int? }
    func makeCoordinator() -> Coordinator { Coordinator() }
}
