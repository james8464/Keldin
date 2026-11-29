# Verify AQA adjacency matrices from the printed graph

The signed 4,096-token Ollama run reused five authored questions and stored successful reference checks, but stopped at Q4.1: the independent model disagreed with itself when it returned the answer and marking rows separately. Memory pressure stayed normal and no PDF was published. This was a quality refusal, not a hardware failure.

For the supported AQA topic-bank format, the solver builds the four-row adjacency matrix from the printed, undirected edge list and the requested vertex order. It verifies every keyed row and every printed marking row against that result. Other graph task shapes keep their existing checks. The original Q4.1 passed through the production projection, solve and reconciliation path with a client that rejects any model call. Regression tests also cover changed edges and order, malformed graph data, and contradictory keys and marking text. This is item-level evidence, not a complete live bank pass.
