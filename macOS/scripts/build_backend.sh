#!/usr/bin/env bash
# Package and sign the Keldin backend helper used by the native app.

set -euo pipefail

ROOT_DIR="$(cd "$SRCROOT/.." && pwd)"
PYTHON="$ROOT_DIR/.venv/bin/python"
HELPER_DIR="$TARGET_BUILD_DIR/$UNLOCALIZED_RESOURCES_FOLDER_PATH"
WORK_DIR="$DERIVED_FILE_DIR/KeldinBackend"
DIST_DIR="$WORK_DIR/dist"
BACKEND_DIR="$HELPER_DIR/KeldinBackend"
FINGERPRINT_FILE="$BACKEND_DIR/.build-fingerprint"

# Native Apple Intelligence is packaged independently of the frozen Python cache.
"$SRCROOT/scripts/build_apple_intelligence.sh"

if [[ ! -x "$PYTHON" ]]; then
  echo "error: Missing $PYTHON. Create the project virtual environment first." >&2
  exit 1
fi

# Xcode invokes this script from macOS/, so make the repository packages
# importable for registry discovery as well as for PyInstaller itself.
export PYTHONPATH="$ROOT_DIR${PYTHONPATH:+:$PYTHONPATH}"

if ! "$PYTHON" -c 'import PyInstaller' 2>/dev/null; then
  echo "error: PyInstaller is required in .venv (pip install \"pyinstaller>=6.17,<7\")." >&2
  exit 1
fi

if ! MLX_PACKAGE_NAMES="$("$PYTHON" -c '
from Backend.Core.mlx_setup import MLX_PACKAGE_SPECS, mlx_packages_current

if not mlx_packages_current():
    raise SystemExit(1)
print(*(spec.partition("==")[0] for spec in MLX_PACKAGE_SPECS), sep="\n")
')"; then
  echo "error: Pinned Apple MLX packages are missing or out of date in .venv. Run 'make backend-env' before building." >&2
  exit 1
fi

mlx_collection_args() {
  # PyInstaller's --collect-all imports subpackages to enumerate them. Some
  # initialize Metal during import, so enumerate installed files instead.
  "$PYTHON" - <<'PY'
from importlib.machinery import EXTENSION_SUFFIXES
from importlib.util import find_spec
from pathlib import Path

for package in ("mlx", "mlx_lm", "outlines", "outlines_core", "llguidance"):
    spec = find_spec(package)
    if spec is None or not spec.submodule_search_locations:
        raise SystemExit(f"Cannot locate build package {package}.")
    print("--collect-data", package, "--collect-binaries", package, sep="\n")
    modules = {package}
    for location in spec.submodule_search_locations:
        root = Path(location)
        for source in sorted(root.rglob("*")):
            if not source.is_file():
                continue
            relative = source.relative_to(root)
            if source.suffix == ".py":
                # --collect-all also included source as data, not just in PYZ.
                destination = Path(package) / relative.parent
                print("--add-data", f"{source}:{destination}", sep="\n")
                stem = source.stem
            else:
                stem = next(
                    (source.name.removesuffix(suffix) for suffix in EXTENSION_SUFFIXES
                     if source.name.endswith(suffix)),
                    None,
                )
                if stem is None:
                    continue
            parents = relative.parts[:-1]
            if not all(
                (root.joinpath(*parents[:index]) / "__init__.py").is_file()
                for index in range(1, len(parents) + 1)
            ):
                continue
            parts = parents if stem == "__init__" else (*parents, stem)
            if all(part.isidentifier() for part in parts):
                modules.add(".".join((package, *parts)))
    for module in sorted(modules):
        print("--hidden-import", module, sep="\n")
PY
}

font_asset_paths() {
  find "$ROOT_DIR/Backend/Core/fonts" -type f \
    \( -name '*.ttf' -o -name '*.otf' -o -name OFL.txt \) -print0 | sort -z
}

