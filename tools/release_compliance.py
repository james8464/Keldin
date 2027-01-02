#!/usr/bin/env python3
# Check repository metadata and dependencies required for release.

from __future__ import annotations

import argparse
import json
import plistlib
import re
import subprocess
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING
from xml.parsers.expat import ExpatError
from zipfile import BadZipFile, ZipFile

from packaging.requirements import InvalidRequirement, Requirement

if TYPE_CHECKING or __package__:
    from .atomic_json import write_json_atomically
else:
    from atomic_json import write_json_atomically

# Match only the identifying prefix and minimum token length. This lets the
# scanner bound memory even for a single long line in a generated export.
_SECRET = re.compile(
    r"-----BEGIN (?:RSA |EC |OPENSSH |ENCRYPTED |DSA )?PRIVATE KEY-----"
    r"|\b(?:github_pat_[A-Za-z0-9_]{40}|AKIA[0-9A-Z]{16}\b"
    r"|gh[opusr]_[A-Za-z0-9]{30}|(?:sk-|oc_sk_)[A-Za-z0-9_-]{32})"
)
_SCAN_OVERLAP = 96


def _contains_secret(path: Path) -> bool:
    with path.open(encoding="utf-8", errors="ignore") as stream:
        tail = ""
        while chunk := stream.read(65536):
            text = tail + chunk
            if _SECRET.search(text):
                return True
            tail = text[-_SCAN_OVERLAP:]
    return False


TEXT_SUFFIXES = {
    "",
    ".command",
    ".html",
    ".csv",
    ".jsonl",
    ".log",
    ".pem",
    ".key",
    ".entitlements",
    ".ini",
    ".xml",
    ".strings",
    ".env",
    ".json",
    ".pbxproj",
    ".xcconfig",
    ".xcstrings",
    ".md",
    ".plist",
    ".py",
    ".sh",
    ".swift",
    ".toml",
    ".txt",
    ".xcprivacy",
    ".yml",
    ".yaml",
}

# Apple's current reason definitions:
# https://developer.apple.com/documentation/bundleresources/app-privacy-configuration/nsprivacyaccessedapitypes/nsprivacyaccessedapitype
# The bundled Python imports stat/fstat, statvfs and mach_absolute_time.
# Artifact metadata stays in app/user-selected storage; MLX checks free space,
# benchmarks display it, and performance clocks measure local elapsed events.
REQUIRED_RUNTIME_PRIVACY_REASONS = {
    "NSPrivacyAccessedAPICategoryUserDefaults": {"CA92.1"},
    "NSPrivacyAccessedAPICategoryFileTimestamp": {"C617.1", "3B52.1"},
    "NSPrivacyAccessedAPICategoryDiskSpace": {"E174.1", "85F4.1"},
    "NSPrivacyAccessedAPICategorySystemBootTime": {"35F9.1"},
}


def inspect_release_compliance(
    root: Path,
    *,
    requirement_paths: Iterable[Path] | None = None,
    additional_text: Mapping[str, str] | None = None,
) -> dict[str, object]:
    root = root.resolve()
    failures: list[str] = []
    requirements = tuple(
        requirement_paths
        or (
            root / "requirements-build.txt",
            root / "requirements-test.txt",
        )
    )

    checks = {
        "bounded_dependencies": _check_dependencies(requirements, failures),
        "font_licences": _check_font_licences(root, failures),
        "privacy_manifest": _check_privacy_manifest(root, failures),
        "sandbox_entitlements": _check_entitlements(root, failures),
        "tracked_secrets": _check_secrets(root, failures, additional_text or {}),
    }
    return {
        "schema_version": 1,
        "passed": not failures,
        "checks": checks,
        "failures": sorted(failures),
        "dependency_scope": {
            "manifests": [
                str(path.relative_to(root)) if path.is_relative_to(root) else str(path)
                for path in requirements
            ],
            "editable_project_constraints_checked": False,
            "transitive_resolution_checked": False,
        },
    }


