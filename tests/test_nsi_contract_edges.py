"""Admission boundaries for archived NSI exercises and their independent oracles."""

import json
from copy import deepcopy
from random import Random

import pytest

from Backend.Core.france import (
    allocation_case,
    channel_exercise,
    code_layout,
    content_authoring,
    database_audit_contract,
    database_audit_prose,
    database_binding,
    database_case_families,
    database_case_prose,
    database_construction_authoring,
    database_contract,
    database_depth_contract,
    database_prose,
    database_reconciliation_contract,
    database_reconciliation_prose,
    expression_stack,
    expression_synthesis,
    extended_pipeline,
    graph_layout,
    graph_resilience_contract,
    graph_resilience_prose,
    graph_route_trace_contract,
    graph_route_trace_prose,
    graph_tree_binding,
    graph_tree_contract,
    graph_tree_depth_contract,
    graph_tree_prose,
    graph_two_outage_contract,
    graph_two_outage_prose,
    mark_plan,
    nsi,
    pipeline,
)
from tests.test_nsi_pipeline import make_index

SEED = 270100


def test_greedy_assignment_succeeds_when_the_scarce_team_is_reserved_first():
    case = allocation_case.build_case(SEED)
    eligible = [
        (task, team)
        for task, domain, _priority in case["tasks"]
        for team, _name, active in case["teams"]
        if active and [team, domain] in case["skills"]
    ]
    assert allocation_case.glouton([10, 11, 12], eligible) is None
    order = [11, 10, 12]
    expected = [(11, 1), (10, 2), (12, 3)]
    assert allocation_case.glouton(order, eligible) == expected
    assert allocation_case.affecter(order, eligible) == expected


@pytest.mark.parametrize("seed", [False, -(2**63) - 1, 2**63])
def test_channel_exercise_requires_a_signed_integer_seed(seed):
    with pytest.raises(ValueError, match="64-bit"):
        channel_exercise.render_case(seed)


def test_graph_layout_refuses_ambiguous_policy_or_multiline_vertex_name():
    with pytest.raises(ValueError, match="booléen"):
        code_layout.code_layout(1)
    graph = nsi.NSIWeightedGraphMaterial(
        kind="weighted_graph",
        id="route",
        title="Plan des liaisons",
        nodes=("Gare\nNord", "Sud"),
        edges=(("Gare\nNord", "Sud", 1),),
        directed=False,
    )
    with pytest.raises(code_layout.CodeLayoutError, match="imprimable"):
        graph_layout.graph_layout(graph, False)


def test_exercise_content_must_use_the_preallocated_question_keys():
    plan = mark_plan.build_mark_plan(42, "1")
    raw = dict(
        id="1",
        title="Des données",
        context="Une équipe organise ses données.",
        topics=["structures-donnees"],
        materials=[],
        questions={},
    )
    with pytest.raises(content_authoring.ContentContractError, match="Questions"):
        content_authoring.assemble_exercise(plan, raw)


@pytest.mark.parametrize(
    "row", [["root", 1, None], ["root", 1, None, None, 2], ("root", 1, None, None)]
)
def test_postfix_compiler_requires_four_field_json_rows(row):
    with pytest.raises(ValueError, match="expression row"):
        expression_stack.compile_tree([row], "root")


def test_expression_search_discards_unbounded_reversed_subtraction():
    # The first otherwise suitable tree for this seed breaches the limit only
    # when subtraction is reversed. The next accepted tree must bound both.
    case = expression_synthesis.build_case(31567)
    expected = case["expected"]
    faulty = expected["reversed_subtraction"]
    assert faulty["answer"] != expected["states"][0]["answer"]
    for state in [*expected["states"], faulty]:
        assert max(map(abs, state["values"].values())) <= 10000
    assert expression_synthesis.verify_case(case)


def test_solution_listing_removes_only_the_function_docstring():
    source = database_case_prose._solution(_double_value)
    assert source == "```python\ndef _double_value(number):\n    return number * 2\n```"
    with pytest.raises(ValueError, match="function or class"):
        database_case_prose._solution(_SOLUTION_EXAMPLES["identity"])


def _double_value(number):
    """The private explanation
    spans more than one line.
    """
    return number * 2


_SOLUTION_EXAMPLES = {"identity": lambda value: value}


def test_non_json_candidate_cannot_be_confirmed():
    assert not database_case_prose.verify_candidate({"questions": set()}, SEED)


def test_unknown_database_tasks_and_cross_version_contracts_are_refused():
    basic = database_contract.build_database_contract(SEED)
    with pytest.raises(ValueError, match="Unknown database task"):
        database_binding.canonical_database_answer("2z", basic)
    depth = database_depth_contract.build_database_depth_contract(SEED)
    with pytest.raises(ValueError, match="Incompatible database contract"):
        database_prose.database_selection_schema(depth)
    with pytest.raises(ValueError, match="contract fields"):
        database_audit_contract.DatabaseAuditContract.from_dict(basic.to_dict())


