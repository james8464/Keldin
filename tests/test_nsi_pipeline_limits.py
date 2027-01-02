"""Adversarial replay and publication tests for NSI authoring contracts."""

import json
import re
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from Backend.Core.france import graph_tree_authoring as author
from Backend.Core.france import llm_pipeline as llm
from Backend.Core.france import pipeline, runtime
from tests import test_french_closed_prose_authoring as closed
from tests import test_french_graph_tree_authoring as graph
from tests import test_french_pipeline_boundaries as archived
from tests.test_french_database_reconciliation_pdf import _TextDocument
from tests.test_french_llm_pipeline import Client, generate, raw_exercise
from tests.test_nsi_corpus_boundaries import reviewed as reviewed

package_for = archived.package_for
printed = archived.printed


class RepairClient(graph.ReviewClient):
    def __init__(self, *, always_reject=False):
        super().__init__()
        self.always_reject = always_reject
        self.repairs = 0

    def generate_json(self, prompt):
        if prompt.startswith("Contrôle indépendant") and self.always_reject:
            self.alignment_calls = 0
        if prompt.startswith("Répare une sélection"):
            self.repairs += 1
            question = json.loads(prompt.split("\nDONNÉES_JSON\n", 1)[1])["question"]
            return dict(
                question, question_form_id="1a-q2" if self.repairs == 1 else "1a-q1"
            )
        reply = super().generate_json(prompt)
        if prompt.startswith("Répare la question"):
            self.repairs += 1
            reply["prompt"] += f" Justification {self.repairs}."
        return reply


@pytest.fixture(scope="module", params=["graph", "closed"])
def draft(request, tmp_path_factory):
    task, contract = graph._setup()
    if request.param == "closed":
        identity = closed._identity()
        path = tmp_path_factory.mktemp("selection") / "draft.json"
        raw, parts = author.author_closed_prose_parts(
            closed.SelectionClient(), task, contract, [], path, run_identity=identity
        )
        selections = [part["response"] for part in parts["parts"]]
        evaluate = pipeline.evaluate_closed_prose_draft
        replay = pipeline.replay_closed_prose_evidence
        inputs = (raw, selections)
    else:
        identity = graph._run_identity()
        raw, parts = graph.author_parts_without_draft(
            graph.PartClient(), task, contract
        )
        evaluate = pipeline.evaluate_graph_tree_draft
        replay = pipeline.replay_graph_tree_evidence
        inputs = (raw,)

    def build(client, record):
        return evaluate(*deepcopy(inputs), task, contract, [], [], client, record)

    exercise, evidence = build(RepairClient(), {})
    evidence["part_evidence"] = parts

    def verify(record):
        return replay(exercise, record, task, contract, [], [], identity)

    assert verify(evidence)
    return build, verify, exercise, evidence


def test_no_change_cannot_repair_rejected_graph_question():
    task, contract = graph._setup()
    raw, _ = graph.author_parts_without_draft(graph.PartClient(), task, contract)
    question = raw["questions"][0]
    with pytest.raises(ValueError, match="rien changé"):
        author.apply_graph_tree_repair(raw, "1a", deepcopy(question), contract)
    replacement = dict(question, prompt=question["prompt"] + " Justifier la réponse.")
    revised, record = author.apply_graph_tree_repair(raw, "1a", replacement, contract)
    assert revised["questions"][0] == replacement
    assert revised["questions"][1:] == raw["questions"][1:]
    assert record["before_sha256"] != record["after_sha256"]


@pytest.mark.parametrize(
    "field,reason",
    [
        ("references", "Références|Preuve du texte"),
        ("targeted_repairs", "Historique de réparation"),
        ("initial_candidate", "Brouillon initial"),
        ("replacement_sha256", "Chaîne de réparation"),
        ("question_id", "sans refus individuel"),
        ("after_sha256", "Empreinte de réparation"),
        ("candidate_sha256", "Candidat"),
        ("question_alignment", "Alignement"),
    ],
)
def test_replay_rejects_changed_repair(draft, field, reason):
    _, verify, _, saved = draft
    evidence = deepcopy(saved)
    if field == "question_id":
        evidence["targeted_repairs"][0][field] = "1b"
    elif field in {"replacement_sha256", "after_sha256"}:
        evidence["targeted_repairs"][0][field] = "0" * 64
    else:
        evidence.pop(field)
    with pytest.raises(ValueError, match=reason):
        verify(evidence)