def _check_dependencies(paths: Iterable[Path], failures: list[str]) -> bool:
    before = len(failures)
    for path in paths:
        if not path.is_file():
            failures.append(f"missing dependency manifest: {path}")
            continue
        for line_number, raw in enumerate(
            path.read_text(encoding="utf-8").splitlines(), 1
        ):
            if re.fullmatch(
                r"[a-zA-Z0-9._-]+ @ https://files[.]pythonhosted[.]org/packages/"
                r"[a-zA-Z0-9._/-]+[.]whl#sha256=[0-9a-f]{64}",
                raw.partition(";")[0].strip(),
            ):
                continue
            line = raw.split("#", 1)[0].strip()
            if not line or line.startswith("-e "):
                continue
            try:
                requirement = Requirement(line)
            except InvalidRequirement:
                failures.append(
                    f"{path.name}:{line_number} invalid dependency or unsupported option"
                )
                continue
            if requirement.url or not any(
                constraint.operator in {"<", "<=", "==", "~="}
                for constraint in requirement.specifier
            ):
                failures.append(
                    f"{path.name}:{line_number} dependency requires an upper bound"
                )
    return len(failures) == before


def _check_font_licences(root: Path, failures: list[str]) -> bool:
    before = len(failures)
    font_root = root / "Backend" / "Core" / "fonts"
    for font in sorted(font_root.rglob("*.ttf")):
        licence = font.parent / "OFL.txt"
        if (
            not licence.is_file()
            or "SIL OPEN FONT LICENSE"
            not in licence.read_text(encoding="utf-8", errors="ignore").upper()
        ):
            failures.append(
                f"font has no bundled SIL OFL licence: {font.relative_to(root)}"
            )
    return len(failures) == before


def _load_plist(path: Path, failures: list[str]) -> dict[str, object] | None:
    try:
        with path.open("rb") as handle:
            payload = plistlib.load(handle)
    except (OSError, ValueError, ExpatError, plistlib.InvalidFileException) as error:
        failures.append(f"invalid plist {path.name}: {error}")
        return None
    if not isinstance(payload, dict):
        failures.append(f"plist root is not a dictionary: {path.name}")
        return None
    return payload


def _check_privacy_manifest(root: Path, failures: list[str]) -> bool:
    before = len(failures)
    payload = _load_plist(
        root / "macOS" / "Keldin" / "PrivacyInfo.xcprivacy",
        failures,
    )
    if payload is not None:
        if payload.get("NSPrivacyTracking") is not False:
            failures.append("privacy manifest must explicitly disable tracking")
        if payload.get("NSPrivacyTrackingDomains") != []:
            failures.append("privacy manifest must not include tracking domains")
        if payload.get("NSPrivacyCollectedDataTypes") != []:
            failures.append(
                "privacy manifest differs from the reviewed empty collected-data list"
            )
        accessed = payload.get("NSPrivacyAccessedAPITypes")
        if not isinstance(accessed, list) or not accessed:
            failures.append("privacy manifest must declare required-reason APIs")
        else:
            declared: dict[str, set[str]] = {}
            for entry in accessed:
                if not isinstance(entry, dict):
                    failures.append("privacy manifest API entries must be dictionaries")
                    continue
                category = entry.get("NSPrivacyAccessedAPIType")
                reasons = entry.get("NSPrivacyAccessedAPITypeReasons")
                if (
                    not isinstance(category, str)
                    or not isinstance(reasons, list)
                    or not all(isinstance(reason, str) for reason in reasons)
                ):
                    failures.append(
                        "privacy manifest API entries must contain a category and reason strings"
                    )
                    continue
                if category in declared or len(reasons) != len(set(reasons)):
                    failures.append(f"duplicate privacy declaration for {category}")
                if (
                    category not in REQUIRED_RUNTIME_PRIVACY_REASONS
                    or set(reasons) - REQUIRED_RUNTIME_PRIVACY_REASONS[category]
                ):
                    failures.append(f"unreviewed privacy declaration for {category}")
                declared.setdefault(category, set()).update(reasons)
            for category, required in REQUIRED_RUNTIME_PRIVACY_REASONS.items():
                missing = required - declared.get(category, set())
                if missing:
                    failures.append(
                        f"privacy manifest {category} is missing reasons: {', '.join(sorted(missing))}"
                    )
    return len(failures) == before


APP_PERMISSIONS = {
    "com.apple.security.app-sandbox",
    "com.apple.security.files.user-selected.read-write",
    "com.apple.security.network.client",
    "com.apple.security.print",
}
HELPER_PERMISSIONS = {"com.apple.security.app-sandbox", "com.apple.security.inherit"}


