# Compare mathematical answers and apply the declared marking rules.

from __future__ import annotations

import ast
import math
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, localcontext
from graphlib import CycleError, TopologicalSorter
from typing import Any

import sympy
from sympy.parsing.sympy_parser import parse_expr

from Backend.Core.subject_contracts import SubjectValidation, has_answer, has_text

_SAFE_EXPRESSION = re.compile(r"^[A-Za-z0-9_+\-*/^()., ]+$")
_MAX_EXPRESSION_LENGTH = 1024
_MAX_EXPRESSION_NODES = 256
_MAX_EXPRESSION_DEPTH = 32
_MAX_POWER = 4096
_MAX_EXPANDED_BITS = 32768
_UNIT_ALIASES = {
    "ms^-2": "m/s^2",
    "ms−2": "m/s^2",
    "m s^-2": "m/s^2",
    "m s−2": "m/s^2",
    "m/s²": "m/s^2",
    "ms^-1": "m/s",
    "m s^-1": "m/s",
    "m/s¹": "m/s",
}


@dataclass(frozen=True)
class MathematicalAnswer:
    expression: str
    unit: str | None = None
    tolerance: Decimal = Decimal("0")
    significant_figures: int | None = None


@dataclass(frozen=True)
class AnswerComparison:
    equivalent: bool
    diagnostics: tuple[str, ...] = ()


@dataclass(frozen=True)
class MarkingRule:
    code: str
    description: str
    depends_on: tuple[str, ...] = ()
    follow_through: bool = False


@dataclass(frozen=True)
class MarkAward:
    awarded: tuple[str, ...]
    total: int

    @classmethod
    def from_observed(
        cls,
        rules: tuple[MarkingRule, ...],
        observed: set[str],
    ) -> MarkAward:
        known = {rule.code for rule in rules}
        unknown = observed - known
        if unknown:
            raise ValueError(f"unknown marking rule: {min(unknown)}")
        for rule in rules:
            if rule.code not in observed or rule.follow_through:
                continue
            for dependency in rule.depends_on:
                if dependency not in observed:
                    raise ValueError(f"{rule.code} depends on {dependency}")
        ordered = tuple(rule.code for rule in rules if rule.code in observed)
        return cls(awarded=ordered, total=len(ordered))


def compare_mathematical_answers(
    candidate: MathematicalAnswer,
    expected: MathematicalAnswer,
) -> AnswerComparison:
    try:
        tolerances = (
            Decimal(str(candidate.tolerance)),
            Decimal(str(expected.tolerance)),
        )
    except (InvalidOperation, TypeError, ValueError):
        return AnswerComparison(False, ("tolerance must be finite and nonnegative",))
    if any(not value.is_finite() or value < 0 for value in tolerances):
        return AnswerComparison(False, ("tolerance must be finite and nonnegative",))
    candidate_unit = _normalise_unit(candidate.unit)
    expected_unit = _normalise_unit(expected.unit)
    if candidate_unit != expected_unit:
        return AnswerComparison(
            False,
            (
                f"unit {candidate.unit or 'none'} does not match {expected.unit or 'none'}",
            ),
        )

    required_figures = expected.significant_figures
    if required_figures is None:
        required_figures = candidate.significant_figures
    if required_figures is not None and (
        type(required_figures) is not int
        or required_figures <= 0
        or _literal_significant_figures(candidate.expression) != required_figures
    ):
        return AnswerComparison(
            False, ("answer does not use the required significant figures",)
        )

    try:
        left = _parse(candidate.expression)
        right = _parse(expected.expression)
    except (SyntaxError, TypeError, ValueError) as error:
        return AnswerComparison(False, (f"invalid mathematical expression: {error}",))

    difference = sympy.simplify(left - right)
    if difference == 0:
        return AnswerComparison(True)

    if not (left.is_number and right.is_number):
        return AnswerComparison(False, ("expressions are not symbolically equivalent",))
    implicit_float_tolerance = (
        Decimal("1e-15")
        if left.has(sympy.Float) or right.has(sympy.Float)
        else Decimal(0)
    )
    tolerance = max(*tolerances, implicit_float_tolerance)
    try:
        numeric_difference = Decimal(str(sympy.N(sympy.Abs(difference), 30)))
    except (InvalidOperation, TypeError, ValueError):
        return AnswerComparison(False, ("numeric difference is not finite",))
    if not numeric_difference.is_finite():
        return AnswerComparison(False, ("numeric difference is not finite",))
    if numeric_difference <= tolerance:
        return AnswerComparison(True)
    return AnswerComparison(
        False,
        (f"numeric difference {numeric_difference} exceeds tolerance {tolerance}",),
    )


