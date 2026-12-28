"""Check that printed computing tasks retain their exact inputs and credit."""

import pytest

from Backend.Core.subjects import computer_science_contracts as cs
from Backend.Core.subjects import sql_contracts as sql


@pytest.mark.parametrize(
    ("path", "replacement", "error"),
    [
        ("tables.0.columns.1.name", "MEMBERID", "column names must be unique"),
        ("tables.0.primary_key", ["Number"], "must use declared columns"),
        ("tables.1.name", "member", "table names must be unique"),
        ("tables.0.columns.0.primary_key", False, "metadata is inconsistent"),
        ("tables.0.columns.0.nullable", True, "cannot be nullable"),
        ("tables.2.columns.0.foreign_key", "MEMBER", "must name table.column"),
        (
            "tables.2.columns.0.foreign_key",
            "MEMBER.Email",
            "must reference a declared key",
        ),
        ("joins.0.left_table", "Missing", "unknown table"),
        ("joins.0.right_column", "Missing", "unknown column"),
        ("joins.0.right_column", "BookedAt", "candidate-visible foreign key"),
        ("intents", {}, "non-empty part labels"),
        ("intents.2.group_field", "Activity", "must name table.column"),
        ("intents.3.target_table", "Missing", "unknown table"),
        ("intents.3.target_table", "SESSION", "three MEMBER columns"),
        ("intents.3.values.MemberID.value", "1900", "requires an integer"),
        ("intents.3.values.FullName.value", 1900, "requires a string"),
    ],
)
def test_sql_declaration_requires_coherent_keys_and_typed_intents(
    path, replacement, error
):
    source = sql.fitness_centre_sql_contract().model_dump()
    target = source
    *parents, field = path.split(".")
    for name in parents:
        target = target[int(name)] if isinstance(target, list) else target[name]
    target[field] = replacement
    with pytest.raises(ValueError, match=error):
        sql.SQLSourceContract.model_validate(source)


def test_insert_cannot_leave_an_additional_target_column_unbound():
    source = sql.fitness_centre_sql_contract().model_dump()
    source["tables"][0]["columns"].append({"name": "Phone", "nullable": True})
    with pytest.raises(ValueError, match="bind every target column"):
        sql.SQLSourceContract.model_validate(source)


@pytest.mark.parametrize(
    ("columns", "rows", "table", "error"),
    [
        (["Email", "EMAIL"], [["a", "b"]], "MEMBER", "columns must be unique"),
        (["MemberID", "Email"], [[1]], "MEMBER", "match their visible columns"),
        (["MemberID"], [[1]], "Unknown", "unknown table"),
        (["Email"], [["x"]], "BOOKING", "unknown columns"),
        (["MemberID"], [[1]], "MEMBER", "sample tables must be unique"),
    ],
)
def test_printed_samples_have_one_rectangular_view_of_each_declared_table(
    columns, rows, table, error
):
    source = sql.fitness_centre_sql_contract().model_dump()
    sample = dict(columns=columns, rows=rows, table=table)
    source["sample_tables"] = [sample]
    if error == "sample tables must be unique":
        source["sample_tables"].append({**sample, "table": table.lower()})
    with pytest.raises(ValueError, match=error):
        sql.SQLSourceContract.model_validate(source)


def test_prompt_renderer_rejects_undeclared_group_even_before_source_validation():
    intent = sql.fitness_centre_sql_contract().intents["2"]
    with pytest.raises(ValueError, match="SELECT prompt"):
        sql.render_sql_intent_prompt(
            intent.model_copy(update={"group_field": "SESSION.Capacity"})
        )


SELECT = (
    "SELECT S.Activity, COUNT(*) FROM SESSION S JOIN BOOKING B ON "
    "S.SessionID = B.SessionID GROUP BY S.Activity "
    "HAVING COUNT(*) >= 5 ORDER BY COUNT(*) DESC"
)