def _validate_permissions(
    name: str, payload: dict[str, object], required: set[str], failures: list[str]
) -> None:
    for key in sorted(required):
        if payload.get(key) is not True:
            failures.append(f"{name} entitlement {key} must be true")
    for key in sorted(payload.keys() - required):
        if key.startswith("com.apple.security.") and payload[key] is not False:
            failures.append(f"{name} has unexpected entitlement {key}")


def _check_entitlements(root: Path, failures: list[str]) -> bool:
    before = len(failures)
    for name, permissions in (
        ("Keldin", APP_PERMISSIONS),
        ("KeldinBackend", HELPER_PERMISSIONS),
    ):
        payload = _load_plist(
            root / "macOS" / "Keldin" / f"{name}.entitlements", failures
        )
        if payload is not None:
            _validate_permissions(name, payload, permissions, failures)
    return len(failures) == before


def _supports_store_target(load_commands: str) -> bool:
    """Inspect only the arm64 slice selected by otool, never the build SDK."""
    for command in load_commands.split("Load command "):
        if "cmd LC_BUILD_VERSION" not in command:
            continue
        if not re.search(r"^\s*platform\s+(?:1|MACOS|macOS)\s*$", command, re.M):
            return False
        minimum = re.search(r"^\s*minos\s+(\d+(?:\.\d+){0,2})\s*$", command, re.M)
        if minimum:
            version = tuple(map(int, minimum[1].split(".")))
            return version <= (15, 0, 0)
    return False


def _portable_path(contents: Path, binary: Path, value: str, *, rpath: bool) -> bool:
    if value.startswith(("/usr/lib/", "/System/Library/")):
        return ".." not in Path(value).parts
    token, _, suffix = value.partition("/")
    if token == "@rpath":
        return (
            not rpath
            and bool(suffix)
            and ".." not in Path(suffix).parts
            and not suffix.startswith("/")
        )
    if token == "@executable_path":
        # Shared libraries may be loaded by a different executable.
        if binary.suffix in {".so", ".dylib"}:
            return False
    elif token != "@loader_path":
        return False
    try:
        return (binary.parent / suffix).resolve().is_relative_to(contents.resolve())
    except (OSError, RuntimeError):
        return False


def _check_load_paths(
    contents: Path, binary: Path, commands: str, failures: list[str]
) -> tuple[list[Path], list[str]]:
    """Collect local search roots and required imports after checking portability."""
    roots: list[Path] = []
    required: list[str] = []
    fields = {
        "LC_RPATH": "path",
        "LC_LOAD_DYLIB": "name",
        "LC_LOAD_WEAK_DYLIB": "name",
        "LC_LOAD_UPWARD_DYLIB": "name",
        "LC_LAZY_LOAD_DYLIB": "name",
        "LC_REEXPORT_DYLIB": "name",
    }
    for block in re.split(r"^Load command \d+\s*$", commands, flags=re.M):
        command = re.search(r"^\s*cmd (\S+)\s*$", block, re.M)
        if not command or command[1] not in fields:
            continue
        field = fields[command[1]]
        path = re.search(rf"^\s*{field} (.+) \(offset \d+\)\s*$", block, re.M)
        if not path or not _portable_path(
            contents, binary, path[1], rpath=field == "path"
        ):
            failures.append(
                f"Nonportable {command[1]} in {binary.relative_to(contents)}: {path[1] if path else 'unreadable'}"
            )
            continue
        value = path[1]
        if field == "path":
            if value.startswith("@"):
                roots.append(binary.parent / value.partition("/")[2])
        elif command[1] != "LC_LOAD_WEAK_DYLIB":
            if "FoundationModels.framework" in Path(value).parts:
                failures.append(
                    f"FoundationModels must be weak-linked for macOS 15 in {binary.relative_to(contents)}"
                )
            if value.startswith("@"):
                required.append(value)
    return roots, required


def _check_local_imports(
    contents: Path, binary: Path, commands: str, images: set[Path], failures: list[str]
) -> None:
    # Keldin's bundled extensions resolve their own imports. Do not credit a
    # library of the same name in an unrelated directory or on the build Mac.
    roots, required = _check_load_paths(contents, binary, commands, failures)
    for value in required:
        token, _, suffix = value.partition("/")
        locations = roots if token == "@rpath" else [binary.parent]
        for directory in locations:
            candidate = directory / suffix
            if candidate.is_file() and candidate.resolve() in images:
                break
        else:
            failures.append(
                f"Unresolved native dependency in {binary.relative_to(contents)}: {value}"
            )


