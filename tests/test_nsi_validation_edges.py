"""Reject malformed generated exercises and retain trustworthy recovery records."""

import json
import os
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import pytest

from Backend.Core.france import (
    database_depth_contract as database,
)
from Backend.Core.france import (
    nsi,
)
from Backend.Core.france import (
    recovery_evidence as recovery,
)
from Backend.Core.france import (
    synthesized_pipeline as synthesis,
)
from Backend.Core.france import (
    teacher_review as reviews,
)
from tests.test_french_llm_pipeline import raw_exercise
from tests.test_french_synthesized_pipeline import generate


@pytest.mark.parametrize("material_id", [[], {}, "absente", ["donnees"]])
def test_verification_requires_a_single_declared_figure(material_id):
    exercise = raw_exercise()
    exercise["questions"][0]["verification"]["material_id"] = material_id
    with pytest.raises(ValueError, match="figure absente"):
        nsi.NSIExercise.model_validate(exercise)


@pytest.mark.parametrize(
    ("section", "changes", "reason"),
    [
        ("materials", {"columns": ["A", "A"]}, "colonnes"),
        ("materials", {"rows": [["A", " "], ["B", "1"]]}, "Cellule"),
        ("questions", {"verification": {"notes": "x" * 17000}}, "trop long"),
        ("questions", {"curriculum_codes": ["UNKNOWN"]}, "Capacité"),
        (
            "questions",
            {"verification": {"kind": "shortest_path", "material_id": "donnees"}},
            "figure graphe",
        ),
        (None, {"target_points": "0"}, "positive"),
        (None, {"topics": ["unknown"]}, "Thème"),
        (None, {"materials": raw_exercise()["materials"] * 2}, "figures"),
    ],
)
def test_malformed_provider_content(section, changes, reason):
    exercise = raw_exercise()
    target = exercise[section][0] if section else exercise
    target.update(changes)
    with pytest.raises(ValueError, match=reason):
        nsi.NSIExercise.model_validate(exercise)


@pytest.mark.parametrize(
    "draft", [{}, {"materials": []}, {"materials": [], "questions": [None]}]
)
def test_explicit_empty_materials_still_requires_question_objects(draft):
    with pytest.raises(ValueError):
        nsi.require_authoring_fields(draft, allow_empty_materials=True)


@pytest.fixture
def snapshot():
    return dict(
        exercise_attempts=[dict(exercise_id="1", rounds=[{}])],
        review_recovery_policy="bounded",
        recovery_identity="paper",
        curriculum_plan={},
        teacher_review="pending",
        empirical_calibration={},
    )


@pytest.mark.parametrize(
    "attempts", [None, [], [{}], [dict(exercise_id="1", rounds=[{}] * 3)]]
)
def test_malformed_recovery_history_never_published(tmp_path, snapshot, attempts):
    snapshot["exercise_attempts"] = attempts
    with pytest.raises(ValueError, match="ordered"):
        recovery.RecoveryEvidenceRecorder(tmp_path)(snapshot)
    assert not list(tmp_path.iterdir())


def test_unbound_snapshot_or_relative_destination_refused(tmp_path, snapshot):
    with pytest.raises(ValueError, match="absolute"):
        recovery.save_recovery_evidence(Path("."), snapshot)
    del snapshot["teacher_review"]
    with pytest.raises(ValueError, match="source identity"):
        recovery.RecoveryEvidenceRecorder(tmp_path)(snapshot)


@pytest.mark.parametrize(
    "replacement", ["fifo", "bad-json", "different-json", "growth"]
)
def test_modified_record_does_not_block_new_save(
    tmp_path, snapshot, monkeypatch, replacement
):
    recorder = recovery.RecoveryEvidenceRecorder(tmp_path)
    previous = recorder(snapshot)
    if replacement == "fifo":
        previous.unlink()
        os.mkfifo(previous)
        original = os.open

        def checked_open(name, flags, *args, **kwargs):
            if name == previous.name:
                assert flags & os.O_NONBLOCK
            return original(name, flags, *args, **kwargs)

        monkeypatch.setattr(os, "open", checked_open)
    elif replacement == "growth":
        monkeypatch.setattr(recovery, "MAX_EVIDENCE_BYTES", 4096)
        monkeypatch.setattr(os, "read", lambda fd, count: bytes(count))
    else:
        previous.write_text("{" if replacement == "bad-json" else "{}")
    current = recorder(snapshot)
    assert previous.exists() and recorder.retention_warning
    assert json.loads(current.read_text())["snapshot"] == snapshot


