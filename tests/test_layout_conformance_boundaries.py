"""Exercise printed evidence, pagination limits and rendered graph geometry."""

import json
from pathlib import Path

import numpy as np
import pytest
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen.canvas import Canvas

from Backend.Core import layout_conformance as layout
from Backend.Core.assessment_package import _extract_items
from Backend.Core.layout_master import LayoutConformanceError
from Backend.Core.overlay import graphs
from Backend.Core.subjects.economics_contracts import ECONOMICS_CONTRACT_VERSION
from tests.test_macro_graph_geometry import capture


def _pdf(path, pages, *, wide=False):
    c = Canvas(str(path), pagesize=landscape(A4) if wide else A4)
    for lines in pages:
        for i, line in enumerate(lines):
            c.drawString(85, 510 - 15 * i, line)
        c.showPage()
    c.save()
    return path


def _package(tmp_path, blueprint, subject, paper="1", *, drift=False):
    items = _extract_items(blueprint, subject=subject, paper_number=paper)
    if drift:
        items[0]["marks"] = float(items[0]["marks"])
    record = dict(
        subject=subject, paper=paper, blueprint=blueprint, items=items, preview=True
    )
    path = tmp_path / "assessment.json"
    path.write_text(json.dumps(record))
    return path


@pytest.mark.parametrize("kind,lo,hi", [("exact", 2, 2), ("range", 2, 4)])
def test_measured_count_reports_lower_bound_violation(tmp_path, kind, lo, hi):
    path = _pdf(tmp_path / "paper.pdf", [["One page"]])
    doc = layout._RenderedDocument(path, None, "1", {"page_count": 2})
    with pytest.raises(
        LayoutConformanceError, match="expected 2" if kind == "exact" else "2–4"
    ):
        layout._check_measured_pagination(
            doc, dict(kind=kind, minimum=lo, maximum=hi) if kind == "range" else None
        )


@pytest.mark.parametrize(
    "kind,lo,hi",
    [
        ("exact", True, 1),
        ("exact", 1, 1.5),
        ("exact", 1, 2),
        ("range", "1", 2),
        ("range", 1, 1),
        ("exact", 2, 2),
    ],
)
def test_measured_policy_must_be_consistent_with_its_name_and_master(
    tmp_path, kind, lo, hi, monkeypatch
):
    path = _pdf(tmp_path / "paper.pdf", [["Page"]] * int(hi))
    doc = layout._RenderedDocument(path, None, "1", {"page_count": 1})
    monkeypatch.setattr(
        layout._RenderedDocument,
        "apply_boxes",
        lambda *a, **k: pytest.fail("invalid policy applied"),
    )
    with pytest.raises(LayoutConformanceError, match="policy"):
        layout._check_measured_pagination(doc, dict(kind=kind, minimum=lo, maximum=hi))


def test_missing_layout_registry_leaves_unregistered_paper_alone(monkeypatch, tmp_path):
    monkeypatch.setattr(layout, "REGISTRY_PATH", tmp_path / "missing.json")
    assert layout.conform_generated_documents("other", "1", {}) == {}


@pytest.mark.parametrize("subject", ["computer_science", "economics"])
@pytest.mark.parametrize(
    "drift", ["identity", "items", "mark_type", "duplicate", "omitted"]
)
def test_credit_must_match_assessment_before_reading_pdf(tmp_path, subject, drift):
    part = dict(
        label="a",
        marks=1,
        prompt="Calculate output.",
        mark_breakdown="One mark",
        mark_scheme=["8;"],
        assessment_contract={
            "version": ECONOMICS_CONTRACT_VERSION,
            "published_scheme": ["8;"],
        },
        marking={"ao": "AO2", "points": ["8;"]},
    )
    if subject == "economics":
        question = {**part, "number": "1(a)"}
    else:
        question = {"number": 1, "parts": [part]}
    blueprint = {"questions": [question] * (2 if drift == "duplicate" else 1)}
    if drift == "omitted":
        if subject == "economics":
            question.pop("assessment_contract")
        else:
            question.update(
                prompt="Explain.", marks=1, parts=[], mark_scheme=["Example"]
            )
    package = _package(tmp_path, blueprint, subject, drift=drift == "mark_type")
    record = json.loads(package.read_text())
    if drift == "items":
        record["items"] = []
    if drift == "identity":
        record["paper"] = "3"
    package.write_text(json.dumps(record))
    with pytest.raises(
        LayoutConformanceError, match=r"matching|identity|duplicate|omits|versioned"
    ):
        if subject == "economics":
            layout._edexcel_printed_credit(tmp_path / "unused.pdf", package, "1", 12)
        else:
            layout._aqa_cs_printed_credit(
                tmp_path / "unused.pdf", package, 12, paper="1"
            )


