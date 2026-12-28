from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from tests.support.fixtures import RequestOnlyClient

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = """
from collections.abc import Sequence
from pathlib import Path
from Backend.Core.family_contracts import ArtifactSpec, BuildResult, FamilyAdapter

class Syllabus: pass
class Rule: pass
class Assessment: pass
class Context: pass
class Other: pass

def syllabus(path: Path) -> Syllabus:
    return Syllabus()

def rule(paper: str) -> Rule:
    return Rule()

def build(rule: Rule, syllabus: Syllabus, seed: int | None) -> BuildResult[Assessment, Context]:
    return BuildResult(Assessment(), Context())

def artifacts(assessment: Assessment, context: Context | None, syllabus: Syllabus, paper: str) -> Sequence[ArtifactSpec]:
    return ()

def stem(rule: Rule, paper: str) -> str:
    return paper

adapter = FamilyAdapter[Syllabus, Rule, Assessment, Context](
    id="fixture", subject_label="Fixture", backend_subject="fixture",
    load_message="load", build_message="build", prompt_version="fixture-v1",
    load_syllabus=syllabus, load_rule=rule, build=build,
    artifacts=artifacts, stem=stem,
)
"""


def check(tmp_path, source):
    path = tmp_path / "adapter_contract.py"
    path.write_text(source)
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "mypy",
            "--config-file",
            str(ROOT / "tools/typecheck.ini"),
            "--cache-dir",
            str(tmp_path / "cache"),
            str(path),
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        timeout=30,
    )


def test_generic_adapter_and_wrapped_context_pass_static_checks(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    result = check(tmp_path, FIXTURE)
    assert result.returncode == 0, result.stdout + result.stderr


def test_legacy_direct_assessment_build_passes_static_checks(tmp_path):
    source = FIXTURE.replace(
        "BuildResult[Assessment, Context]:\n    return BuildResult(Assessment(), Context())",
        "Assessment:\n    return Assessment()",
    )
    result = check(tmp_path, source)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    "old,new,hook",
    [
        (
            "def syllabus(path: Path) -> Syllabus:\n    return Syllabus()",
            "def syllabus(path: Path) -> Other:\n    return Other()",
            "load_syllabus",
        ),
        (
            "def rule(paper: str) -> Rule:\n    return Rule()",
            "def rule(paper: str) -> Other:\n    return Other()",
            "load_rule",
        ),
        (
            "BuildResult[Assessment, Context]:\n    return BuildResult(Assessment(), Context())",
            "BuildResult[Other, Context]:\n    return BuildResult(Other(), Context())",
            "build",
        ),
        (
            "def artifacts(assessment: Assessment, context: Context | None",
            "def artifacts(assessment: Assessment, context: Other | None",
            "artifacts",
        ),
        (
            "BuildResult[Assessment, Context]:\n    return BuildResult(Assessment(), Context())",
            "BuildResult[Assessment, Other]:\n    return BuildResult(Assessment(), Other())",
            "build",
        ),
    ],
)
def test_mismatched_family_hook_is_rejected_statically(tmp_path, old, new, hook):
    assert old in FIXTURE
    result = check(tmp_path, FIXTURE.replace(old, new))
    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout.count("error:") == 1, result.stdout
    assert "[arg-type]" in result.stdout and f'Argument "{hook}"' in result.stdout


def test_legacy_module_reexports_the_same_runtime_contracts():
    from Backend.Core import family_adapter, family_contracts

    for name in ("ArtifactSpec", "BuildResult", "FamilyAdapter", "ProgressCallback"):
        assert getattr(family_adapter, name) is getattr(family_contracts, name)


def test_build_result_serialization_and_nullable_context_are_unchanged():
    from dataclasses import FrozenInstanceError, asdict

    from Backend.Core.family_adapter import BuildResult

    assessment = {"paper_id": "fixture", "seed": -123}
    result: BuildResult[dict[str, object], None] = BuildResult(assessment)
    assert asdict(result) == {"assessment": assessment, "context": None}
    attribute = "context"
    with pytest.raises(FrozenInstanceError):
        setattr(result, attribute, "changed")
    contextual = BuildResult(assessment, {"source": "fixture"})
    assert asdict(contextual) == {
        "assessment": assessment,
        "context": {"source": "fixture"},
    }


@pytest.mark.parametrize(
    ("module", "syllabus_path"),
    [
        ("cspapergen.cli", "computer-science/aqa/generator/data/syllabus_seed.json"),
        ("pastpapergen.cli", "economics/edexcel-a/generator/data/syllabus_seed.json"),
    ],
)
@pytest.mark.parametrize("bad_blueprint", [False, True])
def test_specialised_route_validates_blueprint_before_authoring_and_output(
    tmp_path, module, syllabus_path, bad_blueprint
):
    from dataclasses import replace
    from importlib import import_module

    from Backend.Core.family_adapter import BuildResult, run_family_adapter

    adapter = import_module(module).ADAPTER
    improved = []

    def corrupted(paper):
        return paper.model_copy(update={"total_marks": paper.total_marks + 1})

    def build(rule, syllabus, seed):
        paper = adapter.build(rule, syllabus, seed)
        if not bad_blueprint:
            return paper
        if isinstance(paper, BuildResult):
            return replace(paper, assessment=corrupted(paper.assessment))
        return corrupted(paper)

    def improve(paper, *_args):
        improved.append(True)
        return corrupted(paper)

    class NoProvider(RequestOnlyClient):
        model = "test"
        provider = "test"

        def generate_request(self, _request):
            pytest.fail("invalid package contacted a model")

    candidate = replace(
        adapter,
        build=build,
        improve=improve,
        calibrate_difficulty=lambda paper, *_: paper,
    )
    checkpoint = tmp_path / "checkpoint.json"
    with pytest.raises(ValueError, match=r"(?i)(paper total|total marks mismatch)"):
        run_family_adapter(
            candidate,
            paper="2",
            syllabus_path=ROOT / "Resources" / syllabus_path,
            output_dir=tmp_path / "output",
            seed=123,
            model="test",
            dry_run=False,
            client=NoProvider(),
            checkpoint_path=checkpoint,
        )
    assert improved == ([] if bad_blueprint else [True])
    assert not list(tmp_path.rglob("*.pdf"))
    if bad_blueprint:
        assert not checkpoint.with_suffix(".json.lock").exists()


@pytest.mark.parametrize("module", ["cspapergen.cli", "pastpapergen.cli"])
def test_specialised_route_uses_requested_local_model_and_endpoint(module: str) -> None:
    from importlib import import_module

    from Backend.Core.providers import OllamaClient

    factory = import_module(module).ADAPTER.client_factory
    assert factory is not None
    client = factory("fixture:small", "http://127.0.0.1:11435/")
    assert isinstance(client, OllamaClient)
    assert client.provider == "ollama"
    assert client.model == "fixture:small"
    assert client.base_url == "http://127.0.0.1:11435"
    assert client.api_key == ""
