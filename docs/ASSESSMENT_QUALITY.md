# Assessment quality and originality

## Release invariants

The generated paper is new content inside a fixed assessment contract. AI may
change wording, contexts, data, distractors, marking points, and indicative
content. It may not change:

- paper and section structure;
- question/option identity;
- marks and exact AO allocation;
- syllabus outcome;
- command-word demand;
- expected response time and answer mode;
- required source references and numeric invariants;
- multiple-choice option count and answer-key validity.

## Qualification evidence baseline

Qualification is reported as three independent levels: engineering validated,
visually calibrated, and empirically calibrated. The canonical evidence model is
defined by `Resources/qualification-schema.json`; the gates required for each
level are defined by `Resources/qualification-policy.json`. A live matrix run
writes one immutable manifest per paper and an aggregate manifest containing
only relative evidence references and hashes.

The catalogue covers seven generator families, 18 full papers and three AQA
Computer Science topic-practice banks. On 26 August 2026, all 18 full papers
passed live generation and release validation with `gemma4:12b` on Ollama.
A separate [fixed-seed comparison](qualification/2026-08-current-family-review.md)
against the local reference corpus passed the visual checks then in use.

Quality and History show historical results under **Earlier catalogue checks**.
See **Saved artifact checks** for results specific to the saved files.
The current build still needs a passing live run across all 21 routes and
visual qualification at 600 DPI. No generated form has a qualifying external
dataset of learner responses and marker assessments for empirical calibration.

The normal generation path fails closed if it cannot satisfy the contract after
bounded retries. It never silently substitutes the deterministic planning draft.

## Item transactions and two-pass generation

Each question is authored, validated, adversarially reviewed, and checkpointed
before the next local-model question starts. Hosted providers may execute
independent item transactions concurrently, but a rejected item is repaired in
isolation and cannot discard an accepted neighbour.

The first model call writes one newly authored item. The
prompt includes only the selected syllabus outcome, immutable blueprint,
per-question draft intent, exact output schema, a per-item numeric-token
contract, and the failure reason from an earlier attempt. A repair call also
receives only the rejected candidate and structured review issues.

The parser then verifies:

1. exactly one response per requested blueprint ID;
2. preserved numeric tokens where the renderer/source depends on them;
3. command-word presence and immutable metadata;
4. exact marks and AO point totals;
5. specific, distinct marking points;
6. unique and valid MCQ options;
7. material difference from the planning draft;
8. low similarity to every previously accepted item;
9. the same examiner-usable mark-scheme depth gate used by package release.

A separate, deterministic-temperature content-review call receives the frozen
blueprint, candidate item, and syllabus point. It reviews adversarially and must
explicitly approve factual correctness, mark coverage, source consistency,
ambiguity, grammatical scope, distractor exclusivity, and answer correctness
with no issue arrays. A missing, malformed, or negative review rejects the item.

A dedicated reference-demand call receives the candidate, the independently
derived solution trace and an immutable per-item demand contract. It estimates the demand band and number
of reasoning steps, then checks tariff, command-word depth, contextual
application, analysis chains, judgement and fit to the measured reference
profile. Both under-demanded and over-demanded questions are rejected. Repairs
receive the precise demand findings. Every live item must pass the same gate.
Because the selected model performs these passes, they are
model-assisted quality control, not an independent examiner review.

## Reference-demand calibration

`Resources/reference-demand-profiles.json` contains a versioned profile for all
18 full papers and three AQA Computer Science topic banks. The development tool
`tools/reference_demand_profiles.py` derives each full-paper profile from the
local relevant-paper corpus. It retains only aggregate mark bands, command-word
frequencies, derived demand proportions, document counts and a source
fingerprint—never question wording, extracts or source paths.

Schema version 2 also records mark-weighted demand, response modes, cognitive
operations, command/tariff pairing coverage and individual metric tolerances.
Item contracts specify lower and upper reasoning bounds, required operations,
completion-time ranges, scaffolding limits and resistance to superficial shortcuts.
The macOS Quality inspector presents these checks separately from empirical
calibration. Focused topic banks use broader form-level envelopes than full papers;
they are not represented as full-paper difficulty equivalents.

Generation uses the profile at three levels:

1. the authoring prompt receives an immutable item-level cognitive contract;
2. a separate model pass must approve the finished item's actual demand;
3. assessment-package validation compares the complete form's mark-band,
   command-word and demand distributions with the configured reference envelope.

Live publication fails closed if any item review or whole-form comparison fails.
Preview packages retain the report for diagnosis without claiming release
readiness. The package manifest records the profile fingerprint, source-document
count, distances and profile-file hash so a result remains auditable after the
profile changes.

