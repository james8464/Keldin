"""Commit a complete document set under one output-folder publication lease."""

import math
import os
import shutil
import stat
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path

from Backend.Core.assessment_checkpoints import CheckpointBusy, checkpoint_job_lease
from Backend.Core.events import emit_progress
from Backend.Core.legacy_migration import output_directory


class GenerationCancelled(Exception):
    pass


class OutputPublicationError(OSError):
    code = "output_unusable"


class OutputConflict(OutputPublicationError):
    code = "output_conflict"


def atomic_publish(source: Path, destination: Path) -> Path:
    os.replace(source, destination)
    return destination


@contextmanager
def publication_lease(
    output_dir: Path, *, timeout_seconds: float = 30
) -> Iterator[None]:
    # Different generation identities can still target the same filenames.
    # Keep one persistent, hidden lock inode for the whole output directory.
    lock_path = (
        output_directory(output_dir.resolve(), ".keldin-checkpoints") / "publication"
    )
    if not math.isfinite(timeout_seconds) or timeout_seconds < 0:
        raise ValueError("Publication timeout must be finite and nonnegative")
    deadline = time.monotonic() + timeout_seconds
    with ExitStack() as stack:
        while True:
            try:
                stack.enter_context(checkpoint_job_lease(lock_path))
                break
            except CheckpointBusy as error:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise CheckpointBusy(
                        "Another paper is being saved to this folder. Try again or choose another output folder."
                    ) from error
                # Unlike a blocking flock, bounded waits preserve cancellation
                # and do not wait indefinitely for a stalled publisher.
                time.sleep(min(0.05, remaining))
        yield


def publish_new_document_set(
    paths: dict[str, Path], output_dir: Path
) -> dict[str, Path]:
    """Publish a flat package without replacing any destination name."""
    if "package_manifest" not in paths:
        raise OutputPublicationError(
            "A paper cannot be published without a package manifest."
        )
    destinations = {role: output_dir / source.name for role, source in paths.items()}
    if len(set(destinations.values())) != len(destinations):
        raise OutputPublicationError("Generated document filenames must be distinct.")
    try:
        with publication_lease(output_dir):
            for destination in destinations.values():
                # lstat also detects dangling symlinks. The link below is what
                # enforces no-clobber if another writer races this preflight.
                if _entry_identity(destination) is not None:
                    raise _output_conflict(destination)
            _link_new_documents(paths, destinations)
    except OutputPublicationError:
        raise
    except (OSError, NotImplementedError) as error:
        detail = error.strerror if isinstance(error, OSError) else str(error)
        raise OutputPublicationError(
            f"Could not save the paper in {output_dir}: {detail or error}. "
            "Choose another output folder."
        ) from error
    return destinations


def _output_conflict(destination: Path) -> OutputConflict:
    return OutputConflict(
        f"An output named {destination.name} already exists. Choose a new output folder."
    )


def _entry_identity(path: Path) -> tuple[int, int] | None:
    try:
        entry = path.lstat()
    except FileNotFoundError:
        return None
    return entry.st_dev, entry.st_ino


