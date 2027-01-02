import random

import pytest
from cspapergen.generator import build_paper1_blueprint, build_topic_question_bank
from cspapergen.ollama_client import _part_solver_item
from cspapergen.question_bank import QUESTION_STYLES, build_question
from cspapergen.syllabus import load_syllabus

from Backend.Core import independent_solver
from Backend.Core.independent_solver import IndependentSolver, reconcile_solution
from tests.support.solver_responses import complete_solver_response


def solve(question, part, answers):
    class Client:
        def generate_json(self, _prompt):
            return complete_solver_response({"answer": answers, "mark_points": answers})

    return IndependentSolver(Client()).solve(_part_solver_item(question, part), [])


@pytest.mark.parametrize(
    "style_id,part_index,answers",
    [
        (
            "data_structures_stack_queue",
            0,
            {"bottom-1": "53", "bottom-2": "62", "bottom-3": "18"},
        ),
        (
            "data_structures_stack_queue",
            1,
            {
                "removed-1": "53",
                "removed-2": "31",
                "removed-3": "62",
                "removed-4": "18",
            },
        ),
        ("data_structures_hash", 0, {"key-4": "4", "key-15": "5", "key-26": "6"}),
        (
            "data_structures_tree",
            0,
            {
                "node-50-parent": "none",
                "node-50-side": "root",
                "node-30-parent": "50",
                "node-30-side": "left",
                "node-70-parent": "50",
                "node-70-side": "right",
                "node-20-parent": "30",
                "node-20-side": "left",
                "node-40-parent": "30",
                "node-40-side": "right",
                "node-60-parent": "70",
                "node-60-side": "left",
            },
        ),
        (
            "data_structures_tree",
            1,
            {
                "visit-1": "20",
                "visit-2": "30",
                "visit-3": "40",
                "visit-4": "50",
                "visit-5": "60",
                "visit-6": "70",
            },
        ),
        (
            "data_structures_graph",
            0,
            {f"visit-{n}": v for n, v in enumerate("ABCDEF", 1)},
        ),
        (
            "data_structures_graph",
            1,
            {"route-in-order": "A,C,F", "edges": "2"},
        ),
        (
            "functional_programming",
            0,
            {"output-in-order": "16,36,25"},
        ),
        ("functional_recursion", 1, {"result": "15"}),
        ("erd_keys", 0, {"cardinality": "one-to-many"}),
        ("fibonacci_recursion", 1, {"result": "8"}),
        ("floating_point", 0, {"direction": "right"}),
        ("floating_point", 1, {"normalised": "yes", "leading-mantissa-bits": "10"}),
        ("floating_point", 5, {"error": "underflow"}),
        ("binary_arithmetic_short", 0, {"8-bit-result": "01111111"}),
    ],
)
def test_finite_outputs_are_keyed_and_reject_a_changed_value(
    style_id, part_index, answers, monkeypatch
):
    # Exercise the generic closed-slot reconciliation with deliberately wrong model values.
    monkeypatch.setattr(
        independent_solver, "_deterministic_subject_solution", lambda _: None
    )
    style = next(style for style in QUESTION_STYLES if style.id == style_id)
    # Retain the signed mantissa and positive shift exercised by the original fixture.
    seed = 426 if style_id == "floating_point" else 7
    question = build_question(style, 1, style.totals[0], random.Random(seed))
    if style_id == "floating_point":
        assert question.stimulus is not None
        assert question.stimulus.rows == [["101010", "0010"]]
    part = question.parts[part_index]
    assert set(part.response_slots) == set(answers)
    assert reconcile_solution(
        solve(question, part, answers), part.marking.model_dump()
    ).passed
    wrong = {**answers, next(iter(answers)): "wrong"}
    assert not reconcile_solution(
        solve(question, part, wrong), part.marking.model_dump()
    ).passed


