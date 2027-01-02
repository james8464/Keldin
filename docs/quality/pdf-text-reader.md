# Document text reader and compact AI review

In Documents, choose **Read text** to open the current PDF as one selectable text area. VoiceOver users can navigate by text, or choose a page and use **Read page with VoiceOver**. This action requests a system announcement. The reading view does not send text to an AI provider or create a separate copy on disk.

The reader uses the PDF bytes that passed document access checks. It opens a separate PDFKit document off the main thread and respects the document's copying restrictions. It refuses documents over 1,000 pages or four million UTF-16 units. Empty pages have an explicit message. PDFKit supplies the text order. Scans, graphics and table relationships may require the original PDF.

## Implementation review

- `Backend/Core/providers.py` — Only the serial compact local decoder opts into fixed workload fields. Legacy and hosted clients retain their original schema.
- `Backend/Core/model_review.py` — Compact source reviews require nine typed fields and retain independent rejection.
- `Backend/Core/ai_assessment.py` — Invalidated prior cached reviews for the changed response format.
- `tests/test_model_review.py` — Checked all nine missing and negative responses, invalid verdicts, wrong types and unexpected fields.
- `macOS/Keldin/Features/Documents/DocumentPreviewView.swift` — Review action uses the already authorised document and resets on file change.
- `macOS/Keldin/Features/Documents/PDFTextReader.swift` — Checked background extraction, text and page limits, cancellation, page ranges and explicit VoiceOver delivery.
- `macOS/Keldin/Localizable.xcstrings` — Added French translations for page controls, accessible reading and unavailable text.
- `macOS/Tests/PDFDocumentAccessTests.swift` — Checked Unicode page boundaries, empty pages and invalid document refusal.
