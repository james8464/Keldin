"""Offline checks for French model identity, response contracts and replay."""

import io
import json
from hashlib import sha256
from types import SimpleNamespace

import pytest

from Backend.Core.france import (
    expression_exercise,
    expression_stack,
    llm_pipeline,
    llm_runtime,
    postfix_exercise,
    provider,
    round_robin_exercise,
    runtime,
    source_identity,
)
from Backend.Core.france.generation_budget import FrenchGenerationBudget
from Backend.Core.france.graph_two_outage_authoring import (
    graph_two_outage_selection_prompt,
)
from Backend.Core.france.network_depth_authoring import network_depth_selection_prompt
from Backend.Core.france.verification import verify_contract


def _serve_tags(monkeypatch, payload):
    def request(req, *, timeout):
        assert req.full_url == "http://localhost:11434/api/tags"
        assert timeout == 15
        return io.BytesIO(payload)

    monkeypatch.setattr(runtime, "open_ollama_request", request)


@pytest.mark.parametrize(
    "record",
    [
        {"name": "fixture", "digest": "abc"},
        {"model": "fixture:latest", "digest": "abc"},
    ],
)
def test_pin_exact_local_model(monkeypatch, record):
    _serve_tags(
        monkeypatch, json.dumps({"models": [{"model": "unrelated"}, record]}).encode()
    )
    assert runtime.model_identity("http://localhost:11434/", "fixture") == "abc"


@pytest.mark.parametrize(
    "payload",
    [
        {},
        None,
        {"models": {}},
        {"models": [None]},
        {"models": [{"name": [], "digest": "abc"}]},
        {"models": [{"name": "fixture", "digest": " "}]},
        {"models": [{"name": "fixture", "digest": True}]},
        {
            "models": [
                {"name": "fixture", "digest": "a"},
                {"name": "fixture:latest", "digest": "b"},
            ]
        },
    ],
)
def test_malformed_or_ambiguous_tags_fail_before_generation(monkeypatch, payload):
    _serve_tags(monkeypatch, json.dumps(payload).encode())
    with pytest.raises(ValueError):
        runtime.model_identity("http://localhost:11434", "fixture")


def test_model_tag_resource_limit(monkeypatch):
    _serve_tags(monkeypatch, b" " * (4 * 1024 * 1024 + 1))
    with pytest.raises(ValueError, match="taille"):
        runtime.model_identity("http://localhost:11434", "fixture")
    with pytest.raises(ValueError, match="cloud"):
        runtime.model_identity("http://localhost:11434", "fixture-cloud")


