"""Regression tests at the PDF, diagnostic and typed answer boundaries."""

from collections.abc import Iterable
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from pypdf import PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, NameObject
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen.canvas import Canvas

from Backend.Core import pdf
from Backend.Core.custom_assessment_evidence import require_passive_pdf
from Backend.Core.document_dsl.reportlab_flowables import (
    AQAQuestionHeaderFactory,
    OCRQuestionHeaderFactory,
    SingleCellPanelFactory,
    _choice_answer,
    aqa_section_intro,
)
from Backend.Core.generation_diagnostics import (
    GenerationEvidenceError,
    save_failure_diagnostic,
)
from Backend.Core.mlx_download_info import model_download_info
from Backend.Core.mlx_setup import MLXSetupError
from Backend.Core.pdf_accessibility import add_page_structure_tree
from Backend.Core.render_transaction import InvalidRenderOutput, render_pdf_atomically
from Backend.Core.reportlab_theme import AQAAnswerLines
from Backend.Core.subjects.aqa_floating_point import solve_floating_task


@pytest.mark.parametrize(
    "case", ["chained", "automatic", "attachment", "widget", "annotation", "ordinary"]
)
def test_private_import_checks_actions_and_attachments(case: str) -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=200, height=200)
    script = DictionaryObject({NameObject("/S"): NameObject("/JavaScript")})
    navigation = DictionaryObject({NameObject("/S"): NameObject("/GoTo")})
    annotation = DictionaryObject(
        {NameObject("/Subtype"): NameObject("/Link"), NameObject("/A"): navigation}
    )
    page[NameObject("/Annots")] = ArrayObject([annotation])
    writer.root_object[NameObject("/OpenAction")] = navigation
    if case == "chained":
        navigation[NameObject("/Next")] = script
    elif case == "automatic":
        writer.root_object[NameObject("/OpenAction")] = script
    elif case == "attachment":
        annotation[NameObject("/Subtype")] = NameObject("/FileAttachment")
    elif case == "widget":
        field = DictionaryObject({NameObject("/AA"): DictionaryObject()})
        parent = DictionaryObject({NameObject("/Kids"): ArrayObject([field])})
        writer.root_object[NameObject("/AcroForm")] = DictionaryObject(
            {NameObject("/Fields"): ArrayObject([parent])}
        )
    elif case == "annotation":
        annotation[NameObject("/A")] = script
    output = BytesIO()
    writer.write(output)
    writer.close()
    with pdf.open(stream=output.getvalue(), filetype="pdf") as document:
        if case == "ordinary":
            require_passive_pdf(document)
        else:
            with pytest.raises(ValueError, match="automatic actions"):
                require_passive_pdf(document)


def test_question_text_remains_literal_in_paragraphs() -> None:
    text = "A & B: <b>literal</b> <img src='no-such-image'/>"
    question = SimpleNamespace(number="1", prompt=text, marks=2)
    style = ParagraphStyle("question")
    aqa = AQAQuestionHeaderFactory(style, style, "Helvetica-Bold", colors.black)
    ocr = OCRQuestionHeaderFactory(style, style)
    panel = SingleCellPanelFactory(style, 180, colors.black)
    section = SimpleNamespace(id="A", instructions=text)
    intro = aqa_section_intro(
        section, styles={"centre_bold": style, "instruction": style}, ink=colors.black
    )
    assert aqa.question_table(question)._cellvalues[0][1].getPlainText() == text
    assert (
        aqa.prompt_with_tariff(question, indent=10)._cellvalues[0][1][0].getPlainText()
        == text
    )
    assert ocr.question_table(question)._cellvalues[0][0].getPlainText().endswith(text)
    assert panel.panel(text)._cellvalues[0][0].getPlainText() == text
    assert intro[0]._cellvalues[1][0].getPlainText() == text
    assert _choice_answer(text, style, colors.black).getPlainText() == text


def test_render_and_retag_keep_only_private_output(tmp_path: Path) -> None:
    def render(path: Path) -> None:
        assert path.stat().st_mode & 0o777 == 0o600
        canvas = Canvas(str(path))
        canvas.drawString(10, 10, "Sample")
        canvas.save()

    output = tmp_path / "paper.pdf"
    render_pdf_atomically(output, render, role="paper")
    assert output.stat().st_mode & 0o777 == 0o600
    before = output.read_bytes()
    add_page_structure_tree(output)
    assert output.read_bytes() == before
    assert list(tmp_path.iterdir()) == [output]


