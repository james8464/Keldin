"""Shared direction for the question, credit and supply-curve drawing."""

from enum import StrEnum


class MarginalCostChange(StrEnum):
    RISE = "rise"
    FALL = "fall"

    @property
    def supply_offset_sign(self) -> int:
        return -1 if self is MarginalCostChange.RISE else 1

    @property
    def supply_direction(self) -> str:
        return "left" if self is MarginalCostChange.RISE else "right"

    @property
    def equilibrium_changes(self) -> tuple[str, str]:
        return (
            ("higher", "lower")
            if self is MarginalCostChange.RISE
            else ("lower", "higher")
        )
