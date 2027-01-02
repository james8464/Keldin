"""Lock pre-migration replay IDs while keeping future source drift detectable."""

from pathlib import Path

import pytest

from Backend.Core.france import (
    database_case_authoring,
    expanded_pipeline,
    extended_pipeline,
    synthesized_authoring,
    system_case_authoring,
    tree_case_authoring,
)


@pytest.mark.parametrize(
    ("catalogue", "historical_id"),
    [
        (
            database_case_authoring.catalogue_digest,
            "cc385af1b835a01e321fbaf3ce801a368ea928eb5adfc52fe04b5cf4946d9b12",
        ),
        (
            tree_case_authoring.catalogue_digest,
            "6a0647571c949cf1b0cc00699edd248b2b6ffc90553d4e2de04b3b3b71809e2b",
        ),
        (
            system_case_authoring.catalogue_digest,
            "cb14a68f64fb0db3e3182ff6b08bc322da7319350aa374e6b4e7af593da7b7d6",
        ),
        (
            synthesized_authoring.catalogue_digest,
            "f1714e76941027540c7f9ac0286c2d7f8c61be13926387766b2cac2b3960956a",
        ),
        (
            extended_pipeline._catalogue,
            "d496680e9e2c3e6d06bf12b6371d7583d1a77f2300023dcdb1757a7ef8876334",
        ),
        (
            expanded_pipeline._catalogue,
            "a5576a27d5902a45490007c04e8d33f4a1ce851907bee2c8effa2b4b2d8ad986",
        ),
    ],
)
def test_retained_catalogue_ids_are_bound_to_source(
    catalogue, historical_id, monkeypatch
):
    assert catalogue() == historical_id
    read = Path.read_bytes

    def changed_source(path):
        data = read(path)
        if path.name == catalogue.__module__.split(".")[-1] + ".py":
            return data + b"\n# source revision\n"
        return data

    monkeypatch.setattr(Path, "read_bytes", changed_source)
    assert catalogue() != historical_id