def _link_new_documents(paths: dict[str, Path], destinations: dict[str, Path]) -> None:
    # Validate the private source entries up front and keep their inodes alive
    # in staging throughout rollback. A manifest is a completion marker, not
    # just another sibling file. A killed publisher may leave unclaimed names.
    identities: dict[str, tuple[int, int]] = {}
    for role, source in paths.items():
        entry = source.lstat()
        if not stat.S_ISREG(entry.st_mode):
            raise OutputPublicationError(
                f"Not a regular staged document: {source.name}"
            )
        identities[role] = (entry.st_dev, entry.st_ino)
    roles = [role for role in paths if role != "package_manifest"] + [
        "package_manifest"
    ]
    installed: dict[Path, tuple[int, int]] = {}
    pending: tuple[Path, tuple[int, int]] | None = None
    try:
        for role in roles:
            if role == "package_manifest" and any(
                _entry_identity(path) != identity
                for path, identity in installed.items()
            ):
                raise OutputPublicationError(
                    "An output changed while the paper was being saved. Choose a new output folder."
                )
            destination = destinations[role]
            identity = identities[role]
            pending = (destination, identity)
            try:
                os.link(paths[role], destination, follow_symlinks=False)
            except FileExistsError:
                pending = None
                raise _output_conflict(destination) from None
            except (OSError, NotImplementedError):
                pending = None
                raise
            installed[destination] = identity
            pending = None
        # A writer can replace an output during the final manifest link.
        # Withdraw our completion marker if the installed set no longer matches.
        if any(
            _entry_identity(path) != identity for path, identity in installed.items()
        ):
            raise OutputPublicationError(
                "An output changed during the final package commit."
            )
    except BaseException as error:
        # Python can receive a cancellation after link(2) succeeds but before
        # it records the result. The pending entry is removed only if it is
        # another name for our private source, never after a known collision.
        rollback = list(reversed(installed.items()))
        if pending is not None and pending[0] not in installed:
            rollback.insert(0, pending)
        failed = []
        for destination, identity in rollback:
            try:
                if _entry_identity(destination) == identity:
                    destination.unlink(missing_ok=True)
            except (OSError, GenerationCancelled, KeyboardInterrupt):
                failed.append(destination.name)
        if failed:
            raise OutputPublicationError(
                f"The paper was not saved completely. Some new files could not be removed "
                f"({', '.join(failed)}). Choose a new output folder."
            ) from error
        raise


def publish_document_set(
    paths: dict[str, Path], output_dir: Path, *, final_publication: bool = True
) -> dict[str, Path]:
    """Use the replace-capable transaction for family-internal staging."""
    with publication_lease(output_dir):
        return publish_document_set_locked(
            paths, output_dir, final_publication=final_publication
        )


def publish_document_set_locked(
    paths: dict[str, Path],
    output_dir: Path,
    *,
    replace_document: Callable[[Path, Path], Path] | None = None,
    final_publication: bool = True,
) -> dict[str, Path]:
    replace_document = replace_document or atomic_publish
    destinations = {role: output_dir / source.name for role, source in paths.items()}
    if len(set(destinations.values())) != len(destinations):
        raise OSError("Generated document filenames must be distinct")
    for destination in destinations.values():
        if destination.is_symlink() or (
            destination.exists() and not destination.is_file()
        ):
            raise OSError(f"Cannot replace a non-file output: {destination}")

    # Keep old inodes outside render staging so a failed rollback remains recoverable.
    recovery = Path(tempfile.mkdtemp(prefix=".keldin-publish-", dir=output_dir))
    backups: dict[Path, Path] = {}
    attempted: list[Path] = []
    retain_recovery = False
    committed = False
    try:
        for destination in destinations.values():
            if destination.exists():
                backup = recovery / destination.name
                os.link(destination, backup)
                backups[destination] = backup
        published = {}
        try:
            for role, source in paths.items():
                destination = destinations[role]
                attempted.append(destination)
                published[role] = replace_document(source, destination)
        except BaseException as error:
            rollback_errors = []
            for destination in reversed(attempted):
                try:
                    if destination in backups:
                        os.replace(backups[destination], destination)
                    else:
                        destination.unlink(missing_ok=True)
                except BaseException as rollback_error:
                    rollback_errors.append(rollback_error)
            if rollback_errors:
                retain_recovery = True
                raise RuntimeError(
                    f"Publication failed and some previous files could not be restored. "
                    f"Recovery copies remain in {recovery}. Original error: {error}"
                ) from error
            raise
        committed = True
        return published
    finally:
        if not retain_recovery:
            try:
                shutil.rmtree(recovery, ignore_errors=True)
            except GenerationCancelled:
                # A commit into another transaction's staging is not final.
                # Cancellation there must still stop the outer publication.
                if not committed or not final_publication:
                    raise
                emit_progress(
                    f"The paper was saved. Backup cleanup was interrupted; recovery copies may remain in {recovery}.",
                    stage="publication_cleanup",
                )
