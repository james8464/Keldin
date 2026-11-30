# Bounded CS source templates. Inputs are candidate data, never answer keys.
#
# No generated program is executed. Each declared template has fixed semantics;
# the independent solver derives every requested output from these typed inputs.
from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, localcontext
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from Backend.Core.numeric_integrity import (
    NUMBER,
    CheckedTextOutput,
    NumericOutput,
    numeric_result,
)

AQA_ADJACENCY_MATRIX_SCOPE = "aqa-adjacency-matrix-rows"
AQA_ADJACENCY_MATRIX_CELLS_SCOPE = "aqa-adjacency-matrix-cells"
AQA_RECURSIVE_TRACE_SCOPE = "aqa-recursive-trace"
AQA_RECURSIVE_CALLS_SCOPE = "aqa-recursive-call-arguments"

# Columns are state, destination on 0, and destination on 1. A dash rejects.
AQA_START_ONE_PARITY_TABLE = (
    ("S0 (start)", "-", "S1"),
    ("S1 (accept)", "S2", "S1"),
    ("S2", "S1", "S2"),
)

_PAPER_MATRIX_PROMPT = (
    "Complete every cell of the adjacency matrix for the graph represented by AL. "
    "Use 1 for an edge and 0 otherwise."
)
PAPER_TRACE_INSTRUCTIONS = (
    "List all current vertices and visited changes in order, including the initial call. "
    "Give the initial call's return value."
)
_LEGACY_TRACE_INSTRUCTIONS = (
    "The third argument is an initially empty set. "
    "Record, in order, every recursive call and every change made to visited."
)
_PAPER_TRACE_PROMPT = re.compile(
    r"Trace the call reachable\(([1-6]), ([1-6]), set\(\)\)\. "
    f"(?:{re.escape(PAPER_TRACE_INSTRUCTIONS)}|{re.escape(_LEGACY_TRACE_INSTRUCTIONS)})"
)
_REACHABLE_SOURCE = """
def reachable(current, target, visited):
    if current == target:
        return True
    visited.add(current)
    for neighbour in AL[current]:
        if neighbour not in visited:
            if reachable(neighbour, target, visited):
                return True
    return False
"""
_REACHABLE_AST = ast.dump(ast.parse(_REACHABLE_SOURCE).body[0])
_TRACE_SLOTS = (
    "called-current-vertices-in-order",
    "visited-additions-in-order",
    "result",
)
_CALL_TASK = "State the first two recursive calls made when evaluating the supplied function for n = "
_CALL_SLOTS = ("first-call-n", "second-call-n")
_VALUE_AST = ast.dump(
    ast.parse(
        "def value(n):\n    if n == 1:\n        return 2\n    return n + value(n - 1)"
    )
)
_MATRIX_STEM = (
    r"An undirected graph has vertices ([A-Z], [A-Z], [A-Z]) and ([A-Z])\. "
    r"Each listed edge joins two distinct vertices\."
)
_MATRIX_TASK = "Complete an adjacency matrix for this graph using the vertex order "
_MATRIX_PROMPT = (
    re.escape(_MATRIX_TASK)
    + r"([A-Z](?:, [A-Z]){3})\. Use 1 for an edge and 0 otherwise\."
)
_MATRIX_ISOLATED_TASK = "Complete the adjacency matrix after adding isolated vertex "
_MATRIX_ISOLATED_PROMPT = (
    re.escape(_MATRIX_ISOLATED_TASK)
    + r"([A-Z]) to the graph by stating its new row \1 and new column \1, including the diagonal\."
)
_MATRIX_EDGES = r"Edges: ([A-Z]-[A-Z](?:, [A-Z]-[A-Z]){0,5})"
_MATRIX_VECTOR = r"[01](?:[ ]*,[ ]*[01]| +[01]){3}"
_MATRIX_MARKING = (
    rf"Rows ([A-Z]) and ([A-Z]) are ({_MATRIX_VECTOR}) and ({_MATRIX_VECTOR})"
    r"(?:; the matrix is symmetric)?\."
)
_MATRIX_ISOLATED_MARKING = (
    r"All five entries of (row|column) ([A-Z]) are zero"
    r"(?: because \2 is isolated)?\."
)


