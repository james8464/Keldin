from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from Backend.Core.model_recommendations import (
    MODEL_RECOMMENDATIONS_PATH,
    default_ollama_model,
    parse_model_recommendations,
)


def payload() -> dict[str, Any]:
    return json.loads(MODEL_RECOMMENDATIONS_PATH.read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("available_gib", "disk_gib", "fitting"),
    [
        (6, 20, ["qwen3.5:4b-q4_K_M", "qwen3.5:2b-q4_K_M"]),
        (4, 20, ["qwen3.5:2b-q4_K_M"]),
        (6, 3, ["qwen3.5:2b-q4_K_M"]),
        (6, 2, []),
    ],
)
def test_live_guidance_checks_headroom_and_disk(
    monkeypatch, available_gib, disk_gib, fitting
):
    from Backend.Core import ollama_admission
    from Backend.Core.model_recommendations import handle_local_model_guidance

    gib = 1 << 30
    events = []
    monkeypatch.setattr(ollama_admission, "_checked_physical_memory", lambda: 18 * gib)
    monkeypatch.setattr(
        ollama_admission, "_headroom_snapshot", lambda _: available_gib * gib
    )
    monkeypatch.setattr(
        "shutil.disk_usage", lambda _: SimpleNamespace(free=disk_gib * gib)
    )
    monkeypatch.setattr(ollama_admission, "_model_metadata", lambda *_: [])
    monkeypatch.setattr(
        "Backend.Core.events.emit", lambda kind, **data: events.append((kind, data))
    )
    assert handle_local_model_guidance(None) == 0
    [(kind, report)] = events
    assert kind == "model_guidance"
    assert report["conditions_verified"]
    assert report["prefer_cloud"] is (not fitting)
    assert report.get("reason_code") == (None if fitting else "no_model_fits")
    assert [row["model"] for row in report["recommendations"]] == [
        "gemma4:12b",
        "qwen3.5:9b-q4_K_M",
        "qwen2.5:7b",
        "qwen3.5:4b-q4_K_M",
        "qwen3.5:2b-q4_K_M",
    ]
    assert [
        row["model"] for row in report["recommendations"] if row["estimated_fit_now"]
    ] == fitting
    assert not any(row["quality_verified"] for row in report["recommendations"])


@pytest.mark.parametrize(
    ("catalogue", "headroom_gib", "fits"),
    [
        ("installed", 7, True),
        ("installed", 4, False),
        ("larger-variant", 7, False),
        ("absent", 7, False),
        ("unavailable", 7, False),
        ("remote", 7, False),
        ("remote-only-model", 7, False),
        ("ambiguous", 7, False),
        ("conflicting-alias", 7, False),
        ("malformed-size", 7, False),
        ("bad-digest", 7, False),
    ],
)
def test_fit_guidance_only_waives_download_space_for_verified_installed_model(
    monkeypatch, catalogue, headroom_gib, fits
):
    from Backend.Core import ollama_admission
    from Backend.Core.model_recommendations import handle_local_model_guidance

    gib = 1 << 30
    model = "qwen3.5:4b-q4_K_M"
    installed: dict[str, Any] = {
        "name": model,
        "model": model,
        "size": 3 * gib,
        "digest": "a" * 64,
    }
    if catalogue == "larger-variant":
        installed["size"] = 6 * gib
    if catalogue == "remote":
        installed["remote_host"] = "https://ollama.com"
    if catalogue == "remote-only-model":
        installed["remote_model"] = "remote-model"
    if catalogue == "conflicting-alias":
        installed["model"] = "other:latest"
    if catalogue == "malformed-size":
        installed["size"] = True
    if catalogue == "bad-digest":
        installed["digest"] = "bad"

    calls = []

    def metadata(endpoint, route):
        calls.append((endpoint, route))
        if catalogue == "unavailable":
            raise ollama_admission.ResourceAdmissionError("No local server")
        if catalogue == "absent":
            return []
        if catalogue == "ambiguous":
            return [installed, {**installed, "digest": "b" * 64}]
        return [installed]

    monkeypatch.setattr(ollama_admission, "_model_metadata", metadata)
    monkeypatch.setattr(ollama_admission, "_checked_physical_memory", lambda: 18 * gib)
    monkeypatch.setattr(
        ollama_admission, "_headroom_snapshot", lambda _: headroom_gib * gib
    )
    monkeypatch.setattr("shutil.disk_usage", lambda _: SimpleNamespace(free=gib))
    events = []
    monkeypatch.setattr(
        "Backend.Core.events.emit", lambda kind, **data: events.append((kind, data))
    )
    assert handle_local_model_guidance(None) == 0
    assert calls == [("http://127.0.0.1:11434", "tags")]
    [(kind, report)] = events
    assert kind == "model_guidance" and report["conditions_verified"]
    picked = next(row for row in report["recommendations"] if row["model"] == model)
    assert picked["estimated_fit_now"] is fits
    assert picked["quality_verified"] is False
    if catalogue in {"installed", "larger-variant"}:
        assert picked["estimated_download_bytes"] == 0
        assert picked["estimated_required_memory_bytes"] == installed["size"] + 2 * gib
    else:
        assert picked["estimated_download_bytes"] > 0