@pytest.mark.parametrize(
    "seed,question_index,part_index,answers",
    [
        (7, 0, 7, {"passes": "10"}),
        (123, 5, 0, {"S2-input-0": "S1", "S2-input-1": "S2"}),
        (7, 5, 0, {"S2-input-0": "S2", "S2-input-1": "S1"}),
        (7, 5, 4, {"answer": "no"}),
    ],
)
def test_paper1_finite_outputs_are_checked_exhaustively(
    seed, question_index, part_index, answers
):
    paper, _ = build_paper1_blueprint(load_syllabus(), seed=seed)
    question = paper.questions[question_index]
    part = question.parts[part_index]
    assert set(part.response_slots) == set(answers)
    assert reconcile_solution(
        solve(question, part, answers), part.marking.model_dump()
    ).passed
    solution = solve(question, part, {})
    assert solution.answer_slots == answers
    bad_marking = part.marking.model_dump()
    bad_slot = next(iter(answers))
    bad_marking["closed_answers"][bad_slot] = ["wrong", answers[bad_slot]]
    assert not reconcile_solution(solution, bad_marking).passed


def test_paper1_graph_credits_valid_alternatives_and_correct_matrix_cells():
    paper, _ = build_paper1_blueprint(load_syllabus(), seed=123)
    graph = paper.questions[2]
    cycle, matrix = graph.parts[1:3]
    assert "simple cycle" in cycle.prompt
    assert any(
        "any valid simple cycle" in note.casefold() for note in cycle.marking.accept
    )
    assert matrix.marks == 2
    assert len(matrix.marking.points) == 2
    assert "At least 32 cells correct (1 mark)" in matrix.marking.points[0]
    assert "All 36 cells correct (1 additional mark)" in matrix.marking.points[1]


def test_paper1_trace_asks_for_each_credited_response_and_keeps_legacy_solver():
    paper, _ = build_paper1_blueprint(load_syllabus(), seed=270248)
    graph = paper.questions[2]
    part = graph.parts[4]
    assert "including the initial call" in part.prompt
    assert "initial call's return value" in part.prompt
    assert any("initial call returns True" in point for point in part.marking.points)
    legacy = part.model_copy(
        update={
            "prompt": (
                "Trace the call reachable(3, 6, set()). The third argument is an initially "
                "empty set. Record, in order, every recursive call and every change made to visited."
            )
        }
    )
    solver = IndependentSolver()
    current = solver.solve(_part_solver_item(graph, part), [])
    replayed = solver.solve(_part_solver_item(graph, legacy), [])
    assert current.answer_slots == replayed.answer_slots


def test_paper1_recursive_trace_is_recomputed_from_the_listing():
    paper, _ = build_paper1_blueprint(load_syllabus(), seed=270248)
    question = paper.questions[2]
    part = question.parts[4]
    solution = IndependentSolver().solve(_part_solver_item(question, part), [])
    assert solution.solution_source == "deterministic-candidate-inputs"
    expected = {
        "called-current-vertices-in-order": "3,2,1,4,5,6",
        "visited-additions-in-order": "3,2,1,4,5",
        "result": "True",
    }
    assert solution.answer_slots == expected
    marking = part.marking.model_dump()
    assert reconcile_solution(solution, marking).passed
    marking["closed_answers"]["visited-additions-in-order"].append("3,2,1,4,5,6")
    assert not reconcile_solution(solution, marking).passed


def test_paper1_recursive_trace_respects_neighbour_order():
    paper, _ = build_paper1_blueprint(load_syllabus(), seed=270248)
    question = paper.questions[2]
    assert question.stimulus is not None
    code = question.stimulus.code.replace("3:[2,6]", "3:[6,2]")
    revised = question.model_copy(
        update={"stimulus": question.stimulus.model_copy(update={"code": code})}
    )
    part = revised.parts[4]
    solution = IndependentSolver().solve(_part_solver_item(revised, part), [])
    assert solution.answer_slots == {
        "called-current-vertices-in-order": "3,6",
        "visited-additions-in-order": "3",
        "result": "True",
    }
    assert not reconcile_solution(solution, part.marking.model_dump()).passed


def test_paper1_recursive_trace_refuses_a_different_printed_algorithm():
    paper, _ = build_paper1_blueprint(load_syllabus(), seed=270248)
    question = paper.questions[2]
    assert question.stimulus is not None
    code = question.stimulus.code.replace(
        "if current == target", "if current != target"
    )
    revised = question.model_copy(
        update={"stimulus": question.stimulus.model_copy(update={"code": code})}
    )
    with pytest.raises(ValueError, match="unsupported recursive trace algorithm"):
        IndependentSolver().solve(_part_solver_item(revised, revised.parts[4]), [])


