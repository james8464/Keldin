# Use source references in AQA topic-bank paper review

A signed local Data Structures run passed all twelve part checks and then stopped during paper review. The reviewer cited a quote that did not appear in the item it flagged. The validator refused the finding and the run published neither PDF.

AQA topic banks now use the existing staged evidence review. The reviewer selects references from the supplied packet instead of transcribing quotes. The program resolves the references and still checks their ownership, source field and finding type. It retains both within-item and cross-item review and requires a repaired paper to pass review again. Other routes keep their current transport choice.

Valid UK staged responses can use the existing request-bound checkpoint path. The regression verifies that an unknown reference does not trigger repair or leave an approved checkpoint; a valid replay does not repeat the request. A capture-only run of the corrected twelve-part bank produced three staged requests. This exercised projection and routing, not inference or paper qualification.

## Paper 1 editorial review and hashing

The signed Paper 1 run at seed 270248 stopped when the local 8K preset raised
memory pressure. A fresh 4K run stayed within memory but refused its first
editorial review: 3,742 input tokens plus 640 reserved exceeded 4,096. Neither
run published a paper.

For Ollama, a scenario-only or fixed AQA CS review now sends the blueprint
once and supplies the candidate stem separately. The renderer and marker use
the same data as before: a comparison rejects any hidden change outside the
stem before a request can be sent. The review keeps the complete blueprint,
specification and existing acceptance criteria. Other review formats and the
output allowance are unchanged. A terminal context or capability error stops
the question instead of triggering another rewrite.

A one-question live probe using the saved Paper 1 Q1 stem passed the strict
4K transport check after the review payload shrank from 14,686 to 8,233 UTF-8
bytes. That probe used the earlier Q1 text. It did not generate a full paper
or qualify the revised question.

Question 1 now states how the table rehashes on collision, including
wraparound. Its four-mark insertion answer uses the stated rule and stops when
no slot is free. The next part refers to lookup in the same table. This reflects
the [AQA data structures specification](https://www.aqa.org.uk/subjects/computer-science/a-level/computer-science-7517/specification/subject-content/fundamentals-of-data-structures)
without requiring knowledge of a separate, unexplained collision method.
The seed 270248 preview retains 100 marks overall and 11 for Q1. The changed
question and mark-scheme pages were rendered and inspected.

The file-level ledger carries forward the existing reviewed baselines with
the current compact-review and hashing deltas. This is a scoped code review,
not a fresh whole-file audit or complete live-paper qualification.