@pytest.mark.parametrize(
    ("before", "after", "code"),
    [
        ("COUNT(*)", "COUNT *", "statement-shape"),
        (" = ", " <> ", "wrong-join"),
        (">= 5", "5", "wrong-threshold"),
        (">= 5", ">= '5'", "literal"),
        ("SESSION S", "ROOM S", "unknown-table"),
        ("BOOKING B", "BOOKING s", "duplicate-alias"),
        ("BOOKING B", "MEMBER B", "wrong-tables"),
        ("S.Activity", "S.Capacity", "projection"),
        ("S.Activity", "X.Activity", "unknown-alias"),
        ("S.Activity", "Fee", "unknown-column"),
        ("S.Activity", "SessionID", "ambiguous-column"),
    ],
)
def test_select_errors_identify_the_offending_clause(before, after, code):
    contract = sql.fitness_centre_sql_contract()
    assert sql.validate_sql_response(SELECT, [], contract, "2").passed
    result = sql.validate_sql_response(
        SELECT.replace(before, after, 1), [], contract, "2"
    )
    assert not result.passed
    assert [(finding.location, finding.code) for finding in result.findings] == [
        ("answer", code)
    ]


@pytest.mark.parametrize(
    ("answer", "code"),
    [
        (" ", "non-sql"),
        ("INSERT INTO", "incomplete-input"),
        ("INSERT INTO MEMBER VALUES (MemberID)", "literal"),
        ("INSERT INTO MEMBER (MemberID Email) VALUES (1900)", "column-map"),
        ("INSERT INTO MEMBER VALUES 1900", "column-map"),
        ("INSERT INTO MEMBER VALUES (1900 'Amira Khan')", "column-map"),
    ],
)
def test_incomplete_insert_is_a_structured_finding(answer, code):
    result = sql.validate_sql_response(
        answer, [], sql.fitness_centre_sql_contract(), "3"
    )
    assert not result.passed
    assert result.findings[0].code == code


@pytest.mark.parametrize(
    ("point", "valid"),
    [
        (f"SQL: query: {SELECT}", False),
        (f"```\n{SELECT}\n```", True),
        (f"```sql\n{SELECT}", False),
        (f"SQL: ```{SELECT}", False),
        (f"Award for ```{SELECT}", False),
        ("Award for ```correct grouping", True),
        (f"```sql\nQuery: {SELECT}\n```", False),
        (f"```\nSQL: {SELECT}\n```", False),
        ("```\nAnswer: correct grouping\n```", True),
    ],
)
def test_marking_points_cannot_hide_an_ambiguous_statement(point, valid):
    result = sql.validate_sql_response(
        SELECT, ["Use both tables.", point], sql.fitness_centre_sql_contract(), "2"
    )
    assert result.passed is valid
    assert [finding.location for finding in result.findings] == (
        [] if valid else ["mark_points[2]"]
    )


def test_misspelled_insert_column_is_distinguished_from_a_missing_column():
    statement = "INSERT INTO MEMBER (MemberID, FullName, Mail) VALUES (1900, 'Amira Khan', 'amira@example.org')"
    result = sql.validate_sql_response(
        statement, [], sql.fitness_centre_sql_contract(), "3"
    )
    assert not result.passed
    assert result.findings[0].code == "unknown-column"
    assert "mail" in result.findings[0].message.lower()


def fsm_item(scope=cs.AQA_PAPER_ONE_FSM_TRANSITIONS_SCOPE):
    prompt, _, marks, _ = cs._AQA_PAPER_ONE_FSM_TASKS[scope]
    return dict(
        kind="finite_state_machine",
        context=cs.AQA_PARITY_STEMS[0],
        prompt=prompt,
        marks=marks,
        stimulus={
            "kind": "fsm",
            "headers": ["Current state", "Input 0", "Input 1"],
            "rows": [*cs.aqa_parity_table(0)[:2], ["S2", "", ""]],
        },
    )


