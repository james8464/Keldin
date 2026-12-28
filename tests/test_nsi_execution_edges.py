"""Offline NSI checks for replay integrity and transactional publication."""

import json
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from Backend.Core.france import (
    llm_runtime,
    loan_exercise,
    network_binding,
    network_incident_contract,
    network_incident_prose,
    network_incident_timeline_authoring,
    originality,
    provider,
    question_review,
    runtime,
    source_identity,
    synthesized_authoring,
    synthesized_pipeline,
    system_case_families,
    system_case_prose,
    tree_case_families,
    tree_case_prose,
    verification,
)
from Backend.Core.france.graph_two_outage_contract import (
    build_graph_two_outage_contract,
)
from Backend.Core.france.network_contract import build_network_contract
from Backend.Core.france.network_incident_timeline_contract import (
    build_network_incident_timeline_contract,
)
from Backend.Core.france.pipeline import _tasks_for_seed_v22
from Backend.Core.france.tree_construction_authoring import render_graph_candidate
from tests.test_french_closed_prose_authoring import _response, _setup
from tests.test_french_llm_runtime import publication as publication
from tests.test_french_network_incident_pdf import _exercise
from tests.test_french_synthesized_pipeline import generate as synthesize

SEED = 270100


@pytest.mark.parametrize(
    "changes,reason",
    [
        ({"provider": "none"}, "fournisseur"),
        ({"repeat_practice": True}, "catalogue"),
        ({"exclude_family": ["graph"]}, "catalogue"),
        ({"seed": True}, "Graine"),
        ({"seed": 2**31}, "Graine"),
        ({}, "références"),
    ],
)
def test_invalid_requests_fail_before_client_creation(
    publication, monkeypatch, changes, reason
):
    module, args, events = publication
    vars(args).update(changes)
    if not changes:
        args.reference_index = args.reference_index.with_suffix(".missing")
    client = Mock()
    monkeypatch.setattr(module, "HostedLLMClient", client)
    assert module.handle_generate_llm_assessment(args) == 1
    assert events[-1]["type"] == "error" and reason in events[-1]["message"]
    client.assert_not_called()


def test_local_snapshot_binds_requested_model(monkeypatch):
    identity = Mock(return_value="a" * 64)
    monkeypatch.setattr(runtime, "model_identity", identity)
    args = SimpleNamespace(
        provider="ollama", ollama_url="http://localhost:11434", model="mock-model"
    )
    assert llm_runtime._model_snapshot(args) == identity.return_value
    identity.assert_called_once_with(args.ollama_url, args.model)


def test_review_of_different_items_never_publishes(publication, monkeypatch):
    module, args, events = publication
    monkeypatch.setattr(
        module, "review_and_repair_paper", lambda *a, **k: SimpleNamespace(items=())
    )
    assert module.handle_generate_llm_assessment(args) == 1
    assert "document révisé" in events[-1]["message"]
    assert all(event["type"] != "file" for event in events)


def test_hosted_revision_and_existing_publication(publication, monkeypatch):
    module, args, events = publication
    args.provider = "openai"
    args.api_key = "offline-placeholder"
    # Run the normal authoring and review flows using a synthetic transport.
    client = module.HostedLLMClient()
    client.provider = args.provider
    monkeypatch.setattr(module, "HostedLLMClient", lambda **kw: client)
    monkeypatch.setattr(module, "_model_snapshot", lambda args: None)

    # A stable artifact makes the second publication address identical.
    def stage(args, staging, package, exercises):
        path = staging / "assessment.json"
        path.write_text(json.dumps(package["exercises"], sort_keys=True))
        return {"assessment_package": path}

    monkeypatch.setattr(module, "_stage_documents", stage)
    assert module.handle_generate_llm_assessment(args) == 0, events
    manifest = next(
        Path(e["path"]) for e in events if e.get("role") == "package_manifest"
    )
    saved = manifest.read_bytes()
    assert json.loads(saved)["model_snapshot_status"] == "hosted_revision_not_available"
    events.clear()
    assert module.handle_generate_llm_assessment(args) == 1
    assert "existe déjà" in events[-1]["message"]
    assert manifest.read_bytes() == saved
    assert not list(args.output.glob(".nsi-llm-*"))


def test_malformed_response_is_not_recorded_as_text(monkeypatch):
    client = provider.FrenchOllamaClient(
        model="mock-model", base_url="http://localhost:11434", seed=SEED
    )
    error = provider.GenerationEvidenceError(
        "invalid response", details={"raw_response": {"unexpected": True}}
    )
    monkeypatch.setattr(client, "_ollama", Mock(side_effect=error))
    with pytest.raises(provider.GenerationEvidenceError) as exc:
        client.generate_json("Vérifie ce sujet", retries=1)
    (attempt,) = exc.value.details["attempts"]
    assert attempt["raw_response"] == ""
    assert attempt["raw_response_sha256"] == sha256(b"").hexdigest()


