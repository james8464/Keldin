"""Checks derived from the exact program printed for OCR algorithm questions."""

import re

OCR_BOUNDARY_PROMPT = (
    "Explain how a reading equal to the threshold affects total in the supplied code, "
    "and how replacing the comparison on line 03 with >= changes this."
)
# Saved papers use the same printed comparison and credit under the original wording.
OCR_BOUNDARY_PROMPT_V1 = (
    "Explain why a reading equal to the threshold does not change total in the supplied code, "
    "and how replacing > with >= would change this boundary behaviour."
)
OCR_BOUNDARY_SCOPE = "ocr-cs-sum-threshold-boundary-v1"
OCR_BOUNDARY_CODE_ID = "stimulus-2"
OCR_FIRST_ABOVE_PROMPT = (
    "Develop a function firstAbove(values, limit) that returns the zero-based index of the "
    "first reading above limit, or -1 when none qualifies. Stop searching once a qualifying "
    "reading is found."
)
OCR_FIRST_ABOVE_SCOPE = "ocr-cs-first-above-function-v1"
OCR_MATCH_SUMMARY_PROMPT = (
    "Develop pseudocode to search an unsorted array of record identifiers for a target. "
    "Return both the number of matches and the last matching index. "
    "Return an index of -1 if there is no match."
)
OCR_MATCH_SUMMARY_SCOPE = "ocr-cs-match-summary-v1"
OCR_CYCLE_PROMPT = (
    "Explain why a recursive route search can fail on a graph containing a cycle "
    "if it records each visited vertex only after exploring its neighbours. "
    "Explain why recording it before recursion prevents that failure."
)
OCR_CYCLE_SCOPE = "ocr-cs-recursive-cycle-v1"
OCR_CYCLE_STEPS = (
    "A cycle leads back to a vertex already on the current recursive path.",
    "That vertex is not yet recorded as visited.",
    "The search can recurse around the cycle repeatedly instead of terminating.",
    "Recording before recursive calls lets the visited test reject the repeated vertex.",
)

_SUM_CODE = re.compile(
    r"01 total = -?\d+\n"
    r"02 for index = 0 to [2-6]\n"
    r"03     if values\[index\] > -?\d+ then\n"
    r"04         total = total \+ values\[index\]\n"
    r"05     endif\n06 next index\n07 print\(total\)"
)


def boundary_credit(code: str) -> list[str]:
    if _SUM_CODE.fullmatch(code) is None:
        raise ValueError(
            "The OCR boundary task requires the printed strict-threshold code"
        )
    return [
        "Equality fails the strict greater-than condition, so the addition is skipped.",
        "With greater-than-or-equal, equality passes and the boundary reading is added.",
    ]


def first_above_solution() -> tuple[str, list[str]]:
    answer = (
        "def firstAbove(values, limit):\n"
        "    for index, value in enumerate(values):\n"
        "        if value > limit:\n"
        "            return index\n"
        "    return -1"
    )
    return answer, [
        "Accept the values array and limit as parameters.",
        "Examine array elements in index order.",
        "Return the current index immediately when its value exceeds limit.",
        "Return -1 only after the search finishes without a match.",
    ]


def match_summary_solution() -> tuple[str, list[str]]:
    return (
        "def matchSummary(records, target):\n"
        "    count = 0\n"
        "    last = -1\n"
        "    for index, value in enumerate(records):\n"
        "        if value == target:\n"
        "            count += 1\n"
        "            last = index\n"
        "    return count, last",
        [
            "Accept the array and target.",
            "Initialise the count to zero (1 mark) and independently set the last index to -1 (1 mark).",
            "Visit every valid index, including those after a match.",
            "Compare each identifier with the target.",
            "Increment the count once per match and never for a non-match.",
            "Retain the most recent matching index, leaving it unchanged on a non-match.",
            "Return the count and last index after completing the search.",
        ],
    )