def test_renderer_cannot_publish_symlink(tmp_path: Path) -> None:
    original = tmp_path / "untouched"
    original.write_bytes(b"untouched")

    def render(path: Path) -> None:
        path.unlink()
        path.symlink_to(original)

    with pytest.raises(InvalidRenderOutput):
        render_pdf_atomically(tmp_path / "paper.pdf", render, role="paper")
    assert original.read_bytes() == b"untouched"
    assert list(tmp_path.iterdir()) == [original]


@pytest.mark.parametrize("value", [float("nan"), float("inf")])
def test_bad_diagnostic_does_not_replace_primary_failure(
    tmp_path: Path, value: float
) -> None:
    error = GenerationEvidenceError("original", details={"bad": value})
    assert save_failure_diagnostic(tmp_path, error) is None
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("pitch", [0.0, -1.0, float("nan"), float("inf")])
def test_invalid_answer_rule_pitch_rejected(pitch: float) -> None:
    with pytest.raises(ValueError, match="pitch"):
        AQAAnswerLines(pitch=pitch)


def test_floating_bit_fields_must_be_strings() -> None:
    with pytest.raises(ValueError, match="bit fields"):
        solve_floating_task(
            {
                "subject": "AQA Computer Science",
                "kind": "floating_point",
                "context": "A scientific sensor stores readings using the fixed-length floating point format shown.",
                "prompt": "State whether the floating point number in Figure 1 is normalised. Give a reason for your answer.",
                "stimulus": {
                    "kind": "bitgrid",
                    "title": "Figure 1",
                    "headers": ["Mantissa", "Exponent"],
                    "rows": [[101010, "1000"]],
                },
            }
        )


def test_missing_home_alias_is_a_setup_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def unavailable(_path: Path) -> Path:
        raise RuntimeError("home directory unavailable")

    monkeypatch.setattr(Path, "expanduser", unavailable)
    with pytest.raises(MLXSetupError, match="located"):
        model_download_info("~/missing")


def test_uneven_bands_retain_credit_after_scaling() -> None:
    from Backend.Core.level_of_response import (
        BoardLevelPolicy,
        LevelDescriptor,
        scale_level_policy,
    )

    policy = BoardLevelPolicy(
        id="uneven",
        board="test",
        maximum_mark=100,
        levels=[
            LevelDescriptor(
                level=i,
                minimum_mark=low,
                maximum_mark=high,
                minimum_coverage=i / 4,
                descriptor=f"level {i}",
            )
            for i, (low, high) in enumerate([(0, 0), (1, 98), (99, 99), (100, 100)])
        ],
    )
    scaled = scale_level_policy(policy, 3)
    assert [(band.minimum_mark, band.maximum_mark) for band in scaled.levels] == [
        (0, 0),
        (1, 1),
        (2, 2),
        (3, 3),
    ]


def test_percentage_decrease_cannot_exceed_entire_demand() -> None:
    from Backend.Core.subjects.ocr_economics_choices import ocr_calculation_case

    with pytest.raises(ValueError):
        ocr_calculation_case(
            "signed_cross_price_elasticity",
            {"price_increase_percent": "10", "demand_decrease_percent": "101"},
        )


def test_diagnostics_do_not_serialize_arbitrary_objects(tmp_path: Path) -> None:
    class PrivateValue:
        def __str__(self) -> str:
            raise RuntimeError("private diagnostic detail")

    error = GenerationEvidenceError("original", details={"bad": PrivateValue()})
    saved = save_failure_diagnostic(tmp_path, error)
    assert saved is not None
    assert "[unsupported value]" in saved.read_text()
    assert "private diagnostic detail" not in saved.read_text()


def test_replay_rejects_disconnected_cycle() -> None:
    from Backend.Core.france.graph_tree_contract import (
        GraphTreeContract,
        build_graph_tree_contract,
    )

    data = build_graph_tree_contract(123, "1").to_dict()
    data["tree"].update(
        root=2,
        insert_key=6,
        rows=[[2, 1, 3], [1, None, None], [3, None, None], [4, None, 5], [5, 4, None]],
    )
    with pytest.raises(ValueError, match="Disconnected BST"):
        GraphTreeContract.from_dict(data)


def test_ratio_alternative_with_unicode_minus() -> None:
    from Backend.Core.numeric_integrity import (
        CheckedNumericOutput,
        check_published_outputs,
    )

    check = CheckedNumericOutput(
        role="ratio",
        unit="1",
        decimal_places=1,
        scheme_pattern=r"Ratio (?P<value>−1.2)",
        value="-1.2",
    )
    assert not check_published_outputs([check], "Ratio −1.2:1 (accept −1.2 without :1)")


