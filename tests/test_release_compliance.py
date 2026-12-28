from __future__ import annotations

import plistlib
from pathlib import Path

import pytest

from tools.release_compliance import _check_privacy_manifest, inspect_release_compliance

ROOT = Path(__file__).resolve().parents[1]

REQUIRED_RUNTIME_REASONS = {
    "NSPrivacyAccessedAPICategoryUserDefaults": {"CA92.1"},
    "NSPrivacyAccessedAPICategoryFileTimestamp": {"C617.1", "3B52.1"},
    "NSPrivacyAccessedAPICategoryDiskSpace": {"E174.1", "85F4.1"},
    "NSPrivacyAccessedAPICategorySystemBootTime": {"35F9.1"},
}


def test_privacy_manifest_covers_actual_packaged_runtime_api_use():
    payload = plistlib.loads((ROOT / "macOS/Keldin/PrivacyInfo.xcprivacy").read_bytes())
    declared = {
        item["NSPrivacyAccessedAPIType"]: set(item["NSPrivacyAccessedAPITypeReasons"])
        for item in payload["NSPrivacyAccessedAPITypes"]
    }
    assert declared == REQUIRED_RUNTIME_REASONS


@pytest.mark.parametrize(
    ("category", "reason"),
    [
        (category, reason)
        for category, reasons in REQUIRED_RUNTIME_REASONS.items()
        for reason in sorted(reasons)
    ],
)
def test_preflight_rejects_missing_packaged_runtime_reason(
    tmp_path: Path, category: str, reason: str
):
    payload = plistlib.loads((ROOT / "macOS/Keldin/PrivacyInfo.xcprivacy").read_bytes())
    payload["NSPrivacyAccessedAPITypes"] = [
        {
            "NSPrivacyAccessedAPIType": name,
            "NSPrivacyAccessedAPITypeReasons": sorted(reasons - {reason})
            if name == category
            else sorted(reasons),
        }
        for name, reasons in REQUIRED_RUNTIME_REASONS.items()
    ]
    manifest = tmp_path / "macOS/Keldin/PrivacyInfo.xcprivacy"
    manifest.parent.mkdir(parents=True)
    manifest.write_bytes(plistlib.dumps(payload))
    failures: list[str] = []
    assert not _check_privacy_manifest(tmp_path, failures)
    assert any(category in failure for failure in failures)


def test_sandbox_allows_the_apps_print_command():
    payload = plistlib.loads((ROOT / "macOS/Keldin/Keldin.entitlements").read_bytes())
    assert payload.get("com.apple.security.print") is True


def test_signed_build_settings_are_optional_and_forwarded():
    makefile = (ROOT / "macOS/Makefile").read_text()
    assert 'CODE_SIGN_IDENTITY="$(SIGNING_IDENTITY)"' in makefile
    assert 'DEVELOPMENT_TEAM="$(SIGNING_TEAM)"' in makefile
    assert 'CODE_SIGN_STYLE="$(SIGNING_STYLE)"' in makefile
    assert makefile.count("$(SIGNING_BUILD_SETTINGS)") == 2


def test_release_compliance_passes_for_the_repository() -> None:
    report = inspect_release_compliance(ROOT)

    assert report["passed"] is True
    assert report["failures"] == []
    assert report["checks"] == {
        "bounded_dependencies": True,
        "font_licences": True,
        "privacy_manifest": True,
        "sandbox_entitlements": True,
        "tracked_secrets": True,
    }


def test_release_compliance_detects_a_tracked_secret_signature(tmp_path: Path) -> None:
    report = inspect_release_compliance(
        ROOT,
        additional_text={"example.txt": "token = " + "ghp_" + ("a" * 36)},
    )

    assert report["passed"] is False
    assert isinstance(report["failures"], list)
    assert any("example.txt" in failure for failure in report["failures"])


def test_release_compliance_rejects_unbounded_runtime_dependencies(
    tmp_path: Path,
) -> None:
    requirements = tmp_path / "requirements.txt"
    requirements.write_text("unsafe-package>=1\n", encoding="utf-8")

    report = inspect_release_compliance(ROOT, requirement_paths=(requirements,))

    assert report["passed"] is False
    assert isinstance(report["failures"], list)
    assert any("upper bound" in failure for failure in report["failures"])


