import hashlib
import json
from pathlib import Path
from unittest.mock import patch

import pymupdf as fitz
import pytest
from PIL import Image

from tools.paper_fidelity_audit import (
    CONTACT_PAGE_WIDTH,
    KNOWN_REFERENCE_MUPDF_DIAGNOSTICS,
    ROLE_WEIGHTS,
    PageEvidence,
    PageRoleMatcher,
    PrintProfile,
    RoleMatch,
    _compact_profile,
    _comparison_identity,
    _document_page_roles,
    _document_result,
    _font_family,
    _generated_document,
    _geometry_scores,
    _grid_dimensions,
    _matrix_documents,
    _metric_callout,
    _perceptual_page_comparisons,
    _print_policy_failures,
    _reference_peers,
    _registered_page_comparison,
    _render_page_pixmap,
    _role_matches,
    _role_scores,
    _supplementary_print_evidence,
    audit,
    classify_page_role,
    load_print_profile,
    main,
    profile,
    validate_thresholds,
    write_contact_sheets,
    write_worst_page_sheets,
)

ROOT = Path(__file__).resolve().parents[1]


def test_open_metric_compatible_fonts_match_reference_families() -> None:
    assert _font_family("Arimo-Bold") == _font_family("Arial-BoldMT")
    assert _font_family("Tinos-Italic") == _font_family("TimesNewRomanPS-ItalicMT")


def test_fidelity_summary_retains_order_evidence_provenance(tmp_path: Path) -> None:
    path = tmp_path / "paper.pdf"
    with fitz.open() as document:
        page = document.new_page()
        page.insert_text((72, 72), "Question paper")
        document.save(path)
    measured = profile(path)
    original = path.read_bytes()

    result = _document_result(
        path,
        path,
        {"generated": measured, "reference": measured},
        perceptual_dpi=36,
    )

    summary = result["print_evidence"]
    assert summary["extractor_schema_version"] == 2
    assert summary["reading_order_basis"] == "content_block_geometry_v1"
    assert summary["semantic_order"] == "not_assessed"
    assert path.read_bytes() == original


@pytest.mark.parametrize("page_numbers", [[], [2], [1, 1], [2, 1]])
def test_incomplete_or_misaligned_generated_print_evidence_is_refused(
    tmp_path: Path, page_numbers: list[int]
) -> None:
    path = tmp_path / "generated.pdf"
    with fitz.open() as document:
        for _ in range(2):
            document.new_page().insert_text((42, 72), "Question paper")
        document.save(path)
    measured = profile(path)
    evidence = {"pages": [{"page": i} for i in page_numbers]}
    with (
        patch("tools.paper_fidelity_audit.extract_pdf_evidence", return_value=evidence),
        pytest.raises(ValueError, match="print evidence"),
    ):
        _document_result(
            path,
            path,
            {"generated": measured, "reference": measured},
            perceptual_dpi=0,
        )


def test_missing_matched_print_page_cannot_be_scored(tmp_path: Path) -> None:
    from tools.paper_fidelity_audit import _matched_print_scores

    path = tmp_path / "paper.pdf"
    with fitz.open() as document:
        document.new_page()
        document.save(path)
    for index in (-1, 1):
        match = RoleMatch(0, index, "cover", 1.0, str(path))
        with pytest.raises(ValueError, match="Missing print evidence"):
            _matched_print_scores(path, [path], [match], 4.2)


def test_reference_print_comparison_uses_the_same_reader_for_both_pages(
    tmp_path: Path,
) -> None:
    from Backend.Core.pdf_validation import extract_pdf_evidence

    paper = tmp_path / "generated.pdf"
    reference = tmp_path / "reference.pdf"
    with fitz.open() as document:
        document.new_page().insert_text((42, 72), "Question paper")
        document.save(paper)
    original = paper.read_bytes()
    reference.write_bytes(original)
    measured = profile(paper)

    # The generated-document validator may have no page records for public
    # reference files that the audit reader can display and print.
    def generated_only(path, **kwargs):
        return extract_pdf_evidence(path, **kwargs) if path == paper else {"pages": []}

    with patch(
        "tools.paper_fidelity_audit.extract_pdf_evidence", side_effect=generated_only
    ):
        result = _document_result(
            paper,
            reference,
            {"generated": measured, "reference": measured},
            perceptual_dpi=0,
        )
    assert result["page_comparisons"][0]["print_scores"]["baseline"] == 1
    assert result["print_evidence"]["page_count"] == 1
    assert paper.read_bytes() == reference.read_bytes() == original


def test_comparison_opens_each_reference_once_and_honours_empty_matches(
    tmp_path: Path,
) -> None:
    generated, reference = tmp_path / "paper.pdf", tmp_path / "reference.pdf"
    with fitz.open() as document:
        for index in range(2):
            document.new_page(width=120, height=150).insert_text(
                (20, 45), f"Page {index}"
            )
        document.save(generated)
    reference.write_bytes(generated.read_bytes())

    with patch("tools.paper_fidelity_audit.fitz.open", wraps=fitz.open) as opened:
        pairs = [RoleMatch(i, i, "question_content", 1.0) for i in range(2)]
        scores = _perceptual_page_comparisons(
            generated, reference, dpi=72, matches=pairs
        )
    assert [call.args[0] for call in opened.call_args_list] == [generated, reference]
    assert [score["registered_masked_render"] for score in scores] == [1, 1]
    assert _perceptual_page_comparisons(generated, reference, dpi=72, matches=[]) == []


