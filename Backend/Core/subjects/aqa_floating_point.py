"""Decode the fixed-width AQA floating-point format from candidate data."""

import re
from decimal import Decimal
from typing import Any

AQA_FLOAT_SHIFT_SCOPE = "aqa-float-shift-v1"
AQA_FLOAT_VALUE_SCOPE = "aqa-float-value-v1"
AQA_FLOAT_NORMALISE_SCOPE = "aqa-float-normalised-v1"
AQA_FLOAT_PRECISION_SCOPE = "aqa-float-precision-v1"
AQA_FLOAT_TRADEOFF_SCOPE = "aqa-float-tradeoff-v1"
AQA_FLOAT_UNDERFLOW_SCOPE = "aqa-float-underflow-v1"
AQA_FLOAT_SCOPES = (
    AQA_FLOAT_SHIFT_SCOPE,
    AQA_FLOAT_VALUE_SCOPE,
    AQA_FLOAT_NORMALISE_SCOPE,
    AQA_FLOAT_PRECISION_SCOPE,
    AQA_FLOAT_TRADEOFF_SCOPE,
    AQA_FLOAT_UNDERFLOW_SCOPE,
)
_SENSOR_STEM = "A scientific sensor stores readings using the fixed-length floating point format shown."
SIGNED_SENSOR_STEM = _SENSOR_STEM + (
    " Both fields use two's complement. The binary point follows the mantissa sign bit."
)
_SCOPES = dict(
    zip(
        (
            "State whether the binary point is shifted left or right when the exponent in Figure 1 is applied.",
            "Convert the floating point number into denary. The mantissa and exponent are both stored in two's complement, the binary point is immediately after the mantissa sign bit, and value = mantissa × 2^exponent. Show your working.",
            "State whether the floating point number in Figure 1 is normalised. Give a reason for your answer.",
            "State how adding two bits to the mantissa while leaving the exponent unchanged affects precision.",
            "Explain the trade-off if a fixed-length floating point format assigns more bits to the exponent and fewer bits to the mantissa.",
            "Name the error that occurs when a non-zero value is too close to zero to be represented.",
        ),
        AQA_FLOAT_SCOPES,
        strict=True,
    )
)
_SUPERSCRIPT = str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")


def _signed(bits: str) -> int:
    return int(bits, 2) - (2 ** len(bits) if bits[0] == "1" else 0)


def solve_floating_task(item: dict[str, Any]) -> dict[str, Any] | None:
    scope = _SCOPES.get(str(item.get("prompt")))
    if (
        scope is None
        or item.get("kind") != "floating_point"
        or item.get("subject") != "AQA Computer Science"
        or item.get("context") not in (_SENSOR_STEM, SIGNED_SENSOR_STEM)
    ):
        return None
    source = item.get("stimulus") or {}
    if not isinstance(source, dict):
        raise ValueError("the floating-point task requires the printed bit fields")
    rows = source.get("rows")
    if (
        source.get("kind") != "bitgrid"
        or source.get("title") != "Figure 1"
        or source.get("headers") != ["Mantissa", "Exponent"]
        or not isinstance(rows, list)
        or len(rows) != 1
        or not isinstance(rows[0], list)
        or len(rows[0]) != 2
        or not isinstance(rows[0][0], str)
        or not isinstance(rows[0][1], str)
        or not re.fullmatch(r"[01]{6}", rows[0][0])
        or not re.fullmatch(r"[01]{4}", rows[0][1])
    ):
        raise ValueError("the floating-point task requires the printed bit fields")
    mantissa, exponent = rows[0]
    scale = _signed(exponent)
    mantissa_value = Decimal(_signed(mantissa)) / 32
    result = mantissa_value * (Decimal(2) ** scale)
    data = {"mantissa": int(mantissa, 2), "exponent": int(exponent, 2)}
    answers = {}
    if scope == AQA_FLOAT_SHIFT_SCOPE:
        if scale == 0:
            raise ValueError("the printed floating-point exponent gives no shift")
        direction = "left" if scale < 0 else "right"
        answers = {"direction": direction}
        steps = [
            f"The signed exponent is {scale}, so the binary point shifts {direction}."
        ]
    elif scope == AQA_FLOAT_VALUE_SCOPE:
        answers = {"result": format(result.normalize(), "f")}
        steps = [
            f"Interpret {mantissa} as the signed fixed-point value {mantissa_value} and the signed exponent {exponent} as {scale}.",
            f"Scale the mantissa by two to that power, giving {result}.",
        ]
    elif scope == AQA_FLOAT_NORMALISE_SCOPE:
        normalised = mantissa[0] != mantissa[1]
        answers = {
            "normalised": "yes" if normalised else "no",
            "leading-mantissa-bits": mantissa[:2],
        }
        status = "normalised" if normalised else "not normalised"
        steps = [
            f"The first two mantissa bits are {mantissa[:2]}, so the representation is {status}."
        ]
    elif scope == AQA_FLOAT_PRECISION_SCOPE:
        steps = [
            "Extra mantissa bits make adjacent numbers closer at the same exponent, increasing precision."
        ]
    elif scope == AQA_FLOAT_TRADEOFF_SCOPE:
        steps = [
            "The larger exponent field encodes more powers of two, increasing the magnitude range.",
            "The smaller mantissa field leaves fewer distinct fractions at each exponent, reducing precision.",
        ]
    else:
        answers = {"error": "underflow"}
        steps = [
            "The error is underflow because the non-zero magnitude is below the smallest representable one."
        ]
    if list(answers) != (item.get("response_slots") or []):
        raise ValueError(
            "the floating-point task does not have the printed response slots"
        )
    return {
        "answer": answers or " ".join(steps),
        "mark_points": answers or steps,
        "steps": steps,
        "verified_scope": scope,
        "numeric_results": data if answers else {},
    }


