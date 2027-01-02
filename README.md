# Keldin

Keldin makes unofficial A-level and university admissions practice papers on a Mac. You can print a paper and its mark scheme separately, or work through a timed admissions test in the app.

The example below shows how a two-mark question in the paper lines up with the answers in the mark scheme.

[Run on macOS](#run) · [First run](#first-run) · [Review a practice set](#reviewing-a-practice-set) · [Classroom packs](#classroom-packs) · [Build checks](#build-checks)

## Follow a question through marking

**Question 01.1 · 2 marks**
Name the two missing categories in the software classification diagram.

| Evidence in the generated question | Accepted answer | Marks |
| --- | --- | ---: |
| Spreadsheet and image editor | Application software or applications | 1 |
| Aster Backup and Lumen Scan under system software | Utility software | 1 |

“Applications” earns the first mark. For the second, the diagram already gives you the heading “system software”. Backup and scanning are the clues to the missing category, *utility software*.

This example comes from page 2 of the Computer Science Paper 2 practice paper and page 6 of its mark scheme in the December 2026 build.

<details>
<summary>Repeated questions, older installations and app files</summary>

A separate OCR Computer Science preview at seed 270100 repeated a question and its marking points. Keldin now reserves the original syllabus points before selecting alternatives. Eight fixed seeds passed the same duplicate check after the repair. [Reproduction and limits](docs/quality/ocr-computer-science-preview-uniqueness-2026-11-02.md) · [Regression tests](tests/test_ocr_preview_uniqueness.py). This measures preview consistency. Live model output still needs independent review.

The app, build targets, backend helper, bundle identifier and new storage paths
use Keldin. Earlier settings and local files are imported without replacing newer
Keldin data. See [migration notes](docs/keldin-migration.md) for sandbox and
Keychain access limits and the manual import action.
The editable app icon is `macOS/Keldin/AppIcon.icon`, an Icon Composer
document with seven separate page shapes.

</details>

## What it does

Keldin generates exam-style practice papers and marking guidance on a Mac and writes
them as PDFs. The app covers:

- AQA Accounting Papers 1–2, AQA Business Papers 1–3, AQA Computer Science Papers 1–2
  and topic banks, OCR Computer Science Papers 1–2, and AQA, OCR and Edexcel A
  Economics Papers 1–3.
- Offline TMUA, historical Oxford TSA Section 1, SAT and all five ESAT modules for
  practice. Choose an original form, study with hints or run a timed attempt.
  Printed papers have fixed questions. Scores are raw marks only.
- Offline short exercises, classroom variants, separate answer keys and local
  marking of anonymous response sheets. The full-series action queues a
  board's complete papers in order, excluding topic banks.
- A question paper and mark scheme for each run, plus a source insert where the paper
  needs one.
- A layout preview that paginates a paper without calling a model, so page furniture
  and answer space can be checked before spending compute.
- Documents and History views for generated files, and a Mac Benchmark for hardware
  speed. Benchmark results describe the Mac, not paper quality.
- Four live generation routes, subject to setup: Ollama and MLX locally, or
  OpenAI and Anthropic with a hosted account.

Subjects and boards come from `Resources/generator-registry.json`. The catalogue also
lists wider subjects that are not finished; the app shows only families marked
`advertised` in the registry.

## Model providers

| Provider | Where it runs | Notes |
| --- | --- | --- |
| Ollama | Local | No API key needed; the model must fit memory and disk. |
| Local models (MLX) | Local | Uses prepared local weights on Apple Silicon. |
| OpenAI | Hosted | Your API key and explicit consent. |
| Anthropic | Hosted | Your API key and explicit consent. |
| Apple Intelligence | On-device | Live paper generation is temporarily unavailable because the system model did not pass the current paper checks. Layout previews need no model. |

The macOS app asks for consent before sending paper content to a hosted
provider. See [Privacy](#privacy) for what each provider receives. DeepSeek is
limited to archived French NSI development workflows, not UK paper generation.

Live generation uses the selected model to write questions in authoring slots.
Paper blueprints set the marks, coverage, and response format. Some slots fix
the printed task because its wording and source determine the answer or marking.
The app validates both kinds of slot before export. When a slot requires model
authorship and the retries fail, generation reports the error.

The default MLX integration is **Built with Llama**. Keldin downloads the
[quantised Llama 3.2 model](https://huggingface.co/mlx-community/Llama-3.2-3B-Instruct-4bit)
only when you prepare it. Review the [Llama 3.2 licence](https://huggingface.co/meta-llama/Llama-3.2-3B-Instruct/blob/main/LICENSE.txt)
before use.

## Requirements

- macOS 15 or later on Apple Silicon.
- Xcode 26.4.1 with the command-line tools selected, plus XcodeGen
  (`brew install xcodegen`).
- Python 3.12 for the backend virtual environment.
- Poppler for development checks (`brew install poppler`). The packaged Mac app is self-contained.
- A local model that fits the Mac, or an account and API key for a hosted provider.

AQA A-level Business practice follows [specification 7132](https://www.aqa.org.uk/subjects/business/a-level/business-7132/assessment-resources),
which has its last exams in 2027. Keldin does not yet support
[specification 7138](https://www.aqa.org.uk/subjects/business/a-level/business-7138),
which has its first A-level exams in 2028.

## Archived French NSI research

French NSI generation is not available in the app. Existing PDFs remain in
Documents. The [research notes](docs/french-baccalaureat.md) and
[Occitanie project record](docs/occitanie-project.md) remain in the repository.

## Release status

Active development, not an examiner-qualified or App Store-approved release.
Build and automated checks do not establish identical appearance, originality
across every generated paper, or empirically matched difficulty. Preview papers
are not live AI qualification evidence. See the
[Mac App Store checklist](docs/MAC_APP_STORE.md),
[release verification steps](docs/ASSESSMENT_QUALITY.md), the
[teacher-feedback review](docs/quality/teacher-feedback-review-2026-09-27.md) and
[open release gates](https://github.com/james8464/Keldin/issues/8).

## Run

```bash
cd macOS
make backend-env     # once: creates .venv and installs backend dependencies
make build-and-run
```

If Xcode command-line tools are selected instead of Xcode:

```bash
sudo xcode-select -s /Applications/Xcode.app/Contents/Developer
```

## First run

For admissions practice, open **Admissions Tests**, select a test and choose
**Create Practice Paper**. TMUA and SAT also offer individual papers or sections.
Choose Form A for the original questions or a numbered form for a repeatable
mix. Some items recur across forms. No model or account is required.
**Official preparation resources** links to additional practice and the TSA archive.

For **ESAT**, choose one module or turn on **Combine modules** to take
Mathematics 1 with one or two of Biology, Chemistry, Physics and Mathematics 2.
Each module has its own 40-minute timer, 27 questions and printed answer sheet.
Check your course requirements before choosing modules.

For **SAT**, timed practice can adapt the second module independently in
Reading and Writing and in Math. Keldin uses a practice threshold of 65%
correct in the first module, counting blanks as incorrect. This is an
unofficial practice rule. It cannot predict an official score. Turn off
**Adaptive second modules** to follow the same questions as the printed form.

For A-level papers, follow these steps.

1. Choose a subject and exam board in the sidebar. Select a paper or, where
   available, choose **Topic Practice** and a topic.
2. Select **Layout preview** and **Create Preview** to check page breaks and
   answer space with sample questions. This works without a model or API key.
3. For new questions, select **Live paper** and choose a provider. For Ollama,
   use **Check this Mac** in Settings before downloading a model. Select the
   installed model in the workspace.
4. Use the create button or press **⌘Return**. In Documents, switch between the
   question paper and its mark scheme. Review both before sharing them.
   The output folder is set in Settings and defaults to Downloads for a direct build.
5. Search **History** by subject, board, topic or model. **Duplicate Configuration**
   restores your choices without starting a job. For a memory pause, use **Restore
   for Retry** and keep the original settings to reuse saved progress.

### Practice and classroom use

Choose **Build a practice set** in any available A-level workspace. Select the
topics, level and question count, then build. Short exercises carry one mark
each. These are revision sets, with a different structure from full papers.
Review the question and solution before sharing. Add a question, use a passage
from a local PDF, or reuse standalone choices from the most recent paper when
available. Lock any question you want to keep. New variants preserve topic and
level for unlocked questions. Their difficulty has not been statistically equated.

### Reviewing a practice set

If I guess an answer and get it right, I still want to come back to it.
Choose **Flag for review** on any question. **Next flag** and **Next blank**
jump to the next matching question and wrap back to the start. A field
containing only spaces counts as blank. The timer keeps running.

Once you've submitted, try the filters above the worked answers.

| Filter | What you can practise again |
| --- | --- |
| Missed | Every question that scored zero, including blanks |
| Blank | Just the questions you left unanswered |
| Flagged | Anything you marked for review, even if you got it right |

Select **Study these questions** for a fresh, untimed attempt in the original
order. On the full list, **Study missed questions** still retries all errors.
Flags stay in the current attempt. They don't change the score or get saved
to practice history. [Practice code](macOS/Keldin/Features/Practice/PracticeRunView.swift)
and [the checks I use](macOS/Tests/PracticeBuilderTests.swift) cover the timer,
marking and retries.

### Classroom packs

**Classroom** exports up to six forms. Share only the Student folder. The
Teacher folder contains worked answers, editable JSON forms and tab-separated
answer templates. Use **Open form** on the same board to restore the matching
JSON before marking. Retain the header and form code, use a unique anonymous ID
per line and leave unanswered cells empty. Choose **Mark answer sheet** for
scores and per-question counts. The limit is 500 rows per sheet. Text answers
ignore case and surrounding whitespace. Numeric answers use a decimal point
without units. Review unexpected results before sharing scores.

**Create full series** uses the current preview or live settings for each full
paper. Finish local setup or hosted consent first. A failure, cancellation or
change of target stops continuation. Previously completed papers stay available.

## Build checks

```bash
cd macOS
make backend-env
make test
make preflight-app-store
```

The default preflight checks the bundle, not App Store upload readiness. For a
local development-signed sandbox build, use your own team and signing home:

```bash
HOME_PATH=/absolute/path/to/your/user-folder make preflight-app-store \
  SIGNING_IDENTITY='Apple Development' SIGNING_TEAM=YOUR_TEAM_ID
```

The build wrapper normally uses an isolated home folder, which cannot see your
Xcode signing configuration. `HOME_PATH` selects the existing signing home; it
does not copy credentials into the checkout. `SIGNING_STYLE=Manual` is available
for a manually provisioned identity. Release uploads still require the appropriate
distribution identity, provisioning, runtime testing and App Store review.

For automated checks on a restricted worker, use
`make build CONFIGURATION=Release HEADLESS_BUILD=YES` and
`make preflight-app-store HEADLESS_BUILD=YES`. This mode builds into separate
directories with the checked-in bitmap icon and ad-hoc signing. It checks the
bundle and the Store sandbox configuration without producing a distributable artifact.

For offline experiments, see the [local model guide](docs/model-lab.md) and
[compact generation metrics](docs/quality/compact-generation-and-request-metrics.md).

## Choosing an Ollama model

In Settings, choose **Check this Mac** before downloading a model. Keldin
estimates fit using current memory pressure, available memory, and disk space.
The estimate is not a guarantee, so generation checks memory again before it
contacts the local model. Closing memory-heavy apps can help with available
memory, but it cannot raise the Mac's physical memory limit.
Single-worker Ollama authoring handles one question per request and saves
accepted work before advancing. Leave parallel generation off when memory is
tight. Status and model-guide checks do not load the PDF generation stack.
Single-worker UK generation on a local Ollama server uses the compact profile
for explicit model size tags up to 4B, including `qwen3.5:2b-q4_K_M` and
`qwen3.5:4b-q4_K_M`. Aliases without a size and quantisation labels alone
use the standard profile. Short requests start with a 4,096-token context.
When more space is needed, Keldin requests up to 8,192 tokens and keeps that
size for the rest of the session to avoid repeated model reloads. The full
answer allowance is reserved at both sizes. Keldin rejects silent prompt
truncation.

With one local worker, Keldin asks Ollama to release an idle model after
four seconds. Active requests can finish. If memory runs low, Keldin pauses
and checks again before sending more work. If generation stops, resume with
the same settings to reuse accepted work. After relaunching, restore the
paused run’s configuration from History first. Keldin keeps the work local.

See the [local review comparison](docs/quality/compact-model-review-2026-12-13.md)
for measured results, known limits and the checks applied to small-model drafts.

The bundled guide offers five local choices, from the compact
`qwen3.5:2b-q4_K_M` through `qwen3.5:4b-q4_K_M`, `qwen2.5:7b`,
`qwen3.5:9b-q4_K_M`, and `gemma4:12b`. These are starting points, not
guaranteed fits or approved models for paper generation. In Settings, **Check
this Mac** checks current memory and disk space. The guide prefers the
smallest fitting model already installed. It keeps your explicit guide choice
and shows an alternative if that choice does not fit. You choose whether to
use or download it. Leave parallel Ollama generation off to keep memory use
low. Parallel generation reserves space for two requests and uses the
standard context window. If none fits, try again when more
memory is free or make an offline layout preview.
No listed model has passed the complete live paper
matrix. Check generated questions and marking guidance before using them.

The guide's models, download estimates, warnings, and sources are maintained
in `Resources/ollama-model-recommendations.json`.

<details>
<summary>Developer reference, command line and architecture</summary>

## PDF runtime

ReportLab draws the papers. pypdf preserves vector artwork, page boxes and
accessibility structure. pdfminer.six and pdfplumber inspect text, drawing
order and tables. PDFium renders bounded images for validation and private
source inspection. The Mac viewer uses native PDFKit.

The build requirements exclude PyMuPDF. The test environment keeps an
independent reference reader for historical comparisons, fixture generation
and archived French research. Keep these environments separate when checking
distribution dependencies. See the [PDF migration review](docs/quality/pdf-runtime-review-2026-12-20.md).

## Development reference corpus

Official A-level PDFs are development references only. They are stored under
`Reference Corpus/`, ignored by Git, and excluded from the app bundle. The profiler
extracts numeric layout data only; it does not copy paper text into shipped resources.

```bash
python3 tools/reference_corpus.py discover-aqa
python3 tools/reference_corpus.py discover-ocr
python3 tools/reference_corpus.py discover-pearson
python3 tools/reference_corpus.py download --workers 6
python3 tools/reference_corpus.py profile --kind question-papers --workers 8
python3 tools/reference_corpus.py summarize
python3 -m tools.build_supported_layout_masters
```

Only public, official URLs are downloaded. Secure, gated, non-PDF, and disallowed
resources are skipped and listed in `Reference Corpus/download-errors*.json`.
The generated runtime registry contains page boxes and numeric coordinates only.
Full development masters remain ignored with the reference corpus.

To compare generated papers with all supported references:

```bash
python3 -m tools.paper_fidelity_audit \
  --generated-root output/pdf/perfection-audit-2026-07-27 \
  --json output/pdf/perfection-audit-2026-07-27/fidelity-report.json \
  --markdown output/pdf/perfection-audit-2026-07-27/fidelity-report.md
```

To test one UK paper through the same backend used by the app, set
`OLLAMA_MODEL` to an installed model that fits your Mac. This records evidence
for that model and paper; it does not establish quality for other configurations.

```bash
python3 -m tools.live_generation_matrix \
  --output tmp/pdfs/live-matrix \
  --model "${OLLAMA_MODEL:?Set OLLAMA_MODEL to an installed model}" \
  --provider ollama \
  --only business_aqa:3 \
  --resume
```

Omit `--only` to select the full UK catalogue from
`generator-registry.json`. The runner excludes routes blocked for the selected
provider. Apple Intelligence is currently blocked for live generation on every
UK route, so a report with no failed jobs and no runs is not a pass.

Use `--dry-run` for an offline layout preview that does not exercise the model.
Every fresh matrix attempt saves its artifacts in a separate attempt folder.
For a fidelity audit of those exact PDFs, pass
`--matrix-report PATH/matrix-report.json` to `tools.paper_fidelity_audit`.
French NSI has a separate assessment route and is not covered by this matrix.

## CLI

The CLI saves the package directly in the requested folder. It does not replace
existing artifacts. Use a new folder to create another version of the same paper.

```bash
python bridge.py generate --subject economics --paper 1 --output ~/Downloads --dry-run
python bridge.py generate --subject economics_aqa --paper 3 --output ~/Downloads --dry-run
python bridge.py generate --subject economics_ocr --paper 3 --output ~/Downloads --dry-run
python bridge.py generate --subject computer_science --paper 2 --output ~/Downloads --dry-run
python bridge.py generate --subject computer_science --paper bank-4.2 --output ~/Downloads --dry-run
python bridge.py generate --subject computer_science_ocr --paper 2 --output ~/Downloads --dry-run
python bridge.py generate --subject business_aqa --paper 3 --output ~/Downloads --dry-run
python bridge.py generate --subject accounting_aqa --paper 2 --output ~/Downloads --dry-run
```

## Structure

- `macOS/`: SwiftUI app, Xcode project, tests, and build scripts.
- `Backend/Core/`: shared AI, assessment, validation, JSONL, and publication core.
- `Resources/economics/edexcel-a/`: Economics generator and local resources.
- `Resources/economics/aqa/`: AQA 7136 Papers 1–3, source insert, and calibration evidence.
- `Resources/economics/ocr/`: OCR H460 Papers 1–3 and aggregate calibration evidence.
- `Resources/computer-science/aqa/`: Computer Science Papers 1–2 plus data
  structures, database, and functional-programming topic banks.
- `Resources/computer-science/ocr/`: OCR H446 Papers 1–2 and aggregate calibration evidence.
- `Resources/business/aqa/`: AQA 7132 Papers 1–3, source insert, and aggregate calibration evidence.
- `Resources/accounting/aqa/`: AQA 7127 Papers 1–2 and aggregate calibration evidence.
- `Resources/configured-generators/`: shared rule-driven generator for registry entries
  without their own package, such as AQA Mathematics and Cambridge International.
- `Resources/mathematics/aqa/`: AQA Mathematics syllabus data for the shared
  configured generator.
- `Resources/france/`: French NSI source register and case-study data.
- `Backend/Core/france/`: French NSI authoring, review, and paper code.
- `Resources/ollama-model-recommendations.json`: hardware-aware local-model guidance.
- `tools/`: maintenance, qualification, and audit CLIs.
- `tests/`: backend integration tests.

## Architecture and quality analysis

- [`docs/project-analysis/PROJECT_ANALYSIS.md`](docs/project-analysis/PROJECT_ANALYSIS.md):
  end-to-end architecture, current evidence, fidelity limits, and macOS HIG audit.
- [`docs/project-analysis/IMPLEMENTATION_AND_FIDELITY_REPORT.md`](docs/project-analysis/IMPLEMENTATION_AND_FIDELITY_REPORT.md):
  implemented release architecture, full-matrix evidence, visual findings, and
  the remaining human-evidence boundary.
- [`docs/project-analysis/UI_AUDIT.md`](docs/project-analysis/UI_AUDIT.md):
  current native macOS UI evidence and hands-on release checks.
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md): current runtime and repository
  boundaries.
- [`docs/ASSESSMENT_QUALITY.md`](docs/ASSESSMENT_QUALITY.md): AI, mark-scheme,
  originality, and response-calibration invariants.
- [`docs/HIG_COMPLIANCE.md`](docs/HIG_COMPLIANCE.md): native macOS interaction,
  geometry, and accessibility decisions.
- [`graphify-out/GRAPH_REPORT.md`](graphify-out/GRAPH_REPORT.md): token-efficient
  code communities and architectural hubs.
- [`graphify-out/graph.html`](graphify-out/graph.html): interactive code graph.

Run `graphify query "<question>"` before broad source inspection, and
`graphify update .` after code changes.

</details>

## Privacy

### On your Mac

You don't need a Keldin account. The app writes PDFs to the folder you choose
and keeps settings, job history and data needed to resume generation on your
Mac. It stores hosted API keys in macOS Keychain.

Enable offline mode in Settings to restrict Keldin's model calls to a local
Ollama server or prepared MLX weights and prevent model downloads. This setting
does not control other applications, including browsers and the Ollama daemon.
Recovery file cleanup is optional. Remembering practice scores is separate and
off by default. It records topic totals, review dates and recent question hashes.
Use **Clear practice history** to delete them. Exported packs and marked sheets
stay in the locations you choose.

Layout previews don't need a model. With locally installed Ollama models, MLX
models or Apple's on-device model, Keldin doesn't send paper prompts to a hosted
AI provider. Downloading local models or following external help links connects
to the services that provide them.

### Network checks and model downloads

When you run Mac Benchmark online, Keldin contacts www.apple.com to
measure latency and download speed. Apple receives your connection’s IP
address and a request identifying Keldin Benchmark. The requests contain
no paper content or API keys. Offline mode skips these internet tests.
The benchmark also checks whether Ollama is available on this Mac.

Preparing a new MLX model can contact Hugging Face and its download
infrastructure. These services receive the requested model identifier and
network information such as your IP address. Downloads can take several
gigabytes. Offline mode blocks new model downloads.

### Hosted AI

You can use your own API key with an optional hosted provider. After you agree
to that provider's disclosure, a generation request can send prompts, relevant
reference excerpts and draft questions or answers to that provider for
generation and review. Keldin sends the selected provider's API key to its
service for authentication. The provider handles usage and billing under your
account.

- OpenAI (`api.openai.com`): Keldin requests `store: false`. OpenAI's
  [API data controls](https://developers.openai.com/api/docs/guides/your-data)
  explain what this setting changes and when abuse-monitoring logs may be
  retained.
- Anthropic (`api.anthropic.com`): Anthropic's
  [commercial API retention policy](https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data)
  explains its standard 30-day deletion window for API inputs and outputs and
  the exceptions.

### Withdraw consent or remove data

Cancel any running generation, then open **Settings > Privacy > Hosted AI
consent** and choose **Withdraw Consent** beside the provider. This stops new
generation with that provider until you give consent again. It doesn't remove
your API key or delete data the provider has already received. Use the
provider's account or privacy controls to manage that copy.

Choose **Save Key** in AI settings to save or replace a key. The Mac app
passes the selected key to its backend through a private pipe. For CLI use,
prefer `--api-key-stdin` to avoid exposing a key in process arguments.

To remove a stored key, choose **Remove Key** beside the provider in Privacy
settings and confirm. Check for any Keychain error. Clearing a key locally does
not revoke it at the provider. To revoke access everywhere, revoke the key
in the provider’s account controls.

Keldin keeps recent jobs up to the limit in Settings. You can remove a job from
History and delete its exported PDFs separately in Finder. For help, use the
[Keldin support page](https://github.com/james8464/Keldin/issues). That page is
public; don't post an API key, a private paper or personal details.