def test_third_alignment_refusal_is_terminal(draft):
    build, _, _, _ = draft
    record = {}
    client = RepairClient(always_reject=True)
    with pytest.raises(ValueError, match=r"alignement|capacité|alignée|refus"):
        build(client, record)
    assert client.repairs == len(record["targeted_repairs"]) == 2
    assert "independent_solution" not in record


@pytest.mark.parametrize(
    "change,reason",
    [
        ("key", "Plan de l'exercice"),
        ("curriculum", "capacités obligatoires"),
        ("material", "ressource structurée"),
    ],
)
def test_plan_requires_coverage_of_every_mandatory_element(draft, change, reason):
    _, _, exercise, _ = draft
    task, _ = graph._setup()
    task = deepcopy(task)
    if change == "curriculum":
        task["required_curriculum_codes"].append("unknown")
    if change == "material":
        task["required_material_kind"] = "other"
    with pytest.raises(ValueError, match=reason):
        pipeline._check_exercise_plan(exercise, task, "2" if change == "key" else "1")


def test_closed_candidate_cannot_override_the_selected_text(tmp_path):
    task, contract = closed._setup()
    raw, parts = author.author_closed_prose_parts(
        closed.SelectionClient(),
        task,
        contract,
        [],
        tmp_path / "parts.json",
        run_identity=closed._identity(),
    )
    raw["title"] = "Substitution"
    with pytest.raises(ValueError, match="hors du texte fermé"):
        pipeline._prepare_candidate(
            raw,
            task,
            "1",
            [],
            [],
            contract=contract,
            closed_selections=[p["response"] for p in parts["parts"]],
        )


@pytest.mark.parametrize(
    "change,reason",
    [
        ("candidate", "liaison figure-question"),
        ("deterministic", "Preuves déterministes"),
        ("references", "Références manquantes"),
    ],
)
def test_legacy_replay_rechecks_evidence(draft, change, reason):
    _, _, exercise, saved = draft
    task, _ = graph._setup()
    identity = {
        "prompt_version": "fr-nsi-written-2027-v5"
        if change == "candidate"
        else "fr-nsi-written-2027-v4"
    }
    evidence = deepcopy(saved)
    evidence.pop(change)
    with pytest.raises(ValueError, match=reason):
        pipeline._replay_draft(task, identity, exercise, evidence, [])


def test_sql_table_must_be_linked_even_if_it_is_declared():
    exercise = llm.validate_authored_exercise(raw_exercise("2"), "2")
    changed = archived._replace_first(
        exercise, material_ids=(), prompt="SELECT * FROM donnees"
    )
    with pytest.raises(ValueError, match="relation SQL non reliée"):
        pipeline.require_declared_relations(changed)


def test_tree_premise_distinguishes_unknown_root_from_unparseable_parent():
    pipeline.require_consistent_tree_premises("ABR avec 3 à gauche.")
    with pytest.raises(ValueError, match="parent analysable"):
        pipeline.require_consistent_tree_premises("ABR avec 3 à gauche du sommet X.")


def test_return_from_nested_function_does_not_exit_the_breadth_first_loop():
    prompt = """La boucle s'arrête prématurément.
```python
if :
```
```python
while file:
    def suivant():
        return file.pop(0)
    sommet = suivant()
    if sommet not in visites:
        visites.append(sommet)
        file.extend(adj[sommet])
```
"""
    with pytest.raises(ValueError, match="arrêt prématuré"):
        pipeline.require_algorithm_premises(prompt, "Oui")


def test_structure_rejects_a_truncated_timetable(package_for):
    package = deepcopy(package_for(17))
    blueprint = package["identity"]["blueprint"]
    package["exercises"][0]["minutes"] -= 1
    package["exercises"][0]["questions"][0]["estimated_minutes"] -= 1
    blueprint[0]["minutes"] -= 1
    blueprint[0]["question_blueprint"][0]["estimated_minutes"] -= 1
    package["content_sha256"] = pipeline.digest(package["exercises"])
    with pytest.raises(ValueError, match="Structure temporelle"):
        pipeline._validate_structure(package, blueprint)


def test_identity_cannot_omit_a_selection_contract(monkeypatch):
    monkeypatch.setattr(pipeline, "_selection_for", lambda *_: None)
    with pytest.raises(ValueError, match="Identité de sélection"):
        pipeline._require_identity_fields({"prompt_version": "fr-nsi-written-2027-v17"})