@pytest.mark.parametrize(("n", "seed"), [(4, 7), (5, 270248), (6, 26080108), (29, 42)])
def test_paper1_recursive_call_arguments_are_checked_against_the_printed_key(n, seed):
    import re

    paper, _ = build_paper1_blueprint(load_syllabus(), seed=seed)
    question = paper.questions[4]
    original = question.parts[0]
    part = original.model_copy(
        update={"prompt": re.sub(r"n = \d+", f"n = {n}", original.prompt)}
    )
    item = _part_solver_item(question, part)
    solution = IndependentSolver().solve(item, [])
    assert solution.solution_source == "deterministic-candidate-inputs"
    assert solution.answer_slots == {
        "first-call-n": str(n - 1),
        "second-call-n": str(n - 2),
    }
    marking = original.marking.model_dump()
    marking["closed_answers"] = {
        key: [value] for key, value in solution.answer_slots.items()
    }
    marking["points"] = [
        f"The initial call makes the recursive call value({n - 1});",
        f"That call then makes the recursive call value({n - 2});",
    ]
    assert reconcile_solution(solution, marking).passed
    wrong_key = {**marking["closed_answers"], "second-call-n": [str(n - 3)]}
    assert not reconcile_solution(
        solution, {**marking, "closed_answers": wrong_key}
    ).passed
    marking["points"][1] = f"That call then makes the recursive call value({n - 3});"
    assert not reconcile_solution(solution, marking).passed


def test_paper1_recursive_call_arguments_reject_a_different_function():
    paper, _ = build_paper1_blueprint(load_syllabus(), seed=270248)
    question = paper.questions[4]
    assert question.stimulus is not None
    code = question.stimulus.code.replace("value(n - 1)", "value(n - 2)")
    revised = question.model_copy(
        update={"stimulus": question.stimulus.model_copy(update={"code": code})}
    )
    with pytest.raises(ValueError, match="unsupported recursive call function"):
        IndependentSolver().solve(_part_solver_item(revised, revised.parts[0]), [])


def test_paper1_matrix_keys_do_not_reveal_which_cells_contain_one():
    paper, _ = build_paper1_blueprint(load_syllabus(), seed=270248)
    question = paper.questions[2]
    part = question.parts[2]
    rows = ["010100", "101010", "010001", "100010", "010101", "001010"]
    answers = {
        f"r{r}c{c}": value
        for r, row in enumerate(rows, 1)
        for c, value in enumerate(row, 1)
    }
    assert "complete every cell" in part.prompt.casefold()
    assert "1 for an edge and 0 otherwise" in part.prompt.casefold()
    assert "record only" not in part.prompt.casefold()
    assert set(part.response_slots) == set(answers)
    solution = IndependentSolver().solve(_part_solver_item(question, part), [])
    assert solution.solution_source == "deterministic-candidate-inputs"
    assert solution.answer_slots == answers
    marking = part.marking.model_dump()
    assert reconcile_solution(solution, marking).passed
    assert not reconcile_solution(
        solution.model_copy(update={"solution_source": "independent-model"}), marking
    ).passed
    for bad in (["0"], ["1", "0"], ["1", "1"]):
        wrong_key = {**marking["closed_answers"], "r1c2": bad}
        assert not reconcile_solution(
            solution, {**marking, "closed_answers": wrong_key}
        ).passed


def test_paper1_matrix_changes_when_the_printed_graph_changes() -> None:
    paper, _ = build_paper1_blueprint(load_syllabus(), seed=270248)
    question = paper.questions[2]
    part = question.parts[2]
    assert question.stimulus is not None
    code = question.stimulus.code.replace("1:[2,4]", "1:[4]").replace(
        "2:[1,3,5]", "2:[3,5]"
    )
    changed = question.model_copy(
        update={"stimulus": question.stimulus.model_copy(update={"code": code})}
    )
    solution = IndependentSolver().solve(_part_solver_item(changed, part), [])
    assert solution.answer_slots["r1c2"] == solution.answer_slots["r2c1"] == "0"
    assert len(solution.answer_slots) == 36
    assert not reconcile_solution(solution, part.marking.model_dump()).passed


