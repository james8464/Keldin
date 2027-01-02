# Persist accepted items with the blueprint identity needed to resume them safely.

from __future__ import annotations

import errno
import fcntl
import hashlib
import json
import os
import stat
import tempfile
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager, suppress
from copy import deepcopy
from pathlib import Path
from threading import RLock
from typing import Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from Backend.Core.exam_blueprints import GeneratedQuestion
from Backend.Core.json_io import decode_evidence

MAX_CHECKPOINT_BYTES = 32 * 1024 * 1024


class DeferredCheckpoints:
    """A worker's private changes, persisted only after caller acceptance."""

    def __init__(self, source: AssessmentCheckpointStore) -> None:
        self.source = source
        self.changes: dict[str, dict[str, Any] | None] = {}

    def load_payload(self, key: str) -> dict[str, Any] | None:
        if key in self.changes:
            return deepcopy(self.changes[key])
        return self.source.load_payload(key)

    def load_item(self, key: str) -> GeneratedQuestion | None:
        return _decode_question(key, self.load_payload(key))

    def save_item(self, key: str, question: GeneratedQuestion) -> None:
        self.save_payload(key, question.model_dump(mode="json"))

    def save_payload(self, key: str, payload: Mapping[str, Any]) -> None:
        self.changes[key] = deepcopy(dict(payload))

    def discard_item(self, key: str) -> None:
        self.changes[key] = None

    def commit(self) -> None:
        for key, payload in self.changes.items():
            if payload is None:
                self.source.discard_item(key)
            else:
                self.source.save_payload(key, payload)
        self.changes.clear()

    def commit_item(self, key: str) -> None:
        if key not in self.changes:
            return
        payload = self.changes[key]
        if payload is None:
            self.source.discard_item(key)
        else:
            self.source.save_payload(key, payload)
        # A failed write must leave this entry available for retry.
        del self.changes[key]


class CheckpointMismatch(ValueError):
    pass


class CheckpointCorrupt(ValueError):
    pass


def _require_exact_choice_key(key: str, raw: Mapping[str, Any]) -> None:
    choice_key = raw.get("correct_choice")
    if choice_key is not None and type(choice_key) is not int:
        raise CheckpointCorrupt(f"checkpoint item {key} choice key must be an integer")


def _decode_question(key: str, raw: dict[str, Any] | None) -> GeneratedQuestion | None:
    if raw is None:
        return None
    _require_exact_choice_key(key, raw)
    try:
        return GeneratedQuestion.model_validate(raw)
    except ValidationError as error:
        raise CheckpointCorrupt(
            f"checkpoint item {key} does not match the question schema"
        ) from error


class CheckpointBusy(RuntimeError):
    pass


@contextmanager
def _file_lock(path: Path, *, job: bool = False) -> Iterator[Path]:
    # Resolve aliases before choosing a sidecar. Never unlink sidecars: waiters
    # must keep using the same inode, including after a checkpoint is retired.
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    suffix = ".job.lock" if job else ".lock"
    descriptor = os.open(
        path.with_name(path.name + suffix), os.O_CREAT | os.O_RDWR, 0o600
    )
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | (fcntl.LOCK_NB if job else 0))
        except OSError as error:
            if job and error.errno in {errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK}:
                raise CheckpointBusy(
                    "This generation job is already running. Wait for it to finish before retrying."
                ) from error
            raise
        yield path
    finally:
        # Closing also releases the lock if cancellation interrupted acquisition.
        os.close(descriptor)


@contextmanager
def checkpoint_job_lease(path: Path) -> Iterator[None]:
    """Own one CLI authoring/publication job on a local macOS/Linux filesystem."""
    with _file_lock(path, job=True):
        yield


def _checkpoint_size(descriptor: int) -> int:
    info = os.fstat(descriptor)
    if not stat.S_ISREG(info.st_mode):
        raise OSError(errno.EINVAL, "checkpoint is not a regular file")
    if info.st_size > MAX_CHECKPOINT_BYTES:
        raise OSError(errno.EFBIG, "checkpoint exceeds the recovery size limit")
    return info.st_size


def _read_checkpoint(path: Path) -> bytes:
    descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    try:
        size = _checkpoint_size(descriptor)
        # Bound the actual read even if a writer ignores the sidecar lock.
        data = os.read(descriptor, size + 1)
        if len(data) != size:
            raise OSError(errno.EIO, "checkpoint size changed during read")
        return data
    finally:
        os.close(descriptor)


def checkpoint_receipt(path: Path) -> str | None:
    with _file_lock(path) as canonical:
        try:
            return hashlib.sha256(_read_checkpoint(canonical)).hexdigest()
        except FileNotFoundError:
            return None


def retire_checkpoint(path: Path, receipt: str | None) -> bool:
    """Retire only the exact checkpoint observed after authoring, not later work."""
    with _file_lock(path) as canonical:
        try:
            current = hashlib.sha256(_read_checkpoint(canonical)).hexdigest()
        except FileNotFoundError:
            return True
        if receipt != current:
            return False
        canonical.unlink()
        _sync_directory(canonical.parent)
        return True