def test_retry_limit_preserves_last_transport_error(monkeypatch):
    client = provider.FrenchOllamaClient(
        model="mock-model", base_url="http://localhost:11434", seed=SEED
    )
    transport = Mock(side_effect=[ValueError("first"), ValueError("final")])
    monkeypatch.setattr(client, "_ollama", transport)
    with pytest.raises(ValueError, match="final") as result:
        client.generate_json("Vérifie ce sujet", retries=2)
    assert type(result.value) is ValueError
    assert transport.call_count == 2
    assert client.last_transport_attempts == []


def test_selection_requires_contract_object():
    prompt = "Sélectionne l'exercice 1 v25 schéma :\n{}\nDONNÉES_JSON\n" + json.dumps(
        {"contract": []}
    )
    with pytest.raises(ValueError, match="contract mismatch"):
        provider.response_policy(prompt)


def test_frozen_identity_uses_binary_name_and_content(tmp_path, monkeypatch):
    executable = tmp_path / "bin" / "keldin"
    executable.parent.mkdir()
    executable.write_bytes(b"local binary")
    monkeypatch.setattr(
        source_identity, "sys", SimpleNamespace(frozen=True, executable=str(executable))
    )
    monkeypatch.setattr(source_identity, "REPO_ROOT", tmp_path / "resources")
    expected = sha256(
        b"keldin\0" + sha256(executable.read_bytes()).digest()
    ).hexdigest()
    assert source_identity.implementation_identity() == expected


def test_repair_targets_must_be_unique_contract_questions():
    task, contract = _setup()
    data = contract.to_dict()
    duplicate = {"questions": [{"id": "1a"}, {"id": "1a"}]}
    with pytest.raises(ValueError, match="introuvable"):
        question_review.graph_tree_repair_prompt(duplicate, task, contract, "1a", {})
    selections = [
        _response(
            {
                "part": part,
                "task_ids": data["task_ids"][start : start + 2],
                "expected": data["expected"],
            }
        )
        for part, start in (("A", 0), ("B", 2), ("C", 4))
    ]
    with pytest.raises(ValueError, match="inconnue"):
        question_review.closed_prose_repair_prompt(selections, task, contract, "1z", {})


def test_originality_needs_substantive_input():
    with pytest.raises(ValueError, match="insuffisant"):
        originality.screen_originality(" " * 100 + "a" * 39, [])


@pytest.mark.parametrize("version", [29, 30, 31])
def test_replay_rejects_missing_version_specific_blueprint(version):
    contract = build_graph_two_outage_contract(SEED)
    with pytest.raises(ValueError, match="blueprint mismatch"):
        render_graph_candidate(contract, {}, [], f"fr-nsi-written-2027-v{version}")


def test_incident_question_count_and_scene():
    exercise = _exercise()
    contract = network_incident_contract.build_network_incident_contract(SEED)
    blueprint = _tasks_for_seed_v22(SEED)[2]["question_blueprint"]
    for changes, reason in [
        ({"title": "Un autre exercice"}, "scene"),
        ({"questions": exercise.questions[:-1]}, "question count"),
    ]:
        with pytest.raises(ValueError, match=reason):
            network_incident_prose.validate_network_incident_exercise(
                contract, exercise.model_copy(update=changes), blueprint
            )


def test_unknown_task_and_stale_timeline():
    with pytest.raises(ValueError, match="Unknown network task"):
        network_binding.canonical_network_answer(
            "unknown", build_network_contract(SEED)
        )
    contract = build_network_incident_timeline_contract(SEED)
    stale = {
        "version": "v26",
        "contract_sha256": contract.digest,
        "candidate_sha256": "0" * 64,
        "base_selection": {},
    }
    with pytest.raises(ValueError, match="identity mismatch"):
        network_incident_timeline_authoring.replay_network_incident_timeline_selection(
            {},
            contract,
            [],
            stale,
            run_identity={"prompt_version": "fr-nsi-written-2027-v27"},
        )


def test_incident_requires_a_delay_even_with_matching_oracles(monkeypatch):
    module = network_incident_contract
    data = module.build_network_reasoning_contract(SEED).to_dict()
    data["change"]["new_cost"] = data["links"][2][2]
    data["expected"]["after"] = data["expected"]["before"]
    monkeypatch.setattr(
        module,
        "build_network_reasoning_contract",
        lambda _: SimpleNamespace(to_dict=lambda: data),
    )
    with pytest.raises(ValueError, match="no delayed packet"):
        module._facts(SEED)


@pytest.mark.parametrize("module", [loan_exercise, system_case_prose, tree_case_prose])
def test_case_allocations_require_exact_credit_strings(module):
    with pytest.raises(ValueError, match=r"allocation|six points"):
        module.render_case(SEED, total=6)