def aqa_adjacency_matrix_rows(item: dict[str, Any]) -> dict[str, str] | None:
    """Derive the supported topic-bank matrix from only what the candidate sees."""
    prompt = item.get("prompt")
    if (
        item.get("subject") != "AQA Computer Science"
        or item.get("kind") != "data_structures_graph"
        or not isinstance(prompt, str)
        or not prompt.startswith((_MATRIX_TASK, _MATRIX_ISOLATED_TASK))
    ):
        return None
    stem = item.get("context")
    stimulus = item.get("stimulus")
    if not isinstance(stem, str) or not isinstance(stimulus, dict):
        raise ValueError("adjacency matrix lacks the printed graph")
    printed_edges = stimulus.get("code")
    stem_match = re.fullmatch(_MATRIX_STEM, stem)
    task_match = re.fullmatch(_MATRIX_PROMPT, prompt)
    isolated_match = re.fullmatch(_MATRIX_ISOLATED_PROMPT, prompt)
    edge_match = (
        re.fullmatch(_MATRIX_EDGES, printed_edges)
        if stimulus.get("kind") == "code" and isinstance(printed_edges, str)
        else None
    )
    if (
        not stem_match
        or not (task_match or isolated_match)
        or not edge_match
        or any(
            stimulus.get(field)
            for field in ("diagram", "headers", "rows", "lines", "sql_contract")
        )
    ):
        raise ValueError("adjacency matrix uses an unsupported printed graph or task")
    vertices = set(stem_match[1].split(", ")) | {stem_match[2]}
    if len(vertices) != 4:
        raise ValueError(
            "adjacency matrix must declare four distinct original vertices"
        )
    isolated = isolated_match[1] if isolated_match else None
    if isolated is not None and isolated in vertices:
        raise ValueError("adjacency matrix isolated vertex must be new")
    order = task_match[1].split(", ") if task_match else sorted(vertices)
    expected_slots = (
        {f"row-{isolated}", f"column-{isolated}"}
        if isolated
        else {f"row-{vertex}" for vertex in order}
    )
    slots = item.get("response_slots")
    if (
        set(order) != vertices
        or not isinstance(slots, list)
        or len(slots) != len(expected_slots)
        or not all(isinstance(slot, str) for slot in slots)
        or set(slots) != expected_slots
    ):
        raise ValueError(
            "adjacency matrix vertex order or response slots are incomplete"
        )
    adjacency = {vertex: set() for vertex in vertices}
    for edge in edge_match[1].split(", "):
        left, right = edge.split("-")
        if (
            left not in adjacency
            or right not in adjacency
            or left == right
            or right in adjacency[left]
        ):
            raise ValueError("adjacency matrix has an invalid or repeated edge")
        adjacency[left].add(right)
        adjacency[right].add(left)
    if isolated is not None:
        adjacency[isolated] = set()
        order.append(isolated)

    def row(vertex: str) -> str:
        return ",".join(
            "1" if neighbour in adjacency[vertex] else "0" for neighbour in order
        )

    if isolated is not None:
        # The graph is undirected, so the column is the transpose of this row.
        return {f"row-{isolated}": row(isolated), f"column-{isolated}": row(isolated)}
    return {f"row-{vertex}": row(vertex) for vertex in order}


def aqa_published_adjacency_rows(points: list[str]) -> dict[str, str] | None:
    rows: dict[str, str] = {}
    for point in points:
        match = re.fullmatch(_MATRIX_MARKING, point)
        if match is not None:
            entries = (
                (f"row-{match[1]}", match[3]),
                (f"row-{match[2]}", match[4]),
            )
        else:
            match = re.fullmatch(_MATRIX_ISOLATED_MARKING, point)
            if match is None:
                return None
            entries = ((f"{match[1]}-{match[2]}", ",".join(["0"] * 5)),)
        for slot, row in entries:
            if slot in rows:
                return None
            rows[slot] = row
    return rows


def _paper_matrix_vertex(node: ast.expr | None) -> int:
    if (
        isinstance(node, ast.Constant)
        and type(node.value) is int
        and 1 <= node.value <= 6
    ):
        return node.value
    raise ValueError("adjacency matrix vertex must be an integer from 1 to 6")