Saved live evidence is revalidated with strict types and complete fields, its
reference fingerprint, reasoning bounds, timing and required operations. An
approval flag alone cannot bypass these checks. The matrix qualification tool
checks the reference-demand result even for previews and distinguishes successful
generation from a passing demand audit.

The live response parser requires each check explicitly; serialization cannot
turn omitted checks into positive evidence. Specialist solvers receive the
candidate-visible options and rendered stimulus data, not just a demand summary.
Their canonical answers are reconciled with the scheme before the difficulty
judge runs. Shared AO interpretation keeps generation and export targets aligned,
including Computer Science's legacy combined-objective labels.

Closed, source-constrained accounting calculations have deterministic independent
solvers for asset statements, ledger accounts, income statements and partnership
accounts. They recompute from source data without consulting draft answers. The
content and difficulty model reviews still run. Other calculations use the general
independent solver; its prompt recursively excludes draft-answer material.

Reference-demand success means the generated form matches observable structural
and cognitive patterns in the relevant papers. It does not establish equivalent
experienced difficulty. That remains an empirical claim requiring representative
student responses, qualified marker evidence and psychometric analysis, so the
empirical qualification flag remains separate and false until such evidence is
available.

Numeric values carry semantic roles. Assessment data is compared as a multiset
unless order is explicitly meaningful; marks, item IDs, figure/extract labels,
and pseudocode line labels are excluded from data comparison. Declared generated
fields are range-checked. Undeclared or changed quantities still fail closed.

Accepted items are written atomically to an output-local checkpoint identified
by the paper blueprint hash, seed, provider, model, and prompt version. A restart
revalidates and resumes them without another model call. An item written by an
older validation boundary that no longer passes is removed individually and
regenerated; valid neighbours remain intact. Identity drift rejects
the checkpoint instead of mixing generations. The checkpoint is deleted only
after the complete package publishes successfully; cancellation and failure
retain it.

High-risk deterministic subject rules run before model review. Current rules
include complete accounting costing, budgeting, variance, activity-based-costing
and limiting-factor identities, plus exchange-rate direction checks. Accounting
calculations retain immutable source figures and verified answers, expose a
separate method or accuracy point for every available mark, and use exam-standard
currency notation. This prevents a fluent reviewer response from approving a
two-step task at a higher tariff, a contribution calculated from profit, or a
reversed appreciation/depreciation effect.

## Mark-scheme quality

Marking guidance is data, not renderer prose. Structured marking points record:

- point text;
- awarded marks;
- assessment objective;
- acceptable alternatives;
- rejected answers;
- level descriptors where the question uses levels.

Every question mark must be traceable to this structure. The validator rejects
duplicate points, missing mark coverage, incorrect AO totals, generic empty
guidance, invalid keys, and schemes too sparse for the available marks.
Question papers and mark schemes are rendered from the same model, preventing
answer drift.

### AQA Computer Science examiner-feedback contract

AQA Computer Science Paper 2 and its topic-practice banks have additional
deterministic checks derived from teacher review and the published 7517 subject
content. They require:

- a worked calculation route and explicit final value for the digital-sound
  calculation;
- contextual database tasks spanning error correction, a joined aggregate
  `SELECT`, `INSERT`, precisely scoped `UPDATE`, and conditional `DELETE`;
- address, data, and control buses in fetch-decode-execute guidance;
- the six Boolean operations in mathematical notation rather than programming
  words or punctuation;
- functional-programming questions that visibly assess pattern matching,
  immutable data, recursion, and pure functions;
- context-linked compression marking points and a substantive floating-point
  interpretation task.

General marking principles appear once near the front of each mark scheme.
Question rows contain only item-specific guidance, alternatives, and credit
limits. The release validator rejects a package that loses any of the contracts
above, including after AI rewriting.

The registry also exposes 30-mark banks for data structures (`4.2`), databases
(`4.10`), and functional programming (`4.12`). A bank is a distinct assessment
kind with a topic identity, a written-response-only contract, and bounds of
three to twelve questions and 10 to 60 total marks. It uses the same originality,
mark-scheme-depth, typography, and release checks as a full paper, but does not
claim empirical difficulty calibration.

The release-depth gate also scales with response type and tariff. It requires
enough substantive credit points for the available marks, AO coverage matching
the blueprint, explicit method and accuracy guidance for calculations,
acceptable alternatives and credit limits where examiner judgement is needed,
question-bound source evidence for data response, and complete level
descriptors for levels-based extended responses. The assessment package keeps
the original question kind, AO allocation, evidence identifiers, and structured
scheme so these checks run before renderer-specific prose can disguise a thin
answer.

