# Store distribution verification

The Store preflight inspects the PyInstaller module table, unpacked files and ZIP import paths. The archive check reads member names without extracting code. A malformed or symlinked archive fails the check. The PDF notices must identify the package, version and expected licence file. A package name mentioned in another project's notice does not suffice.

[Pillow advisory GHSA-rr9w-vmjp-9cg9](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) identifies ImageMath arithmetic in CVE-2026-137940. The installed build dependency is affected. The packaged app excludes both the Python and native ImageMath modules. Preserve the exclusion and recheck the advisory when the dependency changes. Package-level audit results and the contents of a specific app are separate evidence.

The tracked-file scan now includes generated graph reports, HTML, JSON Lines, CSV and common key files. It recognizes OpenCode token prefixes, uses bounded overlapping reads and reports only the file name. Tests construct synthetic values and exercise a token crossing a block boundary. This scan checks known patterns and cannot prove that all secrets are absent.

The English and French topic practice help now distinguish a preview from a live bank. The live build decision requires a passing audit, including references for each question. A supported bank does not establish full-paper difficulty.