def round_to_significant_figures(value: Decimal, figures: int) -> Decimal:
    if type(figures) is not int or figures <= 0:
        raise ValueError("significant figures must be positive")
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValueError("value must be a finite Decimal")
    if value == 0:
        return Decimal(0)
    with localcontext() as context:
        # One spare coefficient digit admits a carry such as 9.99 -> 10.0.
        context.prec = figures + 1
        exponent = value.copy_abs().adjusted() - figures + 1
        rounded = value.quantize(Decimal((0, (1,), exponent)))
        # A carry moves the significant-digit boundary: 10 rather than 10.0,
        # or 1.0E+3 rather than 1.00E+3. This second step only removes that zero.
        exponent = rounded.copy_abs().adjusted() - figures + 1
        return rounded.quantize(Decimal((0, (1,), exponent)))


class MathematicsPlugin:
    id = "mathematics"

    def validate_item(self, item: Any) -> SubjectValidation:
        if not isinstance(item, dict):
            return SubjectValidation(False, ("item must be an object",))
        diagnostics: list[str] = []
        if not has_text(item.get("question")):
            diagnostics.append("question text is required")
        marks = item.get("marks")
        if not isinstance(marks, int) or isinstance(marks, bool) or marks <= 0:
            diagnostics.append("marks must be a positive integer")
        answer = item.get("answer")
        if not has_answer(answer):
            diagnostics.append("a canonical mathematical answer is required")
        else:
            try:
                _parse(str(answer), _variables(item))
            except (SyntaxError, TypeError, ValueError) as error:
                diagnostics.append(f"invalid canonical answer: {error}")
        try:
            rules = _marking_rules(item.get("marking_rules", ()))
            if rules and len(rules) != marks:
                diagnostics.append("marking-rule count must equal item marks")
        except ValueError as error:
            diagnostics.append(str(error))
        return SubjectValidation(not diagnostics, tuple(diagnostics))

    def solve(self, item: Any) -> Any:
        validation = self.validate_item(item)
        if not validation.passed:
            raise ValueError("; ".join(validation.diagnostics))
        variables = _variables(item)
        return sympy.simplify(_parse(str(item["answer"]), variables))

    def render_visual(self, specification: Any) -> Any:
        if not isinstance(specification, dict):
            raise ValueError("mathematical visual must be an object")
        kind = specification.get("kind")
        if not isinstance(kind, str) or kind not in {
            "coordinate-grid",
            "distribution",
            "geometry",
            "plot",
            "statistical-chart",
            "vector",
        }:
            raise ValueError("unsupported mathematical visual kind")
        return specification

    def validate_scheme(self, item: Any, scheme: Any) -> SubjectValidation:
        if not isinstance(item, dict):
            return SubjectValidation(False, ("item must be an object",))
        if not isinstance(scheme, dict):
            return SubjectValidation(False, ("mark scheme must be an object",))
        try:
            expected = _marking_rules(item.get("marking_rules", ()))
            actual = _marking_rules(scheme.get("marking_rules", ()))
        except ValueError as error:
            return SubjectValidation(False, (str(error),))
        if actual != expected:
            return SubjectValidation(
                False, ("marking rules do not match the item contract",)
            )
        return SubjectValidation(True)

    def calibration_features(self, item: Any) -> dict[str, float | str]:
        payload = item if isinstance(item, dict) else {}
        return {
            "subject": self.id,
            "marks": float(payload.get("marks", 0)),
            "topic": str(payload.get("topic", "unknown")),
            "answer_form": str(payload.get("answer_form", "expression")),
        }


class FurtherMathematicsPlugin(MathematicsPlugin):
    id = "further-mathematics"


def _variables(item: dict[str, Any]) -> tuple[str, ...]:
    names = item.get("variables", ())
    if (
        not isinstance(names, (list, tuple))
        or len(names) > 64
        or any(not isinstance(name, str) or len(name) > 128 for name in names)
    ):
        raise ValueError("expected a bounded list of mathematical variable names")
    return tuple(names)