def test_fully_masked_page_cannot_claim_matching_pixels() -> None:
    with fitz.open() as doc:
        page = doc.new_page(width=90, height=90)
        full = [{"bbox": tuple(page.rect), "text": "Question"}]
        with patch(
            "tools.paper_fidelity_audit._unstable_blocks", return_value=(full, [])
        ):
            score = _registered_page_comparison(page, page, dpi=72)
    assert score["stable_area"] == 0
    assert score["registered_masked_render"] == 0


def test_covered_content_does_not_change_visual_score_or_role(tmp_path: Path) -> None:
    paths = [tmp_path / "clean.pdf", tmp_path / "covered.pdf"]
    for path in paths:
        with fitz.open() as document:
            document.new_page().insert_text((60, 60), "Cover page")
            page = document.new_page()
            if path == paths[1]:
                page.insert_text(
                    (60, 160), "There are no questions printed on this page"
                )
                page.draw_line((60, 190), (480, 190), color=(0, 0, 0), width=1)
                pixels = fitz.Pixmap(fitz.csRGB, 2, 2, bytes(12), False)
                page.insert_image(fitz.Rect(65, 170, 140, 180), pixmap=pixels)
                page.draw_rect(fitz.Rect(48, 120, 500, 220), fill=(1, 1, 1), color=None)
            page.insert_text((60, 85), "Explain the change in output.")
            document.save(path)

    clean, covered = map(profile, paths)
    assert clean == covered
    assert [_document_page_roles(path, "question_paper") for path in paths] == [
        ["cover", "question_content"],
        ["cover", "question_content"],
    ]
    with fitz.open(paths[0]) as a, fitz.open(paths[1]) as b:
        assert "There are no questions" in b[1].get_text()
        result = _registered_page_comparison(a[1], b[1], dpi=72)
    assert result["registered_masked_render"] == 1
    assert result["registered_text_layout"] == 1


@pytest.mark.parametrize("cover", ["partial", "translucent", "nonrectangular"])
def test_visual_audit_keeps_content_without_proven_opaque_coverage(
    tmp_path: Path, cover: str
) -> None:
    path = tmp_path / "visible.pdf"
    with fitz.open() as document:
        document.new_page().insert_text((60, 60), "Cover page")
        page = document.new_page()
        page.insert_text((60, 160), "BLANK PAGE")
        if cover == "nonrectangular":
            shape = page.new_shape()
            shape.draw_circle(fitz.Point(95, 155), 40)
            shape.finish(fill=(1, 1, 1), color=None)
            shape.commit()
        else:
            page.draw_rect(
                fitz.Rect(95 if cover == "partial" else 48, 120, 500, 220),
                fill=(1, 1, 1),
                color=None,
                fill_opacity=0.3 if cover == "translucent" else 1,
            )
        document.save(path)
    assert profile(path)["word_count"] > 2


@pytest.mark.parametrize(
    ("require_tags", "status", "passed", "failures"),
    [
        (None, "not_assessed", False, []),
        (False, "passed", True, []),
        (True, "failed", False, ["document has no PDF structure tree"]),
    ],
)
def test_print_policy_status_distinguishes_missing_passed_and_failed(
    tmp_path: Path,
    require_tags: bool | None,
    status: str,
    passed: bool,
    failures: list[str],
) -> None:
    path = tmp_path / "paper.pdf"
    with fitz.open() as document:
        page = document.new_page()
        page.insert_text((72, 72), "Question paper")
        document.save(path)
    original = path.read_bytes()
    measured = profile(path)
    policy = (
        None
        if require_tags is None
        else PrintProfile(36, 100, 4.2, False, 0.35, 4.5, 0, False, require_tags)
    )
    baseline = _document_result(
        path, path, {"generated": measured, "reference": measured}, perceptual_dpi=0
    )
    with patch(
        "tools.paper_fidelity_audit._print_policy_failures",
        wraps=_print_policy_failures,
    ) as check:
        result = _document_result(
            path,
            path,
            {"generated": measured, "reference": measured},
            perceptual_dpi=0,
            print_profile=policy,
        )
    assert check.call_count == (0 if policy is None else 1)
    summary = result["print_evidence"]
    assert summary["passed"] is passed
    assert summary["status"] == status
    assert summary["failures"] == failures
    assert summary["semantic_order"] == "not_assessed"
    # Policy assessment must not change extracted measurements or comparisons.
    for evidence in (baseline["print_evidence"], summary):
        for key in ("status", "passed", "failures"):
            evidence.pop(key, None)
    assert result == baseline
    assert path.read_bytes() == original


