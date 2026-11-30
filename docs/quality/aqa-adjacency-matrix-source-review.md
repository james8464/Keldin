# Verify AQA adjacency matrices from the printed graph

The signed 4,096-token Ollama run reused five authored questions and stored successful reference checks, but stopped at Q4.1: the independent model disagreed with itself when it returned the answer and marking rows separately. Memory pressure stayed normal and no PDF was published. This was a quality refusal, not a hardware failure.

For the supported AQA topic-bank format, the solver builds the four-row adjacency matrix from the printed, undirected edge list and the requested vertex order. It verifies every keyed row and every printed marking row against that result. Other graph task shapes keep their existing checks. The original Q4.1 passed through the production projection, solve and reconciliation path with a client that rejects any model call. Regression tests also cover changed edges and order, malformed graph data, and contradictory keys and marking text. This is item-level evidence, not a complete live bank pass.

The signed follow-up cleared Q4.1 and stopped two checks later at Q4.3. The model's row and column disagreed with the key for a newly added isolated vertex. Memory pressure stayed normal and the run did not publish a PDF.

The same source check now handles the supported isolated-vertex prompt. It adds the new vertex without introducing any edges, derives the row and column including the diagonal, and reconciles both against the printed marking and every keyed alternative. It rejects an existing vertex or mismatched slots. Both retained live questions pass the production solve and reconciliation path without a model call. This still does not qualify the whole bank.

## Paper 1's six-vertex matrix

A 4K Ollama continuation for seed 270248 reached reference-demand item 12
of 39. At Q3.3 the model disagreed with the marking key at three cells.
Memory pressure stayed normal and no PDF was published. The qualification
runner also reported a source-identity change because audit metadata was
updated while it ran. That attempt is diagnostic evidence, not acceptance.

The Paper 1 path now reads the literal `AL` assignment from the printed
listing without executing any code. It requires six distinct vertices, a
simple undirected graph, and a response slot for each of the 36 cells. It
derives each cell in the same 1-to-6 order used by the answer grid. A missing,
wrong or additional marking value fails reconciliation. The graph source,
printed content, marking and separate difficulty check are unchanged.

The retained live Q3.3 passed the production projection and reconciliation
without a model call. Tests compare all 36 rendered cells with source-derived
values and reject a stale key after a graph change, invalid adjacency data,
missing slots and a second top-level assignment. This proves the matrix task,
not the rest of Paper 1.

The follow-up continuation passed the matrix calculation but refused the
difficulty request: 3,534 input tokens plus 640 reserved output tokens exceeded
the verified 4,096-token context. The matrix review packet now sends all 36
ordered answers once. It omits only the identical JSON answer and the slot
list reconstructed from those keys, and rejects contradictory evidence instead
of compressing it. The canonical solution and review requirements are unchanged.
The retained Q3.3 then passed the production 4K difficulty check in a scoped
live probe. That probe did not generate or qualify a paper.

## Ordered recursive trace

The next full continuation cleared Q3.3 and Q3.4. It stopped at Q3.5 when
the model's trace and marking points disagreed. The failure remained closed
with normal memory pressure and no published PDFs.

The trace checker now matches the printed function against the supported
traversal syntax and simulates it on the same parsed adjacency lists as the
matrix checker. It does not execute the listing. The call order preserves
the printed neighbour order, and a successful target call returns before
adding the target to `visited`. Every keyed alternative must agree with the
computed calls, visited additions and result. The answer table uses that
same source result, instead of repeating a fixed table in the renderer.

Tests exercise changed neighbour order, stale alternatives and a changed
algorithm. All 17 mark-scheme pages for the unchanged seed 270248 preview
match the preceding rendering pixel for pixel. This does not qualify the
complete live paper.

## 30 November marking review

The OpenCode Go Paper 1 test stopped at fixed question 3. It found that
symmetry alone could earn matrix credit, a valid alternative cycle was not
explicitly accepted, and the trace did not clearly ask for the first call or
its return value. No PDF was published.

The matrix awards one mark for at least 32 correct cells and one more for
all 36, regardless of where a mistake occurs. The printed grid uses the
source-derived key, with no second instruction about symmetry. The trace
asks for and shows the initial call and its return, and still derives its
values from the printed listing. Previously saved question wording remains
readable by the trace solver. The cycle question accepts any valid simple
cycle. These changes do not alter the graph or total marks.

Independent review covered the change to the existing matrix and trace PDF
tests. The matrix test still checks 49 grid rectangles and all 36 values;
it allows 0.001 points for PDF coordinate rounding. The trace test reads the
return value on the initial row. This is a marking and print check, not a
completed live Paper 1 test.