def test_fsm_rejects_changes_to_evidence_or_counted_symbol():
    item = fsm_item()
    source = item["stimulus"]
    assert (
        cs._paper_one_fsm_solution(item)["verified_scope"]
        == cs.AQA_PAPER_ONE_FSM_TRANSITIONS_SCOPE
    )
    with pytest.raises(ValueError, match="printed diagram"):
        cs.aqa_paper_one_fsm_stimulus({**source, "accepting_states": ["S0"]})
    with pytest.raises(ValueError, match="validator rule"):
        cs._paper_one_fsm_solution({**item, "context": cs.AQA_PARITY_STEMS[1]})
    with pytest.raises(ValueError, match="unsupported printed"):
        cs._paper_one_fsm_solution({**item, "stimulus": {}})
    assert cs._paper_one_fsm_solution({**item, "marks": 99}) is None
    assert cs._paper_one_fsm_solution(fsm_item("aqa-paper1-fsm-odd-regex-v1")) is None


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (dict(context=None), "lacks the printed graph"),
        (dict(stimulus={"kind": "table"}), "unsupported printed graph"),
        (
            dict(
                context="An undirected graph has vertices A, B, C and A. Each listed edge joins two distinct vertices."
            ),
            "four distinct",
        ),
        (dict(prompt=cs._MATRIX_TASK + "A, B."), "unsupported printed graph"),
    ],
)
def test_matrix_requires_distinct_printed_vertices_and_a_complete_task(change, reason):
    item = dict(
        subject="AQA Computer Science",
        kind="data_structures_graph",
        context="An undirected graph has vertices A, B, C and D. Each listed edge joins two distinct vertices.",
        stimulus={"kind": "code", "code": "Edges: A-B, B-C, C-D"},
        prompt=cs._MATRIX_TASK + "A, B, C, D. Use 1 for an edge and 0 otherwise.",
    )
    with pytest.raises(ValueError, match=reason):
        cs.aqa_adjacency_matrix_rows({**item, **change})


def graph_task(prompt, marks=2):
    return dict(
        subject="AQA Computer Science",
        kind="recursive_graph_traversal",
        prompt=prompt,
        marks=marks,
        stimulus={
            "kind": "code",
            "code": "AL = {1:[2],2:[1,3],3:[2,4],4:[3,5],5:[4,6],6:[5]}\n"
            + cs._REACHABLE_SOURCE,
        },
    )


@pytest.mark.parametrize(
    ("source", "reason"),
    [
        ({"kind": "table"}, "lacks the printed adjacency list"),
        ({"kind": "code", "code": "AL = ["}, "malformed listing"),
        (
            {"kind": "code", "code": "AL = list()\ndef reachable(): pass"},
            "literal AL dictionary",
        ),
    ],
)
def test_graph_listing_requires_a_literal_mapping(source, reason):
    with pytest.raises(ValueError, match=reason):
        cs.aqa_graph_adjacency(source)


def test_recursive_trace_cannot_award_changes_for_target_only_call():
    item = graph_task(
        "Trace the call reachable(1, 1, set()). " + cs.PAPER_TRACE_INSTRUCTIONS
    )
    with pytest.raises(ValueError, match="response slots"):
        cs.aqa_recursive_trace(item)
    with pytest.raises(ValueError, match="non-target"):
        cs.aqa_recursive_trace({**item, "response_slots": list(cs._TRACE_SLOTS)})


def test_graph_explanations_vary_with_printed_listing_and_task():
    item = graph_task(cs._AQA_PAPER_ONE_BASE_TASK, 1)
    item["stimulus"]["code"] = item["stimulus"]["code"].replace(
        "current == target", "current != target"
    )
    with pytest.raises(ValueError, match="base case"):
        cs._paper_one_graph_explanation(item)
    assert cs._paper_one_graph_explanation({**item, "marks": 2}) is None
    assert not cs.aqa_paper_one_cycle_credit_matches(item, [])
    task = graph_task(cs._AQA_PAPER_ONE_CYCLE_TASK)
    assert not cs.aqa_paper_one_cycle_credit_matches(task, [])
    assert not cs.aqa_paper_one_cycle_credit_matches(
        task,
        [
            "One valid simple cycle, for example 1-1;",
            "A tree has no cycles, so this graph is not a tree;",
        ],
    )
    with pytest.raises(ValueError, match="no simple cycle"):
        cs._paper_one_graph_explanation(task)


def test_recursive_calls_require_the_listing_and_two_distinct_credit_statements():
    task = dict(
        kind="recursion", subject="AQA Computer Science", prompt=cs._CALL_TASK + "5."
    )
    with pytest.raises(ValueError, match="public inputs"):
        cs._paper_recursive_calls(task)
    task.update(response_slots=list(cs._CALL_SLOTS))
    with pytest.raises(ValueError, match="public inputs"):
        cs._paper_recursive_calls(task)
    with pytest.raises(ValueError, match="syntax"):
        cs._paper_recursive_calls(
            {**task, "stimulus": {"kind": "code", "code": "def value(:"}}
        )
    assert cs.aqa_published_recursive_calls([]) is None
    assert cs.aqa_published_recursive_calls(["value(4)", "value(3)"]) is None