def test_release_compliance_is_part_of_local_and_ci_preflight() -> None:
    makefile = (ROOT / "macOS" / "Makefile").read_text(encoding="utf-8")
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")

    assert "tools/release_compliance.py" in makefile
    assert "tools/release_compliance.py" in workflow


@pytest.mark.parametrize(
    "key",
    [
        "com.apple.security.get-task-allow",
        "com.apple.security.cs.disable-library-validation",
        "com.apple.security.network.server",
        "com.apple.security.files.downloads.read-write",
    ],
)
def test_unexpected_release_permissions_fail(key):
    from tools.release_compliance import HELPER_PERMISSIONS, _validate_permissions

    failures: list[str] = []
    permissions: dict[str, object] = dict.fromkeys(HELPER_PERMISSIONS, True)
    permissions[key] = True
    _validate_permissions("helper", permissions, HELPER_PERMISSIONS, failures)
    assert len(failures) == 1 and key in failures[0]


def test_built_product_cannot_relax_source_policy(tmp_path, monkeypatch):
    from subprocess import CompletedProcess

    from tools import release_compliance as release

    contents = tmp_path / "Keldin.app" / "Contents"
    resources = contents / "Resources"
    resources.mkdir(parents=True)
    (resources / "PrivacyInfo.xcprivacy").write_bytes(plistlib.dumps({}))
    (contents / "Info.plist").write_bytes(
        plistlib.dumps({"DistributionMode": "direct"})
    )
    checked = []

    def inspect_binary(command, **kwargs):
        if command[0] == "/usr/bin/otool":
            return CompletedProcess(command, 1, stdout="")
        if "--verify" in command:
            return CompletedProcess(command, 1)
        name = Path(command[-1]).name
        checked.append(name)
        required = (
            release.APP_PERMISSIONS
            if name == "Keldin.app"
            else release.HELPER_PERMISSIONS
        )
        payload = dict.fromkeys(required, True)
        if name == "KeldinAppleIntelligence":
            payload["com.apple.security.network.server"] = True
        return CompletedProcess(command, 0, stdout=plistlib.dumps(payload))

    monkeypatch.setattr(release.subprocess, "run", inspect_binary)
    failures = release.inspect_store_bundle(ROOT, contents.parent)
    assert set(checked) == {"Keldin.app", "KeldinBackend", "KeldinAppleIntelligence"}
    assert "Missing packaged backend notices" in failures
    assert sum("arm64 support" in item for item in failures) == 3
    assert any("DistributionMode" in item for item in failures)
    assert any("privacy manifest" in item for item in failures)
    assert any(
        "KeldinAppleIntelligence" in item and "network.server" in item
        for item in failures
    )


def test_build_pins_match_runtime_and_target_macOS_15():
    from Backend.Core.mlx_setup import MLX_PACKAGE_SPECS

    lines = (ROOT / "requirements-build.txt").read_text().splitlines()
    assert set(MLX_PACKAGE_SPECS) <= {line.partition(";")[0] for line in lines}
    wheels = [line for line in lines if " @ " in line]
    assert wheels
    assert all("macosx_15_0_arm64.whl#sha256=" in line for line in wheels)


@pytest.mark.parametrize(
    ("platform", "minimum", "accepted"),
    [
        ("1", "15.0", True),
        ("MACOS", "11.0", True),
        ("1", "15.0.1", False),
        ("1", "26.0", False),
        ("2", "14.0", False),
        ("1", "unknown", False),
    ],
)
def test_native_deployment_target(platform, minimum, accepted):
    from tools.release_compliance import _supports_store_target

    commands = f"""Load command 14
      cmd LC_BUILD_VERSION
  cmdsize 32
 platform {platform}
    minos {minimum}
      sdk 27.2
Load command 15
      cmd LC_UUID
"""
    assert _supports_store_target(commands) is accepted