def test_replaced_publication_reports_cleanup_warning(tmp_path, snapshot, monkeypatch):
    recorder = recovery.RecoveryEvidenceRecorder(tmp_path)
    monkeypatch.setattr(
        recovery, "save_recovery_evidence", lambda *args, **kwargs: tmp_path
    )
    recorder(snapshot)
    assert recorder.retention_warning


def test_stalled_write_discards_partial_record(tmp_path, snapshot, monkeypatch):
    monkeypatch.setattr(os, "write", lambda fd, data: 0)
    with pytest.raises(OSError, match="progress"):
        recovery.RecoveryEvidenceRecorder(tmp_path)(snapshot)
    assert not list((tmp_path / ".keldin-recovery").iterdir())


@pytest.mark.parametrize("name", ["../outside", "missing.pdf", ".."])
def test_review_requires_existing_sibling_artifact(tmp_path, name):
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"artifacts": {"paper": {"file": name}}}))
    with pytest.raises(ValueError, match=r"Unsafe|missing"):
        reviews.artifact_identity(manifest)


@pytest.mark.parametrize(
    ("changes", "notes"),
    [
        ({"marking": 3}, "Issue"),
        ({"correctness": 3}, "Issue"),
        ({"language": 2}, "Issue"),
        ({}, " "),
    ],
)
def test_approval_requires_evidence_and_sufficient_scores(changes, notes):
    with pytest.raises(ValueError, match=r"prevent approval|notes"):
        reviews._review_id(
            "Reviewer", "approved", dict.fromkeys(reviews.RUBRIC, 4) | changes, notes
        )


def test_review_cli_requires_object_then_records_revision(tmp_path):
    paper = tmp_path / "paper.txt"
    paper.write_bytes(b"review draft")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "artifacts": {
                    "paper": {
                        "file": paper.name,
                        "sha256": sha256(paper.read_bytes()).hexdigest(),
                    }
                }
            }
        )
    )
    args = SimpleNamespace(
        manifest=manifest,
        reviewer="Test",
        decision="revise",
        scores_json="[]",
        notes="Clarify question 2.",
    )
    assert reviews.handle_record_review(args) == 1
    args.scores_json = json.dumps(dict.fromkeys(reviews.RUBRIC, 3))
    assert reviews.handle_record_review(args) == 0


@pytest.fixture
def groups(tmp_path):
    return [e["references"] for e in generate(tmp_path)["evidence"]]


@pytest.mark.parametrize("replacement", [None, {"extra": True}, {"page": True}])
def test_synthesis_requires_exact_reference_schema(groups, replacement):
    groups[0][0] = groups[0][0] | replacement if replacement else None
    with pytest.raises(ValueError, match=r"reference|provenance"):
        synthesis._references(groups)


def test_synthesis_requires_complete_balanced_sources(groups):
    with pytest.raises(ValueError, match="all three"):
        synthesis._references(groups[:-1])
    for record in groups[0]:
        record["category"] = "programme"
    with pytest.raises(ValueError, match="official-paper"):
        synthesis._references(groups)


def test_synthesis_refuses_invalid_history_or_failed_check(groups, monkeypatch):
    with pytest.raises(ValueError, match="originality"):
        synthesis._build(270100, groups, [" "])
    monkeypatch.setattr(synthesis, "verify_contract", lambda q: {"state": "failed"})
    with pytest.raises(ValueError, match="deterministic"):
        synthesis._build(270100, groups, [])
    with pytest.raises(ValueError, match="Malformed"):
        synthesis.validate({})


