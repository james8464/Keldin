# Release evidence and backend regression review

The local matrix writer uses one starting seed plus each registry offset. The verifier now reconstructs that starting seed and checks it across routes along with the command, executable hash, worker count and endpoint hash. Only the common settings must match. The attempt directory and whether a result was resumed can differ.

A clean report must agree with the retained results, contain integer totals, and show successful generation and reference demand without errors, timeouts, missing files or missing roles. Resuming a saved result cannot turn an explicit negative verdict into a pass. Local hashes detect inconsistency and do not establish independent provenance.

The matrix regression cases cover changed seeds, mixed binaries or endpoints, malformed counters, contradictory success indicators and an otherwise intact retained result with an altered seed type. The original tests still cover replay, failed generation and stale publication evidence.

Additional backend tests exercise these review boundaries.

- French paper recovery and publication must retain printed credit, assessment identity and status.
- Model review checks printed inputs, chart interpretation, exact tariffs and ordered reasoning.
- Assessment review distinguishes blind answers from credited solutions and checks economic effects against the selected model.

No calibration prompts or relaxed review criteria enter the generator. A passing test suite does not qualify a live model.
