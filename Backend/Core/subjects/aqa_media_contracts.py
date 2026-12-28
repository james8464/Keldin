"""Recompute the fixed AQA media calculations from printed candidate data."""

import re
from decimal import Decimal
from typing import Any

AQA_SOUND_SIZE_SCOPE = "aqa-sound-size-v1"
AQA_NYQUIST_SCOPE = "aqa-nyquist-rate-v1"
AQA_BITMAP_SIZE_SCOPE = "aqa-bitmap-size-v1"
AQA_MEDIA_SCOPES = (AQA_SOUND_SIZE_SCOPE, AQA_NYQUIST_SCOPE, AQA_BITMAP_SIZE_SCOPE)

_SOUND_TASK = (
    "Calculate the size of the recording in mebibytes. "
    "Show your working and give your answer to two decimal places."
)
_BITMAP_TASK = (
    "Calculate the minimum uncompressed file size of the bitmap in mebibytes. "
    "Show your working and give the answer to two decimal places."
)
_NYQUIST_TASK = (
    r"Calculate the minimum sampling rate needed to record a sound whose highest "
    r"frequency is ([1-9][0-9]{0,5}) kHz, and justify your answer\."
)
_BITS_PER_MIB = 8 * 1024**2
AQA_ALIASING_SCOPE = "aqa-aliasing-v1"
AQA_SOUND_QUALITY_SCOPE = "aqa-sound-quality-v1"
AQA_COLOUR_DEPTH_SCOPE = "aqa-colour-depth-v1"

_MEDIA_EXPLANATIONS = {
    (
        "sound_sampling",
        "Explain what can happen if the sound is sampled below the Nyquist rate.",
    ): (
        AQA_ALIASING_SCOPE,
        [
            "Below Nyquist, distinct frequencies can give the same samples, producing a false lower-frequency result.",
            "Because the samples are ambiguous, the original waveform cannot be accurately recovered.",
        ],
        [
            "The samples can represent a false lower-frequency waveform, known as aliasing",
            "The original waveform cannot then be reconstructed accurately from those samples",
        ],
    ),
    (
        "sound_sampling",
        "Explain how increasing the sampling rate and increasing the sample resolution each affect both fidelity and uncompressed file size. Assume a fixed duration and channel count.",
    ): (
        AQA_SOUND_QUALITY_SCOPE,
        [
            "A higher rate measures the waveform more frequently, improving time detail but storing more samples.",
            "Greater resolution distinguishes more amplitude levels, reducing quantisation error but storing more bits per sample.",
        ],
        [
            "A higher sampling rate can capture higher frequencies because it measures the waveform more often",
            "Greater sample resolution reduces quantisation error by allowing more amplitude levels",
            "A higher sampling rate stores more samples per second, increasing file size",
            "Greater sample resolution stores more bits per sample, increasing file size",
        ],
    ),
    (
        "bitmap_storage",
        "Explain two effects of increasing the colour depth while keeping the dimensions unchanged: "
        "one on the range of colours and one on the uncompressed file size.",
    ): (
        AQA_COLOUR_DEPTH_SCOPE,
        [
            "Each extra bit doubles the number of possible colour codes.",
            "With the pixel count unchanged, increasing the number of bits per pixel increases the uncompressed size.",
        ],
        [
            "More bits per pixel allow more distinct colour values to be encoded, which can improve colour accuracy or reduce banding",
            "More bits are stored for every pixel, so the uncompressed file size increases",
        ],
    ),
}
_MEDIA_EXPLANATION_CREDIT = {
    scope: credit for scope, _, credit in _MEDIA_EXPLANATIONS.values()
}
AQA_MEDIA_EXPLANATION_SCOPES = frozenset(_MEDIA_EXPLANATION_CREDIT)


def media_explanation_matches(scope: str, points: list[str]) -> bool:
    return [point.strip().removesuffix(";") for point in points] == (
        _MEDIA_EXPLANATION_CREDIT.get(scope)
    )


def _quantities(source: Any, heading: str, units: dict[str, str]) -> dict[str, int]:
    if (
        not isinstance(source, dict)
        or source.get("kind") != "table"
        or source.get("headers") != [heading, "Value"]
        or not isinstance(source.get("rows"), list)
    ):
        raise ValueError("printed media calculation requires its quantity table")
    values = {}
    for row in source["rows"]:
        if not isinstance(row, list) or len(row) != 2:
            raise ValueError("invalid row in the printed media quantity table")
        label, value = row
        if not isinstance(label, str) or label in values or label not in units:
            raise ValueError("unrecognised quantity in the printed media table")
        match = re.fullmatch(r"([1-9][0-9]{0,8})" + re.escape(units[label]), str(value))
        if not match:
            raise ValueError("invalid value or unit in the printed media table")
        values[label] = int(match[1])
    if values.keys() != units.keys():
        raise ValueError("incomplete printed media quantity table")
    return values