@pytest.mark.parametrize(
    "replacement",
    ["1:[4]", "1:[1,2,4]", "1:[2,2,4]", "1:[2,4,7]", "1:neighbors()", "1:[2,4], 1:[]"],
)
def test_paper1_matrix_refuses_invalid_printed_lists(replacement: str) -> None:
    paper, _ = build_paper1_blueprint(load_syllabus(), seed=270248)
    question = paper.questions[2]
    assert question.stimulus is not None
    code = question.stimulus.code.replace("1:[2,4]", replacement)
    changed = question.model_copy(
        update={"stimulus": question.stimulus.model_copy(update={"code": code})}
    )
    with pytest.raises(ValueError, match="adjacency matrix"):
        IndependentSolver().solve(_part_solver_item(changed, question.parts[2]), [])


def test_paper1_matrix_refuses_an_incomplete_cell_contract() -> None:
    paper, _ = build_paper1_blueprint(load_syllabus(), seed=270248)
    question = paper.questions[2]
    part = question.parts[2]
    incomplete = part.model_copy(update={"response_slots": part.response_slots[:-1]})
    with pytest.raises(ValueError, match="a slot for every printed cell"):
        IndependentSolver().solve(_part_solver_item(question, incomplete), [])


def test_paper1_matrix_refuses_a_second_printed_assignment() -> None:
    paper, _ = build_paper1_blueprint(load_syllabus(), seed=270248)
    question = paper.questions[2]
    assert question.stimulus is not None
    code = question.stimulus.code + "\nAL = {}"
    changed = question.model_copy(
        update={"stimulus": question.stimulus.model_copy(update={"code": code})}
    )
    with pytest.raises(ValueError, match="adjacency matrix"):
        IndependentSolver().solve(_part_solver_item(changed, question.parts[2]), [])


@pytest.mark.parametrize(
    ("edges", "a", "b"),
    [
        ("Edges: A-B, B-C, C-D, D-A", "0,0,1,0", "0,0,0,1"),
        ("Edges: A-B, B-C, C-D, D-A, A-C", "0,1,1,1", "1,0,1,1"),
    ],
)
def test_topic_graph_two_step_matrix_uses_original_links(edges, a, b):
    question = build_topic_question_bank(
        load_syllabus(), topic_id="4.2", seed=26080110
    ).questions[3]
    part = question.parts[2]
    assert "isolated" not in part.prompt
    question.stimulus.code = edges
    result = IndependentSolver().solve(_part_solver_item(question, part), [])
    assert result.answer_slots == {"row-A": a, "row-B": b}
    scheme = part.marking.model_dump()
    scheme["points"] = [f"Row A is {a}.", f"Row B is {b}."]
    scheme["closed_answers"] = {"row-A": [a], "row-B": [b]}
    assert reconcile_solution(result, scheme).passed
    scheme["points"][0] = "Row A is 1,1,1,1."
    assert not reconcile_solution(result, scheme).passed
    part.response_slots = ["row-A", "column-B"]
    with pytest.raises(ValueError, match="adjacency matrix"):
        _part_solver_item(question, part)


@pytest.mark.parametrize("vertex", ["E", "F"])
def test_new_isolated_vertex_row_and_column_need_no_model(vertex) -> None:
    bank = build_topic_question_bank(load_syllabus(), topic_id="4.2", seed=26092850)
    question = bank.questions[3]
    original = question.parts[2]
    part = original.model_copy(
        update={
            "prompt": f"Complete the adjacency matrix after adding isolated vertex {vertex} to the graph by stating its new row {vertex} and new column {vertex}, including the diagonal.",
            "response_slots": [f"row-{vertex}", f"column-{vertex}"],
        }
    )

    solution = IndependentSolver().solve(_part_solver_item(question, part), [])
    assert solution.solution_source == "deterministic-candidate-inputs"
    assert solution.answer_slots == {
        f"row-{vertex}": "0,0,0,0,0",
        f"column-{vertex}": "0,0,0,0,0",
    }
    marking = part.marking.model_dump()
    marking["points"] = [
        f"All five entries of row {vertex} are zero.",
        f"All five entries of column {vertex} are zero because {vertex} is isolated.",
    ]
    marking["closed_answers"] = {slot: ["0 0 0 0 0"] for slot in part.response_slots}
    assert reconcile_solution(solution, marking).passed
    for wrong in ("0 0 0 0", "0 0 1 0 0"):
        bad_key = {**marking["closed_answers"], f"column-{vertex}": [wrong]}
        assert not reconcile_solution(
            solution, {**marking, "closed_answers": bad_key}
        ).passed
    wrong_print = [marking["points"][0].replace("zero", "one"), marking["points"][1]]
    assert not reconcile_solution(solution, {**marking, "points": wrong_print}).passed


