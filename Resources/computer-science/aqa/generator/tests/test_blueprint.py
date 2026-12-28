import json
import random
import re
import threading
from itertools import pairwise

import pytest
from cspapergen.generator import (
    PAPER2_QUESTION_PLAN,
    QUESTION_TOTALS,
    build_paper1_blueprint,
    build_paper2_blueprint,
    build_topic_question_bank,
)
from cspapergen.ollama_client import (
    _compact_editor_view,
    _merge_question,
    _prompt,
    _validate_ai_question,
    improve_questions_with_ollama,
    review_blueprint_difficulty,
)
from cspapergen.question_bank import QUESTION_STYLES, STYLE_IDS, build_question
from cspapergen.syllabus import load_syllabus

from Backend.Core.assessment_checkpoints import (
    AssessmentCheckpointStore,
    identity_for_blueprint,
)
from Backend.Core.assessment_package import whole_paper_review_items
from Backend.Core.computer_science_authoring import authoring_route
from Backend.Core.independent_solver import IndependentSolver
from Backend.Core.paper_review_contract import BoundedStagedReview
from Backend.Core.subjects.computer_science import truth_table
from Backend.Core.subjects.sql_contracts import SQLSelectIntent
from tests.generator_fixtures import (
    DifficultyRequest,
    OfflineClient,
    SavedDifficulty,
    json_object,
    match_required,
)


def test_blueprint_is_deterministic_for_seed():
    syllabus = load_syllabus()

    first = build_paper2_blueprint(syllabus, seed=123)
    second = build_paper2_blueprint(syllabus, seed=123)

    assert first.model_dump() == second.model_dump()


