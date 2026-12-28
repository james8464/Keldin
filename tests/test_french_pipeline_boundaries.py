"""Archived NSI replay, question ownership and printed evidence boundaries."""

import re
from copy import deepcopy
from functools import lru_cache

import pytest

from Backend.Core.france import pipeline, runtime
from Backend.Core.france.rendering import render_assessment
from tests.test_french_database_reconciliation_pdf import _TextDocument
from tests.test_nsi_pipeline import ControlledTwoOutageFrenchClient, make_index

SEED = 270100


@pytest.fixture(scope="module")
def package_for(tmp_path_factory):
    root = tmp_path_factory.mktemp("nsi-boundary")
    index = root / "sources.sqlite"
    make_index(index)

    @lru_cache
    def build(version):
        package = pipeline.generate_assessment(
            index_path=index,
            client=ControlledTwoOutageFrenchClient(),
            seed=SEED,
            checkpoint=root / f"v{version}.json",
            contract_graph_tree=True,
            contract_authoring_version=f"v{version}",
        )
        assert pipeline.validate_package(package)["structural_checks"] == "passed"
        return package

    return build


@pytest.mark.parametrize(
    "change,reason",
    [
        ("schema", "Schéma"),
        ("policy", "Schéma"),
        ("digest", "Identité d'évaluation"),
        ("seed", "Plan d'évaluation"),
        ("plan", "Plan d'évaluation"),
        ("history", "Historique d'originalité"),
        ("exercise", "Nombre d'exercices"),
        ("evidence", "Preuves incomplètes"),
        ("hash", "Exercise evidence hash"),
        ("passed", "evidence does not replay"),
        ("degree", "evidence does not replay"),
    ],
)
def test_archive_rejects_changed_replay_fields(package_for, change, reason):
    p = deepcopy(package_for(17))
    if change == "schema":
        p["schema_version"] = 2.0
    elif change == "policy":
        p["assessment_policy"] = "unsupported"
    elif change == "digest":
        p["identity"]["model_digest"] = ""
    elif change == "seed":
        p["identity"]["seed"] = True
    elif change == "plan":
        p["identity"]["blueprint"].pop()
    elif change == "history":
        p["originality_history"] = [" "]
    elif change == "exercise":
        p["exercises"].pop()
        p["content_sha256"] = pipeline.digest(p["exercises"])
    elif change == "evidence":
        p["evidence"].pop()
    elif change == "hash":
        p["evidence"][0]["exercise_sha256"] = "0" * 64
    elif change == "passed":
        p["evidence"][0]["deterministic"][0]["passed"] = 1
    else:
        facts = p["evidence"][0]["deterministic"][0]["actual"]
        facts["degree"] = float(facts["degree"])
    with pytest.raises(ValueError, match=reason):
        pipeline.validate_package(p)


@pytest.fixture(scope="module")
def printed(package_for, tmp_path_factory):
    root = tmp_path_factory.mktemp("printed")

    @lru_cache
    def build(version, correction):
        package = package_for(version)
        exercises = [
            runtime.NSIExercise.model_validate(raw) for raw in package["exercises"]
        ]
        path = root / f"v{version}-{correction}.pdf"
        render_assessment(
            path,
            exercises,
            correction=correction,
            human_readable_graph_titles=version >= 27,
            coherent_material_flow=version >= 28,
        )
        with runtime.pymupdf.open(path) as pdf:
            pages = [page.get_text() for page in pdf]
        return path, exercises, pages

    return build