def test_packaged_reader_requires_pdfium_without_test_libraries():
    from tools.release_compliance import _check_pdf_dependencies

    modules = {"pypdf", "pdfplumber", "pdfminer", "pypdfium2", "pypdfium2_raw"}
    issues: list[str] = []
    _check_pdf_dependencies(modules, {"libpdfium.dylib"}, issues)
    assert not issues
    _check_pdf_dependencies(
        (modules - {"pdfminer"}) | {"fitz", "pymupdf", "pytest"},
        {"libmupdf.dylib"},
        issues,
    )
    assert len(issues) == 6
    assert any("PDFium" in issue for issue in issues)
    assert any("MuPDF" in issue for issue in issues)


@pytest.mark.parametrize(
    "line",
    [
        "name @ https://example.invalid/package.whl?x==1",
        "--extra-index-url https://example.invalid",
        "dependency>=2; python_version < '3.12'",
    ],
)
def test_dependency_upper_bound_must_be_a_version_constraint(tmp_path, line):
    from tools.release_compliance import _check_dependencies

    path = tmp_path / "requirements.txt"
    path.write_text(line)
    failures: list[str] = []
    assert not _check_dependencies([path], failures)
    assert len(failures) == 1


@pytest.mark.parametrize("change", ["unknown", "duplicate", "collection", "malformed"])
def test_unreviewed_manifest_changes_fail(tmp_path, change):
    destination = tmp_path / "macOS/Keldin/PrivacyInfo.xcprivacy"
    destination.parent.mkdir(parents=True)
    data = plistlib.loads((ROOT / "macOS/Keldin/PrivacyInfo.xcprivacy").read_bytes())
    entries = data["NSPrivacyAccessedAPITypes"]
    if change == "unknown":
        entries[0]["NSPrivacyAccessedAPITypeReasons"].append("unknown")
    if change == "duplicate":
        entries.append(entries[0])
    if change == "collection":
        data["NSPrivacyCollectedDataTypes"] = [{}]
    destination.write_bytes(
        b"<?xml version='1.0'?><plist>"
        if change == "malformed"
        else plistlib.dumps(data)
    )
    failures: list[str] = []
    assert not _check_privacy_manifest(tmp_path, failures)
    assert failures


@pytest.mark.parametrize(
    ("module", "filename"),
    [
        ("PIL.ImageMath", ""),
        ("PIL._imagingmath", ""),
        ("", "_imagingmath.cpython-312-darwin.so"),
        ("", "ImageMath.pyc"),
    ],
)
def test_store_build_excludes_unused_pillow_math(module, filename):
    from tools.release_compliance import _check_pdf_dependencies

    modules = {"pypdf", "pdfplumber", "pdfminer", "pypdfium2", "pypdfium2_raw"}
    issues: list[str] = []
    _check_pdf_dependencies(modules | {module}, {"libpdfium.dylib", filename}, issues)
    assert issues == ["Unexpected Pillow ImageMath in release"]


@pytest.mark.parametrize(
    "name",
    [
        "notes.md",
        "graphify-out/graph.json",
        "graphify-out/graph.html",
        "usage.csv",
        "logs.jsonl",
        ".env.local",
    ],
)
def test_release_scan_catches_split_provider_keys_without_disclosing_values(
    tmp_path, monkeypatch, name
):
    from tools import release_compliance as release

    path = tmp_path / name
    path.parent.mkdir(exist_ok=True)
    synthetic = "oc_" + "sk_" + "a" * 12 + "_" + "B-7_" * 9
    path.write_text(" " * (65536 - 3) + synthetic + "\n")
    monkeypatch.setattr(release, "_tracked_paths", lambda _: [path])
    failures = []
    assert not release._check_secrets(tmp_path, failures, {})
    assert failures == [f"possible tracked secret: {name}"]