def _parse(expression: str, variables: tuple[str, ...] = ()) -> sympy.Expr:
    if not isinstance(expression, str) or len(expression) > _MAX_EXPRESSION_LENGTH:
        raise ValueError("mathematical expression exceeds length limit")
    normalized = expression.replace("^", "**").strip()
    if not normalized or not _SAFE_EXPRESSION.fullmatch(normalized):
        raise ValueError("expression contains unsupported characters")
    _validate_expression_syntax(normalized, variables)
    inferred_names = set(re.findall(r"\b[A-Za-z][A-Za-z0-9_]*\b", normalized))
    inferred_names -= {"sin", "cos", "tan", "log", "exp", "sqrt", "pi", "E"}
    declared_names = set(variables) or inferred_names
    local_symbols = {name: sympy.Symbol(name, real=True) for name in declared_names}
    local_symbols.update(
        {
            "sin": sympy.sin,
            "cos": sympy.cos,
            "tan": sympy.tan,
            "log": sympy.log,
            "exp": sympy.exp,
            "sqrt": sympy.sqrt,
            "pi": sympy.pi,
            "E": sympy.E,
        }
    )
    parsed = parse_expr(
        normalized,
        local_dict=local_symbols,
        global_dict={
            "__builtins__": {},
            "Symbol": sympy.Symbol,
            "Integer": sympy.Integer,
            "Float": sympy.Float,
            "Rational": sympy.Rational,
        },
        evaluate=True,
    )
    if not isinstance(parsed, sympy.Expr):
        raise ValueError("expression does not produce a mathematical value")
    if parsed.has(sympy.nan, sympy.zoo, sympy.oo, -sympy.oo):
        raise ValueError("expression contains an undefined or infinite value")
    undeclared = {str(symbol) for symbol in parsed.free_symbols} - set(variables)
    if variables and undeclared:
        raise ValueError(f"undeclared symbol: {min(undeclared)}")
    return parsed


def _validate_expression_syntax(expression: str, variables: tuple[str, ...]) -> None:
    tree = ast.parse(expression, mode="eval")
    allowed = (
        ast.Expression,
        ast.BinOp,
        ast.UnaryOp,
        ast.Add,
        ast.Sub,
        ast.Mult,
        ast.Div,
        ast.Pow,
        ast.UAdd,
        ast.USub,
        ast.Name,
        ast.Load,
        ast.Call,
        ast.Constant,
    )
    functions = {"sin", "cos", "tan", "log", "exp", "sqrt"}
    for name in variables:
        if not name.isidentifier() or name.startswith("_") or "__" in name:
            raise ValueError("unsupported mathematical variable name")
    for index, node in enumerate(ast.walk(tree), 1):
        if index > _MAX_EXPRESSION_NODES:
            raise ValueError("mathematical expression exceeds node limit")
        if not isinstance(node, allowed):
            raise ValueError("expression contains unsupported mathematical syntax")
        if isinstance(node, ast.Name) and (node.id.startswith("_") or "__" in node.id):
            raise ValueError("private names are not mathematical variables")
        if isinstance(node, ast.Call) and (
            not isinstance(node.func, ast.Name)
            or node.func.id not in functions
            or node.keywords
            or len(node.args) not in ((1, 2) if node.func.id == "log" else (1,))
        ):
            raise ValueError("only declared mathematical functions may be called")
        if isinstance(node, ast.Constant) and (
            type(node.value) not in {int, float}
            or (isinstance(node.value, float) and not math.isfinite(node.value))
        ):
            raise ValueError("mathematical literals must be finite numbers")

    _check_expression_size(tree, expression)


def _check_expression_size(node: ast.AST, source: str, depth: int = 0) -> int:
    """Bound syntax depth and integer growth before any eager SymPy evaluation."""
    if depth > _MAX_EXPRESSION_DEPTH:
        raise ValueError("mathematical expression exceeds depth limit")
    if isinstance(node, ast.Constant):
        literal = source[node.col_offset : node.end_col_offset]
        if len(literal) > 128:
            raise ValueError("mathematical literal exceeds length limit")
        if isinstance(node.value, float):
            # Python can round a tiny scientific literal to zero. SymPy reads its original exponent.
            exponent = literal.lower().partition("e")[2]
            if exponent and abs(int(exponent)) > 1024:
                raise ValueError("scientific exponent exceeds limit")
        return max(1, node.value.bit_length()) if isinstance(node.value, int) else 1
    if isinstance(node, ast.BinOp):
        left = _check_expression_size(node.left, source, depth + 1)
        right = _check_expression_size(node.right, source, depth + 1)
        if isinstance(node.op, ast.Pow):
            bits = left * _exponent_cost(node.right, source)
        else:
            # Adding rationals can multiply denominators.
            bits = left + right + 1
        if bits > _MAX_EXPANDED_BITS:
            raise ValueError("mathematical expression exceeds expansion limit")
        return bits
    return max(
        (
            _check_expression_size(child, source, depth + 1)
            for child in ast.iter_child_nodes(node)
        ),
        default=1,
    )


