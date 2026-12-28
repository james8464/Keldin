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
