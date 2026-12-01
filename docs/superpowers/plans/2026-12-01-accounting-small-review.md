# Accounting Small Review Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Bound the final Accounting Paper 2 model tasks without omitting evidence.

**Architecture:** Select existing staged review at the Accounting adapter boundary. Retain the same generation, repair, evidence validation and checkpoint machinery.

**Tech Stack:** Python, Pydantic, pytest.

**Spec:** [Smaller model tasks for Accounting Paper 2](../specs/2026-12-01-accounting-small-review-design.md)

## Global Constraints

- Preview and Paper 1 unchanged; no provider dependencies, model qualification claims, or weakening of checks.
- Cap the encoded evidence, not the mark scheme or number of questions.

## Review Focus

- A complete seeded Paper 2 must produce small packets for all five findings and expose the existing item's full evidence across them.
- An oversized plan must be refused rather than silently trimmed. Existing planner tests cover refusal and valid citations; run them unchanged.
- Repeating an unchanged completed review must use its validated checkpoint windows rather than calling the provider again.

## Pilot

- [x] Add a scripted provider test in the Accounting generator tests using the real Paper 2 blueprint, live adapter policy, and shared final reviewer. Check packet bounds, complete finding coverage, and zero provider calls on resume. Check the preview and Paper 1 adapter policy separately.
- [x] Run the new test before wiring the live Paper 2 rule into the staged reviewer.
- [x] Select `BoundedStagedReview(payload_bytes=8_000, numbered_references=True)` for that rule in `aqaaccountgen/cli.py`; retain the existing default in the shared reviewer.
- [x] Run Accounting, whole-paper review, harness and checkpoint regression tests.
- [x] Refresh the graph and both inventories before protected CI. Keep the installed app unchanged.

## Measured trade-off

On the complete 24-item blueprints for seeds 123 and 270100, the largest provider prompt fell from 12,566–12,568 to 8,456–8,683 UTF-8 bytes, including instructions. The largest reply schema fell from 31,337 to 525 bytes. Fresh review took 64–65 calls instead of 31 in this scripted measurement; both baseline plans already used the larger staged fallback. An unchanged completed review reused its checked packets without provider calls. These are request measurements, not live speed, cost, accuracy, or qualification results.

Review follow-up: prompt-only clients receive the complete verdict fields and the rule against reporting intentional dependencies. Checkpointed compact review retries a malformed fresh reply once, using the same evidence. Bad citations and transport failures do not trigger this shape retry.
