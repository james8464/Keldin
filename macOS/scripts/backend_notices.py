"""Bundle notices that are omitted when PyInstaller freezes Python modules."""

from __future__ import annotations

import json
import sys
import sysconfig
import tomllib
from importlib.metadata import Distribution, distribution, packages_distributions
from pathlib import Path

from packaging.utils import canonicalize_name

# These upstream projects publish Apache-2.0 wheels without a licence file.
_APACHE_PROJECTS = {
    "kernels": "huggingface/kernels",
    "sentencepiece": "google/sentencepiece",
    "tokenizers": "huggingface/tokenizers",
}


def generator_origins() -> dict[tuple[str, str], str]:
    """Match editable installs against the same project roots used by setup."""
    from tools.generator_development import ROOT, generator_roots

    origins = {}
    for directory in generator_roots(ROOT):
        with (directory / "pyproject.toml").open("rb") as stream:
            project = tomllib.load(stream)["project"]
        key = (canonicalize_name(project["name"]), project["version"])
        origins[key] = directory.as_uri()
    return origins


def is_first_party_generator(
    package: Distribution, origins: dict[tuple[str, str], str]
) -> bool:
    expected = origins.get((canonicalize_name(package.name), package.version))
    if expected is None:
        return False
    metadata = json.loads(package.read_text("direct_url.json") or "null")
    if not isinstance(metadata, dict) or metadata.get("url") != expected:
        return False
    origin = metadata.get("dir_info")
    return isinstance(origin, dict) and origin.get("editable") is True


def frozen_distributions(executable: Path) -> list[str]:
    """Collect actual module owners, including pure Python dependencies."""
    from PyInstaller.archive.readers import CArchiveReader

    archive = CArchiveReader(str(executable))
    modules = archive.open_embedded_archive("PYZ.pyz").toc
    owners = packages_distributions()
    packages = {"PyInstaller", "pypdfium2", "pypdf", "pdfplumber", "pdfminer.six"}
    for module in modules:
        if "." not in module:
            packages.update(owners.get(module, ()))
    origins = generator_origins()
    external = (
        name
        for name in packages
        if not is_first_party_generator(distribution(name), origins)
    )
    return sorted(external, key=str.casefold)


def backend_notices(executable: Path) -> str:
    python_license = Path(sysconfig.get_path("stdlib")) / "LICENSE.txt"
    sections = [
        f"Python {sys.version.split()[0]}",
        python_license.read_text(encoding="utf-8"),
    ]
    for name in frozen_distributions(executable):
        package = distribution(name)
        notices = sorted(
            item
            for item in package.files or ()
            if item.parts[0].endswith(".dist-info")
            and (
                item.name.lower().startswith(("copying", "license", "notice"))
                or "licenses" in item.parts
            )
        )
        if not notices and name in _APACHE_PROJECTS:
            sections.append(
                f"{name} {package.version} — Apache-2.0 (see Apache-2.0.txt in these notices)\nhttps://github.com/{_APACHE_PROJECTS[name]}"
            )
            continue
        if not notices:
            raise RuntimeError(f"No licence notice found for {name} {package.version}")
        if name.lower() in {"certifi", "tqdm"}:
            sections.append(
                f"Unmodified source for {name} {package.version} is available at https://pypi.org/project/{name}/{package.version}/#files"
            )
        for notice in notices:
            sections.extend(
                (
                    f"{name} {package.version} — {notice.name}",
                    notice.read_text(
                        encoding="latin-1" if notice.name == "freetype.txt" else "utf-8"
                    ),
                )
            )
    return "\n\n".join(sections) + "\n"


if __name__ == "__main__":
    # Xcode invokes this file by absolute path from the macOS project.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    destination = Path(sys.argv[1])
    destination.parent.mkdir(parents=True, exist_ok=True)
    executable = destination.parent / "KeldinBackend" / "KeldinBackend"
    destination.write_text(backend_notices(executable), encoding="utf-8")