@pytest.mark.parametrize(
    ("mutate", "reason"),
    [
        (lambda d: d.update(extra=1), "fields"),
        (lambda d: d["tables"].pop("incident"), "tables"),
        (lambda d: d["tables"]["agent"].pop("rows"), "fields"),
        (lambda d: d["tables"]["agent"]["columns"].reverse(), "columns"),
        (lambda d: d["tables"]["agent"]["rows"][0].pop(), "Nonrectangular"),
        (lambda d: d["tables"]["agent"]["rows"][0].__setitem__(0, True), "primary key"),
        (lambda d: d["tables"]["agent"]["rows"][0].__setitem__(0, 2), "Duplicate"),
        (lambda d: d["tables"]["agent"]["rows"].reverse(), "identity"),
        (lambda d: d["tables"]["agent"]["rows"][0].__setitem__(1, " "), "label"),
        (
            lambda d: d["tables"]["categorie"]["rows"][0].__setitem__(
                1, d["tables"]["categorie"]["rows"][1][1]
            ),
            "categories",
        ),
    ],
)
def test_database_depth_requires_canonical_table_schema(mutate, reason):
    data = database.build_database_depth_contract(23).to_dict()
    mutate(data)
    with pytest.raises(ValueError, match=reason):
        database.DatabaseDepthContract.from_dict(data)


@pytest.mark.parametrize(
    "name",
    [
        "graph_resilience",
        "graph_route_trace",
        "graph_two_outage",
        "graph_tree_depth",
        "network",
        "network_depth",
        "network_incident",
        "network_incident_timeline",
        "network_reasoning",
    ],
)
def test_archived_contracts_refuse_invalid_seed_and_nonobject_replay(name):
    from importlib import import_module

    module = import_module(f"Backend.Core.france.{name}_contract")
    build = getattr(module, f"build_{name}_contract")
    with pytest.raises(ValueError, match="seed"):
        build(True)
    contract = build(270100)
    with pytest.raises(ValueError, match="Invalid"):
        type(contract).from_dict(None)
    assert type(contract).from_dict(contract.to_dict()) == contract


def test_incident_timeline_distinguishes_boolean_version():
    from Backend.Core.france.network_incident_timeline_contract import (
        build_network_incident_timeline_contract,
    )

    contract = build_network_incident_timeline_contract(270100)
    with pytest.raises(ValueError, match="identity"):
        type(contract).from_dict(contract.to_dict() | {"version": True})


@pytest.mark.parametrize("seed", [270100, 270101, 270102])
def test_resilience_properties_track_the_real_closure(seed):
    from itertools import pairwise

    from Backend.Core.france.graph_resilience_contract import (
        build_graph_resilience_contract,
    )

    exercise = build_graph_resilience_contract(seed)
    costs = {frozenset([a, b]): w for a, b, w in exercise.to_dict()["graph"]["edges"]}
    for path, cost, contains_closure in [
        (exercise.route_before, exercise.cost_before, True),
        (exercise.route_after, exercise.cost_after, False),
    ]:
        links = [frozenset(edge) for edge in pairwise(path)]
        assert (frozenset(exercise.closed_edge) in links) is contains_closure
        assert sum(costs[link] for link in links) == cost
    assert exercise.cost_after >= exercise.cost_before
    states = exercise.bfs_states
    assert states
    states.clear()
    assert exercise.bfs_states


def test_graph_oracles_cannot_invent_unreachable_destination():
    from Backend.Core.france import graph_route_trace_contract as trace
    from Backend.Core.france import graph_tree_depth_contract as depth

    edges = [["A", "B", 1], ["C", "F", 1]]
    with pytest.raises(ValueError, match="No surviving"):
        trace._independent_shortest(edges)
    with pytest.raises(ValueError, match="incomplete"):
        depth._dijkstra_steps(depth._adjacency({"edges": edges}))


@pytest.mark.parametrize(
    "damage,reason",
    [
        ("duplicate", "not unique"),
        ("prior_cost", "improve"),
        ("unchanged", "did not alter"),
    ],
)
def test_resilience_rechecks_inherited_facts(monkeypatch, damage, reason):
    from Backend.Core.france import graph_resilience_contract as resilience

    base = resilience.build_graph_tree_depth_contract(12).to_dict()
    original = base["expected"]["1d"]
    if damage == "duplicate":
        base["graph"]["edges"] *= 2
    elif damage == "prior_cost":
        original["weight"] = 10000
    else:
        monkeypatch.setattr(resilience, "_dijkstra_steps", lambda _: ([], original))
    monkeypatch.setattr(
        resilience,
        "build_graph_tree_depth_contract",
        lambda seed: SimpleNamespace(to_dict=lambda: base),
    )
    with pytest.raises(ValueError, match=reason):
        resilience.build_graph_resilience_contract(12)