For levels-based schemes, deterministic normalisation supplies the invariant
examiner boilerplate for accepting another well-supported route and preventing
duplicate or unsupported credit when the model omits it. The model remains
responsible for the question-specific indicative content; the invariant marking
rules do not depend on model compliance.

PDF qualification separately rejects clipped or overlapping text and
unexplained content-free pages. OCR Economics mark-scheme overflow is allocated
across bounded continuation pages so every marking point remains present even
under adversarially long content. AQA Economics question tables omit repeated
front-of-document examiner instructions while retaining awarded, item-specific
points and descriptors that add to the shared tariff rubric. OCR Computer Science
prints explicit alternatives, allowances, exclusions, ignored details and
credit dependencies. Longer answers or guidance can continue in landscape
without losing text or moving the closing notice onto the wrong page format.
OCR Economics also preserves explicitly declared credit dependencies. Its
publication check rejects a dependency missing from the owning question or
printed under a different label. AQA Business Papers 2 and 3 print structured
credit conditions in the question's main scheme table, where the per-question
publication check verifies their presence and order.
Levels-based authoring now keeps accepted indicative criteria and their credit
conditions instead of silently truncating them after the rubric rows. Validation
still enforces the total marking-entry budget and separately bounds zero-mark
guidance. The review version changed so an older shortened checkpoint cannot be
reused as current acceptance evidence. AQA Economics also prints authored
marking text as literal text, including comparison symbols and ampersands.
The deterministic qualification matrix renders and validates every declared
role for all 18 advertised papers.

### Measured visual qualification

`tools/paper_fidelity_audit.py` compares each generated document with its local
reference at both document and page-role level. The registered comparison
separately measures stable furniture, text placement, and geometry so newly
authored question wording does not dominate the result. The versioned minima in
`Resources/fidelity-thresholds.json` cover every advertised family, question
paper, mark scheme, and observed page role. Supply `--thresholds
Resources/fidelity-thresholds.json` and an explicit `--print-profile ci` (300
DPI) or `--print-profile qualification` (600 DPI) to apply the floors. The audit
matches the actual raster DPI, print configuration, and scoring and extractor
versions before applying the floors. Unprofiled or 0-DPI results remain
diagnostic. When both checks fail, the report includes both threshold and
print-policy failures.

Use `--matrix-report PATH/matrix-report.json` to audit a matrix's specific
attempts. The tool verifies their route, artifact roles, and SHA-256 digests
without searching other attempts. Use `--generated-root` for historical
filename-based comparisons. Preview and historical runs report a comparison
verdict but never award a release pass. A passing PDF gate on preview fixtures
is not live-model or accessibility qualification.

For release-candidate PDF evidence, first run a fresh, complete matrix on a
normally configured Mac with an installed, admitted local model. Retain the
whole matrix directory (the receipts and outputs are checked together). For
example, set `KELDIN_RELEASE_MODEL` to the exact installed Ollama tag and run:

```bash
python -m tools.live_generation_matrix --provider ollama \
  --model "$KELDIN_RELEASE_MODEL" --output /path/to/candidate-matrix
python -m tools.paper_fidelity_audit --release \
  --matrix-report /path/to/candidate-matrix/matrix-report.json \
  --print-profile qualification --thresholds Resources/fidelity-thresholds.json \
  --json /path/to/candidate-fidelity.json
```

The release command refuses incomplete matrices, previews, changed model
digests and stale runtime sources. It compares the 18 full-paper pairs against
references and applies the same structural print policy to source inserts,
supporting files, and topic-bank PDFs without reference pairs. A PDF release-gate
pass is not approval to ship. Finish signed Direct and Store build checks, test
hosted provider consent and failure recovery using authorised accounts, and
retain representative physical print and VoiceOver results. Keep independent
examiner and empirical difficulty claims separate from this engineering acceptance.

A local Ollama response to a short probe confirms model availability, not
admission for a full paper. If the automation process cannot read the memory
sensor, run Keldin in a normal desktop session and use its memory check. Do not
substitute a raw Ollama response or bypass admission for release evidence.
During a paper, the backend rechecks transient high pressure or low memory
headroom before sending the next Ollama request. The checks use the same
limits on every attempt. Unavailable sensors and hard memory limits still
refuse immediately.

In the desktop smoke test on 3 December 2026, the compact Ollama model
started but did not complete a Computer Science topic bank. Both the standard
16K route and an 8K single-worker test preset stopped on memory admission.
No live paper or release evidence was published by those attempts.