@pytest.mark.parametrize("version", [True, 1.0])
@pytest.mark.parametrize("nested", [True, False])
def test_checkpoint_version_must_be_integer(
    tmp_path: Path, version: object, nested: bool
) -> None:
    import json

    from Backend.Core.assessment_checkpoints import (
        AssessmentCheckpointStore,
        CheckpointCorrupt,
        identity_for_blueprint,
    )

    path = tmp_path / "checkpoint.json"
    identity = identity_for_blueprint(
        {"paper_id": "test", "seed": 1},
        provider="test",
        model="test",
        prompt_version="test",
    )
    AssessmentCheckpointStore(path, identity).save_payload("a", {"status": "ok"})
    data = json.loads(path.read_text())
    target = data["identity"] if nested else data
    target["schema_version"] = version
    path.write_text(json.dumps(data))
    with pytest.raises(CheckpointCorrupt):
        AssessmentCheckpointStore(path, identity)


def test_reading_order_preserves_columns_and_backward_jumps() -> None:
    from Backend.Core.pdf_validation import _reading_order_score

    stream = BytesIO()
    canvas = Canvas(stream)
    canvas.setFont("Helvetica", 10)
    canvas.drawString(40, 560, "First line")
    canvas.drawString(40, 548, "Second line")
    canvas.drawString(210, 536, "Another column")
    canvas.drawString(210, 548, "Backward jump")
    canvas.drawString(210, 500, "Separate paragraph")
    canvas.setFont("Helvetica-Bold", 10)
    canvas.drawString(210, 488, "Heading")
    canvas.drawCentredString(100, 480, "Centred")
    canvas.drawCentredString(100, 468, "also centred")
    canvas.save()
    with pdf.open(stream=stream.getvalue(), filetype="pdf") as document:
        page = document[0]
        assert [block[4].strip() for block in page.get_text("blocks", sort=False)] == [
            "First line\nSecond line",
            "Another column",
            "Backward jump",
            "Separate paragraph",
            "Heading",
            "Centred\nalso centred",
        ]
        assert _reading_order_score(page) < 1


@pytest.mark.parametrize("target_size", [200, 300])
def test_box_update_preserves_similar_filenames(
    tmp_path: Path, target_size: int
) -> None:
    from Backend.Core.layout_master import conform_pdf_to_box_template

    destination = tmp_path / "paper.pdf"
    sentinel = tmp_path / "paper.layout-tmp.pdf"
    sentinel.write_bytes(b"keep")
    canvas = Canvas(str(destination), pagesize=(200, 200))
    canvas.drawString(40, 40, "Retained")
    canvas.save()
    boxes: dict[str, Iterable[float]] = {
        key: [0, 0, target_size, target_size]
        for key in ("media", "crop", "trim", "art", "bleed")
    }
    boxes["trim"] = [10, 10, 180, 180]
    conform_pdf_to_box_template(destination, boxes)
    assert destination.stat().st_mode & 0o777 == 0o600
    with pdf.open(destination) as document:
        assert "Retained" in document[0].get_text()
    assert sentinel.read_bytes() == b"keep"
    assert set(tmp_path.iterdir()) == {sentinel, destination}


