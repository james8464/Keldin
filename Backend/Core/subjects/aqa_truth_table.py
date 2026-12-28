"""Recompute the printed AQA truth table and its linked input-combination task."""

import re
from typing import Any

from Backend.Core.subjects.computer_science import truth_table

AQA_TRUTH_OUTPUTS_SCOPE = "aqa-printed-truth-outputs-v1"
AQA_TRUTH_COMBINATION_SCOPE = "aqa-printed-truth-combination-v1"
AQA_TRUTH_TESTING_SCOPE = "aqa-truth-table-testing-v1"
AQA_TRUTH_SCOPES = (
    AQA_TRUTH_OUTPUTS_SCOPE,
    AQA_TRUTH_COMBINATION_SCOPE,
    AQA_TRUTH_TESTING_SCOPE,
)

_OUTPUT_TASK = r"Complete Figure 1 for the Boolean expression ([^\r\n.]{1,60})\."
_COMBINATION_TASK = (
    "State one input combination from Figure 1 for which X has the value 1."
)
_TESTING_TASK = (
    "Explain one reason why a truth table is useful when testing a logic circuit."
)
_TESTING_CREDIT = (
    "Award 1 mark for one valid reason, such as comparing expected and actual outputs "
    "systematically or finding an incorrect circuit output;"
)


def bind_truth_table_dependency(
    question: dict[str, Any], part: dict[str, Any], stimulus: Any
) -> Any:
    if (
        question.get("style_id") != "truth_table_completion"
        or part.get("prompt") != _COMBINATION_TASK
    ):
        return stimulus
    parts = question.get("parts")
    if not isinstance(parts, list) or not all(isinstance(part, dict) for part in parts):
        raise ValueError("the combination task needs the printed question parts")
    linked = [
        candidate["prompt"]
        for candidate in parts
        if re.fullmatch(_OUTPUT_TASK, str(candidate.get("prompt")))
    ]
    if not isinstance(stimulus, dict) or len(linked) != 1:
        raise ValueError("the combination task needs the printed figure and expression")
    return {**stimulus, "linked_prompt": linked[0]}


def solve_printed_truth_table(item: dict[str, Any]) -> dict[str, Any] | None:
    if (
        item.get("kind") != "truth_table_completion"
        or item.get("subject") != "AQA Computer Science"
    ):
        return None
    prompt = str(item.get("prompt"))
    if prompt == _TESTING_TASK and not item.get("response_slots"):
        step = "Compare the circuit's observed output with the expected output for each tested input to identify any mismatch."
        return {
            "answer": step,
            "steps": [step],
            "mark_points": [step],
            "verified_scope": AQA_TRUTH_TESTING_SCOPE,
        }
    source = item.get("stimulus") or {}
    if not isinstance(source, dict):
        raise ValueError("the printed truth table must be an object")
    completion = re.fullmatch(_OUTPUT_TASK, prompt)
    expression = (
        re.fullmatch(_OUTPUT_TASK, str(source.get("linked_prompt")))
        if prompt == _COMBINATION_TASK
        else completion
    )
    if expression is None:
        if prompt == _COMBINATION_TASK:
            raise ValueError(
                "the printed input combination requires the preceding expression"
            )
        return None
    rows = source.get("rows")
    if (
        source.get("kind") != "truth_table"
        or source.get("title") != "Figure 1"
        or source.get("headers") != ["A", "B", "C", "X"]
        or not isinstance(rows, list)
        or len(rows) != 4
        or any(
            not isinstance(row, list)
            or len(row) != 4
            or row[3] != ""
            or any(bit not in ("0", "1") for bit in row[:3])
            for row in rows
        )
        or len({tuple(row[:3]) for row in rows}) != len(rows)
    ):
        raise ValueError(
            "the printed truth table must provide four distinct input rows"
        )
    full_table = truth_table(expression[1], variables=("A", "B", "C"))
    outputs = [int(full_table[int("".join(row[:3]), 2)]["result"]) for row in rows]
    if completion is not None:
        scope = AQA_TRUTH_OUTPUTS_SCOPE
        answer = {f"row-{i}": str(output) for i, output in enumerate(outputs, start=1)}
        steps = [
            f"Evaluate {expression[1]} for the printed inputs {', '.join(row[:3])}, giving {output}."
            for row, output in zip(rows, outputs, strict=True)
        ]
        metadata = {}
    else:
        scope = AQA_TRUTH_COMBINATION_SCOPE
        valid = [row[:3] for row, output in zip(rows, outputs, strict=True) if output]
        if not valid:
            raise ValueError("the printed truth table has no qualifying input row")
        answer = {"A,B,C": ",".join(valid[0])}
        steps = [
            f"Evaluate {expression[1]} on the printed rows.",
            f"Select a printed input row giving 1 and read all three inputs from it: {answer['A,B,C']}.",
        ]
        metadata = {f"input-{''.join(row)}": 1 for row in valid}
    if item.get("response_slots") != list(answer):
        raise ValueError("the truth-table responses do not match the printed slots")
    return {
        "answer": answer,
        "mark_points": answer,
        "steps": steps,
        "verified_scope": scope,
        "numeric_results": metadata,
    }


def truth_credit_matches(
    scope: str,
    answers: dict[str, str],
    metadata: dict[str, float],
    points: list[str],
    closed: Any,
) -> bool:
    if scope == AQA_TRUTH_TESTING_SCOPE:
        return points == [_TESTING_CREDIT]
    if scope == AQA_TRUTH_OUTPUTS_SCOPE:
        return closed == {
            slot: [value] for slot, value in answers.items()
        } and points == [
            f"Row {i}: X = {value};"
            for i, value in enumerate(answers.values(), start=1)
        ]
    combinations = [list(name.removeprefix("input-")) for name in metadata]
    combinations_text = " or ".join(
        f"A={row[0]}, B={row[1]}, C={row[2]}" for row in combinations
    )
    expected = [
        text
        for row in combinations
        for text in (
            ",".join(row),
            "[" + ",".join(row) + "]",
            f"A={row[0]},B={row[1]},C={row[2]}",
        )
    ]
    return closed == {"A,B,C": expected} and points == [
        f"1 mark for A and B values matching one of these rows: {combinations_text};",
        "1 mark for the corresponding C value from the same row;",
    ]