@pytest.mark.parametrize(
    ("use_policy", "failures", "expected_exit"),
    [(False, [], 0), (True, [], 0), (True, ["unsafe print boundary"], 1)],
)
def test_print_policy_cli_preserves_explicit_qualification_gate(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    use_policy: bool,
    failures: list[str],
    expected_exit: int,
) -> None:
    arguments = ["paper_fidelity_audit", "--generated-root", str(tmp_path)]
    if use_policy:
        arguments.extend(["--print-profile", "ci"])
    report = (
        _threshold_report(print_failures=failures)
        if use_policy
        else {"schema_version": 3, "print_failures": failures}
    )
    with (
        patch("sys.argv", arguments),
        patch("tools.paper_fidelity_audit.audit", return_value=report) as run_audit,
    ):
        assert main() == expected_exit
    assert (run_audit.call_args.kwargs["print_profile"] is not None) is use_policy
    output = capsys.readouterr()
    rendered = json.loads(output.out)
    assert rendered["schema_version"] == 3
    assert rendered["print_failures"] == failures
    assert ("print_profile" in rendered) is use_policy
    assert ("print qualification failed" in output.err) is bool(failures)


def _threshold_report(
    *,
    overall: float = 0.700,
    cover: float = 0.600,
    name: str = "ci",
    print_failures: list[str] | None = None,
) -> dict:
    config = load_print_profile(ROOT / "Resources" / "print-profiles.json", name)
    document = {
        "comparison": {"overall": overall},
        "role_scores": {"cover": {"overall": cover}},
        "print_evidence": {
            "extractor_schema_version": 2,
            "reading_order_basis": "content_block_geometry_v1",
            "status": "failed" if print_failures else "passed",
        },
    }
    return {
        "schema_version": 3,
        "overall": overall,
        "perceptual_dpi": config.dpi,
        "print_profile": {"name": name, **config.__dict__},
        "comparison_profile": _comparison_identity(
            name, config, perceptual_dpi=config.dpi
        ),
        "print_failures": [] if print_failures is None else print_failures,
        "families": {
            "example-family": {
                "question_paper": document,
                "mark_scheme": document,
            }
        },
    }


def _thresholds() -> dict:
    document = {
        "minimum": 0.700,
        "roles": {"cover": 0.600},
    }
    configured = json.loads(
        (ROOT / "Resources" / "fidelity-thresholds.json").read_text(encoding="utf-8")
    )
    configured["families"] = {
        "example-family": {"question_paper": document, "mark_scheme": document}
    }
    return configured


def test_threshold_gate_reports_missing_family() -> None:
    report = _threshold_report()
    report["families"] = {}

    errors = validate_thresholds(report, _thresholds())

    assert errors == [
        "example-family/question_paper/document: expected >= 0.700; observed missing"
    ]


def test_threshold_gate_rejects_six_tenths_point_document_regression() -> None:
    errors = validate_thresholds(_threshold_report(overall=0.694), _thresholds())

    assert errors == [
        "example-family/question_paper/document: expected >= 0.700; observed 0.694",
        "example-family/mark_scheme/document: expected >= 0.700; observed 0.694",
    ]


def test_threshold_gate_reports_failed_page_role() -> None:
    errors = validate_thresholds(_threshold_report(cover=0.599), _thresholds())

    assert errors == [
        "example-family/question_paper/cover: expected >= 0.600; observed 0.599",
        "example-family/mark_scheme/cover: expected >= 0.600; observed 0.599",
    ]


def test_optional_blank_role_preserves_floor_when_present() -> None:
    thresholds = _thresholds()
    question = thresholds["families"]["example-family"]["question_paper"]
    thresholds["families"]["example-family"]["question_paper"] = {
        **question,
        "roles": {**question["roles"], "intentional_blank": 0.486},
        "optional_roles": ["intentional_blank"],
    }
    report = _threshold_report()
    assert validate_thresholds(report, thresholds) == []

    document = report["families"]["example-family"]["question_paper"]
    document["role_scores"] = {
        **document["role_scores"],
        "intentional_blank": {"overall": 0.480},
    }
    assert validate_thresholds(report, thresholds) == [
        "example-family/question_paper/intentional_blank: expected >= 0.486; observed 0.480"
    ]
    document["role_scores"]["intentional_blank"] = None
    assert validate_thresholds(report, thresholds) == [
        "example-family/question_paper/intentional_blank: expected >= 0.486; observed missing"
    ]


def test_thresholds_cannot_make_core_page_roles_optional() -> None:
    thresholds = _thresholds()
    question = thresholds["families"]["example-family"]["question_paper"]
    thresholds["families"]["example-family"]["question_paper"] = {
        **question,
        "optional_roles": ["cover"],
    }
    assert validate_thresholds(_threshold_report(), thresholds) == [
        "example-family/question_paper: invalid threshold floors"
    ]


@pytest.mark.parametrize("name", ["ci", "qualification"])
def test_threshold_gate_accepts_report_at_minimums(name: str) -> None:
    assert validate_thresholds(_threshold_report(name=name), _thresholds()) == []


def test_threshold_gate_rejects_unqualified_report_family() -> None:
    thresholds = _thresholds()
    thresholds["families"] = {}

    assert validate_thresholds(_threshold_report(), thresholds) == [
        "example-family/question_paper/document: "
        "expected configured minimum; observed unqualified"
    ]


@pytest.mark.parametrize(
    ("field", "value", "match"),
    [
        ("schema_version", 2, "expected schema version 3"),
        ("perceptual_dpi", 0, "observed 0 DPI"),
        ("perceptual_dpi", 600, "observed 600 DPI"),
        ("comparison_profile", None, "explicit accepted print profile"),
    ],
)
def test_incomparable_report_cannot_pass_thresholds(
    field: str, value: object, match: str
) -> None:
    report = _threshold_report()
    report[field] = value
    result = validate_thresholds(report, _thresholds())
    assert len(result) == 1
    assert match in result[0]