def _printed_paper_graph(
    item: dict[str, Any],
) -> tuple[dict[int, tuple[int, ...]], ast.FunctionDef]:
    stimulus = item.get("stimulus")
    code = stimulus.get("code") if isinstance(stimulus, dict) else None
    if (
        not isinstance(code, str)
        or len(code) > 4096
        or stimulus.get("kind") != "code"
        or any(
            stimulus.get(key)
            for key in ("diagram", "headers", "rows", "lines", "sql_contract")
        )
    ):
        raise ValueError("adjacency matrix lacks the printed adjacency list")
    # The first, literal AL assignment defines the graph. Never execute the listing.
    try:
        statements = ast.parse(code).body
    except SyntaxError as error:
        raise ValueError("adjacency matrix has a malformed listing") from error
    if len(statements) != 2:
        raise ValueError(
            "adjacency matrix requires one AL assignment and its traversal"
        )
    statement, traversal = statements
    if (
        not isinstance(statement, ast.Assign)
        or len(statement.targets) != 1
        or not isinstance(target := statement.targets[0], ast.Name)
        or target.id != "AL"
        or not isinstance(statement.value, ast.Dict)
        or not isinstance(traversal, ast.FunctionDef)
        or traversal.name != "reachable"
        or traversal.decorator_list
    ):
        raise ValueError("adjacency matrix requires a literal AL dictionary")
    adjacency: dict[int, tuple[int, ...]] = {}
    literal = statement.value
    for key, value in zip(literal.keys, literal.values, strict=True):
        vertex = _paper_matrix_vertex(key)
        if vertex in adjacency or not isinstance(value, ast.List):
            raise ValueError("adjacency matrix requires one neighbour list per vertex")
        neighbours = tuple(_paper_matrix_vertex(node) for node in value.elts)
        if vertex in neighbours or len(set(neighbours)) != len(neighbours):
            raise ValueError("adjacency matrix has a loop or repeated neighbour")
        adjacency[vertex] = neighbours
    order = range(1, 7)
    if set(adjacency) != set(order) or any(
        vertex not in adjacency[neighbour]
        for vertex in order
        for neighbour in adjacency[vertex]
    ):
        raise ValueError(
            "adjacency matrix requires all six vertices and symmetric edges"
        )
    return adjacency, traversal


def _paper_matrix_cells(item: dict[str, Any]) -> dict[str, str] | None:
    if (
        item.get("subject") != "AQA Computer Science"
        or item.get("kind") != "recursive_graph_traversal"
        or item.get("prompt") != _PAPER_MATRIX_PROMPT
    ):
        return None
    adjacency, _ = _printed_paper_graph(item)
    order = range(1, 7)
    cells = {
        f"r{row}c{column}": "1" if column in adjacency[row] else "0"
        for row in order
        for column in order
    }
    slots = item.get("response_slots")
    if (
        not isinstance(slots, list)
        or len(slots) != len(cells)
        or not all(isinstance(slot, str) for slot in slots)
        or set(slots) != set(cells)
    ):
        raise ValueError("adjacency matrix requires a slot for every printed cell")
    return cells


@dataclass(frozen=True)
class RecursiveTrace:
    target: int
    calls: tuple[int, ...]
    additions: tuple[int, ...]
    found: bool

    def answer_slots(self) -> dict[str, str]:
        return dict(
            zip(
                _TRACE_SLOTS,
                (
                    ",".join(map(str, self.calls)),
                    ",".join(map(str, self.additions)),
                    str(self.found),
                ),
                strict=True,
            )
        )


def aqa_recursive_trace(item: dict[str, Any]) -> RecursiveTrace | None:
    prompt = item.get("prompt")
    if (
        item.get("subject") != "AQA Computer Science"
        or item.get("kind") != "recursive_graph_traversal"
        or not isinstance(prompt, str)
        or not prompt.startswith("Trace the call reachable(")
    ):
        return None
    match = _PAPER_TRACE_PROMPT.fullmatch(prompt)
    if not match or item.get("response_slots") != list(_TRACE_SLOTS):
        raise ValueError("recursive trace task or response slots are unsupported")
    adjacency, traversal = _printed_paper_graph(item)
    if ast.dump(traversal) != _REACHABLE_AST:
        raise ValueError("unsupported recursive trace algorithm in the printed listing")
    start, target = map(int, match.groups())
    calls: list[int] = []
    visited: set[int] = set()
    additions: list[int] = []

    def visit(current: int) -> bool:
        calls.append(current)
        if current == target:
            return True
        visited.add(current)
        additions.append(current)
        return any(
            visit(neighbour)
            for neighbour in adjacency[current]
            if neighbour not in visited
        )

    found = visit(start)
    if not additions:
        raise ValueError(
            "recursive trace task must visit at least one non-target vertex"
        )
    return RecursiveTrace(target, tuple(calls), tuple(additions), found)