@pytest.mark.parametrize(
    "filename",
    [
        "PIL/ImageMath.pyc",
        "PIL/_imagingmath.cpython-312-darwin.so",
        "PIL/ImageMath/__init__.py",
        "pymupdf/__init__.py",
        "fitz/__init__.pyc",
        "_pytest/main.py",
    ],
)
def test_backend_zip_cannot_restore_excluded_dependencies(tmp_path, filename):
    from zipfile import ZipFile

    from tools import release_compliance as release

    with ZipFile(tmp_path / "base_library.zip", "w") as archive:
        archive.writestr(filename, b"")
    failures = []
    release._check_backend_archives(tmp_path, failures)
    assert len(failures) == 1
    assert "base_library.zip" in failures[0] and filename in failures[0]


def test_valid_backend_zip_does_not_substitute_for_installed_modules(tmp_path):
    from zipfile import ZipFile

    from tools import release_compliance as release

    with ZipFile(tmp_path / "base_library.zip", "w") as archive:
        archive.writestr("encodings/utf_8.pyc", b"")
        archive.writestr("collections/__init__.pyc", b"")
    failures = []
    release._check_backend_archives(tmp_path, failures)
    assert not failures
    (tmp_path / "base_library.zip").write_bytes(b"invalid")
    release._check_backend_archives(tmp_path, failures)
    assert failures == ["Cannot inspect backend archive: base_library.zip"]


def test_pdf_notice_headings_require_package_and_licence():
    from tools.release_compliance import _has_pdf_notices

    headings = [
        "Pillow 13.0.0 — LICENSE",
        "pdfminer.six 20260107 — LICENSE",
        "pdfplumber 0.11.11 — LICENSE.txt",
        "pypdf 7.4.2 — LICENSE",
        "pypdfium2 5.15.2 — pdfium.txt",
        "pypdfium2 5.15.2 — BSD-3-Clause.txt",
    ]
    text = "\n\n".join(headings)
    assert _has_pdf_notices(text)
    for title in headings:
        assert not _has_pdf_notices(text.replace(title, "See " + title))


def test_release_scan_rejects_linked_backend_zip(tmp_path):
    from tools.release_compliance import _check_backend_archives

    (tmp_path / "linked.zip").symlink_to("missing")
    failures = []
    _check_backend_archives(tmp_path, failures)
    assert failures == ["Cannot inspect backend archive: linked.zip"]


@pytest.mark.parametrize(
    "command,field,value,accepted",
    [
        ("LC_RPATH", "path", "/usr/lib/swift", True),
        ("LC_RPATH", "path", "/Applications/Xcode Beta.app/usr/lib/swift", False),
        ("LC_RPATH", "path", "@loader_path/..", True),
        ("LC_RPATH", "path", "@loader_path/../../outside", False),
        ("LC_RPATH", "path", "@executable_path/../Frameworks", True),
        ("LC_RPATH", "name", "/usr/lib/swift", False),
        ("LC_LOAD_DYLIB", "name", "@rpath/libpdfium.dylib", True),
        ("LC_LOAD_DYLIB", "name", "@rpath/../external", False),
        ("LC_LOAD_WEAK_DYLIB", "name", "/System/Library/Frameworks/A", True),
        ("LC_REEXPORT_DYLIB", "name", "/usr/lib/../../opt/libA", False),
        ("LC_LOAD_DYLIB", "name", "/opt/homebrew/lib/A", False),
        ("LC_LOAD_DYLIB", "name", "libA.dylib", False),
    ],
)
def test_native_search_paths(tmp_path, command, field, value, accepted):
    from tools.release_compliance import _check_load_paths

    contents = tmp_path / "Contents"
    binary = contents / "MacOS/Keldin"
    commands = (
        f"Load command 2\n cmd {command}\n cmdsize 80\n {field} {value} (offset 12)\n"
    )
    failures = []
    _check_load_paths(contents, binary, commands, failures)
    assert (not failures) is accepted


def test_native_search_path_cannot_follow_external_link(tmp_path):
    from tools.release_compliance import _check_load_paths

    contents = tmp_path / "Contents"
    contents.mkdir()
    (contents / "Frameworks").symlink_to(tmp_path)
    failures = []
    _check_load_paths(
        contents,
        contents / "MacOS/Keldin",
        "Load command 3\n cmd LC_RPATH\n path @executable_path/../Frameworks (offset 12)\n",
        failures,
    )
    assert failures


