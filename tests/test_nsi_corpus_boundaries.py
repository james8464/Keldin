"""Offline NSI source admission and evidence replay at publication boundaries."""

import io
import json
import runpy
import sys
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock
from urllib.error import URLError
from urllib.request import Request

import pytest

from Backend.Core.france import corpus, runtime
from Backend.Core.france import llm_pipeline as llm
from Backend.Core.generation_diagnostics import GenerationEvidenceError
from tests import test_french_corpus
from tests import test_french_pipeline_boundaries as archived
from tests.test_french_database_reconciliation_pdf import _TextDocument
from tests.test_french_isolated_graph_vertex import graph_exercise
from tests.test_french_llm_pipeline import Client, generate, raw_exercise
from tests.test_french_reviewed_redraft import ReviewedClient, rehash
from tests.test_french_sql_source_binding import material

owned_corpus = test_french_corpus.owned_corpus
package_for = archived.package_for
printed = archived.printed

BASE = "https://eduscol.education.gouv.fr/archive/"


def test_discovery_and_redirects_recheck_origins():
    html = """
        <a href="abc/download">NSI</a>
        <p><a>NSI</a></p>
        <a href="//example.org/example.pdf">NSI</a>
        <a href="paper.pdf"><strong>NSI</strong></a>
    """
    target = BASE + "paper.pdf"
    assert corpus.discover_links(html, BASE) == [BASE + "abc/download", target]
    redirect = corpus.OfficialRedirects().redirect_request
    request = Request(BASE)
    assert redirect(request, None, 302, "Found", {}, target).full_url == target
    with pytest.raises(ValueError, match="unapproved host"):
        redirect(request, None, 302, "Found", {}, "https://example.org/paper.pdf")


def test_system_transport_checks_size_before_reading(monkeypatch):
    def write_response(command, **kwargs):
        destination = Path(command[command.index("--output") + 1])
        destination.write_bytes(b"%PDF-1234")

    monkeypatch.setattr(corpus.subprocess, "run", write_response)
    monkeypatch.setattr(corpus, "MAX_BYTES", 8)
    with pytest.raises(ValueError, match="size limit"):
        corpus.download_with_system_trust(BASE)


@pytest.fixture
def discovery():
    row = dict(year=2021, session="Juin", centre="Métropole", description="Jour 1")
    return dict(
        schema_version=1,
        index_rows=2,
        document_links=2,
        unique_urls=2,
        document_url_prefix=BASE,
        source=BASE,
        rows=[
            dict(row, documents=[{"file": name, "format": "standard"}])
            for name in ("a.pdf", "b.pdf")
        ],
    )


@pytest.mark.parametrize(
    "field,value,reason",
    [
        ("schema_version", 2, "schema"),
        ("index_rows", 1, "row count"),
        ("document_links", 1, "link count"),
        ("unique_urls", 1, "unique-link"),
        ("file", None, "missing its filename"),
    ],
)
def test_discovery_requires_consistent_counts(discovery, field, value, reason):
    if field == "file":
        discovery["rows"][0]["documents"][0][field] = value
    else:
        discovery[field] = value
    with pytest.raises(ValueError, match=reason):
        corpus.reconcile_archive_discovery(discovery, [])


def test_discovery_disambiguates_titles_before_pinning(discovery):
    register = corpus.reconcile_archive_discovery(discovery, [])
    a, b = register["documents"]
    assert a["historical_format_note"]
    assert b["id"].startswith(a["id"] + "-")
    assert {a["split"], b["split"]} == {"reference", "holdout"}
    assert register["archive_variants"] == []
    with pytest.raises(ValueError, match="Foundational"):
        corpus.reconcile_archive_discovery(discovery, [a])
    with pytest.raises(ValueError, match="incomplete"):
        corpus.pin_reconciled_hashes(register, {"complete_archive": False})
    acquired = [dict(id=row["id"], sha256="untrusted") for row in (a, b)]
    with pytest.raises(ValueError, match="Invalid acquired hash"):
        corpus.pin_reconciled_hashes(
            register, dict(complete_archive=True, documents=acquired)
        )
    assert "sha256" not in a