On the next desktop pass, the built-in compact single-worker profile loaded
Qwen at an 8,192-token context. One attempt paused, and retrying the same
configuration from History reused its seed. A private checkpoint contained
five accepted authoring items, but a later quality check rejected the topic
bank. AQA Computer Science Paper 2 also stopped on a quality check. Neither
run exported a paper. Treat this as evidence that the route can reach quality
review, not as evidence that the compact model is qualified.

A follow-up reproduced an editor rejection of the software classification
mark scheme. The reviewer confused the accepted category synonym with a
product name. The editor now receives the printed diagram links and the
mark scheme distinguishes those cases explicitly. Written-response solver
prompts no longer include multiple-choice instructions. The revised AQA
checkpoint namespace preserves older files while allowing a same-seed rerun
under the new review rules. On the Mac, the new namespace admitted the
same-seed retry, but macOS still reported elevated memory pressure during
both the bank and Paper 2 retests. No full live output was accepted.
With the 30-second compact idle timeout, the bank resumed at question 2
before pausing again. A later Paper 2 attempt did enter independent review
but was rejected when the compact editor assumed an answer-option list that
the printed question does not supply. Do not treat either outcome as a
qualification pass.

For the compact AQA Computer Science route, fixed multipart questions are
reviewed one part at a time with the printed source and response format.
Approved parts survive a pause, but all parts must pass before the question
is accepted. The compact provider can wait through its idle lease when
memory pressure is transient. An unexplained negative verdict gets one fresh
review, not an automatic approval. Neither unverified content nor output
from an incomplete job is eligible for publication.

The next desktop replay passed all three parts of the first classification
question and stopped at the sampling question's marking review. The final
data-structures replay reused two approved questions. Its reviewer still
rejected part 1 of question 3 over the meaning of a missing link, although
the stem gives the missing-link marker. Neither route exported a paper.

On the compact fixed-part route, editorial findings now include a quotation
from the supplied item or specification. Keldin can validate the presence
of the quoted text, but that is not proof that the reviewer's interpretation
is correct. If none of the findings has a verified quotation, the same
material can be reviewed once more. A grounded rejection or a second
ungrounded response still blocks publication.

The compact fixed-task reviewer uses a small packet of the printed task,
source and marking. It does not receive rewrite instructions, empty
choice fields for written questions, or unrelated sibling tasks.
Named cross-references retain the named part. Ambiguous references keep
the other printed parts rather than silently dropping a dependency.
The final packet and checklist reduce the recorded Data Structures tree review
from 4,819 to 1,328 characters and the Paper 2 sound-sampling review from
5,283 to 2,010. Routine directions such as “show your working” are not
cross-references. Calculations identify the printed answer unit and distinguish
the final number from working instead of describing named result fields as
numbered blanks. When a verdict has no verified finding and needs a fresh
review, the retry retains exactly the same printed evidence but uses a
smaller response contract. It requires an explicit approval flag and an empty
findings list, or one finding with a category, verbatim quote and explanation.
A reported defect or malformed verdict does not become an approval.
Independent solving, difficulty review and export validation still apply.

On the verified Release build with one offline Qwen 2B worker, the
same-seed topic bank cleared all editorial checks and then stopped at
the first reference-demand check. Its saved AI rewrite had dropped the
queue representation, and the blind solution confused the front pointer
with the queue count. Paper 2 cleared the sampling and bitmap questions,
then failed to author a materially new fourth question without substituting
the regulated technology. Neither replay published artifacts.

The compact written solver now receives the printed task and evidence,
without the draft scheme. Its four-field response contract omits optional
examiner advice. It rejects nested JSON and blank entries as written
solution evidence. For the built-in dequeue task this reduces the solver
prompt from 2,250 to 803 characters. The compact demand prompt keeps the same target
operations, ranges and limits. It does not send receipt fingerprints to
the model, and the host still checks them. The compact authoring prompt
keeps the original technical task, immutable constraints and output shape,
without unrelated notes or duplicated review instructions. For the Paper 2
client-server task this reduced the base authoring prompt from 2,781 to
978 characters. The legal and circular-queue templates now retain their
seeded printed assumptions and are independently reviewed without an AI
rewrite. Changed or previously AI-authored copies cannot be reused as fixed
reviewed items. The existing independent reviews still decide whether the
result can be exported.

On the subsequent Release replay, Paper 2 approved questions 1–6
and stopped at editorial review of the stored-program question. The
Data Structures bank rejected the stale rewrite, approved the fixed
queue task editorially, and advanced to reference-demand review. Its
solver used the queue count but still described removing from the rear.
Reference-demand review also omitted the required `describe` operation.
Neither replay published artifacts. This verifies recovery and failure
handling on one offline worker, not a release qualification.