def test_depth_example_must_distinguish_open_and_closed_counts():
    original = database_depth_contract.build_database_depth_contract(SEED).to_dict()
    rows = {name: table["rows"] for name, table in original["tables"].items()}
    for i, incident in enumerate(rows["incident"]):
        incident[-1] = "ouvert" if i < 3 else "clos"
    with pytest.raises(ValueError, match="not observable"):
        database_depth_contract._expected(rows)


@pytest.mark.parametrize(
    "contract", [database_audit_contract, database_reconciliation_contract]
)
def test_invalid_foreign_key_must_refer_to_an_absent_agent(contract):
    tables = deepcopy(contract._tables(SEED))
    tables["agent"]["rows"].append([999, "Alice", "Est"])
    with pytest.raises(ValueError, match=r"Foreign-key|foreign key"):
        contract._expected(tables)


@pytest.mark.parametrize(
    "contract", [database_audit_contract, database_reconciliation_contract]
)
def test_incident_update_must_change_the_initial_state(contract):
    tables = deepcopy(contract._tables(SEED))
    first = tables["incident"]["rows"][0]
    assert first[0] == 101 and first[3] == "ouvert"
    first[3] = "clos"
    with pytest.raises(ValueError, match="observable"):
        contract._expected(tables)


def test_stock_oracle_catches_textual_vs_numeric_chronology():
    public = database_case_families._source("stock", SEED)
    # SQLite's INTEGER affinity orders these as 2, 10. A Python string comparison
    # gives the opposite order even though the final stock balance still agrees.
    movements = public["tables"][1]["rows"]
    movements[0][2] = "2"
    movements[1][2] = "10"
    with pytest.raises(ValueError, match="Chronological"):
        database_case_families._evidence("stock", public)


@pytest.fixture
def graph_contract():
    return graph_tree_contract.build_graph_tree_contract(SEED, "1")


def test_graph_tree_parts_require_the_correct_version_and_complete_selection(
    graph_contract,
):
    with pytest.raises(ValueError, match="inconnue"):
        graph_tree_binding.canonical_answer("1z", {})
    with pytest.raises(ValueError, match="Partie"):
        graph_tree_prose.selection_schema("D")
    with pytest.raises(ValueError, match="Trois parties"):
        graph_tree_prose.render_graph_tree_candidate({}, graph_contract, [])
    incompatible = graph_tree_depth_contract.build_graph_tree_depth_contract(SEED)
    with pytest.raises(ValueError, match="incompatible"):
        graph_tree_prose.validate_selection(
            "B", {"questions": [{}, {}]}, {}, incompatible
        )


def _graph_draft(graph_contract):
    facts = graph_contract.to_dict()
    questions = []
    for key in facts["task_ids"]:
        result = facts["expected"][key]
        answer = graph_tree_binding.canonical_answer(key, result)
        questions.append(
            dict(
                id=key,
                contract_task_id=key,
                claimed_result=result,
                prompt="Donner le résultat.",
                answer=answer,
                marking=[{"criterion": answer}],
            )
        )
    return {"context": "Une équipe étudie les trajets.", "questions": questions}


@pytest.mark.parametrize(
    "field,reason",
    [
        ("materials", "verrouillés"),
        ("context", "incompatibles"),
        ("answer", "textuelles"),
        ("prompt", "textuelles"),
    ],
)
def test_graph_tree_binding_rejects_replaced_materials_or_invalid_prose(
    graph_contract, field, reason
):
    raw = _graph_draft(graph_contract)
    graph_tree_binding.bind_graph_tree_contract(raw, graph_contract)
    if field == "materials":
        raw["materials"] = [graph_contract.to_dict()["graph"]]
    elif field == "context":
        raw["context"] = "class Noeud: ..."
    else:
        raw["questions"][0][field] = []
    with pytest.raises(ValueError, match=reason):
        graph_tree_binding.bind_graph_tree_contract(raw, graph_contract)


def test_v34_rejects_another_valid_package_inside_a_matching_checkpoint(tmp_path):
    index = tmp_path / "references.sqlite"
    make_index(index)
    checkpoint = tmp_path / "first.json"
    extended_pipeline.generate(index_path=index, seed=SEED, checkpoint=checkpoint)
    other = extended_pipeline.generate(
        index_path=index, seed=SEED + 1, checkpoint=tmp_path / "other.json"
    )
    state = json.loads(checkpoint.read_text())
    state["package"] = other
    checkpoint.write_text(json.dumps(state))
    with pytest.raises(ValueError, match="another request"):
        extended_pipeline.generate(index_path=index, seed=SEED, checkpoint=checkpoint)
    with pytest.raises(ValueError, match="Malformed"):
        extended_pipeline.validate({})


