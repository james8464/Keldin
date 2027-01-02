# Provider retry lifetime and validation

The structured and HTTP retry loops held the previous exception in a local variable for a fallback that no valid attempt count could reach. That kept its traceback and objects in failed request frames alive during the next attempt. The regression test tracks a response object in a failed frame with a weak reference and checks its lifetime before the next request. It covers one, two and three attempts, terminal exception text and the timeout cause. Both retrying cases failed for each transport before the fix.

Structured calls now separate one provider dispatch from repair logic. Only attempts with remaining budget can request a repair. The final call propagates its own error directly. HTTP requests retain bounded counts, response closing on errors, cooldown limits, redaction and interruption handling. The French transport still records required rejected output evidence. Its bounded loops and the two French authoring phases now leave the loop on success before returning their results. The final failure in each phase still raises inside the original exception handler.

Network incident validation keeps references to the six tables whose types and contents were checked against the contract. It compares those same tables against printed text. No second type check is needed.

The OCR premature-return demonstration now has independent tests for no input, no valid rows and a valid zero followed by another record. The delayed-record discussion shares its case matching rule with the printed-task validator. An unsupported topic has no worked example. The existing topic list, workload checks and marking expectations remain unchanged.
