# Verify AQA adjacency matrices from the printed graph

The signed 4,096-token Ollama run reused five authored questions and stored successful reference checks, but stopped at Q4.1: the independent model disagreed with itself when it returned the answer and marking rows separately. Memory pressure stayed normal and no PDF was published. This was a quality refusal, not a hardware failure.

For the supported AQA topic-bank format, the solver builds the four-row adjacency matrix from the printed, undirected edge list and the requested vertex order. It verifies every keyed row and every printed marking row against that result. Other graph task shapes keep their existing checks. The original Q4.1 passed through the production projection, solve and reconciliation path with a client that rejects any model call. Regression tests also cover changed edges and order, malformed graph data, and contradictory keys and marking text. This is item-level evidence, not a complete live bank pass.

The signed follow-up cleared Q4.1 and stopped two checks later at Q4.3. The model's row and column disagreed with the key for a newly added isolated vertex. Memory pressure stayed normal and the run did not publish a PDF.

The same source check now handles the supported isolated-vertex prompt. It adds the new vertex without introducing any edges, derives the row and column including the diagonal, and reconciles both against the printed marking and every keyed alternative. It rejects an existing vertex or mismatched slots. Both retained live questions pass the production solve and reconciliation path without a model call. This still does not qualify the whole bank.
