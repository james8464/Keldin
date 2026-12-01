# Smaller model tasks for Accounting Paper 2

Pilot the agreed workflow on AQA Accounting Paper 2. Keldin already builds the syllabus and marking blueprint, authors and checks one item per transaction, and saves each accepted item. Keep those boundaries and the final assembly and publication checks. The remaining large task in this path is the final cross-paper review, which normally sends complete questions and mark schemes together.

Increasing the model size would leave that request unchanged; replacing the item pipeline would duplicate safeguards it already has. Reuse the existing staged reviewer to split the final check by evidence and purpose: question-to-own-marking checks, cross-question answer leaks, and distinct-prompt duplication and contradictions. Limit encoded evidence to 8,000 UTF-8 bytes per packet. Do not truncate inputs, skip a check, change retry limits, or accept a false or unsupported citation. Existing item checkpoints remain reusable; review windows are bound to their actual request and format.

Apply the pilot to live Paper 2 only. Paper 1, offline previews, renderers, and unrelated families are unchanged. Lower request size is not a guarantee of lower model startup memory or correct questions. Recommendation requires a separate complete fresh live run and independent paper review.

Use the existing numbered evidence contract to keep the reply schema small as well. The model returns bounded integer references, not long quotes. Keldin still resolves every reference and checks its owner, source field and finding type before saving or acting on a verdict.