def test_classification_relies_on_both_maintenance_notes_and_unique_blanks():
    source = cs.aqa_classification_public_stimulus(
        {
            "kind": "classification",
            "title": "Figure 1",
            "diagram": "Spreadsheet|Image editor",
            "lines": [
                "Category 2 includes Aster Backup, which makes recovery copies of files,",
                "and Lumen Scan, which detects and removes malware.",
            ],
        }
    )
    item = dict(
        kind="software_classification",
        prompt=cs._SOFTWARE_CLASSIFICATION_TASK,
        response_slots=["1", "2"],
        stimulus=source,
    )
    answers = cs._software_classification(item)["answer"]
    for slots in (["1"], ["1", "1"], ["2", "1"]):
        with pytest.raises(ValueError, match="classification source"):
            cs._software_classification({**item, "response_slots": slots})
    source["lines"].pop()
    with pytest.raises(ValueError, match="classification source"):
        cs._software_classification(item)
    assert not cs.aqa_software_classification_credit_matches(answers, None, [])
    closed = {key: [value] for key, value in answers.items()}
    point = "Blank 1: Application software, for the two user programs;"
    assert not cs.aqa_software_classification_credit_matches(
        answers, closed, [point, point]
    )


def tree_item():
    return dict(
        kind="data_structures_tree",
        prompt=cs._TREE_INORDER_TASK,
        context=cs._TREE_STEM,
        response_slots=[f"visit-{n}" for n in range(1, 8)],
        stimulus={
            "kind": "code",
            "code": "Root: 4\nNode 4: left=2, right=6\nNode 2: left=1, right=3\nNode 6: left=5, right=7\nAll other nodes have no children.",
        },
    )


@pytest.mark.parametrize(
    ("old", "new", "reason"),
    [
        ("Root: 4", "Root: unknown", "format"),
        ("left=2", "left=4", "cycle"),
        ("left=5", "left=1", "multiple parents"),
        ("right=7", "right=none", "seven reachable"),
    ],
)
def test_invalid_tree_cannot_be_traversed(old, new, reason):
    item = tree_item()
    item["stimulus"]["code"] = item["stimulus"]["code"].replace(old, new)
    with pytest.raises(ValueError, match=reason):
        cs._topic_tree_solution(item)


def test_tree_tasks_require_matching_response_format_and_left_descent():
    item = tree_item()
    answer = cs._topic_tree_solution(item)["answer"]
    assert list(answer.values()) == list("1234567")
    answer.pop("visit-7")
    assert not cs.aqa_tree_traversal_credit_matches(answer, [])
    with pytest.raises(ValueError, match="source"):
        cs._topic_tree_solution({**item, "context": "Another tree"})
    with pytest.raises(ValueError, match="visit positions"):
        cs._topic_tree_solution({**item, "response_slots": []})
    item["prompt"] = cs.AQA_TREE_STACK_TASK
    with pytest.raises(ValueError, match="written response"):
        cs._topic_tree_solution(item)
    item["response_slots"] = []
    item["stimulus"]["code"] = (
        item["stimulus"]["code"]
        .replace("left=1", "left=none")
        .replace("right=7", "right=7\nNode 7: left=1, right=none")
    )
    with pytest.raises(ValueError, match="stack capacity"):
        cs._topic_tree_solution(item)


