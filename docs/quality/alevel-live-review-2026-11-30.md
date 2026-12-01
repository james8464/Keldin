# A-level generation: findings from the 30 November live test

## 1 December follow-up: OCR Economics Paper 3

Question 19 passed the automated live review, but its proposed answer inferred
higher real output from higher planned investment without specifying short-run
supply conditions. The new one-mark scenarios state that short-run aggregate
supply slopes upwards and stays put, with spare capacity and other demand
components unchanged. The two forms use opposite investment changes. The
printed scenario, options and key stay together; live independent review of
the question remains required. This repairs the task, not the saved live
response. It is not evidence that the full paper or model has qualified.

The same trial also accepted four recall questions that repeated the draft's
decision with different wording or a different example. Paper 3 now varies
the assessed concepts in Questions 24, 26, 27 and 29 across seeds: economic
resources, types of demand, revenue measures, and market structure and conduct.
The question, four options and single AO1 mark are reviewed as a unit. The
other choices, Section B and live review requirements are unchanged.

A separate Section B finding was the use of generic four-band grids for the
Themes paper. The 15-mark evaluations now use 1–5, 6–10 and 11–15; the
8-mark evaluation uses 1–4 and 5–8. The same registered policies drive
the printed scheme and the internal validation, with original descriptors.
See the [OCR 2024 Themes mark scheme](https://www.ocr.org.uk/Images/726758-mark-scheme-themes-in-economics.pdf#page=19),
printed pages 18, 24 and 28. This does not resolve the separate issue of
generic case wording and task-specific indicative credit in long answers.

### OCR Themes case design

A 128-seed comparison found that all eight written questions on each old
Themes paper shared one syllabus topic. All three evaluations asked for the
“main influence on outcomes.” These prompts and schemes were already owned
by the app, so changing models would not fix the design.

The new case contracts give each extract a distinct microeconomic or
macroeconomic topic, with a named decision, evidence, an economic mechanism,
an objection and a conditional judgement. The first two cases cover home
energy upgrades and island ferry links. The figures describe observations
before the proposals; the schemes do not treat those trends as measured
policy effects. Short questions continue to assess the printed figures and
extracts. The opening index says what was measured, and the scheme gives
worked explanations for a rise, fall or unchanged endpoints using details
from the printed period. The comparison questions specify the period:
returning to the starting value is no net change, not a flat series.
The question paper retains 38 questions and 80 marks. It does not import
OCR questions or cases. See the [2024 Themes question paper](https://www.ocr.org.uk/Images/726593-question-paper-themes-in-economics.pdf#page=18)
for the comparator.

In 384 comparisons with the pre-case generator, Papers 1 and 2 and Paper 3
Section A were unchanged. Both revised cases produced complete offline
preview packages. The mark scheme puts case-specific reasoning in the
answer column and no longer adds generic topic diagrams for those questions.
This tests the app-owned content and publication path, not live model
qualification or the range of variation needed for release.

The seed 123 run at revision `70a32f30` produced no completed paper with
`opencode-go/deepseek-v4.1-flash`. The plan covered 21 A-level routes, including
three Computer Science topic banks. Of the 18 routes with a final result,
five hit the four-minute limit on a provider call, two stopped when the test
runner tried to save evidence under a name already in use, and 11 failed
item or review checks. OCR Economics Paper 3 started but did not finish.
The run logs show no start for OCR Computer Science Paper 2 or Edexcel
Economics Paper 3. These counts do not estimate the model's success rate.

The test used the repository's family entry points, selected model, authoring
and review checks. An external OpenCode Go client delivered the prompts through
the existing subscription. This exercises generation, not the installed app's
provider settings or structured-output transport. No failed job was counted as a
paper and no preview was substituted.

## What needed a source fix

| Paper | What the candidate or marker saw | Correction |
| --- | --- | --- |
| AQA Business 2 | Two marks for the same percentage-change working. | Separate the general formula, substitution of the case figures and rounded result. |
| OCR Economics 2 | A one-mark calculation gave no mark to the correct percentage without working. | Award the correct answer its mark. On a two-mark calculation, preserve partial method credit. Name the printed figure in the method. |
| AQA Economics 1 and 2 | Four-mark explanations could reward a definition and quotation without the causal reasoning asked for. | Credit two causal steps and two applications of Extract A. The printed scheme identifies the individual marks. |
| Edexcel Economics A 1 and 2 | A table and a diagram appeared beside multiple-choice questions that could be answered without using them, despite their application marks. | Ask for the two-firm share from the actual table and for an interpretation of the labelled point on the printed frontier. |
| AQA Computer Science 1 and 2 | The timing scheme omitted a valid limitation of Big O; a separate question asked for one effect of increasing colour depth but marked two. | Accept either defensible timing limitation; explicitly ask for and mark two distinct effects. |

These changes are in the paper generators, not exceptions for one model or
one answer string. Seeded tests compare the printed data, rubric and answer.
For the data-response change, a separate sweep checked 324 four-mark items
across all 14 topic profiles. Neither the other AQA Economics question types
nor its Paper 3 blueprint changed in the comparison.

## What needed a review fix

The Accounting reviewer sometimes returned a comment explaining why an item
*met* its target in the list reserved for defects. When two previously rejected
items were submitted afresh at the same seed on unchanged source, both passed.
This is evidence of variable reviewer behaviour, not proof that either question
is calibrated.

The review now has separate fields for an optional explanation and blocking
findings. A receipt can retain a short excerpt of the explanation. It never
truncates a finding or uses commentary to override a veto, a missing check or
a failed demand check. Existing receipts without commentary still undergo the
same validation. Tests distinguish all of those cases.

## Acceptance boundary

All 21 source-based **previews** rendered with base seed 123 after the fixes.
The corrected AQA Business 2 and OCR Economics 2 calculations at seed 123 also
passed individual live content and difficulty review. Neither result establishes
that full papers pass live generation. A completed full-paper run with its
actual question paper, mark scheme and independent verification is the relevant
release evidence. An offline preview, a passing unit suite or a model's own
approval does not establish exam-board equivalence or student timing.

## Follow-up after reviewing live failures and printed pages

- AQA Economics: the calculation scheme no longer penalises an omitted percent
  sign when the question does not ask for one. Full credit still requires the
  correct direction and rounding. A valid method can earn partial credit
  independently of the final answer.
- OCR Computer Science: the processor short answer now asks for a specific
  delay that faster arithmetic alone cannot remove. Naming a stage does not
  answer the question.
- Edexcel Economics A: the actual production possibility frontier has its
  `Figure 1` caption, as referenced by the multiple-choice question.
- AQA Computer Science Data Structures: the tree's labels no longer sort into
  traversal order. Both marks require reading the actual parent and child links,
  rather than reciting a definition.

The two revised short items in AQA Economics and OCR Computer Science passed
individual live checks at seed 123. The Edexcel caption was inspected in its
rendered paper. The tree's marks and answer were independently compared against
the printed links over three seeds. These are bounded repairs, not qualification
of all the papers or the provider.

## Edexcel Economics A market concentration

Paper 1's four-mark concentration question now asks candidates to use the table
when explaining why a price cut may not bring a lasting gain in market share.
The stimulus describes actual shares and ranks rather than implying evidence
about entry barriers. The scheme credits oligopoly and interdependence as
knowledge, applies a printed rival share to the risk of a response, and awards
analysis for a supported link from that response to switching or market share.
A quotation or calculation alone is not application. The adjacent one-mark ratio task is
unchanged. This is a question-level repair, not live paper qualification.

## Edexcel Economics A: investment and aggregate demand

The Paper 2 live review rejected a part that treated consumption,
investment and aggregate demand as independent changes despite printing
only an investment shock. The linked multiple-choice item did not require
the case, despite carrying an application mark.

The short written question now asks for the short-run output effect of
the investment rise, applying the stated spare capacity. The revised
guidance separates economic knowledge, case application and the causal
step, within the original 2/1/1 allocation. The one-mark item uses both
rows of the printed spending table to calculate the initial net change
in aggregate demand. At seed 123, investment rises by £17 billion and
consumption falls by £3 billion, giving a £14 billion rise before
multiplier effects. Both parts keep the original tariff and position.

Pearson's June 2024 Paper 2 examiner report distinguishes citing data
from explaining an effect through a causal step (pp. 9–12). This is a
comparison of task and credit structure; the new table is fictional.

https://qualifications.pearson.com/content/dam/pdf/A-Level/Economics/2015/Exam-materials/9ec0-02-pef-20240815.pdf

## AQA Economics diagram questions

The Paper 3 live reviewer rejected Question 9 because the sentence
joined the cause to the diagram description incorrectly. All ten
questions using that template now name the figure and its scope
separately, state one economic change, and ask about the two
equilibria with other conditions unchanged. The ten questions keep
their original curves, labels, options, keyed positions and marks.

The reprint also exposed a caption covering the shifted LRAS label.
Those diagrams now place the caption above both LRAS labels instead
of sharing their space. The change applies to LRAS diagrams in
questions and marking guidance; the axes, curves and plotted
equilibria are unchanged.

## Accounting standards and source demand

Paper 2 question 11 asks for an explanation worth three AO1 marks. The company
name previously attached the section's extract to the question and made the
review require contextual application, although neither the task nor the marks
used any value or detail from that extract. The question now states the general
accounting task directly and declares no source dependency. Its marks, placement
and adjacent case-dependent questions remain intact.

Two seeded regressions reproduce the former mismatch. They check both initial
generation and whole-paper review, and retain the prior source projection for
saved papers. The seed-123 print preview retains all three marking points. This
is a question-level repair, not a completed live paper.

## Accounting bonus-issue price comparison

The Paper 2 seed-123 live review rejected Question 17. The opening quote was
124p and the closing quote 111p, but the mark scheme credited the raw price
comparison across a one-for-five bonus issue. The printed closing revaluation
reserve was £594,000; the data supplied for review did not label it as a
closing balance.

The source now labels which quote is before and which is after the bonus
issue, and the review receives the same closing reserve the student sees.
The adjusted opening price is 103.33p on the closing share-count basis. The
price movement is +7.4% before dividends; gearing remains 27.1%. The
calculation earns application credit and its interpretation earns analysis
credit. Either investment recommendation remains available when justified.
The 25 marks and the AO2 5 / AO3 20 split are unchanged.

The whole-route preview caught a final page containing only the zero-mark
band. The new-format shareholder scheme keeps the levels grid together
and uses slightly tighter vertical padding. On seeds 123 and 124, the
complete guide now fits on page 12 with the same text and marks. Older
saved papers retain their previous layout.

The change applies to new papers. Saved sources without the three new
disclosures retain the same printed labels and review projection. This is
a source and marking repair, not a passed full live paper.

## Fixed AQA Computer Science review requests

The hosted review of functional-programming bank question 3 timed out on
seed 123. A capture from the actual route showed that the request sent the
same question twice when the candidate was identical to its blueprint.
Every provider now uses the existing compact representation for these fixed
questions. The replayed request shrank from 7,169 to 4,670 bytes; the complete
question, specification, response schema and output budget are unchanged.
Previously accepted questions still replay, and the reviewer can still
reject an item. This is a smaller request, not proof the provider will
respond or that the bank is live-qualified.

## OCR Macroeconomics short-answer credit

Question 1(a) now awards one mark for the proposed policy and one for a
limitation supported by Extract 1. Both credited facts come from the same
generated extract the student sees, not from a second set of answer inputs.
This matches the application demand of the comparable identification task in
the [June 2024 OCR H460/02 mark scheme](https://www.ocr.org.uk/Images/726757-mark-scheme-macroeconomics.pdf).

Questions 1(c) and 1(d) each retain two knowledge marks for the relationship
and mechanism, with application credit reserved for using the figure or
extract. Their question text and source data are unchanged. The 80-mark paper
retains the 18/20/20/22 objective totals.

## Business Paper 2 analysis bands

The four nine-mark analysis tasks previously used the generic cutoffs
1–5, 6–7 and 8–9. The [June 2024 AQA Business Paper 2 mark scheme](https://www.aqa.org.uk/files/sample-papers-and-mark-schemes.2024.June.AQA-71322-MS-JUN24_PDF#page=7)
uses 1–3, 4–6 and 7–9 for its comparable nine-mark analysis tasks, with
the same 2/3/4 objective allocation. The four tasks now share one registered
Business policy with those bands and original descriptors. The printed
scheme and the internal policy use the same cutoffs.

Across 384 seeded comparisons, Papers 1 and 3 and the other items on
Paper 2 were unchanged by the band repair.

The four tasks also use named decisions instead of asking about unrelated
syllabus headings: a service guarantee, automatic quality checks, a
distribution partnership and a training programme. One case record creates
the facts in the printed extract and identifies the same evidence in the
question and indicative credit. The examples distinguish possible causal
effects from guarantees. Each company is now placed in a consistent market;
unrelated topic names no longer appear as claims about case actions.
The numerical and chart data, the other question stems and marks, and
Papers 1 and 3 are unchanged. Offline print and package checks do not
qualify live model output, all Business questions or release-level variety.

## Accounting variance credit

The live continuation cleared question 11 and reached 15 of 24 AI items
before question 14.2 was rejected. Its eight-mark scheme asked for reasons
that the printed calculation question did not require. The revised rubric
awards two labour method marks, three correct-amount marks and three
direction marks attached to amounts. The question explicitly asks for
favourable or adverse labels. The printed inputs, numerical checks and all
three variance amounts are unchanged. Separate amount and direction credit
is consistent with the comparator in the
[June 2022 AQA 7127/2 mark scheme](https://filestore.aqa.org.uk/sample-papers-and-mark-schemes/2022/june/AQA-71272-MS-JUN22.PDF).

## Best-fit marking

The shared fallback used to assign marks by cycling through indicative
statements. In levels-based questions, this could credit the same example
under several objectives. The fallback now records one budget per objective,
retains the original indicative content and level descriptors, and leaves
explicit marking schemes intact. OCR PDFs print the allocation once. The
publication check still requires every other marking statement and now checks
that the summary prints the original allocation. A budget is never evidence
that the level descriptors exist.

The change was compared across all 21 advertised routes at three seeds.
Only the default structured levels allocations in AQA Business, OCR Computer
Science and OCR Economics changed; question text, source, raw marking
content, level bands and marks were preserved.
