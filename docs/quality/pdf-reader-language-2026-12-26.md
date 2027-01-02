# PDF reader language selection

A three-page PDF reproduced an accessibility defect in the Keldin XCTest host. With an English system language, both French and Canadian French returned English page headings and an English description of the empty page. All six assertions failed before the change. The French resources were present in the signed product.

The reader now resolves a LocalizedStringResource with the chosen locale for each heading, the empty-page message and the text area label. Changing the locale cancels the previous read, extracts again and recreates the native text view with the new ranges. The document text itself retains its original language. The existing page and UTF-16 limits apply to the localized output.

The 39 PDF document access tests passed with strict concurrency and warnings as errors. Assertions check English, French, Canadian French, Unicode boundaries, the exact accessibility label and the blank page. They verify the text supplied to VoiceOver. They do not verify pronunciation.