def test_functional_sum_requires_the_printed_name_and_one_result_slot():
    item = dict(
        kind="fibonacci_recursion",
        context=cs._FUNCTIONAL_PAPER_STEM,
        prompt="State the value returned by sumPositive [3, -1, 0, 2].",
    )
    with pytest.raises(ValueError, match="exact printed list"):
        cs._paper2_functional_list(item)
    item["stimulus"] = {
        "kind": "code",
        "title": "Program 1",
        "code": "sumPositive [] = 0\nsumPositive (x:xs) =\n    (if x > 0 then x else 0) + sumPositive xs",
    }
    with pytest.raises(ValueError, match="one result slot"):
        cs._paper2_functional_list(item)
    item["response_slots"] = ["result"]
    assert cs._paper2_functional_list(item)["answer"] == {"result": "5"}
    item["prompt"] = item["prompt"].replace("sumPositive", "totalPositive")
    assert cs._paper2_functional_list(item) is None
    assert (
        cs.aqa_partial_application_points(
            "Given add a b = a + b, describe which of add 4 and add 5 6 is a partial application, and what the other expression returns."
        )
        is None
    )


def test_timing_limit_requires_the_matching_tariff():
    item = dict(
        kind="complexity",
        context=cs._AQA_PAPER_ONE_TIMING_STEM,
        prompt=cs._AQA_PAPER_ONE_TIMING_LIMIT,
        marks=1,
    )
    answer = cs.solve_computer_science_contract(item)
    assert answer["verified_scope"] == cs._AQA_PAPER_ONE_TIMING_LIMIT_SCOPE
    assert "single trial" in answer["answer"]
    assert cs.solve_computer_science_contract({**item, "marks": 2}) is None


def test_algorithm_tasks_do_not_guess_a_pass_count_for_unsupported_prompts():
    item = dict(
        kind="hash_search_sort",
        context=cs._ORIGINAL_ALGORITHMS_STEM,
        prompt="State the maximum number of passes needed to bubble-sort a list containing 14 items.",
        marks=1,
        response_slots=["passes"],
    )
    assert cs.solve_computer_science_contract(item)["answer"] == {"passes": "13"}
    assert cs.solve_computer_science_contract({**item, "marks": 2}) is None
    assert (
        cs.solve_computer_science_contract(
            {**item, "prompt": "State the number of swaps."}
        )
        is None
    )
    assert cs.solve_computer_science_contract({**item, "response_slots": []}) is None
    item.update(
        context=cs.AQA_PAPER_ONE_ALGORITHMS_STEM,
        prompt="Deduce how many bubble-sort passes contain a swap when restoring the list after the import. Each pass compares adjacent keys from left to right. Of the 14 records now in the list, exactly 14 have smaller keys than the new record.",
    )
    with pytest.raises(ValueError, match="smaller than itself"):
        cs.solve_computer_science_contract(item)


def test_structure_prompts_require_printed_constraints():
    with pytest.raises(ValueError, match="queue reversal constraint"):
        cs.solve_computer_science_contract(
            dict(kind="data_structures_choice", prompt=cs._QUEUE_REVERSE_TASK)
        )
    assert (
        cs.solve_computer_science_contract(
            dict(
                kind="data_structures_hash",
                context=cs.AQA_HASH_STEMS[0],
                prompt="Define a hash function.",
            )
        )
        is None
    )


@pytest.mark.parametrize(
    ("raw", "reason"),
    [
        (dict(kind="bitmap-bytes", width=3, height=3, depth=1), "bitmap source"),
        (
            dict(
                kind="sound-bytes",
                sample_rate=44101,
                sample_depth=1,
                duration=1,
                channels=2,
            ),
            "sound source",
        ),
        (
            dict(kind="boolean-evaluation", expression="A OR B", inputs=[{"A": 1}]),
            "every variable",
        ),
    ],
)
def test_typed_inputs_reject_incomplete_bytes_and_boolean_cases(raw, reason):
    with pytest.raises(ValueError, match=reason):
        cs.solve_computer_science_contract(
            {"authoring_context": {"cs_input_contract": raw}}
        )


def test_ocr_xor_preserves_both_cases_in_order():
    prompt = (
        "Calculate the output of Q = A XOR B for A = 0, B = 1 and for A = 1, B = 1."
    )
    raw = cs.ocr_boolean_inputs(prompt)
    result = cs.solve_computer_science_contract(
        {"authoring_context": {"cs_input_contract": raw}}
    )
    assert result["answer"] == {"case-1": "1", "case-2": "0"}
    assert cs.ocr_media_size_stem(raw) is None
    assert cs.ocr_binary_representation_stem(raw) is None
    assert cs.ocr_boolean_inputs(prompt.replace("XOR", "AND")) is None