def _exponent_cost(node: ast.expr, source: str) -> int:
    """Cap compound powers without constructing potentially enormous integers.

    Count symbols as one. For rational arithmetic charge both numerator and
    denominator so a reciprocal cannot conceal a large numeric exponent.
    """
    if isinstance(node, ast.Constant):
        if isinstance(node.value, int):
            cost = abs(node.value)
        else:
            numerator, denominator = Decimal(
                source[node.col_offset : node.end_col_offset]
            ).as_integer_ratio()
            cost = max(abs(numerator), denominator)
    elif isinstance(node, ast.UnaryOp):
        cost = _exponent_cost(node.operand, source)
    elif isinstance(node, ast.BinOp):
        left, right = (
            _exponent_cost(node.left, source),
            _exponent_cost(node.right, source),
        )
        if isinstance(node.op, ast.Pow):
            if left > 1 and right > _MAX_POWER.bit_length():
                raise ValueError("mathematical exponent exceeds limit")
            cost = left**right
        elif isinstance(node.op, (ast.Add, ast.Sub)):
            cost = 2 * left * right
        else:
            cost = left * right
    elif isinstance(node, ast.Call):
        cost = max(_exponent_cost(arg, source) for arg in node.args)
        if isinstance(node.func, ast.Name) and node.func.id == "exp":
            if cost > math.log(_MAX_POWER):
                raise ValueError("mathematical exponent exceeds limit")
            cost = math.ceil(math.exp(cost))
    else:
        return 1
    if cost > _MAX_POWER:
        raise ValueError("mathematical exponent exceeds limit")
    return max(1, cost)


def _literal_significant_figures(expression: str) -> int | None:
    if not isinstance(expression, str) or len(expression) > _MAX_EXPRESSION_LENGTH:
        return None
    value = expression.strip()
    if not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", value):
        return None
    mantissa = value.lower().split("e", 1)[0].lstrip("+-")
    digits = mantissa.replace(".", "").lstrip("0")
    return len(digits) if digits else 1


def _marking_rules(value: Any) -> tuple[MarkingRule, ...]:
    if value in (None, ()):
        return ()
    if not isinstance(value, (list, tuple)):
        raise ValueError("marking rules must be a list")
    rules: list[MarkingRule] = []
    for payload in value:
        if not isinstance(payload, dict):
            raise ValueError("each marking rule must be an object")
        code = payload.get("code")
        description = payload.get("description")
        if not has_text(code) or not has_text(description):
            raise ValueError("each marking rule needs a code and description")
        dependencies = payload.get("depends_on", ())
        if not isinstance(dependencies, (list, tuple)) or any(
            not has_text(name) for name in dependencies
        ):
            raise ValueError("marking rule dependencies must be a list of codes")
        follow_through = payload.get("follow_through", False)
        if type(follow_through) is not bool:
            raise ValueError("follow_through must be a boolean")
        rules.append(
            MarkingRule(
                code=code.strip(),
                description=description.strip(),
                depends_on=tuple(dependencies),
                follow_through=follow_through,
            )
        )
    codes = [rule.code for rule in rules]
    known = set(codes)
    if len(known) != len(codes):
        raise ValueError("marking-rule codes must be unique")
    for rule in rules:
        missing = set(rule.depends_on) - known
        if missing:
            raise ValueError(f"{rule.code} has unknown dependency {min(missing)}")
    try:
        TopologicalSorter({rule.code: rule.depends_on for rule in rules}).prepare()
    except CycleError as error:
        raise ValueError("marking rule dependencies must not contain cycles") from error
    return tuple(rules)


def _normalise_unit(value: str | None) -> str | None:
    if value is None:
        return None
    compact = " ".join(value.strip().split())
    return _UNIT_ALIASES.get(compact, compact)
