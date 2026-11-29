# Require a complete UK paper before export

A native test simulated three incomplete helper runs: Accounting without a
mark scheme, Economics without its source booklet, and Computer Science
without its supporting materials. Each returned zero and reported completion.
The app accepted and exported all three because it only checked for a
question-paper filename.

The app now captures the catalogue's required roles when a UK job starts.
Before export or history completion it requires one final completion signal,
the exact document roles and private manifest, and readable, nonempty files
in the job folder. Missing or duplicate signals and stray files do not
replace the visible library. Earlier saved documents remain available.
French and non-paper operations retain their existing contracts.

All 21 signed offline helper traces from the lifecycle candidate matched the
catalogue's roles and ended with a single completion signal. The native
regression failed before the fix. The final native run executed 525 tests,
with six opt-in skips and no failures. Tests cover valid paper, topic practice
and support-file sets, selection changes, malformed streams, and invalid
catalogue declarations. These are not live-provider qualification results.

Read-only review of `macOS/Keldin/Services/UKArtifactPublisher.swift` to
end of file used source SHA-256
`0a55dbd17959aa432c43dafaaa051bc1e25866f4fc901500bcfe814987ba0bdd`.
The scoped review found no critical or important defect. The native check is
structural and does not independently validate the private manifest's recorded
hashes or parse assessment content. Backend package validation still owns
that work. Native export still checks that copied bytes match the source.