def test_functional_bank_derives_partial_application_and_checks_credit():
    from cspapergen.ollama_client import (
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    paper = build_topic_question_bank(load_syllabus(), topic_id="4.12", seed=26094612)
    question = paper.questions[3]
    part = question.parts[2]
    assert [p.reference_source_dependency for p in question.parts] == [
        "task-context",
        "task-context",
        "self-contained",
        "task-context",
    ]
    assert part.reference_task_contract is not None
    assert part.reference_task_contract.source_dependency == "self-contained"
    projection = _part_solver_projection(question, part)
    assert question.stimulus is not None
    assert projection.item["stimulus"] == question.stimulus.model_dump(mode="json")

    class NoModel:
        def generate_json(self, _prompt):
            pytest.fail("the addition and argument binding can be checked in code")

    solution, *_ = _solve_and_reconcile_part(NoModel(), part, projection)
    assert solution.verified_scope == "aqa-functional-partial-application-v1"
    assert solution.mark_points == part.marking.points
    assert "returns the number 10" in solution.answer

    changed = part.model_copy(deep=True)
    changed.marking.points[1] = "add 7 3 supplies both arguments and returns 11."
    with pytest.raises(
        ValueError, match="credit disagrees with the printed function calls"
    ):
        _solve_and_reconcile_part(
            NoModel(), changed, _part_solver_projection(question, changed)
        )


def test_functional_bank_workload_uses_the_printed_trace():
    from cspapergen.ollama_client import (
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    from Backend.Core.computer_science_authoring import aqa_cs_difficulty_candidate
    from Backend.Core.model_review import _verified_source_workload

    paper = build_topic_question_bank(load_syllabus(), topic_id="4.12", seed=26094612)
    question, part = paper.questions[0], paper.questions[0].parts[0]
    candidate = aqa_cs_difficulty_candidate(
        question.model_dump(mode="json"), part.model_dump(mode="json")
    )
    workload = _verified_source_workload(candidate)
    solution, *_ = _solve_and_reconcile_part(
        OfflineClient(), part, _part_solver_projection(question, part)
    )
    assert workload is not None
    assert workload.operation == "trace"
    assert workload.marks == len(solution.answer_slots) == 4
    assert workload.steps == solution.steps


@pytest.mark.parametrize("seed", [26094612, 26100312])
def test_functional_bank_derives_all_part_workloads(seed):
    from cspapergen.ollama_client import (
        _part_demand_item,
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    from Backend.Core.computer_science_authoring import aqa_cs_difficulty_candidate
    from Backend.Core.model_review import _verified_source_workload
    from Backend.Core.reference_demand import build_item_demand_target, profile_for

    paper = build_topic_question_bank(load_syllabus(), topic_id="4.12", seed=seed)
    profile = profile_for("aqa/computer-science", "bank-4.12")
    for question in paper.questions:
        for part in question.parts:
            solution, *_ = _solve_and_reconcile_part(
                OfflineClient(), part, _part_solver_projection(question, part)
            )
            target = build_item_demand_target(
                _part_demand_item(question, part), profile
            )
            candidate = aqa_cs_difficulty_candidate(
                question.model_dump(mode="json"), part.model_dump(mode="json")
            )
            workload = _verified_source_workload(candidate)
            assert workload is not None
            assert workload.steps == solution.steps
            assert workload.band == target.demand_band
            assert (
                target.minimum_reasoning_steps
                <= len(workload.steps)
                <= target.maximum_reasoning_steps
            )


def test_paper1_algorithms_preserve_self_contained_parts_and_solve_without_a_model():
    from cspapergen.ollama_client import (
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    paper, _ = build_paper1_blueprint(load_syllabus(), seed=2)
    question = paper.questions[0]
    assert question.stimulus is None
    assert authoring_route(question.model_dump(mode="json")) == "reviewed-fixed"

    class NoModel:
        def generate_json(self, _prompt):
            pytest.fail(
                "the printed algorithm task can be solved independently in code"
            )

    solutions = [
        _solve_and_reconcile_part(
            NoModel(), part, _part_solver_projection(question, part)
        )[0]
        for part in question.parts
    ]
    assert len(solutions) == 8
    assert "expected" in solutions[0].answer
    assert "binary search" in solutions[0].answer
    assert "first empty slot" in solutions[1].answer
    bubble = question.parts[-1]
    assert bubble.reference_source_dependency == "task-context"
    size, smaller = map(int, re.findall(r"\d+", bubble.prompt))
    keys = [key for key in range(size) if key != smaller] + [smaller]
    passes = 0
    while keys != sorted(keys):
        for i in range(1, size):
            if keys[i - 1] > keys[i]:
                keys[i - 1], keys[i] = keys[i], keys[i - 1]
        passes += 1
    assert 0 < passes < size - 1
    assert solutions[-1].answer_slots == {"passes": str(passes)}
    changed_order = question.model_copy(
        update={"stem": question.stem.replace("ascending", "descending")}
    )
    projection = _part_solver_projection(changed_order, bubble)
    assert (
        IndependentSolver().solve_if_deterministic(projection.item, projection.evidence)
        is None
    )
    changed = question.parts[0].model_copy(
        update={
            "marking": question.parts[0].marking.model_copy(
                update={
                    "points": ["Hash tables always find the key on the first probe."]
                }
            )
        }
    )
    with pytest.raises(ValueError, match="verified marking criteria disagree"):
        _solve_and_reconcile_part(
            NoModel(), changed, _part_solver_projection(question, changed)
        )


def test_paper1_binary_search_requires_order_in_the_separate_index():
    from cspapergen.ollama_client import _part_solver_projection

    paper, _ = build_paper1_blueprint(load_syllabus(), seed=26094608)
    question = paper.questions[7]
    assert authoring_route(question.model_dump(mode="json")) == "reviewed-fixed"
    projection = _part_solver_projection(question, question.parts[0])
    solution = IndependentSolver().solve_if_deterministic(
        projection.item, projection.evidence
    )
    assert solution is not None
    assert "ordered by identifier" in solution.answer
    assert "adjusted value" in solution.answer


@pytest.mark.parametrize("seed", [26094608, 26095908])
def test_paper1_boundary_testing_uses_the_printed_categories_and_bounds(seed):
    from cspapergen.ollama_client import (
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    paper, context = build_paper1_blueprint(load_syllabus(), seed=seed)
    question = paper.questions[8]
    assert authoring_route(question.model_dump(mode="json")) == "reviewed-fixed"
    code, boundary = question.parts
    assert "identifier has already been validated" in code.prompt
    _, _ = _solve_and_reconcile_part(
        OfflineClient(), code, _part_solver_projection(question, code)
    )
    solution, _ = _solve_and_reconcile_part(
        OfflineClient(), boundary, _part_solver_projection(question, boundary)
    )
    assert context.category_names[0] in solution.answer
    assert '"0"' in solution.answer and "True" in solution.answer


def test_paper1_decomposition_rejects_a_stem_that_gives_away_the_answer():
    paper, _ = build_paper1_blueprint(load_syllabus(), seed=270248)
    question = paper.questions[1]
    leaked = question.model_copy(
        update={
            "stem": "A student breaks a task into smaller, more specific steps. "
            + question.parts[0].prompt
        }
    )
    assert not question.stem
    with pytest.raises(ValueError, match="immutable source-coupled question"):
        _validate_ai_question(question, leaked)
    _validate_ai_question(question, question)
    assert authoring_route(question.model_dump(mode="json")) == "reviewed-fixed"
    assert question.total_marks == 2


def test_paper1_decomposition_binds_two_recall_points_to_the_printed_task():
    from cspapergen.ollama_client import _difficulty_candidate, _part_solver_projection

    from Backend.Core.model_review import _verified_source_workload

    paper, _ = build_paper1_blueprint(load_syllabus(), seed=26094608)
    question = paper.questions[1]
    part = question.parts[0]
    projection = _part_solver_projection(question, part)
    solution = IndependentSolver().solve_if_deterministic(
        projection.item, projection.evidence
    )
    workload = _verified_source_workload(_difficulty_candidate(question, part))
    assert solution is not None and workload is not None
    assert (workload.operation, workload.marks, workload.minutes) == (
        "retrieve",
        2,
        3.0,
    )
    assert workload.steps == solution.steps


def test_paper1_recursion_derives_cycle_and_base_case_from_the_printed_graph():
    from cspapergen.ollama_client import (
        _difficulty_candidate,
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    from Backend.Core.model_review import _verified_source_workload

    paper, _ = build_paper1_blueprint(load_syllabus(), seed=26094608)
    graph = paper.questions[2]
    cycle = graph.parts[1]
    for part in graph.parts:
        solved, _ = _solve_and_reconcile_part(
            OfflineClient(), part, _part_solver_projection(graph, part)
        )
        assert solved.solution_source == "deterministic-candidate-inputs"
        workload = _verified_source_workload(_difficulty_candidate(graph, part))
        assert workload is not None
        assert workload.steps == solved.steps
    bad = cycle.model_copy(deep=True)
    bad.marking.points[0] = "One valid simple cycle, for example 1–2–6–1;"
    with pytest.raises(ValueError, match="printed cycle"):
        _solve_and_reconcile_part(
            OfflineClient(), bad, _part_solver_projection(graph, bad)
        )


def test_paper1_timing_workload_requires_a_program_and_an_integrated_comparison():
    from cspapergen.ollama_client import _difficulty_candidate, _part_solver_projection

    from Backend.Core.model_review import _verified_source_workload

    paper, _ = build_paper1_blueprint(load_syllabus(), seed=26094608)
    question = paper.questions[3]
    part = question.parts[0]
    projection = _part_solver_projection(question, part)
    solution = IndependentSolver().solve_if_deterministic(
        projection.item, projection.evidence
    )
    workload = _verified_source_workload(_difficulty_candidate(question, part))
    assert solution is not None and workload is not None
    assert (workload.operation, workload.marks, workload.minutes) == ("program", 12, 18)
    assert workload.steps == solution.steps
    assert "five" in solution.answer and "tie" in solution.answer


def test_paper1_recursion_checks_the_base_case_in_the_printed_function():
    from cspapergen.ollama_client import _difficulty_candidate, _part_solver_projection

    from Backend.Core.model_review import _verified_source_workload

    paper, _ = build_paper1_blueprint(load_syllabus(), seed=26094608)
    question = paper.questions[4]
    for part in question.parts[1:]:
        projection = _part_solver_projection(question, part)
        solved = IndependentSolver().solve_if_deterministic(
            projection.item, projection.evidence
        )
        workload = _verified_source_workload(_difficulty_candidate(question, part))
        assert solved is not None and workload is not None
        assert workload.steps == solved.steps


def test_paper1_fsm_reads_the_printed_diagram_and_consumes_the_entire_input():
    from cspapergen.ollama_client import (
        _difficulty_candidate,
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    from Backend.Core.model_review import _verified_source_workload

    paper, _ = build_paper1_blueprint(load_syllabus(), seed=26094608)
    question = paper.questions[5]
    for part in question.parts:
        solution, _ = _solve_and_reconcile_part(
            OfflineClient(), part, _part_solver_projection(question, part)
        )
        workload = _verified_source_workload(_difficulty_candidate(question, part))
        assert workload is not None and workload.steps == solution.steps
    assert "cannot consume" in solution.answer


def test_paper1_object_oriented_question_keeps_the_named_skeleton_class():
    from cspapergen.ollama_client import (
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    paper, context = build_paper1_blueprint(load_syllabus(), seed=26094608)
    question = paper.questions[6]
    assert authoring_route(question.model_dump(mode="json")) == "reviewed-fixed"
    assert context.record_name in question.stem
    assert "category outside the permitted list" in question.parts[1].prompt
    assert len(question.parts[1].marking.points) == question.parts[1].marks == 2
    leaked = question.model_copy(update={"stem": "new scenario"})
    with pytest.raises(ValueError, match="immutable source-coupled"):
        _validate_ai_question(question, leaked)
    for part in question.parts:
        solution, _ = _solve_and_reconcile_part(
            OfflineClient(), part, _part_solver_projection(question, part)
        )
        assert context.record_name in solution.answer


def test_paper1_standalone_conversion_checks_failed_inputs_and_exact_threshold():
    from cspapergen.ollama_client import (
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    paper, _ = build_paper1_blueprint(load_syllabus(), seed=26094608)
    question = paper.questions[9]
    conversion, boundary = [
        _solve_and_reconcile_part(
            OfflineClient(), part, _part_solver_projection(question, part)
        )[0]
        for part in question.parts
    ]
    assert "None" in conversion.answer
    assert "at or above" in conversion.answer.casefold()
    assert "THRESHOLD * MULTIPLIER" in boundary.answer


def test_paper1_add_and_report_use_the_same_skeleton_as_the_supporting_export(tmp_path):
    from cspapergen.ollama_client import (
        _part_solver_projection,
        _solve_and_reconcile_part,
    )
    from cspapergen.paper1_assets import write_paper1_supporting_files

    paper, context = build_paper1_blueprint(load_syllabus(), seed=26094608)
    assert "def add_record(records):\n    # Question 11:" in context.skeleton_program
    assert "def print_report(records):\n    # Question 12:" in context.skeleton_program
    for question in paper.questions[10:]:
        assert question.stimulus is not None
        assert question.stimulus.code == context.skeleton_program
        assert "cs-paper-1-practice-data.txt" in question.stimulus.lines[1]
        assert question.stimulus.lines[2:] == context.data_file.splitlines()
        assert (
            _compact_editor_view(question)["stimulus"]["lines"]
            == question.stimulus.lines
        )
        for part in question.parts:
            solution, _ = _solve_and_reconcile_part(
                OfflineClient(), part, _part_solver_projection(question, part)
            )
            assert solution.solution_source == "deterministic-candidate-inputs"
    changed = context.model_copy(
        update={
            "skeleton_program": context.skeleton_program + "\n# A different version.\n"
        }
    )
    with pytest.raises(ValueError, match="reviewed Skeleton Program source differs"):
        write_paper1_supporting_files(paper, changed, tmp_path)
    altered_data = context.model_copy(
        update={"data_file": context.data_file + "101,X,50\n"}
    )
    with pytest.raises(ValueError, match="reviewed Skeleton Program source differs"):
        write_paper1_supporting_files(paper, altered_data, tmp_path)


def test_external_skeleton_rejects_missing_and_duplicate_rows():
    from Backend.Core.subjects.aqa_paper_one_skeleton import read_paper_one_skeleton

    paper, _ = build_paper1_blueprint(load_syllabus(), seed=26080108)
    source = _compact_editor_view(paper.questions[11])["stimulus"]
    rows = source["lines"]
    for changed in (rows[:-1], [*rows[:-1], rows[2]], [*rows[:-1], "not a record"]):
        with pytest.raises(ValueError, match="practice"):
            read_paper_one_skeleton({**source, "lines": changed})


def test_paper1_timing_locks_runner_names_and_aligns_equal_means():
    paper, _ = build_paper1_blueprint(load_syllabus(), seed=270248)
    question = paper.questions[3]
    renamed = question.model_copy(
        update={
            "stem": "SortA and SortB sort the same input. SortA is O(n log n) "
            "and SortB is O(n²)."
        }
    )
    with pytest.raises(ValueError, match="immutable source-coupled question"):
        _validate_ai_question(question, renamed)
    _validate_ai_question(question, question)
    task = question.parts[0]
    assert "run_X(data) runs algorithm X" in task.prompt
    assert "run_Y(data) runs algorithm Y" in task.prompt
    assert "report a tie if the means are equal" in task.prompt
    assert any(
        "report a tie if the means are equal" in point for point in task.marking.points
    )
    assert "high-resolution" not in " ".join(task.marking.points)
    assert question.total_marks == 13 and paper.total_marks == 100


@pytest.mark.parametrize("seed", [123, 26080116, 270248])
def test_paper1_timing_claim_credits_either_measurement_or_asymptotic_limits(seed):
    paper, _ = build_paper1_blueprint(load_syllabus(), seed=seed)
    question = paper.questions[3]
    part = question.parts[1]
    review = next(
        entry
        for entry in whole_paper_review_items(
            paper, subject="computer_science", paper_number="1"
        )
        if entry.id.endswith("@questions.3.parts.1")
    )
    marking = review.mark_scheme.casefold()

    assert "one limitation" in review.prompt
    assert any("O(n log n)" in context for context in review.context)
    assert "constant factors" in marking and "lower-order terms" in marking
    assert "caching" in marking and "repeated comparable trials" in marking
    assert "one mark for either" in marking
    assert "only one input" in marking and "concise statement" in marking
    assert review.marks == 1 and part.assessment_objectives == {"AO3": 1}


def test_four_mark_boolean_tasks_have_equivalent_explicit_working():
    style = next(
        style for style in QUESTION_STYLES if style.id == "boolean_simplification"
    )
    expressions = set()
    answers = set()
    for seed in range(30):
        question = build_question(style, number=13, total=4, rng=random.Random(seed))
        assert question.stimulus is not None
        expression = question.stimulus.code
        expressions.add(expression)
        assert set(re.findall(r"[A-Z]", expression)) == {"A", "B", "C"}
        points = question.parts[0].marking.points
        assert len(points) == 4
        steps = [point.split(" gives ", 1)[1].rstrip(";") for point in points[:3]]
        answer = points[3].removeprefix("Final answer is ").rstrip(";")
        answers.add(answer)
        assert len(set([expression, *steps, answer])) == 5
        expected = truth_table(expression, variables=("A", "B", "C"))
        for step in [*steps, answer]:
            assert truth_table(step, variables=("A", "B", "C")) == expected
    assert len(expressions) >= 5
    assert len(answers) >= 5
    assert any("A̅" in expression for expression in expressions)
    assert any("B̅" in expression or "B·C" in expression for expression in expressions)


def test_data_structure_templates_vary_tasks_and_keep_source_derived_keys() -> None:
    styles = {style.id: style for style in QUESTION_STYLES}
    hash_patterns: set[tuple[int, ...]] = set()
    hash_wraps = False
    tree_shapes: set[tuple[tuple[int, int | None, str], ...]] = set()
    tree_traversals: set[str] = set()
    graph_sources: set[str] = set()
    graph_start_targets: set[tuple[str, str]] = set()

    for seed in range(80):
        rng = random.Random(seed)
        hash_question = build_question(styles["data_structures_hash"], 1, 6, rng)
        assert hash_question.stimulus is not None
        hash_source = hash_question.stimulus.code
        size = int(match_required(r"key MOD (\d+)", hash_source).group(1))
        keys = [
            int(value)
            for value in match_required(r"Keys inserted: ([\d, ]+)", hash_source)
            .group(1)
            .split(", ")
        ]
        occupied: set[int] = set()
        expected_slots = {}
        for key in keys:
            slot = key % size
            while slot in occupied:
                slot = (slot + 1) % size
            occupied.add(slot)
            expected_slots[f"key-{key}"] = [str(slot)]
        assert hash_question.parts[0].marking.closed_answers == expected_slots
        hash_patterns.add(tuple(key % size for key in keys))
        hash_wraps |= any(
            slot == "0" for values in expected_slots.values() for slot in values
        )

        tree_question = build_question(styles["data_structures_tree"], 1, 6, rng)
        assert tree_question.stimulus is not None
        values = [int(value) for value in tree_question.stimulus.code.split(", ")]
        links: dict[int, tuple[int | None, str]] = {values[0]: (None, "root")}
        for value in values[1:]:
            cursor = values[0]
            while True:
                side = "left" if value < cursor else "right"
                child = next(
                    (
                        node
                        for node, (parent, branch) in links.items()
                        if parent == cursor and branch == side
                    ),
                    None,
                )
                if child is None:
                    links[value] = (cursor, side)
                    break
                cursor = child
        expected_tree = {}
        for value, (parent, side) in links.items():
            expected_tree[f"node-{value}-parent"] = (
                [str(parent)] if parent is not None else ["none", "no parent"]
            )
            expected_tree[f"node-{value}-side"] = [side]
        assert tree_question.parts[0].marking.closed_answers == expected_tree
        tree_shapes.add(
            tuple(
                (
                    values.index(value),
                    values.index(parent) if parent is not None else None,
                    side,
                )
                for value, (parent, side) in links.items()
            )
        )
        traversal = next(
            name
            for name in ("in-order", "pre-order", "post-order")
            if name in tree_question.parts[1].prompt
        )
        tree_traversals.add(traversal)

        graph_question = build_question(styles["data_structures_graph"], 1, 6, rng)
        assert graph_question.stimulus is not None
        graph_sources.add(graph_question.stimulus.code)
        adjacency = {}
        for line in graph_question.stimulus.code.splitlines():
            vertex, neighbours = line.split(": ")
            adjacency[vertex] = neighbours.split(", ")
        start = match_required(
            r"Starting at ([A-F])", graph_question.parts[0].prompt
        ).group(1)
        target = match_required(
            r"from ([A-F]) to ([A-F])", graph_question.parts[1].prompt
        ).group(2)
        graph_start_targets.add((start, target))
        paths = [[start]]
        seen = {start}
        traversal_order = []
        for path in paths:
            vertex = path[-1]
            traversal_order.append(vertex)
            for neighbour in sorted(adjacency[vertex]):
                if neighbour not in seen:
                    seen.add(neighbour)
                    paths.append([*path, neighbour])
        assert graph_question.parts[0].marking.closed_answers == {
            f"visit-{index}": [vertex]
            for index, vertex in enumerate(traversal_order, 1)
        }
        route = next(path for path in paths if path[-1] == target)
        assert graph_question.parts[1].marking.closed_answers == {
            "route-in-order": [",".join(route), f"[{','.join(route)}]"],
            "edges": [str(len(route) - 1), f"{len(route) - 1} edges"],
        }

    assert len(hash_patterns) >= 2
    assert hash_wraps
    assert len(tree_shapes) >= 3
    assert len(tree_traversals) >= 2
    assert len(graph_sources) >= 3
    assert len(graph_start_targets) >= 2


def test_all_supported_assessments_keep_code_inside_the_renderable_width() -> None:
    syllabus = load_syllabus()
    paper_one, _ = build_paper1_blueprint(syllabus, seed=26080116)
    assessments = [
        paper_one,
        build_paper2_blueprint(syllabus, seed=26080116),
        *(
            build_topic_question_bank(syllabus, topic_id=topic, seed=26080116)
            for topic in ("4.2", "4.10", "4.12")
        ),
    ]

    assert all(
        len(line) <= 58
        for assessment in assessments
        for question in assessment.questions
        if question.stimulus and question.stimulus.kind != "external-skeleton"
        for line in question.stimulus.code.splitlines()
    )


def test_blueprint_totals_100_marks_and_uses_paper2_topics_only():
    syllabus = load_syllabus()
    blueprint = build_paper2_blueprint(syllabus, seed=7)

    assert blueprint.total_marks == 100
    assert (
        sum(part.marks for question in blueprint.questions for part in question.parts)
        == 100
    )
    assert [question.total_marks for question in blueprint.questions] == QUESTION_TOTALS
    assert len(blueprint.questions) == 14
    assert {question.topic_id for question in blueprint.questions} <= syllabus.topic_ids
    assert all(
        question.topic_id.startswith(
            ("4.5", "4.6", "4.7", "4.8", "4.9", "4.10", "4.11", "4.12")
        )
        for question in blueprint.questions
    )


def test_paper_one_binary_search_uses_a_separate_identifier_index() -> None:
    blueprint, _ = build_paper1_blueprint(load_syllabus(), seed=26080115)
    question = blueprint.questions[7]

    assert "separate identifier index" in question.stem
    assert "identifier index" in question.parts[0].prompt
    assert question.parts[0].answer_lines == 1
    assert question.parts[0].marking.points == [
        "The index must be ordered by identifier;"
    ]


def test_paper_two_uses_specification_aligned_bitmap_storage() -> None:
    blueprint = build_paper2_blueprint(load_syllabus(), seed=26080116)
    question = blueprint.questions[2]

    assert question.style_id == "bitmap_storage"
    assert question.title == "Bitmap storage"
    assert question.stimulus is not None
    assert question.stimulus.kind == "table"
    assert "uncompressed file size" in question.parts[0].prompt
    assert any("MiB" in point for point in question.parts[0].marking.points)
    assert any(
        "combined expression" in note for note in question.parts[0].marking.accept
    )


@pytest.mark.parametrize("seed", [123, 26080116, 270248])
def test_paper2_bitmap_explanation_requests_both_independently_credited_effects(seed):
    paper = build_paper2_blueprint(load_syllabus(), seed=seed)
    part = paper.questions[2].parts[1]
    review = next(
        entry
        for entry in whole_paper_review_items(
            paper, subject="computer_science", paper_number="2"
        )
        if entry.id.endswith("@questions.2.parts.1")
    )
    marking = review.mark_scheme.casefold()

    assert "explain two effects" in review.prompt.casefold()
    assert "dimensions unchanged" in review.prompt
    assert "one mark for each explained effect" in marking
    assert "more distinct colour" in marking and "file size increases" in marking
    assert review.marks == 2 and part.assessment_objectives == {"AO1": 2}
    assert paper.questions[2].total_marks == 8 and paper.total_marks == 100


def test_blueprint_varies_between_unseeded_runs():
    syllabus = load_syllabus()

    first = build_paper2_blueprint(syllabus)
    second = build_paper2_blueprint(syllabus)

    assert first.model_dump() != second.model_dump()


def test_seeded_runs_keep_reference_question_styles_and_vary_content():
    syllabus = load_syllabus()

    blueprints = [build_paper2_blueprint(syllabus, seed=seed) for seed in range(40)]

    expected_styles = [style_id for style_id, _marks in PAPER2_QUESTION_PLAN]
    assert all(
        [question.style_id for question in paper.questions] == expected_styles
        for paper in blueprints
    )
    assert len({paper.model_dump_json() for paper in blueprints}) > 1


def test_paper_2_uses_reference_part_mark_pattern():
    blueprint = build_paper2_blueprint(load_syllabus(), seed=7)

    assert [
        tuple(part.marks for part in question.parts) for question in blueprint.questions
    ] == [marks for _style_id, marks in PAPER2_QUESTION_PLAN]


def test_all_question_styles_are_specific_to_the_aqa_specification():
    syllabus = load_syllabus()

    assert {style.topic_id for style in QUESTION_STYLES} <= syllabus.topic_ids
    styles = {style.id: style for style in QUESTION_STYLES}
    assert all(
        styles[style_id].topic_id.startswith(
            ("4.5", "4.6", "4.7", "4.8", "4.9", "4.10", "4.11", "4.12")
        )
        for style_id, _marks in PAPER2_QUESTION_PLAN
    )


def test_question_bank_covers_expected_aqa_paper2_styles():
    expected = {
        "bitmap_size",
        "sound_sampling",
        "rle_compression",
        "floating_point",
        "logic_truth_table",
        "truth_table_completion",
        "boolean_algebra",
        "processor_buses",
        "packet_switching",
        "network_topology",
        "sql_normalisation",
        "big_data",
        "functional_programming",
        "ethics_extended",
    }

    assert expected <= STYLE_IDS


@pytest.mark.parametrize(
    ("topic_id", "expected_styles"),
    [
        (
            "4.2",
            {
                "data_structures_stack_queue",
                "data_structures_hash",
                "data_structures_tree",
                "data_structures_graph",
                "data_structures_choice",
            },
        ),
        ("4.10", {"sql_normalisation", "erd_keys", "database_extended"}),
        (
            "4.12",
            {
                "functional_programming",
                "functional_recursion",
                "functional_type_short",
                "functional_extended",
            },
        ),
    ],
)
def test_topic_question_banks_are_focused_and_mark_complete(
    topic_id: str,
    expected_styles: set[str],
) -> None:
    bank = build_topic_question_bank(load_syllabus(), topic_id=topic_id, seed=42)

    assert bank.assessment_kind == "question-bank"
    assert bank.focus_topic_id == topic_id
    assert bank.paper_code == "7517/QB"
    assert bank.paper_number == "QB"
    assert bank.total_marks == 30
    assert sum(question.total_marks for question in bank.questions) == 30
    assert {question.topic_id for question in bank.questions} == {topic_id}
    assert {question.style_id for question in bank.questions} == expected_styles


def test_queue_reversal_keeps_the_printed_in_place_operation() -> None:
    from Backend.Core.computer_science_authoring import authoring_route

    bank = build_topic_question_bank(load_syllabus(), topic_id="4.2", seed=270208)
    question = bank.questions[4]
    assert bank.total_marks == 30
    assert question.stimulus is not None
    assert question.stimulus.lines == ["The same queue may be emptied and refilled."]
    assert "same queue" in question.parts[0].prompt
    assert "same queue" in question.parts[0].marking.points[1]
    assert authoring_route(question.model_dump(mode="json")) == "reviewed-fixed"
    contradictory = question.model_copy(
        update={"stem": "The result must not change the original queue."}
    )
    with pytest.raises(ValueError, match="immutable source-coupled"):
        _validate_ai_question(question, contradictory)


@pytest.mark.parametrize("seed", [42, 123, 270208])
def test_tree_traversal_credit_requires_reading_the_printed_links(seed: int) -> None:
    bank = build_topic_question_bank(load_syllabus(), topic_id="4.2", seed=seed)
    question = next(q for q in bank.questions if q.style_id == "data_structures_tree")
    assert question.stimulus is not None
    code = question.stimulus.code
    root = int(match_required(r"Root: (\d+)", code).group(1))
    children = {
        int(parent): (int(left), int(right))
        for parent, left, right in re.findall(
            r"Node (\d+): left=(\d+), right=(\d+)", code
        )
    }

    def visit(node):
        if node not in children:
            return [node]
        left, right = children[node]
        return [*visit(left), node, *visit(right)]

    order = visit(root)
    assert order != sorted(order)
    part = question.parts[1]
    assert part.assessment_objectives == {"AO2": 2}
    assert part.marking.closed_answers == {
        f"visit-{index}": [str(node)] for index, node in enumerate(order, 1)
    }
    assert part.marking.points == [
        f"One mark for positions 1 to 4 in order: {', '.join(map(str, order[:4]))}.",
        f"One mark for positions 5 to 7 in order: {', '.join(map(str, order[4:]))}.",
    ]


def test_aqa_paper_one_enables_bounded_staged_evidence() -> None:
    from cspapergen.cli import ADAPTER

    mode = ADAPTER.staged_paper_review
    assert mode is not None

    def staged(paper: str) -> BoundedStagedReview:
        assert mode is not None
        result = mode(paper)
        assert isinstance(result, BoundedStagedReview)
        return result

    assert all(
        staged(paper).verify_same_item_findings
        and staged(paper).verify_cross_item_findings
        for paper in ("bank-4.2", "bank-4.10", "bank-4.12")
    )
    assert staged("1").payload_bytes == 8_000
    assert staged("1").compact_owner_ids
    assert staged("1").verify_same_item_findings
    assert staged("1").verify_cross_item_findings
    assert not staged("1").numbered_references
    assert staged("2").verify_same_item_findings
    assert staged("2").compact_owner_ids


def test_topic_question_bank_rejects_an_unsupported_topic() -> None:
    with pytest.raises(ValueError, match="No question bank is available"):
        build_topic_question_bank(load_syllabus(), topic_id="4.99", seed=42)


def test_data_structures_bank_includes_sustained_comparison_demand() -> None:
    bank = build_topic_question_bank(load_syllabus(), topic_id="4.2", seed=42)
    choice = next(q for q in bank.questions if q.style_id == "data_structures_choice")

    assert [part.marks for part in choice.parts] == [2, 4]
    assert choice.parts[1].task_operation == "judge"
    assert choice.parts[1].assessment_objectives == {"AO1": 3, "AO3": 1}
    assert "advantages and disadvantages" in choice.parts[1].prompt
    assert len(choice.parts[1].marking.points) == 4
    assert "references" in choice.stem
    assert bank.total_marks == 30


@pytest.mark.parametrize("paper_id", ["1", "2", "bank-4.2", "bank-4.10", "bank-4.12"])
def test_generation_and_package_use_identical_demand_targets(paper_id) -> None:
    from cspapergen.ollama_client import _part_demand_item

    from Backend.Core.assessment_package import _extract_items
    from Backend.Core.reference_demand import build_item_demand_target, profile_for

    syllabus = load_syllabus()
    if paper_id == "1":
        blueprint, _ = build_paper1_blueprint(syllabus, seed=7)
    elif paper_id == "2":
        blueprint = build_paper2_blueprint(syllabus, seed=7)
    else:
        blueprint = build_topic_question_bank(
            syllabus, topic_id=paper_id.removeprefix("bank-"), seed=7
        )
    profile = profile_for("aqa/computer-science", paper_id)
    original = [_part_demand_item(q, p) for q in blueprint.questions for p in q.parts]
    exported = _extract_items(
        blueprint.model_dump(mode="json"),
        subject="computer_science",
        paper_number=paper_id,
    )
    assert len(original) == len(exported)
    for before, after in zip(original, exported, strict=True):
        assert build_item_demand_target(before, profile) == build_item_demand_target(
            after, profile
        ), after["id"]


def test_solver_view_includes_candidate_visible_stimulus_and_hides_answers() -> None:
    from cspapergen.ollama_client import _part_solver_item

    from Backend.Core.independent_solver import _without_answer_key

    blueprint = build_paper2_blueprint(load_syllabus(), seed=7)
    question = next(
        q for q in blueprint.questions if q.style_id == "software_classification"
    )
    part = question.parts[0]
    item = _part_solver_item(question, part)
    captured = json.dumps(_without_answer_key(item))
    assert (
        "Spreadsheet" in captured
        or "Word processor" in captured
        or "Presentation software" in captured
    )
    assert "System software" in captured
    assert "Application software" not in captured
    assert "Utility software" not in captured
    assert "correct_option" not in captured
    assert "marking" not in captured


def test_packet_stimulus_is_introduced_as_figure_context():
    style = next(style for style in QUESTION_STYLES if style.id == "packet_switching")

    question = build_question(style, number=6, total=10, rng=random.Random(1))

    assert "Figure 1" in question.stem
    assert "packet" in question.stem.lower()


def test_software_classification_stimulus_contains_only_consistent_categories() -> None:
    style = next(
        style for style in QUESTION_STYLES if style.id == "software_classification"
    )
    question = build_question(style, number=1, total=8, rng=random.Random(1))

    assert question.stimulus is not None
    assert question.stimulus.diagram.endswith("Utility software|Translators")
    comparison = question.parts[2]
    assert all("1 mark" in point for point in comparison.marking.points)


def test_software_purpose_comparison_uses_the_figure_without_naming_the_answers():
    from cspapergen.ollama_client import _part_demand_item, _part_solver_item

    from Backend.Core.reference_demand import build_item_demand_target, profile_for
    from Backend.Core.subjects.computer_science_contracts import (
        AQA_SOFTWARE_PURPOSE_SCOPE,
        solve_computer_science_contract,
    )

    paper = build_paper2_blueprint(load_syllabus(), seed=7)
    question = next(
        q for q in paper.questions if q.style_id == "software_classification"
    )
    classification, comparison, _ = question.parts
    prompts = " ".join(part.prompt for part in question.parts).casefold()
    for answers in classification.marking.closed_answers.values():
        assert all(answer.casefold() not in prompts for answer in answers)
    assert "Figure 1" in comparison.prompt
    target = build_item_demand_target(
        _part_demand_item(question, comparison),
        profile_for("aqa/computer-science", "2"),
    )
    assert target.requires_context
    item = _part_solver_item(question, comparison)
    solution = solve_computer_science_contract(item)
    assert solution is not None
    assert solution["verified_scope"] == AQA_SOFTWARE_PURPOSE_SCOPE
    assert len(solution["mark_points"]) == comparison.marks == 2
    with pytest.raises(ValueError, match="unsupported software classification source"):
        solve_computer_science_contract({**item, "stimulus": {}})

    old_prompt = (
        "Explain one difference in purpose between utility software and application software. "
        "You do not need to name specific software products."
    )
    old_item = {**item, "prompt": old_prompt, "stimulus": {}}
    assert solve_computer_science_contract(old_item) == solution


def test_functional_type_stimulus_uses_renderable_exam_notation():
    style = next(
        style for style in QUESTION_STYLES if style.id == "functional_type_short"
    )

    question = build_question(style, number=1, total=4, rng=random.Random(1))

    assert question.stimulus is not None
    assert question.stimulus.code == "f: Natural -> Real"


def test_new_visual_styles_have_renderable_stimuli():
    truth_style = next(
        style for style in QUESTION_STYLES if style.id == "truth_table_completion"
    )
    network_style = next(
        style for style in QUESTION_STYLES if style.id == "network_topology"
    )

    truth_question = build_question(
        truth_style, number=4, total=8, rng=random.Random(2)
    )
    network_question = build_question(
        network_style, number=5, total=8, rng=random.Random(3)
    )

    assert truth_question.stimulus is not None
    assert truth_question.stimulus.kind == "truth_table"
    assert truth_question.stimulus.headers == ["A", "B", "C", "X"]
    assert network_question.stimulus is not None
    assert network_question.stimulus.kind == "network"


def test_hosted_question_generation_runs_independent_prompts_concurrently():
    class HostedTestClient:
        supports_parallel_generation = True

        def __init__(self) -> None:
            self.active = 0
            self.maximum_active = 0
            self.started = 0
            self.lock = threading.Lock()
            self.first_wave = threading.Barrier(4, timeout=10)

        def generate_json(self, _prompt: str) -> dict[str, object]:
            with self.lock:
                self.active += 1
                self.started += 1
                self.maximum_active = max(self.maximum_active, self.active)
                first_wave = self.started <= self.first_wave.parties
            try:
                if first_wave:
                    self.first_wave.wait()
            except threading.BrokenBarrierError as error:
                raise AssertionError(
                    "Four hosted requests did not start together"
                ) from error
            finally:
                with self.lock:
                    self.active -= 1
            return {}

    syllabus = load_syllabus()
    blueprint = build_paper2_blueprint(syllabus, seed=7)
    client = HostedTestClient()

    with pytest.raises(ValueError, match=r"invalid review response|only a paraphrase"):
        improve_questions_with_ollama(client, blueprint, syllabus)

    assert client.maximum_active == 4


@pytest.mark.parametrize("mode", ["fresh", "resume", "invalid_checkpoint"])
def test_blueprint_receives_a_separate_reference_demand_review(tmp_path, mode) -> None:
    resume = mode != "fresh"
    syllabus = load_syllabus()
    full = build_paper2_blueprint(syllabus, seed=7)
    hardest = next(
        question for question in full.questions if question.style_id == "ipv4_extended"
    )
    if resume:
        first = hardest.parts[0]
        hardest = hardest.model_copy(
            update={"parts": [first, first.model_copy(update={"label": "2"})]}
        )
    blueprint = full.model_copy(update={"questions": [hardest]})

    class Interrupted(RuntimeError):
        pass

    class Client:
        def __init__(self, interrupt: bool = False) -> None:
            self.prompts: list[str] = []
            self.difficulty_calls = 0
            self.interrupt = interrupt

        def generate_json(self, prompt: str) -> dict[str, object]:
            self.prompts.append(prompt)
            if "Independently solve" in prompt:
                return {
                    "answer": "A complete answer.",
                    "steps": ["Apply the relevant concept."],
                    "mark_points": ["Apply the relevant concept."],
                    "evidence_ids": [],
                    "alternatives": [],
                    "partial_credit_boundaries": [],
                    "follow_through_rules": [],
                }
            demand = re.search(r'"demand_band": "(low|standard|high)"', prompt)
            steps = re.search(r'"minimum_reasoning_steps": (\d+)', prompt)
            assert demand is not None and steps is not None
            self.difficulty_calls += 1
            if self.interrupt and self.difficulty_calls == 2:
                raise Interrupted("stop after the first completed reference check")
            return {
                "approved": True,
                "estimated_demand": demand.group(1),
                "reasoning_steps": int(steps.group(1)),
                "tariff_fit": True,
                "command_word_fit": True,
                "context_fit": True,
                "profile_fit": True,
                "observed_cognitive_operations": [
                    "retrieve",
                    "apply",
                    "transform",
                    "explain",
                    "contextualise",
                    "analyse",
                    "integrate",
                    "judge",
                ],
                "cognitive_operations_fit": True,
                "reasoning_range_fit": True,
                "shortcut_resistant": True,
                "timing_fit": True,
                "scaffolding_fit": True,
                "estimated_minutes": float(
                    match_required(r'"expected_minutes_min": ([\d.]+)', prompt).group(1)
                ),
                "issues": [],
            }

    client = Client()
    if resume:
        path = tmp_path / "reference.json"
        identity = identity_for_blueprint(
            {
                "paper_id": "2",
                "seed": 7,
                "blueprint": blueprint.model_dump(mode="json"),
            },
            provider="ollama",
            model="fixture",
            prompt_version="reference-resume-fixture",
        )
        interrupted = Client(interrupt=True)
        with pytest.raises(Interrupted):
            review_blueprint_difficulty(
                interrupted,
                blueprint,
                syllabus,
                checkpoint_store=AssessmentCheckpointStore(path, identity),
            )
        store = AssessmentCheckpointStore(path, identity)
        if mode == "invalid_checkpoint":
            rows = json.loads(path.read_text())["items"]
            key = next(key for key in rows if key.endswith(":difficulty"))
            response = store.load_payload(key)
            assert response is not None
            response["response"]["approved"] = False
            store.save_payload(key, response)
        reviewed = review_blueprint_difficulty(
            client,
            blueprint,
            syllabus,
            checkpoint_store=store,
        )
        baseline = review_blueprint_difficulty(Client(), blueprint, syllabus)
        assert reviewed == baseline
    else:
        reviewed = review_blueprint_difficulty(client, blueprint, syllabus)

    difficulty_prompts = [
        prompt
        for prompt in client.prompts
        if "difficulty calibration specialist" in prompt
    ]
    assert len(difficulty_prompts) == len(hardest.parts) - int(mode == "resume")
    assert all(
        '"reference_profile_fingerprint"' in prompt for prompt in difficulty_prompts
    )
    assert all('"minimum_reasoning_steps"' in prompt for prompt in difficulty_prompts)
    assert all(
        part.difficulty_evidence["approved"] for part in reviewed.questions[0].parts
    )


def test_local_generation_retries_only_the_rejected_question():
    syllabus = load_syllabus()
    full_blueprint = build_paper1_blueprint(syllabus, seed=7)[0]
    full_blueprint.questions[
        0
    ].stem = "An archive compares records stored in a list and a hash table."
    blueprint = full_blueprint.model_copy(
        update={"questions": full_blueprint.questions[:1]}
    )
    original = blueprint.questions[0]

    class FlakyClient:
        supports_parallel_generation = False

        def __init__(self) -> None:
            self.authoring_calls = 0

        def generate_json(self, prompt: str) -> dict[str, object]:
            if "second-pass UK A-level assessment editor" in prompt:
                return {
                    "approved": True,
                    "factual_issues": [],
                    "marking_issues": [],
                    "source_issues": [],
                    "difficulty_issues": [],
                    "ambiguity_issues": [],
                }
            self.authoring_calls += 1
            if self.authoring_calls == 1:
                return {}
            return {
                "stem": "A coastal research service is planning a new software system.",
                "parts": [],
            }

    client = FlakyClient()
    improved = improve_questions_with_ollama(client, blueprint, syllabus)

    assert client.authoring_calls == 2
    assert improved.questions[0].parts == original.parts
    assert improved.questions[0].provenance == "ai-authored"


def test_local_generation_does_not_retry_a_context_capacity_refusal() -> None:
    import json

    from Backend.Core.generation_diagnostics import GenerationEvidenceError

    syllabus = load_syllabus()
    full_blueprint = build_paper1_blueprint(syllabus, seed=7)[0]
    full_blueprint.questions[
        0
    ].stem = "An archive compares records stored in a list and a hash table."
    blueprint = full_blueprint.model_copy(
        update={"questions": full_blueprint.questions[:2]}
    )
    refusal = GenerationEvidenceError(
        "Review exceeds model context", details={"kind": "context_capacity"}
    )

    class CapacityLimitedClient:
        provider = "ollama"
        supports_parallel_generation = False

        def __init__(self) -> None:
            self.authoring_calls = 0
            self.reviews: list[dict] = []

        def generate_json(self, prompt: str) -> dict[str, object]:
            if "second-pass UK A-level assessment editor" in prompt:
                self.reviews.append(json.loads(prompt.rsplit("\n", 1)[1]))
                raise refusal
            self.authoring_calls += 1
            return {
                "stem": "A coastal research service is planning a new software system.",
                "parts": [],
            }

    client = CapacityLimitedClient()
    with pytest.raises(GenerationEvidenceError) as caught:
        improve_questions_with_ollama(client, blueprint, syllabus)
    assert caught.value is refusal
    assert client.authoring_calls == 1
    assert len(client.reviews) == 1
    assert client.reviews[0]["candidate_stem"].startswith("A coastal research service")


@pytest.mark.parametrize("question_index", [1, 3, 5])
@pytest.mark.parametrize("provider_id", ["ollama", "openai"])
def test_fixed_source_question_is_reviewed_without_duplicating_it(
    question_index: int,
    provider_id: str,
) -> None:
    import json

    syllabus = load_syllabus()
    blueprint, _ = build_paper1_blueprint(syllabus, seed=270248)
    question = blueprint.questions[question_index]
    blueprint = blueprint.model_copy(update={"questions": [question]})

    class FixedQuestionClient:
        provider = provider_id
        supports_parallel_generation = False

        def generate_json(self, prompt: str) -> dict[str, object]:
            assert "second-pass UK A-level assessment editor" in prompt
            packet = json.loads(prompt.rsplit("\n", 1)[1])
            assert "candidate" not in packet
            assert "candidate_stem" not in packet
            assert packet["candidate_is_blueprint"] is True
            assert packet["blueprint"] == question.model_dump(mode="json")
            assert "An empty stem is valid" in prompt
            return {
                "approved": True,
                "factual_issues": [],
                "marking_issues": [],
                "source_issues": [],
                "difficulty_issues": [],
                "ambiguity_issues": [],
            }

    improved = improve_questions_with_ollama(FixedQuestionClient(), blueprint, syllabus)
    assert improved.questions[0].parts == question.parts
    assert improved.questions[0].provenance == "reviewed-fixed"


def test_classification_editor_sees_printed_links_not_hidden_blank_answer():
    syllabus = load_syllabus()
    paper = build_paper2_blueprint(syllabus, seed=1602249284)
    original = paper.questions[0]
    assert original.stimulus is not None
    assert original.stimulus.kind == "classification"
    paper = paper.model_copy(update={"questions": [original]})

    class Editor:
        supports_parallel_generation = False

        def generate_json(self, prompt):
            source = json.loads(prompt.rsplit("\n", 1)[1])["blueprint"]["stimulus"]
            assert "diagram" not in source
            assert {"parent": "Software", "child": "1"} in source["links"]
            assert {"parent": "System software", "child": "2"} in source["links"]
            assert "Utility software" not in json.dumps(source)
            return {
                "approved": True,
                **{
                    f"{kind}_issues": []
                    for kind in (
                        "factual",
                        "marking",
                        "source",
                        "difficulty",
                        "ambiguity",
                    )
                },
            }

    result = improve_questions_with_ollama(Editor(), paper, syllabus)
    assert result.questions[0].stimulus == original.stimulus
    assert result.questions[0].parts == original.parts


def test_compact_editor_keeps_actual_marking_but_omits_empty_credit_metadata():
    syllabus = load_syllabus()
    paper = build_paper2_blueprint(syllabus, seed=1602249284)
    question = paper.questions[1]
    packet = _compact_editor_view(question)
    original = question.model_dump(mode="json")

    for part, raw in zip(packet["parts"], original["parts"], strict=True):
        assert part["marks"] == raw["marks"]
        assert part["prompt"] == raw["prompt"]
        assert part["marking"] == {
            key: value
            for key, value in raw["marking"].items()
            if key != "credit_allocations" or value
        }
        assert "difficulty_evidence" not in part
        assert "open_credit_review" not in part
        assert part["answer_format"] == (
            "provided options"
            if raw["options"]
            else "numbered blanks"
            if raw["response_slots"]
            else "written response"
        )

    part = question.parts[0]
    allocated = part.marking.model_copy(update={"credit_allocations": [{"marks": 1}]})
    amended_part = part.model_copy(update={"marking": allocated})
    candidate = question.model_copy(update={"parts": [amended_part]})
    assert _compact_editor_view(candidate)["parts"][0]["marking"][
        "credit_allocations"
    ] == [{"marks": 1}]


def test_compact_classification_pauses_without_repeating_an_approved_part(tmp_path):
    from Backend.Core.ollama_admission import (
        LocalReadinessReason,
        ResourceAdmissionError,
    )

    syllabus = load_syllabus()
    paper = build_paper2_blueprint(syllabus, seed=1602249284)
    question = paper.questions[0]
    paper = paper.model_copy(update={"questions": [question]})
    store = AssessmentCheckpointStore(
        tmp_path / "classification.json",
        identity_for_blueprint(
            {"paper_id": "paper_2", **paper.model_dump(mode="json")},
            provider="ollama",
            model="compact",
            prompt_version="part-review",
        ),
    )

    class Editor:
        provider = "ollama"
        compact_local_ollama = True
        supports_parallel_generation = False

        def __init__(self):
            self.calls = []
            self.paused = False

        def generate_json(self, prompt):
            packet = json.loads(prompt.rsplit("\n", 1)[1])["blueprint"]
            [part] = packet["parts"]
            self.calls.append(part["label"])
            if part["label"] == "2":
                assert "difference in purpose" in part["prompt"]
                assert (
                    "You do not need to name specific software products."
                    in part["prompt"]
                )
            assert part["answer_format"] == (
                "numbered blanks" if part["label"] == "1" else "written response"
            )
            assert "other_printed_parts" not in packet
            assert "options" not in part and "correct_option" not in part
            assert "links" in packet["stimulus"] and "diagram" not in packet["stimulus"]
            if part["label"] == "2" and not self.paused:
                self.paused = True
                raise ResourceAdmissionError(
                    "Busy", reason_code=LocalReadinessReason.MEMORY_PRESSURE_HIGH
                )
            return {
                "approved": True,
                **{
                    f"{kind}_issues": []
                    for kind in (
                        "factual",
                        "marking",
                        "source",
                        "difficulty",
                        "ambiguity",
                    )
                },
            }

    editor = Editor()
    with pytest.raises(ResourceAdmissionError):
        improve_questions_with_ollama(editor, paper, syllabus, checkpoint_store=store)
    assert store.load_payload("question-1") is None
    assert editor.calls == ["1", "2"]

    completed = improve_questions_with_ollama(
        editor, paper, syllabus, checkpoint_store=store
    )
    assert editor.calls == ["1", "2", "2", "3"]
    assert completed.questions[0].parts == question.parts
    assert completed.questions[0].content_review["approved"] is True


def test_compact_fixed_topic_bank_reviews_parts_without_mixing_marking_guides():
    syllabus = load_syllabus()
    bank = build_topic_question_bank(syllabus, topic_id="4.2", seed=674489137)
    question = bank.questions[2]
    bank = bank.model_copy(update={"questions": [question]})

    class Editor:
        provider = "ollama"
        compact_local_ollama = True
        supports_parallel_generation = False

        def __init__(self):
            self.labels = []

        def generate_json(self, prompt):
            packet = json.loads(prompt.rsplit("\n", 1)[1])["blueprint"]
            [part] = packet["parts"]
            self.labels.append(part["label"])
            assert "credit_allocations" not in part["marking"]
            assert "other_printed_parts" not in packet
            assert len(prompt) < 2800
            assert "options" not in part and "correct_option" not in part
            return {
                "approved": True,
                **{
                    f"{kind}_issues": []
                    for kind in (
                        "factual",
                        "marking",
                        "source",
                        "difficulty",
                        "ambiguity",
                    )
                },
            }

    editor = Editor()
    result = improve_questions_with_ollama(editor, bank, syllabus)
    assert editor.labels == [part.label for part in question.parts]
    assert result.questions[0].parts == question.parts
    assert result.questions[0].content_review["approved"] is True


def test_lean_fixed_review_preserves_named_and_indirect_dependencies():
    from cspapergen.ollama_client import _fixed_review_packet

    bank = build_topic_question_bank(load_syllabus(), topic_id="4.2", seed=674489137)
    original = bank.questions[2]
    for prompt, expected in [
        ("Use your answer from part 1.", ["1", "3"]),
        ("Use the traversal from part 1.", ["1"]),
        ("Use the previous result.", ["1", "3"]),
        ("Use your working to determine the depth.", ["1", "3"]),
        ("Compare your result with the values above.", ["1", "3"]),
        ("Calculate the depth. Show your working and justify your answer.", []),
        ("State what happens below the Nyquist rate.", []),
        ("Sort the result from most to fewest bookings.", []),
        ("Name one characteristic of a tree.", []),
    ]:
        question = original.model_copy(
            update={
                "parts": [
                    original.parts[0],
                    original.parts[1].model_copy(update={"prompt": prompt}),
                    original.parts[2],
                ]
            }
        )
        view = _compact_editor_view(question)
        packet = _fixed_review_packet(question, 1, view)
        assert [
            peer["label"] for peer in packet.get("other_printed_parts", [])
        ] == expected
        assert all(
            "marking" not in peer for peer in packet.get("other_printed_parts", [])
        )
        assert packet["stimulus"]["code"] == view["stimulus"]["code"]


def test_fixed_review_distinguishes_calculation_from_numbered_blanks() -> None:
    from cspapergen.ollama_client import _printed_review_part

    syllabus = load_syllabus()
    original = build_paper1_blueprint(syllabus, seed=7)[0].questions[0].parts[0]
    base = original.model_copy(update={"options": [], "correct_option": None})
    calculation = base.model_copy(
        update={
            "prompt": "Calculate the file size. Show your working.",
            "answer_unit": "MiB",
            "response_slots": ["result"],
        }
    )
    printed = _printed_review_part(calculation)
    assert printed["answer_format"] == "calculation"
    assert printed["printed_answer_unit"] == "MiB"
    assert "options" not in printed
    for slots, answer_format in (
        (["1", "2"], "numbered blanks"),
        (["name", "reason"], "named responses"),
        (["result"], "written response"),
    ):
        written = base.model_copy(update={"answer_unit": None, "response_slots": slots})
        assert _printed_review_part(written)["answer_format"] == answer_format


def test_paper2_working_instructions_do_not_pull_in_other_parts() -> None:
    from cspapergen.ollama_client import _fixed_review_packet

    paper = build_paper2_blueprint(load_syllabus(), seed=1602249284)
    for question in paper.questions[1:3]:
        packet = _fixed_review_packet(question, 0, _compact_editor_view(question))
        assert packet["parts"][0]["answer_format"] == "calculation"
        assert packet["parts"][0]["printed_answer_unit"] == "MiB"
        assert "other_printed_parts" not in packet
        assert packet["stimulus"]["rows"]


def test_compact_authoring_keeps_paper2_task_focus_without_the_long_rubric() -> None:
    import json

    from cspapergen.ollama_client import _compact_authoring_prompt

    syllabus = load_syllabus()
    paper = build_paper2_blueprint(syllabus, seed=1602249284)
    question = paper.questions[4]
    prompt = _compact_authoring_prompt(
        question, syllabus.get_topic(question.topic_id).title
    )
    payload = json.loads(prompt.rsplit("\n", 1)[1])
    assert payload["draft_parts"] == [
        {
            "label": question.parts[0].label,
            "marks": question.parts[0].marks,
            "task": question.parts[0].prompt,
        }
    ]
    assert payload["draft_stem"] == question.stem
    assert "do not repeat any draft sentence" in prompt
    assert "Immutable reference-demand targets" not in prompt
    assert "Revision-note context" not in prompt
    assert len(prompt) < 1200


def test_assumption_bound_legal_and_queue_templates_reject_a_model_rewrite():
    from cspapergen.ollama_client import _validate_ai_question

    from Backend.Core.computer_science_authoring import authoring_route

    syllabus = load_syllabus()
    legal = build_paper2_blueprint(syllabus, seed=2).questions[3]
    queue = build_topic_question_bank(
        syllabus, topic_id="4.2", seed=674489137
    ).questions[0]
    assert "facial-recognition services" in legal.stem and "front pointer" in queue.stem
    for original, wrong_stem in (
        (legal, "A stadium operates a thermal-imaging drone."),
        (queue, "A message system uses a single buffer organised as a ring."),
    ):
        assert authoring_route(original.model_dump(mode="json")) == "reviewed-fixed"
        _validate_ai_question(original, original)
        changed = original.model_copy(update={"stem": wrong_stem})
        with pytest.raises(ValueError, match="immutable source-coupled question"):
            _validate_ai_question(original, changed)


def test_local_generation_stops_before_queued_question_after_failure() -> None:
    syllabus = load_syllabus()
    full_blueprint = build_paper1_blueprint(syllabus, seed=7)[0]
    full_blueprint.questions[
        0
    ].stem = "An archive compares records stored in a list and a hash table."
    blueprint = full_blueprint.model_copy(
        update={"questions": full_blueprint.questions[:2]}
    )

    class RejectingClient:
        supports_parallel_generation = False

        def __init__(self) -> None:
            self.authoring_calls = 0

        def generate_json(self, prompt: str) -> dict[str, object]:
            if "second-pass UK A-level assessment editor" in prompt:
                return {}
            self.authoring_calls += 1
            return {}

    client = RejectingClient()
    with pytest.raises(ValueError, match="failed after 3 reviewed attempts"):
        improve_questions_with_ollama(client, blueprint, syllabus)

    assert client.authoring_calls == 3


def test_editable_question_does_not_claim_authorship_after_repeated_paraphrases() -> (
    None
):
    syllabus = load_syllabus()
    full_blueprint = build_paper1_blueprint(syllabus, seed=26080115)[0]
    question = full_blueprint.questions[8]
    question.stem = "The coordinator is planning a software input test."
    blueprint = full_blueprint.model_copy(update={"questions": [question]})

    class ParaphrasingClient:
        supports_parallel_generation = False

        def __init__(self) -> None:
            self.authoring_calls = 0

        def generate_json(self, prompt: str) -> dict[str, object]:
            if "second-pass UK A-level assessment editor" in prompt:
                return {
                    "approved": True,
                    "factual_issues": [],
                    "marking_issues": [],
                    "source_issues": [],
                    "difficulty_issues": [],
                    "ambiguity_issues": [],
                }
            self.authoring_calls += 1
            return {
                "stem": question.stem,
                "parts": [
                    {"label": part.label, "prompt": part.prompt}
                    for part in question.parts
                ],
            }

    client = ParaphrasingClient()
    with pytest.raises(ValueError, match="only a paraphrase"):
        improve_questions_with_ollama(client, blueprint, syllabus)
    assert client.authoring_calls == 3


def test_paper_one_boundary_test_has_one_mark_of_evidence() -> None:
    blueprint, _ = build_paper1_blueprint(load_syllabus(), seed=26080115)
    validation, boundary = blueprint.questions[8].parts

    assert boundary.marks == 1
    assert "ignoring case and surrounding spaces" in validation.prompt
    assert "Return False otherwise" in validation.prompt
    assert any("False otherwise" in point for point in validation.marking.points)
    assert "Design one test case" in boundary.prompt
    assert "number as text" in boundary.prompt and "expected" in boundary.prompt
    guidance = " ".join(boundary.marking.points)
    assert "0 or 100" in guidance and "True" in guidance
    assert "-1 or 101" in guidance and "False" in guidance


def test_paper_one_safe_value_function_matches_displayed_code() -> None:
    blueprint, _ = build_paper1_blueprint(load_syllabus(), seed=26080115)
    question = blueprint.questions[9]
    part = question.parts[0]

    assert question.stimulus is not None
    assert "def parse_adjusted_value(raw_value):" in question.stimulus.code
    assert "does not replace adjusted_value(record)" in question.stem
    assert "Return None" in question.stimulus.code
    assert "Convert raw_value to an integer" in part.prompt
    assert "converted integer value" in part.prompt
    assert len(part.marking.points) == 7
    assert all(point.startswith("1 mark:") for point in part.marking.points)
    guidance = " ".join(part.marking.points)
    assert "string or None" in question.stem
    assert "invalid integer text" in guidance and "None" in guidance
    assert "equivalent comparison" in guidance
    assert "single return" in guidance and "precomputed" in guidance
    boundary = question.parts[1]
    assert boundary.assessment_objectives == {"AO3": 1}
    assert "Design one test case" in boundary.prompt
    assert "strictly greater" in boundary.prompt and "expected" in boundary.prompt
    assert "exactly THRESHOLD" not in boundary.prompt
    assert "THRESHOLD * MULTIPLIER" in " ".join(boundary.marking.points)


def test_paper_one_add_task_awards_observable_behaviour_and_test_design() -> None:
    blueprint, _ = build_paper1_blueprint(load_syllabus(), seed=26080115)
    add_record, duplicate_test = blueprint.questions[10].parts

    assert "preserve existing records and their order" in add_record.prompt
    assert "store the matching name from CATEGORIES" in add_record.prompt
    assert any("CATEGORIES" in point for point in add_record.marking.points)
    assert "readable" not in " ".join(add_record.marking.points)
    assert "existing records and their order" in " ".join(add_record.marking.points)
    assert "Design one test case" in duplicate_test.prompt
    assert "expected" in duplicate_test.prompt
    assert "starting record" in duplicate_test.prompt
    assert "no record is appended" in " ".join(duplicate_test.marking.points)
    assert "category and value" in " ".join(duplicate_test.marking.points)
    assert add_record.marks + duplicate_test.marks == 12


@pytest.mark.parametrize("seed", [0, 1, 2, 5])
def test_paper_one_report_task_has_objective_partial_credit(seed: int) -> None:
    blueprint, context = build_paper1_blueprint(load_syllabus(), seed=seed)
    question = blueprint.questions[11]
    implementation, tie_test, _explanation = question.parts

    assert "descending adjusted-total order" in context.skeleton_program
    assert "descending adjusted-total order" in implementation.prompt
    assert "one pass through records" in implementation.prompt
    assert "each category and its adjusted total" in implementation.prompt
    assert "Include categories with no records" in implementation.prompt
    assert "leave the list and its records unchanged" in implementation.prompt
    assert implementation.task_operation == "program"
    assert implementation.marks == len(implementation.marking.points) == 11
    assert all(point.startswith("1 mark:") for point in implementation.marking.points)
    assert not any("readable" in point for point in implementation.marking.points)
    assert "record.identifier" in implementation.prompt
    assert any(
        "leaves the records list" in point for point in implementation.marking.points
    )
    assert "input data set" in tie_test.prompt
    assert "expected output order" in tie_test.prompt
    assert "first record in input order" in implementation.prompt
    assert "keeping the first record in a tie" in implementation.marking.points[3]
    assert "all category names" in tie_test.prompt
    assert "valid input records" in tie_test.marking.points[0]


def test_skeleton_program_task_is_reviewed_without_rewriting_its_contract() -> None:
    syllabus = load_syllabus()
    full_blueprint = build_paper1_blueprint(syllabus, seed=26080115)[0]
    question = full_blueprint.questions[11]
    blueprint = full_blueprint.model_copy(update={"questions": [question]})

    class ReviewClient:
        supports_parallel_generation = False
        authoring_calls = 0

        def generate_json(self, prompt: str) -> dict[str, object]:
            if "second-pass UK A-level assessment editor" not in prompt:
                self.authoring_calls += 1
            return {
                "approved": True,
                "factual_issues": [],
                "marking_issues": [],
                "source_issues": [],
                "difficulty_issues": [],
                "ambiguity_issues": [],
            }

    client = ReviewClient()
    generated = improve_questions_with_ollama(client, blueprint, syllabus)

    assert client.authoring_calls == 0
    assert generated.questions[0].parts == question.parts
    assert generated.questions[0].stem == question.stem
    assert generated.questions[0].provenance == "reviewed-fixed"


def test_paper_two_floating_point_convention_and_marks_are_unambiguous() -> None:
    blueprint = build_paper2_blueprint(load_syllabus(), seed=57)
    question = blueprint.questions[11]

    assert [part.marks for part in question.parts] == [1, 1, 1, 2, 3, 1]
    assert "State whether the binary point" in question.parts[0].prompt
    assert "copied" not in " ".join(question.parts[0].marking.points).casefold()
    assert (
        "binary point is immediately after the mantissa sign bit"
        in question.parts[4].prompt
    )
    assert question.stimulus is not None
    assert question.stimulus.rows == [["101010", "0010"]]
    conversion = question.parts[4].marking.points
    assert len(conversion) == 3
    assert all(point.startswith("1 mark:") for point in conversion)
    assert any("-1 + 1/4 + 1/16 = -0.6875" in point for point in conversion)
    assert any("0010₂ = 2" in point for point in conversion)
    assert any("-0.6875 × 2² = -2.75" in point for point in conversion)
    assert (
        "starts 01 when positive or 10 when negative"
        in question.parts[1].marking.points[0]
    )
    assert len(question.parts[2].marking.points) == 1
    scoring_points = question.parts[3].marking.points
    assert len(scoring_points) == 2
    assert all(point.startswith("1 mark:") for point in scoring_points)
    assert "range" in " ".join(question.parts[3].marking.points).casefold()
    assert "precision" in " ".join(question.parts[3].marking.points).casefold()
    assert question.parts[5].marking.points[0] == "1 mark: underflow;"


def test_paper_two_assembly_program_defines_isa_and_six_distinct_marks() -> None:
    blueprint = build_paper2_blueprint(load_syllabus(), seed=26080116)
    question = blueprint.questions[13]
    part = question.parts[0]

    assert question.stimulus is not None
    assert "STR R0, [100]" in question.stimulus.code
    assert "LSR performs a zero-fill logical right shift" in part.prompt
    assert part.marks == len(part.marking.points[:6]) == 6
    assert (
        sum(point.startswith("Purpose — 1 mark:") for point in part.marking.points) == 3
    )
    assert (
        sum(
            point.startswith("Implementation — 1 mark:")
            for point in part.marking.points
        )
        == 3
    )
    assert any("binary bit length" in point for point in part.marking.points)


def test_ai_cannot_detach_wording_from_immutable_stimulus() -> None:
    blueprint = build_paper2_blueprint(load_syllabus(), seed=26080116)
    question = blueprint.questions[5]
    candidate = _merge_question(
        question,
        {
            "stem": "An unrelated inventory system stores stock values.",
            "parts": [
                {"label": part.label, "prompt": "Answer an unrelated question."}
                for part in question.parts
            ],
        },
    )

    assert candidate.stem == question.stem
    assert [part.prompt for part in candidate.parts] == [
        part.prompt for part in question.parts
    ]


@pytest.mark.parametrize("seed", [1602249284, 26092849])
def test_compression_scenario_cannot_change_the_marking_data_type(seed) -> None:
    blueprint = build_paper2_blueprint(load_syllabus(), seed=seed)
    question = blueprint.questions[9]
    assert question.style_id == "compression_short"
    assert authoring_route(question.model_dump(mode="json")) == "reviewed-fixed"
    _validate_ai_question(question, question)

    detached = _merge_question(
        question,
        {
            "stem": "A legal practice stores and transmits legal documents.",
            "parts": [],
        },
    )
    with pytest.raises(ValueError, match="immutable source-coupled question"):
        _validate_ai_question(question, detached)

    changed = question.model_copy(
        update={
            "parts": [
                question.parts[0],
                question.parts[1].model_copy(
                    update={
                        "prompt": "Explain why lossy compression may be appropriate."
                    }
                ),
            ]
        }
    )
    with pytest.raises(ValueError, match="immutable source-coupled question"):
        _validate_ai_question(question, changed)


@pytest.mark.parametrize("seed", [1602249284, 26092849])
def test_software_categories_are_solved_from_the_printed_diagram(seed) -> None:
    from cspapergen.ollama_client import (
        _difficulty_candidate,
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    from Backend.Core.candidate_identity import candidate_review_content

    question = build_paper2_blueprint(load_syllabus(), seed=seed).questions[0]
    part = question.parts[0]
    projection = _part_solver_projection(question, part)

    class NoModel:
        def generate_json(self, _prompt):
            pytest.fail("the printed classification task must be solved in code")

    solution, _ = _solve_and_reconcile_part(NoModel(), part, projection)
    assert solution.verified_scope == "aqa-software-classification-v1"
    assert solution.answer_slots == {
        "1": "Application software",
        "2": "Utility software",
    }
    assert (
        candidate_review_content(_difficulty_candidate(question, part))["stimulus"]
        == projection.item["stimulus"]
    )

    bad_marking = part.marking.model_copy(
        update={
            "closed_answers": {
                "1": ["applications", "System software"],
                "2": ["Utility software"],
            }
        }
    )
    with pytest.raises(ValueError, match="classification credit disagrees"):
        _solve_and_reconcile_part(
            NoModel(), part.model_copy(update={"marking": bad_marking}), projection
        )

    incomplete = {
        **projection.item,
        "stimulus": {"kind": "classification", "links": []},
    }
    with pytest.raises(ValueError, match="unsupported software classification source"):
        IndependentSolver().solve_if_deterministic(incomplete, [])


def test_hash_bank_preserves_and_checks_the_printed_probing_strategy() -> None:
    from cspapergen.ollama_client import (
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    question = build_topic_question_bank(
        load_syllabus(), topic_id="4.2", seed=674489137
    ).questions[1]
    assert authoring_route(question.model_dump(mode="json")) == "reviewed-fixed"

    class NoModel:
        def generate_json(self, _prompt):
            pytest.fail("the fixed probing task must be solved in code")

    insertion, load = question.parts
    projection = _part_solver_projection(question, insertion)
    solution, _ = _solve_and_reconcile_part(NoModel(), insertion, projection)
    assert "next slot modulo the capacity" in solution.answer
    assert "report a full table" in solution.answer
    solution, _ = _solve_and_reconcile_part(
        NoModel(), load, _part_solver_projection(question, load)
    )
    assert "cluster" in solution.answer

    bad_marking = insertion.marking.model_copy(
        update={"points": ["Store the new key at the occupied position."]}
    )
    with pytest.raises(ValueError, match="hash table credit disagrees"):
        _solve_and_reconcile_part(
            NoModel(), insertion.model_copy(update={"marking": bad_marking}), projection
        )


@pytest.mark.parametrize(
    ("paper", "index", "band", "steps", "minutes", "operation"),
    [
        ("2", 0, "low", 2, 3.0, "transform"),
        ("bank-4.2", 1, "standard", 4, 6.0, "describe"),
    ],
)
def test_compact_source_workload_keeps_independent_review(
    paper, index, band, steps, minutes, operation
) -> None:
    from cspapergen.ollama_client import (
        _difficulty_candidate,
        _difficulty_solution,
        _part_demand_item,
        _part_solver_projection,
        _solve_and_reconcile_part,
        build_item_demand_target,
        profile_for,
    )

    from Backend.Core.model_review import (
        require_difficulty_review,
        validate_saved_difficulty_evidence,
    )

    syllabus = load_syllabus()
    blueprint = (
        build_paper2_blueprint(syllabus, seed=1602249284)
        if paper == "2"
        else build_topic_question_bank(syllabus, topic_id="4.2", seed=674489137)
    )
    question = blueprint.questions[index]
    part = question.parts[0]
    target = build_item_demand_target(
        _part_demand_item(question, part), profile_for("aqa/computer-science", paper)
    )

    class Reviewer:
        response: dict[str, object]
        compact_local_ollama = True

        def generate_json(self, prompt):
            assert "Audit this printed" in prompt
            return self.response

    client = Reviewer()
    client.response = {"verdict": "pass", "failed_checks": []}
    solution, _ = _solve_and_reconcile_part(
        client, part, _part_solver_projection(question, part)
    )
    saved: SavedDifficulty = {
        "target": target,
        "candidate": _difficulty_candidate(question, part),
        "item_id": f"question-{question.number}-{part.label}",
    }
    request: DifficultyRequest = {
        **saved,
        "subject": "AQA A-level Computer Science",
        "specification": syllabus.get_topic(question.topic_id),
        "canonical_solution": _difficulty_solution(solution),
    }
    result = require_difficulty_review(client, **request)
    assert (
        result.estimated_demand,
        result.reasoning_steps,
        result.estimated_minutes,
    ) == (band, steps, minutes)
    assert result.public_task_operation_evidence is not None
    assert result.public_task_operation_evidence.verified_operations == [operation]
    receipt = result.model_dump(mode="json")
    validate_saved_difficulty_evidence(receipt, **saved)
    validate_saved_difficulty_evidence(
        receipt,
        target=saved["target"],
        item_id=saved["item_id"],
        candidate=saved["candidate"].model_dump(mode="json"),
    )
    with pytest.raises(ValueError, match="verified workload"):
        validate_saved_difficulty_evidence(
            {**receipt, "estimated_minutes": minutes - 0.1}, **saved
        )

    with pytest.raises(ValueError, match="verified workload"):
        invalid_request = request.copy()
        invalid_request["canonical_solution"] = {
            **_difficulty_solution(solution),
            "steps": ["Invented"],
        }
        require_difficulty_review(client, **invalid_request)

    client.response = {"verdict": "reject", "failed_checks": ["timing"]}
    with pytest.raises(ValueError, match="timing check failed"):
        require_difficulty_review(client, **request)

    client.response = {"verdict": "pass"}
    with pytest.raises(ValueError, match="invalid source workload review"):
        require_difficulty_review(client, **request)


@pytest.mark.parametrize("seed", [674489137, 1884327652])
def test_bank_tree_trace_is_reconstructed_from_printed_links(seed) -> None:
    from cspapergen.ollama_client import (
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    question = build_topic_question_bank(
        load_syllabus(), topic_id="4.2", seed=seed
    ).questions[2]
    part = question.parts[1]
    projection = _part_solver_projection(question, part)

    class NoModel:
        def generate_json(self, _prompt):
            pytest.fail("the tree operations must be solved from the visible links")

    solution, _ = _solve_and_reconcile_part(NoModel(), part, projection)
    assert solution.verified_scope == "aqa-bank-inorder-v1"
    assert list(solution.answer_slots.values()) == [
        alternatives[0] for alternatives in part.marking.closed_answers.values()
    ]
    for conceptual in (question.parts[0], question.parts[2]):
        _solve_and_reconcile_part(
            NoModel(), conceptual, _part_solver_projection(question, conceptual)
        )

    changed_scheme = part.marking.model_copy(
        update={
            "points": [
                "One mark for positions 1 to 4 in order: 0, 0, 0, 0.",
                *part.marking.points[1:],
            ]
        }
    )
    with pytest.raises(ValueError, match="printed tree traversal"):
        _solve_and_reconcile_part(
            NoModel(), part.model_copy(update={"marking": changed_scheme}), projection
        )

    stimulus = question.stimulus
    assert stimulus is not None
    root = stimulus.code.splitlines()[0].removeprefix("Root: ")
    damaged = stimulus.model_copy(
        update={"code": stimulus.code.replace("left=", f"left={root}\nNode ", 1)}
    )
    altered = question.model_copy(update={"stimulus": damaged})
    with pytest.raises(ValueError, match="printed binary tree"):
        _solve_and_reconcile_part(
            NoModel(), part, _part_solver_projection(altered, part)
        )


def test_utility_software_contrast_requires_both_distinct_purposes() -> None:
    from cspapergen.ollama_client import (
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    question = build_paper2_blueprint(load_syllabus(), seed=1602249284).questions[0]
    part = question.parts[1]
    projection = _part_solver_projection(question, part)

    class NoModel:
        def generate_json(self, _prompt):
            pytest.fail("the software-category contrast is a checked syllabus fact")

    solution, _ = _solve_and_reconcile_part(NoModel(), part, projection)
    assert solution.verified_scope == "aqa-software-purpose-contrast-v1"
    marking = part.marking.model_copy(update={"points": [part.marking.points[0]]})
    with pytest.raises(ValueError, match="printed task"):
        _solve_and_reconcile_part(
            NoModel(), part.model_copy(update={"marking": marking}), projection
        )


def test_bank_graph_and_stack_explanations_require_the_printed_dependencies() -> None:
    from cspapergen.ollama_client import (
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    bank = build_topic_question_bank(load_syllabus(), topic_id="4.2", seed=674489137)

    class NoModel:
        def generate_json(self, _prompt):
            pytest.fail("the graph and stack operations can be checked in code")

    for question, part, phrase in (
        (bank.questions[3], bank.questions[3].parts[1], "disconnects"),
        (bank.questions[4], bank.questions[4].parts[0], "same queue"),
    ):
        solution, _ = _solve_and_reconcile_part(
            NoModel(), part, _part_solver_projection(question, part)
        )
        assert phrase in solution.answer

    graph = bank.questions[3]
    source = graph.stimulus
    assert source is not None
    contrast = graph.parts[1]
    assert "cycle" not in contrast.prompt
    assert "isolated" not in contrast.prompt
    assert "Analyse" in contrast.prompt
    answer, _ = _solve_and_reconcile_part(
        NoModel(), contrast, _part_solver_projection(graph, contrast)
    )
    cycle = re.search(r"cycle ([A-D](?:-[A-D]){3,4})", answer.answer)[1].split("-")
    edges = {
        frozenset(edge.split("-"))
        for edge in source.code.removeprefix("Edges: ").split(", ")
    }
    assert cycle[0] == cycle[-1]
    assert all(frozenset((x, y)) in edges for x, y in pairwise(cycle))
    acyclic = graph.model_copy(
        update={"stimulus": source.model_copy(update={"code": "Edges: A-B, B-C, C-D"})}
    )
    with pytest.raises(ValueError, match="requires a cycle"):
        _solve_and_reconcile_part(
            NoModel(), graph.parts[1], _part_solver_projection(acyclic, graph.parts[1])
        )


def test_language_level_comparison_solver_omits_the_sibling_software_figure() -> None:
    from cspapergen.ollama_client import _difficulty_candidate, _part_solver_item

    q = build_paper2_blueprint(load_syllabus(), seed=1602249284).questions[0]
    comparison = q.parts[2]
    projected = _part_solver_item(q, comparison)
    assert projected["prompt"] == comparison.prompt
    assert not projected["context"] and not projected["stimulus"]
    assert _difficulty_candidate(q, comparison).review_content["stimulus"] is None
    assert json_object(_part_solver_item(q, q.parts[0])["stimulus"])["links"]


@pytest.mark.parametrize("seed", [1602249284, 1944702356])
def test_paper2_media_calculations_check_source_and_printed_working(seed) -> None:
    from cspapergen.ollama_client import (
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    paper = build_paper2_blueprint(load_syllabus(), seed=seed)

    class NoModel:
        def generate_json(self, _prompt):
            pytest.fail(
                "the media outputs can be calculated from the printed quantities"
            )

    sound, bitmap = paper.questions[1:3]
    for question, part, unit in (
        (sound, sound.parts[0], "MiB"),
        (sound, sound.parts[1], "Hz"),
        (bitmap, bitmap.parts[0], "MiB"),
    ):
        projection = _part_solver_projection(question, part)
        solution, _ = _solve_and_reconcile_part(NoModel(), part, projection)
        assert solution.answer_slots["result"].endswith(unit)
        changed = part.marking.model_copy(
            update={
                "points": ["An incorrect working method.", *part.marking.points[1:]]
            }
        )
        with pytest.raises(ValueError, match="printed media calculation"):
            _solve_and_reconcile_part(
                NoModel(), part.model_copy(update={"marking": changed}), projection
            )
        changed = part.marking.model_copy(
            update={
                "closed_answers": {
                    "result": [*part.marking.closed_answers["result"], "0"]
                }
            }
        )
        with pytest.raises(ValueError, match="printed media calculation"):
            _solve_and_reconcile_part(
                NoModel(), part.model_copy(update={"marking": changed}), projection
            )


def test_paper2_media_explanations_check_each_causal_link() -> None:
    from cspapergen.ollama_client import (
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    paper = build_paper2_blueprint(load_syllabus(), seed=1602249284)
    sound, bitmap = paper.questions[1:3]

    class NoModel:
        def generate_json(self, _prompt):
            pytest.fail("the fixed media explanations follow from the printed task")

    for question, part in (
        (sound, sound.parts[2]),
        (sound, sound.parts[3]),
        (bitmap, bitmap.parts[1]),
    ):
        projection = _part_solver_projection(question, part)
        solution, _ = _solve_and_reconcile_part(NoModel(), part, projection)
        assert len(solution.steps) == 2
        changed = part.marking.model_copy(update={"points": part.marking.points[1:]})
        with pytest.raises(ValueError, match="printed media explanation"):
            _solve_and_reconcile_part(
                NoModel(), part.model_copy(update={"marking": changed}), projection
            )


def test_paper2_legal_explanation_keeps_the_named_technology() -> None:
    from cspapergen.ollama_client import (
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    question = build_paper2_blueprint(load_syllabus(), seed=2).questions[3]
    part = question.parts[0]
    projection = _part_solver_projection(question, part)
    solution = IndependentSolver().solve_if_deterministic(projection.item, [])
    assert solution is not None
    assert len(solution.steps) == 3
    assert "facial-recognition" in solution.answer
    changed = {
        **projection.item,
        "context": "Lawmakers are reviewing automated recruitment systems.",
    }
    with pytest.raises(ValueError, match="printed legal scenario"):
        IndependentSolver().solve_if_deterministic(changed, [])

    altered = part.marking.model_copy(update={"points": part.marking.points[1:]})
    with pytest.raises(ValueError, match="verified marking criteria"):
        _solve_and_reconcile_part(
            OfflineClient(), part.model_copy(update={"marking": altered}), projection
        )


def test_paper2_network_explanation_needs_central_management_requirements() -> None:
    from cspapergen.ollama_client import (
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    question = build_paper2_blueprint(load_syllabus(), seed=1602249284).questions[4]
    part = question.parts[0]
    projection = _part_solver_projection(question, part)
    solution = IndependentSolver().solve_if_deterministic(projection.item, [])
    assert solution is not None
    assert len(solution.steps) == 2
    assert all(term in solution.answer for term in ("accounts", "files", "backups"))
    changed = {**projection.item, "context": "A small studio shares a single printer."}
    assert IndependentSolver().solve_if_deterministic(changed, []) is None
    altered = part.marking.model_copy(update={"points": part.marking.points[1:]})
    with pytest.raises(ValueError, match="verified marking criteria"):
        _solve_and_reconcile_part(
            OfflineClient(), part.model_copy(update={"marking": altered}), projection
        )


@pytest.mark.parametrize("seed", [2, 1602249284])
def test_paper2_processor_tasks_check_each_printed_marking_point(seed) -> None:
    from cspapergen.ollama_client import (
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    question = build_paper2_blueprint(load_syllabus(), seed=seed).questions[6]

    class NoModel:
        def generate_json(self, _prompt):
            pytest.fail("the fixed processor task is independently derivable")

    for part in question.parts[1:]:
        projection = _part_solver_projection(question, part)
        solution, _ = _solve_and_reconcile_part(NoModel(), part, projection)
        assert len(solution.steps) == part.marks
        changed = part.marking.model_copy(
            update={
                "points": [
                    "An incorrect processor operation.",
                    *part.marking.points[1:],
                ]
            }
        )
        with pytest.raises(ValueError, match="printed processor task"):
            _solve_and_reconcile_part(
                NoModel(), part.model_copy(update={"marking": changed}), projection
            )


def test_database_scenario_preserves_the_printed_schema_for_review() -> None:
    blueprint = build_topic_question_bank(
        load_syllabus(), topic_id="4.10", seed=26092851
    )
    question = blueprint.questions[2]
    detached = _merge_question(
        question,
        {
            "stem": (
                "A training centre links students, enrolments and modules while "
                "recording the places reserved."
            ),
            "parts": [],
        },
    )
    assert authoring_route(question.model_dump(mode="json")) == "reviewed-fixed"
    assert question.parts[0].reference_source_dependency == "task-context"
    _validate_ai_question(question, question)
    with pytest.raises(ValueError, match="immutable source-coupled question"):
        _validate_ai_question(question, detached)

    retained = _merge_question(
        question,
        {
            "stem": (
                "A conference platform stores each CLIENT using ClientID. A "
                "REGISTRATION identified by RegistrationID belongs to one client and "
                "records BookingDate. Each registration can reserve Places on several "
                "WORKSHOP records identified by WorkshopID."
            ),
            "parts": [],
        },
    )
    with pytest.raises(ValueError, match="immutable source-coupled question"):
        _validate_ai_question(question, retained)

    # Earlier authored scenarios retain their original route and term checks.
    assert authoring_route(retained.model_dump(mode="json")) == "scenario-only"
    preserved = _merge_question(
        retained,
        {"parts": [{"label": retained.parts[0].label, "prompt": "Replace this task."}]},
    )
    assert preserved.parts == retained.parts
    with pytest.raises(ValueError, match="required scenario term"):
        _validate_ai_question(retained, detached)


def test_database_bank_select_retains_verified_five_mark_workload() -> None:
    from Backend.Core.computer_science_authoring import aqa_cs_difficulty_candidate
    from Backend.Core.model_review import _verified_source_workload

    syllabus = load_syllabus()
    bank = build_topic_question_bank(syllabus, topic_id="4.10", seed=26094611)
    paper = build_paper2_blueprint(syllabus, seed=1602249284)
    bank_question, paper_question = bank.questions[0], paper.questions[5]
    results = []
    for question, part in (
        (bank_question, bank_question.parts[0]),
        (paper_question, paper_question.parts[3]),
    ):
        candidate = aqa_cs_difficulty_candidate(
            question.model_dump(mode="json"), part.model_dump(mode="json")
        )
        workload = _verified_source_workload(candidate)
        assert workload is not None
        assert workload.band == "standard"
        assert workload.operation == "program"
        results.append(workload)

    assert [workload.marks for workload in results] == [5, 6]
    for question, result in zip((bank_question, paper_question), results, strict=True):
        assert len(result.steps) == 4
        assert question.stimulus is not None
        assert question.stimulus.sql_contract is not None
        intent = question.stimulus.sql_contract.intents["2"]
        assert isinstance(intent, SQLSelectIntent)
        minimum = intent.minimum_count
        assert f"at least {minimum} bookings" in result.steps[2]
    assert results[0].steps[:2] == results[1].steps[:2]
    assert results[0].steps[-1] == results[1].steps[-1]


def test_database_bank_update_proves_both_filters_and_three_mark_workload() -> None:
    import sqlite3

    from cspapergen.ollama_client import (
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    from Backend.Core.computer_science_authoring import aqa_cs_difficulty_candidate
    from Backend.Core.model_review import _verified_source_workload

    bank = build_topic_question_bank(load_syllabus(), topic_id="4.10", seed=26094611)
    question = bank.questions[0]
    part = question.parts[2]
    candidate = aqa_cs_difficulty_candidate(
        question.model_dump(mode="json"), part.model_dump(mode="json")
    )
    workload = _verified_source_workload(candidate)
    assert workload is not None
    assert (workload.operation, workload.band, workload.marks) == ("program", "low", 3)

    projection = _part_solver_projection(question, part)
    solution, _ = _solve_and_reconcile_part(OfflineClient(), part, projection)
    member, session = map(int, re.findall(r"\d+", part.prompt))
    assert solution.answer == (
        f"UPDATE BOOKING SET Attended = TRUE WHERE MemberID = {member} AND SessionID = {session};"
    )
    assert solution.steps == workload.steps
    with sqlite3.connect(":memory:") as database:
        database.execute(
            "CREATE TABLE BOOKING (MemberID INTEGER, SessionID INTEGER, Attended BOOLEAN, "
            "PRIMARY KEY (MemberID, SessionID))"
        )
        database.executemany(
            "INSERT INTO BOOKING VALUES (?, ?, ?)",
            [
                (member, session, False),
                (member, session + 1, False),
                (member + 1, session, False),
            ],
        )
        assert database.execute(solution.answer).rowcount == 1
        assert database.execute(
            "SELECT * FROM BOOKING ORDER BY MemberID, SessionID"
        ).fetchall() == [
            (member, session, 1),
            (member, session + 1, 0),
            (member + 1, session, 0),
        ]
    altered = part.model_copy(
        update={
            "marking": part.marking.model_copy(
                update={
                    "points": [
                        *part.marking.points[:2],
                        f"OR SessionID = {session} used;",
                    ],
                }
            )
        }
    )
    with pytest.raises(ValueError, match="printed database task"):
        _solve_and_reconcile_part(OfflineClient(), altered, projection)


def test_database_bank_delete_diagnoses_both_errors_without_a_model() -> None:
    from cspapergen.ollama_client import (
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    from Backend.Core.computer_science_authoring import aqa_cs_difficulty_candidate
    from Backend.Core.model_review import _verified_source_workload

    bank = build_topic_question_bank(load_syllabus(), topic_id="4.10", seed=26094611)
    question = bank.questions[0]
    part = question.parts[3]
    candidate = aqa_cs_difficulty_candidate(
        question.model_dump(mode="json"), part.model_dump(mode="json")
    )
    workload = _verified_source_workload(candidate)
    assert workload is not None
    assert (workload.operation, workload.band, workload.marks) == ("analyse", "low", 2)
    solution, _ = _solve_and_reconcile_part(
        OfflineClient(), part, _part_solver_projection(question, part)
    )
    assert solution.steps == workload.steps
    session = int(match_required(r"session (\d+)", part.prompt).group(1))
    assert (
        f"DELETE FROM BOOKING WHERE SessionID = {session} AND Attended = FALSE"
        in solution.answer
    )


def test_database_bank_erd_requires_two_verified_cardinalities() -> None:
    from cspapergen.ollama_client import (
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    from Backend.Core.computer_science_authoring import aqa_cs_difficulty_candidate
    from Backend.Core.model_review import (
        _public_task_operation_evidence,
        _verified_source_workload,
    )

    bank = build_topic_question_bank(load_syllabus(), topic_id="4.10", seed=26094611)
    question = bank.questions[1]
    assert "(1001, 12), (1001, 17) and (1002, 12)" in question.stem
    assert "single-value fields" in question.stem
    part = question.parts[0]
    candidate = aqa_cs_difficulty_candidate(
        question.model_dump(mode="json"), part.model_dump(mode="json")
    )
    workload = _verified_source_workload(candidate)
    assert workload is not None
    assert (workload.operation, workload.marks) == ("represent", 2)
    assert _public_task_operation_evidence(
        candidate, workload=workload
    ).verified_operations == ["represent", "apply"]
    solution, _ = _solve_and_reconcile_part(
        OfflineClient(), part, _part_solver_projection(question, part)
    )
    assert solution.steps == workload.steps
    assert solution.answer == "MEMBER 1..1 — 0..* BOOKING 0..* — 1..1 SESSION"
    assert "minimum and maximum" in part.prompt
    assert "before anyone books" in question.stem
    assert all("connecting line" in point for point in part.marking.points)
    assert "retaining the value at booking time" in question.parts[3].marking.points[0]
    assert "extra storage" in question.parts[3].marking.points[1]

    retry_part = question.parts[1]
    retry_item = aqa_cs_difficulty_candidate(
        question.model_dump(mode="json"), retry_part.model_dump(mode="json")
    )
    retry_workload = _verified_source_workload(retry_item)
    assert retry_workload is not None
    assert (retry_workload.operation, retry_workload.marks) == ("analyse", 2)
    retry, _ = _solve_and_reconcile_part(
        OfflineClient(), retry_part, _part_solver_projection(question, retry_part)
    )
    assert retry.steps == retry_workload.steps
    assert (
        "Member 1850 has made 3 successive booking attempts for session 97"
        in retry_part.prompt
    )
    assert (
        "All 3 attempts have key (1850, 97), so only one can be stored" in retry.answer
    )
    assert "attempt number in the composite key" in retry.answer


def test_database_bank_workshop_tasks_have_independent_answers() -> None:
    from cspapergen.ollama_client import (
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    from Backend.Core.computer_science_authoring import aqa_cs_difficulty_candidate
    from Backend.Core.model_review import _verified_source_workload

    bank = build_topic_question_bank(load_syllabus(), topic_id="4.10", seed=26094611)
    question = bank.questions[2]
    length = int(
        match_required(r"up to (\d+) characters", question.parts[1].prompt).group(1)
    )
    for part, fragment in zip(
        question.parts,
        ("REGISTRATION_LINE", f"VARCHAR({length})", "overwrites"),
        strict=True,
    ):
        candidate = aqa_cs_difficulty_candidate(
            question.model_dump(mode="json"), part.model_dump(mode="json")
        )
        workload = _verified_source_workload(candidate)
        assert workload is not None
        assert (workload.operation, workload.marks) == (part.task_operation, part.marks)
        solution, _ = _solve_and_reconcile_part(
            OfflineClient(), part, _part_solver_projection(question, part)
        )
        assert fragment in solution.answer
        assert solution.steps == workload.steps


def test_database_question_has_exact_command_and_mark_coverage() -> None:
    blueprint = build_paper2_blueprint(load_syllabus(), seed=26080116)
    question = blueprint.questions[5]

    assert [part.marks for part in question.parts] == [1, 1, 2, 6, 2]
    assert question.stimulus is not None
    assert "fitness centre" in question.stem
    assert all(
        name in question.stimulus.code for name in ("MEMBER", "SESSION", "BOOKING")
    )
    assert all(len(line) <= 58 for line in question.stimulus.code.splitlines())
    prompts = " ".join(part.prompt for part in question.parts).upper()
    assert all(
        command in prompts for command in ("SELECT", "INSERT", "UPDATE", "DELETE")
    )
    assert "ERROR" in prompts
    assert all(part.marking.points for part in question.parts)
    assert [part.assessment_objectives for part in question.parts] == [
        {"AO2": 1},
        {"AO2": 1},
        {"AO3": 2},
        {"AO2": 4, "AO3": 2},
        {"AO2": 2},
    ]


def test_boolean_questions_use_exam_notation_instead_of_programming_punctuation() -> (
    None
):
    blueprint = build_paper2_blueprint(load_syllabus(), seed=26080116)
    boolean_questions = (blueprint.questions[8], blueprint.questions[12])

    for question in boolean_questions:
        assert question.stimulus is not None
        visible_notation = " ".join(
            [question.stimulus.code, *(part.prompt for part in question.parts)]
        )
        assert not any(token in visible_notation for token in ("A.B", "A.C", ").("))
        assert any(
            symbol in visible_notation for symbol in ("·", "+", "⊕", "⊼", "⊽", "̅")
        )


@pytest.mark.parametrize("seed,store", [(2, False), (26080116, True)])
def test_stored_program_question_has_exact_command_and_mark_coverage(
    seed, store
) -> None:
    blueprint = build_paper2_blueprint(load_syllabus(), seed=seed)
    question = blueprint.questions[6]

    assert [part.marks for part in question.parts] == [2, 6, 1, 1]
    if store:
        assert "STORE instruction copies the accumulator value" in question.stem
        assert "fetches, decodes and executes STORE" in question.parts[1].prompt
        assert "both memory transfers" in question.parts[1].prompt
        assert "write signal" in question.parts[1].marking.points[-1]
    else:
        assert question.parts[1].prompt.startswith("Describe how one instruction")
        assert "Cover all three stages" in question.parts[1].prompt
        assert "program counter is advanced" in question.parts[1].prompt
    from cspapergen.ollama_client import _uses_review_only_generation

    assert _uses_review_only_generation(question)
    cycle_guidance = " ".join(question.parts[1].marking.points).casefold()
    assert all(
        bus in cycle_guidance for bus in ("address bus", "data bus", "control bus")
    )
    assert len(question.parts[1].marking.points) == 6
    assert question.parts[2].prompt.startswith("State the role")
    assert question.parts[3].prompt.startswith("State one benefit")


def test_paper2_ipv4_preserves_all_six_named_networking_approaches() -> None:
    from cspapergen.ollama_client import _uses_review_only_generation

    blueprint = build_paper2_blueprint(load_syllabus(), seed=1602249284)
    question = blueprint.questions[7]
    part = question.parts[0]
    assert _uses_review_only_generation(question)
    assert part.marks == 12
    assert "purpose and one operating mechanism of each" in part.prompt
    assert all(
        term in part.prompt
        for term in (
            "private addressing",
            "network address translation (NAT)",
            "DHCP",
            "IPv6",
            "subnetting",
            "firewalls",
        )
    )
    assert len(part.marking.points) == 12
    assert "1 mark for its purpose" in part.marking.accept[0]
    assert "1 mark independently for an operating mechanism" in part.marking.accept[0]
    assert "at most 1 mark" in part.marking.accept[1]
    assert any("as packet filtering" in rule for rule in part.marking.reject)


def test_circular_dequeue_workload_keeps_the_four_mark_tariff(monkeypatch) -> None:
    from types import SimpleNamespace

    from cspapergen.ollama_client import (
        _difficulty_candidate,
        _part_demand_item,
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    from Backend.Core import model_review
    from Backend.Core.reference_demand import build_item_demand_target, profile_for

    bank = build_topic_question_bank(load_syllabus(), topic_id="4.2", seed=26098010)
    question = bank.questions[0]
    part = question.parts[0]
    client = SimpleNamespace(compact_local_ollama=True)
    solution, _ = _solve_and_reconcile_part(
        client, part, _part_solver_projection(question, part)
    )
    target = build_item_demand_target(
        _part_demand_item(question, part),
        profile_for("aqa/computer-science", "bank-4.2"),
    )
    candidate = _difficulty_candidate(question, part)
    replies = iter(
        [
            {"verdict": "pass", "failed_checks": []},
            {"verdict": "reject", "failed_checks": ["scaffolding"]},
        ]
    )

    def respond(_client, request):
        assert question.stem in request.prompt
        assert part.prompt in request.prompt
        assert all(step in request.prompt for step in solution.steps)
        return next(replies)

    monkeypatch.setattr(model_review, "request_json", respond)
    inputs: DifficultyRequest = {
        "item_id": "question-1-1",
        "subject": "AQA A-level Computer Science",
        "target": target,
        "candidate": candidate,
        "specification": {},
        "canonical_solution": solution,
    }
    result = model_review.require_difficulty_review(client, **inputs)
    assert result.approved and result.reasoning_steps == 4
    assert result.estimated_minutes == 6.0
    model_review.validate_saved_difficulty_evidence(
        result.model_dump(), target, item_id=inputs["item_id"], candidate=candidate
    )
    with pytest.raises(ValueError, match="verified workload"):
        model_review.require_difficulty_review(client, **inputs)


def test_circular_dequeue_uses_independent_public_contract_and_checks_credit() -> None:
    from cspapergen.ollama_client import (
        _difficulty_candidate,
        _part_solver_item,
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    from Backend.Core.independent_solver import IndependentSolver
    from Backend.Core.model_review import _public_task_operation_evidence

    bank = build_topic_question_bank(load_syllabus(), topic_id="4.2", seed=674489137)
    question = bank.questions[0]
    part = question.parts[0]

    class NoModel:
        def generate_json(self, _prompt):
            pytest.fail("the supported dequeue task must not cost a model inference")

    projection = _part_solver_projection(question, part)
    solution, _ = _solve_and_reconcile_part(NoModel(), part, projection)
    assert solution.verified_scope == "aqa-circular-array-dequeue-v1"
    assert "Save the array entry addressed by front" in solution.answer
    assert "Decrement count" in solution.answer
    assert "rear" not in solution.answer

    bad_marking = part.marking.model_copy(
        update={
            "points": [
                point.replace("front index", "rear index")
                for point in part.marking.points
            ]
        }
    )
    bad_part = part.model_copy(update={"marking": bad_marking})
    with pytest.raises(ValueError, match="queue credit disagrees"):
        _solve_and_reconcile_part(NoModel(), bad_part, projection)

    reuse = question.parts[1]
    reuse_solution, _ = _solve_and_reconcile_part(
        NoModel(), reuse, _part_solver_projection(question, reuse)
    )
    assert reuse_solution.verified_scope == "aqa-circular-array-reuse-v1"
    assert "reuse those entries" in reuse_solution.answer
    assert "false overflow" in reuse_solution.answer
    assert _public_task_operation_evidence(
        _difficulty_candidate(question, reuse)
    ).verified_operations == ["explain"]

    changed = question.model_copy(update={"stem": "This queue uses a linked list."})
    assert (
        IndependentSolver().solve_if_deterministic(_part_solver_item(changed, part), [])
        is None
    )
    assert _public_task_operation_evidence(
        _difficulty_candidate(question, part)
    ).verified_operations == ["describe"]
    assert (
        _public_task_operation_evidence(
            _difficulty_candidate(changed, part)
        ).verified_operations
        == []
    )


def test_circular_reuse_demand_counts_verified_causal_reasoning() -> None:
    from cspapergen.ollama_client import (
        _difficulty_candidate,
        _difficulty_solution,
        _part_demand_item,
        _part_solver_projection,
        _solve_and_reconcile_part,
        build_item_demand_target,
        profile_for,
    )

    from Backend.Core.model_review import (
        DifficultyReviewResult,
        require_difficulty_review,
        validate_saved_difficulty_evidence,
    )

    syllabus = load_syllabus()
    bank = build_topic_question_bank(syllabus, topic_id="4.2", seed=674489137)
    question = bank.questions[0]
    part = question.parts[1]
    target = build_item_demand_target(
        _part_demand_item(question, part),
        profile_for("aqa/computer-science", "bank-4.2"),
    )

    class Reviewer:
        compact_local_ollama = True

        def __init__(self) -> None:
            self.response = DifficultyReviewResult(
                approved=True,
                estimated_demand="low",
                reasoning_steps=0,
                tariff_fit=True,
                command_word_fit=True,
                context_fit=True,
                profile_fit=True,
                estimated_minutes=(
                    target.expected_minutes_min + target.expected_minutes_max
                )
                / 2,
            ).model_dump(
                mode="json",
                exclude={
                    "public_task_operation_evidence",
                    "candidate_content_identity",
                },
            )

        def generate_json(self, prompt):
            assert "Check the difficulty" in prompt
            assert '"estimated_minutes":0' not in prompt
            assert "positive number of minutes" in prompt
            return self.response

    client = Reviewer()
    projection = _part_solver_projection(question, part)
    solution, _ = _solve_and_reconcile_part(client, part, projection)
    candidate = _difficulty_candidate(question, part)
    arguments: DifficultyRequest = {
        "item_id": "question-1-2",
        "subject": "AQA A-level Computer Science",
        "target": target,
        "candidate": candidate,
        "specification": syllabus.get_topic(question.topic_id),
        "canonical_solution": _difficulty_solution(solution),
    }

    result = require_difficulty_review(client, **arguments)
    assert result.reasoning_steps == result.independent_solution_steps == 2
    receipt = result.model_dump(mode="json")
    saved: SavedDifficulty = {
        "target": target,
        "candidate": candidate,
        "item_id": "question-1-2",
    }
    validate_saved_difficulty_evidence(receipt, **saved)
    validate_saved_difficulty_evidence(
        receipt,
        target=saved["target"],
        item_id=saved["item_id"],
        candidate=saved["candidate"].model_dump(mode="json"),
    )
    with pytest.raises(ValueError, match="verified reasoning"):
        validate_saved_difficulty_evidence({**receipt, "reasoning_steps": 1}, **saved)

    with pytest.raises(ValueError, match="verified reasoning"):
        invalid_request = arguments.copy()
        invalid_request["canonical_solution"] = {
            **_difficulty_solution(solution),
            "steps": ["An unsupported shortcut."],
        }
        require_difficulty_review(client, **invalid_request)

    client.response = {**client.response, "reasoning_range_fit": False}
    with pytest.raises(ValueError, match="reasoning range check failed"):
        require_difficulty_review(client, **arguments)


def test_truth_table_question_has_row_specific_marking() -> None:
    blueprint = build_paper2_blueprint(load_syllabus(), seed=26080116)
    question = blueprint.questions[8]

    assert [part.marks for part in question.parts] == [4, 2, 1]
    assert "(A · B) + C" in question.parts[0].prompt
    assert question.stimulus is not None
    assert question.stimulus.rows == [
        ["0", "1", "0", ""],
        ["0", "1", "1", ""],
        ["1", "0", "0", ""],
        ["1", "1", "0", ""],
    ]
    assert question.parts[0].marking.points[:4] == [
        "Row 1: X = 0;",
        "Row 2: X = 1;",
        "Row 3: X = 0;",
        "Row 4: X = 1;",
    ]
    assert "1 mark for A and B" in question.parts[1].marking.points[0]
    assert question.parts[2].prompt.startswith("Explain one reason")
    expression = question.parts[0].prompt
    assert not any(word in expression for word in (" AND ", " OR ", " NOT ", " XOR "))
    assert any(symbol in expression for symbol in ("·", "+", "⊕", "¬"))


def test_paper_two_question_eleven_is_unmistakably_functional() -> None:
    blueprint = build_paper2_blueprint(load_syllabus(), seed=26080116)
    question = blueprint.questions[10]

    assert question.topic_id == "4.12"
    assert question.stimulus is not None
    functional_content = " ".join(
        [question.title, question.stem, question.stimulus.code]
        + [part.prompt for part in question.parts]
        + [point for part in question.parts for point in part.marking.points]
    ).casefold()
    assert "pattern matching" in functional_content
    assert "immutable" in functional_content
    assert "pure function" in functional_content


def test_sound_calculation_scheme_includes_the_canonical_final_answer() -> None:
    blueprint = build_paper2_blueprint(load_syllabus(), seed=26080116)
    part = blueprint.questions[1].parts[0]

    assert any(
        "mib" in point.casefold() and "=" in point for point in part.marking.points
    )


def test_contextual_compression_scheme_names_the_scenario_consequence() -> None:
    blueprint = build_paper2_blueprint(load_syllabus(), seed=26080116)
    question = blueprint.questions[9]
    scenario = question.stem.casefold()
    guidance = " ".join(question.parts[1].marking.points).casefold()

    assert any(
        term in guidance
        for term in ("diagnos", "executable", "backup", "archive", "financial")
    )
    assert any(term in scenario for term in ("medical", "software", "financial"))


def test_repetitive_examiner_guidance_is_not_attached_to_every_part() -> None:
    blueprint = build_paper2_blueprint(load_syllabus(), seed=26080116)
    repeated = (
        "credit precise technical terminology",
        "do not award the same technical point twice",
        "apply the guidance specifically",
    )

    assert not any(
        phrase in point.casefold()
        for question in blueprint.questions
        for part in question.parts
        for point in part.marking.points
        for phrase in repeated
    )


def test_generated_part_with_new_quantity_keeps_verified_prompt() -> None:
    syllabus = load_syllabus()
    blueprint, _ = build_paper1_blueprint(syllabus, seed=26080115)
    question = blueprint.questions[3]
    original_part = question.parts[0]

    merged = _merge_question(
        question,
        {
            "stem": "A benchmark compares 10 alternative implementations.",
            "parts": [
                {
                    "label": original_part.label,
                    "prompt": f"{original_part.prompt} Repeat the trial 10 times.",
                    "marking_points": ["Replace verified credit"],
                    "accept": ["Unverified alternative"],
                    "reject": ["Verified answer"],
                }
            ],
        },
    )

    assert merged.stem == question.stem
    assert merged.parts[0].prompt == original_part.prompt
    assert merged.parts[0].marking == original_part.marking
    assert merged.parts[0].marking is not original_part.marking


def test_numeric_heavy_multipart_prompt_requests_only_a_new_scenario() -> None:
    syllabus = load_syllabus()
    blueprint = build_paper1_blueprint(syllabus, seed=7)[0]
    question = blueprint.questions[0]
    question.stem = "An archive compares records stored in a list and a hash table."
    topic = syllabus.get_topic(question.topic_id)

    prompt = _prompt(question, topic.title, "notes", blueprint)

    assert '"parts": []' in prompt
    assert "Do not repeat, rewrite or answer the parts" in prompt

    paper_one = build_paper1_blueprint(syllabus, seed=26080115)[0]
    finite_state = paper_one.questions[5]
    from cspapergen.ollama_client import _uses_review_only_generation

    assert _uses_review_only_generation(finite_state)

    optical = build_paper2_blueprint(syllabus, seed=7).questions[2]
    optical_prompt = _prompt(
        optical,
        syllabus.get_topic(optical.topic_id).title,
        "notes",
        blueprint,
    )
    assert (
        f"Immutable assessment focus: {optical.title} "
        f"({optical.style_id})" in optical_prompt
    )
    assert "Do not substitute another subtopic" in optical_prompt


def test_source_coupled_graph_uses_explicit_fixed_review() -> None:
    syllabus = load_syllabus()
    full_blueprint = build_paper1_blueprint(syllabus, seed=26080115)[0]
    question = full_blueprint.questions[2]
    blueprint = full_blueprint.model_copy(update={"questions": [question]})

    class ScenarioClient:
        supports_parallel_generation = False

        def __init__(self) -> None:
            self.authoring_calls = 0

        def generate_json(self, prompt: str) -> dict[str, object]:
            if "second-pass UK A-level assessment editor" in prompt:
                return {
                    "approved": True,
                    "factual_issues": [],
                    "marking_issues": [],
                    "source_issues": [],
                    "difficulty_issues": [],
                    "ambiguity_issues": [],
                }
            self.authoring_calls += 1
            return {
                "stem": (
                    "A rescue coordination service stores route connections as an "
                    "adjacency list and searches them recursively."
                ),
                "parts": [],
            }

    client = ScenarioClient()
    generated = improve_questions_with_ollama(
        client,
        blueprint,
        syllabus,
    )

    assert generated.questions[0].parts == question.parts
    assert generated.questions[0].stem == question.stem
    assert client.authoring_calls == 0
    assert generated.questions[0].provenance == "reviewed-fixed"


def test_scenario_only_generation_restores_immutable_stem_numbers() -> None:
    syllabus = load_syllabus()
    full_blueprint = build_paper1_blueprint(syllabus, seed=26080115)[0]
    question = full_blueprint.questions[5]
    blueprint = full_blueprint.model_copy(update={"questions": [question]})

    class ScenarioClient:
        supports_parallel_generation = False

        def generate_json(self, prompt: str) -> dict[str, object]:
            if "second-pass UK A-level assessment editor" in prompt:
                return {
                    "approved": True,
                    "factual_issues": [],
                    "marking_issues": [],
                    "source_issues": [],
                    "difficulty_issues": [],
                    "ambiguity_issues": [],
                }
            return {
                "stem": "A museum validates compact binary access codes.",
                "parts": [],
            }

    generated = improve_questions_with_ollama(
        ScenarioClient(),
        blueprint,
        syllabus,
    ).questions[0]

    assert generated.stem == question.stem


@pytest.mark.parametrize("seed", [1602249284, 1944702356, 12, 31, 83, 942])
def test_paper2_later_fixed_tasks_reconcile_against_public_inputs(seed):
    from cspapergen.ollama_client import (
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    paper = build_paper2_blueprint(load_syllabus(), seed=seed)

    class NoModel:
        def generate_json(self, _prompt):
            pytest.fail("the fixed source tasks can be independently solved in code")

    for index in (7, 9, 10, 11, 12, 13):
        question = paper.questions[index]
        for part in question.parts:
            projection = _part_solver_projection(question, part)
            solution, _ = _solve_and_reconcile_part(NoModel(), part, projection)
            assert solution.solution_source == "deterministic-candidate-inputs"
            changed = part.marking.model_copy(
                update={"points": ["An incorrect answer.", *part.marking.points[1:]]}
            )
            with pytest.raises(ValueError):
                _solve_and_reconcile_part(
                    NoModel(), part.model_copy(update={"marking": changed}), projection
                )


def test_question_builders_deliver_every_advertised_total() -> None:
    for style in QUESTION_STYLES:
        for total in style.totals:
            question = build_question(style, 1, total, random.Random(7))
            assert question.total_marks == total, style.id


def test_bank_rejects_oversized_mark_scheme_part_before_printing(tmp_path) -> None:
    from cspapergen.render_pdf import render_mark_scheme

    paper = build_topic_question_bank(load_syllabus(), topic_id="4.2", seed=3)
    paper.questions[0].parts[0].marking.points = ["A long explanation. " * 300]
    with pytest.raises(ValueError, match="marking guidance exceeds a page"):
        render_mark_scheme(paper, tmp_path / "scheme.pdf")


def test_client_server_credit_requires_two_applied_comparisons():
    paper = build_paper2_blueprint(load_syllabus(), seed=26080109)
    question = next(q for q in paper.questions if q.style_id == "client_server_short")
    assert "revoke access" in question.stem and "recover shared files" in question.stem
    part = question.parts[0]
    assert "Compare both tasks" in part.prompt
    knowledge, access, recovery = part.marking.points
    assert knowledge.startswith("AO1 (1 mark)")
    assert all(p.startswith("AO2 (1 mark)") and "peer" in p for p in (access, recovery))
    assert "account" in access and "restore" in recovery


def test_paper_two_pattern_matching_credits_both_steps_without_requiring_a_list():
    paper = build_paper2_blueprint(load_syllabus(), seed=26080109)
    part = paper.questions[10].parts[2]
    assert part.marks == 2
    assert "pattern matching" in part.prompt
    assert len(part.marking.points) == 2
    assert "factorial are optional" in part.marking.accept[1]
    assert "must" not in " ".join(part.marking.accept)


def test_software_contrast_marks_an_incomplete_answer():
    question = build_paper2_blueprint(load_syllabus(), seed=26080109).questions[0]
    part = question.parts[1]
    assert part.marks == 2
    assert "1 mark for one correct purpose" in part.marking.accept[0]
    assert "2 marks for contrasting both" in part.marking.accept[0]
    assert "Cap at 1 mark" in part.marking.reject[0]


@pytest.mark.parametrize("seed", [26080110, 26094610])
def test_tree_capacity_depends_on_the_printed_left_descent(seed):
    from cspapergen.ollama_client import (
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    bank = build_topic_question_bank(load_syllabus(), topic_id="4.2", seed=seed)
    question = bank.questions[2]
    part = question.parts[2]
    solution, _ = _solve_and_reconcile_part(
        OfflineClient(), part, _part_solver_projection(question, part)
    )
    links = dict(re.findall(r"Node (\d+): left=(\d+)", question.stimulus.code))
    root = question.stimulus.code.splitlines()[0].split()[-1]
    assert f"{root}, {links[root]}, {links[links[root]]}" in solution.answer
    assert "capacity is 3" in solution.answer


def test_functional_bank_refund_uses_its_own_signed_input():
    from cspapergen.ollama_client import (
        _part_solver_projection,
        _solve_and_reconcile_part,
    )

    paper = build_topic_question_bank(load_syllabus(), topic_id="4.12", seed=26080112)
    question = paper.questions[1]
    part = question.parts[2]
    assert "transaction list [8, -2, 3]" in part.prompt
    answer, _ = _solve_and_reconcile_part(
        OfflineClient(), part, _part_solver_projection(question, part)
    )
    assert "net receipts" in answer.answer
    assert "gives 9" in answer.steps[0]


def test_bank_questions_expose_all_required_credit():
    def bank(topic):
        return build_topic_question_bank(load_syllabus(), topic_id=topic, seed=26080110)

    tree = bank("4.2").questions[2]
    assert "number of parents" in tree.parts[0].prompt
    assert "maximum number of children" in tree.parts[0].prompt
    assert "minimum stack capacity" in tree.parts[2].prompt
    assert "identifying the nodes" in tree.parts[2].prompt
    sql = bank("4.10").questions[0]
    assert "WHERE BOOKING.SessionID" in sql.parts[3].prompt
    guidance = " ".join(sql.parts[0].marking.accept)
    assert "COUNT(B.MemberID)" in guidance and "COUNT(B.SessionID)" in guidance
    distribution = bank("4.12").questions[2].parts[1]
    assert "two distinct ways" in distribution.prompt
    assert len(distribution.marking.points) == distribution.marks == 3
    assert "filtering different partitions" in distribution.marking.accept[1]
    recursion = bank("4.12").questions[1].parts[1]
    assert "x + total (x:xs)" in recursion.prompt
    assert "base case cannot be reached" in recursion.marking.points[-1]
    fold = bank("4.12").questions[1].parts[3]
    assert "Deduce" in fold.prompt and "fold (+) k" in fold.prompt
    assert fold.marking.points[0].startswith("total [")


@pytest.mark.parametrize("seed, combined", [(26080100, False), (26080103, True)])
def test_search_explanations_require_one_reason_per_algorithm(seed, combined):
    from cspapergen.ollama_client import _difficulty_candidate, _part_demand_item

    from Backend.Core.model_review import _verified_source_workload
    from Backend.Core.reference_demand import build_item_demand_target, profile_for

    paper, _ = build_paper1_blueprint(load_syllabus(), seed=seed)
    question = paper.questions[0]
    parts = question.parts[3:4] if combined else question.parts[3:5]
    profile = profile_for("aqa/computer-science", "1")
    assert sum(part.marks for part in parts) == 2
    for part in parts:
        item = _part_demand_item(question, part)
        target = build_item_demand_target(item, profile)
        workload = _verified_source_workload(_difficulty_candidate(question, part))
        assert workload is not None
        assert (
            target.demand_band == workload.band == ("standard" if combined else "low")
        )
        assert target.minimum_reasoning_steps == len(workload.steps) == part.marks
        assert target.maximum_reasoning_steps == 2
        assert (
            target.expected_minutes_min
            <= workload.minutes
            <= target.expected_minutes_max
        )


def test_search_comparison_calibration_is_specific_to_the_paired_task():
    from cspapergen.ollama_client import _part_demand_item

    from Backend.Core.reference_demand import build_item_demand_target, profile_for

    paper, _ = build_paper1_blueprint(load_syllabus(), seed=26080103)
    question = paper.questions[0]
    item = _part_demand_item(question, question.parts[3])
    profile = profile_for("aqa/computer-science", "1")
    target = build_item_demand_target(item, profile)
    assert target.requires_shortcut_resistance
    assert target.maximum_scaffolding == "limited"
    single = dict(item, prompt="Explain why binary search requires ordered data.")
    assert build_item_demand_target(single, profile).demand_band == "low"
    higher = dict(item, intended_demand="high")
    assert build_item_demand_target(higher, profile).demand_band == "high"