Both built-in circular-array parts now have deterministic solution and
mark-coverage checks. The contracts bind to the exact public tasks and
array/front/count representation. They check empty-queue handling, reading the
front before advancing it, modulo wraparound, decrementing the count and why
wrapped insertion reuses space. The demand receipt can verify that the printed
tasks explicitly call for a description and a causal explanation. That
evidence does not override a reviewer’s rejection or any timing, scaffolding,
reasoning-range or other demand check.

The stored-program Paper 2 question is independently reviewed without a
rewrite. The six-mark instruction-cycle part explicitly asks for all three
stages and when the program counter advances. Its marks and marking points
are unchanged. The printed Paper 2 IPv4 question keeps its six required
approaches and twelve marks. It is independently reviewed without a rewrite,
expands NAT as network address translation, and separates it from packet
filtering in the marking guidance. The compact reviewer distinguishes
levels-based indicative examples from compulsory coverage when a question
actually uses levels.

The latest same-seed desktop checks on one offline worker cleared all of
Paper 2's first nine editorial questions. Question 10 still failed when a
rewrite changed the protected compression scenario. The Data Structures
bank passed the dequeue part and solved the wraparound part without a model
call. Its independent demand reviewer nonetheless reported zero reasoning
steps for the wraparound explanation, below the calibrated minimum. Neither
check exported a live paper. On this build, 869 targeted regressions, three
packaged previews, and the local App Store preflight passed.

The compression task now keeps the printed medical scan scenario and
lossless-compression marking dependency through independent editorial review.
For fixed source tasks, the compact demand reviewer receives the verified
operations and reasoning derived from the printed task, then judges the
original tariff, timing, scaffolding and other qualitative requirements.
The receipt records the comparable exam allocation of 1.5 minutes per mark
and is revalidated against the current candidate at export. The solver
derives the answer from candidate-visible data. Reconciliation checks the
separate marking criteria and accepted numerical alternatives.

When a staged Computer Science bank review flags a same-item leak or credit
mismatch, a focused second check reads the printed item and its examiner
guidance in separate fields. A confirmed finding must cite verbatim printed
evidence. The recheck keeps cross-item findings, validation and the export
gate in force. Stored receipts are verified in both their in-memory and
serialized forms.

The scoped stored-program credit review still requires two explicit model
decisions over the exact answer and printed point, with complete allocations.
The compact reviewer receives one criterion at a time. The verifier retains
the exact input quotations in each decision. The offline solver independently derives storage in main
memory and sequential fetch and execution from the fixed public task.
The receipt verifier reconstructs that answer and its two steps before
applying the same quotation and meaning checks. A changed answer, task,
criterion or allocation fails evidence validation. The tests cover the
model-solved receipt path and the deterministic answer with independent
semantic review.

For handoff, keep one evidence record per candidate build. Record the build and
channel, the matrix and fidelity report, and the result of each interactive
check. Test a new layout preview from generation through History and Documents,
then run the supported live path. Use that build's own PDF for VoiceOver and a
100% scale physical print. Opening the print dialog checks navigation and printer
discovery but is not a print outcome. An ad-hoc Store preflight does not certify
Store installation, and an Apple Development signing probe does not certify a
distribution archive.

When a comparison fails, inspect the matched pages before changing the layout.
A geometric reading-order flag calls for a check of the unsorted PDF stream and
assistive technology. A page-role miss calls for a visual overlay and a check of
the actual content. Verify that shorter mark schemes still print every required
marking point and level descriptor. Keep the existing floors until that review
explains the difference and a full paired comparison backs up any proposed
baseline change. A preview or a reviewed live paper does not substitute for the
other.

The 26 August 2026 live-model qualification generated all 18 papers with the
recommended `gemma4:12b` Ollama model and release-validated every declared
artifact. Its 36 primary PDFs produced a 68.9% aggregate registered similarity
score. The later fixed-seed print-resolution matrix, after renderer repairs,
produced a 70.8% aggregate score at both 300 and 600 DPI. Every versioned
document and page-role floor passed, every PDF passed the qualification print
profile, and 152 contact-sheet artifacts were generated at each resolution. A
fresh 30 August qualification after the shared-renderer migrations and
economics mark-scheme repairs scored 70.7% at 300 DPI and 70.6% at 600 DPI;
every locked floor and print check passed, with 151 contact sheets at each
resolution.
The six worst-page overview sheets, covering every primary document, were
inspected for:

- cover hierarchy, candidate boxes, typography, margins, rules, barcodes, and
  page folios;
- question numbering, command words, mark boxes, response allocation, and
  section transitions;
