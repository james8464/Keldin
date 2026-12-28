# Backend review and regression checks, 23 December 2026

The scope below refers to the working files immediately before this pass. Review of a changed path in the project ledger records the change and its evidence. It does not certify every line in that file.

## Manual inspection

- The independent solver (3,142 lines), French pipeline (4,339 lines) and French renderer (1,250 lines) received full reads of their original text. Subsequent inspection focused on edits.
- Model review covered lines 591–674, 717–854, 1006–1032, 1060–1119, 1588–1661, 1807–1840, 1868–1944, 2174–2265, 2314–2845, 4199–4285 and 5416–7923. Offline comparisons matched 598 workload and 192 editorial request and result pairs using deterministic replies.
- Focused review covered checkpointed question review, the Computer Science contract solver, layout geometry and PDF page ownership. This included syntax tree inspection and selected source ranges. Other modules still need manual review.

Further review covered all lines of the updated AI assessment, model review and Computer Science contracts modules, including the subsequent corrections. The OCR trace review now checks that the printed code and array match the verified computation. Cached items require the same demand profile as new work when difficulty checks are mandatory.

## Checks by path

- `Backend/Core/providers.py` — Separated authoring, review, difficulty, credit and exam-specific schema fields. Checked trusted requests, choice constraints and reasoning budgets.
- `Resources/computer-science/aqa/generator/cspapergen/generator.py` — Separated the fixed program task group from random draws and question assembly. Checked ordering of tasks and random state.
- `Resources/computer-science/aqa/generator/cspapergen/topic_bank.py` — Separated the three topic builders. Preserved topic selection, random calls and unsupported topic rejection.
- `Resources/economics/ocr/generator/ocregen/generator.py` — Kept the printed data-response prompt and scheme together in one helper. Reviewed reference and authoring context mutations.
- `Backend/Core/ai_assessment.py` — Separated subject dispatch from checkpoint and approval handling. Checked rejection propagation, missing demand profiles, strict similarity limits and invalid numeric values.
- `Backend/Core/france/pipeline.py` — Read the complete original pipeline and separated generation and replay stages. Checked identity, incomplete packages and rejection handling.
- `Backend/Core/france/rendering.py` — Read the complete original renderer and split material and assessment rendering. Checked PDF rendering and page flow.
- `Backend/Core/independent_solver.py` — Read all original solver routines. Separated request selection, reasoning and answer assembly and tested incomplete OCR marking credit.
- `Backend/Core/layout_master.py` — Checked fixed text, page geometry and both rewrite paths. Bounded coordinate reads and verified save failure leaves original bytes intact.
- `Backend/Core/pdf/document.py` — Traced reader and writer page ownership. Clone before a page box edit and verify geometry and vector paths in the reopened PDF.
- `Backend/Core/model_review.py` — Separated workload, editorial and difficulty decisions. Checked offline prompt parity and invalid costs and printed chart values. Verified OCR trace code and zero-based indexes.
- `Backend/Core/subjects/computer_science_contracts.py` — Decomposed the contract solver into ordered handlers. Checked typed inputs, invalid hash passes and precedence. Rejected malformed diagrams and unknown credit scopes.
- `tests/test_layout_master.py` — Exercises single-use and unbounded inputs, layout errors, graphics restoration, vector preservation, page totals and atomic failure.
- `tests/test_solved_question_review.py` — Checks approval and rejection outcomes through subject dispatch and checkpoint decisions using deterministic responses.
- `tests/test_solver_reconciliation_paths.py` — Checks solver reconciliation paths including truncated multistep credit and invalid response structures.
- `tests/test_france_pipeline_paths.py` — Exercises generation and replay rejection paths and French paper rendering with local fixtures.
- `tests/test_workload_review_paths.py` — Checks workload and editorial boundaries with offline replies, including missing costs and incorrectly typed printed sales evidence.
