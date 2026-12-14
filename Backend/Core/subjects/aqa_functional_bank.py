"""Independent answers for the printed AQA functional-programming bank tasks."""

import re
from typing import Any

_HIGHER_ORDER = "aqa-bank-higher-order-v1"
_PARTIAL_DEFINITION = "aqa-bank-partial-definition-v1"
_RECURSIVE_TRACE = "aqa-bank-sum-unwinding-v1"
_RECURSIVE_OPERATION = "aqa-bank-sum-operation-v1"
_RECURSIVE_PURPOSE = "aqa-bank-sum-purpose-v1"
_FOLD_SUM = "aqa-bank-fold-sum-v1"
_CODOMAIN = "aqa-bank-function-codomain-v1"
_DISTRIBUTION = "aqa-bank-functional-distribution-v1"
_WEIGHTED_FOLD = "aqa-bank-weighted-list-trace-v1"
_REPEATED_CALLS = "aqa-bank-recursion-repeated-calls-v1"
_MAP_CALL = "aqa-bank-map-function-argument-v1"

AQA_FUNCTIONAL_BANK_WORKLOADS = {
    _HIGHER_ORDER: ("explain", "low", 2, "explain what makes a function higher-order"),
    _PARTIAL_DEFINITION: ("describe", "low", 2, "describe partial application"),
    _RECURSIVE_TRACE: ("trace", "low", 3, "trace the call arguments and return values"),
    _RECURSIVE_OPERATION: (
        "analyse",
        "low",
        3,
        "describe list recursion and its base case",
    ),
    _RECURSIVE_PURPOSE: (
        "analyse",
        "low",
        1,
        "identify the overall purpose of the function",
    ),
    _FOLD_SUM: ("analyse", "low", 1, "evaluate the fold over the named input"),
    _CODOMAIN: ("analyse", "low", 1, "read the co-domain from the function type"),
    _DISTRIBUTION: (
        "describe",
        "low",
        3,
        "describe how independent work reduces shared state",
    ),
    _WEIGHTED_FOLD: ("trace", "standard", 4, "trace the four calls to h"),
    _REPEATED_CALLS: ("analyse", "low", 2, "explain repeated work in the recursion"),
    _MAP_CALL: (
        "explain",
        "low",
        2,
        "distinguish the function argument from the higher-order call",
    ),
}

_SUM_CODE = "total [] = 0\ntotal (x:xs) = x + total xs"
_WEIGHTED_CODE = (
    "ways 1 = 1\nways 2 = 2\nways n = ways (n - 1) + ways (n - 2)\n"
    "h [] = 0\nh (x:xs) = x + 2 * h xs"
)
_LIST = r"\[(?:-?\d{1,6}(?:,\s*-?\d{1,6}){0,7})?\]"
_WEIGHTED_PROMPT = re.compile(
    r"Complete a trace table giving the returned value for "
    r"h \[([1-9])\], h \[([1-9]),\1\], h \[[1-9],\2,\1\], and h \[\]\."
)
_CODOMAINS = {
    "f: Natural -> Real": "real numbers",
    "f: Natural -> Integer": "integers",
    "f: Natural -> Boolean": "Boolean values",
}

_DEFINITIONS = {
    (
        "functional_programming",
        "Explain what makes a function a higher-order function.",
    ): (
        _HIGHER_ORDER,
        [
            "It accepts a function as an argument.",
            "It can instead or additionally return a function as a result.",
        ],
    ),
    ("functional_programming", "Describe partial function application."): (
        _PARTIAL_DEFINITION,
        [
            "Fix some, but not all, arguments of a function.",
            "The result is a new function taking the remaining arguments.",
        ],
    ),
    (
        "functional_type_short",
        "Describe features of functional languages that support distributing processing across servers, including why shared-state conflicts are reduced.",
    ): (
        _DISTRIBUTION,
        [
            "Immutable values cannot be changed after creation.",
            "Pure functions depend on inputs rather than shared mutable state, avoiding conflicting writes.",
            "Map applies a function to each item independently. Servers can work on different groups in parallel, with a result for each item.",
        ],
    ),
    (
        "functional_extended",
        "Explain why map is the higher-order function in map ways [2, 3], rather than ways. In this example, ways takes an integer and returns an integer.",
    ): (
        _MAP_CALL,
        [
            "map takes ways itself as an argument and can apply it to each list element.",
            "ways is passed to map, but its own input and output are numbers, not functions.",
        ],
    ),
}