@pytest.mark.parametrize(
    "damage,reason",
    [("same", "Invalid second"), ("duplicate", "not unique"), ("cost", "improve")],
)
def test_second_outage_must_close_a_distinct_edge(monkeypatch, damage, reason):
    from Backend.Core.france import graph_two_outage_contract as outage

    base = outage._route_trace_facts(12)
    first = base["expected"]["1g"]
    if damage == "same":
        first["route_after"] = base["closed_edge"]
    elif damage == "duplicate":
        base["graph"]["edges"] *= 2
    else:
        first["cost_after"] = 10000
    monkeypatch.setattr(outage, "_route_trace_facts", lambda seed: base)
    with pytest.raises(ValueError, match=reason):
        outage.build_graph_two_outage_contract(12)


@pytest.mark.parametrize(
    "damage,reason", [("duplicate", "not unique"), ("steps", "closed-link")]
)
def test_route_trace_verifies_baseline(monkeypatch, damage, reason):
    from Backend.Core.france import graph_route_trace_contract as trace

    base = trace.build_graph_tree_depth_contract(12).to_dict()
    if damage == "duplicate":
        base["graph"]["edges"] *= 2
    else:
        base["expected"]["1c"]["steps"].clear()
    monkeypatch.setattr(
        trace,
        "build_graph_tree_depth_contract",
        lambda seed: SimpleNamespace(to_dict=lambda: base),
    )
    with pytest.raises(ValueError, match=reason):
        trace.build_graph_route_trace_contract(12)


def test_network_oracles_refuse_disconnected_and_equal_routes():
    from Backend.Core.france import network_contract as simple
    from Backend.Core.france import network_depth_contract as depth
    from Backend.Core.france import network_incident_contract as incident
    from Backend.Core.france import network_reasoning_contract as reasoning

    links = [
        ["Central", "R1", 1],
        ["Central", "R2", 1],
        ["R1", "R3", 1],
        ["R2", "R3", 1],
        ["R3", "Station", 1],
    ]
    with pytest.raises(ValueError, match="two simple"):
        simple._paths(links[:2])
    with pytest.raises(ValueError, match="Disconnected"):
        depth._route(links[:2])
    with pytest.raises(ValueError, match="disconnected"):
        incident._independent_shortest_path(links[:2], "Central", "Station")
    with pytest.raises(ValueError, match="Ambiguous"):
        simple._paths(links)
    with pytest.raises(ValueError, match="Ambiguous"):
        depth._route(links)
    with pytest.raises(ValueError, match="ambiguous"):
        incident._independent_shortest_path(links, "Central", "Station")
    distances = {"Central": 0, "R1": 1, "R2": 1, "R3": 2, "Station": 3}
    with pytest.raises(ValueError, match="ambiguous"):
        reasoning._predecessors(links, {"trace": [{"tentative": distances}]})


def test_ineffective_cost_change_cannot_support_a_rerouting_question(monkeypatch):
    from Backend.Core.france import network_contract as simple
    from Backend.Core.france import network_depth_contract as depth

    links, _ = simple._facts(12)
    with pytest.raises(ValueError, match="does not change"):
        simple._expected(links, {"new_cost": links[1][2]})
    edges = list(depth._EDGES)
    edges[2] = ("R1", "R3", 12)
    monkeypatch.setattr(depth, "_EDGES", edges)
    with pytest.raises(ValueError, match="did not change"):
        depth.build_network_depth_contract(12)


@pytest.mark.parametrize("family", ["tree", "system", "database"])
def test_whole_case_builders_refuse_unbound_inputs(tmp_path, family):
    from importlib import import_module

    author = import_module(f"Backend.Core.france.{family}_case_authoring")
    cases = import_module(f"Backend.Core.france.{family}_case_families")
    path = tmp_path / "evidence.json"
    task = author.case_task(270100)
    identity = dict(
        prompt_version="fr-nsi-written-2027-v32",
        seed=270100,
        provider="local",
        model_digest="a" * 64,
        implementation_sha256="b" * 64,
    )
    for candidate, refs, run, reason in [
        (task, [], {}, "V32"),
        (task, [], identity | {"provider": ""}, "Incomplete"),
        (task, {}, identity, "Malformed"),
        (task | {"extra": 1}, [], identity, "blueprint mismatch"),
    ]:
        with pytest.raises(ValueError, match=reason):
            author.author_case(candidate, refs, path, run_identity=run)
        assert not path.exists()
    assert not cases.verify_case({"seed": True})
    assert not cases.verify_case({})