@pytest.mark.parametrize("platform", ["linux", "darwin", "direct"])
def test_fresh_reference_transport(owned_corpus, monkeypatch, platform):
    register, output, entry, write = owned_corpus
    write([entry])
    register.write_text(
        json.dumps(
            dict(
                schema_version=1,
                documents=[entry],
                archive_reconciliation=dict(standard_papers=1),
            )
        )
    )
    cache = output / f"{entry['id']}.pdf"
    content = cache.read_bytes()
    cache.unlink()
    opener = Mock()
    response = io.BytesIO(content)
    response.url = entry["url"]
    opener.open.return_value = response
    if platform != "direct":
        opener.open.side_effect = URLError("TLS")
        monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(corpus, "build_opener", Mock(return_value=opener))
    fallback = Mock(return_value=content)
    monkeypatch.setattr(corpus, "download_with_system_trust", fallback)
    report = corpus.ingest(register, output)
    opener.open.assert_called_once()
    if platform == "darwin":
        fallback.assert_called_once_with(entry["url"])
    else:
        fallback.assert_not_called()
    if platform == "linux":
        assert "TLS" in report["failures"][0]["error"]
        assert not cache.exists()
        assert not report["documents"]
    else:
        assert report["complete_archive"]
        assert cache.read_bytes() == content
        assert report["documents"][0]["indexed"]
        assert not report["failures"]


