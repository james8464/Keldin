# Store helper startup and answer forms

## Signing

The ad hoc Store build passed static checks but the hardened Python helper failed to load libpython in a sandboxed test host. Neither image had a Team ID. A separate local Apple Development signature from the configured team on the host and all nested images allowed both helpers to start with their existing entitlements and hardened runtime.

Preflight now verifies signatures and hardened runtime on the app executable, both helpers, Python extensions and dynamic libraries. It rejects inconsistent teams. Ad hoc CI builds issue a warning. For any build used to assess Store readiness, run the strict check from the project root with the signed product path in KELDIN_APP.

```sh
codesign --verify --deep --strict "$KELDIN_APP"
.venv/bin/python tools/release_compliance.py . --bundle "$KELDIN_APP" --require-team-signing
```

The second command rejects ad hoc builds. A shared Team ID does not establish a distribution identity, correct provisioning or App Store acceptance. Check actual startup under the sandbox. Keep library validation enabled.

## AQA Computer Science Paper 1

A sandboxed offline preview exposed a duplicate font dictionary entry during generation. Strict parsing of the raw electronic answer form failed. Publication kept the Courier mapping and discarded Helvetica, leaving the candidate and written response fields without their requested font.

The renderer now builds a single form resource dictionary from ReportLab's registered indirect references. The encoding and both field fonts are retained. The change does not alter field placement, prompts, answer limits or numbering. Tests parse both the raw render and the published document in strict mode, resolve every field's default appearance and confirm the expected fonts for candidate and programming responses.