@pytest.mark.parametrize(
    "change",
    [
        {
            "prompt": "Complete the adjacency matrix after adding isolated vertex A to the graph by stating its new row A and new column A, including the diagonal.",
            "response_slots": ["row-A", "column-A"],
        },
        {"response_slots": ["row-E", "column-F"]},
    ],
)
def test_isolated_vertex_contract_requires_new_vertex_and_both_slots(change) -> None:
    bank = build_topic_question_bank(load_syllabus(), topic_id="4.2", seed=26092850)
    question = bank.questions[3]
    part = question.parts[2].model_copy(
        update={
            "prompt": "Complete the adjacency matrix after adding isolated vertex E to the graph by stating its new row E and new column E, including the diagonal.",
            **change,
        }
    )
    with pytest.raises(ValueError, match="adjacency matrix"):
        _part_solver_item(question, part)


@pytest.mark.parametrize(
    "edges,order,expected",
    [
        (
            "Edges: A-B, B-C, C-D, D-A",
            "A, B, C, D",
            {
                "row-A": "0,1,0,1",
                "row-B": "1,0,1,0",
                "row-C": "0,1,0,1",
                "row-D": "1,0,1,0",
            },
        ),
        (
            "Edges: A-B, B-C, B-D",
            "D, B, A, C",
            {
                "row-D": "0,1,0,0",
                "row-B": "1,0,1,1",
                "row-A": "0,1,0,0",
                "row-C": "0,1,0,0",
            },
        ),
    ],
)
def test_topic_matrix_is_derived_from_public_edges_and_requested_order(
    edges, order, expected
) -> None:
    bank = build_topic_question_bank(load_syllabus(), topic_id="4.2", seed=26092850)
    original = bank.questions[3]
    assert original.stimulus is not None
    question = original.model_copy(
        update={"stimulus": original.stimulus.model_copy(update={"code": edges})}
    )
    original_part = question.parts[0]
    part = original_part.model_copy(
        update={
            "prompt": f"Complete an adjacency matrix for this graph using the vertex order {order}. Use 1 for an edge and 0 otherwise."
        }
    )

    class NoModel:
        def generate_json(self, _prompt):
            pytest.fail("the printed graph is sufficient to compute the matrix")

    solution = IndependentSolver(NoModel()).solve(_part_solver_item(question, part), [])
    assert solution.solution_source == "deterministic-candidate-inputs"
    assert solution.answer_slots == expected
    marking = part.marking.model_dump()
    vertices = order.split(", ")
    marking["closed_answers"] = {slot: [value] for slot, value in expected.items()}
    marking["points"] = [
        f"Rows {left} and {right} are {expected[f'row-{left}']} and {expected[f'row-{right}']}."
        for left, right in zip(vertices[::2], vertices[1::2], strict=True)
    ]
    assert reconcile_solution(solution, marking).passed
    assert not reconcile_solution(
        solution,
        {
            **marking,
            "points": [*marking["points"], "Rows A and B are 1,1,1,1 and 0,0,0,0."],
        },
    ).passed
    assert not reconcile_solution(
        solution,
        {
            **marking,
            "closed_answers": {
                **marking["closed_answers"],
                "row-A": ["1,1,1,1", expected["row-A"]],
            },
        },
    ).passed


@pytest.mark.parametrize(
    "edges",
    [
        "Edges: A-A",
        "Edges: A-E",
        "Edges: A-B, B-A",
        "Edges: A-B\nThere are more edges.",
    ],
)
def test_topic_matrix_refuses_ambiguous_or_out_of_range_printed_edges(edges) -> None:
    bank = build_topic_question_bank(load_syllabus(), topic_id="4.2", seed=26092850)
    original = bank.questions[3]
    assert original.stimulus is not None
    question = original.model_copy(
        update={"stimulus": original.stimulus.model_copy(update={"code": edges})}
    )
    with pytest.raises(ValueError, match="adjacency matrix"):
        _part_solver_item(question, question.parts[0])


