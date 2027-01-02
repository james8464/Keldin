"""Qualification-specific labels must be checked throughout persisted paper data."""

import pytest

from Backend.Core.assessment_objectives import (
    ACCOUNTING_OBJECTIVES,
    COMPUTER_SCIENCE_OBJECTIVES,
    GENERAL_OBJECTIVES,
)


@pytest.mark.parametrize("policy", [ACCOUNTING_OBJECTIVES, COMPUTER_SCIENCE_OBJECTIVES])
def test_labels_use_case_insensitive_word_boundaries_in_nested_model_text(policy):
    class Paper:
        def model_dump(self, *, mode):
            assert mode == "json"
            return {"sections": [("AO1 ao2 Ao3", "xAO4 AO4b _AO4", "aO7, AO4 ao7")]}

    policy.validate({"sections": [("AO1 ao2 Ao3", "xAO4 AO4b _AO4")]})
    with pytest.raises(ValueError) as error:
        policy.validate(Paper())
    assert str(error.value) == "unsupported assessment objective: ['AO4', 'AO7']"


def test_objective_map_keys_stay_case_sensitive_and_generic_policy_remains_permissive():
    value = {"questions": [{"assessment_objectives": {"AO1": 1, "ao2": 2}}]}
    GENERAL_OBJECTIVES.validate(value)
    with pytest.raises(ValueError, match="ao2"):
        ACCOUNTING_OBJECTIVES.validate(value)
