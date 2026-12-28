# Live generation review, 27 December 2026

The following changes address defects found while tracing rejected items. They do not certify any live route. A route still needs a complete live run with its own reviews, package and PDF receipts.

## Generation and repair

An Edexcel retry used to repeat the request after the same rejection. Each attempt now uses the blueprint seed and attempt number. The output example reflects the actual question parts and the fixed graph. The validator sees the attempted text before any fallback, so a wrong command or incomplete figure and extract reference produces actionable feedback. Replay checks the same wording. Repair changes one item but keeps the entire original section available for both reviews. Tests exercise incorrect citations, saved responses, deterministic retry seeds and recovery of a shared extract.

The Edexcel and AQA Computing prompt versions and shared review version isolate new work from older checkpoints. Tests preserve the prior files and check that explicit replay still follows the source rules.

## Review evidence

The choice editor receives the independent working separately from the printed question. The Accounting corrections explain why Sales stays unchanged and why the profit figure precedes finance costs. The editor can reject a faulty step, missing information, incorrect answer or ambiguous set of options. Earlier Accounting previews and stored difficulty evidence were checked for compatibility.

The AQA Economics reviewer identifies the numbered criterion that requires a supported judgement. Its text must contain the relevant term and a separate review still checks whether a reasoned opposing view earns credit. Missing, irrelevant or out-of-range selections fail. Diagram review checks each axis against the credited direction.

AQA Computing Paper 2 asks about the numbered categories in Figure 1 without printing the names needed for the preceding blanks. The new question needs the figure. Earlier wording keeps its existing solver. An inline partial-application task defines its function locally. The shared text remains visible for checking. The workload reviewer receives the private credit, worked solution, required operations, step range and time range. Copying the complete multiword marking text into a shared stem blocks the review. All nine workload checks still apply.

OCR Computing now asks about an idle core while an independent task is still running. For a discussion with multiple background faults, the solver and editor identify the fault named in the question. A decomposition answer needs an actual handoff. The editor retains the case, marking evidence and authority to reject.

## PDF reader

The reader adds separators between pages only. The last page ends at the end of the joined UTF-16 text. The page limit, text limit and cancellation checks remain in place. The regression checks page ranges and joined text in the supported language settings.

## Native provider and job state

A manual refresh clears previous readiness just as a background check does. A failed event or incompatible handshake invalidates the batch. An incompatible backend cannot publish a paper by following its error with a completion message. A missing prepared model closes its own generation history entry before offering a download. The native tests cover stale readiness, incompatible completion and cancellation during recovery.

Reopened PDFs go through the bounded regular-file reader with the same 32 MiB ceiling as generated PDFs. Tests cover an ordinary PDF, a symbolic link, a sparse oversized file and access failures. The limit is checked on the open descriptor before reading.

## Mark allocation and private solutions

The shared generated-question schema accepts integer marks only, including assessment-objective allocations and each structured mark. Booleans, digit strings and floating-point values fail on authoring or checkpoint recovery. Valid saved JSON still loads. Where the OCR computing reviewer needs solution steps, the prompt labels them as private and keeps them after the printed text.

## Additional checks from source review

- Numeric precision instructions are checked separately from quantities. A rewritten multiple-choice question can retain or omit its original introductory context year. A change of year or an added duplicate still fails. Calculation years remain required.
- Cache discovery and setup use the same MLX weight checks, including the bounded index, file types and numbered shard sequence. An incomplete model cannot be announced as offline-ready.
- A manual calibration approval requires nonempty text for the reviewer, role and date. A fairness screen needs a comparison on every item and no flagged pair. The calibration policy remains a draft.
- French reports reject ambiguous or empty identifiers before looking up the check for a question. The native reader bounds manifest, package and PDF sizes on an open descriptor before allocating the data.

The selected-response validator rejects reversed performance measures and impossible combined income shares. The SQL grammar rejects reserved operators such as UNION as unquoted aliases. Existing valid COUNT aliases remain supported. Tests cover each refusal and valid forms.

Practice import respects the copying permission on an unlocked PDF. The test writes a restricted fixture and checks the permission before attempting import. The accessibility smoke test closes its window after inspection.

The Edexcel cost and revenue question now gives the firm's objectives only. The student must derive the two marginal conditions, their relative positions and the direction of movement of the curves. The private marking criteria and valid option remain in the scheme. A regression checks the public source independently.

The calibration command refuses report or export destinations that refer to an input file, including hard links. A report cannot replace a dataset inside its storage directory. The existing atomic JSON writer publishes a report without truncating the previous file in place.

OCR Economics Paper 3 validates the authored trade elasticity question at position 21 alongside the locked retrieval questions. It derives the answer from the printed prompt and choices and checks the seeded position and exact credit. Both PDF renderers accepted the completed fixture. Missing, moved, unmarked, relabelled, draft, wrongly keyed and altered-credit variants failed before export.

The historical French report lists each expected question without a check and refuses multiple results for one question. The backend emits exactly one check per question. The native tests cover both orderings of conflicting pass and failure records.

The demand schema now requires the topic focus and recognises the judgement operation and sequence mode already used in the checked-in profiles. The full profile document passed validation. For the credit sale the editor sees the existing sales credit and the effect of entering a second one. The question, answer key and rejection criteria are unchanged.

Final regression cases exercise checkout revision output, oversized model metadata, incomplete SQL aggregates, malformed classification slots and command changes on tasks without a source. The size boundary uses a small temporary test limit. Production limits and reviewer decisions are unchanged.

## Resuming compact reviews

A compact editor can make one review call inside a batch stage. A compact author can likewise make a component call inside an authoring stage. Recovery now recognises both cases. Only a single validated response can be saved. The digest includes the actual request, and a replay must pass the original validation again. Tests cover an editor veto, successful reopening, changed seeds and a stage with two component requests. The live local Accounting check reopened Paper 1 question 08 and Paper 2 questions 01 and 02. Each used one model call and one validated replay. These checks do not qualify a full paper.

UK recovery files now have a 32 MiB limit. Reads check the open file and bound the number of bytes read. Writes check the temporary file before replacing saved work. The tests cover the exact boundary, an oversized file, a directory in place of a file and a file that grows during reading.

## Evidence for assessing workload

A workload review must distinguish the question a student sees from the solution used to check it. The revised prompts separate them and include the relevant printed figures or extracts and the reference requirements for the task. The regression cases include the circular queue question, index data and the OCR extract. They also check that unrelated metadata stays out and a failed shortcut check still overrides a positive verdict. The shared review version changed so accepted items from the earlier prompts cannot carry over. Earlier recovery files are left intact.

## Follow-up on 28 December

In OCR Computing, the workload editor now checks the work required for each part of the answer. A three-mark processor question has three separate explanations. Paper 2 question 1(c) now asks students to derive both effects of equality from the supplied code. It refers to line 03 without giving the original comparison or its result. Current and historical wording require the same strict comparison in the printed program, and the same two points earn credit. A PDF test checks the numbered code and the question together.

The Business solver now explains how the product category narrows the Ansoff matrix to two strategies and how the market category selects one. Tests check all four combinations and reject missing or duplicated correct choices. The private working contains no proposed option letter. The answer key, student wording and model veto remain unchanged. Earlier saved review decisions remain separate.

The historical Paper 2 preview digests cover seeds 2, 123 and 270100. Rebuilding with the original question 1(c) reproduced all three earlier digests. Comparing the two serialised blueprints for each seed showed the question text was the only difference. The updated digests still check the exact prompt. The duplicate checks and Paper 1 baseline are unchanged.