# Each release introduced a different printed contract for the named exercise.
VALIDATORS = {
    (14, 1): runtime.validate_contract_pdf,
    (14, 2): runtime.validate_database_contract_pdf,
    (14, 3): runtime.validate_network_contract_pdf,
    (17, 1): runtime.validate_graph_tree_depth_contract_pdf,
    (17, 2): runtime.validate_database_depth_contract_pdf,
    (17, 3): runtime.validate_network_depth_contract_pdf,
    (19, 2): runtime.validate_database_reasoning_pdf,
    (19, 3): runtime.validate_network_reasoning_contract_pdf,
    (20, 1): runtime.validate_graph_resilience_pdf,
    (23, 1): runtime.validate_graph_route_trace_pdf,
    (23, 3): runtime.validate_network_incident_pdf,
    (25, 1): runtime.validate_graph_two_outage_pdf,
    (26, 3): runtime.validate_network_incident_timeline_pdf,
    (30, 1): runtime.validate_graph_two_outage_pdf,
}


def check_printed(version, number, path, exercise, correction):
    prompt = f"fr-nsi-written-2027-v{version}"
    if number == 1:
        contract = runtime._graph_pdf_contract(prompt, SEED)
    elif number == 2:
        contract = runtime._database_pdf_contract(
            runtime.database_pdf_contract_version(prompt), SEED
        )
    else:
        contract = runtime._network_pdf_contract(
            runtime.network_pdf_contract_version(prompt), SEED
        )
    options = (
        {"coherent_material_flow": True, "human_readable_titles": True}
        if version == 30
        else {}
    )
    VALIDATORS[version, number](
        path, contract, exercise=exercise, correction=correction, **options
    )


@pytest.mark.parametrize("version,number", VALIDATORS)
@pytest.mark.parametrize("correction", [False, True])
def test_archived_printed_contracts(printed, version, number, correction):
    path, exercises, _ = printed(version, correction)
    check_printed(version, number, path, exercises[number - 1], correction)


def _replace_first(exercise, **fields):
    first = exercise.questions[0].model_copy(update=fields)
    return exercise.model_copy(update={"questions": (first, *exercise.questions[1:])})


# The question text and marking key are independent of their layout. Rebind just
# one field of the expected exercise, keeping the rendered pages unchanged.
PRINTED_QUESTIONS = [
    (14, 1),
    (14, 2),
    (14, 3),
    (17, 1),
    (17, 2),
    (17, 3),
    (19, 3),
    (20, 1),
    (23, 1),
    (25, 1),
    (30, 1),
]


@pytest.mark.parametrize("version,number", PRINTED_QUESTIONS)
@pytest.mark.parametrize(
    "change,reason",
    [
        ("identity", "exercise|Exercice"),
        ("prompt", "prompt|Consigne"),
        ("answer", "answer|Réponse"),
        ("criterion", "credit|rubric|Crédit"),
        ("leaked_answer", "leaked|révélée"),
        ("leaked_credit", "leaked|revealed|révélé"),
    ],
)
def test_printed_questions_cannot_be_rebound_or_give_away_credit(
    printed, version, number, change, reason, monkeypatch
):
    correction = change in {"answer", "criterion"}
    path, exercises, pages = printed(version, correction)
    exercise = exercises[number - 1].model_copy(deep=True)
    first = exercise.questions[0]
    if change == "identity":
        exercise = exercise.model_copy(update={"id": "9"})
    elif change == "prompt":
        exercise = _replace_first(exercise, prompt="Consigne de substitution.")
    elif change == "answer":
        exercise = _replace_first(exercise, answer="Autre réponse.")
    elif change == "criterion":
        credit = first.marking[0].model_copy(update={"criterion": "Autre critère."})
        exercise = _replace_first(exercise, marking=(credit, *first.marking[1:]))
    else:
        leak = first.answer if change == "leaked_answer" else first.marking[0].criterion
        pages = [*pages, leak]
    monkeypatch.setattr(runtime.pymupdf, "open", lambda _: _TextDocument(pages))
    with pytest.raises(ValueError, match=reason):
        check_printed(version, number, path, exercise, correction)