build_fingerprint() {
  # Command substitutions do not reliably inherit errexit. Every input stage
  # must propagate failure explicitly rather than hash an incomplete stream.
  {
    printf '%s\n' \
      "distribution=${DISTRIBUTION_MODE:-direct}" \
      "identity=${EXPANDED_CODE_SIGN_IDENTITY:--}" \
      "architectures=${ARCHS:-arm64}" \
      "deployment=${MACOSX_DEPLOYMENT_TARGET:-unknown}" || return
    "$PYTHON" --version || return
    "$PYTHON" -c 'import PyInstaller; print(PyInstaller.__version__)' || return
    # Requirement ranges can resolve to newer installed versions without any
    # source change. Include their metadata so the cached helper cannot stay stale.
    "$PYTHON" -c '
import importlib.metadata
import json
import re

distributions = sorted(
    (re.sub(r"[-_.]+", "-", item.metadata["Name"]).casefold(), item.version)
    for item in importlib.metadata.distributions()
)
print(json.dumps(distributions, ensure_ascii=True, separators=(",", ":")))
' || return
    shasum \
      "$ROOT_DIR/bridge.py" \
      "$ROOT_DIR/requirements-build.txt" \
      "$ROOT_DIR/macOS/Keldin/KeldinBackend.entitlements" \
      "$ROOT_DIR/macOS/scripts/build_backend.sh" \
      "$ROOT_DIR/Resources/backend-protocol.schema.json" \
      "$ROOT_DIR/Resources/generator-capability.schema.json" \
      "$ROOT_DIR/Resources/empirical-calibration.schema.json" \
      "$ROOT_DIR/Resources/empirical-calibration-policy.json" \
      "$ROOT_DIR/Resources/reference-demand-profiles.json" \
      "$ROOT_DIR/Resources/level-of-response-policies.json" \
      "$ROOT_DIR/Resources/generator-registry.json" \
      "$ROOT_DIR/Resources/layout-master-runtime.json" \
      "$ROOT_DIR/Resources/layout-profiles.json" \
      "$ROOT_DIR/Resources/ollama-model-recommendations.json" || return
    find "$ROOT_DIR/Resources/board-profiles" -type f -name '*.json' -print0 \
      | sort -z \
      | xargs -0 shasum || return
    find "$ROOT_DIR/Resources/france" -type f -name '*.json' -print0 \
      | sort -z \
      | xargs -0 shasum || return
    find "$ROOT_DIR/Backend" -type f -name '*.py' -print0 \
      | sort -z \
      | xargs -0 shasum || return
    font_asset_paths | xargs -0 shasum || return
    # Generator test modules are outside the installed generator packages.
    find "$ROOT_DIR/Resources" -path '*/generator/*' ! -path '*/tests/*' -type f \
      \( -name '*.py' -o -name 'pyproject.toml' \) -print0 \
      | sort -z \
      | xargs -0 shasum || return
    local syllabus_paths
    syllabus_paths="$(
      "$PYTHON" -c \
        'from Backend.Core.generator_registry import generator_capabilities; print(*sorted({item.syllabus_path for item in generator_capabilities().values()}), sep="\n")'
    )" || return
    while IFS= read -r syllabus_path; do
      shasum "$ROOT_DIR/Resources/$syllabus_path" || return
    done <<< "$syllabus_paths"
  } | shasum | awk '{print $1}'
}

CURRENT_FINGERPRINT="$(build_fingerprint)"
if [[ -x "$BACKEND_DIR/KeldinBackend" \
  && -f "$BACKEND_DIR/.built" \
  && -f "$FINGERPRINT_FILE" \
  && "$(<"$FINGERPRINT_FILE")" == "$CURRENT_FINGERPRINT" ]]; then
  echo "Reusing unchanged standalone backend."
  exit 0
fi

rm -rf "$WORK_DIR" "$BACKEND_DIR"
mkdir -p \
  "$DIST_DIR" \
  "$HELPER_DIR" \
  "$WORK_DIR/pyinstaller-config" \
  "$WORK_DIR/matplotlib-cache" \
  "$WORK_DIR/cache"
