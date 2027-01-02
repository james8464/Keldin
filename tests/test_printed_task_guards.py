"""Check that printed inputs support the answer claimed in each task."""

import pytest

from Backend.Core.subjects import aqa_paper_one_skeleton as skeleton
from Backend.Core.subjects import aqa_truth_table as truth
from Backend.Core.subjects import ocr_macro_essays as essays
from Backend.Core.subjects.aqa_floating_point import (
    SIGNED_SENSOR_STEM,
    solve_floating_task,
)
from Backend.Core.subjects.ocr_economics_choices import ocr_calculation_case


@pytest.mark.parametrize(
    "operation,inputs",
    [
        ("consumer_price_inflation", {}),
        ("simple_expenditure_multiplier", dict(marginal_propensity_to_consume="NaN")),
        ("simple_expenditure_multiplier", dict(marginal_propensity_to_consume="1")),
        (
            "consumer_price_inflation",
            dict(
                consumer_previous="90",
                consumer_current="89",
                producer_previous="80",
                producer_current="90",
            ),
        ),
        (
            "exchange_purchase_cost",
            dict(euro_price="2", euros_per_pound="1.2", quantity="0.5"),
        ),
        (
            "unit_labour_cost_reduction",
            dict(hourly_wage="10", before_output="2", after_output="2"),
        ),
        (
            "four_firm_concentration",
            dict(first="10", second="7", third="6", fourth="4", total="26"),
        ),
    ],
)
def test_public_calculations_require_consistent_inputs(operation, inputs):
    with pytest.raises(ValueError, match="public calculation"):
        ocr_calculation_case(operation, inputs)


def test_essay_work_is_returned_by_value():
    prompt = next(iter(essays._BY_PROMPT))
    work = essays.ocr_macro_essay_work(prompt)
    assert work
    work.clear()
    assert essays.ocr_macro_essay_work(prompt)
    assert essays.ocr_macro_essay_work("unrelated prompt") is None


@pytest.mark.parametrize("fault", ["source", "zero", "slots"])
def test_printed_binary_shift(fault):
    task = dict(
        subject="AQA Computer Science",
        kind="floating_point",
        context=SIGNED_SENSOR_STEM,
        prompt="State whether the binary point is shifted left or right when the exponent in Figure 1 is applied.",
        response_slots=["direction"],
    )
    figure = dict(
        kind="bitgrid",
        title="Figure 1",
        headers=["Mantissa", "Exponent"],
        rows=[["010011", "0001"]],
    )
    task["stimulus"] = figure
    assert solve_floating_task(task)["answer"] == {"direction": "right"}
    if fault == "source":
        task["stimulus"] = ["bad"]
    elif fault == "zero":
        figure["rows"][0][1] = "0000"
    else:
        task["response_slots"] = []
    with pytest.raises(ValueError):
        solve_floating_task(task)


def test_truth_combination_needs_exactly_one_link():
    prompt = "Complete Figure 1 for the Boolean expression A AND B."
    for parts in (None, [None], [], [{"prompt": prompt}] * 2):
        with pytest.raises(ValueError, match="combination task"):
            truth.bind_truth_table_dependency(
                {"style_id": "truth_table_completion", "parts": parts},
                {"prompt": truth._COMBINATION_TASK},
                {},
            )


def test_truth_table_requires_distinct_inputs_and_answerable_task():
    rows = [["0", str(i // 2), str(i % 2), ""] for i in range(4)]
    source = dict(
        kind="truth_table",
        title="Figure 1",
        headers=["A", "B", "C", "X"],
        rows=rows,
        linked_prompt="Complete Figure 1 for the Boolean expression A AND B.",
    )
    task = dict(
        kind="truth_table_completion",
        subject="AQA Computer Science",
        stimulus=source,
        prompt=truth._COMBINATION_TASK,
        response_slots=["A,B,C"],
    )
    with pytest.raises(ValueError, match="no qualifying"):
        truth.solve_printed_truth_table(task)
    with pytest.raises(ValueError, match="object"):
        truth.solve_printed_truth_table({**task, "stimulus": [1]})
    assert truth.solve_printed_truth_table({**task, "prompt": "unrelated"}) is None
    task["prompt"] = source["linked_prompt"]
    with pytest.raises(ValueError, match="slots"):
        truth.solve_printed_truth_table(task)
    rows[-1] = rows[0]
    with pytest.raises(ValueError, match="distinct"):
        truth.solve_printed_truth_table(task)


@pytest.mark.parametrize("fault", ["long", "syntax", "stub", "record", "instruction"])
def test_skeleton_requires_matching_code_and_practice_data(fault):
    from cspapergen import render_pdf
    from cspapergen.generator import build_paper1_blueprint
    from cspapergen.syllabus import load_syllabus

    blueprint, _ = build_paper1_blueprint(load_syllabus(), seed=42)
    source = render_pdf.candidate_stimulus_data(blueprint.questions[10].stimulus)
    assert skeleton.read_paper_one_skeleton(source)
    if fault == "long":
        source["code"] = "x" * 4097
    elif fault == "syntax":
        source["code"] = "def ("
    elif fault == "stub":
        source["code"] = source["code"].replace("print_report", "print_summary")
    elif fault == "record":
        source["lines"][2] = "x" * 65
    else:
        source["lines"][0] = "Accept any identifier."
    with pytest.raises(ValueError):
        skeleton.read_paper_one_skeleton(source)
    assert (
        skeleton.solve_paper_one_skeleton({"kind": "adapt_program", "stimulus": [1]})
        is None
    )