@pytest.mark.parametrize("seed", [26080110, 26092850, 26092851])
def test_topic_matrix_requires_inference_from_changed_degrees(seed):
    bank = build_topic_question_bank(load_syllabus(), topic_id="4.2", seed=seed)
    question = bank.questions[3]
    part = question.parts[0]
    result = IndependentSolver().solve(_part_solver_item(question, part), [])
    assert result.solution_source == "deterministic-candidate-inputs"
    assert reconcile_solution(result, part.marking.model_dump()).passed
    degrees = part.prompt.split("D are ")[1].split(".")[0].split(", ")
    rows = [result.answer_slots[f"row-{v}"].split(",") for v in "ABCD"]
    assert [row.count("1") for row in rows] == list(map(int, degrees))
    assert all(rows[i][j] == rows[j][i] for i in range(4) for j in range(4))
    assert sum(map(int, degrees)) == 2 * question.stimulus.code.count(", ")


@pytest.mark.parametrize("degrees", ["1, 2, 1, 2", "1, 1, 1, 2", "2, 2, 2, 2"])
def test_topic_matrix_rejects_impossible_degree_changes(degrees):
    question = build_topic_question_bank(
        load_syllabus(), topic_id="4.2", seed=26080110
    ).questions[3]
    question.stimulus.code = "Edges: A-B, B-C, C-D, D-A"
    part = question.parts[0]
    original = part.prompt.split("D are ")[1].split(".")[0]
    part.prompt = part.prompt.replace(original, degrees)
    with pytest.raises(ValueError, match="adjacency matrix degrees"):
        _part_solver_item(question, part)


def test_functional_list_trace_is_derived_without_model_arithmetic() -> None:
    bank = build_topic_question_bank(load_syllabus(), topic_id="4.12", seed=26092852)
    question = bank.questions[0]
    part = question.parts[0]

    class NoModelArithmetic:
        def generate_json(self, _prompt):
            raise AssertionError("functional list trace must be source-derived")

    solution = IndependentSolver(NoModelArithmetic()).solve(
        _part_solver_item(question, part), []
    )
    assert solution.solution_source == "deterministic-candidate-inputs"
    assert solution.answer_slots == {
        "filtered-values": "[8, 9, 6]",
        "mapped-values": "[16, 18, 12]",
        "total-values": "23",
        "total-mapped": "46",
    }
    assert reconcile_solution(solution, part.marking.model_dump()).passed


@pytest.mark.parametrize("seed", [0, 1, 2, 22])
def test_functional_list_export_uses_the_same_notation_as_printed_credit(seed):
    bank = build_topic_question_bank(load_syllabus(), topic_id="4.12", seed=seed)
    part = bank.questions[0].parts[0]
    for key, line in zip(
        ("filtered-values", "mapped-values"), part.marking.points[:2], strict=True
    ):
        printed_value = line.partition(" = ")[2].removesuffix(".")
        assert printed_value.startswith("[") and printed_value.endswith("]")
        assert part.marking.closed_answers[key] == [printed_value]


def test_truth_input_combination_preserves_all_valid_rows_without_mixing_them(
    monkeypatch,
):
    monkeypatch.setattr(
        independent_solver, "_deterministic_subject_solution", lambda _: None
    )
    style = next(s for s in QUESTION_STYLES if s.id == "truth_table_completion")
    question = build_question(style, 1, 7, random.Random(5))
    part = question.parts[1]
    assert part.response_slots == ["A,B,C"]
    for value in ("0,1,1", "1,0,1", "A=0, B=1, C=1", "[1, 0, 1]"):
        assert reconcile_solution(
            solve(question, part, {"A,B,C": value}), part.marking.model_dump()
        ).passed
    for value in ("0,0,1", "1,1,1"):
        assert not reconcile_solution(
            solve(question, part, {"A,B,C": value}), part.marking.model_dump()
        ).passed


def test_full_truth_table_requires_every_input_combination():
    style = next(s for s in QUESTION_STYLES if s.id == "logic_truth_table")
    question = build_question(style, 1, 8, random.Random(7))
    part = question.parts[1]
    # Seed 7 chooses (A XOR B) AND C.
    answers = dict(
        zip(
            ["000", "001", "010", "011", "100", "101", "110", "111"],
            "00010100",
            strict=True,
        )
    )
    assert part.response_slots == list(answers)
    assert reconcile_solution(
        solve(question, part, answers), part.marking.model_dump()
    ).passed
    assert not reconcile_solution(
        solve(question, part, {**answers, "011": "0"}), part.marking.model_dump()
    ).passed