def test_recommendation_registry_is_contiguous_and_owns_cli_default() -> None:
    recommendations = parse_model_recommendations(payload())

    assert recommendations.default_model == default_ollama_model()
    assert recommendations.tiers[0].minimum_memory_gb == 0
    assert [
        (tier.minimum_memory_gb, tier.maximum_memory_gb)
        for tier in recommendations.tiers
    ] == [(0, 12), (12, 16), (16, 20), (20, 24), (24, None)]
    assert recommendations.tiers[-1].maximum_memory_gb is None
    assert "results" in recommendations.other_model_warning.casefold()


def test_cli_default_fits_the_serial_budget_on_an_eight_gib_mac(monkeypatch):
    from Backend.Core import ollama_admission as admission

    compact = parse_model_recommendations(payload()).tiers[0]
    assert default_ollama_model() == compact.model
    monkeypatch.setattr(admission, "_memory_snapshot", lambda: (8 * admission.GIB, 1))
    monkeypatch.setattr(admission, "_headroom_snapshot", lambda _: 4 * admission.GIB)
    monkeypatch.setattr(
        admission, "_installed_model_state", lambda *_: (compact.download_bytes, False)
    )
    admission.require_local_ollama_capacity("http://127.0.0.1:11434", compact.model)


def test_recommendation_registry_rejects_memory_gaps() -> None:
    value = copy.deepcopy(payload())
    value["tiers"][1]["minimum_memory_gb"] = 13

    with pytest.raises(ValueError, match="contiguous"):
        parse_model_recommendations(value)


@pytest.mark.parametrize("version", [True, 1.0, "1"])
def test_schema_version_requires_an_integer(version: object) -> None:
    value = payload()
    value["schema_version"] = version
    with pytest.raises(ValueError, match="schema"):
        parse_model_recommendations(value)


@pytest.mark.parametrize("flag", ["false", "true", 0, 1, None, [], {}])
def test_qualification_flag_is_not_coerced(flag: object) -> None:
    value = payload()
    value["tiers"][0]["validated_for_full_matrix"] = flag
    with pytest.raises(ValueError, match="validated_for_full_matrix"):
        parse_model_recommendations(value)


def test_missing_qualification_flag_is_rejected() -> None:
    value = payload()
    del value["tiers"][0]["validated_for_full_matrix"]
    with pytest.raises(ValueError, match="validated_for_full_matrix"):
        parse_model_recommendations(value)


def test_boolean_memory_is_not_a_zero_gb_boundary() -> None:
    value = payload()
    value["tiers"][0]["minimum_memory_gb"] = False
    with pytest.raises(ValueError, match="minimum_memory_gb"):
        parse_model_recommendations(value)