def test_frozen_identity_streams_binary_and_preserves_original_digest(
    tmp_path, monkeypatch
):
    binary = tmp_path / "Keldin"
    payload = b"sample" * 200_000
    binary.write_bytes(payload)
    monkeypatch.setattr(source_identity, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(source_identity.sys, "frozen", True, raising=False)
    monkeypatch.setattr(source_identity.sys, "executable", str(binary))
    expected = sha256(b"Keldin\0" + sha256(payload).digest()).hexdigest()
    assert source_identity.implementation_identity() == expected
    assert source_identity.file_sha256(binary) == sha256(payload).hexdigest()


def test_local_weight_snapshot_requires_config_and_weights(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "Backend.Core.mlx_setup.resolve_local_mlx_model", lambda _: tmp_path
    )
    args = SimpleNamespace(provider="apple", model="fixture")
    with pytest.raises(ValueError, match="incomplet"):
        llm_runtime._model_snapshot(args)
    (tmp_path / "config.json").write_text("{}")
    with pytest.raises(ValueError, match="incomplet"):
        llm_runtime._model_snapshot(args)
    weights = tmp_path / "model.safetensors"
    weights.write_bytes(b"first fixture")
    initial = llm_runtime._model_snapshot(args)
    assert initial
    (tmp_path / "notes.md").write_text("ignored")
    assert llm_runtime._model_snapshot(args) == initial
    weights.write_bytes(b"second fixture")
    assert llm_runtime._model_snapshot(args) != initial
    args.provider = "deepseek"
    assert llm_runtime._model_snapshot(args) is None


@pytest.mark.parametrize("request_data", ["untyped", {}])
def test_budget_rejects_non_integral_forecasts_before_dispatch(request_data):
    client = FrenchGenerationBudget(SimpleNamespace())
    with pytest.raises(ValueError):
        client.require_capacity(requests=True, output_tokens=128)
    with pytest.raises(TypeError):
        client.generate_request(request_data)
    assert client.snapshot()["started_requests"] == 0


@pytest.mark.parametrize("retries", [0, 4, True, 1.5])
def test_retry_count_is_a_bounded_integer(retries):
    client = provider.FrenchOllamaClient(
        model="fixture", base_url="http://localhost:11434", seed=41
    )
    with pytest.raises(ValueError, match="tentatives"):
        client.generate_json("unrecognized", retries=retries)


@pytest.mark.parametrize(
    "builder,prompt_for",
    [
        (runtime.build_network_depth_contract, network_depth_selection_prompt),
        (runtime.build_graph_two_outage_contract, graph_two_outage_selection_prompt),
    ],
)
def test_locked_selection_uses_strict_json(monkeypatch, builder, prompt_for):
    contract = builder(270100)
    prompt = prompt_for({"question_blueprint": []}, contract, [])
    client = provider.FrenchOllamaClient(
        model="fixture", base_url="http://localhost:11434", seed=41
    )

    def dispatch(current, **kwargs):
        assert current == prompt
        assert kwargs["strict_json"] is True
        assert kwargs["output_budget"] == 2048
        return {"ok": True}

    monkeypatch.setattr(client, "_ollama", dispatch)
    assert client.generate_json(prompt) == {"ok": True}


def test_no_language_model_fallback_and_unknown_review():
    with pytest.raises(RuntimeError, match="Application-owned"):
        provider.ApplicationOwnedFrenchClient().generate_json("")
    with pytest.raises(ValueError, match="inconnu"):
        provider.response_policy("unknown")


def test_review_schema_binds_questions_and_required_flags():
    schema, budget = provider.response_policy(
        'Résous indépendamment\n{"questions":[{"id":"1a"},{"id":"1b"}]}'
    )
    assert schema["properties"]["answers"]["required"] == ["1a", "1b"]
    assert budget == 4096
    schema, budget = provider.response_policy("Vérifie ce sujet")
    assert set(provider.REVIEW_FLAGS) <= set(schema["required"])
    assert budget == 3072


@pytest.mark.parametrize(
    "prefix",
    [
        "Sélectionne la partie A",
        "Rédige la partie A",
        "Répare la question verrouillée",
        "Répare une sélection verrouillée",
    ],
)
def test_inconsistent_embedded_schema_is_rejected(prefix):
    prompt = prefix + ' selon ce schéma :\n{}\nDONNÉES_JSON\n{"question_id":"1a"}'
    with pytest.raises(ValueError, match="incohérent"):
        provider.response_policy(prompt)


@pytest.mark.parametrize(
    "kind",
    [
        "network_incident_timeline_contract",
        "network_incident_contract",
        "network_reasoning_contract",
        "network_depth_contract",
        "network_contract",
        "graph_two_outage_contract",
        "graph_route_trace_contract",
        "graph_resilience_contract",
        "graph_tree_depth_contract",
        "database_reconciliation_contract",
        "database_audit_contract",
        "database_depth_contract",
        "database_contract",
    ],
)
def test_task_must_belong_to_the_decoded_contract(kind):
    builder = getattr(runtime, "build_" + kind)
    contract = builder(270100).to_dict()
    result = verify_contract(
        {"kind": kind, "contract": contract, "task_id": "unknown", "expected": {}}
    )
    assert result["state"] == "failed"
    assert "absente" in result["reason"]


@pytest.mark.parametrize("direction", [0, 1, "true", None])
def test_graph_direction_is_a_boolean(direction):
    result = verify_contract(
        {
            "kind": "shortest_path",
            "directed": direction,
            "edges": [["A", "B", 2]],
            "start": "A",
            "end": "B",
            "expected": 2,
        }
    )
    assert result["state"] == "failed"


@pytest.mark.parametrize(
    "code",
    [
        "v = 0\n" * 2001,
        "v = 0\n" * 300,
        "v = 0\nfor i in range(250):\n    for j in range(250):\n        v = j",
        "v = -(True)",
        "v = True + 1",
        "for x in 'invalid':\n    v = x",
    ],
)
def test_interpreter_rejects_unsupported_and_unbounded_tasks(code):
    result = verify_contract(
        {"kind": "python_trace", "code": code, "variable": "v", "expected": 0}
    )
    assert result["state"] == "failed"
    assert "reason" in result


def test_postfix_solution_matches_bounded_oracle():
    rows: list[list[object]] = [
        ["a", 7, None, None],
        ["b", 2, None, None],
        ["c", 3, None, None],
        ["d", 4, None, None],
        ["e", "-", "a", "b"],
        ["f", "+", "c", "d"],
        ["g", "*", "e", "f"],
    ]
    nodes = {key: tuple(values) for key, *values in rows}
    program = postfix_exercise.compiler(nodes, "g")
    assert program == expression_stack.compile_tree(rows, "g")
    assert postfix_exercise.valide(program)
    assert (
        postfix_exercise.calculer(program)
        == expression_stack.execute(program)["answer"]
        == 35
    )
    assert (
        expression_exercise.variation(nodes, {**nodes, "a": (9, None, None)}, "g") == 14
    )
    with pytest.raises(ValueError, match="duplicate"):
        expression_stack.compile_tree([*rows, rows[0]], "g")


@pytest.mark.parametrize("program", [[True], ["-"], [1, 2, "/"], [1, 2], []])
def test_invalid_postfix_programs_are_rejected(program):
    assert not postfix_exercise.valide(program)


def test_exercise_fault_and_schedule_examples():
    assert expression_exercise.combine_erronee("-", 7, 2) == -5
    assert expression_exercise.combine_erronee("+", 7, 2) == 9
    assert expression_exercise.combine_erronee("*", 7, 2) == 14
    assert not expression_exercise.verify_candidate(object(), 1)
    assert round_robin_exercise.attentes(
        [("A", 1, 3), ("B", 0, 1)], {"A": 6, "B": 1}
    ) == {"A": 2, "B": 0}
    with pytest.raises(ValueError, match="six points"):
        round_robin_exercise.render_case(1, total="5")


@pytest.mark.parametrize(
    "exercise,seed,options",
    [
        ("0", 1, {}),
        ("1", True, {}),
        ("1", 2, {"primary_topic": "unknown"}),
        ("1", 2, {"authoring_schema_policy": llm_pipeline.MARK_PLAN_AUTHORING_POLICY}),
        ("1", 2, {"mark_plan": llm_pipeline.build_mark_plans(2)[0]}),
        (
            "1",
            2,
            {
                "authoring_schema_policy": llm_pipeline.MARK_PLAN_AUTHORING_POLICY,
                "mark_plan": llm_pipeline.build_mark_plans(2)[1],
            },
        ),
    ],
)
def test_invalid_exercise_request_fails_before_dispatch(exercise, seed, options):
    with pytest.raises(ValueError):
        llm_pipeline.exercise_request(exercise, seed, [], **options)


@pytest.mark.parametrize(
    "payload",
    [
        "",
        "schéma :\n{}",
        "schéma :\n[]\nDONNÉES_JSON\n{}",
        'schéma :\n{}\nDONNÉES_JSON\n{"id":0,"id":0}',
    ],
)
def test_incomplete_or_duplicate_selection_data_fails_before_transport(payload):
    with pytest.raises(ValueError):
        provider.response_policy("Sélectionne la partie A " + payload)


def test_schema_equality_preserves_boolean_types():
    schema = provider.contract_question_schema()
    assert schema["additionalProperties"] is False
    schema["additionalProperties"] = 0
    prompt = (
        "Répare la question verrouillée selon ce schéma :\n"
        + json.dumps(schema)
        + "\nDONNÉES_JSON\n{}"
    )
    with pytest.raises(ValueError, match="incohérent"):
        provider.response_policy(prompt)


@pytest.mark.parametrize(
    "change",
    [
        "schema",
        "fields",
        "duplicate",
        "missing",
        "invalid_id",
        "empty",
        "non_string",
        "moved",
    ],
)
def test_pinned_case_rejects_structural_changes(tmp_path, change):
    from Backend.Core.france import occitanie_case_study as case

    data = case.load_case_data()
    if change == "schema":
        data["schema_version"] = True
    elif change == "fields":
        data["selection"]["fields"] = [{}]
    elif change == "duplicate":
        data["selection"]["fields"].append(data["selection"]["fields"][0])
    elif change == "missing":
        del data["records"][0]["codeetab"]
    elif change == "invalid_id":
        data["records"][0]["codeetab"] = "?"
    elif change == "empty":
        data["records"] = []
    elif change == "non_string":
        data["records"][0]["commune"] = True
    else:
        data["records"].reverse()
    path = tmp_path / "changed.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError):
        case.load_case_data(path)


def test_pinned_case_limits_input_and_validates_sql_results(tmp_path, monkeypatch):
    from Backend.Core.france import occitanie_case_study as case

    oversized = tmp_path / "oversized.json"
    oversized.write_bytes(b" " * 65537)
    with pytest.raises(ValueError, match="taille"):
        case.load_case_data(oversized)
    monkeypatch.setattr(case, "SQL_LOT", "SELECT 1")
    with pytest.raises(ValueError, match="SQL"):
        case.solve_case_study(case.load_case_data())


@pytest.mark.parametrize(
    "change",
    [
        {"schema": " " * 8001},
        {"rows": {"a": []}, "schema": None},
        {"rows": {"a": [[]]}},
        {"rows": {"a": [[1]] * 257}},
        {"rows": {str(i): [] for i in range(13)}},
        {"query": "SELECT count(*) FROM a, a, a, a, a, a, a, a"},
        {"query": "SELECT * FROM a UNION ALL SELECT * FROM a"},
        {"result_query": "SELECT 1" + " " * 8000},
    ],
)
def test_sql_evidence_budget_applies_to_every_phase(change):
    contract = {
        "kind": "sql",
        "schema": "CREATE TABLE a(id INTEGER)",
        "rows": {"a": [[1]] * 150},
        "query": "SELECT 1",
        "expected": [[1]],
        **change,
    }
    result = verify_contract(contract)
    assert result["state"] == "failed" and "reason" in result


@pytest.mark.parametrize(
    "nodes,edges",
    [
        (["A", "A"], [["A", "A", 1]]),
        (["A", "B"], [["A", "B", True]]),
        (["A", "B"], [["A", "B", 1]] * 257),
        (["A", "B"], [["A", "C", 1]]),
    ],
)
def test_graph_source_limits_are_enforced(nodes, edges):
    result = verify_contract(
        {
            "kind": "shortest_path",
            "edges": edges,
            "start": "A",
            "end": "B",
            "expected": 1,
        },
        graph_nodes=nodes,
    )
    assert result["state"] == "failed" and "reason" in result