def test_failed_box_rewrite_removes_only_owned_temporary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from Backend.Core.layout_master import conform_pdf_to_box_template

    destination = tmp_path / "paper.pdf"
    canvas = Canvas(str(destination), pagesize=(200, 200))
    canvas.drawString(40, 40, "Unchanged")
    canvas.save()
    before = destination.read_bytes()

    def fail(*args: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(pdf.Document, "save", fail)
    with pytest.raises(OSError, match="disk full"):
        conform_pdf_to_box_template(
            destination,
            {
                key: [0, 0, 300, 300]
                for key in ("media", "crop", "trim", "art", "bleed")
            },
        )
    assert destination.read_bytes() == before
    assert list(tmp_path.iterdir()) == [destination]


def test_novelty_ignores_links_pipes_and_oversized_history(tmp_path: Path) -> None:
    import os

    from Backend.Core.assessment_quality import (
        _MAX_HISTORY_PACKAGE_BYTES,
        validate_package_novelty,
    )

    current = tmp_path / "current-assessment.json"
    current.write_text(
        '{"schema_version":1,"items":[{"id":"q","subject":"business","paper":"1","prompt":"Describe profit."}]}'
    )
    (tmp_path / "link-assessment.json").symlink_to(current)
    os.mkfifo(tmp_path / "pipe-assessment.json")
    with (tmp_path / "large-assessment.json").open("wb") as stream:
        stream.truncate(_MAX_HISTORY_PACKAGE_BYTES + 1)
    report = validate_package_novelty(current, history_root=tmp_path)
    assert report["skipped_history_packages"] == 3
    assert report["passed"] is None
    assert report["historic_comparisons"] == 0


def test_untrusted_objectives_are_checked_before_allocating_credit() -> None:
    from Backend.Core.exam_blueprints import validate_generated_paper
    from tests.test_exam_blueprints import paper, rule

    generated = paper()
    question = generated.sections[0].options[0].questions[0]
    question.assessment_objectives = {"AO1": 5000}
    with pytest.raises(ValueError, match="assessment metadata"):
        validate_generated_paper(generated, rule(), {"a"})
    assert not question.structured_mark_scheme


def test_empty_choice_scheme_is_rejected_before_hydration() -> None:
    from Backend.Core.exam_blueprints import validate_generated_paper
    from tests.test_exam_blueprints import paper, rule

    configured = rule()
    generated = paper()
    question = generated.sections[0].options[0].questions[0]
    question.kind = configured.sections[0].questions[0].kind = "multiple_choice"
    question.mark_scheme = []
    with pytest.raises(ValueError, match="has no mark scheme"):
        validate_generated_paper(generated, configured, {"a"})


@pytest.mark.parametrize(
    "change",
    [
        {"schema_version": True},
        {"schema_version": 1.0},
        {"preview": 1},
        {"items": [{"marks": True}]},
    ],
)
def test_assessment_rejects_numeric_type_aliases(
    tmp_path: Path, change: dict[str, object]
) -> None:
    import json

    from Backend.Core.assessment_package import load_assessment_package

    path = tmp_path / "package.json"
    document = {"schema_version": 1, "preview": True, "subject": "accounting", **change}
    path.write_text(json.dumps(document))
    with pytest.raises(ValueError, match=r"schema version|preview|invalid marks"):
        load_assessment_package(path)


@pytest.mark.parametrize(
    "field",
    [
        "total_setups",
        "total_purchase_orders",
        "product_units",
        "product_a_scarce_hours",
        "product_b_scarce_hours",
    ],
)
def test_accounting_rejects_zero_denominators(field: str) -> None:
    from Backend.Core.subjects import accounting

    scarce = "scarce" in field
    rule = "costing_3" if scarce else "costing_1"
    source = dict.fromkeys(accounting.MANAGEMENT_INPUT_UNITS[rule], 1)
    source[field] = 0
    with pytest.raises(ValueError, match=field):
        if scarce:
            accounting.accounting_scarce_labour_marking(source, "Product A")
        else:
            accounting.accounting_abc_marking(source)
    with pytest.raises(ValueError, match=field):
        accounting._management({"source_data": source}, rule)


def test_incomplete_asset_extract_cannot_be_solved() -> None:
    from Backend.Core.subjects.accounting import solve_accounting_calculation

    assert (
        solve_accounting_calculation(
            {
                "rule_id": "statement_extract",
                "authoring_context": {
                    "preserve_prompt": True,
                    "preserve_mark_scheme": True,
                    "opening_balances": {},
                    "depreciation_policy": {},
                },
            }
        )
        is None
    )


def test_partnership_requires_valid_periods_and_profit_shares() -> None:
    from Backend.Core.subjects.accounting import _appropriation, _retirement

    with pytest.raises(ValueError, match="periods"):
        _appropriation({"source_data": {"period_months": [True, 11]}})
    with pytest.raises(ValueError, match="positive total"):
        _retirement(
            {
                "source_data": {
                    "old_profit_sharing_ratio": {"M": 1, "N": 1},
                    "new_profit_sharing_ratio": {"M": 0},
                }
            }
        )


@pytest.mark.parametrize("value", ["1e1000000", "1e-1000000", "0e123456"])
def test_selected_response_rejects_extreme_exponents(value: str) -> None:
    from Backend.Core.subjects.selected_response import solve_selected_response

    contract = {
        "operation": "index_percentage_increase",
        "unit": "index",
        "decimal_places": 1,
        "inputs": {"base": value, "rate_percent": 1},
    }
    with pytest.raises(ValueError, match="supported precision"):
        solve_selected_response(
            {
                "kind": "multiple_choice",
                "marks": 1,
                "choices": ["1", "2", "3", "4"],
                "authoring_context": {"selected_response_contract": contract},
            }
        )


def test_packaged_generation_skips_git_even_inside_a_checkout(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import sys

    from Backend.Core import generation

    def unexpected(*args: object, **kwargs: object) -> None:
        pytest.fail("repository lookup invoked Git outside a development checkout")

    monkeypatch.setattr(generation, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(generation.subprocess, "run", unexpected)
    assert generation._repository_commit() is None
    (tmp_path / ".git").mkdir()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert generation._repository_commit() is None