@pytest.mark.parametrize(
    ("family", "row", "reason"),
    [
        ("unknown", [], "Unknown"),
        ("prefix", ["root"], "malformed"),
        ("expression", ["root", "+", "left", None], "full binary"),
        ("expression", ["root", True, None, None], "expression node"),
        ("prefix", ["root", "ab", None, None], "prefix node"),
    ],
)
def test_tree_shape_requires_well_formed_nodes(family, row, reason):
    from Backend.Core.france import tree_case_families as trees

    with pytest.raises(ValueError, match=reason):
        trees._shape([row], "root", family)


def test_prefix_cannot_end_halfway_through_a_codeword():
    from Backend.Core.france import tree_case_families as trees

    nodes = {
        "root": (None, "left", "right"),
        "left": ("a", None, None),
        "right": (None, "b", "c"),
        "b": ("b", None, None),
        "c": ("c", None, None),
    }
    with pytest.raises(ValueError, match="tokenization"):
        trees._prefix_oracle(nodes, "root", "01")


@pytest.mark.parametrize(
    "links,distances,reason",
    [
        ([["A", "B", 1]], {"A": 1}, "destination"),
        ([["A", "B", 1]], {"A": True, "B": 0}, "distance"),
        ([["A", "B", 1], ["B", "A", 2]], {"A": None, "B": 0}, "undirected link"),
    ],
)
def test_distance_round_rejects_invalid_advertisements(links, distances, reason):
    from Backend.Core.france.system_case_families import distance_round

    with pytest.raises(ValueError, match=reason):
        distance_round(links, distances, "B")


@pytest.mark.parametrize(
    "name",
    [
        "database_depth",
        "database_reasoning",
        "database_audit",
        "database_reconciliation",
        "network",
        "network_depth",
        "network_reasoning",
        "network_incident",
        "graph_tree_depth",
        "graph_resilience",
    ],
)
def test_archived_wording_must_match_exact_contract_and_all_tasks(name):
    from importlib import import_module

    prose = import_module(f"Backend.Core.france.{name}_prose")
    source = "database_depth" if name == "database_reasoning" else name
    contracts = import_module(f"Backend.Core.france.{source}_contract")
    contract = getattr(contracts, f"build_{source}_contract")(270100)
    schema = getattr(prose, f"{name}_selection_schema")
    validate = getattr(prose, f"validate_{name}_selection")
    render = getattr(prose, f"render_{name}_candidate")
    with pytest.raises(ValueError, match="Incompatible"):
        schema(SimpleNamespace(to_dict=lambda: {"task_ids": []}))
    properties = schema(contract)["properties"]
    choice = {
        field: rule["enum"][0]
        if "enum" in rule
        else {task: options["enum"][0] for task, options in rule["properties"].items()}
        for field, rule in properties.items()
    }
    validate(contract, choice)
    with pytest.raises(ValueError, match="scene"):
        validate(contract, choice | {"scene_id": "unknown"})
    for field in ("question_forms", "rubric_forms"):
        with pytest.raises(ValueError):
            validate(contract, choice | {field: {}})
    if name.startswith(("database", "graph")):
        with pytest.raises(ValueError, match="blueprint"):
            render(contract, choice, [])
        with pytest.raises(ValueError, match="blueprint"):
            render(contract, choice, [None] * len(choice["question_forms"]))
    if name.startswith("database") or name in {
        "network_depth",
        "network_reasoning",
        "network_incident",
    }:
        with pytest.raises(ValueError, match="Unknown"):
            prose._answer("unknown", contract.to_dict())