def floating_credit_matches(
    scope: str,
    slots: dict[str, str],
    values: dict[str, float],
    points: list[str],
    closed: Any,
) -> bool:
    if scope == AQA_FLOAT_SHIFT_SCOPE:
        direction = slots["direction"]
        return closed == {
            "direction": [direction, f"to the {direction}"]
        } and points == [f"1 mark: the binary point is shifted {direction};"]
    if scope == AQA_FLOAT_VALUE_SCOPE:
        mantissa = f"{int(values['mantissa']):06b}"
        exponent = f"{int(values['exponent']):04b}"
        value = Decimal(_signed(mantissa)) / 32
        power = _signed(exponent)
        fractions = (
            "-1"
            + "".join(
                f" + 1/{2**i}" for i, bit in enumerate(mantissa[1:], 1) if bit == "1"
            )
            + " = "
            if mantissa[0] == "1"
            else ""
        )
        result = slots["result"]
        return closed == {"result": [result]} and points == [
            f"1 mark: interpret the signed mantissa as {mantissa[0]}.{mantissa[1:]}₂ = {fractions}{value};",
            f"1 mark: interpret the signed exponent as {exponent}₂ = {power};",
            f"1 mark: apply the exponent and give the denary result: {value} × 2{str(power).translate(_SUPERSCRIPT)} = {result};",
        ]
    if scope == AQA_FLOAT_NORMALISE_SCOPE:
        return (
            slots["normalised"] == "yes"
            and closed
            == {
                "normalised": ["yes", "normalised", "normalized"],
                "leading-mantissa-bits": [slots["leading-mantissa-bits"]],
            }
            and points
            == [
                "1 mark: it is normalised because a two's-complement fractional mantissa starts 01 when positive or 10 when negative; equivalently, its first two bits differ;"
            ]
        )
    if scope == AQA_FLOAT_PRECISION_SCOPE:
        return points == [
            "1 mark: more mantissa bits give smaller gaps between representable values, increasing precision / reducing rounding error;"
        ]
    if scope == AQA_FLOAT_TRADEOFF_SCOPE:
        return points == [
            "1 mark: more exponent bits permit a wider set of powers of two, increasing the magnitude range;",
            "1 mark: fewer mantissa bits reduce precision / increase rounding error;",
        ]
    return closed == {"error": ["underflow"]} and points == ["1 mark: underflow;"]
