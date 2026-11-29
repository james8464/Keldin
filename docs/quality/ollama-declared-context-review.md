# Respect the local Ollama context preset

Two cold Business Paper 2 trials stopped before producing a paper. Both loaded
at 16,384 tokens and about 5.1 GB, even though the second model tag declared
`num_ctx 8192`. Keldin's generation request was overriding that preset.

The UK loopback route now uses a single unambiguous model declaration for both
memory admission and the request, capped at the existing 16,384-token default.
Missing or unusable preset text keeps the default. Remote endpoints and the
French V32 and V36 adapters retain their existing windows. Neither the server
configuration nor any model was modified.

With a reduced window, Keldin sends the complete prompt and the original
output allowance with truncation and shifting disabled. It refuses an output
allowance that cannot leave room for input, rejects ambiguous wire envelopes,
and requires valid token counts before accepting a response. It does not
substitute a different model, reduce the allowance, or relax paper checks.

Local observation: the same model digest loaded at 8,192 tokens and about
3.9 GB under normal memory pressure during bounded diagnostic requests. The
smoke answers hit their output limit and were refused. This verifies resource
behaviour, not question quality or model qualification.

A source-based Business Paper 2 trial at the same preset also stayed at 8,192
tokens, about 3.9 GB and normal memory pressure. It stopped after 69 seconds
on the first batch, after one repair attempt: the response used all 768 output
tokens with 3,429 input tokens. That request fit the context but the model did
not deliver complete structured output. No paper was published.

Targeted independent review traced the local-versus-cloud metadata check,
checked-context token evidence and the historical V32 adapter. Regressions first
failed against the prior patch and now pass for duplicate route metadata and
duplicate token counts. The earlier full-file French provider review remains
in [the diagnostics audit](diagnostics-provider-capability-audit-2026-11-02.md);
this pass traces only the new adapter argument and retained behavior.