- table borders, diagrams, graph axes, legends, data labels, and image clarity;
- mark-scheme columns, marking-point density, levels, alternatives, and
  continuation behaviour;
- intentional blanks, answer rules, legal-notice exclusion zones, clipping,
  collisions, missing glyphs, and malformed pages.

The per-paper scores, review scope, outcomes, intentional neutral-branding
differences, and local artifact locations are recorded in
`docs/qualification/2026-08-current-family-review.md`.

No rendering defect was found in that matrix. Differences caused by independently
authored questions remain expected, and the neutral Keldin identity is
deliberately used instead of exam-board logos or copyrighted footer material.
The score is therefore a regression boundary, not a claim that the documents
are official or pixel-identical.

### Retained 2 December preview triage

The retained first-seed previews scored 69.4% at 300 DPI against the local
reference cohort, with 19 floor misses and 558 geometric-order flags. Four
priorities were also regenerated from the August `8fee27c` source with the
same route seeds and measured with the current extractor. These observations
describe preview files before the footer repairs, not a live authoring run.

| Retained preview | August → December at matching seed | Finding |
|---|---|---|
| AQA Accounting 1 cover | Cover 0.556 → 0.529, whole paper 0.710 → 0.727 | The new preview label and barcode placement change the cover match. The input fields remain visible and unclipped. |
| AQA Business 2 mark scheme | 0.708 → 0.652, 20 → 17 pages | Shorter marking guidance changed pagination. Sampled question/answer/mark grids retain their layout and mark allocations. |
| AQA Economics 2 mark scheme | 0.723 → 0.619, 21 → 19 pages | Tariff tables and point-specific guidance replaced denser generic prose. The diagram continuations are deliberate. The shorter content remains a similarity miss against the existing floor. |
| AQA Computer Science 1 question paper | 0.695 → 0.699, 24 → 10 pages | The current content contract rejects invented blank pages and padding. The audit now checks the historical `intentional_blank` floor if a blank leaf is present, but does not require adding one. |

The original extractor suppresses geometric-order flags when a page has a
structure wrapper. With the current extractor, the August/current flag counts
for these four documents were 28/20, 12/12, 21/19, and 8/6 respectively. One
page-level marked-content section is not a semantic table or reading-order
structure. The Accounting, Business and Economics AQA templates now emit
affected footer folios after the body instead of before it. This addresses a
confirmed stream-order defect, not all geometric flags. For example, an OCR
Economics source table read in row order even when its folio location caused
a flag. A sampled AQA Computer Science 2 continuation still had a pre-body
footer. The unflagged Pearson Edexcel scheme and OCR continuation were
controls, not evidence of conformance. VoiceOver and real print checks remain
separate.

After the footer repairs, all 21 offline routes passed generation and artifact
hash verification. The bound 300-DPI recheck of the 18 full-paper pairs still
failed 19 unchanged similarity floors, with 69.4% aggregate similarity. The
geometric reading-order flags fell from 558 to 463. Those remaining flags
require manual review and are not confirmed semantic accessibility defects.
This result qualifies neither current live model output nor the signed app.

The next preview run repaired AQA candidate forms and moved additional body
folios and footer text to the correct place in the PDF stream. Same-input
comparisons found no pixel change on 596 pages from the order repairs. All 21
routes generated and verified all 49 PDFs. At 300 DPI the 18 paper pairs scored
69.5% and missed 16 unchanged floors. Geometric-order flags fell from 463 to
118 under the same CI profile. Most remaining floor misses are in mark schemes,
so the next review should verify full credit and descriptor coverage before
adjusting their page layouts or considering a new baseline. The structural check at a 5 mm
margin found 212 geometric-order flags and no other print-policy failures.
That check did not run the 600 DPI raster comparison. Spot checks show why
manual review still matters. For example, a mark-total column printed beside a
marking table scores poorly when read after that row's guidance, and the outer
gutter warning may precede the continuation heading. Neither sample alone
establishes how the paper reads in VoiceOver.

A follow-up run checked the mark-scheme content fixes without changing the
visual floors. All five affected ordinary preview schemes matched the previous
fixed-seed pages at 300 DPI, with unchanged text and word positions. An OCR
Computer Science Paper 2 stress fixture expanded from 27 to 31 pages, preserved
all 90 credit conditions exactly once, and stayed within a 5 mm print margin.
That stress fixture proves continuation behavior, not live model qualification.

