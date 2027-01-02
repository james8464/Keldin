# Backend performance review, 23 December 2026

## Scope

The inventory includes the Python bridge, backend and generator packages. Tokenisation, syntax analysis and compilation cover every file. The notes below describe the changes examined in detail. Static checks alone do not establish semantic correctness or live model qualification.

## Reproduction and trade-offs

Compare fresh processes on the same inputs, alternating versions. Measure PDF validation separately from model inference and rendering. Compare validation dictionaries, extracted words, blocks, spans, traces, drawings and bounding boxes page by page. When comparing rendered files, hold timestamps fixed or compare raster output and page geometry.

- On 15 saved PDFs totalling 272 pages the release checks produced the same results. Three alternating trials per version gave median validation times of 4.26 and 3.05 seconds. Median peak process memory fell from 151 to 92 MB. These are local measurements and vary with system load.
- The Edexcel comparison covered the three question papers with seeds 26080118 to 26080120. All 104 pages matched at 72 and 144 DPI. Rendering used about one sixth of the previous CPU time.
- Two AQA Computer Science papers and three banks used 403 wrapping calls instead of 898. Five-scheme median rendering fell from 77.37 to 62.36 ms. Peak traced Python allocation increased by about 1 KiB.
- Compare Accounting and Business models with validated rule timings across 120 seeds per paper. The Business 1 private rule copy costs about 0.17 ms per build and prevents a first-call timing discrepancy.
- Wrapping a 4,096-character unbroken word in a one-glyph column now performs bounded local searches. The regression test measures total characters submitted to the width function to avoid timing-sensitive assertions.

## Review notes

- `Backend/Core/assessment_objectives.py` — Compile the objective label expression once and preserve both word boundaries and strict allocation keys.
- `Backend/Core/benchmark.py` — Bound all eight system probes and use absolute macOS utility paths.
- `Backend/Core/document_dsl/text_layout.py` — Bracket each long word break locally to avoid measuring the remaining suffix on every line.
- `Backend/Core/generation.py` — Skip Git in packaged builds and outside checkouts, and use the system Git on macOS.
- `Backend/Core/model_review.py` — Dispatch by route and then by contract in the original order. Defer recall scans to eligible short questions and reject unsolved printed tasks explicitly.
- `Backend/Core/pdf/document.py` — Reuse document-local font resources while keeping page interpreters independent.
- `Backend/Core/pdf/geometry.py` — Use fixed slots for rectangle coordinates without changing mutability or coordinate ordering.
- `Backend/Core/pdf/layout.py` — Read newly painted characters from the existing aggregator sequence and retain the glyph ceiling and painting order.
- `Backend/Core/pdf_validation.py` — Release each layout after extracting evidence. Resolve font file names across pages, enforce finite geometry, track minimum image DPI, and stream overlap diagnostics.
- `Backend/Core/subjects/mathematics.py` — Use minimum selection for deterministic error reporting and reuse the set of rule codes.
- `Resources/accounting/aqa/generator/aqaaccountgen/case_data.py` — Use the exact monthly profit offset when searching for integral partnership allocations.
- `Resources/accounting/aqa/generator/tests/test_aqa_accounting.py` — Exercise the residual-profit search against full allocations.
- `Resources/business/aqa/generator/aqabizgen/financials.py` — Separate source input validation from financial position construction.
- `Resources/business/aqa/generator/aqabizgen/generator.py` — Compute financial data only where needed and initialise timings from a private validated rule.
- `Resources/business/aqa/generator/tests/test_aqa_business.py` — Check repeat generation, input ownership, invalid chart values and replay of legacy timings.
- `Resources/computer-science/aqa/generator/cspapergen/render_pdf.py` — Reuse measured lines within one marking task for fitting, splitting and drawing.
- `Resources/computer-science/aqa/generator/tests/test_mark_scheme.py` — Check printed mark scheme layout and bounded text wrapping work.
- `Resources/economics/edexcel-a/generator/pastpapergen/render_pdf.py` — Apply print placement and clipping directly around the existing page stream while retaining native PDF geometry.
- `Resources/economics/edexcel-a/generator/tests/test_render_pdf.py` — Verify page placement and registration, including source and question boundaries.
- `tests/test_backend_input_guards.py` — Ensure packaged and non-checkout paths never invoke Git.
- `tests/test_benchmark_duration.py` — Exercise command paths, timeout limits and fallback values without running real probes.
- `tests/test_document_dsl.py` — Count measured characters to detect repeated whole-tail scans.
- `tests/test_model_review.py` — Check invalid timing values and ensure unrelated tasks never search the recall catalogue.
- `tests/test_pdf_validation.py` — Require page-by-page layout release and reject non-finite text geometry.
- `tests/test_assessment_objective_validation.py` — Check nested case-insensitive labels and case-sensitive allocation keys against the selected policy.
- `Backend/Core/exam_blueprints.py` — Share the typed question and multiple-choice builders across three families. Resolve paper aliases once and deep-copy nested rules on every selection.
- `Resources/accounting/aqa/generator/aqaaccountgen/configs.py` — Keep the Accounting paper range at 1 to 2 with shared alias handling.
- `Resources/business/aqa/generator/aqabizgen/configs.py` — Keep the Business paper range at 1 to 3 with shared alias handling.
- `Resources/computer-science/ocr/generator/ocrcsgen/configs.py` — Keep the OCR Computing paper range at 1 to 2 with shared alias handling.
- `Resources/economics/aqa/generator/aqaecongen/configs.py` — Keep the AQA Economics paper range at 1 to 3 with shared alias handling.
- `Resources/economics/ocr/generator/ocregen/configs.py` — Keep the OCR Economics paper range at 1 to 3 with shared alias handling.
- `tests/test_exam_blueprints.py` — Check every supported alias, malformed variants, family limits and deep-copy ownership across five generators.
- `Resources/accounting/aqa/generator/aqaaccountgen/generator.py` — Represent signed variance directions alongside scalar answers in the declared answer type.
- `Resources/computer-science/aqa/generator/cspapergen/topic_bank.py` — Declare the neighbour set for each vertex before constructing the graph and matrix.
- `Resources/economics/edexcel-a/generator/pastpapergen/assessment_contracts.py` — Keep the quarter iterator distinct from other multiple-choice options in the same function.
