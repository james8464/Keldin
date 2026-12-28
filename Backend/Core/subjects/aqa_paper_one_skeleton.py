"""Independent checks for the separately supplied AQA Paper 1 program."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from typing import Any

AQA_PAPER_ONE_ADD_SCOPE = "aqa-paper1-skeleton-add-v1"
AQA_PAPER_ONE_REPORT_SCOPE = "aqa-paper1-skeleton-report-v1"
_ADD_TEST = "aqa-paper1-skeleton-duplicate-test-v1"
_REPORT_TEST = "aqa-paper1-skeleton-tie-test-v1"
_TOTALS = "aqa-paper1-skeleton-totals-v1"
_ADD_STEM = "Open the supplied Skeleton Program in your development environment."
_REPORT_STEM = (
    "Extend the supplied program without changing the existing command behavior."
)

_TASKS = {
    AQA_PAPER_ONE_ADD_SCOPE: (
        "adapt_program",
        _ADD_STEM,
        "Complete add_record so that all inputs are validated, duplicate identifiers are rejected, "
        "and a new object is appended only when every value is valid. Ignore category case and "
        "surrounding spaces, but store the matching name from CATEGORIES. Always preserve existing records and their order.",
        "program",
        "high",
        11,
        "write and integrate ADD validation with the supplied records list",
        (
            "Identifier is converted safely;",
            "Existing identifiers are checked;",
            "Duplicate identifiers are rejected;",
            "Category input is normalised;",
            "Category is checked against the allowed values;",
            "Numeric value is converted safely;",
            "Lower bound is checked;",
            "Upper bound is checked;",
            "A record object stores the converted identifier and value and the matching CATEGORIES name;",
            "The object is appended only after all validation succeeds;",
            "The supplied list is updated in place without changing existing records and their order;",
        ),
    ),
    _ADD_TEST: (
        "adapt_program",
        _ADD_STEM,
        "Design one test case for a duplicate identifier. Give a valid starting record, all three entered values and the expected effect on the list.",
        "design",
        "low",
        1,
        "give test inputs for a duplicate key and predict the resulting list",
        (
            "Give a valid starting record including its identifier, category and value. Repeat its identifier with otherwise valid input values. Expect that no record is appended and the list is unchanged;",
        ),
    ),
    AQA_PAPER_ONE_REPORT_SCOPE: (
        "extend_program",
        _REPORT_STEM,
        "Complete print_report. Use one pass through records to calculate the adjusted totals and find the best record in each category. "
        "Display each category and its adjusted total in descending adjusted-total order, breaking ties alphabetically. For each non-empty category, "
        "also show record.identifier for the first record in input order with the greatest adjusted value. Include categories with no records and leave the list and its records unchanged. You may define helper functions.",
        "program",
        "high",
        11,
        "write and integrate one-pass aggregation, ranking and report output",
        (
            "1 mark: traverses every current record exactly once when accumulating report data;",
            "1 mark: calls adjusted_value, or implements the same threshold rule, instead of adding each raw value;",
            "1 mark: maintains a separate accumulated total for every category, including categories with no records;",
            "1 mark: tracks the greatest adjusted value per non-empty category, keeping the first record in a tie;",
            "1 mark: represents an empty category without attempting to access a missing best record;",
            "1 mark: orders categories using the adjusted total as a descending primary key;",
            "1 mark: uses the category name as an ascending secondary key when adjusted totals are equal;",
            "1 mark: displays every category name once;",
            "1 mark: displays the corresponding adjusted total for every category;",
            "1 mark: displays record.identifier for the tracked best record in each non-empty category;",
            "1 mark: leaves the records list and its Record objects unchanged after producing the report;",
        ),
    ),
    _REPORT_TEST: (
        "extend_program",
        _REPORT_STEM,
        "State an input data set of records testing the alphabetical tie break. Give the expected output order of all category names, including empty categories. No other output is required.",
        "retrieve",
        "low",
        1,
        "supply equal adjusted totals and the alphabetical result",
        (
            "1 mark: gives valid input records producing equal adjusted totals for at least two categories and lists all categories in descending total order with ties alphabetical;",
        ),
    ),
    _TOTALS: (
        "extend_program",
        _REPORT_STEM,
        "Explain why a dictionary is suitable for storing the category totals.",
        "analyse",
        "low",
        2,
        "relate category lookup and updates to a dictionary",
        (
            "A category key gives direct access to its accumulated total;",
            "Lookup and update are efficient on average;",
        ),
    ),
}
AQA_PAPER_ONE_SKELETON_WORKLOADS = {
    scope: (operation, band, marks, mode)
    for scope, (_, _, _, operation, band, marks, mode, _) in _TASKS.items()
}
AQA_PAPER_ONE_SKELETON_CREDIT = {scope: set(task[-1]) for scope, task in _TASKS.items()}

_ADJUSTED_VALUE = ast.dump(
    ast.parse(
        "def adjusted_value(record):\n"
        "    if record.value >= THRESHOLD:\n"
        "        return record.value * MULTIPLIER\n"
        "    return record.value\n"
    ).body[0]
)


@dataclass(frozen=True)
class PaperOneSkeleton:
    record_name: str
    categories: tuple[str, ...]
    threshold: int
    multiplier: int


_PRACTICE_DATA_TITLE = (
    "Supplied file cs-paper-1-practice-data.txt (identifier, category, value)"
)


def paper_one_supporting_lines(add_stem: str, data_file: str) -> list[str]:
    """Bind the review to the same synthetic CSV records that accompany the program."""
    return [add_stem, _PRACTICE_DATA_TITLE, *data_file.removesuffix("\n").split("\n")]


def _validate_practice_data(lines: Any, categories: list[str]) -> None:
    if (
        not isinstance(lines, list)
        or len(lines) != 10
        or lines[1] != _PRACTICE_DATA_TITLE
    ):
        raise ValueError("missing or incomplete Skeleton Program practice data")
    identifiers: set[str] = set()
    for line in lines[2:]:
        row = (
            re.fullmatch(r"([1-9]\d{2}),([A-Za-z]+),(0|[1-9]\d?|100)", line, re.ASCII)
            if isinstance(line, str) and len(line) <= 64
            else None
        )
        if not row or row[1] in identifiers or row[2] not in categories:
            raise ValueError("invalid or duplicate Skeleton Program practice record")
        identifiers.add(row[1])


def read_paper_one_skeleton(source: Any) -> PaperOneSkeleton:
    code = source.get("code") if isinstance(source, dict) else None
    if (
        not isinstance(code, str)
        or len(code) > 4096
        or source.get("kind") != "external-skeleton"
        or any(
            source.get(field)
            for field in ("diagram", "headers", "rows", "sql_contract")
        )
    ):
        raise ValueError("unsupported public Skeleton Program")
    try:
        nodes = ast.parse(code).body
        (record,) = (node for node in nodes if isinstance(node, ast.ClassDef))
        (categories,) = _literal_constants(nodes, "CATEGORIES")
        (adjusted,) = (
            node
            for node in nodes
            if isinstance(node, ast.FunctionDef) and node.name == "adjusted_value"
        )
        stubs = [
            node
            for node in nodes
            if isinstance(node, ast.FunctionDef)
            and node.name in {"add_record", "print_report"}
        ]
        (threshold,) = _literal_constants(nodes, "THRESHOLD")
        (multiplier,) = _literal_constants(nodes, "MULTIPLIER")
    except (SyntaxError, ValueError, TypeError) as error:
        raise ValueError("malformed public Skeleton Program") from error
    fields = [
        (node.target.id, node.annotation.id)
        for node in record.body
        if isinstance(node, ast.AnnAssign)
        and isinstance(node.target, ast.Name)
        and isinstance(node.annotation, ast.Name)
    ]
    if (
        len(fields) != len(record.body)
        or fields != [("identifier", "int"), ("category", "str"), ("value", "int")]
        or not isinstance(categories, list)
        or len(categories) != 3
        or any(
            not isinstance(value, str) or not value.isascii() or not value.isalpha()
            for value in categories
        )
        or len(set(categories)) != 3
        or type(threshold) is not int
        or threshold <= 0
        or type(multiplier) is not int
        or multiplier <= 1
        or ast.dump(adjusted) != _ADJUSTED_VALUE
        or len(stubs) != 2
        or {node.name for node in stubs} != {"add_record", "print_report"}
        or any(
            ast.dump(node)
            != ast.dump(ast.parse(f"def {node.name}(records):\n    pass").body[0])
            for node in stubs
        )
    ):
        raise ValueError("Skeleton Program does not match the printed task contract")
    lines = source.get("lines")
    _validate_practice_data(lines, categories)
    if lines[0] != (
        "The ADD command must accept an unused integer identifier, one of "
        f"{', '.join(categories)}, and a value from 0 to 100."
    ):
        raise ValueError("Skeleton Program does not match the printed task contract")
    return PaperOneSkeleton(record.name, tuple(categories), threshold, multiplier)


def _literal_constants(nodes: list[ast.stmt], name: str) -> list[Any]:
    return [
        ast.literal_eval(node.value)
        for node in nodes
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == name
            for target in node.targets
        )
    ]


def solve_paper_one_skeleton(item: dict[str, Any]) -> dict[str, Any] | None:
    if item.get("kind") not in ("adapt_program", "extend_program") or item.get(
        "response_slots"
    ):
        return None
    scope = next(
        (
            scope
            for scope, (kind, stem, task, _, _, marks, _, _) in _TASKS.items()
            if (
                item.get("kind"),
                item.get("context"),
                item.get("prompt"),
                item.get("marks"),
            )
            == (kind, stem, task, marks)
        ),
        None,
    )
    source = item.get("stimulus") or {}
    if (
        scope is None
        or not isinstance(source, dict)
        or source.get("kind") != "external-skeleton"
    ):
        return None
    skeleton = read_paper_one_skeleton(source)
    first, second, _ = sorted(skeleton.categories)
    (remaining,) = set(skeleton.categories) - {first, second}
    steps = {
        AQA_PAPER_ONE_ADD_SCOPE: [
            "Read the identifier and value and reject either input if it cannot be converted to an integer.",
            "Search existing records for the converted identifier and stop without mutation if it is already present.",
            "Strip and case-fold the entered category and find the matching original name in CATEGORIES.",
            "Reject unknown categories and values outside the inclusive range 0 to 100.",
            f"Create one {skeleton.record_name} with the converted identifier and value and the canonical category name.",
            "Append only after every check succeeds, preserving all existing entries and their order in the same list.",
        ],
        _ADD_TEST: [
            f"Start with {skeleton.record_name}(42, {first!r}, 20). Enter identifier '42', category {second!r}, value '30'; reject the duplicate and keep that single original record unchanged.",
        ],
        AQA_PAPER_ONE_REPORT_SCOPE: [
            "Initialise totals to zero and best records to absent for every name in CATEGORIES.",
            "In one pass over records, compute adjusted_value(record) and add it to that record's category total.",
            "In the same pass, keep the current record when its category has no leader or its adjusted value exceeds that of the stored leader. On equality keep the earlier record.",
            "Sort category names using the tuple (-total, category) so equal totals appear in alphabetical order.",
            "Display every category and total, adding the chosen identifier only when a leader exists.",
            "Store aggregates separately and leave records and their fields unchanged.",
        ],
        _REPORT_TEST: [
            f"Supply two records in this input order: {skeleton.record_name}(1, {second!r}, 20) and {skeleton.record_name}(2, {first!r}, 20). Equal raw values get equal adjustments, so expect {first}, then {second}, then the empty category {remaining}.",
        ],
        _TOTALS: [
            "Use each category as a dictionary key to access its own accumulated total directly.",
            "Dictionary lookup and updates take expected constant time under typical hashing conditions.",
        ],
    }[scope]
    return {
        "answer": " ".join(steps),
        "mark_points": steps,
        "steps": steps,
        "verified_scope": scope,
    }
