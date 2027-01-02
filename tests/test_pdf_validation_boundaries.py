"""Release metadata and geometric reading-order regression tests."""

from itertools import combinations
from pathlib import Path
from random import Random
from unittest.mock import Mock

import pytest
from reportlab.pdfgen import canvas

from Backend.Core.pdf_validation import (
    _block_inversions,
    _reading_order_score,
    validate_pdf_for_release,
)


def _paper(path: Path, field: str, value: str) -> None:
    fields = {"title": "Economics paper", "author": "Keldin", "subject": "Economics"}
    fields[field] = value
    paper = canvas.Canvas(str(path))
    paper.setTitle(fields["title"])
    paper.setAuthor(fields["author"])
    paper.setSubject(fields["subject"])
    paper.drawString(56, 600, "Section A. Answer all questions.")
    paper.save()


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("title", "  \t "),
        ("title", " Untitled "),
        ("title", " UNSPECIFIED\n"),
        ("author", " \t"),
        ("author", "\nAnonyMous  "),
        ("author", "  unspecified  "),
        ("subject", "   "),
        ("subject", "  Unspecified "),
    ],
)
def test_metadata_padding_cannot_hide_missing_fields(
    tmp_path: Path, field: str, value: str
) -> None:
    path = tmp_path / "paper.pdf"
    _paper(path, field, value)
    with pytest.raises(ValueError, match="metadata"):
        validate_pdf_for_release(path, subject="test", role="question_paper")


def test_blank_title_is_invalid_even_without_role(tmp_path: Path) -> None:
    path = tmp_path / "paper.pdf"
    _paper(path, "title", "  ")
    with pytest.raises(ValueError, match="title metadata"):
        validate_pdf_for_release(path, subject="test")


def test_validation_reports_original_metadata(tmp_path: Path) -> None:
    path = tmp_path / "paper.pdf"
    _paper(path, "title", "  Untitled work by an artist  ")
    result = validate_pdf_for_release(path, subject="test", role="question_paper")
    assert result["metadata_title"] == "  Untitled work by an artist  "


def _score(origins: list[tuple[int, int]]) -> float:
    page = Mock()
    page.get_text.return_value = [(x, y, x + 1, y + 1, "word") for y, x in origins] + [
        (0, 0, 1, 1, "  ")
    ]
    score = _reading_order_score(page)
    page.get_text.assert_called_once_with("blocks", sort=False)
    return score


def test_geometric_score_matches_pairwise_reference() -> None:
    random = Random(412)
    for size in range(65):
        for _ in range(5):
            # Intentionally include ties in both coordinates and duplicate blocks.
            origins = [
                (random.randrange(-4, 4), random.randrange(5)) for _ in range(size)
            ]
            inversions = sum(left > right for left, right in combinations(origins, 2))
            pairs = size * (size - 1) // 2
            expected = round(1 - inversions / pairs, 4) if pairs else 1.0
            assert _score(origins) == expected


def test_geometric_score_handles_large_reversed_stream() -> None:
    assert _score([(y, 0) for y in reversed(range(20_000))]) == 0.0


@pytest.mark.parametrize("index", [-1, 1])
def test_inversion_count_rejects_invalid_stream_index(index: int) -> None:
    with pytest.raises(ValueError, match="block index"):
        _block_inversions([index])