def test_bundle_links_must_be_relative_internal_and_resolvable(tmp_path):
    from tools.release_compliance import _check_bundle_links

    contents = tmp_path / "Contents"
    contents.mkdir()
    (contents / "file").touch()
    (contents / "valid").symlink_to("file")
    (contents / "nested").symlink_to("valid")
    (contents / "broken").symlink_to("missing")
    (contents / "absolute").symlink_to(contents / "file")
    (contents / "external").symlink_to("..")
    (contents / "cycle").symlink_to("cycle")
    failures = []
    _check_bundle_links(contents, failures)
    assert {item.split()[-1] for item in failures} == {
        "broken",
        "absolute",
        "external",
        "cycle",
    }


@pytest.mark.parametrize(
    "flags,team,expected",
    [
        ("0x10000(runtime)", "ABCDE12345", "ABCDE12345"),
        ("0x10002(adhoc,runtime)", "not set", "adhoc"),
        ("0x2(adhoc)", "not set", None),
        ("0x0(none)", "ABCDE12345", None),
        ("0x10000(runtime)", "not set", None),
        ("0x10002(adhoc,runtime)", "ABCDE12345", None),
        ("0x10000(runtime)", "invalid", None),
    ],
)
def test_hardened_signer_metadata(flags, team, expected):
    from tools.release_compliance import _hardened_signer

    metadata = f"CodeDirectory v=20500 size=75 flags={flags} hashes=4+7\nTeamIdentifier={team}\n"
    assert _hardened_signer(metadata) == expected


@pytest.mark.parametrize(
    "nested,strict,failed,warning",
    [
        ("TEAM123456", True, False, False),
        ("OTHER12345", False, True, False),
        ("OTHER12345", True, True, False),
        ("adhoc", False, True, False),
        ("unreadable", False, True, False),
        ("invalid", True, True, False),
        ("all-adhoc", False, False, True),
        ("all-adhoc", True, True, False),
    ],
)
def test_verify_nested_signatures(
    tmp_path, monkeypatch, nested, strict, failed, warning
):
    from subprocess import CompletedProcess

    from tools import release_compliance as release

    app = tmp_path / "MacOS/Keldin"
    library = tmp_path / "Resources/backend/libpython.dylib"

    def codesign(command, **kwargs):
        is_library = Path(command[-1]) == library
        if "--verify" in command:
            assert "--strict" in command
            return CompletedProcess(command, int(is_library and nested == "invalid"))
        if is_library and nested == "unreadable":
            return CompletedProcess(command, 1, stderr="")
        if nested == "all-adhoc" or (is_library and nested == "adhoc"):
            flags, team = "0x10002(adhoc,runtime)", "not set"
        else:
            flags = "0x10000(runtime)"
            team = (
                "OTHER12345" if is_library and nested == "OTHER12345" else "TEAM123456"
            )
        return CompletedProcess(
            command,
            0,
            stderr=f"CodeDirectory v=20500 flags={flags} hashes=1+7\nTeamIdentifier={team}\n",
        )

    monkeypatch.setattr(release.subprocess, "run", codesign)
    failures, warnings = [], []
    release._check_signing_teams(
        tmp_path, [app, library], failures, warnings, require_team_signing=strict
    )
    assert bool(failures) is failed
    assert bool(warnings) is warning


@pytest.mark.parametrize(
    "magic",
    [
        "cffaedfe",
        "feedfacf",
        "cafebabe",
        "cafebabf",
        "bebafeca",
        "bfbafeca",
        "feedface",
        "cefaedfe",
    ],
)
def test_native_inventory_finds_framework_images_without_suffix(tmp_path, magic):
    from tools.release_compliance import _native_binaries

    root = tmp_path / "Contents"
    framework = root / "Frameworks/Example.framework"
    image = framework / "Versions/A/Example"
    image.parent.mkdir(parents=True)
    image.write_bytes(bytes.fromhex(magic))
    (framework / "Example").symlink_to("Versions/A/Example")
    (framework / "Info.plist").write_bytes(b"bplist00")
    binaries = _native_binaries(root)
    assert [p for p in binaries if p.is_file()] == [image]


