"""Synthetic regression cases for French draft and review replay."""

import json
from hashlib import sha256

import pytest

from Backend.Core.france import (
    expanded_pipeline,
    extended_pipeline,
    llm_pipeline,
    synthesized_authoring,
    teacher_review,
)
from tests.test_french_llm_pipeline import Client, generate, raw_exercise


@pytest.mark.parametrize(
    ("filename", "catalogues"),
    [
        ("expression_exercise.py", (synthesized_authoring.catalogue_digest,)),
        (
            "round_robin_exercise.py",
            (extended_pipeline._catalogue, expanded_pipeline._catalogue),
        ),
    ],
)
def test_exercise_source_changes_still_invalidate_catalogues(
    monkeypatch, filename, catalogues
):
    from pathlib import Path

    before = [catalogue() for catalogue in catalogues]
    read = Path.read_bytes

    def changed_source(path):
        contents = read(path)
        return (
            contents + b"\n# changed exercise source\n"
            if path.name == filename
            else contents
        )

    monkeypatch.setattr(Path, "read_bytes", changed_source)
    for original, catalogue in zip(before, catalogues, strict=True):
        assert original != catalogue()


@pytest.mark.parametrize(
    ("issue", "message"), [("duplicate", "répétée"), ("echo", "répète l’énoncé")]
)
def test_replay_rejects_repeated_author_text(issue, message):
    raw = raw_exercise()
    first, second = raw["questions"][:2]
    if issue == "duplicate":
        second["prompt"] = first["prompt"]
    else:
        first["answer"] = "   " + first["prompt"].upper()
    with pytest.raises(llm_pipeline.ContentContractError, match=message):
        llm_pipeline._read_author_response(
            raw,
            "1",
            large_print=False,
            schema_policy=llm_pipeline.AUTHORING_SCHEMA_POLICY,
        )


@pytest.mark.parametrize("field", ["checks", "warnings", "references", "minutes"])
def test_replay_distinguishes_nested_numbers_from_flags(tmp_path, field):
    def with_trace(raw):
        raw["questions"][0].update(
            prompt="Donner x dans ce programme.\n```python\nx = 2 + 3\n```",
            answer="La valeur de x est 5.",
            estimated_minutes=11,
            verification={
                "kind": "python_trace",
                "code": "x = 2 + 3",
                "variable": "x",
                "expected": 5,
            },
        )

    package = generate(tmp_path, Client(mutate=with_trace))
    if field == "checks":
        assert package[field][0]["passed"] is True
        package[field][0]["passed"] = 1
    elif field == "warnings":
        warning = next(
            item for item in package[field] if item.get("code") == "indicative_time_sum"
        )
        warning["question_estimated_minutes"] = float(
            warning["question_estimated_minutes"]
        )
    elif field == "references":
        package[field][0] = dict(
            package[field][0], page=float(package[field][0]["page"])
        )
    else:
        package[field] = float(package[field])
    package["identity"]["content_sha256"] = llm_pipeline._digest(
        {key: value for key, value in package.items() if key != "identity"}
    )
    with pytest.raises(ValueError):
        llm_pipeline.validate_package(package)


@pytest.fixture
def review(tmp_path):
    artifact = tmp_path / "sample.bin"
    artifact.write_bytes(b"synthetic test")
    manifest = tmp_path / "manifest.json"
    entry = {"file": artifact.name, "sha256": sha256(artifact.read_bytes()).hexdigest()}
    manifest.write_text(json.dumps({"artifacts": {"fixture": entry}}))
    record = teacher_review.record_review(
        manifest,
        reviewer="Synthetic reviewer",
        decision="revise",
        scores=dict.fromkeys(teacher_review.RUBRIC, 3),
        notes="Synthetic data only",
    )
    return manifest, record


@pytest.mark.parametrize(
    "updates",
    [
        {"schema_version": True},
        {"schema_version": 1.0},
        {"scores": []},
        {"decision": []},
        {"credential_status": "verified"},
        {"reviewer": "different"},
    ],
)
def test_invalid_attestation_is_stale(review, updates):
    manifest, record = review
    assert teacher_review.review_status(manifest, record | updates) == "stale"


@pytest.mark.parametrize(
    "data",
    ["[]", "null", "{}", '{"artifacts":{"x":null}}', '{"artifacts":{},"artifacts":{}}'],
)
def test_invalid_manifest_is_stale(review, data):
    manifest, record = review
    manifest.write_text(data)
    assert teacher_review.review_status(manifest, record) == "stale"


def test_review_uses_one_manifest_snapshot(review, monkeypatch):
    manifest, record = review
    read = type(manifest).read_bytes
    count = 0

    def counted(path):
        nonlocal count
        if path == manifest:
            count += 1
        return read(path)

    monkeypatch.setattr(type(manifest), "read_bytes", counted)
    assert teacher_review.review_status(manifest, record) == "revise"
    assert count == 1


def test_concurrent_review_is_never_replaced(review, monkeypatch):
    manifest, record = review
    link = teacher_review.os.link

    def concurrent_save(source, destination):
        destination.write_text('{"other":"review"}')
        link(source, destination)

    monkeypatch.setattr(teacher_review.os, "link", concurrent_save)
    with pytest.raises(ValueError):
        teacher_review._write_record(manifest, record)
    (destination,) = manifest.parent.glob("teacher-review-*.json")
    assert destination.read_text() == '{"other":"review"}'
    assert not list(manifest.parent.glob(".teacher-review-*"))