@pytest.mark.parametrize(
    "version,number",
    [(14, 3), (17, 1), (17, 2), (17, 3), (19, 3), (20, 1), (23, 1), (25, 1), (30, 1)],
)
def test_exercise_heading_must_identify_the_correct_credit(
    printed, version, number, monkeypatch
):
    path, exercises, pages = printed(version, False)
    changed = [
        page.replace(f"Exercice {number} (", f"Activité {number} (") for page in pages
    ]
    assert changed != pages
    monkeypatch.setattr(runtime.pymupdf, "open", lambda _: _TextDocument(changed))
    with pytest.raises(ValueError, match=r"heading|credit"):
        check_printed(version, number, path, exercises[number - 1], False)


@pytest.mark.parametrize("version", [14, 17, 20, 23, 25, 30])
@pytest.mark.parametrize(
    "change", ["graph", "tree", "missing_title", "repeated_question"]
)
def test_graph_and_tree_tables_preserve_facts_and_order(
    printed, version, change, monkeypatch
):
    path, exercises, pages = printed(version, False)
    graph_title = "Réseau pondéré des postes"
    if change == "graph":
        changed = [
            page.replace(graph_title + "\n", graph_title + "\n99\n") for page in pages
        ]
    elif change == "tree":
        changed = [
            re.sub(r"(Arbre des identifiants[^\n]*\n)", r"\g<1>99\n", page)
            for page in pages
        ]
    elif change == "missing_title":
        changed = [page.replace(graph_title, "Autre figure") for page in pages]
    else:
        changed = [*pages, "1a. Question répétée"]
    assert changed != pages
    monkeypatch.setattr(runtime.pymupdf, "open", lambda _: _TextDocument(changed))
    with pytest.raises(
        ValueError, match=r"figure|Figure|graph|table|Table|tree|material|question"
    ):
        check_printed(version, 1, path, exercises[0], False)


@pytest.mark.parametrize("version", [14, 23, 25, 30])
def test_graph_question_labels_are_ordered_and_complete(printed, version, monkeypatch):
    path, exercises, pages = printed(version, False)
    swapped = [
        page.replace("\n1a.", "\nXX.")
        .replace("\n1b.", "\n1a.")
        .replace("\nXX.", "\n1b.")
        for page in pages
    ]
    assert swapped != pages
    monkeypatch.setattr(runtime.pymupdf, "open", lambda _: _TextDocument(swapped))
    with pytest.raises(ValueError, match=r"ordre|Ordre|out of order"):
        check_printed(version, 1, path, exercises[0], False)


@pytest.mark.parametrize("version", [23, 26])
@pytest.mark.parametrize(
    "change,reason",
    [
        ("materials", "premise or materials differ|differs from catalogue"),
        ("binding", "differs from catalogue"),
        ("evidence", "differs from catalogue"),
        ("duplicate", "question 3b missing"),
        ("separate", "stage 3a"),
        ("premises", "premise|differs from catalogue"),
    ],
)
def test_incident_evidence_remains_in_the_correct_phase(
    printed, version, change, reason, monkeypatch
):
    path, exercises, pages = printed(version, False)
    exercise = exercises[2]
    if change == "materials":
        exercise = exercise.model_copy(update={"materials": exercise.materials[:-1]})
    elif change == "binding":
        exercise = _replace_first(exercise, verification={})
    elif change == "evidence":
        exercise = _replace_first(exercise, material_ids=())
    elif change == "duplicate":
        pages = [*pages, "3b. Question répétée"]
    elif change == "separate":
        before, after = "\n".join(pages).split("\n3a.", 1)
        pages = [before, "", "3a." + after]
    else:
        exercise = exercise.model_copy(update={"context": "Aucun fait."})
    monkeypatch.setattr(runtime.pymupdf, "open", lambda _: _TextDocument(pages))
    with pytest.raises(ValueError, match=reason):
        check_printed(version, 3, path, exercise, False)


