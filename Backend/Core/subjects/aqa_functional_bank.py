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
        "analyse how the choice of recursive argument affects termination",
    ),
    _RECURSIVE_PURPOSE: (
        "analyse",
        "low",
        1,
        "identify the financial quantity computed from a signed transaction list",
    ),
    _FOLD_SUM: (
        "analyse",
        "low",
        1,
        "deduce the missing accumulator from the recursive total and the reduced input",
    ),
    _CODOMAIN: (
        "analyse",
        "low",
        1,
        "deduce the result type from the printed co-domain",
    ),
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

WAYS_EFFICIENCY_TASK = (
    "Explain why the recursive function ways is inefficient for large arguments."
)
MAP_ROLES_TASK = (
    "Explain which of map and ways is a higher-order function in map ways [2, 3]. "
    "Account for the role of each function."
)
_SUM_CODE = "total [] = 0\ntotal (x:xs) = x + total xs"
_WEIGHTED_CODE = (
    "ways 1 = 1\nways 2 = 2\nways n = ways (n - 1) + ways (n - 2)\n"
    "h [] = 0\nh (x:xs) = x + 2 * h xs"
)
_LIST = r"\[(?:-?\d{1,6}(?:,\s*-?\d{1,6}){0,7})?\]"
_WEIGHTED_PROMPT = re.compile(
    r"Complete a trace table giving the returned value for "
    r"h \[([1-9])\], h \[([1-9]),\1\], h \[([1-9]),\2,\1\], and h \[[1-9],\3,\2,\1\]\."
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
        "Describe how functional programming supports distributing work across servers. Give two distinct ways to avoid shared-state conflicts and one way to divide work.",
    ): (
        _DISTRIBUTION,
        [
            "Servers can safely share immutable values because no server can change them.",
            "Pure functions have no side effects, so concurrent calls cannot overwrite shared state.",
            "Map lets servers process groups in parallel, applying the same pure function independently to produce one result for each item.",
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
    supplied = item.get("response_slots", [])
    if (
        type(item.get("marks")) is not int
        or item["marks"] != AQA_FUNCTIONAL_BANK_WORKLOADS[scope][2]
        or not isinstance(supplied, list)
        or len(supplied) != len(slots)
        or not all(isinstance(slot, str) for slot in supplied)
        or set(supplied) != slots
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
        scope, steps = fact
        return _solution(item, scope, steps.copy())

    stimulus = item.get("stimulus") or {}
    if stimulus.get("kind") != "code":
        return None
    code = str(stimulus.get("code")).replace("\r\n", "\n").strip("\n")
    if kind == "functional_recursion" and code == _SUM_CODE:
        return _sum_task(item, prompt)
    if kind == "functional_type_short" and code in _CODOMAINS:
        if prompt == (
            "Use the function type shown to deduce the type of the whole expression "
            "[f n], where n is a natural number."
        ):
            result_type = code.split("-> ")[1]
            return _solution(
                item,
                _CODOMAIN,
                [
                    f"The element f n has type {result_type}, so enclosing it in a list gives [{result_type}]."
                ],
                [f"A list of {_CODOMAINS[code]}."],
            )
        if prompt == "Describe the co-domain of function f.":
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
    if match := re.fullmatch(
        rf"Analyse the effect on total ({_LIST}) if the recursive expression x \+ total xs "
        r"is replaced by x \+ total \(x:xs\)\. Compare the next arguments and explain "
        r"whether the modified function can return a result\.",
        prompt,
    ):
        values = _values(match[1])
        if len(values) != 3:
            raise ValueError("A recursive step needs the original three inputs.")
        head, tail = values[0], values[1:]
        return _solution(
            item,
            _RECURSIVE_OPERATION,
            [
                f"The original drops {head}, but cons puts it back onto {tail}.",
                "The unchanged non-empty input repeats, preventing the base case.",
            ],
            [
                f"The original next argument is the tail {tail}.",
                f"The replacement rebuilds {[head, *tail]} on every call.",
                "The list never shortens to [], so the base case cannot be reached and no total is returned.",
            ],
        )
    if match := re.fullmatch(
        rf"For this part only, use the transaction list ({_LIST})\. Positive entries are payments and negative entries are refunds\. "
        r"State the purpose of the original function total in this context\.",
        prompt,
    ):
        amounts = _values(match[1])
        if len(amounts) != 3 or not (amounts[0] > 0 > amounts[1] and amounts[2] > 0):
            raise ValueError("Expected two payments separated by a refund.")
        return _solution(
            item,
            _RECURSIVE_PURPOSE,
            [
                f"Adding the signed amounts gives {sum(amounts)}, the payments less the refund."
            ],
            ["It finds net receipts by subtracting refunds from payments received."],
        )
    if (
        prompt
        == "Payments are positive and refunds negative. State the purpose of the function total when applied to this list of transactions."
    ):
        return _solution(
            item,
            _RECURSIVE_PURPOSE,
            ["It finds net receipts by subtracting refunds from payments received."],
        )
    if match := re.fullmatch(
        rf"The result of fold \(\+\) k ({_LIST}) must equal total ({_LIST}) where k is the initial accumulator\. "
        r"Deduce k\. Write your answer as a call to total on a one-element list\.",
        prompt,
    ):
        reduced, original = map(_values, match.groups())
        if len(original) != 3 or original[::2] != reduced:
            raise ValueError("The fold must omit just the middle input.")
        return _solution(
            item,
            _FOLD_SUM,
            [
                "The fold already includes the outer terms. Its initial value must supply the omitted middle term, which total returns on a singleton."
            ],
            {"result": f"total [{original[1]}]"},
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
    if prompt == MAP_ROLES_TASK:
        return _solution(
            item,
            _MAP_CALL,
            [
                "map takes ways itself as an argument and can apply it to each list element.",
                "ways is passed to map, but its own input and output are numbers, not functions.",
            ],
        )
    if prompt in {
        WAYS_EFFICIENCY_TASK,
        "Explain why the recursive ways function is inefficient for large arguments because of repeated calculations.",
    }:
        return _solution(
            item,
            _REPEATED_CALLS,
            [
                "Each non-base call makes two recursive calls.",
                "Overlapping subproblems repeatedly evaluate the same arguments, so the number of calls grows exponentially without memoisation.",
            ],
        )
    return None