@pytest.mark.parametrize(
    "field",
    [
        "configuration_sha256",
        "scoring_schema_version",
        "extractor_schema_version",
        "reading_order_basis",
    ],
)
def test_threshold_gate_rejects_incompatible_comparison_identity(field: str) -> None:
    report = _threshold_report()
    report["comparison_profile"][field] = "unknown"
    assert field in validate_thresholds(report, _thresholds())[0]


def test_threshold_gate_checks_actual_settings_and_extractor() -> None:
    report = _threshold_report()
    report["print_profile"]["require_tags"] = False
    assert "configuration_sha256" in validate_thresholds(report, _thresholds())[0]
    report = _threshold_report()
    first = report["families"]["example-family"]["question_paper"]
    first["print_evidence"]["extractor_schema_version"] = 1
    assert "incompatible or unassessed" in validate_thresholds(report, _thresholds())[0]


def test_threshold_gate_rejects_an_unaccepted_profile_name() -> None:
    report = _threshold_report()
    report["comparison_profile"]["name"] = report["print_profile"]["name"] = "custom"
    assert (
        "unaccepted comparison profile 'custom'"
        in validate_thresholds(report, _thresholds())[0]
    )


@pytest.mark.parametrize("nonfinite", [float("nan"), float("inf"), float("-inf")])
def test_threshold_gate_rejects_nonfinite_nested_scores(nonfinite: float) -> None:
    first = _threshold_report(cover=nonfinite)
    assert "observed nonfinite" in validate_thresholds(first, _thresholds())[0]
    threshold = _thresholds()
    threshold["families"]["example-family"]["question_paper"]["minimum"] = nonfinite
    assert (
        "invalid threshold floors"
        in validate_thresholds(_threshold_report(), threshold)[0]
    )