@pytest.mark.parametrize(
    "dependency,runpath,accepted",
    [
        ("@rpath/Required", "@loader_path/../Frameworks", True),
        ("@rpath/Required", "@executable_path/../Frameworks", True),
        ("@rpath/Required", "@loader_path/../Other", False),
        ("@rpath/Absent", "@loader_path/../Frameworks", False),
        ("@rpath/Placeholder", "@loader_path/../Frameworks", False),
        ("@rpath/Linked", "@loader_path/../Frameworks", True),
        ("@loader_path/../Frameworks/Required", None, True),
        ("@loader_path/../Frameworks/Absent", None, False),
        ("@executable_path/../Frameworks/Required", None, True),
        ("@executable_path/../Frameworks/Absent", None, False),
    ],
)
def test_required_native_load_resolves_to_inspected_image(
    tmp_path, monkeypatch, dependency, runpath, accepted
):
    from subprocess import CompletedProcess

    from tools import release_compliance as release

    binary = tmp_path / "MacOS/Keldin"
    library = tmp_path / "Frameworks/Required"
    for path in (binary, library):
        path.parent.mkdir()
        path.write_bytes(bytes.fromhex("cffaedfe"))
    library.with_name("Linked").symlink_to("Required")
    library.with_name("Placeholder").write_text("ordinary data")

    def inspect(command, **kwargs):
        text = "Load command 1\n cmd LC_BUILD_VERSION\n platform MACOS\n minos 15.0\n"
        if Path(command[-1]) == binary:
            text += (
                f"Load command 2\n cmd LC_LOAD_DYLIB\n name {dependency} (offset 24)\n"
            )
            if runpath:
                text += f"Load command 3\n cmd LC_RPATH\n path {runpath} (offset 12)\n"
        return CompletedProcess(command, 0, stdout=text)

    monkeypatch.setattr(release.subprocess, "run", inspect)
    failures = []
    release._check_native_targets(tmp_path, [binary, library], failures)
    assert (not failures) is accepted
    if failures:
        assert dependency in failures[0] and "MacOS/Keldin" in failures[0]


@pytest.mark.parametrize(
    "kind,accepted",
    [
        ("LC_LOAD_DYLIB", False),
        ("LC_REEXPORT_DYLIB", False),
        ("LC_LOAD_WEAK_DYLIB", True),
    ],
)
def test_foundation_models_cannot_be_required_at_launch(tmp_path, kind, accepted):
    from tools.release_compliance import _check_load_paths

    path = "/System/Library/Frameworks/FoundationModels.framework/Versions/A/FoundationModels"
    failures = []
    _check_load_paths(
        tmp_path,
        tmp_path / "Helpers/KeldinAppleIntelligence",
        f"Load command 2\n cmd {kind}\n name {path} (offset 24)\n",
        failures,
    )
    assert (not failures) is accepted


def test_unreadable_native_inventory_fails_bundle_check(tmp_path, monkeypatch):
    from tools import release_compliance as release

    root = tmp_path / "Test.app"
    (root / "Contents").mkdir(parents=True)

    def unavailable(contents):
        raise PermissionError("unreadable framework")

    monkeypatch.setattr(release, "_native_binaries", unavailable)
    issues = release.inspect_store_bundle(ROOT, root)
    assert "Cannot inspect native bundle contents: unreadable framework" in issues


def test_weak_system_import_needs_no_local_image(tmp_path):
    from tools.release_compliance import _check_local_imports

    binary = tmp_path / "MacOS/Keldin"
    failures = []
    _check_local_imports(
        tmp_path,
        binary,
        "Load command 1\n cmd LC_RPATH\n path /usr/lib/swift (offset 12)\n"
        "Load command 2\n cmd LC_LOAD_WEAK_DYLIB\n name @rpath/libswiftCore.dylib (offset 24)\n",
        {binary},
        failures,
    )
    assert not failures