def solve_media_contract(item: dict[str, Any]) -> dict[str, Any] | None:
    if item.get("subject") != "AQA Computer Science":
        return None
    kind, prompt, source = item.get("kind"), item.get("prompt"), item.get("stimulus")
    explanation = (
        _MEDIA_EXPLANATIONS.get((kind, prompt))
        if isinstance(kind, str) and isinstance(prompt, str)
        else None
    )
    if explanation is not None and not item.get("response_slots"):
        scope, explanation_steps, _ = explanation
        steps = explanation_steps.copy()
        return {
            "answer": " ".join(steps),
            "mark_points": steps,
            "steps": steps,
            "verified_scope": scope,
        }
    nyquist = re.fullmatch(_NYQUIST_TASK, str(prompt))
    if kind == "sound_sampling" and nyquist:
        scope = AQA_NYQUIST_SCOPE
        frequency = int(nyquist[1])
        values = {"frequency": frequency, "hertz": frequency * 2000}
        steps = [
            f"Identify the highest signal frequency, {frequency} kHz.",
            f"Double it for the Nyquist sampling rate, {2 * frequency} kHz.",
        ]
        answer = f"{values['hertz']} Hz"
    elif kind == "sound_sampling" and prompt == _SOUND_TASK:
        scope = AQA_SOUND_SIZE_SCOPE
        printed = _quantities(
            source,
            "Setting",
            {
                "Sampling rate": " Hz",
                "Duration": " seconds",
                "Sample resolution": " bits",
                "Channels": "",
            },
        )
        rate, seconds = printed["Sampling rate"], printed["Duration"]
        resolution, channels = printed["Sample resolution"], printed["Channels"]
        values = dict(
            rate=rate, seconds=seconds, resolution=resolution, channels=channels
        )
        values["bits"] = rate * seconds * resolution * channels
        steps = [
            f"Multiply {rate} samples per second by {seconds} seconds, {resolution} bits per sample and {channels} channels.",
            f"Convert {values['bits']} bits to bytes, then divide by 1024 squared for MiB.",
        ]
        answer = f"{Decimal(values['bits']) / _BITS_PER_MIB:.2f} MiB"
    elif kind == "bitmap_storage" and prompt == _BITMAP_TASK:
        scope = AQA_BITMAP_SIZE_SCOPE
        printed = _quantities(
            source,
            "Property",
            {
                "Width": " pixels",
                "Height": " pixels",
                "Colour depth": " bits per pixel",
            },
        )
        width, height, depth = (
            printed["Width"],
            printed["Height"],
            printed["Colour depth"],
        )
        pixels = width * height
        values = dict(
            width=width, height=height, depth=depth, pixels=pixels, bits=pixels * depth
        )
        steps = [
            f"Multiply width {width} by height {height} to find {pixels} pixels.",
            f"Multiply {pixels} pixels by {depth} bits per pixel.",
            f"Convert {values['bits']} bits to bytes, then divide by 1024 squared.",
            "Round the size in mebibytes to two decimal places.",
        ]
        answer = f"{Decimal(values['bits']) / _BITS_PER_MIB:.2f} MiB"
    else:
        return None
    if item.get("response_slots") != ["result"]:
        raise ValueError("printed media calculation requires a single result slot")
    return {
        "answer": {"result": answer},
        "mark_points": {"result": answer},
        "steps": steps,
        "numeric_results": values,
        "verified_scope": scope,
    }


def media_credit_matches(
    scope: str, values: dict[str, float], points: list[str], closed: Any
) -> bool:
    if scope not in AQA_MEDIA_SCOPES:
        return False
    data = {field: int(value) for field, value in values.items()}
    if scope == AQA_NYQUIST_SCOPE:
        exact = rounded = Decimal(data["hertz"])
        unit = "Hz"
        expected = [
            f"{2 * data['frequency']} kHz / {data['hertz']:,} Hz".replace(",", " "),
            "The Nyquist theorem requires a sampling rate of at least twice the highest frequency in the signal",
        ]
    else:
        exact = Decimal(data["bits"]) / _BITS_PER_MIB
        rounded = round(exact, 2)
        unit = "MiB"
        if scope == AQA_SOUND_SIZE_SCOPE:
            expected = [
                "File size = {rate} × {seconds} × {resolution} × {channels} bits".format(
                    **data
                ),
                f"Divide the bit count by 8 to get bytes. Divide the byte count by 1,048,576 (1024 squared) to get {exact} MiB before rounding",
                f"Final answer = {rounded:.2f} MiB",
            ]
        else:
            expected = [
                "Number of pixels = {width} x {height}".format(**data),
                "Number of pixels = {pixels}".format(**data),
                "File size in bits = {pixels} x {depth}".format(**data),
                "File size in bits = {bits}".format(**data),
                "Convert bits to bytes and then divide by 1024 squared to obtain MiB",
                f"Minimum uncompressed size = {rounded:.2f} MiB",
            ]
    if [point.strip().removesuffix(";") for point in points] != expected:
        return False
    if not isinstance(closed, dict) or set(closed) != {"result"}:
        return False
    alternatives = closed["result"]
    if not isinstance(alternatives, list) or not alternatives:
        return False
    for answer in alternatives:
        if not isinstance(answer, str):
            return False
        match = re.fullmatch(
            r"(\d+(?: \d{3})*(?:\.\d+)?)\s*(MiB|kHz|Hz)?", answer.strip()
        )
        if not match:
            return False
        value = Decimal(match[1].replace(" ", ""))
        if unit == "Hz" and match[2] == "kHz":
            value *= 1000
        elif match[2] not in (unit, None):
            return False
        if unit == "MiB" and match[1] != f"{rounded:.2f}":
            return False
        if value not in (exact, rounded):
            return False
    return True
