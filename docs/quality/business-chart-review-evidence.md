# Business chart evidence in paper review

The reviewed source changes are limited to the shared source selection and
the proof that a fixed Business sales-index calculation needs its chart. The
earlier whole-file baselines remain in
[model download and packaging review](model-download-and-packaging-input-review-2026-11-02.md)
and [core policy boundary review](core-policy-boundaries-review-2026-10-29.md).
This follow-up reviews the changed paths against those baselines; it is not a
fresh review of every file.

For the preserved Paper 2 calculation at seed 270134, the two operands were
part of the authoring metadata, not a substitute for the candidate's chart.
The review now receives the printed chart when the task declares a figure and
the option has paired chart labels and values. The opening chart shares the
renderer descriptor: its printed title, years, labelled business sales index
and unlabelled market index bars. Question-owned sources retain priority. A
missing, incomplete or unrelated chart does not create new evidence.

The version 2 operation receipt requires the preserved calculation wording
and marking scheme, a chart named by the question, unique years, and exact
agreement between the chart and the two operands. It covers only
`contextualise`. It does not add to the model-observed operations, change a
reviewer verdict, or approve calculation correctness, timing, mark coverage
or any other gate. The receipt binds the chart, task text and original marking
content. Checkpoint replay and package publication reconstruct the same source.
Existing version 1 receipts continue to require all of their original
model-observed operations; they do not gain chart credit on replay.

Focused tests cover the actual seed, wrong years or values, unlocked prompts,
standalone questions, source ownership, changed marking guidance, historical
and current receipt replay, package export, and reviewer refusal. A local
Qwen2.5-VL trial accepted two items after resuming saved work, then stopped
on the normal-memory requirement. The saved first item replayed against the
original chart and refused a changed chart. No complete live paper or PDF
was published, and this review does not qualify the route for launch.