def _paper_recursive_calls(item: dict[str, Any]) -> dict[str, str] | None:
    prompt = item.get("prompt")
    if (
        item.get("subject") != "AQA Computer Science"
        or item.get("kind") != "recursion"
        or not isinstance(prompt, str)
        or not prompt.startswith(_CALL_TASK)
    ):
        return None
    match = re.fullmatch(re.escape(_CALL_TASK) + r"([56])\.", prompt)
    stimulus = item.get("stimulus")
    code = stimulus.get("code") if isinstance(stimulus, dict) else None
    if (
        not match
        or item.get("response_slots") != list(_CALL_SLOTS)
        or not isinstance(code, str)
        or len(code) > 1024
        or stimulus.get("kind") != "code"
        or any(
            stimulus.get(key)
            for key in ("diagram", "headers", "rows", "lines", "sql_contract")
        )
    ):
        raise ValueError("unsupported recursive call function or public inputs")
    try:
        tree = ast.parse(code)
    except SyntaxError as error:
        raise ValueError("unsupported recursive call function syntax") from error
    if ast.dump(tree) != _VALUE_AST:
        raise ValueError("unsupported recursive call function in the printed listing")
    n = int(match[1])
    return {_CALL_SLOTS[0]: str(n - 1), _CALL_SLOTS[1]: str(n - 2)}


def aqa_published_recursive_calls(points: list[str]) -> dict[str, str] | None:
    if len(points) != 2:
        return None
    first = re.fullmatch(
        r"The initial call makes the recursive call value\(([1-5])\);", points[0]
    )
    second = re.fullmatch(
        r"That call then makes the recursive call value\(([1-5])\);", points[1]
    )
    if first is None or second is None:
        return None
    return {_CALL_SLOTS[0]: first[1], _CALL_SLOTS[1]: second[1]}


class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class SumTrace(Inputs):
    kind: Literal["bounded-sum-trace"] = "bounded-sum-trace"
    values: list[int] = Field(min_length=3, max_length=7)
    initial_total: int
    threshold: int

    def code(self) -> str:
        return "\n".join(
            [
                f"01 total = {self.initial_total}",
                f"02 for index = 0 to {len(self.values) - 1}",
                f"03     if values[index] > {self.threshold} then",
                "04         total = total + values[index]",
                "05     endif",
                "06 next index",
                "07 print(total)",
            ]
        )


class DenaryHex(Inputs):
    kind: Literal["denary-hex"] = "denary-hex"
    value: int = Field(ge=0, le=255)


class BitmapBytes(Inputs):
    kind: Literal["bitmap-bytes"] = "bitmap-bytes"
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    depth: int = Field(gt=0)


class SoundBytes(Inputs):
    kind: Literal["sound-bytes"] = "sound-bytes"
    sample_rate: int = Field(gt=0)
    sample_depth: int = Field(gt=0)
    duration: int = Field(gt=0)
    channels: int = Field(gt=0)


class UnsignedSum(Inputs):
    kind: Literal["unsigned-sum"] = "unsigned-sum"
    left: int = Field(ge=0, le=255)
    right: int = Field(ge=0, le=255)


class FloatingEncode(Inputs):
    kind: Literal["floating-encode"] = "floating-encode"
    value: str
    mantissa_bits: int = Field(ge=2, le=16)
    exponent_bits: int = Field(ge=2, le=8)


class BooleanEvaluation(Inputs):
    kind: Literal["boolean-evaluation"] = "boolean-evaluation"
    expression: Literal["A OR B", "(NOT A) AND B", "A XOR B"]
    inputs: list[dict[str, Literal[0, 1]]] = Field(min_length=1, max_length=8)


class FunctionalListOperations(Inputs):
    kind: Literal["functional-list-operations"] = "functional-list-operations"
    values: list[int] = Field(min_length=3, max_length=7)
    filter_greater_than: int
    map_multiplier: int


CS_INPUTS = TypeAdapter(
    Annotated[
        SumTrace
        | DenaryHex
        | BitmapBytes
        | SoundBytes
        | UnsignedSum
        | FloatingEncode
        | BooleanEvaluation
        | FunctionalListOperations,
        Field(discriminator="kind"),
    ]
)