def _selection(contract, scene):
    tasks = contract.to_dict()["task_ids"]
    return {
        "scene_id": scene,
        "question_forms": {task: f"{task}-q1" for task in tasks},
        "rubric_forms": {task: f"{task}-r1" for task in tasks},
    }


def test_construction_refuses_a_legacy_blueprint_without_the_new_tasks():
    contract = database_reconciliation_contract.build_database_reconciliation_contract(
        SEED
    )
    legacy = pipeline._tasks_for_seed_v24(SEED)[1]["question_blueprint"]
    with pytest.raises(ValueError, match="Construction blueprint"):
        database_construction_authoring.render_database_construction_candidate(
            contract, _selection(contract, "atelier"), legacy
        )


@pytest.mark.parametrize(
    ("version", "builder", "renderer", "criteria"),
    [
        (
            21,
            database_audit_contract.build_database_audit_contract,
            database_audit_prose.render_database_audit_candidate,
            database_audit_prose._CRITERIA,
        ),
        (
            24,
            database_reconciliation_contract.build_database_reconciliation_contract,
            database_reconciliation_prose.render_database_reconciliation_candidate,
            database_reconciliation_prose._CRITERIA,
        ),
    ],
)
def test_database_rubric_requires_a_criterion_for_each_quarter_mark(
    monkeypatch, version, builder, renderer, criteria
):
    contract = builder(SEED)
    selection = _selection(contract, "atelier")
    plans = pipeline._blueprint(f"fr-nsi-written-2027-v{version}", SEED)[1][
        "question_blueprint"
    ]
    raw = renderer(contract, selection, plans)
    assert raw["questions"][0]["marking"]
    monkeypatch.setitem(criteria, "2a", ())
    with pytest.raises(ValueError, match="cannot allocate quarter-points"):
        renderer(contract, selection, plans)


def test_resilience_rubric_cannot_lose_a_required_criterion(monkeypatch):
    contract = graph_resilience_contract.build_graph_resilience_contract(SEED)
    choice = _selection(contract, "service")
    specs = pipeline._tasks_for_seed_v20(SEED)[0]["question_blueprint"]
    render = graph_resilience_prose.render_graph_resilience_candidate
    assert render(contract, choice, specs)["questions"][0]["marking"]
    monkeypatch.setitem(graph_resilience_prose._CRITERIA, "1a", ())
    with pytest.raises(ValueError, match="credit disagree"):
        render(contract, choice, specs)


@pytest.mark.parametrize(
    ("version", "builder", "prose", "renderer"),
    [
        (
            22,
            graph_route_trace_contract.build_graph_route_trace_contract,
            graph_route_trace_prose,
            graph_route_trace_prose.render_graph_route_trace_candidate,
        ),
        (
            25,
            graph_two_outage_contract.build_graph_two_outage_contract,
            graph_two_outage_prose,
            graph_two_outage_prose.render_graph_two_outage_candidate,
        ),
    ],
)
def test_staged_route_credit_is_rechecked_after_replacing_the_marking(
    monkeypatch, version, builder, prose, renderer
):
    contract = builder(SEED)
    choice = _selection(contract, "service")
    specs = pipeline._blueprint(f"fr-nsi-written-2027-v{version}", SEED)[0][
        "question_blueprint"
    ]
    raw = renderer(contract, choice, specs)
    assert raw["questions"][6]["id"] == "1g"
    monkeypatch.setattr(prose, "_CRITERIA_1G", prose._CRITERIA_1G[:-1])
    with pytest.raises(ValueError, match="credit disagree"):
        renderer(contract, choice, specs)


def test_expression_retry_budget_survives_a_generator_that_omits_subtraction(
    monkeypatch,
):
    # Restrict just the set of generated operators. Every tree still goes
    # through recursive evaluation and the independent bottom-up check.
    attempts = []

    class AdditionOnly(Random):
        def choice(self, values):
            if values == ["+", "-", "*"]:
                return "+"
            return super().choice(values)

        def randrange(self, start, stop=None, step=1):
            if (start, stop) == (5, 8):
                attempts.append(len(attempts) + 1)
                assert len(attempts) <= 128
            return super().randrange(start, stop, step)

    monkeypatch.setattr(expression_synthesis, "Random", AdditionOnly)
    with pytest.raises(ValueError, match="No bounded"):
        expression_synthesis.build_case(SEED)
    assert len(attempts) == 128