A later extraction check removed a body gutter warning that was painted over
on 24 standalone Accounting and Business leaves. All 156 affected question
paper pages were pixel-identical before and after at 300 DPI. The unchanged
CI print profile reported 118 geometric-order flags across the primary PDFs.
The focused Business Paper 2 comparison still missed two question-paper role
floors and its mark-scheme document floor. The blank-role score fell from 0.632
to 0.555 despite unchanged pixels. The scoring inputs include extracted text
and geometry as well as visible ink, so this is not evidence that the printed
leaf degraded. Scoring version 2 excludes invisible glyphs and content proven
to be covered by a later opaque rectangle for visual classification, geometry,
and the registered text mask. Partial, translucent, and ambiguous coverage is
kept. On the five compared candidate papers the before-and-after visible inputs
now agree. The numeric floors are unchanged, and the print-policy evidence still
uses the original PDF stream for its reading-order checks.

The fresh 300 DPI preview audit under scoring version 2 covered all 18 paper
pairs. It scored 69.4% overall, missed 28 unchanged floors, and retained 118
geometric-order flags. This is a new scoring baseline, not a count of rendering
regressions against the earlier extractor. Review the shared AQA blank and
additional-answer templates first, then the remaining mark-scheme document and
cover misses. Live 600 DPI evidence and distribution sign-off are still open.

The next layout revision gives standalone AQA blank and answer pages ownership
of their layout rather than painting over the body frame. The response-grid
warning sits outside the writing area within the 5 mm print inset. The folio in
the unofficial footer reflects the actual paper page, including on the legal
closing leaf. Scoring version 3 keeps opaque white fills as occluders and
measures their effect in the raster, but does not award them positive drawing
geometry. The numeric thresholds and reading-order checks are unchanged.
The diagonal on a blank leaf now clears the central warning. Across the 49
preview PDFs all 1,019 page sizes and document page counts remained stable.
The 43 raster changes were confined to blank and additional-answer leaves,
and each showed the correct folio. The 5 mm structural check found no
non-order print-policy failures. This is not a physical print result.

The 300 DPI version 3 preview scored 69.5% across all 18 paper pairs. Fourteen
unchanged floors still missed, compared with 28 under version 2. That change
includes both the scoring correction and the layout work. A same-version
rerun for Business Paper 2 isolates the layout effect. Its additional-answer
score rose from 0.483 to 0.560, and its blank-page score from 0.575 to 0.624.
The CI scan flagged 120 geometric-order cases, up from 118. Twelve of the
remaining 14 visual misses are in mark schemes. All 21 routes also passed in
the rebuilt Direct bundle, with packaged renders matching source at 72 DPI.

A follow-up credit-condition fix for AQA Business and OCR Economics left all
115 same-seed, same-date ordinary mark-scheme pages unchanged at 300 DPI.
Regression fixtures exercise instructions that are absent from those previews,
including a dependency printed under the wrong question or the wrong label.
Those ordinary previews therefore do not resolve the remaining visual floors.

### Print-resolution qualification boundary

The excellence audit added a stricter evidence layer after the earlier visual
review. It matches semantic page roles across up to three same-paper sessions,
derives its structural grid from physical page size, and records glyph
baselines and boxes, font embedding, leading, rules, answer-line spacing,
mark-position geometry, tables, reading order, PDF tags, safe-print bounds, and
monochrome contrast. CI uses 300 DPI; final qualification uses 600 DPI at 100%
scale.

The historical 18-paper run records a PDF structure tree and embedded fonts for
every primary document. Its original extractor reported no safe-print,
monochrome-contrast, minimum-rule, or reading-order failure at either the 4.2 mm
CI boundary or the 5 mm qualification boundary. Role-aware matching prevents
ruled answer pages from being compared with graph/data pages. Neutral Keldin
covers and end-page notices remain visibly distinct from protected exam-board
branding, so their lower calibrated role scores are expected and are not
represented as official or pixel-identical output.

Calculation cases are typed shared contracts consumed by the printed source,
AI authoring pass, verified answers and mark scheme. This prevents an item from
asking candidates to use a figure that the paper never supplies.

When both the prompt and scheme are completely determined by one of these typed
calculation contracts, the production authoring batch bypasses stochastic model
rewriting and records `verified-contract` provenance. The representative live
Accounting Paper 1 run therefore used Ollama for 15 genuinely open-ended items
and retained six calculation prompts and schemes directly from their verified
shared cases. Mixed batches are partitioned automatically, so this boundary
also reduces generation time without reducing AI novelty where it is useful.

Contracts may also declare mandatory marking content and forbidden semantic
relationships. These deterministic checks catch a fluent rewrite that assigns
an adjustment to the wrong account or omits a required period even when a
second model reviewer approves it.

