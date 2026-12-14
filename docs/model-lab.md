# Local model experiments

Run these commands from the repository root in the project Python environment. Keep the output outside the checkout. The reviewer experiment and the generation matrix answer different questions.

## Test a model's ability to catch a wrong answer

```sh
lab=$(mktemp -d)
python -m tools.model_lab prepare "$lab/economics" --subject economics --per-family 8 --seed 42
python -m tools.model_lab evaluate "$lab/economics" --ollama-model qwen3.5:2b-q4_K_M --split valid --output "$lab/validation.json"
```

Choose the exact tag of an already installed local Ollama model. The client uses the app's local resource checks and a single structured request per example. A transport or resource failure stops evaluation. No provider output is saved in the report.

The generator supports `economics`, `computer-science` and `all`. It builds original exercises from six OCR H460 numerical operations and six Boolean expressions suitable for AQA 7517. The Boolean exercises use a four-choice reviewer format. This is a focused skill check, with no claim that the choices reproduce the exam format. Economics answers pass exact rational arithmetic and the production choice solver. Boolean answers must agree with the app's parser and an independently specified truth table.

Each exercise has a correct and an incorrect proposal. Both stay in one split. The train, validation and test splits use different calculation families or circuit structures, fixed across seeds. With both subjects and eight questions per family, the three files hold 96, 32 and 64 examples respectively. Changing the seed varies the examples within each family. Repeated examples across different seeds are possible, especially for small numerical domains. Keep one split assignment for an entire experiment.

The manifest records the seed, subject, counts and file digests. The audit file maps each example to its topic, calculation method and answer. Training and evaluation regenerate the data and reject edits, even edits accompanied by updated hashes. No imported papers, model outputs, student records, transcripts or assessment packages enter the training set.

## Run an optional LoRA trial

On Apple silicon with the project's MLX build dependencies, set `MLX_MODEL` to an installed, trusted chat model directory whose licence permits fine-tuning. The lab checks available memory and tests Metal in a separate process before reading the model weights. The base weights stay frozen. Each trial needs a new adapter directory.

```sh
python -m tools.model_lab train "$lab/economics" --mlx-model "$MLX_MODEL" --iterations 20 --output "$lab/trial"
python -m tools.model_lab evaluate "$lab/economics" --mlx-model "$MLX_MODEL" --split valid --output "$lab/base-valid.json"
python -m tools.model_lab evaluate "$lab/economics" --mlx-model "$MLX_MODEL" --adapter "$lab/trial" --split valid --output "$lab/trial-valid.json"
```

The trainer masks the exact prompt tokens used for evaluation, including any reasoning markers the chat template inserts when thinking is off. Training stops before writing an adapter if the template changes this prefix or the answer would be truncated. The trainer updates at most four layers with batch size one and receives only training and validation examples. Its receipt pins the base weights, dataset, adapter and configuration. The app never activates an adapter automatically. Keep the test split sealed until you have selected a trial. Then compare both reviewers on exactly the same examples.

```sh
python -m tools.model_lab evaluate "$lab/economics" --mlx-model "$MLX_MODEL" --split test --output "$lab/base-test.json"
python -m tools.model_lab evaluate "$lab/economics" --mlx-model "$MLX_MODEL" --adapter "$lab/trial" --split test --output "$lab/trial-test.json"
```

Check `false_accept_rate` first. The denominator is all deliberately incorrect proposals. Then compare `joint_accuracy`, which requires the right answer and the right verdict. Also inspect `missed_valid`, malformed output and family counts. A reviewer that always rejects can have zero false accepts. Model scores on these small synthetic exercises do not establish paper quality. Keep provider and decoding settings constant for a before-and-after comparison.

## Check actual paper generation

```sh
python -m tools.live_generation_matrix --dry-run --seed 42 --output "$lab/run-a"
python -m tools.live_generation_matrix --dry-run --seed 99 --output "$lab/run-b"
python -m tools.matrix_diagnostics "$lab/run-a/matrix-report.json" "$lab/run-b/matrix-report.json" --output "$lab/preview.json"
```

For live evidence, replace `--dry-run` with `--provider ollama --model qwen3.5:2b-q4_K_M` on a machine that can run that model. Keep each matrix folder intact. Package digests and identities are checked before scoring. Each analysis requires a single model, weight digest, runtime and execution mode. Repeated route and seed pairs are rejected to prevent a resumed report from inflating the sample.

The output includes each registry route, successful seeds, median elapsed time and peak backend resident memory. Separate model-server and GPU memory are excluded. Untested routes have a null success rate. A live matrix digest appears only if the existing release verifier accepts all receipts. Preview performance cannot qualify a model.

The replay checks multiple-choice items with deterministic solutions available from their printed task data. Compare `checked_keys` against `multiple_choice` for coverage. For agreed keys, each distractor is submitted to the production solution and scheme check. Unsupported questions and key disagreements supply no negative trials. Inspect `solver_errors` as well. This measures automated consistency, with no guarantee of examiner agreement.

Variation is measured across shared item IDs among passed seeds. `same_prompt` counts exact repeated wording. `same_content` additionally checks the retained source, choices, marks and scheme. `repeat_instances` counts copies beyond the first occurrence of each distinct version in those slots. These checks do not detect semantic paraphrases or compare PDF rendering.

To gate a candidate against earlier runs, pass the corresponding raw matrix reports with matching routes and seeds.

```sh
python -m tools.matrix_diagnostics "$lab/new-a/matrix-report.json" "$lab/new-b/matrix-report.json" --baseline "$lab/run-a/matrix-report.json" "$lab/run-b/matrix-report.json" --max-cost-ratio 1.25 --output "$lab/comparison.json"
```

A regression produces a nonzero exit after saving the report. The optional cost ratio sets a relative limit on median time and peak backend memory. Use the same hardware and comparable load. Differences in solution coverage, incorrect answer acceptance and repetition are checked even without a cost limit.

## Keep student calibration separate

Use `python -m tools.calibrate_student_responses --help` for the consent, encrypted store and specialist policy workflow. Only actual learner evidence can support empirical difficulty calibration. The default draft policy cannot promote a route. Neither the reviewer scores nor matrix diagnostics change qualification records.