export PYINSTALLER_CONFIG_DIR="$WORK_DIR/pyinstaller-config"
export MPLCONFIGDIR="$WORK_DIR/matplotlib-cache"
export XDG_CACHE_HOME="$WORK_DIR/cache"

PYINSTALLER_ARGS=(
  --noconfirm
  --clean
  --onedir
  --name KeldinBackend
  --distpath "$DIST_DIR"
  --workpath "$WORK_DIR/work"
  --specpath "$WORK_DIR"
  --paths "$ROOT_DIR"
  --hidden-import keldin_edexcel.cli
  # Test fixtures use a separate reference reader. Never freeze it.
  --exclude-module PIL.ImageMath
  --exclude-module PIL._imagingmath
  --exclude-module pymupdf
  --exclude-module fitz
  --exclude-module pytest
  --exclude-module _pytest
  --exclude-module py
  --collect-all pypdfium2_raw
  --collect-data pypdfium2
  --collect-data pdfminer
  --copy-metadata outlines_core
  # Pydantic's static type-checker plugins pull the mypy tools into PyInstaller.
  --exclude-module pydantic.mypy
  --exclude-module pydantic.v1.mypy
  --add-data "$ROOT_DIR/Resources/layout-master-runtime.json:Resources"
  --add-data "$ROOT_DIR/Resources/layout-profiles.json:Resources"
  --add-data "$ROOT_DIR/Resources/generator-registry.json:Resources"
  --add-data "$ROOT_DIR/Resources/ollama-model-recommendations.json:Resources"
  --add-data "$ROOT_DIR/Resources/backend-protocol.schema.json:Resources"
  --add-data "$ROOT_DIR/Resources/generator-capability.schema.json:Resources"
  --add-data "$ROOT_DIR/Resources/empirical-calibration.schema.json:Resources"
  --add-data "$ROOT_DIR/Resources/empirical-calibration-policy.json:Resources"
  --add-data "$ROOT_DIR/Resources/reference-demand-profiles.json:Resources"
  --add-data "$ROOT_DIR/Resources/level-of-response-policies.json:Resources"
  --add-data "$ROOT_DIR/Resources/board-profiles:Resources/board-profiles"
)

while IFS= read -r -d '' font_asset; do
  relative_font_path="${font_asset#"$ROOT_DIR/"}"
  PYINSTALLER_ARGS+=(--add-data "$font_asset:${relative_font_path%/*}")
done < <(font_asset_paths)

MLX_COLLECTION_ARGS="$(mlx_collection_args)"
while IFS= read -r argument; do
  PYINSTALLER_ARGS+=("$argument")
done <<< "$MLX_COLLECTION_ARGS"

while IFS= read -r package; do
  PYINSTALLER_ARGS+=(--copy-metadata "$package")
done <<< "$MLX_PACKAGE_NAMES"

# UK generation still uses the shared request budget and Ollama transport.
# Keep the archived exam implementation out of the frozen helper.
for source in "$ROOT_DIR"/Backend/Core/france/*.py; do
  module="${source##*/}"
  case "$module" in
    __init__.py|generation_budget.py|network.py) continue ;;
  esac
  PYINSTALLER_ARGS+=(--exclude-module "Backend.Core.france.${module%.py}")
done

while IFS= read -r python_path; do
  PYINSTALLER_ARGS+=(--paths "$ROOT_DIR/Resources/$python_path")
done < <(
  "$PYTHON" -c \
    'from Backend.Core.generator_registry import generator_capabilities; print(*[item.python_path for item in generator_capabilities().values()], sep="\n")'
)

while IFS=$'\t' read -r python_path package; do
  generator_root="$ROOT_DIR/Resources/$python_path"
  while IFS= read -r -d '' module_path; do
    module="${module_path#"$generator_root/"}"
    module="${module%.py}"
    module="${module//\//.}"
    module="${module%.__init__}"
    PYINSTALLER_ARGS+=(--hidden-import "$module")
  done < <(find "$generator_root/$package" -type f -name '*.py' -print0 | sort -z)
