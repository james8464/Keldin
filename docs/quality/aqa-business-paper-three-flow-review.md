# AQA Business Paper 3 mark scheme flow

The [June 2023 AQA mark scheme](https://filestore.aqa.org.uk/sample-papers-and-mark-schemes/2023/june/AQA-71323-MS-JUN23.PDF)
uses its opening pages for examiner instructions. Keldin's practice scheme
does not need to reproduce that internal workflow. Its old layout put two short
paragraphs and repeated boilerplate on separate pages.

The versioned Business Paper 3 policy brings the guidance together without
changing the tasks, marks, or marking statements. The verifier binds the PDF to
the assessment package, the original seeded case, and the printed questions in
order. Each printed tariff and marking statement must appear under its own
question. Pages must be nonempty A4, and the page bodies must match the canonical
render. An unmarked historical package still uses the old measured layout.
Paper 1 and Paper 2 retain their own policies.

Four offline seeds passed. The regression controls cover partial markers,
removed marking credit, blank pages and the legacy layout. In the seed 123
comparison, the new scheme had 12 pages rather than 14. Its cover and ten marking
and appendix page bodies matched the old rendering at 72 dpi, excluding footer
numbering. The new guidance and first marking page were inspected visually.
A separately retained, pre-policy package from the signed lifecycle preview
also passed the measured 14-page fallback without changing the original files.

Read-only review covered the Business policy patch and read these two complete
files at the recorded source hashes. It found no critical or important issue.
These records do not qualify live AI generation, prove official equivalence,
or cover the full codebase.

| File | SHA-256 |
| --- | --- |
| `Backend/Core/mark_scheme_front_matter.py` | `ab2ca0ca2dd17f38781caa973e9f6b66a8249d8ae808c412b06a712c9b87bf1a` |
| `tests/test_business_scheme_pagination.py` | `aaf08a3873dacf1c46516295e3d9bedfb3ddfbaf676c3bdbd61c6ffbf7877649` |
