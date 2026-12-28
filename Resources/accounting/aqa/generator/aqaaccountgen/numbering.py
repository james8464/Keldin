"""Printed numbers for AQA Accounting, in each section's question order."""

from __future__ import annotations

_COMMON_A = tuple(f"{n:02d}" for n in range(1, 12))
_SECTION_NUMBERS = {
    ("paper_1", "A"): (*_COMMON_A, "12", "13.1", "13.2"),
    ("paper_2", "A"): (*_COMMON_A, "12.1", "12.2", "13"),
    ("paper_1", "B"): ("14.1", "14.2", "15.1", "15.2", "15.3"),
    ("paper_2", "B"): ("14.1", "14.2", "14.3", "14.4", "15.1", "15.2", "15.3", "15.4"),
    ("paper_1", "C"): ("16", "17"),
    ("paper_2", "C"): ("16", "17"),
}


def question_number(paper_id: str, section_id: str, index: int) -> str:
    """Return the printed number at a zero-based position in a paper section."""
    numbers = _SECTION_NUMBERS.get((paper_id, section_id))
    if numbers is None:
        raise ValueError("Unknown accounting paper or section")
    if type(index) is not int or not 0 <= index < len(numbers):
        raise ValueError("Question index outside the accounting section")
    return numbers[index]