def _hardened_signer(metadata: str) -> str | None:
    """Identify a hardened signer from codesign's arm64 display output."""
    flags = re.findall(
        r"^CodeDirectory .*?\bflags=0x[\da-fA-F]+\(([^)]+)\)", metadata, re.M
    )
    teams = re.findall(r"^TeamIdentifier=(.*)$", metadata, re.M)
    if len(flags) != 1 or len(teams) != 1:
        return None
    options = flags[0].split(",")
    if "runtime" not in options:
        return None
    if "adhoc" in options:
        return "adhoc" if teams[0] == "not set" else None
    return teams[0] if re.fullmatch(r"[A-Z0-9]{10}", teams[0]) else None


def _check_signing_teams(
    contents: Path,
    binaries: list[Path],
    failures: list[str],
    warnings: list[str],
    *,
    require_team_signing: bool,
) -> None:
    """Library validation needs a common Team ID even for bundled Python."""
    teams: set[str] = set()
    for binary in binaries:
        verified = subprocess.run(
            ["/usr/bin/codesign", "--verify", "--strict", str(binary)],
            capture_output=True,
            timeout=30,
        )
        if verified.returncode:
            failures.append(f"Invalid signature on {binary.relative_to(contents)}")
            continue
        result = subprocess.run(
            ["/usr/bin/codesign", "-dvvv", "--arch", "arm64", str(binary)],
            capture_output=True,
            timeout=30,
            text=True,
        )
        signer = _hardened_signer(result.stderr) if result.returncode == 0 else None
        if not signer:
            failures.append(
                f"Cannot verify hardened signing for {binary.relative_to(contents)}"
            )
            continue
        teams.add(signer)
    if len(teams) > 1:
        failures.append("Inconsistent signing teams across app, helpers and libraries")
    elif teams == {"adhoc"}:
        message = "Ad hoc signatures lack a Team ID. Hardened library validation can prevent Python startup."
        (failures if require_team_signing else warnings).append(message)


# Thin and universal Mach-O headers in either byte order. Framework images
# need not have an extension or an executable permission bit.
_MACH_HEADERS = frozenset(
    value.to_bytes(4, order)
    for value in (0xFEEDFACE, 0xFEEDFACF, 0xCAFEBABE, 0xCAFEBABF)
    for order in ("big", "little")
)


def _native_binaries(contents: Path) -> list[Path]:
    # Wheels can silently raise the deployment target even when Xcode still
    # targets macOS 15. Check extension modules as well as the three executables.
    executables = (
        contents / "MacOS" / "Keldin",
        contents / "Helpers" / "KeldinAppleIntelligence",
        contents / "Resources" / "KeldinBackend" / "KeldinBackend",
    )
    binaries = list(executables)
    for path in sorted(contents.rglob("*")):
        if path.is_symlink() or not path.is_file() or path in executables:
            continue
        if path.suffix in {".so", ".dylib"}:
            binaries.append(path)
            continue
        with path.open("rb") as stream:
            if stream.read(4) in _MACH_HEADERS:
                binaries.append(path)
    return binaries


def _check_native_targets(
    contents: Path, binaries: list[Path], failures: list[str]
) -> None:
    images = {binary.resolve() for binary in binaries}
    for binary in binaries:
        result = subprocess.run(
            ["/usr/bin/otool", "-arch", "arm64", "-l", str(binary)],
            capture_output=True,
            timeout=30,
            text=True,
        )
        if result.returncode or not _supports_store_target(result.stdout):
            failures.append(
                f"Cannot verify macOS 15.0 arm64 support for {binary.relative_to(contents)}"
            )
        else:
            _check_local_imports(contents, binary, result.stdout, images, failures)


