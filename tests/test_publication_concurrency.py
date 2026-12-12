"""A shared lease and no-clobber links protect each output folder."""

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from threading import Event

import pytest

from Backend.Core import document_publication as publication


def document_set(root, name):
    stage = root / name
    stage.mkdir()
    paths = {
        "question_paper": stage / "question.pdf",
        "mark_scheme": stage / "scheme.pdf",
        "package_manifest": stage / "manifest.json",
    }
    for role, path in paths.items():
        path.write_bytes(f"{name}:{role}".encode())
    return paths


@pytest.mark.parametrize("first_fails", [False, True])
def test_separate_jobs_cannot_mix_success_or_rollback_over_a_success(
    tmp_path, monkeypatch, first_fails
):
    output = tmp_path / "output"
    output.mkdir()
    first = document_set(tmp_path, "first")
    second = document_set(tmp_path, "second")
    for path in first.values():
        (output / path.name).write_bytes(b"original")
    first_written, release_first = Event(), Event()
    second_started, second_entered = Event(), Event()
    publish = publication.atomic_publish

    def controlled_publish(source, destination):
        result = publish(source, destination)
        if source == first["question_paper"]:
            first_written.set()
            assert release_first.wait(5), "first publication was not released"
            if first_fails:
                raise OSError("owned first-commit failure")
        if source.parent == second["question_paper"].parent:
            second_entered.set()
        return result

    def second_job():
        second_started.set()
        return publication.publish_document_set(second, output)

    monkeypatch.setattr(publication, "atomic_publish", controlled_publish)
    with ThreadPoolExecutor(max_workers=2) as workers:
        first_job = workers.submit(publication.publish_document_set, first, output)
        try:
            assert first_written.wait(3)
            later_job = workers.submit(second_job)
            assert second_started.wait(3)
            entered_while_first_pending = second_entered.wait(0.15)
            if entered_while_first_pending:
                # On the old implementation this forces the successful second
                # commit to finish before the first resumes or rolls back.
                later_job.result(timeout=3)
        finally:
            release_first.set()
        if first_fails:
            with pytest.raises(OSError, match="owned first-commit failure"):
                first_job.result(timeout=3)
        else:
            first_job.result(timeout=3)
        later_job.result(timeout=3)
    for role, path in second.items():
        assert (output / path.name).read_bytes() == f"second:{role}".encode()
    assert not entered_while_first_pending, (
        "a second commit entered the owned transaction"
    )
    assert not list(output.glob(".keldin-publish-*"))


def test_distinct_output_roots_publish_independently(tmp_path):
    occupied, independent = tmp_path / "occupied", tmp_path / "independent"
    occupied.mkdir()
    independent.mkdir()
    paths = document_set(tmp_path, "independent-stage")
    with publication.publication_lease(occupied):
        published = publication.publish_new_document_set(paths, independent)
    assert all(path.is_file() for path in published.values())
    assert not list(occupied.glob("*.pdf"))


@pytest.mark.parametrize("alias", [False, True])
def test_busy_output_wait_has_a_deadline_and_preserves_sources(tmp_path, alias):
    output = tmp_path / "output"
    output.mkdir()
    target = output
    if alias:
        target = tmp_path / "alias"
        target.symlink_to(output, target_is_directory=True)
    paths = document_set(tmp_path, "stage")
    before = {role: path.read_bytes() for role, path in paths.items()}
    with (
        publication.publication_lease(output),
        pytest.raises(publication.CheckpointBusy, match="Another paper is being saved"),
        publication.publication_lease(target, timeout_seconds=0),
    ):
        pytest.fail("busy publication was admitted")
    assert {role: path.read_bytes() for role, path in paths.items()} == before
    assert not list(output.glob("*.pdf"))


def test_cancelled_wait_does_not_enter_publication_or_remove_lock(
    tmp_path, monkeypatch
):
    output = tmp_path / "output"
    output.mkdir()
    cancelled = publication.GenerationCancelled()
    waits = []

    def cancel(delay):
        waits.append(delay)
        raise cancelled

    monkeypatch.setattr(publication.time, "sleep", cancel)
    with publication.publication_lease(output):
        lock = output / ".keldin-checkpoints" / "publication.job.lock"
        inode = lock.stat().st_ino
        with (
            pytest.raises(publication.GenerationCancelled) as failure,
            publication.publication_lease(output),
        ):
            pytest.fail("cancelled waiter acquired publication")
        assert failure.value is cancelled
        assert lock.stat().st_ino == inode
    with publication.publication_lease(output):
        assert lock.stat().st_ino == inode
    assert waits == [0.05]


def test_busy_error_from_owned_body_is_not_retried(tmp_path, monkeypatch):
    output = tmp_path / "output"
    output.mkdir()
    monkeypatch.setattr(
        publication.time, "sleep", lambda _: pytest.fail("owned body was retried")
    )
    with (
        pytest.raises(publication.CheckpointBusy, match="owned body"),
        publication.publication_lease(output),
    ):
        raise publication.CheckpointBusy("owned body")


