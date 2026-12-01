# Blueprint-first generation implementation plan

> **For agentic workers:** Use superpowers:executing-plans or superpowers:subagent-driven-development. Keep one owner per live check.

**Goal:** Stop faulty fixed questions before model authoring and retain valid work while applying independent verification at item and paper level.

**Architecture:** Extend shared generation and enable the complete fixed-item review phase on the Accounting Paper 2 pilot first. The same scheduler and verification contract remain available for other routes after their acceptance runs.

**Tech stack:** Python 3.12, Pydantic, pytest, existing Keldin providers and development harness.

**Spec:** `docs/superpowers/specs/2026-12-01-blueprint-first-generation-design.md`

## Shared preflight and scheduling

- [x] In `tests/test_accounting_private_credit.py`, pin fail-before-provider on a late fixed item with inconsistent credit and fixed-review ordering with both serial and parallel-capable clients.
- [x] In `Backend/Core/ai_assessment.py`, validate fixed questions as a paper-wide pass before provider work; process optional fixed-first review through existing admission and deferred checkpoint logic. Wire the Accounting pilot through `family_contracts.py` and `family_adapter.py`; keep previews unchanged.
- [ ] Run focused tests and check the full backend suite before release.

## Accounting fixed calculation

- [x] Reproduce Q14.1's shortcut, then require candidates to combine two invoices, compute standard cost for the actual quantity, and compare the totals. Recompute the answer from printed data.
- [x] Verify deterministic calculations across seeds; include input tampering and ensure the revised calculation still serves later linked parts without disclosure.
- [ ] Run the fixed-first pilot through the same OpenCode Go model and inspect the actual outcome. Count only complete papers and record which checkpoint evidence was reused.

## Wider acceptance

- [ ] Benchmark unchanged and candidate workflows on fixed seeds, recording accepted items, failure stages, model calls, retry scope and elapsed time.
- [ ] Roll out fixed-first ordering and compact cross-item review to each applicable route only after verifying its context and progress contracts. Run the existing native, PDF and protected CI checks. Recommend model revisions only after repeatable, route-specific live evidence.
