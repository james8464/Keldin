# Keep provisional papers out of Documents

A simulated helper supplied a readable French question PDF without the
rest of its required bundle, reported completion, then exited with 0.
Publication was correctly rejected, but Documents still held the
provisional PDF. The failure reproduced with both loopback and remote
Ollama. The remote case exposed the PDF even before helper exit.

Paper file events now stay with their owning run. The app checks the
artifacts, copies allowed outputs to the selected folder, and records
completion before it updates the document library. A failed or cancelled
run does not replace visible documents. Earlier history remains usable
while a new paper runs. Non-paper operations keep their existing paths.

This order does not make the output folder and history a single
transaction. If the history write fails after a valid export, the app
reports that error and leaves the exported files in place. It does not
list the job as a completed paper in Documents.

The regression failed on the previous code for both endpoints. The final
native suite ran 522 tests with zero failures and six skipped opt-in
cases. The successful-write checks still cover artifact identity,
private JSON, exports and saved history.
