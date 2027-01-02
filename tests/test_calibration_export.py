"""Only complete encrypted snapshots may replace existing calibration exports."""

import os
import shutil
import stat
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet

from Backend.Core.calibration_store import CalibrationStore
from tests.test_calibration_store import _consents, _csv, _metadata


@pytest.fixture
def dataset(tmp_path):
    store = CalibrationStore(tmp_path / "store", key=Fernet.generate_key())
    identifier = store.import_csv(
        _csv(tmp_path / "sample.csv"), metadata=_metadata(), consents=_consents(4)
    )
    return store, identifier


def test_export_replaces_regular_file_without_modifying_other_links(dataset, tmp_path):
    store, identifier = dataset
    output = tmp_path / "export.pcal"
    output.write_bytes(b"earlier export")
    alias = tmp_path / "other"
    alias.hardlink_to(output)
    assert store.export_encrypted(identifier, output) == output
    assert stat.S_IMODE(output.stat().st_mode) == 0o600
    assert output.read_bytes() == store.dataset_path(identifier).read_bytes()
    assert alias.read_bytes() == b"earlier export"


def test_export_creates_missing_parent_directories(dataset, tmp_path):
    store, identifier = dataset
    output = tmp_path / "missing" / "subdir" / "save.pcal"
    assert (
        store.export_encrypted(identifier, output).read_bytes()
        == store.dataset_path(identifier).read_bytes()
    )
    assert list(output.parent.iterdir()) == [output]


@pytest.mark.parametrize("dangling", [True, False])
def test_refuse_target_link_without_touching_referent(dataset, tmp_path, dangling):
    store, identifier = dataset
    output = tmp_path / "export.pcal"
    target = tmp_path / "unrelated"
    if not dangling:
        target.write_bytes(b"keep me")
    output.symlink_to(target)
    with pytest.raises((OSError, ValueError)):
        store.export_encrypted(identifier, output)
    assert output.is_symlink()
    assert (target.read_bytes() if target.exists() else None) == (
        None if dangling else b"keep me"
    )


def test_refuse_redirected_export_directory(dataset, tmp_path):
    store, identifier = dataset
    target = tmp_path / "unrelated"
    target.mkdir()
    redirect = tmp_path / "exports"
    redirect.symlink_to(target, target_is_directory=True)
    with pytest.raises((OSError, ValueError)):
        store.export_encrypted(identifier, redirect / "out.pcal")
    assert list(target.iterdir()) == []


def test_store_root_link_never_changes_permissions(tmp_path):
    target = tmp_path / "unrelated"
    target.mkdir()
    target.chmod(0o755)
    redirect = tmp_path / "store"
    redirect.symlink_to(target, target_is_directory=True)
    with pytest.raises((OSError, ValueError)):
        CalibrationStore(redirect, key=Fernet.generate_key())
    assert stat.S_IMODE(target.stat().st_mode) == 0o755


def test_refuse_redirected_source(dataset, tmp_path):
    store, identifier = dataset
    source = store.dataset_path(identifier)
    target = tmp_path / "unrelated"
    target.write_bytes(b"not encrypted")
    source.unlink()
    source.symlink_to(target)
    output = tmp_path / "export.pcal"
    with pytest.raises((OSError, ValueError)):
        store.export_encrypted(identifier, output)
    assert not output.exists()


def test_refuse_copy_over_own_or_other_dataset(dataset):
    store, identifier = dataset
    source = store.dataset_path(identifier)
    other = store.dataset_path(str(uuid4()))
    other.write_bytes(b"preserve other dataset")
    with pytest.raises(shutil.SameFileError):
        store.export_encrypted(identifier, source)
    with pytest.raises((OSError, ValueError)):
        store.export_encrypted(identifier, other)
    assert other.read_bytes() == b"preserve other dataset"


@pytest.mark.parametrize("operation", ["copy", "sync", "publish"])
def test_export_failure_never_truncates_or_leaves_partial_files(
    dataset, tmp_path, monkeypatch, operation
):
    store, identifier = dataset
    output = tmp_path / "export.pcal"
    output.write_bytes(b"earlier export")
    before = set(tmp_path.iterdir())

    def fail(*args, **kwargs):
        if operation == "copy":
            args[1].write(b"partial")
        raise OSError("synthetic failure")

    if operation == "copy":
        monkeypatch.setattr(shutil, "copyfileobj", fail)
    else:
        monkeypatch.setattr(os, "fsync" if operation == "sync" else "replace", fail)
    with pytest.raises(OSError, match="synthetic failure"):
        store.export_encrypted(identifier, output)
    assert output.read_bytes() == b"earlier export"
    assert set(tmp_path.iterdir()) == before


def test_missing_dataset_does_not_create_export_folder(dataset, tmp_path):
    store, _ = dataset
    destination = tmp_path / "missing" / "save.pcal"
    with pytest.raises(FileNotFoundError):
        store.export_encrypted(str(uuid4()), destination)
    assert not destination.parent.exists()


@pytest.mark.parametrize("kind", ["directory", "fifo"])
def test_nonregular_sources_and_destinations_are_refused(dataset, tmp_path, kind):
    store, identifier = dataset
    output = tmp_path / "export.pcal"
    source = store.dataset_path(identifier)
    create = os.mkdir if kind == "directory" else os.mkfifo
    create(output)
    with pytest.raises((ValueError, OSError)):
        store.export_encrypted(identifier, output)
    source.unlink()
    create(source)
    with pytest.raises((ValueError, OSError)):
        store.export_encrypted(identifier, tmp_path / "elsewhere")
    assert not (tmp_path / "elsewhere").exists()


@pytest.mark.parametrize("redirect", [True, False])
def test_publication_refuses_replaced_entry(dataset, tmp_path, monkeypatch, redirect):
    store, identifier = dataset
    destination = tmp_path / "export.pcal"
    destination.write_bytes(b"previous export")
    unrelated = tmp_path / "unrelated"
    unrelated.write_bytes(b"preserve")
    copy = shutil.copyfileobj

    def change_destination(*args, **kwargs):
        copy(*args, **kwargs)
        destination.rename(tmp_path / "older")
        if redirect:
            destination.symlink_to(unrelated)
        else:
            destination.write_bytes(b"newer export")

    monkeypatch.setattr(shutil, "copyfileobj", change_destination)
    with pytest.raises((ValueError, OSError)):
        store.export_encrypted(identifier, destination)
    assert unrelated.read_bytes() == b"preserve"
    assert (
        destination.is_symlink()
        if redirect
        else destination.read_bytes() == b"newer export"
    )
    assert not list(tmp_path.glob(".calibration-*.tmp"))


def test_temporary_substitution_never_publishes_or_deletes_foreign_file(
    dataset, tmp_path, monkeypatch
):
    store, identifier = dataset
    output = tmp_path / "export.pcal"
    output.write_bytes(b"previous")
    copy = shutil.copyfileobj

    def replace_temporary(*args, **kwargs):
        copy(*args, **kwargs)
        (temporary,) = tmp_path.glob(".calibration-*.tmp")
        temporary.unlink()
        temporary.write_bytes(b"foreign")

    monkeypatch.setattr(shutil, "copyfileobj", replace_temporary)
    with pytest.raises(OSError, match="temporary"):
        store.export_encrypted(identifier, output)
    assert output.read_bytes() == b"previous"
    (temporary,) = tmp_path.glob(".calibration-*.tmp")
    assert temporary.read_bytes() == b"foreign"