def _sync_directory(path: Path) -> None:
    directory = os.open(path, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


class CheckpointIdentity(BaseModel):
    model_config = ConfigDict(frozen=True)

    schema_version: Literal[1] = 1
    paper_id: str = Field(min_length=1)
    seed: int = Field(strict=True)
    provider: str = Field(min_length=1)
    model: str = Field(min_length=1)
    blueprint_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    prompt_version: str = Field(min_length=1)


def identity_for_blueprint(
    blueprint: Any,
    *,
    provider: str,
    model: str,
    prompt_version: str,
) -> CheckpointIdentity:
    if hasattr(blueprint, "model_dump"):
        payload = blueprint.model_dump(mode="json")
    elif isinstance(blueprint, Mapping):
        payload = dict(blueprint)
    else:
        raise TypeError("checkpoint blueprint must be a Pydantic model or mapping")
    identifier = payload.get("paper_id") or payload.get("id")
    if not isinstance(identifier, str) or not (paper_id := identifier.strip()):
        raise ValueError("checkpoint blueprint has no paper identity")
    seed = payload.get("seed")
    if type(seed) is not int:
        raise ValueError("checkpoint blueprint has no integer seed")
    digest = hashlib.sha256(
        json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    ).hexdigest()
    return CheckpointIdentity(
        paper_id=paper_id,
        seed=seed,
        provider=provider,
        model=model,
        blueprint_sha256=digest,
        prompt_version=prompt_version,
    )


# Persist independently accepted questions without partial JSON writes.
class AssessmentCheckpointStore:
    def __init__(self, path: Path, identity: CheckpointIdentity) -> None:
        self.path = path.resolve()
        self.identity = identity
        self._lock = RLock()
        with self._transaction():
            self._read_document()

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        # Consistent order: instance lock, then cross-instance/process file lock.
        with self._lock, _file_lock(self.path):
            yield

    def load_item(self, key: str) -> GeneratedQuestion | None:
        return _decode_question(key, self.load_payload(key))

    def save_item(self, key: str, question: GeneratedQuestion) -> None:
        self.save_payload(key, question.model_dump(mode="json"))

    def load_payload(self, key: str) -> dict[str, Any] | None:
        with self._transaction():
            # _read_document validates this mapping before returning it.
            items = cast(dict[str, Any], self._read_document()["items"])
            if key not in items:
                return None
            raw = items[key]
            if not isinstance(raw, dict):
                raise CheckpointCorrupt(f"checkpoint item {key} is not an object")
            return dict(raw)

    def save_payload(self, key: str, payload: Mapping[str, Any]) -> None:
        with self._transaction():
            document = self._read_document()
            items = cast(dict[str, Any], document["items"])
            items[key] = dict(payload)
            self._write_document(document)

    def discard_item(self, key: str) -> None:
        self.discard_payloads((key,))

    def discard_payloads(self, keys: Iterable[str]) -> None:
        with self._transaction():
            document = self._read_document()
            items = cast(dict[str, Any], document["items"])
            removed = False
            for key in keys:
                if key in items:
                    del items[key]
                    removed = True
            if removed:
                self._write_document(document)

    def clear(self) -> None:
        with self._transaction():
            self._read_document(allow_blueprint_revision=False)
            self.path.unlink(missing_ok=True)

    def _write_document(self, document: Mapping[str, object]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, name = tempfile.mkstemp(
            prefix=f".{self.path.name}.", suffix=".tmp", dir=self.path.parent
        )
        temporary = Path(name)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(
                    document,
                    handle,
                    indent=2,
                    sort_keys=True,
                    ensure_ascii=False,
                    allow_nan=False,
                )
                handle.write("\n")
                handle.flush()
                _checkpoint_size(handle.fileno())
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
            _sync_directory(self.path.parent)
        except BaseException:
            # A cleanup fault must not hide the write or cancellation failure.
            with suppress(OSError):
                temporary.unlink(missing_ok=True)
            raise

    def _read_document(
        self, *, allow_blueprint_revision: bool = True
    ) -> dict[str, object]:
        if not self.path.exists():
            return {
                "schema_version": 1,
                "identity": self.identity.model_dump(mode="json"),
                "items": {},
            }
        try:
            document = decode_evidence(_read_checkpoint(self.path).decode("utf-8"))
        except (OSError, ValueError, RecursionError) as error:
            raise CheckpointCorrupt(f"checkpoint is unreadable: {self.path}") from error
        if (
            not isinstance(document, dict)
            or type(document.get("schema_version")) is not int
            or document["schema_version"] != 1
        ):
            raise CheckpointCorrupt("checkpoint has an unsupported schema version")
        raw_identity = document.get("identity")
        items = document.get("items")
        if not isinstance(raw_identity, dict) or not isinstance(items, dict):
            raise CheckpointCorrupt("checkpoint is missing identity or item data")
        try:
            if (
                "schema_version" in raw_identity
                and type(raw_identity["schema_version"]) is not int
            ):
                raise CheckpointCorrupt("checkpoint identity is invalid")
            stored_identity = CheckpointIdentity.model_validate(raw_identity)
        except ValidationError as error:
            raise CheckpointCorrupt("checkpoint identity is invalid") from error
        mismatches = [
            field_name
            for field_name in CheckpointIdentity.model_fields
            if getattr(stored_identity, field_name)
            != getattr(self.identity, field_name)
        ]
        if mismatches == ["blueprint_sha256"] and allow_blueprint_revision:
            # Retain expensive accepted items across a blueprint revision. Every
            # caller revalidates each payload against the current immutable item
            # contract before it is allowed back into the paper.
            # Refuse malformed shared fields before writing the new identity.
            for key, payload in items.items():
                if not isinstance(payload, dict):
                    raise CheckpointCorrupt(f"checkpoint item {key} is not an object")
                _require_exact_choice_key(key, payload)
            document["identity"] = self.identity.model_dump(mode="json")
            self._write_document(document)
        elif mismatches:
            raise CheckpointMismatch(
                f"checkpoint {mismatches[0]} does not match this generation job"
            )
        return document
