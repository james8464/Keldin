# Compact UK question generation and request totals

The existing compact local Ollama route uses a shorter single-item prompt for shared UK authoring and repair. It keeps the same machine-readable blueprint, response grammar, independent checks and difficulty targets. Wording instructions depend on the response type and whether the app owns the mark scheme. Compact repairs only send editable draft fields and the review findings. The difficulty reviewer sees each identical copy of a source or marking point once, while conflicting copies remain available for review. These changes do not alter preview layouts or relax publication checks.

For ordinary multiple-choice questions, equivalent numeric distractors are rejected before independent model calls. The solver treats a bare number as a position only for nonnumeric choices. Board-specific calculations retain their dedicated format and precision checks. The review version changed to `assessment-review-v28-numeric-choice-validation` so older accepted answers cannot skip these checks. Existing checkpoint files remain on disk.

## Measuring a generation

For a live diagnostic run, select an installed model and set `KELDIN_REQUEST_METRICS=1` on the normal backend command.

```bash
KELDIN_REQUEST_METRICS=1 python bridge.py generate \
  --subject economics_ocr --paper 1 --provider ollama \
  --model "${OLLAMA_MODEL:?Set OLLAMA_MODEL to your installed model}" \
  --seed 123 --output ./output/request-check
```

Look for the JSON progress event with `stage` equal to `request_metrics`. The backend emits one summary when the generator returns or raises an exception. The event is off by default. Offline previews have no model client and emit no summary. An empty object means the generator dispatched no tracked requests.

The `request_metrics` object groups counts by trusted operation, including `authoring`, `solver`, `batch_review`, `review` and `difficulty`. It excludes item identifiers, prompt text, model output and error details.

| Field | Meaning |
| --- | --- |
| `calls` | Dispatches to the model adapter, including calls that raised |
| `failures` | Adapter calls that raised, including cancellation |
| `retry_calls` | Dispatches with an explicit request attempt greater than one |
| `replayed` | Stage responses supplied from checkpoints without dispatch. Validation still runs |
| `elapsed_ns` | Sum of monotonic adapter durations across workers. Parallel calls may overlap |
| `prompt_bytes` | UTF-8 bytes of the dispatched prompts, excluding provider wrappers |
| `output_budget` | Sum of requested output limits. Actual token consumption may differ |

Provider-internal retries count within a single adapter call. Validation failures after dispatch are separate from adapter exceptions. Fully accepted checkpoint items and deterministic solutions can bypass the request layer entirely. Compare the same provider, model, route, seed and checkpoint state when measuring changes.

## Offline verification

Run `python -m pytest -q tests/test_compact_generation_efficiency.py` to compare full and compact blueprints, exercise a paper through a scripted client, and check replay, concurrency, failures and numeric choice integrity. These tests measure prompt sizes and validate request handling. A live model run is still needed to evaluate answer quality and wall-clock generation time.

## Small local models

For a serial compact Ollama request, the initial context is at most 4,096 tokens. Keldin estimates space using the prompt byte count, 512 tokens for chat formatting and the full requested output budget. The estimate only selects a window. The provider still disables truncation and shifting, checks the actual token counts and refuses an output that does not fit. A larger request raises the session limit to 8,192 tokens, subject to the model's lower limit. Following requests retain that size to avoid switching repeatedly. A model running at a different context gets no memory credit. Both pressure readings and the headroom check remain mandatory.

On macOS each pressure reading now requests physical memory and pressure together. Missing, malformed or extra readings block admission. Settings prefers the smallest fitting installed guide option, then the smallest fitting download. The guide preserves an explicit choice even if the check finishes after the selection changed. Checking the Mac does not change the active model, authorise a download or establish paper quality. The guide fallback uses the 2B choice.

The focused checks cover full request transmission, growth after a longer multibyte prompt, lower model limits, a change in memory pressure between readings, and keeping an explicitly selected option that fits. The upstream practice review changes were checked alongside the local history and import tests. They retain flags and filters within the current attempt.

A local review trial accepted an Accounting item containing its answer. A separate disclosure classifier also missed answer text in Computing items. These trials are excluded from the application. The existing reviewer retains its veto, including where individual checks contradict a positive verdict.

## Parallel generation

A local UK job configured for two Ollama workers reserves one copy of the weights and two workspaces. A verified resident runner can cover the weight cost only. At 8 GiB of physical memory, a 2 GiB model and one 2 GiB workspace fit within the 4 GiB physical limit, subject to current headroom. Two workspaces would require 6 GiB, so Keldin declines that configuration before dispatch. Serial mode keeps the compact context available. French NSI remains serial.