def test_infinite_memory_boundary_cannot_form_a_valid_partition() -> None:
    value = payload()
    value["tiers"][0]["maximum_memory_gb"] = float("inf")
    value["tiers"][1]["minimum_memory_gb"] = float("inf")
    with pytest.raises(ValueError, match="memory_gb"):
        parse_model_recommendations(value)


@pytest.mark.parametrize("field", ["minimum_memory_gb", "maximum_memory_gb"])
@pytest.mark.parametrize(
    "boundary", [True, float("nan"), float("inf"), -float("inf"), 10**400]
)
def test_memory_boundaries_are_finite_numbers(field: str, boundary: object) -> None:
    value = payload()
    value["tiers"][0][field] = boundary
    with pytest.raises(ValueError, match=field):
        parse_model_recommendations(value)


def test_finite_fractional_memory_boundaries_remain_valid() -> None:
    value = payload()
    value["tiers"][0]["maximum_memory_gb"] = 11.5
    value["tiers"][1]["minimum_memory_gb"] = 11.5
    parsed = parse_model_recommendations(value)
    assert parsed.tiers[0].maximum_memory_gb == 11.5
    assert parsed.tiers[1].minimum_memory_gb == 11.5


@pytest.mark.parametrize("flag", [True, False])
def test_typed_qualification_flags_are_preserved(flag: bool) -> None:
    value = payload()
    value["tiers"][0]["validated_for_full_matrix"] = flag
    assert parse_model_recommendations(value).tiers[0].validated_for_full_matrix is flag


def test_default_model_must_be_a_declared_recommendation() -> None:
    value = copy.deepcopy(payload())
    value["default_model"] = "undeclared:model"

    with pytest.raises(ValueError, match="default_model"):
        parse_model_recommendations(value)


def test_unqualified_tiers_do_not_claim_comparative_quality() -> None:
    document = payload()
    assert all(tier["validated_for_full_matrix"] is False for tier in document["tiers"])
    copy = " ".join(
        f"{tier['title']} {tier['detail']} {tier['quality_note']}"
        for tier in document["tiers"]
    ).casefold()
    assert "best balance" not in copy
    assert "recommended for paper quality" not in copy


def test_warning_separates_memory_from_paper_review() -> None:
    warning = payload()["other_model_warning"].casefold()
    assert "tuned and checked" not in warning
    assert "memory" in warning
    assert "not passed a complete paper-quality review" in warning


def test_model_guide_does_not_promise_output_correctness() -> None:
    root = Path(__file__).resolve().parents[1]
    view = (
        root / "macOS/Keldin/Features/Onboarding/WelcomeHelpViews.swift"
    ).read_text()
    assert "It follows the app’s exact JSON schemas" not in view
    assert "It has enough reasoning capacity" not in view
    assert "for the intended quality level" not in view
    assert "Invalid output can stop generation." in view


def test_resource_backed_guidance_has_french_translations() -> None:
    root = Path(__file__).resolve().parents[1]
    catalogue = json.loads((root / "macOS/Keldin/Localizable.xcstrings").read_text())[
        "strings"
    ]
    document = payload()
    keys = [
        document["other_model_warning"],
        "About %@ GB download · up to %@ tokens in serial mode",
    ]
    for tier in document["tiers"]:
        keys.extend(tier[field] for field in ["title", "detail", "quality_note"])
    for key in keys:
        french = catalogue[key]["localizations"]["fr"]["stringUnit"]
        assert french["state"] == "translated"
        assert french["value"].strip() and french["value"] != key


def test_provider_subtitle_uses_a_localised_resource() -> None:
    root = Path(__file__).resolve().parents[1]
    settings = (root / "macOS/Keldin/Features/Settings/SettingsPane.swift").read_text()
    assert "application.aiProvider.subtitleResource" in settings


def test_help_formats_dynamic_values_from_selected_language() -> None:
    root = Path(__file__).resolve().parents[1]
    help_view = (
        root / "macOS/Keldin/Features/Onboarding/WelcomeHelpViews.swift"
    ).read_text()
    assert "downloadResource(locale: selectedLocale" in help_view
    assert "private var currentMemoryResource: LocalizedStringResource" in help_view


