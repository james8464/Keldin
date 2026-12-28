# Restoring papers after an output folder moves

In the development-signed sandbox build, renaming the selected output folder preserved folder access. History still used old document paths and marked three completed papers as missing. The original PDFs and programming files were present.

## Recovery policy

A successful security-scoped folder bookmark restoration can identify a new path. Choosing another folder in Settings never initiates this repair. Only a matching Keldin export directory may supply candidate files. The job must have a private package manifest and assessment record in its own generation directory. The verifier checks the job identity, generation settings, complete role set, filenames, sizes and hashes. It reads the manifest through the existing bounded file reader with a 16 MiB limit. It rejects broken or symbolic links in the publication and private run folders.

The store writes all verified paths for a paper together. It preserves document identities and updates hidden recent paths after saving the record. It does not move, delete or edit documents. Files without matching evidence, including user-edited copies, are left at their original history locations. The recovery policy applies to packages supported by the existing generation quality verifier.

## Checks

The history tests cover a valid move, persisted evidence, hidden entries, same-size substitutions, a linked publication directory, unrelated output folders and failed record writes. A local development-signed Store copy using an isolated app identifier reopened an Economics paper and two Computer Science papers after the directory moved. The 11 PDFs and four support files kept their hashes across a second launch and a move back.

The command-line test host logged a sandbox extension denial when launched by executable path. The same signed host launched by macOS Launch Services reopened all 93 files across 21 routes without that warning. No extra permission was added. These checks do not establish distribution signing, an actual Store upgrade or compatibility with the minimum supported OS.