## Accounting review inputs

The reviewer now receives the printed Section A instruction for all 20 multiple-choice items across both papers. Paper 1 questions 11, 12, 13.1, 13.2 and 14.1 include their mark allocations in the workload request. For questions 15.1 and 15.2 the workload reviewer and the package reviewer read the same partnership case as the renderer. The capital accounts task sees only the retirement information. The appropriation task also sees profit, salary, interest and drawings. Worked answers remain separate from student material.

The updated Accounting adapter uses the `aqa-accounting-workload-v4` checkpoint namespace. Previous checkpoints are left on disk and cannot certify the revised prompts. Other families retain their existing namespaces. The nine checks and the overall veto are unchanged.

## Stop after a failed question

For AQA Computer Science, serial compact generation now checks each question's content and the demand of every part before starting the next question. A content checkpoint saves that review only. Resuming a partially checked question still requires the missing demand evidence. Progress counts completed parts. Parallel generation retains its existing worker limit and review order.

The regression tests compare the same two questions through both orders. With a controlled reviewer, the resulting papers and evidence match, a completed checkpoint needs no further calls, and an early rejection stops before the second question. These checks establish ordering and replay behaviour. Live generation still requires an independent pass on every route.

## Economics and saved reviews

The AQA Economics diagram reviewer now sees the four printed options with the axis descriptions. The OCR Economics reviewer also sees the labelled options for the affected multiple-choice tasks. Each adapter uses a new checkpoint version so a previous review of the stem alone cannot certify the revised request. Earlier checkpoint files remain in place.

A saved verified workload with a failed shortcut check now fails validation even where the general profile makes that criterion optional. Live verified workloads already require every check to pass.

## Smaller Economics tasks

AQA Economics Paper 3 now includes a plausible distractor based on adding the two changes in output. Previously the correct option was the only figure absent from the stem. The answer, shuffle and later questions retain the same inputs.

