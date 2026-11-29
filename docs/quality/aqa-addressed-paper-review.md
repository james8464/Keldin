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

## Paper 1 definition and timing tasks

The subsequent 4K source trial and checkpoint continuation reviewed all 12
questions but stopped on memory pressure before the reference checks finished.
It published no paper. Its private preview showed Q2 giving away part of the
definition before asking for it. Q4 used different names for the algorithms in
its scenario and programming instructions.

Q2 now keeps its source definition task without an explanatory stem. Q4 keeps
the X/Y scenario and states which supplied function runs each algorithm. The
task and marking agree on equal mean times, and the scheme requires only the
monotonic timer described in the question. Other authoring routes are unchanged.
The current validators reject those two saved items and retain the other ten
under their existing evidence. This is checkpoint revalidation, not a live
paper pass or a check that the named helpers are executable.

The first follow-up live review mistook Q2's empty scenario for missing text.
The compact review now identifies exact, unchanged candidates separately from
stem replacements. It sends all original fields once, retains strict independent
review, and accepts an empty scenario only when the prompt gives the complete
task. In the next 4K checkpoint continuation, both corrected items passed
editorial review and the run advanced to reference-demand checks. Passing item
review does not establish full-paper qualification.

## Paper 1 state-transition diagram

Inspection of the saved seed 270248 paper confirmed a visible cue in Q6.4:
the table labelled the double-ringed state as accepting, then the question
asked what the double circle means. Some other saved review flags mistook
matching private credit for a visible answer; this defect was confirmed
separately on the printed candidate page.

Q6.4 now asks what a self-loop does, for the same one AO1 mark. The scheme
credits consuming the labelled input without changing state. The two loop
arcs now meet the state boundaries and have arrowheads. The acceptance
label, input labels, graph and marking totals are unchanged. Reading state
diagrams remains within [AQA specification section 4.4.2.1](https://www.aqa.org.uk/subjects/computer-science/a-level/computer-science-7517/specification/subject-content/theory-of-computation).
Source preview and PDF geometry checks cover the changed pages; they do not
qualify a live paper.

## Review the printed marking rows

One retained Q6.8 review flag cited a zero value embedded in the private
point record. The PDF instead shows a three-mark part with three credit lines.
The zero was a placeholder for a line without an explicit allocation, not a
zero-mark instruction for an examiner.

The new Paper 1 review policy sends the same credit lines as the scheme,
including explicit per-line marks, acceptance and rejection notes, and the
assessment objective. The part's total marks remain separate. It does not
remove or suppress model findings. For the same 39-item seed 270248 candidate,
the evidence planner used 16 requests instead of 29 (112,087 instead of
198,906 payload bytes). This is a planning measurement, not a live pass.

New publications require a receipt bound to the printed-credit policy.
Earlier receipts remain readable against their original projection and
cannot certify a new publication. Paper 2 and topic-bank policies are unchanged.

## Stop when a fixed item cannot be repaired

The reduced-packet trial passed all 39 part checks. The saved final-review
windows still flagged Q5.1 and Q6.6. For Q5.1 the reviewer described the
two correct recursive arguments as a direct match while classifying them as
a mismatch. The paper did not pass and no files were published.

When a validated within-item finding targets a fixed Paper 1 question,
Keldin now stops before requesting the remaining windows. It saves the cited
finding privately and leaves the paper unpublished, rather than trying to
rewrite a source-owned question. Repairable items and cross-item findings
continue through their existing review path. Replay of the retained result
reached the same refusal after two saved windows with no new model request.
This improves failure handling; it does not qualify the model or the paper.
