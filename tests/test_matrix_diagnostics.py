from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from typing import Literal

import pytest

from Backend.Core.subjects.ocr_economics_choices import (
    ocr_calculation_case,
    seeded_calculation_inputs,
)
from Backend.Core.subjects.selected_response import selected_response_contract
from tools import matrix_diagnostics as diagnostics

ROUTE = "economics_ocr:3"


def _report(
    root,
    seed,
    *,
    runtime="a",
    source="source",
    passed=True,
    preview=True,
    bad_key=False,
):
    root.mkdir()
    model = {
        "preview": preview,
        "provider": None if preview else "ollama",
        "model": None if preview else "tiny:4b",
    }
    sample = {**model, "seed": seed, "model_digest": None if preview else "d" * 64}
    row = {
        **sample,
        "id": ROUTE,
        "backend_subject": "economics_ocr",
        "paper": "3",
        "request_identity": {
            **sample,
            "version": 2 if preview else 3,
            "job": ROUTE,
            "runtime_sha256": runtime * 64,
        },
        "passed": passed,
        "status": "completed",
        "generation_passed": passed,
        "reference_demand_passed": passed,
        "duration_seconds": seed,
        "peak_backend_rss_bytes": 100 * seed,
    }
    if passed:
        family: Literal["consumer_price_inflation"] = "consumer_price_inflation"
        inputs = seeded_calculation_inputs(family, 1)
        case = ocr_calculation_case(family, inputs)
        part = {
            "kind": "multiple_choice",
            "marks": 1,
            "prompt": case.prompt,
            "choices": list(case.choices),
            "correct_choice": int(bad_key),
            "mark_scheme": [case.choices[int(bad_key)]],
            "task_operation": "transform",
            "authoring_context": {
                "selected_response_contract": selected_response_contract(
                    family, inputs={**inputs}
                )
            },
        }
        item = {
            **part,
            "id": "5@sections.0.options.4.questions.0",
            "subject": "economics_ocr",
            "difficulty_candidate_projection": {
                "identity_content": {"part": part, "parent_source": source}
            },
        }
        package = {
            **model,
            "subject": "economics_ocr",
            "paper": "3",
            "seed": seed,
            "items": [item],
        }
        artifact = root / "package.json"
        artifact.write_text(json.dumps(package))
        row.update(
            files={"assessment_package": str(artifact)},
            artifact_sha256={
                "assessment_package": hashlib.sha256(artifact.read_bytes()).hexdigest()
            },
        )
    path = root / "matrix-report.json"
    path.write_text(json.dumps({**model, "schema_version": 1, "results": [row]}))
    return path


def test_repeated_stems_and_repeated_whole_items_are_separate(tmp_path):
    a = _report(tmp_path / "a", 1)
    b = _report(tmp_path / "b", 2, source="other")
    c = _report(tmp_path / "c", 3)
    result = diagnostics.diagnose([a, b, c])
    route = result["routes"][ROUTE]
    assert (
        route["same_prompt"] == route["shared_slots"] == route["repeat_instances"] == 1
    )
    assert route["same_content"] == 0
    assert route["key_matches"] == route["checked_keys"] == 3
    assert route["invalid_trials"] == 9 and route["invalid_accepts"] == 0
    assert route["median_seconds"] == 2
    assert route["peak_backend_rss_bytes"] == 300
    assert result["total"]["passed"] == 3
    assert result["routes"]["accounting_aqa:1"]["success_rate"] is None
    assert not result["release_matrix_sha256"]
    assert "consumer price" not in json.dumps(result)
    assert diagnostics.diagnose([a, c])["total"]["same_content"] == 1


def test_replay_detects_wrong_retained_key(tmp_path):
    result = diagnostics.diagnose([_report(tmp_path / "bad", 1, bad_key=True)])
    assert result["total"]["checked_keys"] == 1
    assert result["total"]["key_matches"] == 0
    assert result["total"]["invalid_trials"] == 0


def test_replay_measures_false_accepts(tmp_path, monkeypatch):
    monkeypatch.setattr(
        diagnostics, "require_solution_matches_scheme", lambda *args, **kwargs: None
    )
    result = diagnostics.diagnose([_report(tmp_path / "permissive", 1)])
    assert result["routes"][ROUTE]["invalid_accept_rate"] == 1


def test_failed_live_and_partial_reports_are_not_release_proof(tmp_path):
    failed = _report(tmp_path / "failed", 1, preview=False, passed=False)
    partial = _report(tmp_path / "partial", 2, preview=False)
    result = diagnostics.diagnose([failed, partial])
    assert result["routes"][ROUTE]["success_rate"] == 0.5
    assert result["release_matrix_sha256"] == []
    assert result["total"]["papers"] == 2
    assert result["total"]["passed"] == 1
    assert result["total"]["shared_slots"] == 0


def test_repeated_seeds_mixed_runtime_and_edited_packages_refused(tmp_path):
    a = _report(tmp_path / "a", 1)
    b = _report(tmp_path / "b", 2, runtime="b")
    with pytest.raises(ValueError, match="repeated seed"):
        diagnostics.diagnose([a, a])
    with pytest.raises(ValueError, match="runtime"):
        diagnostics.diagnose([a, b])
    (a.parent / "package.json").write_text("{}")
    with pytest.raises(ValueError, match="digest mismatch"):
        diagnostics.diagnose([a])
    payload = json.loads(b.read_bytes())
    payload["results"][0]["files"]["assessment_package"] = str(
        a.parent / "package.json"
    )
    b.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="outside"):
        diagnostics.diagnose([b])


def test_regressions_need_paired_seeds_and_fail_on_lost_coverage(tmp_path):
    a = _report(tmp_path / "a", 1)
    b = _report(tmp_path / "b", 2, source="other")
    baseline = diagnostics.diagnose([a, b])
    assert diagnostics.regressions(baseline, baseline, 1) == []
    changed = deepcopy(baseline)
    route = changed["routes"][ROUTE]
    route["peak_backend_rss_bytes"] *= 2
    assert diagnostics.regressions(changed, baseline) == []
    assert "peak_backend_rss" in diagnostics.regressions(changed, baseline, 1.1)[0]
    route["same_content"] = 1
    assert "same_content" in diagnostics.regressions(changed, baseline)[0]
    route["passed_seeds"] = [1]
    assert "failed" in diagnostics.regressions(changed, baseline)[0]
    with pytest.raises(ValueError, match="unmatched seed"):
        diagnostics.regressions(diagnostics.diagnose([a]), baseline)
    with pytest.raises(ValueError, match="same execution"):
        diagnostics.regressions({**changed, "preview": False}, baseline)


@pytest.mark.parametrize("key, value", [("preview", 1), ("seed", True)])
def test_identity_rejects_boolean_integer_aliases(tmp_path, key, value):
    path = _report(tmp_path / "run", 1)
    report = json.loads(path.read_bytes())
    report["results"][0]["request_identity"][key] = value
    path.write_text(json.dumps(report))
    with pytest.raises(ValueError, match="identity"):
        diagnostics.diagnose([path])