def test_reconciliation_sql_catches_a_regression_to_counting_by_agent(monkeypatch):
    module = database_reconciliation_contract
    original = module._python_counts

    def both_count_by_agent(rows):
        by_agent, _by_category = original(rows)
        return by_agent, by_agent

    monkeypatch.setattr(module, "_python_counts", both_count_by_agent)
    with pytest.raises(ValueError, match="SQLite category counts disagree"):
        module.build_database_reconciliation_contract(SEED)


def test_depth_trace_independently_checks_the_prior_route_weight(
    monkeypatch, graph_contract
):
    stale = graph_contract.to_dict()
    stale["expected"]["1a"]["weight"] += 1
    cached = graph_tree_contract.GraphTreeContract(json.dumps(stale))
    monkeypatch.setattr(
        graph_tree_depth_contract,
        "build_graph_tree_contract",
        lambda seed, exercise_id: cached,
    )
    with pytest.raises(ValueError, match="trace disagrees"):
        graph_tree_depth_contract.build_graph_tree_depth_contract(SEED)


def test_route_trace_cannot_stage_code_if_the_context_heading_changes(monkeypatch):
    module = graph_route_trace_prose
    original = module.render_graph_resilience_candidate

    def revised_heading(*args):
        candidate = original(*args)
        candidate["context"] = candidate["context"].replace(
            "Le programme suivant comporte une faute", "Programme à corriger"
        )
        return candidate

    monkeypatch.setattr(module, "render_graph_resilience_candidate", revised_heading)
    contract = graph_route_trace_contract.build_graph_route_trace_contract(SEED)
    specs = pipeline._tasks_for_seed_v22(SEED)[0]["question_blueprint"]
    with pytest.raises(ValueError, match="cannot stage"):
        module.render_graph_route_trace_candidate(
            contract, _selection(contract, "service"), specs
        )


@pytest.mark.parametrize("reverse", [False, True])
def test_bfs_binding_crosschecks_explicit_order_even_if_formatter_drifts(
    monkeypatch, graph_contract, reverse
):
    # The current formatter uses a sentence. Exercise the separate binding
    # check for a labelled order, including a formatter that reverses it.
    normal_answer = graph_tree_binding.canonical_answer

    def labelled_order(task_id, result):
        if task_id != "1d":
            return normal_answer(task_id, result)
        order = result["order"]
        return "Ordre BFS : " + ", ".join(order[::-1] if reverse else order)

    monkeypatch.setattr(graph_tree_binding, "canonical_answer", labelled_order)
    raw = _graph_draft(graph_contract)
    if reverse:
        with pytest.raises(ValueError, match="contredit le graphe"):
            graph_tree_binding.bind_graph_tree_contract(raw, graph_contract)
    else:
        bound, _ = graph_tree_binding.bind_graph_tree_contract(raw, graph_contract)
        assert bound["questions"][3]["answer"] == raw["questions"][3]["answer"]


def test_v34_rejects_out_of_sequence_exercises_and_records_the_failure(
    monkeypatch, tmp_path
):
    # Keep all three real case renderers and swap the first two positions.
    tree, db = (
        extended_pipeline.tree_case_prose,
        extended_pipeline.database_curriculum_prose,
    )
    monkeypatch.setattr(extended_pipeline, "tree_case_prose", db)
    monkeypatch.setattr(extended_pipeline, "database_curriculum_prose", tree)
    index = tmp_path / "references.sqlite"
    checkpoint = tmp_path / "paper.json"
    make_index(index)
    with pytest.raises(ValueError, match="paper structure"):
        extended_pipeline.generate(index_path=index, seed=SEED, checkpoint=checkpoint)
    state = json.loads(checkpoint.read_text())
    assert state["package"] is None
    assert state["failures"] == [
        {"error": "Invalid V34 paper structure", "cancelled": False}
    ]


@pytest.mark.parametrize("families", [3, 4])
def test_v34_signed_seed_floor_for_retained_and_extended_families(
    monkeypatch, families
):
    retained = extended_pipeline.FAMILIES[:families]
    monkeypatch.setattr(extended_pipeline, "FAMILIES", retained)
    monkeypatch.setattr(extended_pipeline, "FAMILY_COUNT", len(retained))
    minimum = -(2**63)
    family, source, exercises = extended_pipeline._source(minimum)
    assert family == minimum % families
    assert minimum <= source < minimum + 3
    assert (source - SEED) % 3 == family
    assert [exercise["id"] for exercise in exercises] == ["1", "2", "3"]


def test_only_expected_results_can_be_omitted_from_a_database_contract():
    original = database_contract.build_database_contract(SEED)
    source = original.to_dict()
    del source["expected"]
    rebuilt = database_contract.DatabaseContract.from_dict(source)
    assert rebuilt == original
    assert rebuilt.digest == original.digest
    for field in source:
        incomplete = source.copy()
        del incomplete[field]
        with pytest.raises(ValueError):
            database_contract.DatabaseContract.from_dict(incomplete)
