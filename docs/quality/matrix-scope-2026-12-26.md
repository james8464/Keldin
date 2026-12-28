# Live matrix scope

A real run against the bundled on-device Apple provider returned a nonzero exit status, yet labelled zero out of zero jobs complete in both JSON records. All 21 requested routes were excluded by the registry. The separate release verifier already rejected runs with exclusions.

The matrix now marks an empty or partially excluded run incomplete. The Markdown denominator counts all requested jobs, including exclusions, while the structured summary still reports just the papers actually attempted. A success exit requires a complete run, no exclusions and a pass for every selected job. A fully executed run can still be complete with failed papers and a failure exit code.

Regression cases cover the all-excluded report, both JSON files, a stale report claiming completion, and a run where one paper succeeded and the only other requested paper was excluded. The tests retain the checks that excluded jobs never reach the backend and that a preview can still run.
