# Bound solver citations to supplied sources

A signed local trial of the AQA data-structures bank retained five reviewed questions after its 4,096-token run stopped at macOS memory-warning pressure. A second run reused those five questions at the same seed, model revision and context. Its seventh difficulty-review item, `question-3-3`, rejected invented `context:code` and `context:diagram` citations. The run produced no PDFs. The item did not supply any separately citable evidence records.

The solver now builds its response schema from the same public evidence records it puts in the request. A solver with no sources must return an empty citations array. A solver with sources may use only their identifiers, without including the source text or any answer material in the schema. The response check still rejects IDs outside the sources, apart from the legacy behavior of dropping the current item's own ID. Open responses, multiple choice and fixed response slots use the same citation bounds. Low-level requests that do not assert source ownership keep their previous contract.

The original assertion failed against the unconstrained schema. The new tests cover all three solver shapes, source-free and sourced items, an invalid provider response, and MLX grammar compilation with and without sources. A focused live replay of the same failing item used the corrected source, the same 4,096-token Ollama preset and its saved input. The loopback request completed and the solver returned no citations. This confirms the cited failure was removed for that item, not that the rest of the answer or the whole paper passed.

See [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs) for the request transport.