An OCR Paper 1 syllabus heading can cover several concepts. For example, the heading covering elasticity and welfare now gives a two-mark definition of price elasticity of demand. [OCR lists this as a distinct learning objective](https://www.ocr.org.uk/Images/170839-specification-accredited-a-level-gce-economics-h460.pdf). The original syllabus heading remains bound to the item. The draft, compact author and marking request use the same term.

For a fixed Edexcel question, the compact reviewer receives a single copy of each part's marking guidance when repeated fields are identical. Different wording, order or numeric types remain visible. The original assessment stays unchanged.

Reviewers of verified workloads no longer see a general profile flag telling them that shortcuts may be acceptable. The mandatory nine checks, individual vetoes and the general profile itself remain unchanged. The shared checkpoint version was advanced to keep earlier approvals separate.

The OCR Paper 1 preview also has two separate marking points for each of its 18 definitions. Previously the printed guidance could award marks for other points from the same topic. For example, it could reward specialisation in an answer about elasticity. Each point is now worth one AO1 mark. The preview credits stay out of the live author and solver inputs. A comparison of 52 seeds found no changes to live blueprints or to the rest of the preview.

## Checking the data given to the local model

The AQA Economics reviewer reads the Paper 3 instruction to select one answer from the same constant as the renderer. Earlier reviews stay in their own checkpoint namespace. A fresh rule now receives its time allocations before question enrichment, so generating the same seed twice gives the same timing information without mutating the caller's rule.

AQA Economics now gives each extract a specific purpose. The supplementary material covers revisions to the activity index, interviews, the time needed to adjust to the proposal, and possible survey bias. A comparison against the previous generator using validated rules covered seeds 0 to 49 and two additional seeds per paper. Within individual cases the number of exact repeated sentences fell from 922 to zero. The only changes were in the supplementary source text. Question order, marks, schemes, charts, topic choices and the Paper 3 investigation in Extract B stayed unchanged.

On OCR Computing Paper 1, question 4(e) used to ask whether unsigned addition overflowed even though the largest possible sum was 160. Both outcomes now occur. The independent solver checks the result and the overflow flag at 255 and 256. Comparing 32 seeds in each generation mode confined the changes to that part. The seed 123 snapshot includes the new operands.

In Edexcel Economics the price change printed for the price elasticity calculation is irrelevant to the income elasticity question. The latter now uses only the data required. Across 52 seeds, 11 changed only by removing the irrelevant price and updating the corresponding source fingerprints. The calculation cases retained their inputs.

Extra constraints in Edexcel Economics questions stay verbatim. For full question requests, a missing or empty reply now requests question text on the next attempt. An actual copy still fails the originality check. OCR Economics asks for the meaning and percentage-change ratio when the target is price elasticity of demand. The model writes both credit points, with the preview answers kept out of the request.

These checks establish the inputs and rejection behaviour. A release still needs complete generation, independent review and rendered-paper checks on each advertised route.

For a single Edexcel item with only the question wording changed, the compact reviewer receives the new wording, the original question and its shared evidence once. The comparison checks every other JSON value and type first. If any other field differs, both complete versions remain visible. The reviewer can still reject every item. On Paper 3, question 1(a), the review prompt fell from 18,715 to 9,132 bytes. The check for leading language also applies when loading a saved question. It distinguishes a direction already given in the cause from a direction supplied for the answer. Older Edexcel approvals stay separate.

The build cache now hashes a sorted stream of filenames with NUL separators. It retains the separate checks for missing inputs and reads the installed versions together. On the build fixture this reduced checksum process launches from eight to two. All 35 build and packaging tests passed with the same timeouts.

## Comparing the two contexts

The first PDF comparison showed that alternatives on the same AQA Economics paper still shared whole paragraphs. The second context now draws on business records, responses to a consultation and the cost estimates of a trade association. A question about an interest rate decision keeps its own evidence. The case facts in Extract A are still available to the independent solver.

For Papers 1 and 2, checking the same 52 seeds per paper across both contexts found 961 and 700 repeated sentences respectively in the previous draft, including extract headings. The revised sources had zero in this sample. Comparing the structured papers after removing the changed stimulus confirmed that questions, marks, schemes, data and subsequent choices matched. Paper 3 was unchanged in this comparison.

The Business and OCR Economics multiple-choice reviews now include the directions printed above the questions. The recall reviewer selects the appropriate wording for each of the three subjects and boards. For extended Business answers, the worked argument illustrates the required depth. A different well-developed argument can earn credit. The review still requires use of the extract, all required reasoning and any necessary judgement. New checkpoint versions isolate these reviews for AQA Business and both Economics families.

The subsequent full test run exposed two earlier regressions outside the focused sets. The AQA generator now checks for eligible topics before reading the complete syllabus for timing validation. This preserves the explanation for an empty syllabus. The OCR elasticity request once again asks for the whole meaning of the term as well as the precise percentage-change relationship. Both original tests remain in place.

## Print comparisons

The development audit had page roles for all 36 pages of the first Accounting reference but received no page records from the app's document reader. It tried to index the empty list. The comparison now measures both pages in each matched pair with the existing audit reader and the same page metric function. It discards each pair's detailed glyphs after scoring. All 108 official reference files in this checkout opened for printing. A reference that requires a password or cannot be printed is rejected.

The app's own validation still assesses the entire generated file. Missing, duplicated or out-of-order print records stop the comparison. The change is confined to development tools. No new PDF library ships with Keldin. A comparison against preview layouts cannot qualify a live paper.

## Giving small models less work

An Edexcel Economics Paper 3 task asks about the effect of a fall in real household incomes on demand for own-brand food. The local model repeatedly suggested which way demand would change. For this kind of five-mark question Keldin now keeps the cause, outcome and reference fixed. The compact model chooses between two neutral ways to connect them. The authoring request for seed 26080120 fell from 4,384 to 215 bytes. The complete question still goes through independent review. Questions with a more specific task or an existing specialist reviewer keep it.

In a check of 52 seeds per paper, 117 questions across 16 topics used the new wording. Both alternatives passed the local structure, source, resumption and demand projection checks for each question. The independent reviewer was scripted in this check. It does not establish model quality.

Accounting now derives all four amounts in each of the five monetary multiple-choice tasks from the public inputs. An incorrect option has to follow from a specific mistake. For example, closing cash can be confused with net cash flow if the opening balance is ignored. Previously the solver checked that each wrong amount looked like currency. It could accept an unrelated £7 option. The new check uses the printed amounts in any order and needs no private answer key.

Accounting and Edexcel use separate new checkpoint versions for these changes. The app leaves previous checkpoints on disk.

## Aligning instructions on AQA blank pages

The writing frame leaves a gutter for the margin warning. The heading and both lines of instructions were centred on the sheet, about 8.5 points to the right of the frame centre. The renderer now uses the existing answer frame for the border, the centre of the text and the white background behind the instructions. The heading sits 23 points below the frame top. This keeps the diagonal clear of the type.

On AQA Business Paper 2, page 22 faces the first extra answer page in a booklet. It tells students that the next two pages provide additional answer space. The earlier transition pages still direct students to turn over for the next question. The warning against writing on the blank page remains on all three.

## Running locally on a smaller Mac

Without a model override, command-line generation starts with the same Qwen 3.5 2B model offered on an 8 GiB Mac. The admission test uses an 8 GiB physical limit, 4 GiB available, normal memory pressure and one worker. Explicit model choices still apply. The Mac application currently targets Apple silicon and macOS 15 or later. A simulated fit cannot establish the performance of a physical 8 GiB machine.

A temporary Qwen 2.5 1.5B installation (986 MB) reached all 21 live routes on revision 0087ebe5. None qualified. In a separate test it approved all 16 deliberately wrong suggestions. With the suggestions hidden and the options rotated between two attempts, it answered 4 of 16 problems correctly in both orders. Qwen 3.5 2B answered 8 of 16 correctly in both. Neither result supports using a small model as the sole check on an answer.

## Removing shortcuts from the printed questions

In AQA Economics Paper 3, choosing the second-smallest number always solved questions 5, 15 and 30. Wrong options now reflect errors in the operation, the base or the percentage conversion. The generator discards duplicate and tied answers at the printed precision. Question 30 starts with a change in index points. Across 756 pairs of readings it produces 224 different answers. The solver recovered the correct answer from all 2,268 sets of options in reverse order with no answer key. A separate 52-seed comparison confirmed that the other questions and the positions of all correct choices stayed the same, apart from revised distractors for questions 6 and 26.

The AQA Computing 4.12 trace now awards one mark for each of four nonempty calls. The previous fourth call copied a value printed in the function definition. An independent calculation matched all 1,512 combinations. The solver rejects a return to the given base case and any mismatched suffix.

Edexcel Economics Paper 3 separates shared extracts into paragraphs in the source booklet and in the review request. Where the source text identifies one paragraph, the reviewer receives its position and the complete extract. The check covered 560 items across all 56 ordered market pairs. The two Economics generators and AQA Computing each use a new checkpoint version to keep earlier reviews separate.

### Reading charts and extracts

On Edexcel Economics Paper 2, seed 2 used to award marks twice for the same 13.1% increase. The multiple choice part now changes the base year using two interior readings. The written part still uses the first and last years. The generator uses its own seeded draw for the new base, target and three wrong readings. An independent calculation reads the printed years and chart values. It checks the four options before comparing against the proposed key.

Across 231 generated blueprints, 64 contained this question. The answers spanned all four positions and all four numeric ranks across 38 pairs of years. Reversing the choices preserved the answer. All 320 altered cases failed. Five distinct series produced ten question and marking PDFs that passed release file checks. This is a test of the question family, separate from live paper qualification.

Edexcel captions now identify the correct diagram or table. The savings and current account captions leave the mechanism to the student. The trade cycle choice asks about the output gap, leaving unemployment for the explanation. The Paper 3 short explanation asks for one likely effect without revealing its direction. Repeating a rejected compact stem retains the rejection for that attempt. Changed wording still needs a fresh review. A context or provider capability failure stops authoring immediately.

The AQA Business reviewer sees the title, years and both series labels with numbers only for the labelled series. AQA Economics includes the printed extract beside the index chart. OCR Economics preserves the printed paragraph breaks. A sweep of 364 review packets from four routes stayed inside a 4,096 token budget including output space. Each affected generator uses a new checkpoint namespace.

### Written Computer Science answers

AQA 4.2 gives students labelled rows for the requested adjacency matrices and keeps the seven working lines. AQA 4.12 gives each trace four rows with blank arguments and returns, including the recursive base case. Across 52 seeds per bank the checks matched all 104 matrices and 156 trace tables against their tasks. No marks or intended answers changed.

The three trace tables span the same vertical space as 15, 10 and 15 writing lines. The bank retains 67 full-width answer rules elsewhere. The PDF tests measure each table from header to final row and check that the end marker clears the last answer and the mark total. They also check the spare pages.

Two separate checks cover unusable index questions. A two-point series has no interior years to rebase. Five distinct interior readings from 100.00 to 100.04 are also unusable because the displayed answers coincide at one decimal place.

### Cutting repeated local work

A short pause between local requests keeps the model available. Four seconds after the last serial request finishes, Ollama can reclaim its memory. The compact profile waits for up to 119.75 seconds if memory pressure stays high. Expiry never authorises another request by itself. Keldin repeats the headroom and pressure checks first.

For the shared UK generator, an identical compact draft with the same independent solution retains any earlier workload rejection within that question’s retry loop. A replay of OCR Computer Science Paper 2, seed 26080114, produced three identical 1,262-byte requests for the same rejected task. The revised generator made one workload request. It still made all three authoring attempts and rejected the task. A changed draft or solution gets a fresh check. An invalid reply grants no approval and creates no remembered finding.

One-mark recall reviews for Business and Economics now receive the applicable timing, reasoning and skill targets alongside all nine criteria. The printed directions and options remain visible. The answer key stays private. A failed check still vetoes an apparently positive verdict.

### Shorter question references

Six more AQA papers now use the printed question numbers during whole-paper review. The existing translation back to the original identifiers runs before findings are attached to an item. The full passages, credit, byte limits and pairs that the reviewer may cite stay the same. Across 52 seeds on each of eight AQA Accounting, Business and Economics papers, 7,644 references matched the printed numbers on 416 blueprints.

For the six affected sample papers, a recording reviewer returning no findings needed 99 requests and 1,017,138 prompt bytes instead of 156 requests and 1,656,624 bytes. This measures the plan for an assembled paper. A live run can stop much earlier if a question fails review.

### Independent source checks on Edexcel Economics

The editor gets the result of a separate calculation from the printed source. In the elasticity table, the largest positive income elasticity gives the largest increase in demand following a 1% rise in income. In the current account chart, all readings must be negative and at least one interval must narrow for the deficit answer to be unique. For the written question, a change from −4.2% to −5.1% increases the deficit size by 0.9 percentage points. The calculation must match the mark scheme before the editor sees it.

Across 157 seeds per paper, the checks covered 28 elasticity questions, 93 current account questions and 63 written calculations. All 1,126 altered cases were rejected by the source checks. Independent editing and difficulty review still apply. The five affected generators use new checkpoint versions.

### Business case studies and marking

A local Granite 4 Micro trial at seed 26080106 completed Business Paper 2 on the preceding revision. The model reviewed all 11 fixed questions and the assembled paper. The package records no model-authored items. Review of the printed set found that the sales index could be mistaken for revenue, the price of a cargo bicycle was implausible, and the partnership scheme could award four of six marks for one side alone.

The new Paper 2 revision defines sales in units and uses products consistent with the prices. The printed market series and assessed calculations keep their original numbers. Question 01.1 still requires selecting the sales series from two indices. Question 02.1 uses a single series. The partnership question now allows three marks for each side, preserving three marks each for knowledge and application overall. The three evaluation pages put a relevant passage from the case alongside a question that helps markers assess the reasoning behind a judgement. The preceding credit and level boundaries remain authoritative.

Earlier revisions use their original case text, series and credit. A new Business checkpoint version prevents replay of superseded reviews. When a whole-paper check identifies a problem in a fixed question, the shared UK generator reports the printed question number and issue category. It withholds internal paths and raw reviewer text. The rejection still stands.

### OCR recall wording

In the same trial the model selected processor inputs for OCR Computer Science Paper 1. The app turned that permitted choice into 23 words for a 21-word slot. Two more Paper 1 choices and one Paper 2 choice also exceeded their limits. Shorter wording for the four aspects keeps the command, the two named subjects, both credit points and the original length limits. Across 52 paper blueprints all 676 eligible paired recall prompts met their own limits. Regression tests also reconcile the answers and reject repeated credit. OCR Computer Science now has its own checkpoint name so these requests cannot consume earlier review receipts.

### Small-model input selection and review evidence

On AQA Business Paper 2, the single-worker compact Ollama profile can design the period for question 02.1. The model sees five annual index readings and a short list of valid periods. It never supplies the calculation result. The first question already uses the full series, so the second comparison starts later. A flat pair, a base of 100 or a repeat of the full-period operands would make the exercise less useful. With fewer than two alternatives, the generator keeps the standard comparison without spending a model call.

The chosen years determine both operands, the printed substitution and the answer. An explicit choice is replayed before solving and reviewing the question. The saved scheme is checked against the original seed, the selected period and the printed series. A preview cannot claim a live choice. The item still has fixed wording and credit, so a model selection does not qualify as live prose authoring.

In a pilot with Granite 4 Micro, seed 26080106, the model chose 2022 to 2023. Sales increased from 91.8 to 93.6 on the printed index, giving 2.0% to one decimal place. The full-period comparison would have given 20.9%. The pilot finished all 11 items and the paper review. This result covers one paper and one seed.

On Business Paper 1 the financial reviewer now reads the same statement rows as the candidate, including the amounts. The private calculations remain hidden. Paper 3 asks about sampling and advertising in the first question and pricing in the fourth. Each extract has its own named index and two measures. Rendering and review use the same series. Previous source revisions retain their original figures and prompts.

For AQA Economics discussions and evaluations the reviewer must locate the printed criterion permitting a supported judgement on either side. The second review includes the actual question. A one-sided replacement cannot satisfy the first check by mentioning a judgement. Numbered whole-paper citations use the same eligible owners, question pairs and evidence types as text citations. Apple Intelligence retains its integer bounds. All responses still go through the independent reference checks.

### Matching each review to the printed evidence

Business Paper 3 has six named extracts in a single booklet. An early Granite run reported that analysing a survey’s effect on advertising duplicated a question about training and productivity. Both questions had the same complete booklet, so the confirmation compared only their wording. Keldin now builds each set of figures once per case. For a suspected duplicate across two named extracts, the reviewer sees the two questions, the corresponding paragraphs and their figures in one request. A confirmed duplicate still blocks the paper. The general review retains the entire booklet to check for answer leakage. The revised case also distinguishes dividends from project payback and gives the sales scenarios a common end date and unit.

AQA Economics diagram reviewers receive the relevant clause when price and quantity each have a separately stated direction. Shared wording stays intact. The app still checks both directions.

OCR Economics Paper 1 separates a national activity index from three regional surveys. The percentage question uses 2021 to 2025. The comparison asks for direction and size in index points from 2022 to 2024. Both questions must use the chart the candidate sees. Paper 2 awards two marks within the evaluation for analysis using both sets of readings.

Both alternatives in Section B now require an applied diagram, with eight quantitative marks included in the 25. Section C has no such requirement. The printed grid and marking rules use the same five positive levels. See OCR’s June 2025 [microeconomics](https://www.ocr.org.uk/Images/752430-mark-scheme-microeconomics.pdf#page=19) and [macroeconomics](https://www.ocr.org.uk/Images/752431-mark-scheme-macroeconomics.pdf#page=34) schemes.

The [OCR specification](https://www.ocr.org.uk/Images/536455-specification-accredited-a-level-gce-economics-h460.pdf#page=33) requires at least 20% quantitative marks across the qualification. The three practice papers allocate 16, 16 and at least 17 of 240 marks. Paper 3 counts individual questions before grouping the multiple-choice row. A numerical trade question adds a mark only when the candidate receives the relevant figures and options. This distribution reflects Keldin’s tasks and differs from the [June 2025 Themes grid](https://www.ocr.org.uk/Images/752432-mark-scheme-themes-in-economics.pdf#page=34).

### Saved cases and diagram review

Business Paper 3 records the clarified forecast as revision 7. Revision 6 keeps its original stakeholder and capacity questions, source text, charts and credit. Rebuilding all eight company cases with the previous generator reproduced their revision 6 blueprints and 48 sets of figures.

OCR Paper 1 uses the same policy and activity questions in preview and live mode. The index comparison explicitly names Figure 1 in the exported marking points. The supply diagrams for 1(b) use the width of the marking table. Optional diagram guidance now addresses the activity question in 1(e) and explains what the index alone cannot establish. In the external-cost example, marginal social cost lies above marginal private cost.

### Edexcel source references and retries

Paper 3 can place the same pharmaceutical case in either section. Keldin supplies the reference and asks the compact model for the verb or focus. The external cost calculation compares output with efficient output and checks the cost against the named extract. For specialist labour, both sections give vacancy growth, duration, pay growth and turnover in the text. Section A also requires a matching table. Section B cites Extract E alone. The reviewer still checks the amounts and the economic reasoning.

Repeating the same compact question and source after a failed source check keeps the original rejection. A different draft still has to pass review. Version 20 leaves older Edexcel checkpoints on disk and requires a fresh review. The tests cover changed units, swapped rates, missing tables, incorrect labels and an extract that contradicts the proposed explanation.

### Checking the model’s reading against the printed task

A positive verdict was unreliable on its own. In a local probe a 3B model accepted both debit and credit versions of the same receivables example. Asked to read the entry instead, it identified the direction in all four customer and sales variants. The Accounting review now checks the account and the direction separately. Any reported defect still prevents approval.

For AQA Economics expenditure choices the solver provides the two products and their signed difference. The editor sees the printed choices and checks the working without being told the credited option. The model must choose the option independently and may still reject the wording or the calculation. The app compares the choice with the reconciled solution. The private calculations are kept out of the question.

The theory workload reference describes an exact, source-free theory question as standalone. The context criterion still has to pass. The model alone missed references to a missing figure in a probe, so the tests also check that adding such a reference loses the verified workload and fails the independent check against the original proposition.

The index reviewer reads precision as words. The Computing reviewer reads the proposed fix separately from the faulty recursion and checks whether a free core suffices for sequential work. The review version changes with these requests. No earlier review receipt qualifies a revised question. Paired item tests measure these changes separately from live publication of an entire paper.

### Applying the same checks to related tasks

A local review reached the second question of each Economics essay pair and confused the absence of a required external source with a context failure. The workload packet now describes a standalone requirement in words. The nine checks still include whether the supplied question is self-contained. The before and after gaps in income shares use the same blind comparison as expenditure.

The sales ledger editor now sees the introduction above the two journals, including the sole trader and period. The PDF and reviewer share the same wording. Accounting variance checks retain the exact command and still require every variance. The recursive search reviewer keeps a one-sentence question intact when there is no separate description of the fault.

The AQA database exercise names users A and B and gives their write order explicitly. Both still read the same original count. The independent solver checks both the stale write and the correct serial total. It recognises the earlier schedule for saved papers. Reversing the stated order cannot reuse the same solution.

### Journal totals and concurrency

The ledger review separates the requested account, the period covered by the figures and the presence of a defect. In a local trial the model sometimes misread an individual entry as an annual total. Keldin checks both journal lines before sending that request. The model’s account, period and independent ambiguity checks can each block the item.

The printed command still uses “labour”. An editor quoted the complete instruction with “labor”. The private quotation matcher now recognises either spelling while requiring rate, efficiency and overhead expenditure in the same order. A missing variance or a volume variance in place of expenditure still fails.

Naming the booking users alone left their concurrent access implicit. The revised wording retains the explicit concurrency condition and names the first and last writer. The existing reviewed-topic audit runs unchanged.

### Floating-point field order

Granite 4 Micro picked B for all three versions of the binary format prompt when asked for a letter alone. Changing the repetition penalty did not change those readings. Asking for a field name first distinguished the original order, a reversed order and a description with no order. This was an item experiment. It cannot qualify a whole paper.

For the OCR floating-point task, the editor now returns the field name and letter in one request. Both must match the expected first field. The printed format must independently put the mantissa before the exponent. The unsigned addition review keeps its existing response type. Assessment review version 40 prevents reuse of the old letter-only result.

### Direction, unit and timing checks

For income shares, the independent solver computes both differences and the signed change. The editor sees the calculation before the printed options and returns the direction before choosing a letter. The reported direction and the chosen option must separately agree with the solver. A reported wording issue still blocks publication. Expenditure and ordinary choices retain their existing response format.

The serial Granite 4 Micro 3B experiment selected the correct letter in four rotations for both a falling and a rising gap. On deliberately inconsistent signs it sometimes followed the wrong sign without flagging the error. Model feedback cannot replace the independent arithmetic.

The activity-based costing reviewer requests a quote including the cost basis. The graph traversal reviewer reads the proposed correction separately from the faulty behaviour. Its timing and the recursion reference have to agree with the correction. With the timing removed, the model sometimes guessed an order. The printed correction is therefore checked directly as well. The assessment review version changes to 41.

### Duplicate demand across questions

When the evidence scan proposes duplicate demand, the confirmation now asks whether the two tasks require the same result or explanation. A strict Boolean replaces the choice between two similar labels. The separate comparison of source data is unchanged. The request hash covers the instructions and response schema.

Granite 4 Micro 3B distinguished seven Accounting pairs in both directions and recognised seven identical controls in the production comparison. A separate wording experiment also identified two paraphrases as duplicates. These item probes supplement the live review of each paper.

### OCR synoptic percentage changes

Question 31 uses the first extract and its own Figure 1.1. The source check keeps those references and the locked method, guidance and credit intact. It checks the series name, dates, signed precision, calculation inputs and expression before using the index review shared with the other OCR papers. The demand review sees the bound extract and labelled series. The separate wording check identifies the requested quantity and precision without seeing the answer. Review receipts advance to version 42.

Across 25 seeded synoptic papers the independently calculated changes agreed with the table readings and answer keys for 20 increases and five decreases. Tests alter the extract, figure, values, endpoint dates, requested precision and marking to check that mismatched evidence is rejected.

### Scoped synoptic review

For the bound H460/03 percentage calculation, compact local models review the wording after independent arithmetic and source checks. Other providers retain the full batch review. The v43 receipt invalidates cached decisions from before this split. The dispatch test checks both modes against the same question and keeps the Paper 1, Paper 2 and business controls.

### Finder metadata in the backend staging directory

Finder recreated .DS_Store during two consecutive builds. Remove only this metadata after moving the checked backend. Keep rmdir strict so other files block the build. Both cases are exercised using temporary paths.

### Reading paired indices in OCR Economics

Granite transcribed 112 to 111.8 correctly but called it an increase. For the two-mark inverse relationship task, compare the first two observations of each named series independently of the proposed marking. Check the figure number, dates, labels and question wording before deriving the two signed changes. An unchanged series cannot establish opposite movements. Keep the second-pass model review and demand checks in place. Review receipts from before this change are invalidated.

On a live paper, the first pass reported matching answer letters across unrelated questions as disclosures. Paper 3 now uses the same bounded, numbered review as Papers 1 and 2. It checks findings against the actual candidate-facing passages before repair. The existing requirement for a changed, complete repair remains in force.

### AQA Economics interest rates, trade and recommendations

The selected-response solver now shows the change in rates, credit share and expected effect instead of asking the reviewer to reconstruct that calculation. The depreciation question states that exports and imports start equal in value and gives absolute elasticities. The independent calculation shows the sum and explains the above, below and equal cases. Review receipts from prior to this change expire.

A recommendation can earn full marks for either conclusion supported by analysis and evidence. A trial opening with a generic instruction moved the judgement out of the marked AO4 row. The regression test checks the actual marked row, alongside the existing printed page-count check.

### Recovery during serial compact generation

A live AQA Economics run exhausted the previous 31.75-second wait and pressure returned to normal shortly afterwards. Keep the short initial retries, then sample every eight seconds for up to 119.75 seconds of total sleep per interrupted request. This applies only to transient low headroom and elevated pressure. Tests simulate recovery at 45 and 115 seconds, persistent pressure and a sensor disappearing during recovery. A missing sensor ends the wait immediately. The request still requires a fresh successful admission before transmission.

### Quoted OCR Economics evidence

For the relationship questions, verify the model's ordered quotations of the cause and benefit against the marked economic mechanism. The independent solver still reconciles the full marking criterion, tariff and source values. A trend without a mechanism, invented wording, reversed evidence, or the wrong channel cannot justify credit.

For the essay, read the complete opening premise from the question before evaluating the separate judgement criterion. The model must reproduce that premise exactly. Across eight printed case variants Granite distinguished the opening condition from the possible outcome in the instruction. Reject the alternate premise, the full prompt in place of the premise, and a scheme requiring one conclusion.

The source-authority regression also supplies the opposing printed scenario verbatim and requires the editor to identify the source conflict.

### OCR Computer Science checks for small local models

Keep the printed questions and marking unchanged. Ask about the transition from 1NF to 2NF, and test assignment order by tracing both versions separately. In the insertion trace, a denotes previous.next and b denotes new.next. The complete verified stem is required before the trace. Reversing the assignments must change the final value of b. The separate solver still checks the actual pointer operations. Short counterexamples isolate object identity, the order of validation, counter reads, separate lists and short-circuit evaluation.

The recall workload now shows the reviewer the private, independently derived credit for each fact. Granite accepted deliberately mismatched tariffs in isolated prompt trials, so the independent check that the tariff equals the number of derived facts remains essential. Tests check the private boundary and reject the one- and three-mark versions of the two-fact task from the verified workload path. Neither the nine review criteria nor their refusal rules changed.

A two-mark question cannot request two unused definitions when a previous question has already assessed two of the three available terms. In that case the author selects a paired recall focus on base and recursive cases. The same two one-mark awards, independent solver, demand and whole-paper checks apply.

When a cited clue already contains the entire unshared source and neither question needs choices for interpretation, show it once. Ask whether it supplies a fact, reasoning or result that answers the other task. A search routine's required outputs are instructions, whereas a statement about how trace tables work can supply credit. In an isolated Granite trial the reviewer distinguished two instructions from three disclosures, including a disclosure appended to an instruction. Partial citations still receive surrounding text and shared passages retain their context.