def test_selection_requires_positive_verification(package_for, tmp_path):
    package = package_for(17)
    identity = package["identity"]
    selection = pipeline._selection_for(identity["prompt_version"], "1")
    raw = deepcopy(package["exercises"][0])
    raw["questions"][0]["verification"] = {"kind": "human"}
    candidate = replace(selection, author=Mock(return_value=(raw, {})))
    with pytest.raises(ValueError, match=selection.rejection):
        pipeline._author_selection(
            candidate,
            None,
            identity["blueprint"][0],
            [],
            identity,
            "1",
            tmp_path / "checkpoint",
            1,
            {},
            [],
        )


def test_draft_cannot_bypass_a_failed_deterministic_check(draft, monkeypatch):
    build, _, _, _ = draft
    monkeypatch.setattr(pipeline, "verify_contract", lambda _: {"state": "failed"})
    with pytest.raises(ValueError, match="Vérification déterministe"):
        build(RepairClient(), {})


@pytest.mark.parametrize("version", [23, 26])
@pytest.mark.parametrize(
    "damage,reason",
    [
        ("material", "materials incomplete"),
        ("context", "premise"),
        ("binding", "unbound"),
        ("evidence", "evidence 3a"),
    ],
)
def test_incident_pdf_has_its_own_evidence_checks(
    printed, monkeypatch, version, damage, reason
):
    path, exercises, _ = printed(version, False)
    exercise = exercises[2]
    # Isolate the print verifier from the earlier catalogue validation.
    guard = (
        "validate_network_incident_exercise"
        if version == 23
        else "validate_network_incident_timeline_exercise"
    )
    monkeypatch.setattr(runtime, guard, lambda *a, **k: None)
    if damage == "material":
        exercise = exercise.model_copy(update={"materials": exercise.materials[:-1]})
    elif damage == "context":
        exercise = exercise.model_copy(update={"context": "Autre situation."})
    elif damage == "binding":
        exercise = archived._replace_first(exercise, verification={})
    else:
        exercise = archived._replace_first(exercise, material_ids=())
    with pytest.raises(ValueError, match=reason):
        archived.check_printed(version, 3, path, exercise, False)


def test_incident_print_checks_data_even_if_catalogue_accepts(printed, monkeypatch):
    path, exercises, _ = printed(23, False)
    first, *others = exercises[2].materials
    material = first.model_copy(update={"rows": first.rows[:-1]})
    exercise = exercises[2].model_copy(update={"materials": (material, *others)})
    monkeypatch.setattr(runtime, "validate_network_incident_exercise", lambda *_: None)
    with pytest.raises(ValueError, match="material links differs"):
        archived.check_printed(23, 3, path, exercise, False)


def test_solution_question_labels_must_start_on_their_own_lines(printed, monkeypatch):
    path, exercises, pages = printed(19, True)
    changed = [page.replace("\n2a.", "\n 2a.") for page in pages]
    assert changed != pages
    monkeypatch.setattr(runtime.pymupdf, "open", lambda _: _TextDocument(changed))
    with pytest.raises(ValueError, match="question section missing"):
        archived.check_printed(19, 2, path, exercises[1], True)


def test_route_graph_must_precede_its_first_question(printed, monkeypatch):
    path, exercises, pages = printed(30, False)
    contract = runtime._graph_pdf_contract("fr-nsi-written-2027-v30", archived.SEED)
    manifest = runtime.graph_edge_manifest(contract.to_dict()["graph"])

    source = r"\s+".join(re.escape(word) for word in manifest.split())
    changed = [re.sub(source, "", page) for page in pages]
    assert changed != pages
    changed.append(manifest)
    monkeypatch.setattr(runtime.pymupdf, "open", lambda _: _TextDocument(changed))
    with pytest.raises(ValueError, match="graph source outside"):
        archived.check_printed(30, 1, path, exercises[0], False)


def test_author_cannot_classify_a_transport_error_as_a_review_refusal(tmp_path):
    class MisclassifiedClient(Client):
        def generate_request(self, request):
            self.requests.append(request)
            raise llm.SemanticReviewRefusal("phase incorrecte", details={})

    client = MisclassifiedClient()
    with pytest.raises(llm.SemanticReviewRefusal, match="phase incorrecte"):
        generate(tmp_path, client)
    assert len(client.requests) == 1


