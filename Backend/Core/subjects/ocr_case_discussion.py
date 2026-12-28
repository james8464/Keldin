"""Printed case dependencies for OCR computing discussions."""

import re

DISCUSSION_CASE_ID = "stimulus-1"
OCR_DELAYED_RECORD_DISCUSSION_SCOPE = "ocr-computing-delayed-record-discussion-v1"
DISCUSSION_WORKLOAD_SCOPE = "ocr-computing-case-discussion-v1"
TRACE_DISCUSSION_WORKLOAD_SCOPE = "ocr-computing-trace-discussion-v1"
RECORD_ISSUES = ("missing", "duplicated", "delayed")
DISCUSSION_WORK = (
    "Apply the named computing method to the selected record problem in the printed case.",
    "Relate the technical effects to risks and user needs.",
    "Compare a realistic alternative against those effects.",
    "Use evidence needed before deployment to justify a conditional decision.",
)
OCR_CONTACT_RECORDS_SCOPE = "ocr-computing-contact-records-v1"
OCR_CONTACT_RECORDS_STEM = (
    "Discuss how the controller team should protect and retain staff contact records, "
    "balancing emergency access with data protection and misuse risks. Justify your approach."
)
OCR_CONTACT_RECORDS_CASE = (
    "A renewable-energy controller stores named staff contact records so operators can "
    "escalate faults when the local network is unavailable. Some staff have left, but their "
    "records remain on the device. Contractors use a shared maintenance login and can currently "
    "open the contact list."
)
OCR_CONTACT_RECORDS_WORK = (
    "Restrict the contact list to named duty accounts and protect the offline copy against direct access. This keeps emergency escalation available while removing routine contractor access.",
    "Review the contacts when staff leave and delete records no longer needed for escalation. This reduces unnecessary retention and stops operators relying on obsolete contacts during incidents.",
    "Compare a restricted offline copy with a central directory. The directory is easier to update but can be unreachable during faults; the offline copy requires controlled updates and a retention schedule.",
    "Prefer a restricted offline copy if fault simulations confirm that a duty operator can reach an up-to-date contact with the network down and access tests show contractors cannot read it.",
)


def worked_discussion_case(prompt: str, case: str) -> tuple[str, list[str]] | None:
    if prompt == OCR_CONTACT_RECORDS_STEM and case == OCR_CONTACT_RECORDS_CASE:
        return OCR_CONTACT_RECORDS_SCOPE, list(OCR_CONTACT_RECORDS_WORK)
    if delayed := delayed_record_discussion_example(prompt, case):
        return OCR_DELAYED_RECORD_DISCUSSION_SCOPE, delayed
    return None


_DISCUSSION_FOCUS = "Weigh technical effects, user risks and alternatives. Justify using pre-deployment evidence."
_DISCUSSION_DRAFT = re.compile(
    r"Discuss the consequences of using (.+?) in (the .+?), focusing on ([^.]+)\. "
    r"Consider technical operation, users, risks, alternatives and the evidence needed before deployment\."
)
_DISCUSSION_INSTRUCTION = re.compile(
    r"Discuss (.+?) for (the .+?) with (missing|duplicated|delayed) records, assessing ([^.]+)\. "
    + re.escape(_DISCUSSION_FOCUS)
)


def discussion_subject(prompt: str) -> tuple[str, str, str] | None:
    if draft := _DISCUSSION_DRAFT.fullmatch(prompt):
        return draft[1], draft[2], draft[3]
    return None


def discussion_fault_focus(prompt: str) -> str:
    if match := _DISCUSSION_INSTRUCTION.fullmatch(prompt):
        return f"Focus on {match[3]} records. Other faults in the case are background. "
    return ""


def discussion_instruction(topic: str, case: str, focus: str, issue: str) -> str:
    return (
        f"Discuss {topic} for {case} with {issue} records, assessing {focus}. "
        + _DISCUSSION_FOCUS
    )


def _matches_discussion_case(case: str, subject: str) -> bool:
    return (
        "when data is missing, duplicated or delayed." in case
        and re.search(
            r"\bdeveloping (?:an? )?" + re.escape(subject.removeprefix("the ")) + r"\.",
            case,
        )
        is not None
    )