@pytest.mark.parametrize(
    "printed", ["8;", "18;", "-8;", "1/8;", "0.8;", "2 + 8;", "Unrelated guidance"]
)
def test_edexcel_numeric_credit_is_not_a_suffix(tmp_path, printed):
    q = dict(
        number="1(a)",
        marks=1,
        prompt="Calculate output.",
        mark_breakdown="One mark",
        mark_scheme=["8;"],
        assessment_contract={
            "version": ECONOMICS_CONTRACT_VERSION,
            "published_scheme": ["8;"],
        },
    )
    package = _package(tmp_path, {"questions": [q]}, "economics")
    path = _pdf(
        tmp_path / "scheme.pdf",
        [["Guidance"]] * 3
        + [
            [
                "1(a)",
                "Question focus: Calculate output.",
                "Allocation: One mark",
                printed,
            ]
        ],
    )
    if printed == "8;":
        assert (
            layout._edexcel_printed_credit(path, package, "1", 4)["checked_parts"] == 1
        )
    else:
        with pytest.raises(LayoutConformanceError, match="credit"):
            layout._edexcel_printed_credit(path, package, "1", 4)


def test_edexcel_must_have_assessment(tmp_path):
    with pytest.raises(LayoutConformanceError, match="assessment package"):
        layout._edexcel_printed_credit(tmp_path / "unused", None, "1", 12)


@pytest.mark.parametrize("subject", ["computer_science_ocr", "economics_aqa"])
@pytest.mark.parametrize("case", ["missing", "wrong", "page_count", "mark_type"])
def test_fingerprint_schemes_fail_before_rerender(tmp_path, subject, case):
    from aqaecongen.configs import RULES
    from aqaecongen.generator import build_paper
    from aqaecongen.syllabus import load_syllabus

    if subject == "economics_aqa":
        verify = layout._check_aqa_economics_scheme
        syllabus = load_syllabus(
            Path("Resources/economics/aqa/generator/data/syllabus.json")
        )
        blueprint = build_paper(RULES["paper_1"], syllabus, 26092844).model_dump(
            mode="json"
        )
    else:
        verify = layout._check_ocr_cs_scheme
        blueprint = dict(
            paper_id="paper_1",
            questions=[
                dict(number="1", marks=1, prompt="Show output.", mark_scheme=["8"])
            ],
        )
    assessment = None
    if case != "missing":
        assessment = _package(tmp_path, blueprint, subject, drift=case == "mark_type")
    path = _pdf(tmp_path / "scheme.pdf", [["Wrong size"]])
    doc = layout._RenderedDocument(
        path, assessment, "2" if case == "wrong" else "1", {"page_count": 6}
    )
    with pytest.raises(
        LayoutConformanceError,
        match={
            "missing": "assessment package",
            "wrong": "matching",
            "mark_type": "matching",
            "page_count": "page count",
        }[case],
    ):
        verify(doc)


def test_ocr_cs_requires_portrait_opening_pages(tmp_path):
    blueprint = dict(
        paper_id="paper_1",
        questions=[dict(number="1", marks=1, prompt="Show output.", mark_scheme=["8"])],
    )
    assessment = _package(tmp_path, blueprint, "computer_science_ocr")
    path = _pdf(tmp_path / "scheme.pdf", [["Guidance"]] * 4, wide=True)
    with pytest.raises(LayoutConformanceError, match="orientation"):
        layout._check_ocr_cs_scheme(
            layout._RenderedDocument(path, assessment, "1", {"page_count": 4})
        )


@pytest.mark.parametrize("case", ["duplicate", "invalid_record", "missing_examples"])
def test_reference_solution_requires_test_examples_and_program_context(tmp_path, case):
    path = tmp_path / "appendix.pdf"
    c = Canvas(str(path), pagesize=A4)
    c.drawString(90, 790, "Question 04: Example Python 3 solution")
    c.setFont("Courier", 9)
    for i, line in enumerate(layout.paper1_reference_code(4).splitlines()):
        c.drawString(90, 760 - 13 * i, line)
    c.save()
    seen = {4} if case == "duplicate" else set()
    blueprint = {
        "program_record_name": "class" if case == "invalid_record" else "Observation"
    }
    with (
        layout.pdf_engine.open(path) as doc,
        pytest.raises(
            LayoutConformanceError,
            match={
                "duplicate": "duplicate",
                "invalid_record": "context",
                "missing_examples": "test data",
            }[case],
        ),
    ):
        layout._verify_program_appendix(
            doc[0], doc[0].get_text("words"), blueprint, seen
        )


