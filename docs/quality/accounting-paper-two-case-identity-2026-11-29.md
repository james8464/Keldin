# Accounting Paper 2 case identity, 29 November 2026

The installed PR286 build produced a layout preview at seed 270101 in which
Q16 described Bracken Retail as a sole trader while Q17 asked about shares in
Bracken Retail. The cases are independent. Paper 2 passed the section's
business name to both typed cases; the PDF renderer reflected that input.
Q17 now selects a distinct company name using the existing case ID without
drawing a new random number. Paper 1 and the numerical cases are unchanged.

Independent review found that the Paper 2 whole-paper reviewer saw unprinted
Section C planning extracts instead of the two printed cases. New blueprints
omit those extracts while consuming the original random draws. The versioned
Paper 2 review projects the typed bookkeeping and shareholder cases used by
the renderer. Old receipts can still be read but cannot authorize publication.
Tests distinguish historical reading from publication and reject unrelated
planning text in the current review even if it appears in a stored blueprint.

Sections A and B also carried a second extract the printer never uses. At
seed 270101, this affected 15 exported item contexts. New blueprints retain
only the printed first extract from each section. The current review applies
the same source boundary when reading legacy blueprints; historical receipt
validation still uses the context that was originally reviewed. Draws are
unchanged. The original whole-blueprint digest still matches after restoring
the exact historical names and unprinted extracts in the comparison copy.
The final preview at that seed contained no unprinted extracts in any item
context, and all 48 pages raster-matched the earlier Section C preview.

The regression failed on all three Paper 2 seeds before the change; all
three corresponding Paper 1 cases passed. The historical 102-seed digest
still matches when the comparison restores only the old Q17 entity name.
The preview before and after contained 36 question pages and 12 scheme pages.
Only question pages 26–27 and scheme page 12 changed by raster comparison.
On those pages the only normalized text change was the company name, and
visual inspection found no new clipping or overlap. This was an offline
layout preview, not live Paper 2 qualification or a review of every paper.
