"""The finding shared by family repair hooks and the whole-paper reviewer."""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MAX_PAPER_REVIEW_PAYLOAD_BYTES = 12_000


@dataclass(frozen=True)
class BoundedStagedReview:
    payload_bytes: int
    numbered_references: bool = False
    compact_owner_ids: bool = False
    verify_same_item_findings: bool = False
    verify_cross_item_findings: bool = False

    def __post_init__(self) -> None:
        if (
            type(self.payload_bytes) is not int
            or not 1 <= self.payload_bytes <= MAX_PAPER_REVIEW_PAYLOAD_BYTES
        ):
            raise ValueError("invalid staged paper review payload budget")


FindingKind = Literal[
    "answer_leakage",
    "self_answer_leakage",
    "duplicate_demand",
    "contradiction",
    "credit_mismatch",
]


class PaperFinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    kind: FindingKind
    target_id: str = Field(min_length=1, max_length=80)
    peer_id: str = Field(min_length=1, max_length=80)
    target_quote: str = Field(min_length=4, max_length=240)
    peer_quote: str = Field(min_length=4, max_length=240)
    reason: str = Field(min_length=4, max_length=320)