def _check_backend_archives(directory: Path, failures: list[str]) -> None:
    """Inspect ZIP import paths without extracting or executing packaged code."""
    excluded = {
        "fitz",
        "pymupdf",
        "mupdf",
        "_fitz",
        "pytest",
        "_pytest",
        "imagemath",
        "_imagingmath",
    }
    for path in sorted(directory.rglob("*")):
        if path.suffix.lower() not in {".zip", ".egg", ".whl", ".pyz"}:
            continue
        relative = path.relative_to(directory)
        if path.is_symlink() or not path.is_file():
            failures.append(f"Cannot inspect backend archive: {relative}")
            continue
        try:
            with ZipFile(path) as archive:
                for name in archive.namelist():
                    parts = name.casefold().replace("\\", "/").split("/")
                    if any(part.partition(".")[0] in excluded for part in parts):
                        failures.append(f"Excluded dependency in {relative}: {name}")
        except (BadZipFile, OSError, UnicodeError):
            failures.append(f"Cannot inspect backend archive: {relative}")


def _check_packaged_pdf_engine(resources: Path, failures: list[str]) -> None:
    # Scanning only filenames misses pure Python modules in the embedded PYZ.
    directory = resources / "KeldinBackend"
    executable = directory / "KeldinBackend"
    if not executable.is_file():
        failures.append("Missing packaged backend")
        return
    from PyInstaller.archive.readers import CArchiveReader

    _check_backend_archives(directory, failures)
    archive = CArchiveReader(str(executable))
    modules = archive.open_embedded_archive("PYZ.pyz").toc
    names = {name.lower() for name in (*modules, *archive.toc)}
    _check_pdf_dependencies(
        names, {path.name.lower() for path in directory.rglob("*")}, failures
    )


def _check_pdf_dependencies(
    modules: set[str], files: set[str], failures: list[str]
) -> None:
    # Check submodules before reducing the archive to top-level packages.
    # ImageMath is unused, and Pillow 13.0.0 still includes CVE-2026-137940.
    if any(
        name.lower() in {"pil.imagemath", "pil._imagingmath"} for name in modules
    ) or any(
        name.lower().partition(".")[0] in {"imagemath", "_imagingmath"}
        for name in files
    ):
        failures.append("Unexpected Pillow ImageMath in release")
    modules = {name.partition(".")[0].lower() for name in modules}
    for module in sorted({"fitz", "pymupdf", "mupdf", "pytest", "_pytest"} & modules):
        failures.append(f"Unexpected development module in release: {module}")
    for module in sorted(
        {"pypdf", "pdfplumber", "pdfminer", "pypdfium2", "pypdfium2_raw"} - modules
    ):
        failures.append(f"Missing PDF runtime module: {module}")
    if "libpdfium.dylib" not in files:
        failures.append("Missing native PDFium library")
    if any("mupdf" in name or name.startswith(("_fitz.", "fitz.")) for name in files):
        failures.append("Unexpected MuPDF files in release")


def _has_pdf_notices(text: str) -> bool:
    """Check licence headings from backend_notices, not incidental mentions."""
    entries = re.findall(
        r"^([A-Za-z0-9_.-]+) [0-9][^ \n]* — ([^\n]+)$", text, re.MULTILINE
    )
    headings = {(project.casefold(), name.casefold()) for project, name in entries}
    return (
        all(
            (project, "license") in headings or (project, "license.txt") in headings
            for project in ("pillow", "pdfminer.six", "pdfplumber", "pypdf")
        )
        and {("pypdfium2", "pdfium.txt"), ("pypdfium2", "bsd-3-clause.txt")} <= headings
    )


def _check_bundle_links(contents: Path, failures: list[str]) -> None:
    root = contents.resolve()
    for path in contents.rglob("*"):
        if not path.is_symlink():
            continue
        try:
            if not path.readlink().is_absolute() and path.resolve(
                strict=True
            ).is_relative_to(root):
                continue
        except (OSError, RuntimeError):
            pass
        failures.append(f"Nonportable bundle link: {path.relative_to(contents)}")


