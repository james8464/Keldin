"""Check algebra and trace the bounded printed program without executing code."""

import re
from typing import Any

from Backend.Core.subjects.computer_science import truth_table

AQA_BOOLEAN_SIMPLIFICATION_SCOPE = "aqa-boolean-simplification-v1"
AQA_ASSEMBLY_SHIFT_SCOPE = "aqa-assembly-shift-count-v1"

_BOOLEAN_TASK = "Using the rules of Boolean algebra, simplify the expression as far as possible. Show each step."
_COMMON_PRODUCT = "(A + B)·(A + C) + "
_COMMON_REDUCTIONS = {
    "A̅·B·C": ("absorb the restricted B·C term", "A + B·C"),
    "A̅·B": ("combine A with A̅·B to make A + B, then absorb B·C", "A + B"),
    "B̅·C": ("factor C and use B + B̅ = 1", "A + C"),
}
_ASSEMBLY_TASK = (
    "Explain the purpose of the assembly language program and how the instructions implement it. "
    "In this instruction set, # marks an immediate value, [100] is direct memory address 100, "
    "and LSR performs a zero-fill logical right shift on an unsigned register."
)
_ASSEMBLY_PROGRAM = (
    r"      MOV R0, #0\n"
    r"      MOV R1, #([1-9][0-9]{0,8})\n"
    r"loop: CMP R1, #0\n"
    r"      BEQ end\n"
    r"      ADD R0, R0, #1\n"
    r"      LSR R1, R1, #1\n"
    r"      B loop\n"
    r"end:  STR R0, \[100\]\n"
    r"      HALT"
)


def _boolean_proof(expression: str) -> list[str]:
    if expression.startswith(_COMMON_PRODUCT):
        term = expression.removeprefix(_COMMON_PRODUCT)
        if term in _COMMON_REDUCTIONS:
            law, result = _COMMON_REDUCTIONS[term]
            return [
                f"Distribute to get A·A + A·C + A·B + B·C + {term}",
                f"Apply idempotence and absorption to get A + B·C + {term}",
                f"Use the remaining identities to {law}. Result: {result}",
            ]
    if expression == "(A + B)·(A̅ + C) + B·C":
        return [
            "Distribute and remove the duplicate B·C term. Result: A·A̅ + A·C + A̅·B + B·C",
            "Remove the complementary product A·A̅. Result: A·C + A̅·B + B·C",
            "Write B·C as A·B·C + A̅·B·C, both absorbed by an existing term. Result: A·C + A̅·B",
        ]
    if expression == "(A + B)·(A̅ + B) + B·C":
        return [
            "Distribute. Result: A·A̅ + A·B + A̅·B + B·B + B·C",
            "Remove the complementary product and use idempotence. Result: A·B + A̅·B + B + B·C",
            "Factor B and apply complement and absorption. Result: B",
        ]
    raise ValueError(
        "the printed Boolean expression leaves the bounded simplification task"
    )


def solve_program_analysis(item: dict[str, Any]) -> dict[str, Any] | None:
    if item.get("subject") != "AQA Computer Science" or item.get("response_slots"):
        return None
    source = item.get("stimulus") or {}
    if source.get("kind") != "code":
        return None
    code = str(source.get("code"))
    if (
        item.get("kind") == "boolean_simplification"
        and item.get("prompt") == _BOOLEAN_TASK
    ):
        if source.get("title") != "Expression":
            raise ValueError("the Boolean task requires the printed expression")
        scope = AQA_BOOLEAN_SIMPLIFICATION_SCOPE
        steps = _boolean_proof(code)
        expressions = [
            step.rsplit("Result: ", 1)[-1]
            if "Result: " in step
            else step.split(" to get ", 1)[1]
            for step in steps
        ]
        rows = truth_table(code, variables=("A", "B", "C"))
        if any(
            truth_table(expression, variables=("A", "B", "C")) != rows
            for expression in expressions
        ):
            raise ValueError(
                "the Boolean derivation changes the printed truth function"
            )
    elif (
        item.get("kind") == "assembly_program" and item.get("prompt") == _ASSEMBLY_TASK
    ):
        if (
            source.get("title") != "Program 1"
            or (program := re.fullmatch(_ASSEMBLY_PROGRAM, code)) is None
        ):
            raise ValueError(
                "the assembly task requires the bounded printed shift program"
            )
        scope = AQA_ASSEMBLY_SHIFT_SCOPE
        value = int(program[1])
        count = value.bit_length()
        steps = [
            f"Set the count R0 to zero and the unsigned working value R1 to {value}.",
            "On each nonzero iteration increment R0 and shift R1 right once, dividing it by two and discarding the low bit.",
            f"CMP and BEQ stop when R1 becomes zero. This counts the significant binary digits, which number {count} for {value}.",
            "Store the count from R0 at memory address 100 and halt.",
        ]
    else:
        return None
    return {
        "answer": ". ".join(steps) + ".",
        "mark_points": steps,
        "steps": steps,
        "verified_scope": scope,
    }


def boolean_credit_matches(steps: list[str], points: list[str]) -> bool:
    if len(steps) != 3 or len(points) != 4:
        return False
    expected = steps[-1].rsplit("Result: ", 1)[-1]
    result = re.fullmatch(r"Final answer is (.+);", points[-1])
    if result is None or result[1] != expected:
        return False
    try:
        table = truth_table(expected, variables=("A", "B", "C"))
        expressions = set()
        for point in points[:-1]:
            match = re.fullmatch(r"1 mark: [a-z ]+ gives (.+);", point)
            if not match or truth_table(match[1], variables=("A", "B", "C")) != table:
                return False
            expressions.add("".join(match[1].split()))
        return len(expressions) == len(points) - 1
    except ValueError:
        return False


def assembly_credit_matches(steps: list[str], points: list[str]) -> bool:
    if not steps:
        return False
    initial = re.fullmatch(
        r"Set the count R0 to zero and the unsigned working value R1 to ([1-9][0-9]{0,8})\.",
        steps[0],
    )
    if initial is None:
        return False
    value = int(initial[1])
    count = value.bit_length()
    return points == [
        "Purpose — 1 mark: identifies that the program counts how many logical right shifts are needed for the positive unsigned input to reach zero, equivalently its binary bit length;",
        f"Purpose — 1 mark: applies that purpose to input {value}, which requires {count} shifts / bits;",
        "Purpose — 1 mark: states that the final count is stored in direct memory address 100;",
        "Implementation — 1 mark: R0 is initialised to zero and incremented once on every loop iteration, so it records the shift count;",
        f"Implementation — 1 mark: R1 starts at {value} and each zero-fill LSR divides its unsigned value by two, discarding the least-significant bit;",
        "Implementation — 1 mark: CMP and BEQ stop the loop when R1 reaches zero, after which STR writes R0 to [100];",
    ]
