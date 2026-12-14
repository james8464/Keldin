# Shared reference snippets used by the renderer and publication integrity gate.

from __future__ import annotations

import keyword

PAPER1_PROGRAM_CHECKS = {
    4: (
        (
            "Five recorded durations for X in seconds: 1, 2, 1, 2, 4. For Y: 2, 2, 3, 4, 4.",
            "The means are 2 s and 3 s. X is faster in this run.",
        ),
        (
            "X takes 1, 3, 2, 2, 2 seconds. Y takes 2 seconds on each trial.",
            "Both means are 2 s. Report a tie regardless of individual trial results.",
        ),
    ),
    9: (
        (
            "A listed category in lower case with surrounding spaces, and the text 100.",
            "True. The upper endpoint is included.",
        ),
        (
            "A listed category with the text 101, then with the text 4.5.",
            "False in both cases. One value is too large and the other is not an integer.",
        ),
        (
            "A category absent from CATEGORIES with the text 42.",
            "False even though the number is valid.",
        ),
    ),
    10: (
        (
            "Pass the text representation of THRESHOLD minus one.",
            "Return the converted integer unchanged.",
        ),
        (
            "Pass the text representation of THRESHOLD.",
            "Return THRESHOLD multiplied by MULTIPLIER. Equality triggers the adjustment.",
        ),
        (
            "Use None, then the text twelve.",
            "Return None on each call without an exception.",
        ),
    ),
    11: (
        (
            "Start with identifier 8, the first listed category and value 35. Enter 8, the second category and 42.",
            "No record is appended. The original object and list order are unchanged.",
        ),
        (
            "Repeat with a new identifier 9, the second category in lower case and value 0.",
            "Append one record with integer identifier 9, the stored category name and integer value 0.",
        ),
        (
            "Enter a new identifier with a listed category and value 101.",
            "Leave the list unchanged. No partially created record is stored.",
        ),
    ),
    12: (
        (
            "Label three categories A, B and C in alphabetical order. A has records 1 and 2 worth 5 and 7. B has record 3 worth 12. C is empty.",
            "A and B both total 12. Show A before B with leaders 2 and 3 respectively. Show C with total 0 and no leader.",
        ),
        (
            "A has one record at THRESHOLD. B has one record one unit below THRESHOLD. C is empty.",
            "A leads with THRESHOLD multiplied by MULTIPLIER. B retains its raw value. C still appears.",
        ),
    ),
}


def paper1_reference_code(
    question_number: int, *, record_name: str = "Observation"
) -> str:
    if not record_name.isidentifier() or keyword.iskeyword(record_name):
        raise ValueError("Reference solution requires a valid record class name")
    examples = {
        4: """def timed(function, values, trials=5):
    results = []
    for _ in range(trials):
        data = values.copy()
        started = timer()
        function(data)
        results.append(timer() - started)
    return sum(results) / len(results)

def compare(n):
    values = make_data(n)
    mean_x = timed(run_X, values)
    mean_y = timed(run_Y, values)
    faster = "X" if mean_x < mean_y else "Y"
    if mean_x == mean_y:
        faster = "tie"
    print(faster, mean_x, mean_y)

compare(int(input("Input size: ")))""",
        9: """def valid_entry(category, value_text):
    category = category.strip().upper()
    if category not in CATEGORIES:
        return False
    try:
        value = int(value_text)
    except (ValueError, TypeError):
        return False
    return 0 <= value <= 100""",
        10: """def parse_adjusted_value(raw_value):
    try:
        value = int(raw_value)
    except (ValueError, TypeError):
        return None
    if value >= THRESHOLD:
        return value * MULTIPLIER
    return value""",
        11: f"""def add_record(records):
    try:
        identifier = int(input(\"Identifier: \"))
        if any(item.identifier == identifier for item in records):
            print(\"Identifier already used\")
            return
        category = input(\"Category: \").strip().upper()
        if category not in CATEGORIES:
            print(\"Invalid category\")
            return
        value = int(input(\"Value: \"))
        if not 0 <= value <= 100:
            print(\"Value out of range\")
            return
    except ValueError:
        print(\"A whole number is required\")
        return
    records.append({record_name}(identifier, category, value))""",
        12: """def print_report(records):
    totals = {category: 0 for category in CATEGORIES}
    best = {category: None for category in CATEGORIES}
    best_values = {}
    for record in records:
        value = adjusted_value(record)
        category = record.category
        totals[category] += value
        if best[category] is None or value > best_values[category]:
            best[category] = record
            best_values[category] = value
    ordered = sorted(totals, key=lambda name: (-totals[name], name))
    for category in ordered:
        leader = best[category]
        print(category, totals[category], leader.identifier if leader else "-")

# A descending numeric key and ascending category key implement
# the required deterministic tie break.""",
    }
    return examples[question_number]