def printed_discussion_case(prompt: str, stimulus: list[str]) -> str | None:
    if (
        prompt == OCR_CONTACT_RECORDS_STEM
        and stimulus
        and stimulus[0] == OCR_CONTACT_RECORDS_CASE
    ):
        return stimulus[0]
    if not stimulus:
        return None
    match = _DISCUSSION_DRAFT.fullmatch(prompt) or _DISCUSSION_INSTRUCTION.fullmatch(
        prompt
    )
    if (
        match is not None
        and match[1]
        in {
            "problem decomposition",
            "algorithm design and trace tables",
            "sequence, selection and iteration",
            "processor performance and parallel processing",
            "compression, encryption and hashing",
        }
        and _matches_discussion_case(stimulus[0], match[2])
    ):
        return stimulus[0]
    return None


def qualitative_discussion_case(case: str, prompt: str) -> str:
    # The discussion assesses qualitative handling of faulty records. The
    # printed count has no time unit and does not define a throughput rate.
    qualitative = re.sub(
        r" During its busiest interval, the system processes \d+ records\.",
        "",
        case,
        count=1,
    )
    if match := _DISCUSSION_INSTRUCTION.fullmatch(prompt):
        qualitative = qualitative.replace(
            "when data is missing, duplicated or delayed.",
            f"when data is {match[3]}.",
            1,
        )
    return qualitative.partition(" The team is also considering ")[0]


def delayed_record_discussion_example(prompt: str, case: str) -> list[str] | None:
    instruction = _DISCUSSION_INSTRUCTION.fullmatch(prompt)
    if (
        instruction is None
        or instruction[3] != "delayed"
        or not _matches_discussion_case(case, instruction[2])
    ):
        return None

    if instruction[1] == "problem decomposition":
        approach = (
            "Separate record intake from applying updates. Have intake pass each record and a proposed sequence value to an update component, "
            "which holds any record older than the state already published."
        )
    elif instruction[1] == "algorithm design and trace tables":
        # A newer event arrives before an older one. Trace the monotonic update.
        versions = (2, 1)
        published = 0
        decisions = []
        for version in versions:
            if version > published:
                decisions.append("publish")
                published = version
            else:
                decisions.append("hold")
        approach = (
            "An algorithm can compare the incoming record's sequence with the latest published sequence. "
            "Trace the input sequence, latest published sequence and decision for each arrival. "
            f"If a newer record arrives before an older one, the decisions are {decisions[0]}, then {decisions[1]}."
        )
    elif instruction[1] == "sequence, selection and iteration":
        approach = (
            "Iterate over the incoming records. For each one, read its identifier before looking up the current version. "
            "Select the update branch only if the incoming version is newer. A late copy must leave the published value unchanged."
        )
    elif instruction[1] == "processor performance and parallel processing":
        return [
            "Process independent readings on separate cores to improve throughput during the busiest interval. Apply each result only if its sequence is newer than the last published reading.",
            "A slow worker can finish an older record after a newer one. Checking the sequence prevents a stale reading from replacing the current value, but coordination adds latency for a user waiting for an update.",
            "A single worker with a sequence-ordered buffer is easier to coordinate but can delay unrelated readings while waiting for an earlier record.",
            "Replay the same burst and late arrival on both designs. Measure time to publish current readings and check that a late result never replaces a newer one. Prefer parallel workers only if they improve responsiveness and preserve that ordering property.",
        ]
    elif instruction[1] == "compression, encryption and hashing":
        return [
            "Lossless compression can shorten the transfer of delayed records while preserving each reading. Compress before encrypting, since encrypted data is hard to compress.",
            "Encryption protects the readings from disclosure, while checking a trusted digest detects changes to the record. These checks also take processing time and a valid digest alone cannot prove that a record is current.",
            "Send small urgent readings without compression when encoding time would exceed the transmission saving. Keep confidentiality and integrity checks for both approaches.",
            "Compare end-to-end delay, delivery of complete records and the response to a changed record with and without compression. Choose compression only where it reduces delay without losing information or weakening the checks.",
        ]
    else:
        return None

    return [
        approach,
        "Holding older records stops stale data from replacing newer information, but a delayed correction could be withheld, leaving users with an error until it is reviewed.",
        "An alternative is to buffer records and apply them in sequence before publishing them. This can preserve older updates that still matter, but users see later updates less promptly.",
        "Give both designs the same input with a newer record arriving before an older one. Compare whether users ever see stale data, whether a late correction is retained, and how long they wait for updates.",
    ]
