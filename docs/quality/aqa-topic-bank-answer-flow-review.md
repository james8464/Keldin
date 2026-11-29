# Keep a written topic-bank prompt with its answer space

The Data Structures topic-bank preview put question 4.3 at the end of page 6 and all seven answer lines on page 7 without a question reference. Question 3.3 had the same pattern earlier in the paper. There was space to put each complete prompt on its respective answer page.

The written topic-bank layout now checks that at least one answer line fits below a prompt. If none fits, it moves the prompt ahead of the answer rules. Normal answer continuations, stimulus responses, multiple-choice questions and full-paper layouts keep their existing rules.

The PDF regressions reproduced zero lines on each prompt page, then found all seven after the change. At seed 270208, the Data Structures subject stayed at 12 A4 pages. The four changed pages were inspected after rendering; both affected prompts are now with their answer space. The other two topic-bank subjects stayed at 11 pages each, with identical full-page rasters before and after. No new live paper or additional provider is qualified by this check.

## Follow-up from the signed local run

The signed four-thousand-token Ollama run resumed seed 270218 and passed all twelve reference checks and the assembled paper review. Its 13-page question paper still stranded the seventh line of Q1.2 on an unlabelled page, and printed a separate page containing only the end marker. The three optional answer sheets also used the number 1 in their footers.

The written-bank renderer now counts the first line at its actual baseline, keeps the mark total in the side rail, and labels any genuine continuation with the question number. If the end marker cannot fit after the questions, it appears above the first existing extra answer sheet. Each extra sheet renders its own folio and footer.

Re-rendering that same saved assessment reduced the subject from 13 to 11 pages without removing any of its 108 question answer lines or three optional sheets. The eight mark-scheme pages matched the signed output pixel for pixel. At seed 42, the 10-page Paper 1 and 40-page Paper 2 question papers also matched the preceding renderer pixel for pixel. This was a print replay of accepted content, not a new live run or qualification of full papers or other providers.
