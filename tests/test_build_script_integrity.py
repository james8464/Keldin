from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "macOS" / "scripts"


def _executable(path: Path, source: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")
    path.chmod(0o755)


@pytest.fixture
def fingerprint_environment(tmp_path: Path) -> dict[str, str]:
    root = tmp_path / "fixture-repository"
    inputs = (
        "bridge.py",
        "requirements-build.txt",
        "macOS/Keldin/KeldinBackend.entitlements",
        "macOS/scripts/build_backend.sh",
        "Resources/backend-protocol.schema.json",
        "Resources/generator-capability.schema.json",
        "Resources/empirical-calibration.schema.json",
        "Resources/empirical-calibration-policy.json",
        "Resources/reference-demand-profiles.json",
        "Resources/level-of-response-policies.json",
        "Resources/generator-registry.json",
        "Resources/layout-master-runtime.json",
        "Resources/layout-profiles.json",
        "Resources/ollama-model-recommendations.json",
        "Resources/board-profiles/fixture.json",
        "Resources/france/fixture.json",
        "Resources/fixture/generator/module.py",
        "Resources/fixture-syllabus.json",
        "Backend/Core/fonts/fixture.ttf",
    )
    for relative in inputs:
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("fixture\n", encoding="utf-8")
    registry = root / "Backend/Core/generator_registry.py"
    registry.parent.mkdir(parents=True, exist_ok=True)
    registry.write_text(
        "from types import SimpleNamespace\n"
        "def generator_capabilities():\n"
        "    return {'fixture': SimpleNamespace(syllabus_path='fixture-syllabus.json')}\n",
        encoding="utf-8",
    )
    (root / "PyInstaller.py").write_text("__version__ = '6.17.0'\n", encoding="utf-8")
    python = tmp_path / "fixture-python"
    # Run the real fingerprint with controlled distribution metadata. No package
    # installation, application packaging or signing occurs in these tests.
    interpreter_stub = (
        "import importlib.metadata, json, os, sys\n"
        "from types import SimpleNamespace\n"
        "def distributions():\n"
        "    if os.environ.get('DISTRIBUTIONS_ERROR') == '1':\n"
        "        raise RuntimeError('distribution metadata unavailable')\n"
        "    return [SimpleNamespace(metadata={'Name': name}, version=version)\n"
        "            for name, version in json.loads(os.environ['DISTRIBUTIONS'])]\n"
        "importlib.metadata.distributions = distributions\n"
        "if sys.argv[1:] == ['--version']:\n"
        "    print('Python fixture')\n"
        "elif len(sys.argv) == 3 and sys.argv[1] == '-c':\n"
        "    exec(sys.argv[2])\n"
        "else:\n"
        "    raise RuntimeError('unexpected interpreter arguments')\n"
    )
    _executable(
        python,
        f'#!/bin/bash\nexec {shlex.quote(sys.executable)} -c {shlex.quote(interpreter_stub)} "$@"\n',
    )
    return {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "ROOT_DIR": str(root),
        "PYTHON": str(python),
        "PYTHONPATH": str(root),
        "DISTRIBUTIONS": json.dumps([["ReportLab", "4.4.0"], ["pydantic", "2.12.0"]]),
    }


def _fingerprint(environment: dict[str, str]) -> subprocess.CompletedProcess[str]:
    source = (SCRIPTS / "build_backend.sh").read_text(encoding="utf-8")
    function = source.split("font_asset_paths() {", 1)[1].split(
        '\nCURRENT_FINGERPRINT="$(build_fingerprint)"', 1
    )[0]
    return subprocess.run(
        [
            "/bin/bash",
            "-c",
            "set -euo pipefail\nfont_asset_paths() {"
            + function
            + '\nCURRENT_FINGERPRINT="$(build_fingerprint)"\n'
            + 'printf "%s\\n" "$CURRENT_FINGERPRINT"',
        ],
        env=environment,
        cwd=environment["ROOT_DIR"],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )


def test_backend_fingerprint_changes_when_installed_dependency_changes(
    fingerprint_environment: dict[str, str],
) -> None:
    previous = _fingerprint(fingerprint_environment)
    upgraded = _fingerprint(
        {
            **fingerprint_environment,
            "DISTRIBUTIONS": json.dumps(
                [["ReportLab", "4.5.0"], ["pydantic", "2.12.0"]]
            ),
        }
    )
    assert previous.returncode == upgraded.returncode == 0
    assert previous.stdout != upgraded.stdout


def test_backend_fingerprint_tracks_generator_code_but_not_tests(
    fingerprint_environment,
):
    root = Path(fingerprint_environment["ROOT_DIR"])
    generator = root / "Resources/fixture/generator"
    original = _fingerprint(fingerprint_environment)
    test = generator / "tests/test_fixture.py"
    test.parent.mkdir()
    test.write_text("assert True\n", encoding="utf-8")
    test_changed = _fingerprint(fingerprint_environment)
    (generator / "module.py").write_text("new_behavior = True\n", encoding="utf-8")
    runtime_changed = _fingerprint(fingerprint_environment)
    assert (
        original.returncode
        == test_changed.returncode
        == runtime_changed.returncode
        == 0
    )
    assert original.stdout == test_changed.stdout
    assert original.stdout != runtime_changed.stdout


def test_backend_fingerprint_is_stable_across_metadata_enumeration_order(
    fingerprint_environment: dict[str, str],
) -> None:
    first = _fingerprint(fingerprint_environment)
    repeated = _fingerprint(fingerprint_environment)
    reordered = _fingerprint(
        {
            **fingerprint_environment,
            "DISTRIBUTIONS": json.dumps(
                [["pydantic", "2.12.0"], ["ReportLab", "4.4.0"]]
            ),
        }
    )
    assert first.returncode == repeated.returncode == reordered.returncode == 0
    assert first.stdout == repeated.stdout == reordered.stdout


def test_backend_fingerprint_cannot_succeed_without_distribution_metadata(
    fingerprint_environment: dict[str, str],
) -> None:
    result = _fingerprint({**fingerprint_environment, "DISTRIBUTIONS_ERROR": "1"})
    assert result.returncode != 0
    assert "distribution metadata unavailable" in result.stderr


def test_backend_mlx_collection_enumerates_files_without_importing_packages(tmp_path):
    packages = ("mlx", "mlx_lm", "outlines", "outlines_core", "llguidance")
    for package in packages:
        root = tmp_path / package
        root.mkdir()
        if package != "mlx":  # mlx is a namespace package.
            (root / "__init__.py").write_text(
                "raise SystemExit(99)\n", encoding="utf-8"
            )
    models = tmp_path / "mlx_lm" / "models"
    models.mkdir()
    (models / "__init__.py").write_text("raise SystemExit(99)\n", encoding="utf-8")
    (models / "qwen3.py").write_text("", encoding="utf-8")
    (tmp_path / "mlx" / "core.abi3.so").touch()
    implementation = tmp_path / "mlx" / "include"
    implementation.mkdir()
    (implementation / "build_header.py").touch()
    script = (SCRIPTS / "build_backend.sh").read_text(encoding="utf-8")
    collection = script.split("mlx_collection_args() {", 1)[1].split(
        "\nbuild_fingerprint() {", 1
    )[0]
    result = subprocess.run(
        [
            "/bin/bash",
            "-c",
            "set -euo pipefail\nmlx_collection_args() {"
            + collection
            + "\nmlx_collection_args",
        ],
        env={**os.environ, "PYTHON": sys.executable, "PYTHONPATH": str(tmp_path)},
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    args = result.stdout.splitlines()
    pairs = set(zip(args[::2], args[1::2], strict=True))
    for package in packages:
        assert ("--collect-data", package) in pairs
        assert ("--collect-binaries", package) in pairs
    assert ("--hidden-import", "mlx.core") in pairs
    assert ("--hidden-import", "mlx_lm.models.qwen3") in pairs
    assert ("--add-data", f"{models / 'qwen3.py'}:mlx_lm/models") in pairs
    assert ("--add-data", f"{implementation / 'build_header.py'}:mlx/include") in pairs
    assert ("--hidden-import", "mlx.include.build_header") not in pairs
    assert "--collect-all mlx" not in script


def test_backend_fingerprint_tracks_packaged_font_bytes(fingerprint_environment):
    root = Path(fingerprint_environment["ROOT_DIR"])
    font = root / "Backend/Core/fonts/fixture.ttf"
    real_font = next((ROOT / "Backend/Core/fonts").rglob("*.ttf"))
    font.write_bytes(real_font.read_bytes())
    before = _fingerprint(fingerprint_environment)
    repeated = _fingerprint(fingerprint_environment)
    font.write_bytes(font.read_bytes() + b"changed-owned-fixture")
    changed = _fingerprint(fingerprint_environment)
    assert before.returncode == repeated.returncode == changed.returncode == 0
    assert before.stdout == repeated.stdout
    assert before.stdout != changed.stdout


def test_backend_fingerprint_sorts_packaged_font_files(fingerprint_environment):
    folder = Path(fingerprint_environment["ROOT_DIR"]) / "Backend/Core/fonts"
    first, second = folder / "a.ttf", folder / "z.ttf"
    first.write_bytes(b"first owned font")
    second.write_bytes(b"second owned font")
    before = _fingerprint(fingerprint_environment)
    first.unlink()
    second.unlink()
    second.write_bytes(b"second owned font")
    first.write_bytes(b"first owned font")
    after = _fingerprint(fingerprint_environment)
    assert before.returncode == after.returncode == 0
    assert before.stdout == after.stdout


@pytest.mark.parametrize(
    "relative",
    ["Resources/backend-protocol.schema.json", "Resources/fixture-syllabus.json"],
)
def test_backend_fingerprint_refuses_missing_required_input(
    fingerprint_environment, relative
):
    (Path(fingerprint_environment["ROOT_DIR"]) / relative).unlink()
    result = _fingerprint(fingerprint_environment)
    assert result.returncode != 0, result.stdout + result.stderr
    assert result.stdout == ""


def test_backend_fingerprint_refuses_syllabus_enumeration_failure(
    fingerprint_environment,
):
    registry = (
        Path(fingerprint_environment["ROOT_DIR"]) / "Backend/Core/generator_registry.py"
    )
    registry.write_text("raise RuntimeError('syllabus enumeration failed')\n")
    result = _fingerprint(fingerprint_environment)
    assert result.returncode != 0, result.stdout + result.stderr
    assert "syllabus enumeration failed" in result.stderr


@pytest.mark.parametrize("relative", ["Resources/board-profiles", "Backend/Core/fonts"])
def test_backend_fingerprint_refuses_file_enumeration_failure(
    fingerprint_environment, relative
):
    folder = Path(fingerprint_environment["ROOT_DIR"]) / relative
    for path in folder.iterdir():
        path.unlink()
    folder.rmdir()
    result = _fingerprint(fingerprint_environment)
    assert result.returncode != 0, result.stdout + result.stderr


def test_backend_fingerprint_ignores_unbundled_font_sources(fingerprint_environment):
    folder = Path(fingerprint_environment["ROOT_DIR"]) / "Backend/Core/fonts"
    before = _fingerprint(fingerprint_environment)
    cache = folder / "__pycache__"
    cache.mkdir()
    (cache / "__init__.pyc").write_bytes(b"fixture bytecode")
    (folder / "README.md").write_text("Fixture provenance", encoding="utf-8")
    after = _fingerprint(fingerprint_environment)
    (folder / "OFL.txt").write_text("Fixture font license", encoding="utf-8")
    license_added = _fingerprint(fingerprint_environment)
    assert before.returncode == after.returncode == license_added.returncode == 0
    assert before.stdout == after.stdout
    assert license_added.stdout != after.stdout


@pytest.mark.parametrize(
    ("build_status", "log_status", "filter_status", "expected_status"),
    [(0, 0, 0, 0), (0, 74, 0, 74), (65, 74, 0, 65), (0, 0, 9, 0)],
)
def test_build_wrapper_preserves_build_failure_and_rejects_log_capture_failure(
    tmp_path: Path,
    build_status: int,
    log_status: int,
    filter_status: int,
    expected_status: int,
) -> None:
    binaries = tmp_path / "bin"
    _executable(
        binaries / "xcodebuild",
        '#!/bin/bash\nprintf "fixture build output\\n"\nexit "$FIXTURE_BUILD_STATUS"\n',
    )
    _executable(
        binaries / "tee",
        '#!/bin/bash\n/usr/bin/tee "$@"\nexit "$FIXTURE_LOG_STATUS"\n',
    )
    _executable(
        binaries / "xcbeautify",
        '#!/bin/bash\n/bin/cat\nexit "$FIXTURE_FILTER_STATUS"\n',
    )
    logs = tmp_path / "logs"
    result = subprocess.run(
        ["/bin/bash", str(SCRIPTS / "xcbuild.sh"), "--label", "fixture", "--", "build"],
        cwd=tmp_path,
        env={
            **os.environ,
            "PATH": str(binaries) + os.pathsep + "/usr/bin:/bin",
            "LOG_DIR": str(logs),
            "CACHE_ROOT": str(tmp_path / "cache"),
            "HOME_PATH": str(tmp_path / "home"),
            "CFFIXED_USER_HOME": str(tmp_path / "home"),
            "TMPDIR": str(tmp_path / "temporary"),
            "FIXTURE_BUILD_STATUS": str(build_status),
            "FIXTURE_LOG_STATUS": str(log_status),
            "FIXTURE_FILTER_STATUS": str(filter_status),
        },
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == expected_status, result.stdout + result.stderr
    if expected_status == 0:
        assert (logs / "build.log").read_text(
            encoding="utf-8"
        ) == "fixture build output\n"
    else:
        assert "xcodebuild succeeded" not in result.stdout


def _dry_run_make(*args: str) -> subprocess.CompletedProcess[str]:
    # Keep release-operator variables from changing the fixture.
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("HEADLESS_BUILD", "SIGNING_", "MAKE"))
    }
    return subprocess.run(
        ["make", "-n", "AGENT_NAME=fixture", *args],
        cwd=ROOT / "macOS",
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )


def test_default_build_keeps_normal_icon_and_release_signing() -> None:
    result = _dry_run_make("build", "SIGNING_IDENTITY=Example Distribution Identity")
    assert result.returncode == 0, result.stderr
    assert 'CODE_SIGN_IDENTITY="Example Distribution Identity"' in result.stdout
    assert "-derivedDataPath build/DerivedData/fixture " in result.stdout
    assert "KELDIN_HEADLESS_BUILD" not in result.stdout
    assert "EXCLUDED_SOURCE_FILE_NAMES" not in result.stdout


@pytest.mark.parametrize("action", ["build", "test", "preflight-app-store"])
def test_headless_build_uses_isolated_paths_and_ad_hoc_signing(action: str) -> None:
    result = _dry_run_make(action, "HEADLESS_BUILD=YES")
    assert result.returncode == 0, result.stderr
    output = result.stdout
    assert "CODE_SIGN_IDENTITY=- CODE_SIGN_STYLE=Manual" in output
    assert "KELDIN_HEADLESS_BUILD=YES" in output
    assert "EXCLUDED_SOURCE_FILE_NAMES='$(inherited) AppIcon.icon'" in output
    assert "DEBUG_INFORMATION_FORMAT=dwarf" in output
    if action == "preflight-app-store":
        label = "fixture-headless-app-store"
        assert "APP_SANDBOX_ENABLED=YES" in output
        assert f"{label}/Build/Products/Release/Keldin.app" in output
    else:
        label = "fixture-headless-direct"
        assert "APP_SANDBOX_ENABLED=NO" in output
    assert f"-derivedDataPath build/DerivedData/{label}" in output
    assert f'LOG_DIR="build/logs/{label}"' in output


@pytest.mark.parametrize(
    "signing_setting",
    [
        "SIGNING_IDENTITY=Example Distribution Identity",
        "SIGNING_STYLE=Automatic",
        "SIGNING_TEAM=EXAMPLE",
        "SIGNING_BUILD_SETTINGS=CODE_SIGN_IDENTITY=other",
    ],
)
def test_headless_build_refuses_distribution_signing(signing_setting: str) -> None:
    result = _dry_run_make("build", "HEADLESS_BUILD=YES", signing_setting)
    assert result.returncode != 0
    assert "ad-hoc verification only" in result.stderr


@pytest.mark.parametrize("unexpected_file", [False, True])
def test_backend_staging_only_discards_finder_metadata(tmp_path, unexpected_file):
    source = (SCRIPTS / "build_backend.sh").read_text()
    start = source.index('mv "$DIST_DIR/KeldinBackend"')
    commands = source[start : source.index("\n\n", start)]
    staging = tmp_path / "dist"
    (staging / "KeldinBackend").mkdir(parents=True)
    (staging / ".DS_Store").touch()
    if unexpected_file:
        (staging / "other").touch()
    target = tmp_path / "installed"
    result = subprocess.run(
        ["/bin/bash", "-eu", "-c", commands],
        env={
            "DIST_DIR": str(staging),
            "BACKEND_DIR": str(target),
            "PATH": "/usr/bin:/bin",
        },
        capture_output=True,
        timeout=5,
    )
    assert target.is_dir()
    if unexpected_file:
        assert result.returncode != 0
        assert (staging / "other").is_file()
    else:
        assert result.returncode == 0
        assert not staging.exists()
