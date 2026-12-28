# OCR Economics Paper 3 choice validation

Keldin constructs seven multiple-choice tasks from a limited set of approved economic scenarios. The first six could restore a distractor if a saved question kept the assigned option position and changed both the option text and the marking credit together. An independent solver could catch that later. The seventh task, trade adjustment, already checked the answer during restoration but still allowed inconsistent initial assembly.

The authoring and restore paths now independently derive the answer from the public question and its four options after option ordering. Question numbers 1, 7, 13 and 17 use the same paper and slot identity as the author. Questions 21, 22 and 23 use the original task's economic scenario markers. Other question types retain their existing review paths. Independent model review and saved difficulty evidence are still required where configured.

The regression tests exercise all seven tasks with mismatched credit on restore and an incorrect source answer during assembly. They also cover removal of the marginal-cost question and the separate review path for question 28.

A local sweep enumerated 24 permitted scenario inputs for 100 paper seeds. All 2,400 valid assemblies passed the independent solution, credit, checkpoint structure and workload checks. Five changes per assembly tested a moved answer, duplicate option, disclosed answer, missing question and distractor credited by both the answer key and marking scheme. All 12,000 altered copies were rejected at checkpoint validation. This exercise uses controlled authoring inputs and does not evaluate model judgement.
