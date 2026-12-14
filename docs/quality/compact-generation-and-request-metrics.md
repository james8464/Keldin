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