@pytest.mark.parametrize(
    "version,index", [(16, 1), (17, 0), (18, 2), (20, 0), (21, 1), (24, 1)]
)
def test_successive_plans_reject_unrecognised_inherited_allocations(
    version, index, monkeypatch
):
    previous = f"_tasks_for_seed_v{version - 1}"
    tasks = getattr(pipeline, previous)(SEED)
    tasks[index]["technical_points"] = "7"
    monkeypatch.setattr(pipeline, previous, lambda _: tasks)
    with pytest.raises(ValueError, match=r"Unsupported .* allocation"):
        getattr(pipeline, f"_tasks_for_seed_v{version}")(SEED)


@pytest.mark.parametrize(
    "selector", [pipeline._database_selection_key, pipeline._network_selection_key]
)
def test_unknown_selection_has_no_default_contract(selector):
    with pytest.raises(ValueError, match=r"Unsupported"):
        selector("unknown")


@pytest.mark.parametrize("credit", [None, [], [None], [{"points": "invalid"}]])
def test_schema_failures_are_distinct_from_allocation_drift(credit):
    assert not pipeline._invalid_marking_allocation(
        {"marking": credit}, {"points": "1"}
    )
    with pytest.raises(ValueError, match=r"manquante|Métadonnées"):
        pipeline.assemble_planned_question(
            {"points": "1"}, None if credit is None else {"points": "bad"}
        )


@pytest.fixture(scope="module")
def authored(tmp_path_factory):
    from tests.test_french_llm_pipeline import Client, generate

    return generate(tmp_path_factory.mktemp("authored"), Client())


@pytest.mark.parametrize(
    "defect,reason",
    [
        ("absent", "Paquet V36 absent"),
        ("exercises", "Trois exercices"),
        ("curriculum_plan", "Plan des domaines"),
        ("authoring_attempts", "Historique de rédaction"),
        ("review", "Contrôle indépendant absent"),
        ("notes", "Décisions sans réserve"),
        ("source", "Source française non officielle"),
        ("page", "Référence française invalide"),
    ],
)
def test_recomputed_digest_cannot_hide_missing_or_contradictory_evidence(
    authored, defect, reason
):
    from Backend.Core.france import llm_pipeline as llm

    pkg = deepcopy(authored)
    if defect == "absent":
        pkg = {}
    else:
        if defect == "review":
            pkg["reviews"][0] = {}
        elif defect == "notes":
            pkg["reviews"][0]["blind_issue_dispositions"] = {}
        elif defect in {"source", "page"}:
            reference = pkg["curriculum_plan"][0]["references"][0]
            if defect == "source":
                reference["url"] = "https://example.org/doc"
            else:
                reference["page"] = True
        else:
            pkg[defect].pop()
        pkg["identity"]["content_sha256"] = llm._digest(
            {k: v for k, v in pkg.items() if k != "identity"}
        )
    with pytest.raises(ValueError, match=reason):
        llm.validate_package(pkg)


def test_reference_scope_requires_both_categories_and_consistent_content(authored):
    from Backend.Core.france import llm_pipeline as llm

    row = authored["curriculum_plan"][0]
    reference = row["references"][0]
    with pytest.raises(ValueError, match=r"Programme et sujet"):
        llm._validate_references(
            [reference, {**reference, "page": reference["page"] + 1}]
        )
    with pytest.raises(ValueError, match=r"Contenu contradictoire"):
        llm._reference_union(
            [row, {"references": [{**reference, "text": "Contenu modifié"}]}]
        )


@pytest.mark.parametrize(
    "seed,model,reason",
    [(True, "model", "Graine"), (42, " ", "Identité du fournisseur")],
)
def test_invalid_model_or_seed_cannot_start_requests(tmp_path, seed, model, reason):
    from Backend.Core.france import llm_pipeline as llm
    from tests.test_french_llm_pipeline import Client

    client = Client()
    client.model = model
    with pytest.raises(ValueError, match=reason):
        llm.generate(index_path=tmp_path / "absent.sqlite", client=client, seed=seed)
    assert not client.requests