done < <(
  "$PYTHON" -c \
    'from Backend.Core.generator_registry import generator_capabilities; print(*[f"{item.python_path}\t{item.package}" for item in generator_capabilities().values()], sep="\n")'
)

while IFS= read -r syllabus_path; do
  destination="Resources/$(dirname "$syllabus_path")"
  PYINSTALLER_ARGS+=(--add-data "$ROOT_DIR/Resources/$syllabus_path:$destination")
done < <(
  "$PYTHON" -c \
    'from Backend.Core.generator_registry import generator_capabilities; print(*[item.syllabus_path for item in generator_capabilities().values()], sep="\n")'
)

KELDIN_PYINSTALLER_NATIVE=1 \
  "$PYTHON" -m PyInstaller "${PYINSTALLER_ARGS[@]}" "$ROOT_DIR/bridge.py"

# The Agg diagram renderer uses Matplotlib's fonts and styles. Sample datasets
# and toolbar artwork are unused by the packaged backend.
MPL_DATA="$DIST_DIR/KeldinBackend/_internal/matplotlib/mpl-data"
rm -rf -- "$MPL_DATA/sample_data" "$MPL_DATA/images"

if ! "$DIST_DIR/KeldinBackend/KeldinBackend" bundle-check \
  > "$WORK_DIR/bundle-check.jsonl"; then
  cat "$WORK_DIR/bundle-check.jsonl" >&2
  echo "error: Packaged backend failed its generator health check." >&2
  exit 1
fi
# Verify bundle contents independently of whether the build session has Metal.
# Exercise mlx-status separately from each signed distribution on a Metal Mac.
if ! "$DIST_DIR/KeldinBackend/KeldinBackend" mlx-runtime-probe --metadata-only; then
  echo "error: Packaged backend is missing pinned Apple MLX package metadata." >&2
  exit 1
fi

# Install the validated staging bundle without leaving a second backend in DerivedData.
mv "$DIST_DIR/KeldinBackend" "$BACKEND_DIR"
rmdir "$DIST_DIR"

find "$BACKEND_DIR/_internal/Resources" -type f -exec chmod 0644 {} +
xattr -cr "$BACKEND_DIR"

SIGN_IDENTITY="${EXPANDED_CODE_SIGN_IDENTITY:--}"
HELPER_EXECUTABLE="$BACKEND_DIR/KeldinBackend"
HELPER_ENTITLEMENTS="$ROOT_DIR/macOS/Keldin/KeldinBackend.entitlements"
find "$BACKEND_DIR" -type f -print0 |
  while IFS= read -r -d '' file; do
    file_kind="$(/usr/bin/file -b "$file")"
    if [[ "$file_kind" == *Mach-O* ]]; then
      codesign_args=(
        --force
        --sign "$SIGN_IDENTITY"
        --timestamp=none
      )
      # Harden distribution helpers. Ad-hoc direct builds cannot satisfy
      # hardened-runtime library validation for PyInstaller's nested dylibs.
      if [[ "${DISTRIBUTION_MODE:-direct}" == "app-store" || "$SIGN_IDENTITY" != "-" ]]; then
        codesign_args+=(--options runtime)
      fi
      if [[ "${DISTRIBUTION_MODE:-direct}" == "app-store" && "$file" == "$HELPER_EXECUTABLE" ]]; then
        codesign_args+=(
          --identifier com.jamesdurup.Keldin.KeldinBackend
          --entitlements "$HELPER_ENTITLEMENTS"
        )
      fi
      /usr/bin/codesign "${codesign_args[@]}" "$file"
    fi
  done

printf '%s\n' "$CURRENT_FINGERPRINT" > "$FINGERPRINT_FILE"
touch "$BACKEND_DIR/.built"
