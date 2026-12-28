"""Best-fit marking for live OCR discussions about unreliable records."""

# Examples apply regardless of which of the three record faults the author selects.
_METHODS = {
    "problem decomposition": (
        "Separate intake, validation and publication. Pass a record identifier and status between modules so rejected updates can be reviewed independently.",
        "Compare separate modules with a single routine. Replay faulty input and compare isolated recovery, incorrect updates and processing time.",
    ),
    "algorithm design and trace tables": (
        "Specify a validation decision before each update. Trace the identifier, previous state, decision and new state to show when an update takes effect.",
        "Compare checking on arrival with batch reconciliation. Trace both on the same faulty input and count incorrect states and delayed corrections.",
    ),
    "sequence, selection and iteration": (
        "Iterate over incoming records, check each before changing stored data and branch to a review queue when validation fails.",
        "Compare immediate checks with a separate reconciliation pass. Measure incorrect updates, time until correction and delay for valid records.",
    ),
    "processor performance and parallel processing": (
        "Separate workers can validate independent records concurrently. Updates to the same record need coordination because workers can finish out of order.",
        "Compare parallel workers with one ordered queue. Measure throughput and stale or repeated updates at peak load, including coordination costs.",
    ),
    "compression, encryption and hashing": (
        "Lossless compression preserves readings. Encrypt to protect confidentiality and compare a digest with a trusted value to detect changes. A matching digest cannot prove freshness.",
        "Compare secured transfers with and without compression. Test disclosure, tampering and replay as well as delivery time. Keep authentication in both designs.",
    ),
}

_CASE_RISKS = {
    "the community transport service": "passengers relying on departure information",
    "the wildlife monitoring network": "rangers acting on sighting counts",
    "the independent cinema booking system": "staff allocating seats",
    "the regional recycling centre": "staff using collection totals",
    "the school robotics club": "operators relying on sensor readings",
    "the small medical appointment service": "staff booking appointments",
    "the renewable-energy controller": "operators monitoring power readings",
    "the multiplayer strategy game": "players relying on resource balances",
}


def record_discussion_levels(
    marks: int, point: str, evidence: str, focus: str
) -> list[str]:
    method, comparison = _METHODS[point]
    risk = _CASE_RISKS[evidence]
    if marks not in (9, 12):
        raise ValueError(
            "Record discussions require three equal bands of 3 or 4 marks."
        )
    width = marks // 3
    return [
        f"Indicative content (AO1) for {point}. {method}",
        f"Application (AO2). Link the specified fault to {risk}. A missing record can leave a gap, a duplicate can apply an update twice and a delay can leave users acting on stale data. Credit other plausible case effects.",
        f"Evaluation (AO3). {comparison} Specify what pre-deployment evidence would support a choice. Award one best-fit mark using the AO weights, without adding separate scores.",
        f"Level 3 ({2 * width + 1}–{marks}): Require an accurate explanation of {point}, a causal link from the specified fault to user risk, a weighed alternative and a judgement on {focus} justified by relevant pre-deployment test evidence. All are required. Reserve full marks for sustained reasoning throughout.",
        f"Level 2 ({width + 1}–{2 * width}): Explain how the method affects record handling or users. A missing Level 3 requirement caps the response here. Use the upper end for linked case reasoning with a partial comparison or incomplete justification.",
        f"Level 1 (1–{width}): Isolated technical facts or assertions about records. Use the upper end for several relevant facts without a developed link to their effects.",
        "Level 0 (0): no creditworthy material.",
    ]


def contact_discussion_levels() -> list[str]:
    return [
        "Indicative content (AO1). Named accounts restrict access by role. Review retention when staff leave and protect stored contact details.",
        "Application (AO2). Replace the shared contractor login. Keep current duty contacts available during network outages while removing obsolete entries.",
        "Evaluation (AO3). A central directory eases updates but may fail during an outage. Justify an alternative such as a protected offline copy using the effect on emergency access and misuse. Award one best-fit mark using the AO weights.",
        "Level 3 (7–9): Require accurate access and retention measures applied to this controller, balancing outage access against misuse and supporting a recommendation. Reserve full marks for sustained reasoning throughout.",
        "Level 2 (4–6): Develop at least one link between a measure and its effects. A missing Level 3 requirement caps the response here. Use the upper end for linked reasoning with incomplete balance.",
        "Level 1 (1–3): Isolated statements on record protection or access. Use the upper end for several relevant facts with little explanation.",
        "Level 0 (0): no creditworthy material.",
    ]