Levels-based enrichment is limited to extended responses and other high-mark
non-calculation questions. Calculations and data tasks remain points-based even
when they carry many marks, so the model receives method/accuracy requirements
rather than a contradictory levels-of-response contract.

For a one-mark multiple-choice item, a model shorthand such as “Statement C” is
normalised to the complete keyed option in the mark scheme. The answer itself
still undergoes factual and ambiguity review; this normalisation removes a
format-only retry without weakening correctness checks.

## Novelty and exposure

Each assessment package contains normalised SHA-256 fingerprints. Weighted
token-shingle Jaccard comparison is used because it catches reordered or lightly
edited paraphrases while abstracting incidental numeric changes.

- Draft-to-candidate limit: family/shared policy, normally 0.82–0.90.
- Within-paper limit: 0.84.
- Published-history limit: 0.84 for the same subject and paper.

Normal generation rejects a threshold match before publication and records the
nearest historic match and comparison count in the manifest. Preview drafts do
not enter exposure history and are clearly labelled non-release output.

## Difficulty claims

Blueprint validation can establish intended demand, not experienced difficulty.
Consequently, every current registry difficulty gate remains false.

`tools/calibrate_student_responses.py` implements exact-form calibration from
anonymised long-form CSV data:

```csv
candidate_id,item_id,score,max_score,time_seconds,group,marker_id
```

The resulting fingerprinted evidence includes item facility, corrected
item-total discrimination, median time, Cronbach's alpha, pairwise normalised
marker agreement, and a group facility-gap screen. A verified result requires
all of the following:

- a versioned threshold policy approved by an independent assessment specialist
  with linked approval evidence;
- at least 100 candidates;
- at least 80 responses and discrimination of 0.15 per item;
- at least 90% of facilities between 0.20 and 0.85;
- reliability of at least 0.70;
- at least 30 double-marked pairs and agreement of at least 0.80;
- no facility gap above 0.15 where both groups have at least 30 responses;
- an identified independent reviewer, role, date, and explicit approval.

Evidence is tied to one `form_id` and is not transferable to future AI-created
questions. The group comparison is a screening flag, not a substitute for
matched DIF/IRT analysis.

Row-level calibration data can be imported through the same tool with
`--secure-store`, `--metadata`, and `--consents`. The store uses authenticated
Fernet encryption, creates owner-only files, writes atomically, rejects direct
identifier columns, unconsented pseudonyms, mixed specification versions,
duplicate candidate/item/marker rows, and impossible marks or timings. The
encryption key is supplied by Keychain-facing code or
`KELDIN_CALIBRATION_KEY`; it is never written into the store. Encrypted
datasets can be exported or deleted by dataset UUID. Aggregate reports conform
to `Resources/empirical-calibration.schema.json` and never contain candidate or
marker identifiers.

Small pilots remain useful for workflow testing, but the tool reports
insufficient evidence and cannot promote an empirical gate. The bundled
`Resources/empirical-calibration-policy.json` is deliberately `draft`: it can
calculate conservative diagnostics but cannot promote readiness. Thresholds
are versioned in the evidence output, must match the approved policy exactly,
and are never lowered to make a cohort pass.
Recruitment, consent, blind expert review, student piloting, double marking,
and interpretation of DIF or reliability remain human study activities; the
software must not manufacture those records.

## Human release review

## Independent solution and response-band qualification

AI-authored items now carry explicit answer-form, timing, prerequisite,
misconception, observable-mark-point, alternative-answer, partial-credit,
common-error, follow-through, and level-policy contracts. Production generation
through the shared AQA/OCR pipelines performs an additional solver call in a
context that excludes the drafted mark scheme, deterministically recomputes any
declared calculation expression, binds citations to supplied evidence, and
reconciles the resulting answer, marks, AOs, alternatives and credit boundaries
before the existing adversarial model review.

Levels-based items use versioned best-fit policies for AQA, OCR, Pearson Edexcel
and Cambridge International. Synthetic weak, average and excellent responses
must receive strictly increasing marks, with a written reason for every awarded
and withheld mark. Assessment packages also record cross-paper topic, AO,
command-word, mark and demand distributions and fail closed on duplicate
prompt/context pairs, answer leakage, ambiguous opening pronouns and non-finite
data. The AQA Computer Science and Pearson pipelines retain their existing
immutable-answer and independent-review paths pending migration to the shared
document/assessment DSL.

Automation still cannot prove that a new item is pedagogically excellent. A
production release process should retain:

1. subject-specialist item review;
2. independent mark-scheme standardisation;
3. accessibility and ambiguity review;
4. small cognitive/timing pilots;
5. representative response-data calibration;
6. exposure monitoring and retirement.