@pytest.mark.parametrize("case", ["blank", "levels", "appendix", "missing"])
def test_cs_unassessed_or_misordered_pages_are_not_counted(tmp_path, case, monkeypatch):
    levels = "Level 1: Credit a correct reason."
    part = dict(
        label="1",
        marks=1,
        prompt="Explain.",
        marking={"ao": "AO2", "points": ["Credit point."], "levels": [levels]},
    )
    package = _package(
        tmp_path, {"questions": [{"number": 1, "parts": [part]}]}, "computer_science"
    )
    path = tmp_path / "scheme.pdf"
    c = Canvas(str(path), pagesize=A4)
    for i in range(5):
        c.drawString(85, 710, f"General guidance {i}")
        c.showPage()
    if case == "appendix":
        monkeypatch.setattr(
            layout,
            "_verify_program_appendix",
            lambda page, words, blueprint, seen: seen.add(4),
        )
        c.drawString(85, 710, "Appendix")
        c.showPage()
    c.drawString(52, 672, "01")
    c.drawString(86, 672, "1")
    c.drawString(125, 672, "Unrelated" if case == "blank" else "Credit point.")
    if case != "blank":
        c.drawString(125, 650, levels)
    if case == "levels":
        c.showPage()
        c.drawString(52, 672, "01")
        c.drawString(125, 672, "Extended response levels")
        c.drawString(125, 650, levels)
    c.save()
    with pytest.raises(
        LayoutConformanceError,
        match={
            "blank": "padding",
            "levels": "duplicate levels",
            "appendix": "after its appendix",
            "missing": "omits reference",
        }[case],
    ):
        layout._aqa_cs_printed_credit(path, package, 20, paper="1")
    assert not layout._contains_credit("8;", "   ")


def test_trade_cycle_crosses_positive_growth_trend(monkeypatch):
    data = capture(monkeypatch, graphs.trade_cycle_diagram)
    actual, trend = (data["lines"][label] for label in ("Actual GDP", "Trend GDP"))
    np.testing.assert_allclose(actual[:, 0], trend[:, 0])
    assert np.all(np.diff(trend[:, 1]) > 0)
    gap = actual[:, 1] - trend[:, 1]
    assert gap.min() < 0 < gap.max()


def test_classical_supply_and_phillips_curve_are_calibrated(monkeypatch):
    macro = capture(monkeypatch, graphs.ad_as_diagram, params={"kind": "classical"})
    assert macro["lines"]["AS"][:, 1] == pytest.approx(
        30 + 0.7 * macro["lines"]["AS"][:, 0]
    )
    data = capture(monkeypatch, graphs.phillips_curve, params={"lrpc_rate": 6.5})
    assert np.all(data["lines"]["LRPC"][:, 0] == 6.5)
    assert np.all(np.diff(data["lines"]["SRPC"][:, 1]) < 0)


@pytest.mark.parametrize(
    ("function", "kwargs", "reason"),
    [
        (graphs.phillips_curve, {"lrpc_rate": 10.5}, "lrpc_rate"),
        (graphs.monopoly_diagram, {"ar_intercept": 90}, "slope"),
        (graphs.mr_mc_ac_diagram, {"ac_at_q": 128}, "fixed costs"),
        (graphs.monopoly_diagram, {"ar_intercept": 91}, "too flat"),
        (graphs.demand_supply_diagram, {"demand_slope": 1e307}, "slopes"),
        (graphs.tax_subsidy_diagram, {"kind": "neither"}, "tax or subsidy"),
        (graphs.labour_market_diagram, {"wage": 10**500}, "finite and positive"),
    ],
)
def test_invalid_plot_parameters_rejected_before_axes(
    monkeypatch, function, kwargs, reason
):
    monkeypatch.setattr(graphs, "_ax", lambda: pytest.fail("invalid plot"))
    with pytest.raises(ValueError, match=reason):
        function(**kwargs)


def test_plot_save_error_removes_incomplete_output_and_figure(monkeypatch):
    plt = graphs._pyplot()
    before = plt.get_fignums()
    seen = []

    def fail(path, **kwargs):
        seen.append(Path(path))
        raise OSError("write failed")

    monkeypatch.setattr(plt, "savefig", fail)
    with pytest.raises(OSError, match="write failed"):
        graphs.phillips_curve()
    assert len(seen) == 1 and not seen[0].exists()
    assert plt.get_fignums() == before


@pytest.mark.parametrize("value", [True, 1.5, 0, "5", None])
def test_reference_page_count_cannot_be_coerced(tmp_path, value):
    doc = layout._RenderedDocument(
        tmp_path / "missing.pdf", None, "1", {"page_count": value}
    )
    with pytest.raises(LayoutConformanceError, match="reference page count"):
        layout._check_measured_pagination(doc, None)


def test_valid_multi_year_range_accepts_both_endpoints(tmp_path, monkeypatch):
    applied = []

    def record(document, *, strict):
        applied.append((document.path.name, strict))

    monkeypatch.setattr(layout._RenderedDocument, "apply_boxes", record)
    for n in (1, 3):
        path = _pdf(tmp_path / f"{n}.pdf", [["Questions"]] * n)
        doc = layout._RenderedDocument(path, None, "1", {"page_count": 2})
        layout._check_measured_pagination(
            doc, {"kind": "range", "minimum": 1, "maximum": 3}
        )
    assert applied == [("1.pdf", False), ("3.pdf", False)]


def test_positive_labour_scale_must_fit_vertical_extent(monkeypatch):
    monkeypatch.setattr(graphs, "_ax", lambda: pytest.fail("invalid plot"))
    with pytest.raises(ValueError, match="finite and positive"):
        graphs.labour_market_diagram(wage=1e308)