def test_register_version_checked_before_output(tmp_path):
    register = tmp_path / "register.json"
    register.write_text("{}")
    with pytest.raises(ValueError, match="Unsupported French source register"):
        corpus.ingest(register, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_ingest_command_reports_failed_registration(tmp_path, monkeypatch, capsys):
    register = tmp_path / "register.json"
    register.write_text(
        json.dumps(
            dict(
                schema_version=1, documents=[dict(id="paper", url="http://example.org")]
            )
        )
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["corpus", "--register", str(register), "--output", str(tmp_path / "out")],
    )
    with pytest.raises(SystemExit) as result:
        runpy.run_path(corpus.__file__, run_name="__main__")
    assert result.value.code == 1
    assert json.loads(capsys.readouterr().out) == dict(
        downloaded=0,
        failures=[dict(id="paper", error="Source URL has an unapproved host")],
        complete_archive=False,
        duplicates=0,
    )


@pytest.mark.parametrize(
    "documents,reason",
    [
        (None, "list of source documents"),
        ([{}], "Unsafe document"),
        ([{"id": "../other"}], "Unsafe document"),
    ],
)
def test_invalid_ids_rejected_before_ingestion(tmp_path, documents, reason):
    register = tmp_path / "register.json"
    register.write_text(json.dumps(dict(schema_version=1, documents=documents)))
    with pytest.raises(ValueError, match=reason):
        corpus.ingest(register, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_discovery_rejects_repeated_disambiguation_suffix(discovery):
    discovery["rows"].append(discovery["rows"][-1])
    discovery.update(index_rows=3, document_links=3)
    with pytest.raises(ValueError, match="Duplicate document identifier"):
        corpus.reconcile_archive_discovery(discovery, [])


def test_pin_never_overwrites_an_earlier_digest(discovery):
    register = corpus.reconcile_archive_discovery(discovery, [])
    acquired = [dict(id=row["id"], sha256="a" * 64) for row in register["documents"]]
    acquired.append(dict(acquired[0], sha256="b" * 64))
    with pytest.raises(ValueError, match="Duplicate document identifier"):
        corpus.pin_reconciled_hashes(
            register, dict(complete_archive=True, documents=acquired)
        )


def test_duplicate_valid_ids_cannot_remain_indexed(owned_corpus):
    register, output, entry, write = owned_corpus
    write([entry, dict(entry, url=BASE + "different.pdf")])
    report = corpus.ingest(register, output)
    assert report["failures"] == [
        dict(id=entry["id"], error="Duplicate document identifier")
    ]
    assert len(report["documents"]) == 1
    assert not report["documents"][0]["indexed"]
    with corpus.ReferenceIndex(output / "references.sqlite", read_only=True) as index:
        assert not index.connection.execute("SELECT id FROM sources").fetchall()


def test_python_fragments_distinguish_prose_from_incomplete_lexing():
    assert not llm._bare_python_suite(
        "import de données\nif condition:\nsuite sans retrait"
    )
    with pytest.raises(ValueError, match="audit lexical"):
        llm._bare_python_suite("if actif:\n    texte = 'incomplet")


def test_oversized_response_and_absent_mark_plan():
    raw = {"title": "x" * 160001}
    with pytest.raises(ValueError, match="trop volumineux"):
        llm.validate_authored_exercise(raw, "1")
    policy = llm.MARK_PLAN_AUTHORING_POLICY
    with pytest.raises(ValueError, match="Plans de barème"):
        llm._recovery_identity(
            "ollama", "local", 42, False, authoring_schema_policy=policy
        )
    with pytest.raises(ValueError, match="Plan du contenu"):
        llm._read_author_response(raw, "1", large_print=False, schema_policy=policy)
    with pytest.raises(ValueError, match="trop volumineux"):
        llm._read_author_response(
            raw,
            "1",
            large_print=False,
            schema_policy=policy,
            mark_plan=llm.build_mark_plans(42)[0],
        )


def test_printed_sql_relations_must_be_unique():
    raw = raw_exercise("2")
    other = material()
    other.update(id="second", title="Autre relation")
    other["sql"]["table_name"] = "CLIENTS"
    raw["materials"] = [material(), other]
    raw["questions"][1]["material_ids"] = ["second"]
    with pytest.raises(ValueError, match="Relations SQL"):
        llm.validate_authored_exercise(raw, "2")


@pytest.fixture(scope="module")
def rejected(tmp_path_factory):
    client = ReviewedClient(refuse_exercise="2", refuse_rounds=(1, 2))
    with pytest.raises(GenerationEvidenceError) as error:
        generate(tmp_path_factory.mktemp("declined"), client)
    details = error.value.details
    llm.validate_rejected_rounds(details)
    return details


@pytest.mark.parametrize(
    "change,reason",
    [
        ("absent", "Preuve du refus"),
        ("empty", "Historique du refus absent"),
        ("topic", "Plan du refus"),
        ("history", "Historique du refus incohérent"),
        ("record", "Cycle du refus incomplet"),
        ("references", "trop nombreuses"),
    ],
)
def test_rejected_rounds_require_complete_scoped_evidence(rejected, change, reason):
    details = deepcopy(rejected)
    if change == "absent":
        details = None
    elif change == "empty":
        details["exercise_attempts"].clear()
    elif change == "topic":
        details["curriculum_plan"][0]["primary_topic"] = "autre"
    elif change == "history":
        details["exercise_attempts"][0]["rounds"].clear()
    elif change == "record":
        details["exercise_attempts"][0]["rounds"][0].pop("blind_response")
    else:
        refs = details["curriculum_plan"][0]["references"]
        refs.extend([dict(refs[0], page=n) for n in (21, 22)])
    with pytest.raises(ValueError, match=reason):
        llm.validate_rejected_rounds(details)


@pytest.fixture(scope="module")
def reviewed(tmp_path_factory):
    folder = tmp_path_factory.mktemp("reviewed")
    package = generate(folder, Client())
    first, second = package["exercises"][0]["questions"][:2]
    finding = llm.PaperFinding(
        kind="duplicate_demand",
        target_id="1/1",
        peer_id="1/2",
        target_quote=first["prompt"],
        peer_quote=second["prompt"],
        reason="Deux demandes identiques.",
    )
    return folder / "index.sqlite", package, finding


@pytest.mark.parametrize(
    "change,reason",
    [
        ("absent", "Historique initial"),
        ("identity", "Identité de la révision"),
        ("history", "Historique des contrôles incohérent"),
        ("no_change", "aucune révision"),
    ],
)
def test_repair_must_be_bound_to_original_paper(reviewed, change, reason):
    _, baseline, _ = reviewed
    package = deepcopy(baseline)
    if change == "history":
        package["exercise_attempts"][0].pop("exercise_id")
    else:
        package["paper_review_baseline"] = (
            {"identity": {}}
            if change == "identity"
            else baseline
            if change == "no_change"
            else None
        )
    rehash(package)
    with pytest.raises(ValueError, match=reason):
        llm.validate_package(package)


@pytest.mark.parametrize(
    "change,reason",
    [
        ("empty", "Révision ciblée"),
        ("seed", "sujet original"),
        ("unknown", "Exercice à réviser"),
        ("mixed", "sans exercice correspondant"),
    ],
)
def test_repair_scope_checked_before_request(reviewed, change, reason):
    path, baseline, finding = reviewed
    findings = (finding,)
    if change == "empty":
        findings = ()
    elif change == "unknown":
        findings = (finding.model_copy(update={"target_id": "9/1"}),)
    elif change == "mixed":
        findings += (finding.model_copy(update={"target_id": "2/1"}),)
    client = Client()
    with pytest.raises(ValueError, match=reason):
        llm.generate(
            index_path=path,
            seed=43 if change == "seed" else 42,
            client=client,
            repair_package=baseline,
            repair_findings=findings,
        )
    assert not client.requests


def test_reviewed_repair_cannot_rewrite_original_finding(reviewed):
    path, baseline, finding = reviewed
    package = llm.generate(
        index_path=path,
        seed=42,
        client=Client("Nouveau scénario"),
        repair_package=baseline,
        repair_findings=(finding,),
    )
    llm.validate_package(package)
    package["exercise_attempts"][0]["rounds"][0]["refusal"]["content_sha256"] = "0" * 64
    rehash(package)
    with pytest.raises(ValueError, match="Refus du sujet"):
        llm.validate_package(package)


def test_redraft_cannot_reuse_spent_round(tmp_path, reviewed):
    _, _, finding = reviewed
    baseline = generate(tmp_path, ReviewedClient())
    with pytest.raises(ValueError, match="Pas de nouvelle tentative"):
        llm.generate(
            index_path=tmp_path / "index.sqlite",
            seed=42,
            client=Client(),
            repair_package=baseline,
            repair_findings=(finding,),
        )


def test_rejected_first_draft_digest_is_checked(reviewed):
    _, package, _ = reviewed
    exercise = llm.validate_package(package)[0]
    attempt = dict(
        package["authoring_attempts"][0],
        attempts=2,
        rejected=[dict(response={}, response_sha256="0" * 64, issue="titre absent")],
    )
    with pytest.raises(ValueError, match="Premier brouillon"):
        llm._validate_authoring_record(exercise, attempt, "ollama")


@pytest.mark.parametrize(
    "version,number,before,after,reason",
    [
        (14, 1, "clé à insérer", "clé à supprimer", "données d'ABR"),
        (17, 1, "racine", "branche", "root or insertion"),
        (17, 2, "2a.", "2z.", "question label"),
        (19, 2, None, "Partie A", "reasoning phase"),
        (20, 1, None, "if voisin not in visites:", "corrected code"),
        (23, 1, None, "if voisin not in visites:", "corrected code"),
        (25, 1, None, "if voisin not in visites:", "corrected code"),
        (30, 1, None, "def compter_intervalle", "solution code"),
        (25, 1, "Trajet restant", "Trajet initial", "route surface"),
        (25, 1, "est fermée.", "est ouverte.", "closure sequence"),
        (19, 3, None, "Réponse attendue", "role label"),
    ],
)
def test_damaged_subject_text(
    printed, monkeypatch, version, number, before, after, reason
):
    path, exercises, pages = printed(version, False)
    changed = (
        [*pages, after]
        if before is None
        else [page.replace(before, after) for page in pages]
    )
    assert changed != pages
    monkeypatch.setattr(runtime.pymupdf, "open", lambda _: _TextDocument(changed))
    with pytest.raises(ValueError, match=reason):
        archived.check_printed(version, number, path, exercises[number - 1], False)


@pytest.mark.parametrize(
    "version,number,reason",
    [
        (14, 2, "table heading"),
        (17, 2, "table heading"),
        (14, 3, "table heading"),
        (17, 3, "case material"),
    ],
)
def test_missing_first_table_heading(printed, monkeypatch, version, number, reason):
    path, exercises, pages = printed(version, False)
    exercise = exercises[number - 1]
    title = exercise.materials[0].title
    changed = [page.replace(title, "Titre absent") for page in pages]
    assert changed != pages
    monkeypatch.setattr(runtime.pymupdf, "open", lambda _: _TextDocument(changed))
    with pytest.raises(ValueError, match=reason):
        archived.check_printed(version, number, path, exercise, False)


@pytest.mark.parametrize(
    "version,reason",
    [
        (20, "not staged"),
        (23, "outside its phase"),
        (25, "outside its phase"),
        (30, "outside question phase"),
    ],
)
def test_tree_material_cannot_follow_the_last_question(
    printed, monkeypatch, version, reason
):
    path, exercises, pages = printed(version, False)
    title = (
        "Arbre des identifiants" if version == 30 else "Arbre des identifiants — arbre"
    )
    changed = [page.replace(title, "Autre titre") for page in pages] + [title]
    monkeypatch.setattr(runtime.pymupdf, "open", lambda _: _TextDocument(changed))
    with pytest.raises(ValueError, match=reason):
        archived.check_printed(version, 1, path, exercises[0], False)


@pytest.mark.parametrize(
    "version,number,change,reason",
    [
        (14, 1, "answer", "Réponse 1a révélée"),
        (14, 1, "criterion", "Barème 1a révélé"),
        (17, 2, "criterion", "credit|rubric"),
        (17, 3, "title", "material differs"),
        (19, 3, "title", "material differs"),
        (19, 3, "materials", "materials incomplete"),
        (19, 3, "context", "premise differs"),
        (23, 3, "id", "exercise differs"),
        (30, 1, "materials", "material set differs"),
        (30, 1, "catalogue", "catalogue differs"),
        (30, 1, "route", "selection evidence"),
        (30, 1, "tree", "Tree construction evidence"),
    ],
)
def test_printed_material_rebinding(printed, version, number, change, reason):
    path, exercises, _ = printed(version, False)
    exercise = exercises[number - 1].model_copy(deep=True)
    first = exercise.questions[0]
    if change == "answer":
        exercise = archived._replace_first(exercise, answer=first.prompt)
    elif change == "criterion":
        credit = first.marking[0].model_copy(update={"criterion": first.prompt})
        exercise = archived._replace_first(
            exercise, marking=(credit, *first.marking[1:])
        )
    elif change == "materials":
        exercise = exercise.model_copy(update={"materials": exercise.materials[:-1]})
    elif change in ("context", "id"):
        exercise = exercise.model_copy(update={change: "substitution intégrale"})
    elif change in ("title", "catalogue"):
        items = list(exercise.materials)
        i = (
            next(i for i, item in enumerate(items) if item.id == "catalogue_trajets")
            if change == "catalogue"
            else 0
        )
        items[i] = items[i].model_copy(update={"title": "Autre"})
        exercise = exercise.model_copy(update={"materials": tuple(items)})
    else:
        exercise.questions[6 if change == "route" else -1].verification["expected"] = {}
    with pytest.raises(ValueError, match=reason):
        archived.check_printed(version, number, path, exercise, False)


@pytest.mark.parametrize(
    "version,number,field,reason",
    [
        (17, 1, "search_code", "source or graph facts"),
        (17, 2, "faulty_sql", "SQL or Python source"),
        (23, 1, "debug_case", "outside phase"),
        (25, 1, "debug_case", "outside phase"),
        (30, 1, "debug_case", "BFS source"),
        (14, 1, "expected", "Résultat corrigé"),
    ],
)
def test_locked_source_must_appear_intact(
    printed, monkeypatch, version, number, field, reason
):
    correction = field == "expected"
    path, exercises, pages = printed(version, correction)
    prompt = f"fr-nsi-written-2027-v{version}"
    if number == 1:
        data = runtime._graph_pdf_contract(prompt, archived.SEED).to_dict()
    else:
        data = runtime._database_pdf_contract(
            runtime.database_pdf_contract_version(prompt), archived.SEED
        ).to_dict()
    if field == "debug_case":
        line = data[field]["faulty_code"].splitlines()[0]
    elif correction:
        line = runtime.canonical_answer("1a", data[field]["1a"])[:15]
    else:
        line = data[field].splitlines()[0]
    changed = [page.replace(line, "SOURCE ABSENTE") for page in pages]
    assert changed != pages
    monkeypatch.setattr(runtime.pymupdf, "open", lambda _: _TextDocument(changed))
    with pytest.raises(ValueError, match=reason):
        archived.check_printed(version, number, path, exercises[number - 1], correction)


def test_interrupted_failure_recording_stops_generation(reviewed):
    path, _, _ = reviewed

    def recorder(snapshot):
        if snapshot["state"] == "stopped":
            assert snapshot["partial_round"]["phase"] == "review"
            raise InterruptedError("cancel")

    client = ReviewedClient(failure="transport")
    with pytest.raises(InterruptedError, match="cancel"):
        llm.generate(index_path=path, client=client, seed=42, record_round=recorder)
    assert len(client.requests) == 3


def test_failed_paper_repair_does_not_request_another_redraft(reviewed):
    path, baseline, finding = reviewed
    client = ReviewedClient()
    with pytest.raises(llm.SemanticReviewRefusal):
        llm.generate(
            index_path=path,
            seed=42,
            client=client,
            repair_package=baseline,
            repair_findings=(finding,),
        )
    assert len(client.requests) == 3


def test_graph_evidence_cannot_be_rebound_after_parsing():
    exercise = llm.validate_authored_exercise(graph_exercise(), "1")
    question = exercise.questions[0]
    question.verification["directed"] = True
    with pytest.raises(ValueError, match="figure graphe divergent"):
        llm._verify_question(exercise, question, sql_source_binding=True)


@pytest.mark.parametrize(
    "change,reason",
    [
        ("version", "construction version changed"),
        ("expected", "verification 2a changed"),
    ],
)
def test_database_construction_cannot_change_after_printing(printed, change, reason):
    path, exercises, _ = printed(30, False)
    contract = runtime.build_database_reconciliation_contract(archived.SEED)
    exercise = exercises[1].model_copy(deep=True)
    runtime.validate_database_reconciliation_pdf(
        path, contract, exercise=exercise, correction=False
    )
    if change == "version":
        next(q for q in exercise.questions if q.id == "2h").verification[
            "construction_version"
        ] = "v27"
    else:
        exercise.questions[0].verification["expected"] = {}
    with pytest.raises(ValueError, match=reason):
        runtime.validate_database_reconciliation_pdf(
            path, contract, exercise=exercise, correction=False
        )


@pytest.mark.parametrize(
    "change,reason",
    [
        ("credit", "credit leaked"),
        ("cell", "material .* differs"),
        ("answer", "answer 2a leaked"),
    ],
)
def test_database_audit_guards_the_printed_paper(printed, monkeypatch, change, reason):
    path, exercises, pages = printed(21, False)
    exercise = exercises[1]
    contract = runtime.build_database_audit_contract(archived.SEED)
    runtime.validate_database_audit_pdf(
        path, contract, exercise=exercise, correction=False
    )
    if change == "credit":
        pages = [
            *pages,
            runtime.printable_database_criterion(
                exercise.questions[0].marking[0].criterion
            ),
        ]
    elif change == "cell":
        column = exercise.materials[0].columns[0]
        pages = [page.replace(column, "altéré") for page in pages]
    else:
        exercise = archived._replace_first(exercise, answer="Exercice 2")
    monkeypatch.setattr(runtime.pymupdf, "open", lambda _: _TextDocument(pages))
    with pytest.raises(ValueError, match=reason):
        runtime.validate_database_audit_pdf(
            path, contract, exercise=exercise, correction=False
        )


@pytest.mark.parametrize(
    "version,reason",
    [(28, "Two-outage material separated"), (30, "Route selection material separated")],
)
def test_working_table_cannot_be_separated_from_question(
    printed, monkeypatch, version, reason
):
    path, exercises, pages = printed(version, False)
    contract = runtime._graph_pdf_contract(
        f"fr-nsi-written-2027-v{version}", archived.SEED
    )
    separated = [
        part for page in pages for part in page.replace("\n1c.", "\f1c.").split("\f")
    ]
    assert len(separated) == len(pages) + 1
    monkeypatch.setattr(runtime.pymupdf, "open", lambda _: _TextDocument(separated))
    with pytest.raises(ValueError, match=reason):
        runtime.validate_graph_two_outage_pdf(
            path,
            contract,
            exercise=exercises[0],
            correction=False,
            human_readable_titles=True,
            coherent_material_flow=True,
        )


def test_unflagged_exercises_cannot_be_swapped_between_valid_papers(reviewed):
    path, baseline, _ = reviewed
    other = llm.generate(index_path=path, client=Client("Autre contexte"), seed=42)
    other["paper_review_baseline"] = baseline
    rehash(other)
    with pytest.raises(ValueError, match="non signalé"):
        llm.validate_package(other)


def test_network_correction_requires_the_original_credit_value(printed):
    path, exercises, _ = printed(17, True)
    exercise = exercises[2]
    first = exercise.questions[0]
    credit = first.marking[0].model_copy(update={"points": "12"})
    changed = archived._replace_first(exercise, marking=(credit, *first.marking[1:]))
    with pytest.raises(ValueError, match="Network depth credit 3a missing"):
        archived.check_printed(17, 3, path, changed, True)


@pytest.mark.parametrize(
    "change,reason",
    [("expected", "evidence differs"), ("solution", "solution revealed")],
)
def test_tree_construction_checked_independently_of_route(
    printed, monkeypatch, change, reason
):
    path, exercises, pages = printed(29, False)
    exercise = exercises[0].model_copy(deep=True)
    contract = runtime._graph_pdf_contract("fr-nsi-written-2027-v29", archived.SEED)
    if change == "expected":
        exercise.questions[-1].verification["expected"] = {}
    else:
        pages = [*pages, "def compter_intervalle"]
        monkeypatch.setattr(runtime.pymupdf, "open", lambda _: _TextDocument(pages))
    with pytest.raises(ValueError, match=reason):
        runtime.validate_graph_two_outage_pdf(
            path,
            contract,
            exercise=exercise,
            correction=False,
            human_readable_titles=True,
            coherent_material_flow=True,
        )