def test_repair_prompt_requires_its_original_schema_separator(monkeypatch):

    monkeypatch.setattr(
        llm,
        "exercise_request",
        lambda *a, **k: Mock(prompt="Schéma absent"),
    )
    scope = {"references": [], "primary_topic": "structures-donnees"}
    with pytest.raises(AssertionError, match="schema suffix"):
        llm._round_request(
            Client(), scope, 1, "1", 2, set(), False, {"reason": "question"}
        )


@pytest.mark.parametrize(
    "change,reason",
    [
        ("allocation", "Allocation NSI"),
        ("kind", "non pris en charge"),
        ("human", "ne doit pas déclarer"),
    ],
)
def test_semantic_validation_is_independent_of_provider_schema(
    monkeypatch, change, reason
):
    # Model and archive contracts must remain fail-closed if a provider loosens its wire schema.
    monkeypatch.setattr(
        llm, "exercise_request", lambda *a, **kw: Mock(schema={"type": "object"})
    )
    raw = raw_exercise()
    if change == "allocation":
        raw["minutes"] = 69
    elif change == "kind":
        raw["questions"][0]["verification"] = {"kind": "new_contract"}
    else:
        raw["questions"][0]["verification"] = {"kind": "human", "passed": True}
    with pytest.raises(ValueError, match=reason):
        llm.validate_authored_exercise(raw, "1")


def test_non_list_blind_issues_cannot_advance_to_review(monkeypatch):
    monkeypatch.setattr(llm, "_solution_schema", lambda _: {"type": "object"})

    class MalformedClient(Client):
        def generate_request(self, request):
            self.requests.append(request)
            return {"issues": "aucune"}

    exercise = llm.validate_authored_exercise(raw_exercise(), "1")
    client = MalformedClient()
    with pytest.raises(ValueError, match="Réserves invalides"):
        llm._review(client, exercise, 42, [])
    assert len(client.requests) == 1


def test_replayed_review_still_requires_a_mapping_with_a_permissive_schema(
    monkeypatch, tmp_path
):
    package = generate(tmp_path, Client())
    exercise = llm.validate_package(package)[0]
    review = dict(package["reviews"][0], question_review=[])
    monkeypatch.setattr(llm, "_review_schema", lambda *a, **kw: {})
    with pytest.raises(ValueError, match="Contrôle invalide"):
        llm._validate_review(exercise, review)


def test_repair_cannot_add_an_unplanned_subject(reviewed):
    path, baseline, finding = reviewed

    def extend(raw):
        code, domain = next(
            (code, domain)
            for code, (domain, _) in llm.CURRICULUM_OBJECTIVES.items()
            if domain not in raw["topics"]
        )
        raw["topics"].append(domain)
        raw["questions"][0]["curriculum_codes"].append(code)

    with pytest.raises(ValueError, match="exercice révisé a changé"):
        llm.generate(
            index_path=path,
            seed=42,
            client=Client(mutate=extend),
            repair_package=baseline,
            repair_findings=(finding,),
        )


def test_tokenizer_rejects_explicit_lexical_error_tokens(monkeypatch):
    # Some Python versions return ERRORTOKEN instead of raising TokenError.
    token = llm.tokenize.TokenInfo(llm.tokenize.ERRORTOKEN, "'", (1, 0), (1, 1), "'")
    monkeypatch.setattr(llm.tokenize, "generate_tokens", lambda _: iter([token]))
    with pytest.raises(ValueError, match="audit lexical incomplet"):
        llm._audit_python_tokens("'")


@pytest.mark.parametrize("version,number", [(21, 2), (24, 2), (26, 3)])
def test_print_requires_typed_tables_even_when_serialization_matches(
    printed, monkeypatch, version, number
):
    path, exercises, _ = printed(version, False)
    exercise = exercises[number - 1]
    first, *others = exercise.materials
    untyped = SimpleNamespace(
        id=first.id, title=first.title, model_dump=first.model_dump
    )
    changed = exercise.model_copy(update={"materials": (untyped, *others)})
    if version == 26:
        monkeypatch.setattr(
            runtime, "validate_network_incident_timeline_exercise", lambda *a, **k: None
        )
        validate = runtime.validate_network_incident_timeline_pdf
        contract = runtime._network_pdf_contract("v26", archived.SEED)
    else:
        validate = (
            runtime.validate_database_audit_pdf
            if version == 21
            else runtime.validate_database_reconciliation_pdf
        )
        contract = runtime._database_pdf_contract(f"v{version}", archived.SEED)
    with pytest.raises(ValueError, match="Expected a table"):
        validate(path, contract, exercise=changed, correction=False)
