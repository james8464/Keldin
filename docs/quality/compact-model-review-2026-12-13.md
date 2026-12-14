# Compact local model review

## What changed

Single-worker UK generation on a local Ollama server selects the compact path for explicit parameter tags of up to 4 billion parameters. The 2B and 4B recommendations both use it. A size such as `3.8b` or `500m` counts. A quantisation label, an unlabelled alias or a remote endpoint does not. The threshold is an engineering choice based on the two smallest models in the guide. It does not certify their accuracy.

- **Less repeated text.** Edexcel reviews carry a single copy of identical credit and printed source fields. Conflicting fields stay visible. Full candidate identity and reference fingerprints remain in the saved evidence.
- **Smaller decisions.** For shared UK and Edexcel questions without a specialist check, the reviewer answers one concrete question for each required skill before estimating demand, timing and fit. Each decision can be absent. Missing fields, unknown decisions, failed checks and reported issues block approval. The optional narrative has been removed from this response. The list of problems remains.
- **Checks independent of the model.** Two linked Edexcel investment questions use the same validated quarter labels and printed values. The selected response uses decimal subtraction and requires one matching option. The written response uses a conditional causal link from investment spending to aggregate demand. Checking the answer against the key and reviewing the workload remain separate steps.
- **Bounded correction.** On a malformed draft or solver response, the existing retry can identify a missing field, a wrong type or an incorrect count. It sends trusted schema instructions without echoing model prose. It cannot change a substantive review decision. Context checks, memory admission, local-only routing and the French workflow remain in place.

## Why these changes

[Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs) describes schema-constrained decoding and response validation. [Zhou et al.](https://arxiv.org/abs/2205.10625) studied decomposition into simpler subproblems. This implementation keeps the related skill checks in one request to avoid repeated prompt processing. [Kamoi et al.](https://arxiv.org/abs/2406.01297) review the limitations of relying on a model to correct itself without reliable feedback. Keldin uses the printed data, the response schema and the existing scoring checks as external evidence.

## What was measured

The paired local experiment used `qwen3.5:2b-q4_K_M` on the same Mac, one request at a time. Both paths used the same generated question, specification, reference target and available deterministic solution. The control used the general difficulty review. The compact path used its normal specialist checks where available. Each request used the app's grammar, temperature and output allowance, seed 0, an 8,192-token context and thinking off. The local Ollama chat endpoint supplied responses to the review harness. No paper was released by the harness.

Build Economics A blueprints from the bundled syllabus with seeds 26094618 for Paper 1 and 26094619 for Paper 2. Use 1/4(a), 2/2(a), 2/2(b), 1/5(a), 2/3(a) and 2/5(a), in that order. The last three items were held out during prompt development. For three negative controls, replace the first three instructions with a request to state the definition of a public good, change the command to `state` and retain the original sources, credit and targets. Pass each through `require_difficulty_review` once. Count acceptance only after the application validates the review.

### Paired results

| Measure | General review | Compact review |
| --- | ---: | ---: |
| Unmodified tasks accepted | 0 of 6 | 6 of 6 |
| Changed tasks rejected | 3 of 3 | 3 of 3 |
| Total input tokens | 24,420 | 8,051 |
| Total output tokens | 1,880 | 1,447 |
| Sum of elapsed times for nine calls | 66.4 s | 47.0 s |

Input token use fell by 67%. The general reviewer frequently omitted a required skill even when its text described that skill. The host rejected those inconsistent results. Shortening the prompt alone still produced errors in early trials. Per-skill decisions with examples and a separate calculation check were more effective on this sample.

The timings are illustrative. The compact run preceded the general run, the model may have been resident and other work was running on the Mac. Compare token counts for a less variable measure of work.

### Testing the independent solver

A separate test ran the Edexcel solver, mark scheme comparison and difficulty review together for four individual parts. In the first run, the solver called the third quarterly observation (21.6%) Quarter 4 and its written answer passed the review. The calculation part already used the correct observations. Both parts now look up the printed quarters by label. The corrected run produced the following results.

| Paper and part | Subject matter | Check | Result |
| --- | --- | --- | --- |
| 2, 2(a) | Investment share | 24.2% less 20.8% gives a fall of 3.4 percentage points, independent of option order | Accepted |
| 2, 2(b) | Aggregate demand | Same quarterly observations, conditional link from falling investment spending to lower aggregate demand | Accepted |
| 1, 4(a) | Imperfect information | Independent model solution, scheme reconciliation and demand review | Accepted |
| 2, 3(a) | Financial markets | Independent model solution, scheme reconciliation and demand review | Accepted |

The regression tests change the chart figures, reverse the labels, remove values, change the unit, duplicate an option and supply an incorrect answer key. Other tests cover malformed JSON, untrusted extra fields, timing mismatches, missing skill decisions and explicit reviewer rejections.

## Application checks

The two regression suites passed 1,417 and 360 tests. The signed release build completed all 21 UK preview routes and produced 49 PDFs. The bundled Swift guide returned 8K for the two smallest models and 16K for the two larger models checked. For seed 26094619, the 36-page question paper and 26-page mark scheme both passed PDF validation. Visual inspection of question pages 4–5 and marking pages 7–8 confirmed the quarterly values, option D and the application credit.

The signed command-line attempt at live Paper 2 generation stopped at memory admission. The environment denied access to the macOS pressure reading. The model experiments used a local test harness. An end-to-end live paper remains unverified.

## Limitations

This is a small comparison of review behaviour on one quantised model and two Economics papers. The controls test one type of mismatch. They do not measure the false acceptance rate for arbitrary factual errors. Different models, topics and seeds may behave differently. The compact profile still rejects incomplete responses, and a paper can still stop when the model cannot meet the standard.
