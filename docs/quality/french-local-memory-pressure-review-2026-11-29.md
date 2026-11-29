# French local generation and memory pressure

One live French NSI draft was attempted with the installed Direct build
from PR #288. The pinned Qwen 3 4B Instruct 2507 model passed the Mac's
preflight memory check. While it was drafting the first exercise, Ollama
held about 5.1 GB at a 16,384-token context and macOS reported sustained
warning pressure. The owned test helper was stopped. It exited with
status 130 and published no PDF. The Ollama service and other clients
were left running. There was no hosted call, model quality verdict, or
successful full-paper generation.

The preflight checks did not cover this in-flight increase. The existing
native warning/critical monitor was enabled for UK loopback Ollama
papers but not for French model-authored drafts. The relevant boundary
is the captured local endpoint and running process for that specific
paper, not the selected country or the UK layout-preview switch.

UK and French paper runs now share the same process attachment and
memory-watch path. A French draft watches only loopback Ollama. A
warning cancels the owned helper, waits for exit, and keeps provisional
files out of Documents. Remote Ollama and non-paper operations do not
subscribe. No model, prompt, memory threshold or paper gate changed.

The new native test failed before the repair because the French job
never subscribed; its remote control passed. After the change, 162
coordinator and isolation tests passed, including both new tests. They
inject a pressure event without intentionally stressing the Mac.
The full native suite then ran 521 tests with no failures and six opt-in
interaction cases skipped. The separate Store availability hold remains
in place.