def _solution(
    item: dict[str, Any],
    scope: str,
    steps: list[str],
    credit: list[str] | dict[str, str] | None = None,
) -> dict[str, Any] | None:
    points = steps if credit is None else credit
    slots = set(points) if isinstance(points, dict) else set()
    if (
        item.get("marks") != AQA_FUNCTIONAL_BANK_WORKLOADS[scope][2]
        or set(item.get("response_slots") or ()) != slots
    ):
        return None
    return {
        "answer": dict(points) if isinstance(points, dict) else " ".join(points),
        "mark_points": points,
        "steps": steps,
        "verified_scope": scope,
    }


def _values(literal: str) -> list[int]:
    return [int(value) for value in literal[1:-1].split(",")] if literal != "[]" else []


def solve_aqa_functional_bank(item: dict[str, Any]) -> dict[str, Any] | None:
    if item.get("subject") != "AQA Computer Science":
        return None
    kind, prompt = str(item.get("kind")), str(item.get("prompt"))
    if fact := _DEFINITIONS.get((kind, prompt)):
        return _solution(item, *fact)

    stimulus = item.get("stimulus") or {}
    if stimulus.get("kind") != "code":
        return None
    code = str(stimulus.get("code")).replace("\r\n", "\n").strip("\n")
    if kind == "functional_recursion" and code == _SUM_CODE:
        return _sum_task(item, prompt)
    if (
        kind == "functional_type_short"
        and code in _CODOMAINS
        and prompt == "Describe the co-domain of function f."
    ):
        return _solution(item, _CODOMAIN, [f"The set of {_CODOMAINS[code]}."])
    if kind == "functional_extended" and code == _WEIGHTED_CODE:
        return _weighted_task(item, prompt)
    return None


def _sum_task(item: dict[str, Any], prompt: str) -> dict[str, Any] | None:
    if match := re.fullmatch(
        rf"Complete a trace table showing the argument and returned value for every call when total ({_LIST}) is evaluated\.",
        prompt,
    ):
        values = _values(match[1])
        tails = [values[index:] for index in range(len(values) + 1)]
        return _solution(
            item,
            _RECURSIVE_TRACE,
            [
                "Take the successive tails until the empty list is reached.",
                "Start with zero and add each saved head while the calls unwind.",
            ],
            {
                "arguments": ";".join(str(tail).replace(" ", "") for tail in tails),
                "returns": ",".join(str(sum(tail)) for tail in tails),
            },
        )
    if (
        prompt
        == "Describe how the recursive total function processes the list, including its termination condition."
    ):
        return _solution(
            item,
            _RECURSIVE_OPERATION,
            [
                "On a non-empty list, split the head from the tail and add the head to the recursive result.",
                "The empty-list clause returns zero and stops the recursion.",
            ],
            [
                "It separates the current list into head and tail.",
                "It adds the head to a recursive call on the tail.",
                "The empty list returns zero, stopping further recursion.",
            ],
        )
    if prompt == "State the purpose of the function total.":
        return _solution(
            item, _RECURSIVE_PURPOSE, ["It sums all numeric values in its input list."]
        )
    if match := re.fullmatch(rf"State the result of fold \(\+\) 0 ({_LIST})\.", prompt):
        return _solution(
            item,
            _FOLD_SUM,
            ["Add each value to the accumulator starting at zero."],
            {"result": str(sum(_values(match[1])))},
        )
    return None


def _weighted_task(item: dict[str, Any], prompt: str) -> dict[str, Any] | None:
    if _WEIGHTED_PROMPT.fullmatch(prompt):
        calls = [_values(call) for call in re.findall(rf"(?<=h ){_LIST}", prompt)]
        return _solution(
            item,
            _WEIGHTED_FOLD,
            [
                "The empty list returns zero.",
                "For a non-empty list add the head to twice the result for its tail.",
                "Work back from each empty tail to determine the four returned values.",
            ],
            {
                f"call-{index}": str(
                    sum(value * 2**position for position, value in enumerate(values))
                )
                for index, values in enumerate(calls, start=1)
            },
        )
    if (
        prompt
        == "Explain why the recursive ways function is inefficient for large arguments because of repeated calculations."
    ):
        return _solution(
            item,
            _REPEATED_CALLS,
            [
                "Each non-base call makes two recursive calls.",
                "Overlapping subproblems repeatedly evaluate the same arguments, so the number of calls grows exponentially without memoisation.",
            ],
        )
    return None
