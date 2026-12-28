"""Check type-sensitive generated values and unambiguous paper history."""

from types import SimpleNamespace

import pytest

from Backend.Core import assessment_quality as quality
from Backend.Core.assessment_contracts import (
    AssessmentContract,
    GeneratedNumericField,
    GraphContract,
    NumericRole,
    NumericValueContract,
    contract_for_question,
)


def contract(**fields):
    return AssessmentContract(
        item_id="one", marks=1, assessment_objectives={"AO1": 1}, **fields
    )


@pytest.mark.parametrize("axis", ["x", "y"])
@pytest.mark.parametrize("end", [2, 3])
def test_axes_require_positive_extent(axis, end):
    with pytest.raises(ValueError, match=f"graph {axis}"):
        GraphContract(**{axis + "_min": 3, axis + "_max": end})
    assert GraphContract(x_min=0, x_max=2, y_min=-3, y_max=3).x_max == 2


def test_field_requires_closed_interval():
    with pytest.raises(ValueError, match="minimum must"):
        GeneratedNumericField(name="units", minimum=4, maximum=3)


@pytest.mark.parametrize("value", [False, True, "1"])
def test_numeric_fields_never_accept_implicit_conversion(value):
    c = contract(
        generated_numeric_fields=[
            GeneratedNumericField(name="units", minimum=0, maximum=2)
        ]
    )
    with pytest.raises(ValueError, match="units"):
        quality.validate_candidate_contract(
            "How many?", "How many?", c, generated_values={"units": value}
        )


@pytest.mark.parametrize(
    "fields,reason",
    [
        ({"evidence": [{"id": "s", "text": "A"}, {"id": "s", "text": "B"}]}, "unique"),
        ({"evidence": [{"id": "s", "text": "A"}]}, "allowed evidence"),
        (
            {
                "generated_numeric_fields": [{"name": "n", "minimum": 0, "maximum": 1}]
                * 2
            },
            "unique",
        ),
        ({"common_errors": [" "]}, "empty values"),
    ],
)
def test_rejects_ambiguous_metadata(fields, reason):
    with pytest.raises(ValueError, match=reason):
        contract(**fields)


def legacy(context):
    return SimpleNamespace(
        rule_id="one",
        marks=1,
        assessment_objectives={"AO1": 1},
        authoring_context=context,
        prompt="Read line 5 of Figure 2. [1 mark]",
    )


@pytest.mark.parametrize(
    "context",
    [
        [],
        {"assessment_contract": []},
        {"common_errors": "not a list"},
        {"allow_additional_numeric_values": "false"},
        {"allow_additional_numeric_values": 1},
    ],
)
def test_legacy_metadata_does_not_coerce_ambiguous_values(context):
    with pytest.raises(ValueError):
        contract_for_question(legacy(context))


def test_code_and_mark_labels_do_not_count_as_data():
    c = contract_for_question(legacy({}))
    assert [v.role for v in c.numeric_values] == [
        NumericRole.CODE_LINE_LABEL,
        NumericRole.DISPLAY_LABEL,
        NumericRole.MARK,
    ]


def test_numeric_order_and_precision_survive_rewording():
    c = contract(
        numeric_values=[
            NumericValueContract(text=v, ordered=True) for v in ("25", "90")
        ]
    )
    original = "Use 25 then 90 to three significant figures."
    quality.validate_candidate_contract(
        original, "From 25 to 90, give three significant figures.", c
    )
    with pytest.raises(ValueError, match="ordered"):
        quality.validate_candidate_contract(
            original, "From 90 to 25, give three significant figures.", c
        )
    with pytest.raises(ValueError, match="precision"):
        quality.validate_candidate_contract(
            original, original.replace("significant figures", "decimal places"), c
        )
    with pytest.raises(ValueError):
        NumericValueContract(text="1", ordered="false")


@pytest.mark.parametrize("historical", [True, False])
@pytest.mark.parametrize(
    "raw",
    [
        '{"schema_version":1,"schema_version":1}',
        '{"schema_version":true}',
        '{"schema_version":1,"score":1e600}',
    ],
)
def test_package_fields_have_one_finite_interpretation(tmp_path, historical, raw):
    p = tmp_path / "paper.json"
    p.write_text(raw)
    with pytest.raises(ValueError):
        quality._load_package(p, historical=historical)


def test_growing_history_is_rejected(tmp_path, monkeypatch):
    p = tmp_path / "paper.json"
    p.write_text('{"schema_version":1}')
    stat = p.stat()
    monkeypatch.setattr(
        quality.os,
        "fstat",
        lambda fd: SimpleNamespace(st_mode=stat.st_mode, st_size=stat.st_size - 1),
    )
    with pytest.raises(ValueError, match="changed"):
        quality._load_package(p, historical=True)


def test_comparison_budget_and_empty_entries(monkeypatch):
    with pytest.raises(ValueError, match="nonempty"):
        quality._items({"items": []})
    monkeypatch.setattr(quality, "_MAX_HISTORY_PROMPT_CHARS", 5)
    item = {"id": "1", "subject": "A", "paper": "2", "prompt": "Define price."}
    with pytest.raises(ValueError, match="budget"):
        quality._normalised_historical_items({"items": [item]})


def test_similarity_replacement_updates_the_index():
    index = quality.ItemSimilarityIndex(threshold=0.9, context="paper")
    text = "Describe the costs of international trade."
    index.admit({"one": text})
    index.admit({"one": "Calculate the amount of tax."})
    index.admit({"two": text})
    with pytest.raises(ValueError):
        index.admit({"three": text})


def test_unit_suffix_cannot_consume_the_first_letter_of_a_word():
    assert quality.numeric_tokens("£4m, 5 bn, 6 marks, 7 months and 8%") == (
        "£4m",
        "5 bn",
        "6",
        "7",
        "8%",
    )
    question = legacy({})
    quality.validate_candidate_contract(
        question.prompt, question.prompt, contract_for_question(question)
    )
