# AQA Computer Science Paper 1: exact recursive-call credit

The packaged offline preview asks for the first two calls made by a recursive
function, but the printed scheme only says that the argument decreases twice.
The structured key already holds both exact arguments. Both forms now use the
same derived values, and the printed scheme gives the exact calls in order.
The candidate prompt, function, two marks and structured key are unchanged.

The defect reproduced on three seeds before the repair. The changed tests check
the prompt, structured key, point count and actual scheme PDF. The related
44 tests also cover candidate pages, electronic response continuation and
reference programs.

For seed 26080108, the old packaged preview contained 10 question pages,
40 response pages with 39 fields, two preliminary pages and 17 scheme pages.
All 69 were viewed in contact sheets. The local AQA 7517/1 June 2025 question
paper and scheme were viewed as comparators. The official sample includes
material repeated for navigation, deliberate blank pages, multiple supported
languages, and longer interdependent tasks. Keldin's shorter PDF and its much
sparser per-part response pages are not evidence of comparable difficulty,
timing or exact format. No blank page or copied official material was added.

The corrected source preview matches 68 of the 69 packaged-baseline pages
in order, raster, geometry and text at 100.8 dpi, with byte-identical program
and practice data. Only mark-scheme page 8 changed; it was inspected
separately. The two point lines show `value(4)` and `value(3)` for the
preview's `n = 5`. No hosted or local model was called. This is a scoped
layout and answer-key repair, not fresh live quality or full print acceptance.

## Independent check on the printed function

A live 4K Ollama continuation with seed 270248 passed the graph trace and
both timing questions, then stopped at Q5.1. The model's two argument values
disagreed with the key, and no PDFs were published. Memory pressure was normal.

The solver now matches the bounded printed `value` listing and reads the
starting argument from the question. It derives both decrements without
executing the listing. The structured key and the two printed credit lines
must agree with the computed arguments. Tests cover both source variants
(`n = 5` and `n = 6`), a changed function, and contradictory marking. The
candidate content, renderer and difficulty review are unchanged.

## Assembled paper review

The same controlled continuation then passed all 39 reference-demand checks
but stopped before publishing. One assembled-review request needed 3,388
input tokens and 1,024 reserved output tokens, beyond the verified 4,096
available. No truncation or shortened output allowance was used.

Paper 1 now uses the staged paper reviewer with packets capped at 8,000
UTF-8 bytes. It still checks answer leakage, duplicate demand, contradictions,
and marking consistency. Tests check that narrowing the packets preserves
every applicable pair of evidence references. The retained generated paper
plans five within-item and 24 cross-item requests; the largest packet contains
7,686 bytes. This byte limit is not a provider-token estimate. Transport still
refuses any request whose complete token allowance cannot be verified.
