# Provider, assessment and document review

## Generation

Examined endpoint parsing, solver response fields, constrained decoding, cancellation and response handling. Invalid authorities, ambiguous credentials and malformed ports now fail before a request. Legacy solver fields must be distinct nonblank strings. Apple batch tests cover isolated errors, cancellation, unavailable grammars, cleanup after oversized output and cold-load admission after a successful probe.

Ollama response checking is separate from submission. Ordinary errors retain the digest of the model response and bounded diagnostic metadata. The French authoring and recovery workflows require the exact failed response for private replay. Regression tests check both forms of French recovery and ensure the public failure text does not expose that content.

## Saved papers

Replayed French computing exercises and examined version and evidence typing, printed labels and altered content. Duplicate archived graph questions are now rejected. Numeric values cannot substitute for booleans in deterministic review receipts.

Tested Computer Science tasks and SQL contracts against altered questions, answer keys and structured data. INSERT diagnostics now distinguish an unknown column from a missing expected column.

## Document layout

Checked measurement and drawing together for split prompts, final marks, instructions with headings, answer lines, continuation pages and diagram labels. Continued questions now reserve the printed width of their label and retain just one continuation suffix. Diagrams route longer edges away from the text. Oversized components fail explicitly.

These checks do not establish live model quality, human examiner approval or interactive macOS behaviour.
