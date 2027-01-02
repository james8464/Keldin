"""Keep third-party attribution while recognising our local editable installs."""

import json
import tomllib
from importlib.metadata import PathDistribution

import pytest

from macOS.scripts import backend_notices as notices
from tools.generator_development import ROOT, generator_roots


def installed_package(folder, name, version, metadata):
    folder.mkdir()
    (folder / "METADATA").write_text(f"Name: {name}\nVersion: {version}\n")
    if metadata is not None:
        (folder / "direct_url.json").write_text(json.dumps(metadata))
    return PathDistribution(folder)


@pytest.mark.parametrize(
    "root", generator_roots(ROOT), ids=lambda p: str(p.relative_to(ROOT))
)
def test_registered_editable_install_is_first_party(tmp_path, root):
    project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    pkg = installed_package(
        tmp_path / "project.dist-info",
        project["name"],
        project["version"],
        {"url": root.as_uri(), "dir_info": {"editable": True}},
    )
    assert notices.is_first_party_generator(pkg, notices.generator_origins())


@pytest.mark.parametrize(
    "case",
    [
        "unrelated",
        "different_version",
        "another_checkout",
        "wheel",
        "missing",
        "nonboolean",
        "invalid",
    ],
)
def test_unverified_distribution_requires_a_notice(tmp_path, case):
    root = generator_roots(ROOT)[0]
    project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    name = "external-library" if case == "unrelated" else project["name"]
    version = "99.0" if case == "different_version" else project["version"]
    url = tmp_path.as_uri() if case == "another_checkout" else root.as_uri()
    editable = {"wheel": False, "nonboolean": 1}.get(case, True)
    origin: object = {"url": url, "dir_info": {"editable": editable}}
    if case == "missing":
        origin = None
    elif case == "invalid":
        origin = ["unexpected"]
    pkg = installed_package(tmp_path / "project.dist-info", name, version, origin)
    assert not notices.is_first_party_generator(pkg, notices.generator_origins())


def test_external_owner_without_licence_still_stops_packaging(tmp_path, monkeypatch):
    root = generator_roots(ROOT)[0]
    project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    package = installed_package(
        tmp_path / "external.dist-info",
        project["name"],
        project["version"],
        {"url": tmp_path.as_uri(), "dir_info": {"editable": True}},
    )
    assert not notices.is_first_party_generator(package, notices.generator_origins())
    (tmp_path / "LICENSE.txt").write_text("Python licence fixture")
    monkeypatch.setattr(notices.sysconfig, "get_path", lambda _: str(tmp_path))
    monkeypatch.setattr(notices, "frozen_distributions", lambda _: [package.name])
    monkeypatch.setattr(notices, "distribution", lambda _: package)
    with pytest.raises(
        RuntimeError, match="No licence notice found for " + project["name"]
    ):
        notices.backend_notices(tmp_path / "KeldinBackend")
