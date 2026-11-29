# Use source references in AQA topic-bank paper review

A signed local Data Structures run passed all twelve part checks and then stopped during paper review. The reviewer cited a quote that did not appear in the item it flagged. The validator refused the finding and the run published neither PDF.

AQA topic banks now use the existing staged evidence review. The reviewer selects references from the supplied packet instead of transcribing quotes. The program resolves the references and still checks their ownership, source field and finding type. It retains both within-item and cross-item review and requires a repaired paper to pass review again. Other routes keep their current transport choice.

Valid UK staged responses can use the existing request-bound checkpoint path. The regression verifies that an unknown reference does not trigger repair or leave an approved checkpoint; a valid replay does not repeat the request. A capture-only run of the corrected twelve-part bank produced three staged requests. This exercised projection and routing, not inference or paper qualification.