def _floating_encoding(source: FloatingEncode) -> str:
    try:
        # Invalid spelling must not leave a signal flag in the caller's context.
        with localcontext():
            value = Decimal(source.value)
    except InvalidOperation as error:
        raise ValueError(
            "floating template requires a finite positive value"
        ) from error
    if not value.is_finite() or value <= 0:
        raise ValueError("floating template requires a finite positive value")
    limit = 2 ** (source.exponent_bits - 1)
    digits = value.as_tuple().digits
    end = len(digits)
    while end > 1 and digits[end - 1] == 0:
        end -= 1
    # A supported value is M * 2**(e - (mantissa_bits - 1)). Its canonical
    # decimal coefficient needs fewer than 2*mantissa_bits + limit digits.
    # Check that bound and decimal magnitude before allocating powers/ratios.
    if (
        end > 2 * source.mantissa_bits + limit
        or not -limit - source.mantissa_bits <= value.adjusted() <= limit
    ):
        raise ValueError("floating source is not exactly representable")
    coefficient = 0
    for digit in digits[:end]:
        coefficient = coefficient * 10 + digit
    decimal_exponent = int(value.as_tuple().exponent) + len(digits) - end
    numerator = coefficient * 10 ** max(decimal_exponent, 0)
    denominator = 10 ** max(-decimal_exponent, 0)
    order = numerator.bit_length() - denominator.bit_length()
    below_power = (
        numerator < denominator << order
        if order >= 0
        else numerator << -order < denominator
    )
    exponent = order if below_power else order + 1
    if not -limit <= exponent < limit:
        raise ValueError("floating source is not exactly representable")
    shift = source.mantissa_bits - 1 - exponent
    scaled, remainder = divmod(
        numerator << max(shift, 0), denominator << max(-shift, 0)
    )
    if remainder:
        raise ValueError("floating source is not exactly representable")
    return (
        f"{scaled:0{source.mantissa_bits}b}"
        f"{exponent % (2**source.exponent_bits):0{source.exponent_bits}b}"
    )