def test_separate_process_cannot_publish_through_an_occupied_output_lease(tmp_path):
    output = tmp_path / "output"
    output.mkdir()
    paths = document_set(tmp_path, "stage")
    script = """
import sys
from pathlib import Path
from Backend.Core import document_publication as publication
output, stage = map(Path, sys.argv[1:])
original = publication.publication_lease
publication.publication_lease = lambda root: original(root, timeout_seconds=0.1)
paths = {role: stage / filename for role, filename in (
    ('question_paper', 'question.pdf'), ('mark_scheme', 'scheme.pdf'),
    ('package_manifest', 'manifest.json'))}
try:
    publication.publish_new_document_set(paths, output)
except publication.CheckpointBusy:
    print('BLOCKED')
else:
    print('PUBLISHED')
"""

    def child():
        return subprocess.run(
            [
                sys.executable,
                "-c",
                script,
                str(output),
                str(next(iter(paths.values())).parent),
            ],
            capture_output=True,
            text=True,
            timeout=20,
            check=True,
        )

    with publication.publication_lease(output):
        assert child().stdout.strip() == "BLOCKED"
        assert not list(output.glob("*.pdf"))
        assert all(path.is_file() for path in paths.values())
    assert child().stdout.strip() == "PUBLISHED"
    assert all((output / path.name).is_file() for path in paths.values())


def test_concurrent_public_jobs_keep_one_complete_package(tmp_path):
    bridge = Path(__file__).resolve().parents[1] / "bridge.py"

    def generate(seed):
        result = subprocess.run(
            [
                sys.executable,
                str(bridge),
                "generate",
                "--subject",
                "accounting_aqa",
                "--paper",
                "1",
                "--seed",
                str(seed),
                "--dry-run",
                "--output",
                str(tmp_path),
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        return (
            result.returncode,
            seed,
            [json.loads(line) for line in result.stdout.splitlines()],
        )

    with ThreadPoolExecutor(max_workers=2) as workers:
        accepted, rejected = sorted(workers.map(generate, (70, 71)))
    assert accepted[0] == 0 and accepted[2][-1]["type"] == "done"
    assert rejected[0] == 1 and rejected[2][-1]["code"] == "output_conflict"
    assert not any(event["type"] in {"done", "file"} for event in rejected[2])
    artifacts = {
        event["role"]: Path(event["path"])
        for event in accepted[2]
        if event["type"] == "file"
    }
    manifest = json.loads(artifacts.pop("package_manifest").read_bytes())
    assert manifest["request"]["seed"] == accepted[1]
    assert {
        role: sha256(path.read_bytes()).hexdigest() for role, path in artifacts.items()
    } == {role: output["sha256"] for role, output in manifest["outputs"].items()}


@pytest.mark.parametrize("collision_role", ["mark_scheme", "package_manifest"])
def test_an_output_created_after_preflight_is_never_unlinked(
    tmp_path, monkeypatch, collision_role
):
    output = tmp_path / "output"
    output.mkdir()
    paths = document_set(tmp_path, "stage")
    link = publication.os.link
    collision = output / paths[collision_role].name

    def inject(source, destination, **kwargs):
        if destination == collision:
            destination.write_bytes(b"arrived between preflight and link")
        return link(source, destination, **kwargs)

    monkeypatch.setattr(publication.os, "link", inject)
    with pytest.raises(publication.OutputConflict, match=collision.name):
        publication.publish_new_document_set(paths, output)
    assert collision.read_bytes() == b"arrived between preflight and link"
    assert [path for path in output.iterdir() if not path.name.startswith(".")] == [
        collision
    ]
    assert all(path.is_file() for path in paths.values())


@pytest.mark.parametrize("already_linked", [False, True])
def test_cancelled_commit_only_unlinks_owned_names(
    tmp_path, monkeypatch, already_linked
):
    output = tmp_path / "output"
    output.mkdir()
    paths = document_set(tmp_path, "stage")
    original = output / paths["question_paper"].name
    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"someone else's output")
    link = publication.os.link

    def cancel(source, destination, **kwargs):
        if source == paths["mark_scheme"]:
            replacement.replace(original)
            if already_linked:
                link(source, destination, **kwargs)
            raise publication.GenerationCancelled
        return link(source, destination, **kwargs)

    monkeypatch.setattr(publication.os, "link", cancel)
    with pytest.raises(publication.GenerationCancelled):
        publication.publish_new_document_set(paths, output)
    assert original.read_bytes() == b"someone else's output"
    assert [path for path in output.iterdir() if not path.name.startswith(".")] == [
        original
    ]


def test_force_killed_publisher_has_no_manifest_and_retry_cannot_clobber(tmp_path):
    output = tmp_path / "output"
    output.mkdir()
    paths = document_set(tmp_path, "stage")
    script = """
import os, signal, sys
from pathlib import Path
from Backend.Core import document_publication as publication
output, stage = map(Path, sys.argv[1:])
link = os.link
def killed(source, destination, **kwargs):
    link(source, destination, **kwargs)
    os.kill(os.getpid(), signal.SIGKILL)
publication.os.link = killed
publication.publish_new_document_set({
    'package_manifest': stage / 'manifest.json',
    'question_paper': stage / 'question.pdf',
    'mark_scheme': stage / 'scheme.pdf',
}, output)
"""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            script,
            str(output),
            str(paths["question_paper"].parent),
        ],
        timeout=20,
        check=False,
    )
    assert result.returncode == -9
    question = output / paths["question_paper"].name
    assert question.read_bytes() == paths["question_paper"].read_bytes()
    assert not (output / paths["package_manifest"].name).exists()
    retry = document_set(tmp_path, "retry")
    with pytest.raises(publication.OutputConflict, match=question.name):
        publication.publish_new_document_set(retry, output)
    assert question.read_bytes() == paths["question_paper"].read_bytes()
    assert [path for path in output.iterdir() if not path.name.startswith(".")] == [
        question
    ]