def test_guidance_checks_cache_parent_volume_when_models_folder_is_missing(
    tmp_path, monkeypatch
):
    from Backend.Core import ollama_admission
    from Backend.Core.model_recommendations import handle_local_model_guidance

    cache_parent = tmp_path / ".ollama"
    cache_parent.mkdir()
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(ollama_admission, "_checked_physical_memory", lambda: 18 << 30)
    monkeypatch.setattr(ollama_admission, "_headroom_snapshot", lambda _: 8 << 30)
    monkeypatch.setattr(ollama_admission, "_model_metadata", lambda *_: [])
    paths = []

    def disk_usage(path):
        paths.append(path)
        return SimpleNamespace(free=1 << 30)

    monkeypatch.setattr("shutil.disk_usage", disk_usage)
    assert handle_local_model_guidance(None) == 0
    assert paths == [cache_parent]


@pytest.mark.parametrize(
    "pressure,headroom,disk_issue,reason",
    [
        (None, 8, None, "memory_sensor_unavailable"),
        (2, 8, None, "memory_pressure_high"),
        (4, 8, None, "memory_pressure_high"),
        (1, None, None, "headroom_unavailable"),
        (1, 8, "denied_probe", "storage_unavailable"),
        (1, 8, "denied_cache", "storage_unavailable"),
        (1, 8, "dangling_cache", "storage_unavailable"),
        (1, 1, None, "no_model_fits"),
    ],
)
def test_live_guidance_distinguishes_local_readiness_outcomes(
    tmp_path, monkeypatch, capsys, pressure, headroom, disk_issue, reason
):
    from Backend.Core import ollama_admission
    from Backend.Core.model_recommendations import handle_local_model_guidance

    gib = 1 << 30
    cache = tmp_path / ".ollama" / "models"
    if disk_issue == "dangling_cache":
        cache.parent.mkdir()
        cache.symlink_to(tmp_path / "unmounted-volume", target_is_directory=True)
    real_stat = Path.stat

    def stat(path, **kwargs):
        if disk_issue == "denied_cache" and path == cache:
            raise PermissionError("private cache path")
        return real_stat(path, **kwargs)

    def disk_usage(path):
        if disk_issue == "denied_probe":
            raise PermissionError("private disk error")
        if disk_issue in {"denied_cache", "dangling_cache"}:
            pytest.fail("Cannot use parent free space to credit an inaccessible cache")
        return SimpleNamespace(free=20 * gib)

    monkeypatch.setattr(ollama_admission.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(Path, "stat", stat)
    monkeypatch.setattr("shutil.disk_usage", disk_usage)
    monkeypatch.setattr(
        ollama_admission, "_memory_snapshot", lambda: (18 * gib, pressure)
    )
    monkeypatch.setattr(
        ollama_admission,
        "_headroom_snapshot",
        lambda _: None if headroom is None else headroom * gib,
    )
    monkeypatch.setattr(ollama_admission, "_model_metadata", lambda *_: [])
    assert handle_local_model_guidance(None) == 0
    raw = capsys.readouterr().out
    event = json.loads(raw)
    assert "private" not in raw
    assert event["type"] == "model_guidance"
    assert event["reason_code"] == reason
    assert event["prefer_cloud"] is True
    assert event["conditions_verified"] is (reason == "no_model_fits")
    if event["conditions_verified"]:
        assert event["recommendations"]
        assert not any(row["estimated_fit_now"] for row in event["recommendations"])
        assert not any(row["quality_verified"] for row in event["recommendations"])
    else:
        assert event["recommendations"] == []
    schema_path = MODEL_RECOMMENDATIONS_PATH.with_name("backend-protocol.schema.json")
    validator = Draft202012Validator(
        json.loads(schema_path.read_text(encoding="utf-8"))
    )
    validator.validate(event)
    del event["reason_code"]  # Older v2 helpers did not emit it.
    validator.validate(event)
