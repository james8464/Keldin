# Hosted review findings, 22 December 2026

The external OpenCode Go trial used synthetic practice papers and the existing family generators. The built-in provider list is unchanged. Partial reviews cannot qualify a paper for release.

The first Economics review saw calculation inputs without the chart or the case explaining the labour market context. After the correction, the reviewer accepted the first item in Paper 1. The Accounting example now distinguishes the minimum qualifying increase from a prediction of customer behaviour.

## Changes checked

- `Resources/business/aqa/generator/aqabizgen/generator.py` — Bound the fiscal-policy analysis to external strategic influences in the syllabus.
- `Backend/Core/subjects/computer_science_contracts.py` — Matched the verified adjacency matrix axes, paired language comparisons and queue choice to the printed tasks.
- `Resources/computer-science/aqa/generator/cspapergen/generator.py` — Specified matrix axes in the stem and clarified the four creditable comparisons, including valid similarities. Specified fresh copies, both reported means and one linked mark per sampling dimension.
- `Resources/computer-science/aqa/generator/cspapergen/question_bank.py` — Each language comparison addresses both languages. The INSERT scheme accepts schema order and equivalent explicit column mappings.
- `Resources/computer-science/aqa/generator/cspapergen/topic_bank.py` — Separated queue trade-offs and required a supported choice. The database answer identifies the five marks by objective and allows equivalent INSERT syntax.
- `Resources/economics/edexcel-a/generator/pastpapergen/assessment_contracts.py` — The labour inactivity task now asks for the effect on productive potential. The elasticity task awards the demand link without requiring an equilibrium prediction.
- `Resources/economics/edexcel-a/generator/tests/test_assessment_contracts.py` — Checked the two one-mark knowledge components and the scope of demand and inactivity explanations.
- `tests/test_cs_matrix_scheme.py` — Checked that the task specifies vertex order on both axes in addition to the indexed printed grid.
- `Resources/business/aqa/generator/tests/test_aqa_business.py` — Confirmed Business Paper 1 supplies only the four printed multiple-choice tables, with the original currency units and column order. Checked the six plotted labels and the fiscal policy topic.
- `Resources/economics/aqa/generator/aqaecongen/generator.py` — Economics evaluations allocate knowledge, application, analysis and judgement to separate credit rows. The topic-specific comparison and judgement remain together. Analysis tasks now separate the application example from the two linked reasoning steps. The GDP illustration compares living standards over a decade.
- `tests/test_accounting_budget_assumptions.py` — Restoring the former trade-discount phrase in memory reproduced the original digest. The Paper 2 digest is unchanged.
- `Backend/Core/assessment_prompts.py` — The editor receives the printed chart and one copy of Extract A for AQA Economics index calculations on Papers 1 and 2. The existing endpoint validator checks the chart against the operands. Business review uses the table builder shared with PDF rendering and the same unscaled Figure 1 geometry used for package checks.
- `Backend/Core/ai_assessment.py` — Version 32 invalidates previous item reviews that could omit the printed source.
- `Resources/economics/aqa/generator/tests/test_source_authority.py` — Both alternative cases on each paper are tested for correct chart and extract selection. Changed endpoints and duplicate extracts fail. All three papers check the distinction between analysis and application.
- `Resources/accounting/aqa/generator/aqaaccountgen/generator.py` — The discount example makes additional sales conditional on a qualifying order.
- `Resources/accounting/aqa/generator/tests/test_aqa_accounting.py` — The test checks that the printed credit point states both the condition and the difference from the usual order.
