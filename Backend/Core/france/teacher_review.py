# Self-attested human reviews whose hashes identify the reviewed content.
#
# The hashes do not verify reviewer credentials.

import json
import os
import tempfile
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from Backend.Core.france.pipeline import digest
from Backend.Core.france.source_identity import file_sha256

RUBRIC = frozenset(
    {
        "correctness",
        "curriculum",
        "language",
        "difficulty",
        "timing",
        "marking",
        "layout",
        "originality",
    }
)


def _unique_fields(pairs: list[tuple[str, object]]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate field in review data")
    return result


def artifact_identity(manifest: Path) -> dict:
    snapshot = manifest.read_bytes()
    document = json.loads(snapshot.decode("utf-8"), object_pairs_hook=_unique_fields)
    if not isinstance(document, dict):
        raise ValueError("Manifest must contain an object")
    artifacts = document.get("artifacts")
    if not isinstance(artifacts, dict) or not artifacts:
        raise ValueError("Manifest has no artifacts")
    for entry in artifacts.values():
        if not isinstance(entry, dict):
            raise ValueError("Invalid artifact entry")
        name = entry.get("file")
        if not isinstance(name, str) or Path(name).name != name or name in {".", ".."}:
            raise ValueError("Unsafe artifact path")
        path = manifest.parent / name
        if path.is_symlink() or not path.is_file():
            raise ValueError("Artifact missing or redirected")
        if file_sha256(path) != entry.get("sha256"):
            raise ValueError("Artifact hash changed")
    return {
        "manifest_sha256": sha256(snapshot).hexdigest(),
        "artifacts": artifacts,
    }


def _review_id(reviewer: str, decision: str, scores: dict, notes: str) -> str:
    if (
        not isinstance(reviewer, str)
        or not reviewer.strip()
        or not isinstance(decision, str)
        or decision not in {"approved", "revise", "rejected"}
    ):
        raise ValueError("Named human reviewer and explicit decision required")
    if (
        not isinstance(scores, dict)
        or set(scores) != RUBRIC
        or any(
            type(value) is not int or not 1 <= value <= 4 for value in scores.values()
        )
    ):
        raise ValueError("Complete rubric scores from 1 to 4 required")
    if decision == "approved" and (
        min(scores.values()) < 3 or scores["correctness"] != 4 or scores["marking"] != 4
    ):
        raise ValueError("Unresolved correctness or marking issues prevent approval")
    if not isinstance(notes, str) or not notes.strip():
        raise ValueError("Human review notes required")
    return digest([reviewer.strip(), decision, scores, notes])


def record_review(
    manifest: Path, *, reviewer: str, decision: str, scores: dict, notes: str
) -> dict:
    record_id = _review_id(reviewer, decision, scores, notes)
    return {
        "schema_version": 1,
        "identity": artifact_identity(manifest),
        "reviewer": reviewer.strip(),
        "credential_status": "self_attested_not_verified",
        "decision": decision,
        "scores": dict(scores),
        "notes": notes,
        "created_at": datetime.now(UTC).isoformat(),
        "record_id": record_id,
    }


def review_status(manifest: Path, record: dict) -> str:
    try:
        if (
            not isinstance(record, dict)
            or type(record.get("schema_version")) is not int
            or record["schema_version"] != 1
            or record.get("credential_status") != "self_attested_not_verified"
        ):
            return "stale"
        # Reapply substantive gates before reading potentially large artifacts.
        expected_id = _review_id(
            record["reviewer"], record["decision"], record["scores"], record["notes"]
        )
        if expected_id != record.get("record_id") or record.get(
            "identity"
        ) != artifact_identity(manifest):
            return "stale"
        return record["decision"]
    except (ValueError, OSError, KeyError, TypeError, RecursionError):
        return "stale"


def _existing_review(destination: Path, record: dict) -> Path:
    if destination.is_symlink() or not destination.is_file():
        raise ValueError("Un enregistrement différent utilise déjà cet identifiant")
    existing = json.loads(
        destination.read_text(encoding="utf-8"), object_pairs_hook=_unique_fields
    )
    if not isinstance(existing, dict) or existing.keys() != record.keys():
        raise ValueError("Un enregistrement différent utilise déjà cet identifiant")
    # A retry preserves the first timestamp and every original byte. Compare
    # JSON, not Python equality: true/1 and 3.0/3 are different records.
    comparable = [
        json.dumps(
            {key: value for key, value in candidate.items() if key != "created_at"},
            ensure_ascii=False,
            sort_keys=True,
        )
        for candidate in (existing, record)
    ]
    if comparable[0] != comparable[1]:
        raise ValueError("Un enregistrement différent utilise déjà cet identifiant")
    return destination


def _write_record(manifest: Path, record: dict) -> Path:
    destination = manifest.parent / f"teacher-review-{record['record_id'][:12]}.json"
    rendered = json.dumps(record, ensure_ascii=False, indent=2) + "\n"
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=".teacher-review-", suffix=".json", dir=manifest.parent
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(rendered)
            stream.flush()
            os.fsync(stream.fileno())
        # Exclusive publication keeps a concurrent review immutable.
        try:
            os.link(temporary, destination)
        except FileExistsError:
            return _existing_review(destination, record)
    finally:
        temporary.unlink(missing_ok=True)
    return destination


def handle_record_review(args) -> int:
    from Backend.Core.events import emit

    try:
        scores = json.loads(args.scores_json, object_pairs_hook=_unique_fields)
        if not isinstance(scores, dict):
            raise ValueError("La grille de relecture doit être un objet JSON")
        record = record_review(
            args.manifest,
            reviewer=args.reviewer,
            decision=args.decision,
            scores=scores,
            notes=args.notes,
        )
        destination = _write_record(args.manifest, record)
        emit("file", role="teacher_review", path=str(destination))
        emit(
            "done",
            message=(
                "Relecture enregistrée et liée aux empreintes des documents. "
                "Toute modification la rend caduque."
            ),
        )
        return 0
    except Exception as error:
        emit("error", message=str(error), code="french_review_failed")
        return 1
