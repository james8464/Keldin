# OCR Economics signed percentage review

The Paper 3 spending question asks about a price rise and a fall in quantity demanded. In a local run the compact reviewer converted 6% and −2% to 0.06 and −0.02. The model reported decimal proportions where the contract calls for signed numbers in percent. The old comparison also discarded the verbs and variable names, so it could approve a changed question if the model supplied the original signs.

## Changes

The review request now specifies the unit and uses different values to illustrate a rise and a fall. The checker independently binds the two numbers to the price rise and the fall in demand in the printed stem. It rejects missing or extra values, reversed variables, unexpected directions, negative magnitudes and nonfinite responses. Numeric equality remains exact. No response is rounded or multiplied by 100 to make it pass.

The independent spending solver still checks elasticity, the total spending calculation and the answer options. The other contract checks and workload review remain in place. The generator registry and the CLI use the same new prompt version. Older checkpoint files stay separate.

## Evidence

The initial tests reproduced the missing unit guidance and incorrect approvals for four altered stems. The new cases cover proportions, changed signs, swapped values and altered text. The model trial used eight sets of operands, including an actual 0.6% rise and 0.2% fall. The trial checked transcription alone. A correct transcription does not establish that a full question meets the spending contract.

Separate relationship classification experiments failed controls. The production relationship review remains unchanged.
