"""Reject ambiguous credit scales and misleading printed chart axes."""

import json
from decimal import Decimal

import pytest

from Backend.Core import accounting_levels, board_profiles
from Backend.Core import level_of_response as levels
from Backend.Core.assessment_objectives import COMPUTER_SCIENCE_OBJECTIVES
from Backend.Core.vector_charts import chart_ticks, time_series_chart


@pytest.mark.parametrize("marks", [True, 1.0, 999])
def test_standalone_accounting_tariff_must_exist(marks):
    with pytest.raises(ValueError, match="canonical policy"):
        accounting_levels.validate_accounting_level_contract(
            {"scheme_mode": "levels", "marks": marks}, {}
        )


def test_level_policy_requires_exact_upper_bound():
    policy = next(iter(levels.registered_level_policies().values()))
    data = policy.model_dump()
    for update in (
        {"levels": []},
        {"maximum_mark": policy.maximum_mark - 1},
        {"maximum_mark": policy.maximum_mark + 1},
    ):
        with pytest.raises(ValueError):
            levels.BoardLevelPolicy.model_validate({**data, **update})
    with pytest.raises(ValueError, match="positive maximum"):
        levels.scale_level_policy(policy, True)


def test_policy_catalogue_cannot_silently_overwrite_identifiers(tmp_path):
    data = next(iter(levels.registered_level_policies().values())).model_dump(
        mode="json"
    )
    path = tmp_path / "rules.json"
    for version, reason in [(2, "schema"), (1, "unique")]:
        path.write_text(
            json.dumps({"schema_version": version, "policies": [data, data]})
        )
        with pytest.raises(ValueError, match=reason):
            levels.load_level_policies(path)


def test_profile_requires_its_own_identifier(tmp_path, monkeypatch):
    folder = tmp_path / "boards"
    monkeypatch.setattr(board_profiles, "PROFILE_ROOT", folder)
    assert board_profiles.board_profile_ids() == ()
    folder.mkdir()
    (folder / "example.json").write_text('{"schema_version":1,"id":"other"}')
    with pytest.raises(ValueError, match="invalid board profile"):
        board_profiles.board_profile("example")


@pytest.mark.parametrize(
    "command,prompt,allocation,expected",
    [
        ("draw", "Draw the logic circuit.", {"AO3": 2}, "design"),
        ("draw", "Draw the logic circuit.", {"AO2": 2}, "analyse"),
        ("complete", "Complete the transition diagram.", {}, "analyse"),
        ("justify", "Justify your choice.", {}, "judge"),
    ],
)
def test_computing_operation_depends_on_command_and_allocation(
    command, prompt, allocation, expected
):
    raw = {"prompt": prompt, "assessment_objectives": allocation}
    assert (
        COMPUTER_SCIENCE_OBJECTIVES.task_operation(raw, command, "written") == expected
    )


def test_axis_and_bar_values_must_agree():
    with pytest.raises(ValueError, match="reversed"):
        chart_ticks(Decimal(1), Decimal(0))
    with pytest.raises(ValueError, match="non-negative"):
        chart_ticks(Decimal(-1), Decimal(1), bars=True)
    with pytest.raises(ValueError, match="both bar series"):
        time_series_chart(
            "Index", ["a", "b"], [[1, 2], [2, 3]], height=128, bar_labels=(True,)
        )