def test_cli_reports_both_threshold_and_print_failures(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    threshold_path = tmp_path / "thresholds.json"
    threshold_path.write_text(json.dumps(_thresholds()), encoding="utf-8")
    arguments = [
        "paper_fidelity_audit",
        "--generated-root",
        str(tmp_path),
        "--thresholds",
        str(threshold_path),
        "--print-profile",
        "ci",
    ]
    report = _threshold_report(overall=0.68, print_failures=["page 1 print error"])
    with (
        patch("sys.argv", arguments),
        patch("tools.paper_fidelity_audit.audit", return_value=report),
    ):
        assert main() == 1
    output = capsys.readouterr()
    assert "fidelity threshold failed:" in output.err
    assert "print qualification failed: page 1 print error" in output.err
    payload = json.loads(output.out)
    assert payload["comparison_gate"]["status"] == "failed"
    assert payload["release_gate"]["status"] == "not_assessed"


@pytest.mark.parametrize(
    ("dpi", "score", "reason"),
    [(0, 0.72, "observed 0 DPI"), (300, float("nan"), "observed nonfinite")],
)
def test_cli_keeps_diagnostics_without_a_release_verdict(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    dpi: int,
    score: float,
    reason: str,
) -> None:
    threshold_path = tmp_path / "thresholds.json"
    threshold_path.write_text(json.dumps(_thresholds()), encoding="utf-8")
    arguments = [
        "paper_fidelity_audit",
        "--generated-root",
        str(tmp_path),
        "--thresholds",
        str(threshold_path),
        "--print-profile",
        "ci",
        "--perceptual-dpi",
        str(dpi),
    ]
    report = _threshold_report(overall=score)
    report["comparison_profile"]["perceptual_dpi"] = report["perceptual_dpi"] = dpi
    with (
        patch("sys.argv", arguments),
        patch("tools.paper_fidelity_audit.audit", return_value=report) as run_audit,
    ):
        assert main() == 1
    assert run_audit.call_args.kwargs["perceptual_dpi"] == dpi
    output = capsys.readouterr()
    gate = json.loads(output.out)["comparison_gate"]
    assert gate["status"] == "not_assessed"
    assert reason in gate["threshold_failures"][0]


def test_passing_diagnostic_comparison_cannot_award_release(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    thresholds = tmp_path / "thresholds.json"
    thresholds.write_text(json.dumps(_thresholds()))
    with (
        patch(
            "sys.argv",
            [
                "audit",
                "--generated-root",
                str(tmp_path),
                "--thresholds",
                str(thresholds),
                "--print-profile",
                "ci",
            ],
        ),
        patch("tools.paper_fidelity_audit.audit", return_value=_threshold_report()),
    ):
        assert main() == 0
    result = json.loads(capsys.readouterr().out)
    assert result["comparison_gate"]["status"] == "passed"
    assert result["release_gate"]["status"] == "not_assessed"


@pytest.mark.parametrize(
    "changed, supplementary_failure", [(False, False), (True, False), (False, True)]
)
def test_release_requires_live_receipt_before_and_after_scoring(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    changed: bool,
    supplementary_failure: bool,
) -> None:
    matrix = tmp_path / "matrix-report.json"
    digest = "a" * 64
    report = _threshold_report(name="qualification")
    report["matrix_input"] = {"sha256": digest}
    supplementary = (
        [
            "computer_science:bank-4.2/question_paper: page 1 crosses the safe-print boundary"
        ]
        if supplementary_failure
        else []
    )
    with (
        patch(
            "sys.argv",
            [
                "audit",
                "--release",
                "--matrix-report",
                str(matrix),
                "--thresholds",
                str(ROOT / "Resources" / "fidelity-thresholds.json"),
                "--print-profile",
                "qualification",
            ],
        ),
        patch("tools.paper_fidelity_audit.audit", return_value=report) as score,
        patch("tools.paper_fidelity_audit._threshold_score_errors", return_value=[]),
        patch(
            "tools.paper_fidelity_audit._supplementary_print_evidence",
            return_value={"pdfs": 13, "failures": supplementary},
        ) as check_supplementary,
        patch(
            "tools.live_generation_matrix.verify_release_matrix",
            side_effect=[digest, "b" * 64 if changed else digest],
        ) as verify,
    ):
        if changed:
            with pytest.raises(SystemExit) as failure:
                main()
            assert failure.value.code == 2
        else:
            assert main() == int(supplementary_failure)
    assert verify.call_count == 2
    assert verify.call_args.args == (matrix.resolve(),)
    assert score.call_args.kwargs["perceptual_dpi"] == 600
    assert check_supplementary.call_args.args[2].non_printable_margin_mm == 5
    capture = capsys.readouterr()
    if changed:
        assert "live evidence changed during qualification" in capture.err
    else:
        result = json.loads(capture.out)
        assert result["release_gate"]["status"] == (
            "failed" if supplementary_failure else "passed"
        )
        assert result["print_failures"] == supplementary


def _matrix_fixture(root: Path) -> tuple[Path, dict, dict[str, Path]]:
    route = root / "accounting_aqa" / "paper-1"
    first = route / "attempt-first"
    second = route / "attempt-second"
    first.mkdir(parents=True)
    second.mkdir()
    names = {
        "question_paper": "aqa-accounting-paper-1-question-paper.pdf",
        "mark_scheme": "aqa-accounting-paper-1-mark-scheme.pdf",
    }
    files = {role: second / name for role, name in names.items()}
    for role, path in files.items():
        path.write_bytes(role.encode())
        (first / path.name).write_bytes(b"earlier attempt")
    report = {
        "schema_version": 1,
        "preview": True,
        "results": [
            {
                "id": "accounting_aqa:1",
                "backend_subject": "accounting_aqa",
                "paper": "1",
                "seed": 42,
                "preview": True,
                "status": "completed",
                "passed": True,
                "generation_passed": True,
                "request_identity": {
                    "job": "accounting_aqa:1",
                    "seed": 42,
                    "preview": True,
                },
                "generation_attempt": second.name,
                "files": {role: str(path) for role, path in files.items()},
                "artifact_sha256": {
                    role: hashlib.sha256(path.read_bytes()).hexdigest()
                    for role, path in files.items()
                },
            }
        ],
    }
    report_path = root / "matrix-report.json"
    report_path.write_text(json.dumps(report), encoding="utf-8")
    return report_path, report, files


def test_supplementary_print_covers_inserts_and_banks(tmp_path: Path) -> None:
    matrix, report, _ = _matrix_fixture(tmp_path)
    insert = tmp_path / "insert.pdf"
    bank = tmp_path / "bank.pdf"
    for path in (insert, bank):
        with fitz.open() as pdf:
            pdf.new_page().insert_text((72, 72), "Untagged example")
            pdf.save(path)
    report["results"][0]["files"]["source_booklet"] = str(insert)
    report["results"].append(
        {"id": "computer_science:bank-4.2", "files": {"question_paper": str(bank)}}
    )
    matrix.write_text(json.dumps(report), encoding="utf-8")
    digest = hashlib.sha256(matrix.read_bytes()).hexdigest()
    configuration = load_print_profile(
        ROOT / "Resources" / "print-profiles.json", "qualification"
    )
    evidence = _supplementary_print_evidence(matrix, digest, configuration)
    assert evidence["pdfs"] == 2
    assert (
        "accounting_aqa:1/source_booklet: document has no PDF structure tree"
        in evidence["failures"]
    )
    assert (
        "computer_science:bank-4.2/question_paper: document has no PDF structure tree"
        in evidence["failures"]
    )


def test_matrix_selects_the_hash_bound_attempt(tmp_path: Path) -> None:
    report_path, record, files = _matrix_fixture(tmp_path)
    metadata, bindings = _matrix_documents(report_path, tmp_path)
    assert bindings == {"aqa-accounting-paper-1": files}
    assert metadata["preview"] is True
    assert (
        metadata["artifact_sha256"]["aqa-accounting-paper-1"]
        == record["results"][0]["artifact_sha256"]
    )

    files["question_paper"].write_bytes(b"edited")
    with pytest.raises(
        ValueError, match="question_paper: unverifiable matrix artifact"
    ):
        _matrix_documents(report_path, tmp_path)


def test_matrix_rejects_same_hash_bound_to_wrong_attempt(tmp_path: Path) -> None:
    report_path, record, files = _matrix_fixture(tmp_path)
    file = files["question_paper"]
    wrong_attempt = file.parents[1] / "attempt-first" / file.name
    wrong_attempt.write_bytes(file.read_bytes())
    record["results"][0]["files"]["question_paper"] = str(wrong_attempt)
    report_path.write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(
        ValueError, match="question_paper: unverifiable matrix artifact"
    ):
        _matrix_documents(report_path, tmp_path)


def test_fidelity_does_not_discover_unbound_matrix_artifacts(tmp_path: Path) -> None:
    report_path, record, _ = _matrix_fixture(tmp_path)
    record["results"][0]["passed"] = False
    report_path.write_text(json.dumps(record), encoding="utf-8")
    with patch("tools.paper_fidelity_audit._generated_document") as discovery:
        report = audit(tmp_path, matrix_report=report_path)
    discovery.assert_not_called()
    assert report["families"]["aqa-accounting-paper-1"] == {
        "missing": ["completed matrix route"]
    }


@pytest.mark.parametrize(
    ("text", "document_role", "page_number", "expected"),
    [
        ("A-level Economics Mark scheme", "mark_scheme", 1, "cover"),
        ("Explain how a tax affects output.", "question_paper", 4, "question_content"),
        ("Question Answer Mark", "mark_scheme", 4, "mark_scheme_content"),
        ("Additional page, if required", "question_paper", 28, "additional_answer"),
        ("EXTRA ANSWER SPACE", "question_paper", 29, "additional_answer"),
        ("Question 6 continued", "question_paper", 14, "ruled_continuation"),
        (
            "Extract F continued " + "economic evidence and analysis " * 30,
            "question_paper",
            4,
            "question_content",
        ),
        (
            "MARKING INSTRUCTIONS CONTINUED",
            "mark_scheme",
            4,
            "mark_scheme_content",
        ),
        (
            (
                "Annotation conventions. Blank page means the annotation used when "
                "there is no candidate response. Correct response, omission mark, "
                "benefit of doubt, error carried forward, repeat, too vague. "
            )
            * 3,
            "mark_scheme",
            6,
            "mark_scheme_content",
        ),
        (
            "BLANK PAGE DO NOT WRITE ON THIS PAGE",
            "question_paper",
            6,
            "intentional_blank",
        ),
        ("END OF QUESTION PAPER", "question_paper", 16, "end_page"),
    ],
)
def test_page_role_classification(
    text: str,
    document_role: str,
    page_number: int,
    expected: str,
) -> None:
    assert (
        classify_page_role(
            text,
            document_role=document_role,
            page_number=page_number,
        )
        == expected
    )


def test_role_scores_aggregate_final_page_measurements() -> None:
    pages = [
        {
            "page": 1,
            "role": "cover",
            "overall": 0.8,
            "registered_masked_render": 0.9,
            "registered_text_layout": 0.7,
            "stable_area": 0.95,
        },
        {
            "page": 2,
            "role": "question_content",
            "overall": 0.6,
            "registered_masked_render": 0.92,
            "registered_text_layout": 0.5,
            "stable_area": 0.4,
        },
        {
            "page": 3,
            "role": "question_content",
            "overall": 0.7,
            "registered_masked_render": 0.94,
            "registered_text_layout": 0.6,
            "stable_area": 0.5,
        },
    ]

    scores = _role_scores(pages)

    assert scores["cover"] == {
        "pages": 1,
        "overall": 0.8,
        "registered_masked_render": 0.9,
        "registered_text_layout": 0.7,
        "stable_area": 0.95,
    }
    assert scores["question_content"]["pages"] == 2
    assert scores["question_content"]["overall"] == 0.65
    assert scores["question_content"]["registered_masked_render"] == 0.93


def test_page_role_matcher_uses_role_before_page_sequence() -> None:
    references = [
        PageEvidence(index=0, role="cover", content_box=(0.1, 0.1, 0.9, 0.9)),
        PageEvidence(
            index=1, role="additional_answer", content_box=(0.1, 0.2, 0.9, 0.8)
        ),
        PageEvidence(
            index=2, role="question_content", content_box=(0.1, 0.15, 0.9, 0.85)
        ),
    ]
    generated = PageEvidence(
        index=1,
        role="question_content",
        content_box=(0.11, 0.15, 0.89, 0.85),
    )

    match = PageRoleMatcher.match(generated, references)

    assert match.reference_index == 2
    assert match.role == "question_content"


def test_role_matching_produces_unique_reference_pairs() -> None:
    generated = [
        PageEvidence(0, "cover", (0.1, 0.1, 0.9, 0.9)),
        PageEvidence(1, "question_content", (0.1, 0.15, 0.9, 0.85)),
        PageEvidence(2, "additional_answer", (0.1, 0.2, 0.9, 0.8)),
    ]
    references = [
        PageEvidence(0, "cover", (0.1, 0.1, 0.9, 0.9)),
        PageEvidence(1, "additional_answer", (0.1, 0.2, 0.9, 0.8)),
        PageEvidence(2, "question_content", (0.1, 0.15, 0.9, 0.85)),
    ]

    matches = _role_matches(generated, references)

    assert [(item.generated_index, item.reference_index) for item in matches] == [
        (0, 0),
        (1, 2),
        (2, 1),
    ]


def test_role_matching_reserves_exact_roles_before_fallback_matching() -> None:
    generated = [
        PageEvidence(0, "ruled_continuation", (0.1, 0.1, 0.9, 0.9)),
        PageEvidence(1, "additional_answer", (0.1, 0.1, 0.9, 0.9)),
    ]
    references = [
        PageEvidence(0, "additional_answer", (0.1, 0.1, 0.9, 0.9)),
        PageEvidence(1, "question_content", (0.1, 0.1, 0.9, 0.9)),
    ]

    matches = _role_matches(generated, references)
    by_generated = {match.generated_index: match for match in matches}

    assert by_generated[1].reference_index == 0
    assert by_generated[0].reference_index == 1


def test_reference_peers_select_same_paper_across_at_least_three_years(
    tmp_path: Path,
) -> None:
    paths = [tmp_path / f"AQA-71271-QP-JUN{year}.PDF" for year in (22, 23, 24, 25)]
    for path in paths:
        path.touch()
    (tmp_path / "AQA-71272-QP-JUN25.PDF").touch()
    (tmp_path / "AQA-71271-MS-JUN25.PDF").touch()

    peers = _reference_peers(paths[-1], maximum=3)

    assert paths[-1] in peers
    assert len(peers) == 3
    assert all("71271-QP" in path.name for path in peers)


def test_structural_grid_dimensions_are_derived_from_page_size_and_dpi() -> None:
    assert _grid_dimensions(width=612, height=792, dpi=12) == (102, 132)


def test_versioned_role_weights_cover_every_semantic_page_role() -> None:
    assert set(ROLE_WEIGHTS) >= {
        "cover",
        "question_content",
        "mark_scheme_content",
        "additional_answer",
        "ruled_continuation",
        "intentional_blank",
        "end_page",
    }
    assert all(
        sum(weights.values()) == pytest.approx(1) for weights in ROLE_WEIGHTS.values()
    )


def test_pdf_role_classifier_recognises_ruled_answer_pages(tmp_path: Path) -> None:
    path = tmp_path / "answer.pdf"
    document = fitz.open()
    cover = document.new_page(width=595, height=842)
    cover.insert_text((50, 50), "Question paper")
    answer = document.new_page(width=595, height=842)
    answer.insert_text((50, 50), "Write your answer below")
    for y in range(100, 760, 28):
        answer.draw_line((50, y), (545, y), width=0.35)
    document.save(path)
    document.close()

    assert _document_page_roles(path, "question_paper")[1] == "ruled_continuation"


def test_pdf_role_classifier_counts_thin_answer_rectangles(tmp_path: Path) -> None:
    path = tmp_path / "boxed-answer-lines.pdf"
    document = fitz.open()
    document.new_page(width=595, height=842).insert_text((50, 50), "Question paper")
    answer = document.new_page(width=595, height=842)
    answer.insert_text((50, 50), "Question 6 Explain your answer using the context.")
    for y in range(100, 760, 28):
        answer.draw_rect(fitz.Rect(50, y, 545, y + 0.2), width=0.2)
    document.save(path)
    document.close()

    assert _document_page_roles(path, "question_paper")[1] == "ruled_continuation"


def test_pdf_role_classifier_counts_extracted_dotted_answer_lines(
    tmp_path: Path,
) -> None:
    path = tmp_path / "dotted-answer-lines.pdf"
    document = fitz.open()
    document.new_page(width=595, height=842).insert_text((50, 50), "Question paper")
    answer = document.new_page(width=595, height=842)
    answer.insert_textbox(
        fitz.Rect(50, 50, 545, 780),
        "Turn over\n" + ("." * 100 + "\n") * 24,
        fontsize=8,
    )
    document.save(path)
    document.close()

    assert _document_page_roles(path, "question_paper")[1] == "ruled_continuation"


def test_pdf_role_classifier_keeps_marked_question_pages_as_content(
    tmp_path: Path,
) -> None:
    path = tmp_path / "marked-question-with-answer-lines.pdf"
    document = fitz.open()
    document.new_page(width=595, height=842).insert_text((50, 50), "Question paper")
    answer = document.new_page(width=595, height=842)
    answer.insert_text(
        (50, 50),
        "1 (b) Examine one likely externality using a diagram. (8)",
    )
    for y in range(100, 760, 28):
        answer.draw_rect(fitz.Rect(50, y, 545, y + 0.2), width=0.2)
    document.save(path)
    document.close()

    assert _document_page_roles(path, "question_paper")[1] == "question_content"


def test_generated_document_supports_app_per_paper_directories(tmp_path: Path):
    nested = tmp_path / "paper-1" / "question.pdf"
    nested.parent.mkdir()
    nested.touch()

    assert _generated_document(tmp_path, "question.pdf") == nested


def test_render_similarity_is_independent_of_pdf_primitive_type(tmp_path: Path):
    vector_path = tmp_path / "vector.pdf"
    image_path = tmp_path / "image.pdf"

    vector = fitz.open()
    page = vector.new_page()
    page.draw_rect(fitz.Rect(60, 80, 535, 760), width=0.7)
    page.insert_text(
        (90, 130), "Question 1  Explain the effect of a change in demand.", fontsize=11
    )
    page.draw_line((90, 190), (500, 190), width=0.7)
    pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
    vector.save(vector_path)
    vector.close()

    raster = fitz.open()
    page = raster.new_page()
    page.insert_image(page.rect, pixmap=pixmap)
    raster.save(image_path)
    raster.close()

    vector_profile = profile(vector_path)
    image_profile = profile(image_path)
    scores = _geometry_scores(
        vector_profile["geometry"],
        image_profile["geometry"],
    )

    assert scores["render_placement"] >= 0.80


def test_render_diagnostics_are_tolerated_only_for_reference_papers():
    document = fitz.open()
    page = document.new_page()
    page.insert_text((90, 130), "Static examination content", fontsize=11)

    with patch.object(
        fitz.TOOLS,
        "mupdf_warnings",
        return_value="premature end of data in flate filter",
    ):
        with pytest.raises(RuntimeError, match="premature end"):
            _render_page_pixmap(page, page.rect.width, page.rect.height, frozenset())
        pixmap = _render_page_pixmap(
            page,
            page.rect.width,
            page.rect.height,
            frozenset(KNOWN_REFERENCE_MUPDF_DIAGNOSTICS),
        )

    assert pixmap.width > 0
    document.close()


def test_compact_profile_omits_raster_geometry() -> None:
    value = {
        "pages": 2,
        "word_count": 40,
        "geometry": [{"render_grid": [0, 255]}],
    }

    assert _compact_profile(value) == {"pages": 2, "word_count": 40}


def test_metric_callout_names_print_resolution_comparison_dimensions() -> None:
    label = _metric_callout(
        {
            "structural_overall": 0.61,
            "perceptual_overall": 0.72,
            "print_overall": 0.83,
            "print_scores": {
                "baseline": 0.74,
                "glyph_bbox": 0.69,
                "rule_count": 0.91,
            },
        }
    )

    assert label == (
        "Structure 61.0% • Perceptual 72.0% • Print 83.0% • "
        "Baseline 74.0% • Glyphs 69.0% • Rules 91.0%"
    )


def test_contact_sheets_make_visual_review_artifacts(tmp_path: Path) -> None:
    generated_path = tmp_path / "generated.pdf"
    reference_path = tmp_path / "reference.pdf"
    for path, x in ((generated_path, 92), (reference_path, 86)):
        document = fitz.open()
        page = document.new_page()
        page.insert_text((x, 130), "Practice question", fontsize=11)
        document.save(path)
        document.close()

    outputs = write_contact_sheets(
        generated_path,
        reference_path,
        tmp_path / "comparison",
        dpi=72,
    )

    assert len(outputs) == 1
    assert outputs[0].suffix == ".png"
    assert outputs[0].stat().st_size > 0
    with Image.open(outputs[0]) as sheet:
        assert sheet.width == 4 * CONTACT_PAGE_WIDTH + 3 * 8


def test_worst_page_sheets_select_reported_page(tmp_path: Path) -> None:
    generated_path = tmp_path / "generated.pdf"
    reference_path = tmp_path / "reference.pdf"
    for path, second_page_x in ((generated_path, 98), (reference_path, 82)):
        document = fitz.open()
        document.new_page().insert_text((90, 130), "Cover", fontsize=11)
        document.new_page().insert_text(
            (second_page_x, 130),
            "Weakest page",
            fontsize=11,
        )
        document.save(path)
        document.close()
    report = {
        "families": {
            "example": {
                role: {
                    "generated_path": str(generated_path),
                    "reference_path": str(reference_path),
                    "worst_pages": [{"page": 2}],
                }
                for role in ("question_paper", "mark_scheme")
            }
        }
    }

    outputs = write_worst_page_sheets(report, tmp_path, dpi=72)

    assert len(outputs) == 1
    assert outputs[0].name == "worst-overview-01-02.png"
    assert outputs[0].stat().st_size > 0


def test_generated_document_falls_back_to_nested_transaction_output(
    tmp_path: Path,
) -> None:
    nested = tmp_path / "backend-subject" / "paper-1"
    nested.mkdir(parents=True)
    expected = nested / "paper-1-question-paper.pdf"
    expected.touch()

    assert (
        _generated_document(
            tmp_path / "canonical-family",
            expected.name,
            search_root=tmp_path,
        )
        == expected
    )


def test_registered_comparison_masks_variable_question_wording() -> None:
    reference = fitz.open()
    reference_page = reference.new_page()
    reference_page.insert_text((72, 70), "A-level Economics", fontsize=16)
    reference_page.insert_text(
        (72, 170),
        "Explain how a tax can affect market output.",
        fontsize=11,
    )
    reference_page.draw_line((72, 220), (520, 220), width=0.8)

    generated = fitz.open()
    generated_page = generated.new_page()
    generated_page.insert_text((76, 74), "A-level Economics", fontsize=16)
    generated_page.insert_text(
        (76, 174),
        "Assess how a subsidy can alter producer incentives.",
        fontsize=11,
    )
    generated_page.draw_line((76, 224), (524, 224), width=0.8)

    comparison = _registered_page_comparison(
        reference_page,
        generated_page,
        dpi=96,
    )

    assert comparison["registered_masked_render"] >= 0.95
    assert comparison["registered_text_layout"] >= 0.90
    assert comparison["stable_area"] < 1
    assert comparison["registration_points"][0] == pytest.approx(-4, abs=2)
    assert comparison["registration_points"][1] == pytest.approx(-4, abs=2)
    reference.close()
    generated.close()