def test_assembly_trace_checks_every_register_series_and_stored_value():
    style = next(s for s in QUESTION_STYLES if s.id == "assembly_trace")
    question = build_question(style, 1, 11, random.Random(7))
    part = question.parts[0]
    answers = {
        "R0-initial-and-after-loops": "0,1,2,3,4",
        "R1-initial-and-after-loops": "13,6,3,1,0",
        "R2-initial-and-after-loops": "0,1,1,2,3",
        "R3-after-loops": "1,0,1,1",
        "memory-120": "3",
    }
    assert part.response_slots == list(answers)
    assert reconcile_solution(
        solve(question, part, answers), part.marking.model_dump()
    ).passed
    assert not reconcile_solution(
        solve(question, part, {**answers, "R3-after-loops": "0,0,1,1"}),
        part.marking.model_dump(),
    ).passed


def test_rle_encoding_checks_both_ordered_sequences_without_fixing_pair_notation():
    style = next(s for s in QUESTION_STYLES if s.id == "rle_compression")
    question = build_question(style, 1, style.totals[0], random.Random(7))
    part = question.parts[0]
    answers = {"run-lengths": "2,4,1,1,3,5", "pixel-values": "3,6,9,10,11,4"}
    assert part.response_slots == list(answers)
    for valid in (answers, {key: f"[{value}]" for key, value in answers.items()}):
        assert reconcile_solution(
            solve(question, part, valid), part.marking.model_dump()
        ).passed
    for wrong in (
        {**answers, "run-lengths": "2,4,1,1,4,4"},
        dict(zip(answers, reversed(list(answers.values())), strict=True)),
        {**answers, "pixel-values": "3,6,9,10,11,11"},
    ):
        assert not reconcile_solution(
            solve(question, part, wrong), part.marking.model_dump()
        ).passed
    with pytest.raises(ValueError, match="every slot"):
        solve(question, part, {"run-lengths": answers["run-lengths"]})


@pytest.mark.parametrize(
    "style_id,part_index,answers,wrong_sequence",
    [
        ("data_structures_graph", 1, {"route-in-order": "A,C,F", "edges": "2"}, "A,F"),
        ("functional_programming", 0, {"output-in-order": "16,36,25"}, "16,36"),
    ],
)
def test_solver_sequence_slots_do_not_disclose_computed_length(
    style_id, part_index, answers, wrong_sequence
):
    import json

    style = next(s for s in QUESTION_STYLES if s.id == style_id)
    question = build_question(style, 1, style.totals[0], random.Random(7))
    part = question.parts[part_index]
    prompts = []

    class Client:
        def generate_json(self, prompt):
            prompts.append(prompt)
            return complete_solver_response(
                {"steps": [], "answer": answers, "mark_points": answers}
            )

    solution = IndependentSolver(Client()).solve(_part_solver_item(question, part), [])
    payload = json.JSONDecoder().raw_decode(prompts[0].split("\n", 1)[1])[0]
    assert payload["item"]["response_slots"] == list(answers)
    assert "closed_answers" not in prompts[0]
    assert "route-3" not in prompts[0] and "output-3" not in prompts[0]
    assert reconcile_solution(solution, part.marking.model_dump()).passed
    sequence_slot = next(iter(answers))
    for value in (
        wrong_sequence,
        ",".join(reversed(answers[sequence_slot].split(","))),
        answers[sequence_slot] + ",0",
    ):
        assert not reconcile_solution(
            solve(question, part, {**answers, sequence_slot: value}),
            part.marking.model_dump(),
        ).passed
    assert reconcile_solution(
        solve(
            question, part, {**answers, sequence_slot: f"[{answers[sequence_slot]}]"}
        ),
        part.marking.model_dump(),
    ).passed


