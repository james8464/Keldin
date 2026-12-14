"""Derive definitions of the terms named in a printed OCR recall item."""

import re

OCR_CONSTRUCT_DEFINITION_SCOPE = "ocr-cs-programming-construct-definitions-v1"
OCR_SUBROUTINE_DEFINITION_SCOPE = "ocr-cs-subroutine-definition-v1"
OCR_SUBROUTINE_PAIR_SCOPE = "ocr-cs-subroutine-definitions-v1"
OCR_CONSTRUCT_EXAMPLE_SCOPE = "ocr-cs-construct-examples-v1"
RECALL_TERMS_BY_POINT = {
    ("sequence, selection and iteration", 2): ("sequence", "selection", "iteration"),
    ("functions, procedures and recursion", 1): ("function", "procedure", "recursion"),
    ("functions, procedures and recursion", 2): ("function", "procedure", "recursion"),
}

_DEFINITIONS = {
    "sequence": "Instructions are executed in the order specified.",
    "selection": "A condition determines which instructions are executed.",
    "iteration": "A group of instructions is executed repeatedly.",
    "function": "A subroutine that returns a value when called.",
    "procedure": "A subroutine that performs a task without returning a value.",
    "recursion": "A technique in which a routine calls itself.",
}
_PROMPT = re.compile(
    r"State 2 definitions: one for (sequence|selection|iteration) "
    r"and one for (sequence|selection|iteration) as programming constructs\."
)
_SINGLE_PROMPT = re.compile(
    r"State the definition of (a function|a procedure|recursion) in programming\."
)
_SUBROUTINE_PAIR = re.compile(
    r"State 2 definitions in programming, one for the term (function|procedure|recursion) "
    r"and one for the term (function|procedure|recursion)\."
)
_EXAMPLES = {
    "sequence": "read the header, then close the file",
    "selection": "print the score only if it is valid",
    "iteration": "read each line until the file ends",
}


def construct_recall_stem(constructs: list[str], *, examples: bool = False) -> str:
    if len(constructs) == 1:
        term = constructs[0]
        label = f"a {term}" if term != "recursion" else term
        return f"State the definition of {label} in programming."
    first, second = constructs
    if examples:
        return construct_example_stem(first, second)
    if first in {"function", "procedure", "recursion"}:
        return f"State 2 definitions in programming, one for the term {first} and one for the term {second}."
    return f"State 2 definitions: one for {first} and one for {second} as programming constructs."


def construct_example_stem(first: str, second: str) -> str:
    return (
        f"State 2 programming constructs illustrated by (i) {_EXAMPLES[first]}; "
        f"(ii) {_EXAMPLES[second]}."
    )


def construct_example_terms(prompt: str) -> tuple[str, str] | None:
    for first in _EXAMPLES:
        for second in _EXAMPLES:
            if first != second and prompt == construct_example_stem(first, second):
                return first, second
    return None


def construct_example_points(prompt: str) -> list[str] | None:
    terms = construct_example_terms(prompt)
    if terms is None:
        return None
    return [
        f"({label}) {term.title()}."
        for label, term in zip(("i", "ii"), terms, strict=True)
    ]


def named_programming_constructs(prompt: str) -> tuple[str, ...] | None:
    if single := _SINGLE_PROMPT.fullmatch(prompt):
        return (single[1].removeprefix("a "),)
    match = _PROMPT.fullmatch(prompt) or _SUBROUTINE_PAIR.fullmatch(prompt)
    if match is None or match[1] == match[2]:
        return None
    return match[1], match[2]


def construct_definition_points(prompt: str) -> list[str] | None:
    constructs = named_programming_constructs(prompt)
    if constructs is None:
        return None
    return [f"{name.title()}: {_DEFINITIONS[name]}" for name in constructs]


def definition_scope(prompt: str) -> str:
    if _SINGLE_PROMPT.fullmatch(prompt):
        return OCR_SUBROUTINE_DEFINITION_SCOPE
    if _SUBROUTINE_PAIR.fullmatch(prompt):
        return OCR_SUBROUTINE_PAIR_SCOPE
    return OCR_CONSTRUCT_DEFINITION_SCOPE
