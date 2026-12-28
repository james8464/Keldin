"""The typed full-cell response has one complete, source-bound printed matrix."""

import json
from copy import deepcopy

import pymupdf
import pytest
from cspapergen.generator import build_paper1_blueprint
from cspapergen.ollama_client import (
    _difficulty_solution,
    _part_solver_projection,
    _solve_and_reconcile_part,
)
from cspapergen.render_pdf import (
    _draw_mark_scheme_answer_artifact,
    _full_cell_matrix,
    render_mark_scheme,
)
from cspapergen.syllabus import load_syllabus


class NoModel:
    def generate_json(self, _prompt):
        pytest.fail("the matrix is determined by the printed adjacency list")


def test_matrix_review_packet_deduplicates_only_lossless_slot_fields():
    blueprint, _ = build_paper1_blueprint(load_syllabus(), seed=270248)
    question = blueprint.questions[2]
    part = question.parts[2]
    assert "Order rows and columns 1 to 6" in part.prompt
    solution, _ = _solve_and_reconcile_part(
        NoModel(), part, _part_solver_projection(question, part)
    )
    before = solution.model_dump(
        mode="json", exclude={"open_credit_contract", "program_first_failure"}
    )
    packet = _difficulty_solution(solution)

    assert "answer" not in packet and "response_slots" not in packet
    assert packet.pop("answer_slot_encoding") == "complete-answer-slots-v1"
    assert {
        **packet,
        "answer": json.dumps(packet["answer_slots"], ensure_ascii=False),
        "response_slots": list(packet["answer_slots"]),
    } == before
    assert len(packet["answer_slots"]) == 36


def test_matrix_review_packet_refuses_a_contradictory_slot_encoding():
    blueprint, _ = build_paper1_blueprint(load_syllabus(), seed=270248)
    question = blueprint.questions[2]
    part = question.parts[2]
    solution, _ = _solve_and_reconcile_part(
        NoModel(), part, _part_solver_projection(question, part)
    )
    wrong = solution.model_copy(update={"answer": "{}"})
    with pytest.raises(ValueError, match="inconsistent matrix answer slots"):
        _difficulty_solution(wrong)


def test_full_cell_contract_prints_exactly_one_complete_answer_grid(tmp_path):
    blueprint, _ = build_paper1_blueprint(load_syllabus(), seed=270100)
    before = deepcopy(blueprint.model_dump(mode="json"))
    question = blueprint.questions[2]
    part = question.parts[2]
    output = tmp_path / "scheme.pdf"
    render_mark_scheme(blueprint, output)
    with pymupdf.open(output) as pdf:
        pages = [
            page for page in pdf if "Completed adjacency matrix" in page.get_text()
        ]
        assert len(pages) == 1
        page = pages[0]
        assert "Alternative" not in page.get_text()
        cells = sorted(
            (
                drawing["rect"]
                for drawing in page.get_drawings()
                # PDF coordinates lose a fraction of a point when shifted.
                if drawing["rect"].width == pytest.approx(16, abs=0.001)
                and drawing["rect"].height == pytest.approx(16, abs=0.001)
            ),
            key=lambda rect: (rect.y0, rect.x0),
        )
        assert len(cells) == 49
        actual = {
            f"r{row}c{column}": page.get_textbox(cells[row * 7 + column]).strip()
            for row in range(1, 7)
            for column in range(1, 7)
        }
        solution, _ = _solve_and_reconcile_part(
            NoModel(), part, _part_solver_projection(question, part)
        )
        assert actual == solution.answer_slots
        assert set(actual) == set(part.response_slots)
        text = page.get_text()
        assert "At least 32 cells correct (1 mark)" in text
        assert "All 36 cells correct (1 additional mark)" in text
        assert "mark for symmetry" not in text
    assert blueprint.model_dump(mode="json") == before


def test_recursive_trace_answer_grid_uses_the_printed_neighbour_order():
    blueprint, _ = build_paper1_blueprint(load_syllabus(), seed=270248)
    question = blueprint.questions[2]
    code = question.stimulus.code.replace("3:[2,6]", "3:[6,2]")
    revised = question.model_copy(
        update={"stimulus": question.stimulus.model_copy(update={"code": code})}
    )

    class Recorder:
        def __init__(self):
            self.text: list[str] = []

        def drawString(self, _x, _y, value):
            self.text.append(value)

        def setFont(self, *_args):
            pass

        def setFillColor(self, *_args):
            pass

        def rect(self, *_args, **_kwargs):
            pass

    recorder = Recorder()
    _draw_mark_scheme_answer_artifact(recorder, revised, revised.parts[4], 700)
    assert recorder.text[4:] == [
        "3 / 6",
        "{}",
        "{3}",
        "True",
        "6 / 6",
        "{3}",
        "{3}",
        "",
    ]


@pytest.mark.parametrize("bad_key", [None, ["0"], ["1", "0"]])
def test_full_cell_solver_refuses_wrong_printed_credit(bad_key):
    blueprint, _ = build_paper1_blueprint(load_syllabus(), seed=270100)
    question = blueprint.questions[2]
    part = question.parts[2]
    if bad_key is None:
        del part.marking.closed_answers["r1c2"]
    else:
        part.marking.closed_answers["r1c2"] = bad_key
    with pytest.raises(ValueError, match=r"slot key|disagrees at slot r1c2"):
        _solve_and_reconcile_part(
            NoModel(), part, _part_solver_projection(question, part)
        )


@pytest.mark.parametrize("change", ["missing", "extra", "nonbinary", "duplicate_slot"])
def test_full_cell_rendering_refuses_malformed_answer_binding(change):
    blueprint, _ = build_paper1_blueprint(load_syllabus(), seed=270100)
    part = blueprint.questions[2].parts[2]
    if change == "missing":
        del part.marking.closed_answers["r1c1"]
    elif change == "extra":
        part.marking.closed_answers["r7c7"] = ["0"]
    elif change == "nonbinary":
        part.marking.closed_answers["r1c1"] = ["2"]
    else:
        part.response_slots.append("r1c1")
    with pytest.raises(ValueError, match="bind every binary cell"):
        _full_cell_matrix(part)