def solve_computer_science_contract(item: dict[str, Any]) -> dict[str, Any] | None:
    calls = _paper_recursive_calls(item)
    if calls is not None:
        return {
            "answer": calls,
            "mark_points": dict(calls),
            "steps": [
                "Read the starting n and use n - 1 for the first call.",
                "Apply n - 1 again in that call; neither starting argument is the base case.",
            ],
            "verified_scope": AQA_RECURSIVE_CALLS_SCOPE,
        }
    trace = aqa_recursive_trace(item)
    if trace is not None:
        answers = trace.answer_slots()
        return {
            "answer": answers,
            "mark_points": dict(answers),
            "steps": [
                "Record the call before checking whether the current vertex is the target.",
                "For each non-target vertex, add it to visited and try unvisited neighbours in printed order.",
                "Stop when a call reaches the target; otherwise return False after all reachable vertices are tried.",
            ],
            "verified_scope": AQA_RECURSIVE_TRACE_SCOPE,
        }
    cells = _paper_matrix_cells(item)
    if cells is not None:
        return {
            "answer": cells,
            "mark_points": dict(cells),
            "steps": [
                "Mark each cell from the printed adjacency list in vertex order 1 to 6."
            ],
            "verified_scope": AQA_ADJACENCY_MATRIX_CELLS_SCOPE,
        }
    matrix = aqa_adjacency_matrix_rows(item)
    if matrix is not None:
        steps = (
            [
                "Add the declared isolated vertex without introducing an edge; its row and column have no neighbours."
            ]
            if any(slot.startswith("column-") for slot in matrix)
            else [
                "Mark both symmetric cells for each printed edge in the requested vertex order."
            ]
        )
        return {
            "answer": matrix,
            "mark_points": dict(matrix),
            "steps": steps,
            "verified_scope": AQA_ADJACENCY_MATRIX_SCOPE,
        }
    raw = (item.get("authoring_context") or {}).get("cs_input_contract")
    if raw is None:
        return None
    source = CS_INPUTS.validate_python(raw)
    numbers: dict[str, Decimal] = {}
    outputs: list[NumericOutput] = []
    texts: list[CheckedTextOutput] = []

    def number(role: str, label: str, value: int | Decimal, unit: str = "1") -> None:
        numbers[role] = Decimal(value)
        outputs.append(
            NumericOutput(
                role=role,
                unit=unit,
                decimal_places=0,
                scheme_pattern=rf"^{re.escape(label)}:[ \t]*(?P<value>{NUMBER})",
            )
        )

    def text(role: str, label: str, value: str) -> None:
        texts.append(
            CheckedTextOutput(
                role=role,
                value=value,
                whole_statement=True,
                scheme_pattern=rf"^{re.escape(label)}:[ \t]*(.*?)\.[ \t]*$",
            )
        )

    steps: list[str]
    if isinstance(source, SumTrace):
        total = source.initial_total
        for index, value in enumerate(source.values):
            if value > source.threshold:
                total += value
            number(
                f"iteration-{index + 1}-total",
                f"After iteration {index + 1}, total",
                total,
            )
        number("output", "Final output", total)
        steps = [
            "Initialise total; use zero-based indexing and the inclusive loop bound.",
            "Apply the strict greater-than test and conditional accumulation at each iteration.",
            "Print once, after the complete loop; intermediate totals are not printed outputs.",
        ]
    elif isinstance(source, DenaryHex):
        text("hexadecimal", "Hexadecimal", f"{source.value:02X}")
        steps = [
            "Divide the denary value by sixteen; encode the quotient and remainder as hexadecimal digits."
        ]
    elif isinstance(source, BitmapBytes):
        bits = source.width * source.height * source.depth
        if bits % 8:
            raise ValueError("bitmap source must occupy a whole number of bytes")
        number("file-size", "File size", bits // 8, "bytes")
        steps = [
            "Multiply width by height and bits per pixel.",
            "Divide bits by eight to obtain bytes.",
        ]
    elif isinstance(source, SoundBytes):
        bits = (
            source.sample_rate * source.sample_depth * source.duration * source.channels
        )
        if bits % 8:
            raise ValueError("sound source must occupy a whole number of bytes")
        number("file-size", "File size", bits // 8, "bytes")
        steps = [
            "Multiply sample rate, duration, depth and channel count.",
            "Convert bits to bytes by dividing by eight.",
        ]
    elif isinstance(source, UnsignedSum):
        total = source.left + source.right
        text("8-bit-result", "8-bit result", f"{total % 256:08b}")
        text("overflow", "Overflow", "yes" if total > 255 else "no")
        steps = [
            "Add corresponding binary place values with carries.",
            "Retain the low eight bits and check for a carry beyond the unsigned range.",
        ]
    elif isinstance(source, FloatingEncode):
        text("representation", "Floating representation", _floating_encoding(source))
        steps = [
            "Normalise the positive binary fraction to a leading 01 mantissa.",
            "Encode the exact signed mantissa and two's-complement exponent in the declared widths.",
        ]
    elif isinstance(source, FunctionalListOperations):
        filtered = [
            value for value in source.values if value > source.filter_greater_than
        ]
        mapped = [value * source.map_multiplier for value in source.values]
        texts.extend(
            [
                CheckedTextOutput(
                    role="filtered-values",
                    value=str(filtered),
                    whole_statement=True,
                    scheme_pattern=r"^filtered values = (\[.*\])\.$",
                ),
                CheckedTextOutput(
                    role="mapped-values",
                    value=str(mapped),
                    whole_statement=True,
                    scheme_pattern=r"^mapped values = (\[.*\])\.$",
                ),
            ]
        )
        number(
            "total-values",
            "total values =",
            sum(source.values),
        )
        number(
            "total-mapped",
            "total (mapped values) =",
            sum(mapped),
        )
        outputs[-2] = outputs[-2].model_copy(
            update={"scheme_pattern": rf"^total values = (?P<value>{NUMBER})\."}
        )
        outputs[-1] = outputs[-1].model_copy(
            update={
                "scheme_pattern": rf"^total \(mapped values\) = (?P<value>{NUMBER})\."
            }
        )
        steps = [
            "Filter the supplied values using the strict greater-than threshold.",
            "Apply the multiplier independently to every original list item.",
            "Fold each requested list from zero using addition.",
        ]
    else:
        operation = {
            "A OR B": lambda a, b: a or b,
            "(NOT A) AND B": lambda a, b: (not a) and b,
            "A XOR B": lambda a, b: a != b,
        }[source.expression]
        for index, inputs in enumerate(source.inputs, 1):
            if set(inputs) != {"A", "B"}:
                raise ValueError("Boolean input rows must bind every variable")
            number(
                f"case-{index}",
                f"Case {index} output",
                int(operation(inputs["A"], inputs["B"])),
            )
        steps = [
            "Apply operator precedence to each separately supplied input case; equal results are permitted."
        ]
    result = (
        numeric_result(numbers, outputs, steps)
        if outputs
        else {
            "answer": {},
            "mark_points": {},
            "numeric_results": {},
            "numeric_checks": [],
            "steps": steps,
            "evidence_ids": [],
        }
    )
    for check in texts:
        result["answer"][check.role] = result["mark_points"][check.role] = check.value
    result["text_checks"] = [check.model_dump(mode="json") for check in texts]
    return result