@pytest.mark.parametrize(
    "route",
    [
        "A,C,F",
        "A, C, F",
        "[A,C,F]",
        '["A", "C", "F"]',
        "A -> C -> F",
        "A → C → F",
        "A-C-F",
    ],
)
@pytest.mark.parametrize("same_marking_format", [False, True])
def test_graph_route_accepts_equivalent_ordered_vertex_notation(
    route, same_marking_format
):
    style = next(s for s in QUESTION_STYLES if s.id == "data_structures_graph")
    question = build_question(style, 1, style.totals[0], random.Random(7))
    part = question.parts[1]

    class Client:
        def generate_json(self, _prompt):
            return complete_solver_response(
                {
                    "answer": {"route-in-order": route, "edges": "2"},
                    "mark_points": {
                        "route-in-order": route if same_marking_format else "A,C,F",
                        "edges": "2",
                    },
                }
            )

    solution = IndependentSolver(Client()).solve(_part_solver_item(question, part), [])
    assert reconcile_solution(solution, part.marking.model_dump()).passed


@pytest.mark.parametrize(
    "route,edges",
    [
        ("A,F", "2"),
        ("A,C,F,E", "2"),
        ("F,C,A", "2"),
        ("A,F,C", "2"),
        ("A,B,F", "2"),
        ("A,B,E,F", "3"),
        ("a,c,f", "2"),
        ("A,CC,F", "2"),
        ("A,C,C,F", "2"),
        ("A,C,F", "3"),
        ("A,C,F", "-2"),
        ("A,C,F", "2.1"),
    ],
)
def test_graph_route_preserves_vertex_identity_order_and_edge_count(route, edges):
    style = next(s for s in QUESTION_STYLES if s.id == "data_structures_graph")
    question = build_question(style, 1, style.totals[0], random.Random(7))
    part = question.parts[1]
    solution = solve(question, part, {"route-in-order": route, "edges": edges})
    assert not reconcile_solution(solution, part.marking.model_dump()).passed


def test_graph_route_comparison_does_not_normalise_other_sequence_slots():
    style = next(s for s in QUESTION_STYLES if s.id == "functional_programming")
    question = build_question(style, 1, style.totals[0], random.Random(7))
    part = question.parts[0]
    solution = solve(question, part, {"output-in-order": "16-36-25"})
    assert not reconcile_solution(solution, part.marking.model_dump()).passed


@pytest.mark.parametrize(
    "route",
    [
        "A,,C,F",
        "A-->C->F",
        "[A,C,F",
        '[["A", "C", "F"]]',
        '["A", null, "F"]',
        "A,C,F or A,B,F",
        "A,C,F,",
        "[]",
    ],
)
def test_graph_route_rejects_malformed_or_ambiguous_notation(route):
    style = next(s for s in QUESTION_STYLES if s.id == "data_structures_graph")
    question = build_question(style, 1, style.totals[0], random.Random(7))
    with pytest.raises(ValueError, match="answer and mark_points contradict"):
        solve(question, question.parts[1], {"route-in-order": route, "edges": "2"})


@pytest.mark.parametrize(
    "marking",
    [
        {"route-in-order": "A -> B -> F", "edges": "2"},
        {"route-in-order": "A -> C -> F", "edges": "3"},
    ],
)
def test_graph_route_still_rejects_contradictory_solver_mark_points(marking):
    style = next(s for s in QUESTION_STYLES if s.id == "data_structures_graph")
    question = build_question(style, 1, style.totals[0], random.Random(7))

    class Client:
        def generate_json(self, _prompt):
            return complete_solver_response(
                {
                    "answer": {"route-in-order": "A,C,F", "edges": "2"},
                    "mark_points": marking,
                }
            )

    with pytest.raises(ValueError, match="answer and mark_points contradict"):
        IndependentSolver(Client()).solve(
            _part_solver_item(question, question.parts[1]), []
        )


@pytest.mark.parametrize("route,passed", [("A → C → F", True), ("A → B → F", False)])
def test_graph_route_alternatives_use_the_same_ordered_vertex_comparison(route, passed):
    style = next(s for s in QUESTION_STYLES if s.id == "data_structures_graph")
    question = build_question(style, 1, style.totals[0], random.Random(7))
    part = question.parts[1]
    solution = solve(question, part, {"route-in-order": "A,C,F", "edges": "2"})
    solution = solution.model_copy(
        update={
            "credit_policy_version": "legacy-unverified",
            "alternatives": [f"route-in-order: {route}"],
        }
    )
    assert reconcile_solution(solution, part.marking.model_dump()).passed is passed
