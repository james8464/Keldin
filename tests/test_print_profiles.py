from __future__ import annotations

import json
from importlib import import_module
from pathlib import Path

import pymupdf as fitz
import pytest

from Backend.Core.pdf_accessibility import add_page_structure_tree
from Backend.Core.pdf_validation import extract_pdf_evidence
from tools.paper_fidelity_audit import (
    PrintProfile,
    _print_configuration_sha256,
    _print_policy_failures,
    load_print_profile,
)

ROOT = Path(__file__).resolve().parents[1]


def test_print_profiles_define_ci_and_final_qualification_resolutions() -> None:
    profiles = json.loads(
        (ROOT / "Resources" / "print-profiles.json").read_text(encoding="utf-8")
    )

    assert profiles["schema_version"] == 1
    assert profiles["profiles"]["ci"]["dpi"] == 300
    assert profiles["profiles"]["qualification"]["dpi"] == 600
    assert profiles["profiles"]["qualification"]["scale_percent"] == 100
    assert profiles["profiles"]["qualification"]["non_printable_margin_mm"] > 0
    assert profiles["profiles"]["qualification"]["minimum_rule_pt"] > 0

    loaded = load_print_profile(
        ROOT / "Resources" / "print-profiles.json",
        "qualification",
    )
    assert loaded == PrintProfile(
        dpi=600,
        scale_percent=100,
        non_printable_margin_mm=5.0,
        monochrome=True,
        minimum_rule_pt=0.35,
        minimum_contrast_ratio=4.5,
        minimum_reading_order_score=0.95,
        require_embedded_fonts=True,
        require_tags=True,
    )


@pytest.mark.parametrize("name", ["ci", "qualification"])
def test_release_floors_bind_documented_print_configurations(name: str) -> None:
    config = load_print_profile(ROOT / "Resources" / "print-profiles.json", name)
    thresholds = json.loads(
        (ROOT / "Resources" / "fidelity-thresholds.json").read_text()
    )

    identity = thresholds["accepted_comparison_profiles"][name]
    assert identity["perceptual_dpi"] == config.dpi
    assert identity["configuration_sha256"] == _print_configuration_sha256(config)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("minimum_reading_order_score", float("nan")),
        ("non_printable_margin_mm", float("inf")),
        ("minimum_rule_pt", float("-inf")),
        ("require_tags", "false"),
        ("dpi", 300.5),
        ("scale_percent", "100"),
        ("additional_setting", True),
    ],
)
def test_print_profile_rejects_nonfinite_or_coerced_settings(
    tmp_path: Path, field: str, value: object
) -> None:
    from_file = ROOT / "Resources" / "print-profiles.json"
    profiles = json.loads(from_file.read_text())
    profiles["profiles"]["ci"][field] = value
    config = tmp_path / "profiles.json"
    config.write_text(json.dumps(profiles))

    with pytest.raises(ValueError, match="invalid print profile: ci"):
        load_print_profile(config, "ci")


@pytest.mark.parametrize(
    ("subject", "module", "code", "number", "marker_page"),
    [
        ("accounting", "aqaaccountgen", "7127", 1, 32),
        ("accounting", "aqaaccountgen", "7127", 2, 30),
        ("business", "aqabizgen", "7132", 1, 27),
        ("business", "aqabizgen", "7132", 2, 21),
        ("business", "aqabizgen", "7132", 3, 24),
        ("economics", "aqaecongen", "7136", 1, None),
        ("economics", "aqaecongen", "7136", 2, None),
        ("economics", "aqaecongen", "7136", 3, None),
    ],
)
def test_aqa_question_footer_follows_body_without_repainting_cover_or_answer_leaf(
    tmp_path: Path,
    subject: str,
    module: str,
    code: str,
    number: int,
    marker_page: int | None,
) -> None:
    rules = import_module(f"{module}.configs").RULES
    generator = import_module(f"{module}.generator")
    renderer = import_module(f"{module}.render_pdf")
    syllabus_module = import_module(f"{module}.syllabus")
    syllabus = syllabus_module.load_syllabus(
        ROOT / "Resources" / subject / "aqa" / "generator" / "data" / "syllabus.json"
    )
    paper = generator.build_paper(rules[f"paper_{number}"], syllabus, 123)
    path = tmp_path / "paper.pdf"
    renderer.render_question_paper(paper, path)

    legacy_footer = f"PRACTICE/{code}/{number}"
    with fitz.open(path) as document:
        assert not document[0].search_for(legacy_footer)
        page = document[2]
        lines = page.get_text(sort=False).splitlines()
        assert lines[0] == "3"
        footer = page.search_for(legacy_footer)[0]
        if subject != "economics" or number == 3:
            # The paper code sits just above the barcode caption. Emit both
            # after the body, in the same vertical order as their print boxes.
            assert lines[-3:] == ["Turn over >", legacy_footer, "03"]
            assert (footer.x1, footer.y0) == pytest.approx((538.6, 815.74), abs=0.3)
            assert not document[1].search_for("Turn over >")
            assert document[1].get_text().splitlines()[-2:] == [legacy_footer, "02"]
            caption = page.search_for("03")[-1]
            assert footer.y0 < caption.y0
            assert (caption.x0, caption.y0) == pytest.approx((72.55, 816.68), abs=0.3)
        else:
            assert lines[-2:] == ["Turn over >", legacy_footer]
            expected_y = 816.19
            assert (footer.x0, footer.y0) == pytest.approx((39.69, expected_y), abs=0.3)
        if marker_page is not None:
            marker_lines = document[marker_page - 1].get_text(sort=False).splitlines()
            assert marker_lines[-3:] == [
                "END OF QUESTIONS",
                legacy_footer,
                str(marker_page),
            ]
        if subject != "economics" or number == 3:
            leaf = document[-2]
            assert leaf.search_for("Additional page, if required")
            assert not leaf.search_for(legacy_footer)
            assert not leaf.search_for("Turn over >")
            assert (
                f"{code}/{number} • {leaf.number + 1} • UNOFFICIAL PRACTICE"
                in leaf.get_text()
            )
            if subject in {"accounting", "business"}:
                # The leaf has its own margin warning, not a second one from
                # the body page that would survive in text extraction.
                assert leaf.get_text(sort=False).count("Do not") == 1
                assert "Do not" in page.get_text(sort=False)


def test_tagged_misorder_still_fails_the_existing_print_profile(tmp_path: Path) -> None:
    path = tmp_path / "tagged-misorder.pdf"
    with fitz.open() as document:
        page = document.new_page()
        page.insert_text((72, 170), "Lower block first")
        page.insert_text((72, 72), "Upper block second")
        document.save(path)
    profile = load_print_profile(
        ROOT / "Resources" / "print-profiles.json", "qualification"
    )
    before = extract_pdf_evidence(path)
    add_page_structure_tree(path)
    after = extract_pdf_evidence(path)

    assert before["tagged"] is False
    assert after["tagged"] is True
    assert (
        before["pages"][0]["reading_order_score"]
        == after["pages"][0]["reading_order_score"]
    )
    assert (
        "page 1 has unstable content-block geometric order; manual reading-order review required"
        in _print_policy_failures(after, profile)
    )
    assert "document has no PDF structure tree" not in _print_policy_failures(
        after, profile
    )
