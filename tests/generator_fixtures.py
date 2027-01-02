"""Shared expectations for generator tests at untyped JSON and model boundaries."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TypedDict

import pytest
from pypdf import PdfReader

from Backend.Core.candidate_identity import DifficultyCandidateProjection
from tests.support.fixtures import OfflineAssessmentClient as OfflineClient
from tests.support.fixtures import required

__all__ = [
    "DifficultyInputs",
    "DifficultyRequest",
    "OfflineClient",
    "SavedDifficulty",
    "assert_a4_pages",
    "json_array",
    "json_object",
    "match_required",
    "pdf_page_count",
    "required",
]


class SavedDifficulty(TypedDict):
    item_id: str
    target: object
    candidate: DifficultyCandidateProjection


class DifficultyInputs(SavedDifficulty):
    subject: str
    specification: object


class DifficultyRequest(DifficultyInputs):
    canonical_solution: object


def match_required(pattern: str, text: str) -> re.Match[str]:
    result = re.search(pattern, text)
    assert result is not None, pattern
    return result


def json_object(value: object) -> dict:
    assert isinstance(value, dict)
    return value


def json_array(value: object) -> list:
    assert isinstance(value, list)
    return value


def assert_a4_pages(path: Path) -> None:
    pages = PdfReader(path).pages
    assert pages
    for index, page in enumerate(pages, start=1):
        size = float(page.cropbox.width), float(page.cropbox.height)
        assert size == pytest.approx((595.32, 841.92), abs=0.005), (path, index)


def pdf_page_count(path: Path) -> int:
    return len(PdfReader(path).pages)
