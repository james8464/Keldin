# Apple Intelligence: nonempty solver answers

A locally signed Keldin build rejected its first Apple Intelligence response
for OCR Computer Science Paper 2, seed 270164. The failure was invalid JSON,
not a context overflow or an incorrect marking decision. Replaying request
construction without inference identified the request as the independent
solver. The supported decoder gate fell back to text because the answer
requires at least one character.

The backend now permits guided decoding for the solver's root answer with
integer minimum length 1. The helper removes that unsupported constraint
from the decoder's copy only. The prompt and the backend still use the
complete original schema. An empty answer remains invalid, and a refusal
does not trigger a mode switch or a retry.

The previous whole-file review of the helper remains documented in
[model download and packaging input review](model-download-and-packaging-input-review-2026-11-02.md).
An independent read-only delta review found no blocker. The Python tests
exercise the solver's actual output contract, empty and valid answers,
other operations, and unsupported bounds. The Swift tests confirm that the
decoder copy compiles while the original schema retains the length bound.
The focused backend group passed 250 tests; the helper passed 19 tests.
Neither result establishes full live-paper generation or exam quality.