@pytest.mark.parametrize("module", [system_case_prose, tree_case_prose])
def test_non_json_candidates_are_rejected(module):
    candidate = module.render_case(SEED)
    candidate["title"] = {"unexpected"}
    assert module.verify_candidate(candidate, SEED) is False


def test_synthesis_requires_a_registered_family_and_replayable_data():
    with pytest.raises(ValueError, match="Unknown synthesized"):
        synthesized_authoring.blueprint("unknown", SEED)
    raw, evidence = synthesized_authoring.author("recursive", SEED, references=[])
    evidence["task_sha256"] = object()
    with pytest.raises(ValueError, match="Malformed synthesized"):
        synthesized_authoring.replay("recursive", SEED, [], raw, evidence)


def test_exercise_level_timing_cannot_override_paper_duration(monkeypatch, tmp_path):
    package = synthesize(tmp_path)
    # A changed exercise and its derived blueprint agree internally, but together
    # with the other two exercises they no longer fit the national time budget.
    original = system_case_prose.render_case

    def longer_exercise(*args, **kwargs):
        exercise = original(*args, **kwargs)
        exercise["minutes"] += 1
        exercise["questions"][0]["estimated_minutes"] += 1
        return exercise

    monkeypatch.setattr(system_case_prose, "render_case", longer_exercise)
    with pytest.raises(ValueError, match="Invalid V33 assessment structure"):
        synthesized_pipeline.validate(package)


def test_tree_insertion_preserves_existing_subtrees(monkeypatch):
    source = tree_case_families._source("rank", SEED)
    source["insertions"][0][2:] = ["r", "left"]
    monkeypatch.setattr(tree_case_families, "_source", lambda *_: source)
    with pytest.raises(ValueError, match="overwrite"):
        tree_case_families.build_case(SEED)


@pytest.mark.parametrize(
    "weight,reason", [("changed", "Invalid routing link"), (15, "Converged route")]
)
def test_route_enumeration_rechecks_converged_links(monkeypatch, weight, reason):
    original = system_case_families._walk_oracle

    def stale_routes(links, initial, destination, rounds):
        result = original(links, initial, destination, rounds)
        if rounds == 3:
            # Simulate a topology change after distance validation, before the
            # independent enumeration of all routes to the destination.
            links[-1][2] = weight
        return result

    monkeypatch.setattr(system_case_families, "_walk_oracle", stale_routes)
    with pytest.raises(ValueError, match=reason):
        system_case_families._routing()


@pytest.mark.parametrize(
    "case,expected",
    [
        (
            {"kind": "python_trace", "code": "result = not []", "variable": "result"},
            True,
        ),
        (
            {
                "kind": "sql",
                "schema": "CREATE TABLE stock(q INTEGER);",
                "rows": {"stock": [[7], [2]]},
                "query": "UPDATE stock SET q = q - 1 WHERE q > 5",
                "result_query": "SELECT q FROM stock ORDER BY q",
            },
            [[2], [6]],
        ),
        (
            {
                "kind": "shortest_path",
                "start": "A",
                "end": "D",
                "edges": [["A", "B", 4], ["A", "C", 1], ["C", "B", 1], ["B", "D", 5]],
            },
            7,
        ),
    ],
)
def test_execution_results_are_typed_and_ordered(case, expected):
    result = verification.verify_contract({**case, "expected": expected})
    assert result == {"state": "passed", "passed": True, "actual": expected}
    assert type(result["actual"]) is type(expected)


@pytest.mark.parametrize("bits", ["", "012", "1" * 65, True])
def test_binary_input_is_a_bounded_bit_string(bits):
    result = verification.verify_contract(
        {"kind": "binary", "input": bits, "expected": 1}
    )
    assert result["state"] == "failed"
    assert "binaire" in result["reason"]


@pytest.mark.parametrize(
    "kind,reason",
    [
        ("tree_construction_contract", "construction"),
        ("route_family_contract", "famille de trajet"),
        ("graph_tree", "graphe/arbre"),
    ],
)
def test_artifacts_cannot_claim_unrelated_task_ids(kind, reason):
    if kind == "graph_tree":
        _, contract = _setup()
        task_id = "1z"
    else:
        contract = build_graph_two_outage_contract(SEED)
        task_id = "1a"
    result = verification.verify_contract(
        {"kind": kind, "contract": contract.to_dict(), "task_id": task_id}
    )
    assert result["state"] == "failed"
    assert reason in result["reason"]


def test_unknown_task_cannot_be_executed_as_deterministic():
    assert verification.verify_contract({"kind": "other"})["state"] == "unresolved"
    with pytest.raises(ValueError, match="Contrat de tâche inconnu"):
        verification._task_expected("other", {})