def inspect_store_bundle(
    root: Path,
    bundle: Path,
    *,
    require_team_signing: bool = False,
    warnings: list[str] | None = None,
) -> list[str]:
    """Check the actual Release product, including permissions added at signing."""
    failures: list[str] = []
    contents = bundle / "Contents"
    resources = contents / "Resources"
    if contents.is_symlink():
        return ["Contents must be a directory inside the app"]
    _check_bundle_links(contents, failures)
    if failures:
        return failures
    info = _load_plist(contents / "Info.plist", failures) or {}
    for key, expected in {
        "DistributionMode": "app-store",
        "LSMinimumSystemVersion": "15.0",
        "CFBundleIdentifier": "com.jamesdurup.Keldin",
        "LSApplicationCategoryType": "public.app-category.education",
    }.items():
        if info.get(key) != expected:
            failures.append(f"Expected {key} to be {expected}")
    for key in ("CFBundleVersion", "CFBundleShortVersionString"):
        if not re.fullmatch(r"[0-9]+(?:[.][0-9]+){0,2}", str(info.get(key))):
            failures.append(f"Invalid {key}")
    try:
        binaries = _native_binaries(contents)
        _check_native_targets(contents, binaries, failures)
    except (OSError, RuntimeError) as error:
        failures.append(f"Cannot inspect native bundle contents: {error}")
        return failures
    _check_signing_teams(
        contents,
        binaries,
        failures,
        warnings if warnings is not None else [],
        require_team_signing=require_team_signing,
    )
    _check_packaged_pdf_engine(resources, failures)
    notices = resources / "Backend Notices.txt"
    notice_text = notices.read_text(encoding="utf-8") if notices.is_file() else ""
    if not notice_text:
        failures.append("Missing packaged backend notices")
    elif not _has_pdf_notices(notice_text):
        failures.append("Missing PDF distribution notices")
    manifest = "PrivacyInfo.xcprivacy"
    source = _load_plist(root / "macOS" / "Keldin" / manifest, failures)
    if _load_plist(resources / manifest, failures) != source:
        failures.append("Packaged privacy manifest differs from the reviewed source")
    for target, permissions in (
        (bundle, APP_PERMISSIONS),
        (resources / "KeldinBackend" / "KeldinBackend", HELPER_PERMISSIONS),
        (contents / "Helpers" / "KeldinAppleIntelligence", HELPER_PERMISSIONS),
    ):
        result = subprocess.run(
            ["/usr/bin/codesign", "-d", "--entitlements", ":-", str(target)],
            capture_output=True,
            timeout=30,
        )
        try:
            payload = plistlib.loads(result.stdout) if result.returncode == 0 else None
        except (ValueError, ExpatError, plistlib.InvalidFileException):
            payload = None
        if not isinstance(payload, dict):
            failures.append(f"Cannot read signed entitlements for {target.name}")
        else:
            _validate_permissions(target.name, payload, permissions, failures)
    return failures


def _tracked_paths(root: Path) -> list[Path]:
    completed = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=root,
        timeout=30,
        check=True,
        capture_output=True,
    )
    return [root / value.decode() for value in completed.stdout.split(b"\0") if value]


def _check_secrets(
    root: Path,
    failures: list[str],
    additional_text: Mapping[str, str],
) -> bool:
    before = len(failures)

    for path in _tracked_paths(root):
        if path.is_symlink() or not path.is_file():
            continue
        if (
            path.suffix.lower() in TEXT_SUFFIXES or path.name.startswith(".env.")
        ) and _contains_secret(path):
            failures.append(f"possible tracked secret: {path.relative_to(root)}")
    for name, text in additional_text.items():
        if _SECRET.search(text):
            failures.append(f"possible tracked secret: {name}")
    return len(failures) == before


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify dependency, licence, privacy, entitlement, and secret release gates."
    )
    parser.add_argument("root", type=Path, nargs="?", default=Path.cwd())
    parser.add_argument("--json", type=Path)
    parser.add_argument(
        "--bundle", type=Path, help="Check a built Mac App Store product"
    )
    parser.add_argument(
        "--require-team-signing",
        action="store_true",
        help="Reject ad hoc products even when all static checks pass",
    )
    args = parser.parse_args()
    if args.require_team_signing and not args.bundle:
        parser.error("--require-team-signing requires --bundle")
    if args.bundle:
        warnings: list[str] = []
        failures = inspect_store_bundle(
            args.root,
            args.bundle,
            require_team_signing=args.require_team_signing,
            warnings=warnings,
        )
        for warning in warnings:
            print(f"warning: {warning}")
        for failure in failures:
            print(f"error: {failure}")
        return int(bool(failures))
    report = inspect_release_compliance(args.root)
    if args.json:
        write_json_atomically(args.json, report, sort_keys=True, ensure_ascii=True)
    else:
        print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
