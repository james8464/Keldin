"""Workload checks must bind to both the printed problem and an independent solution."""

import pytest

from Backend.Core import model_review as review
from Backend.Core.candidate_identity import difficulty_candidate_projection
from Backend.Core.subjects.computer_science_contracts import SumTrace


@pytest.mark.parametrize(
    "kind",
    [
        "boolean-evaluation",
        "unsigned-sum",
        "bitmap-bytes",
        "denary-hex",
        "bounded-sum-trace",
    ],
)
def test_recognised_problem_without_a_solution_stops_review(kind, monkeypatch):
    parent = {}
    schema = {"kind": kind}
    marks = 2
    if kind == "boolean-evaluation":
        prompt = (
            "Calculate the output of Q = A XOR B for A = 0, B = 1 and for A = 1, B = 1."
        )
        schema = review.ocr_boolean_inputs(prompt)
    elif kind == "unsigned-sum":
        schema.update(left=25, right=32)
        prompt = review.ocr_binary_representation_stem(schema)
        marks = 4
    elif kind == "bitmap-bytes":
        schema.update(width=16, height=8, depth=4)
        prompt = review.ocr_media_size_stem(schema)
    elif kind == "denary-hex":
        schema.update(value=73)
        prompt = "Calculate the hexadecimal representation of the denary value 73."
        marks = 1
    else:
        trace = SumTrace(values=[3, 8, 4], initial_total=1, threshold=4)
        schema = trace.model_dump()
        parent = dict(
            stimulus=["Trace the algorithm.", trace.code()],
            chart_labels=["0", "1", "2"],
            chart_values=trace.values,
        )
        prompt = trace.prompt()
        marks = 3
    task = dict(
        kind="trace" if parent else "calculation",
        marks=marks,
        expected_minutes=2.0,
        prompt=prompt,
        authoring_context={"cs_input_contract": schema},
    )
    candidate = difficulty_candidate_projection(
        route="shared", review_content={"part": task, "parent_source": parent}
    )
    assert review._verified_source_workload(candidate).steps
    monkeypatch.setattr(review, "solve_computer_science_contract", lambda task: None)
    with pytest.raises(ValueError, match="no independent solution"):
        review._verified_source_workload(candidate)


def test_choice_workload_cannot_survive_a_missing_solution(monkeypatch):
    choice = dict(
        kind="multiple_choice",
        marks=1,
        task_operation="transform",
        authoring_context={
            "selected_response_contract": {
                "operation": next(iter(review.CALCULATION_PLACES))
            }
        },
    )
    monkeypatch.setattr(review, "solve_selected_response", lambda task: None)
    with pytest.raises(ValueError, match="no independent solution"):
        review._ocr_choice_and_trace_workload(choice, {})


def test_unrecognised_projections_do_not_acquire_verified_status():
    assert review._verified_source_workload({}) is None
    for route in ("unknown", "aqa-computer-science"):
        projection = difficulty_candidate_projection(
            route=route, review_content={"part": {}}
        )
        assert review._verified_source_workload(projection) is None
    assert review._review_evidence_texts({"marks": 1, "prompt": " Read  this "}) == [
        "Read this"
    ]


@pytest.mark.parametrize(
    "change",
    [
        {},
        {"options": ["a", "b"]},
        {"task_operation": "retrieve"},
        {"prompt": "What is a CPU?"},
    ],
)
def test_stored_program_requires_the_printed_task_and_expected_operation(change):
    task = {
        "prompt": "Explain the stored program concept.",
        "marks": 2,
        "task_operation": "explain",
        **change,
    }
    candidate = difficulty_candidate_projection(
        route="aqa-computer-science",
        review_content={
            "stem": "A computer executes machine-code instructions using the stored program concept.",
            "part": task,
        },
        identity_content={"question": {"style_id": "stored_program"}},
    )
    result = review._verified_source_workload(candidate)
    if change:
        assert result is None
    else:
        assert result.scope == review.AQA_STORED_PROGRAM_SCOPE
        assert len(result.steps) == 2