def test_invalid_allocations_cannot_silently_reduce_marking_requirements():
    from Backend.Core.france import (
        database_depth_prose,
        database_reasoning_prose,
        graph_tree_depth_prose,
        graph_two_outage_prose,
        network_depth_prose,
        network_incident_prose,
        network_reasoning_prose,
    )
    from Backend.Core.france.network_reasoning_contract import (
        build_network_reasoning_contract,
    )

    for prose in [database_depth_prose, database_reasoning_prose]:
        with pytest.raises(ValueError, match="allocation"):
            prose._credit_profile("0")
    with pytest.raises(ValueError, match="task IDs"):
        graph_two_outage_prose._validate_specs([{"id": "1b"}, {"id": "1a"}])
    with pytest.raises(ValueError, match="Unknown"):
        graph_tree_depth_prose._answer("unknown", {}, {})
    with pytest.raises(ValueError, match="Unknown"):
        graph_tree_depth_prose._criteria("unknown", "0.5", {})
    assert len(graph_tree_depth_prose._rubric("1c", "0.5", {}, 1)) == 2
    with pytest.raises(ValueError, match="credit"):
        graph_tree_depth_prose._rubric("1c", "3", {}, 1)
    for module in (network_depth_prose, network_incident_prose):
        with pytest.raises(ValueError, match="credit"):
            module._rubric("3a", "3", 1)
    with pytest.raises(ValueError, match="credit"):
        network_reasoning_prose._rubric(
            "3a", "3", 1, build_network_reasoning_contract(42).to_dict()
        )


def test_unknown_timeline_revision_and_unearned_credit_are_refused():
    from Backend.Core.france import network_incident_timeline_prose as timeline
    from Backend.Core.france.network_incident_timeline_contract import (
        build_network_incident_timeline_contract,
    )

    with pytest.raises(ValueError, match="revision"):
        timeline.network_incident_timeline_catalogue_digest(revision=3)
    with pytest.raises(ValueError, match="revision"):
        timeline.render_network_incident_timeline_candidate(
            build_network_incident_timeline_contract(42), {}, [], revision=3
        )
    with pytest.raises(ValueError, match="blueprint"):
        timeline._legacy_specs([])
    with pytest.raises(ValueError, match="credit"):
        timeline._rubric("0.5", ("one",), 1)


@pytest.mark.parametrize(
    "fault,reason",
    [
        ("scene", "scene"),
        ("identifier", "ID"),
        ("marking", "marking"),
        ("duplicate", "question set"),
    ],
)
def test_incident_timeline_requires_complete_unique_questions(fault, reason):
    from Backend.Core.france import network_incident_timeline_prose as timeline
    from Backend.Core.france.network_incident_timeline_contract import (
        build_network_incident_timeline_contract,
    )

    rows = [
        {
            "id": key,
            "prompt": timeline._TIMED_QUESTIONS.get(key, timeline._QUESTIONS.get(key))[
                0
            ],
            "marking": [{"criterion": "Vérifier"}],
        }
        for key in timeline._IDS
    ]
    raw = {"title": next(iter(timeline._SCENES.values()))[0], "questions": rows}
    if fault == "scene":
        raw["title"] = "unknown"
    elif fault == "identifier":
        rows[0]["id"] = "3z"
    elif fault == "marking":
        rows[0]["marking"] = []
    else:
        rows[-1] = rows[0]
    with pytest.raises(ValueError, match=reason):
        timeline.validate_network_incident_timeline_exercise(
            build_network_incident_timeline_contract(42),
            SimpleNamespace(model_dump=lambda **kwargs: raw),
            [],
        )


def test_unsupported_database_case_never_gets_sql_or_states():
    from Backend.Core.france import database_case_families as cases

    public = cases._source("bookings", 42)
    for function in [cases.linked_sql, cases._independent_states]:
        with pytest.raises(ValueError, match="Unknown"):
            function("unknown", public)


