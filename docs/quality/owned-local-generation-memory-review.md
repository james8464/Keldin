# Stop local generation when memory pressure rises

UK Ollama jobs check headroom before each model call. A call can still be in flight when macOS raises memory pressure. On this Mac, two controlled local trials reached warning pressure before a complete paper; stopping the trial avoided starting another inference in those conditions.

Keldin subscribes to macOS warning and critical events during live UK generation through loopback Ollama. It stops only the running helper registered to that run, not the Ollama daemon or another app. The existing exact-object cancellation, escalation and shutdown paths are unchanged. The app waits for the helper's exit before allowing a replacement run. Provisional files remain outside Recents until the helper exits successfully, so an interrupted job cannot evict earlier papers. The attempt is recorded as failed, not completed or manually cancelled.

Preview, remote Ollama, hosted providers, Apple MLX, Apple Intelligence, French NSI and model downloads do not start this monitor. The guard does not reserve memory or guarantee that Ollama immediately releases model weights.

The event handler runs on the main queue. The captured run ID, job ID, phase and running process must match before cancelling. A completion or error stops the subscription. The coordinator rechecks ownership because an event may already have been queued when the source was cancelled. Prior independent review of the unchanged process registry is recorded in [Owned helper cancellation](owned-helper-cancellation-review.md).

The original regression failed because the live run did not subscribe. Independent review identified three further cases: the process had already exited but completion was queued; provisional files evicted older Recents; and an expanded IPv6 loopback address was missed. Regression tests reproduced all three. The tests inject pressure on the main actor; they do not induce out-of-memory conditions or qualify a model.
