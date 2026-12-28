# PDF runtime review · 20 December 2026

## Scope and distribution

Keldin's UK generators still draw through ReportLab. The release backend uses
[pypdf](https://pypi.org/project/pypdf/6.21.4/) under BSD-3-Clause for PDF
objects, [pdfminer.six](https://pypi.org/project/pdfminer.six/20260107/)
and [pdfplumber](https://pypi.org/project/pdfplumber/0.11.11/) under MIT for
page analysis, and [pypdfium2](https://pypi.org/project/pypdfium2/#license)
with PDFium for rendering. The binding offers BSD-3-Clause or Apache-2.0.
PDFium has a BSD-style licence and additional third-party notices that must
accompany the binary. The packaging script includes the wheel's licence tree.

PyMuPDF remains a development dependency for independent test fixtures,
legacy analysis and the archived French pipeline. The frozen backend excludes
those modules. A build-only environment loaded all seven UK generator families
without PyMuPDF or fitz installed. The release checker inspects the native
files and the Python archive. Check the actual signed distribution again before
uploading. The licences of models, reference material and fonts remain separate.

## Review evidence

The following files were reviewed in full for the migration. Each path is
relative to the project root.

| File | Behaviour examined and remaining limits |
| --- | --- |
| `Backend/Core/pdf/__init__.py` | Checked the public types and document factory. The factory accepts PDF bytes or a local path. File format selection is PDF-only. |
| `Backend/Core/pdf/document.py` | Traced strict parsing, encryption and cross-reference handling, crop and rotation conventions, nested resources, widget bounds, cloning, metadata, transforms and close paths. Repeated private reads release per-page layout data. This adapter implements the subset Keldin consumes. |
| `Backend/Core/pdf/geometry.py` | Checked top-left point coordinates, width, intersection, containment, degenerate rectangles, finite checks and unions against image and answer-field clearance cases. |
| `Backend/Core/pdf/layout.py` | Followed paint order, graphics state, images, text, colour and coordinates. Separate logical runs rejoin adjacent font changes. The CS operators use short ActualText spans with vector ink. Painting evidence remains separate from logical runs. Arbitrary PDF reading order and semantic accessibility are outside this comparison. |
| `Backend/Core/pdf/raster.py` | Checked scale, pixel limits, crop offsets, bitmap lifetime and locking around native PDFium calls. The raster paths provide evidence and thumbnails. They do not flatten the exported PDF. |
| `Backend/Core/pdf_accessibility.py` | Checked staged writes, existing tag preservation, page references, parent tree indices, marked content, document language and failure cleanup. Each page has a section. This does not certify PDF/UA or logical reading order. |
| `Backend/Core/pdf_text.py` | Checked page range conversion, form-feed separators, visible font filtering and closure on exceptional exits. Text-only inspection does not request image payloads. |
| `Backend/Core/document_dsl/reportlab_backend.py` | Checked component dispatch, table and line fitting, diagram and plot coordinates, progress deadline, validation of a staged PDF and atomic replacement. Page progress checks do not interrupt a blocked third-party drawing call. |
| `tests/test_preview_raster_order.py` | Checked real raster fixtures, masks, painting order, malformed rectangles, unknown sequence numbers, event limits and input immutability. Fault injection targets the shipped reader. The fixture writer is independent. |

## Comparison

The baseline was the previous packaged preview matrix. The comparison paired
files by subject, paper and filename, then rendered each page with the same
independent reader at 144 DPI in RGB. It checked the five page boxes, extracted
text, structure-tree presence, encryption and repair status separately.

The first complete comparison matched the text on 1,036 pages. The Edexcel
question sheets had small rounding differences in the A4 placement matrix.
Using the measured print registration in native PDF coordinates made the
three papers match. In the packaged rerun all 49 PDFs across 21 routes
matched the baseline on every page for rendered pixels, extracted text and
page boxes. The documents retained structure trees and opened without repair
or a password. Different stream compression and PDF object identifiers are
expected. This evidence covers the fixed previews only.

Relevant regression suites include `test_pdf_validation.py`,
`test_pdf_image_geometry.py`, `test_pdf_widget_clearance.py`,
`test_preview_raster_order.py`, `test_custom_assessment_evidence.py`,
`test_document_dsl.py`, `test_render_transaction.py` and
`test_uk_preview_presentation.py`. Repeat the
[release checks](../MAC_APP_STORE.md) on any replacement dependency set.