@pytest.mark.parametrize(
    "fault,reason",
    [
        ("missing", "exactly one"),
        ("incorrect", "independent state"),
        ("query", "independent case"),
        ("foreign-key", "Foreign-key"),
    ],
)
def test_booking_oracle_detects_broken_sql(monkeypatch, fault, reason):
    from Backend.Core.france import database_case_families as cases

    public = cases._source("bookings", 42)
    if fault == "query":
        monkeypatch.setitem(cases._QUERIES, "bookings", "SELECT 1")
    elif fault == "foreign-key":
        monkeypatch.setitem(
            cases._BAD_INSERTS, "bookings", "INSERT INTO reservation VALUES (99,1,1,1)"
        )
    else:
        statements = cases.linked_sql("bookings", public)
        statements[0] = (
            "UPDATE reservation SET seance=3 WHERE code=999"
            if fault == "missing"
            else "UPDATE reservation SET seance=2 WHERE code=12"
        )
        monkeypatch.setattr(cases, "linked_sql", lambda family, public: statements)
    with pytest.raises(ValueError, match=reason):
        cases._evidence("bookings", public)


def test_empty_category_oracle_detects_an_inner_join():
    from Backend.Core.france import database_reasoning_prose as reasoning

    data = database.build_database_depth_contract(42).to_dict()
    data["group_sql"] = data["group_sql"].replace("LEFT JOIN", "INNER JOIN")
    with pytest.raises(ValueError, match="aggregation"):
        reasoning._hypothetical_empty_category_count(data)


def test_mark_plans_require_matching_profile_order_and_points():
    from Backend.Core.france import mark_plan as plans

    raw = plans.plan_payload(plans.build_mark_plans(42))
    with pytest.raises(ValueError, match="Trois"):
        plans.validate_mark_plans(raw[:2], 42)
    with pytest.raises(ValueError, match="modifié"):
        plans.validate_mark_plans(raw[::-1], 42)
    with pytest.raises(ValueError, match="Graine"):
        plans.build_mark_plan(True, "1")
    first = raw[0]
    with pytest.raises(ValueError, match="profil"):
        plans.ExerciseMarkPlan.model_validate(
            first | {"profile_index": (first["profile_index"] + 1) % 3}
        )
    with pytest.raises(ValueError, match="Identifiants"):
        plans.ExerciseMarkPlan.model_validate(first | {"exercise_id": "2"})
    with pytest.raises(ValueError, match="Tarif"):
        plans.QuestionMarkPlan.model_validate(first["questions"][0] | {"points": "3"})


def test_loans_require_bounded_catalogues_and_complete_rows():
    from Backend.Core.france import loan_case as loans

    assert loans.overlaps([]) == []
    with pytest.raises(ValueError, match="finite"):
        loans.overlaps(iter([]))
    with pytest.raises(ValueError, match="Malformed"):
        loans.overlaps([[1]])
    with pytest.raises(ValueError, match="five fields"):
        loans.overlaps([[1, 1]])
    with pytest.raises(ValueError, match="64 loans"):
        loans.overlaps([[1, 1]] * 65)
    with pytest.raises(ValueError, match="copies"):
        loans.available([], [], 0)
    with pytest.raises(ValueError, match="64-bit"):
        loans.build_case(2**63)


def test_printed_sql_names_are_case_insensitive_and_must_exist():
    import sqlite3
    from contextlib import closing

    from Backend.Core.france import sql_sources

    raw = raw_exercise()
    table = raw["materials"][0]
    table["sql"] = dict(
        table_name="Alpha", column_types=["TEXT", "INTEGER"], nullable=[False, False]
    )
    raw["materials"].append(
        table | {"id": "autre", "sql": table["sql"] | {"table_name": "ALPHA"}}
    )
    question = raw["questions"][0]
    question["material_ids"].append("autre")
    question["verification"]["source_material_ids"] = question["material_ids"]
    exercise = nsi.NSIExercise.model_validate(raw)
    with pytest.raises(ValueError, match="répétées"):
        sql_sources.bound_materials(exercise, exercise.questions[0])
    with closing(sqlite3.connect(":memory:")) as db:
        with pytest.raises(ValueError, match="absent"):
            sql_sources.validate_database(db, [])
        with pytest.raises(ValueError, match="répétées"):
            sql_sources.validate_database(db, exercise.materials)
        with pytest.raises(ValueError, match="absente"):
            sql_sources.validate_database(db, exercise.materials[:1])


def test_unbalanced_inline_delimiters_preserve_text():
    from Backend.Core.france.inline_prose import inline_text

    assert inline_text("<unknown title='unfinished") == "<unknown title='unfinished"
    assert inline_text("`a``b`") == "a``b"
