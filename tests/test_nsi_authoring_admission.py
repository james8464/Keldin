"""Reject structurally invalid source contracts and inconsistent author checkpoints."""

import json
import runpy
import signal
import sys
from contextlib import nullcontext
from copy import deepcopy
from hashlib import sha256
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from Backend.Core.france import database_authoring as db
from Backend.Core.france import database_contract as sql
from Backend.Core.france import expanded_pipeline as expanded
from Backend.Core.france import graph_tree_authoring as author
from Backend.Core.france import graph_tree_contract as graph
from Backend.Core.france import occitanie_case_study as activity
from Backend.Core.france.pipeline import _tasks_for_seed
from tests import test_french_closed_prose_authoring as closed
from tests import test_french_database_authoring as database
from tests import test_french_graph_tree_authoring as parts
from tests.test_french_expanded_pipeline import generate

SEED = 270100


@pytest.fixture
def request_db(tmp_path):
    task = _tasks_for_seed(SEED)[1]
    contract = sql.build_database_contract(SEED)
    path = tmp_path / "draft.json"

    def submit(client):
        return db.author_database_selection(
            client, task, contract, [], path, run_identity=database._identity()
        )

    def replay(evidence):
        return db.replay_database_selection(
            task, contract, [], evidence, run_identity=database._identity()
        )

    return path, submit, replay


@pytest.mark.parametrize(
    "mutation,reason",
    [
        ("attempt", "failed response"),
        ("missing_attempt", "failed response"),
        ("gap", "failed response"),
        ("candidate", "candidate hash"),
        ("identity", "identity mismatch"),
        ("three", "failure evidence"),
        ("failure_hash", "failed response"),
        ("missing", "failure evidence"),
    ],
)
def test_database_retry_evidence_is_checked_on_replay(request_db, mutation, reason):
    _, submit, replay = request_db
    raw, saved = submit(database.SelectionClient([{}, {}, database._selection()]))
    assert replay(saved) == raw
    assert submit(database.SelectionClient([])) == (raw, saved)
    first = saved["failed_attempts"][0]
    if mutation == "missing":
        saved.pop("failed_attempts")
    elif mutation == "identity":
        saved["task_sha256"] = "stale"
    elif mutation == "candidate":
        saved["accepted"]["candidate_sha256"] = "stale"
    elif mutation == "three":
        saved["failed_attempts"].append(dict(first, attempt=3))
    elif mutation == "failure_hash":
        first["response"] = {"changed": True}
    elif mutation == "missing_attempt":
        first.pop("attempt")
    else:
        first["attempt"] = True if mutation == "attempt" else 2
    with pytest.raises(ValueError, match=reason):
        replay(saved)


def test_database_resume_validates_failure_before_calling_provider(request_db):
    path, submit, _ = request_db
    prompt = db.database_selection_prompt(
        _tasks_for_seed(SEED)[1], sql.build_database_contract(SEED), []
    )
    client = Mock(
        last_transport_attempts=[
            {
                "attempt": 1,
                "prompt_sha256": sha256(prompt.encode()).hexdigest(),
                "raw_response": "{",
                "raw_response_sha256": sha256(b"{").hexdigest(),
                "stop_reason": "length",
                "error": "incomplete",
            }
        ]
    )
    client.generate_json.side_effect = [{}, InterruptedError()]
    with pytest.raises(InterruptedError):
        submit(client)
    original = path.read_bytes()
    saved = json.loads(original)
    assert (
        saved["failed_attempts"][0]["transport_attempts"]
        == client.last_transport_attempts
    )
    saved["failed_attempts"][0]["response_sha256"] = "stale"
    path.write_text(json.dumps(saved))
    retry = database.SelectionClient([database._selection()])
    with pytest.raises(ValueError, match="failed response"):
        submit(retry)
    assert not retry.calls
    path.write_bytes(original)
    _, saved = submit(retry)
    assert len(retry.calls) == len(saved["failed_attempts"]) == 1


def test_database_exhaustion_persists_across_resume(request_db):
    path, submit, _ = request_db
    client = Mock(last_transport_attempts=[])
    client.generate_json.side_effect = ValueError()
    for _ in range(2):
        with pytest.raises(ValueError, match="three attempts"):
            submit(client)
    assert client.generate_json.call_count == 3
    assert [f["attempt"] for f in json.loads(path.read_text())["failed_attempts"]] == [
        1,
        2,
        3,
    ]
    path.write_text("null")
    with pytest.raises(ValueError, match="identity changed"):
        submit(client)


@pytest.mark.parametrize(
    "change,reason",
    [
        ("missing", "Invalid database tables"),
        ("field", "table field"),
        ("columns", "columns"),
        ("count", "row count"),
        ("dimensions", "Nonrectangular"),
        ("key", "primary key"),
        ("agent", "agent value"),
        ("categorie", "category value"),
        ("status", "incident status"),
        ("balance", "not observable"),
        ("target", "begin open"),
        ("sql", "bounded update"),
    ],
)
def test_database_contract_checks_shapes_types_and_observable_faults(change, reason):
    data = sql.build_database_contract(SEED).to_dict()
    tables = data["tables"]
    agents = tables["agent"]
    incidents = tables["incident"]["rows"]
    if change == "missing":
        tables.pop("categorie")
    elif change == "field":
        agents["notes"] = []
    elif change == "columns":
        agents["columns"].reverse()
    elif change == "count":
        agents["rows"].pop()
    elif change == "dimensions":
        agents["rows"][0].pop()
    elif change == "key":
        agents["rows"][0][0] = True
    elif change in ("agent", "categorie"):
        tables[change]["rows"][0][1] = "A1"
    elif change == "status":
        incidents[0][3] = "inconnu"
    elif change == "balance":
        incidents[1][3] = "ouvert"
    elif change == "target":
        incidents[0][3] = "clos"
    else:
        data["update_sql"] = "UPDATE incident SET statut='clos'"
    with pytest.raises(ValueError, match=reason):
        sql.DatabaseContract.from_dict(data)


@pytest.mark.parametrize(
    "factory,identifier",
    [(sql.build_database_contract, "2"), (graph.build_graph_tree_contract, "1")],
)
def test_boolean_seed_is_not_an_exercise_identity(factory, identifier):
    with pytest.raises(ValueError, match="Unsupported"):
        factory(True, identifier)


@pytest.mark.parametrize(
    "change,reason",
    [
        ("identity", "identity"),
        ("missing", "Missing graph"),
        ("extra", "Unexpected graph"),
        ("directed", "graph material"),
        ("count", "graph edges"),
        ("endpoint", "graph edge"),
        ("weight", "graph edge"),
        ("repeat", "Duplicate graph"),
        ("separate", "Disconnected graph"),
        ("tree", "BST material"),
        ("rows", "BST rows"),
        ("row", "BST row"),
        ("root", "BST root"),
        ("parent", "BST parent"),
        ("order", "order violation"),
    ],
)
def test_graph_contract_requires_a_connected_network_and_ordered_tree(change, reason):
    data = graph.build_graph_tree_contract(SEED, "1").to_dict()
    network = data["graph"]
    edges = network["edges"]
    tree = data["tree"]
    root = tree["rows"][0]
    if change == "identity":
        data["seed"] = True
    elif change == "missing":
        data.pop("graph")
    elif change == "extra":
        data["metadata"] = {}
    elif change == "directed":
        network["directed"] = 0
    elif change == "count":
        edges.clear()
    elif change == "endpoint":
        edges[0][0] = []
    elif change == "weight":
        edges[0][2] = True
    elif change == "repeat":
        a, b, w = edges[0]
        edges.append([b, a, w])
    elif change == "separate":
        network["edges"] = [edge for edge in edges if "F" not in edge]
    elif change == "tree":
        tree["columns"].reverse()
    elif change == "rows":
        tree["rows"].pop()
    elif change == "row":
        root[0] = True
    elif change == "root":
        tree["insert_key"] = root[0]
    elif change == "parent":
        root[1] = root[0]
    else:
        root[1], root[2] = root[2], root[1]
    with pytest.raises(ValueError, match=reason):
        graph.GraphTreeContract.from_dict(data)


def test_debug_exercise_requires_the_exact_trusted_fault(monkeypatch):
    with pytest.raises(ValueError, match="Unknown trusted"):
        graph._run_trusted_bfs("pass", {})
    with pytest.raises(ValueError, match="did not fail"):
        graph._debug_case({"A": []})
    monkeypatch.setattr(
        graph, "_run_trusted_bfs", Mock(side_effect=NameError("different name"))
    )
    with pytest.raises(ValueError, match="Unexpected debugging"):
        graph._debug_case({"A": []})


def test_incomplete_provider_identities_are_rejected():
    with pytest.raises(ValueError, match="Incomplete database"):
        db._identity({}, sql.build_database_contract(SEED), [], {})
    with pytest.raises(ValueError, match="incomplète"):
        author._run_identity_hash({})


@pytest.mark.parametrize("index", [True, False, 1.0, -1, 3])
def test_transport_retry_accepts_only_known_integer_positions(index):
    with pytest.raises(ValueError, match="tentative invalide"):
        author.french_retry_prompt("Question", index)


@pytest.mark.parametrize("invalid_part", ["", "AB", "D", None])
def test_failed_part_names_are_atomic(invalid_part):
    with pytest.raises(ValueError, match="Partie NSI inconnue"):
        author.part_response_schema(invalid_part)
    with pytest.raises(ValueError, match="Preuve d'échec"):
        author._check_failed_attempts([{"part": invalid_part, "error": "refus"}])


@pytest.mark.parametrize(
    "change,reason",
    [
        ("title", "Titre ou contexte"),
        ("count", "Deux questions"),
        ("format", "non structurée"),
        ("plan", "incompatible avec le plan"),
    ],
)
def test_graph_part_approval_requires_complete_planned_questions(change, reason):
    task, contract = parts._setup()
    request = author._part_request("A", task, contract, [])
    response = parts.PartClient().generate_json(
        author.part_prompt("A", task, contract, [])
    )
    if change == "title":
        response["title"] = " "
    elif change == "count":
        response["questions"].pop()
    elif change == "format":
        response["questions"][0] = None
    else:
        response["questions"][0]["estimated_minutes"] += 1
    with pytest.raises(ValueError, match=reason):
        author._check_part("A", response, request)


@pytest.fixture(params=["parts", "selections"])
def saved_graph(request, tmp_path):
    task, contract = parts._setup()
    path = tmp_path / "saved.json"
    if request.param == "parts":
        build = author.author_graph_tree_parts
        replay = author.replay_graph_tree_parts
        identity = parts._run_identity()
        client = parts.PartClient()
    else:
        build = author.author_closed_prose_parts
        replay = author.replay_closed_prose_parts
        identity = closed._identity()
        client = closed.SelectionClient()

    def resume():
        return build(client, task, contract, [], path, run_identity=identity)

    def verify(state):
        return replay(task, contract, [], state, run_identity=identity)

    raw, state = resume()
    assert verify(state) == raw
    return path, resume, verify, state, client


@pytest.mark.parametrize(
    "damage,reason",
    [
        ("null", "Identité"),
        ("identity", "Identité"),
        ("array", "Structure"),
        ("part", "Preuve"),
    ],
)
def test_inconsistent_graph_checkpoint_is_never_resumed(saved_graph, damage, reason):
    path, resume, _, state, client = saved_graph
    if damage == "null":
        state = None
    elif damage == "identity":
        state["task_sha256"] = "new"
    elif damage == "array":
        state["parts"] = {}
    else:
        state["parts"][0] = None
    path.write_text(json.dumps(state))
    before = path.read_bytes()
    with pytest.raises(ValueError, match=reason):
        resume()
    assert len(client.calls) == 3
    assert path.read_bytes() == before


@pytest.mark.parametrize(
    "change,reason", [("failed_attempts", "Preuve d'échec"), ("parts", "Trois")]
)
def test_replay_rejects_incomplete_graph_evidence(saved_graph, change, reason):
    _, _, verify, state, _ = saved_graph
    state[change] = None
    with pytest.raises(ValueError, match=reason):
        verify(state)


def test_graph_repair_targets_a_real_question_and_changes_it():
    task, contract = parts._setup()
    raw, _ = parts.author_parts_without_draft(parts.PartClient(), task, contract)
    with pytest.raises(ValueError, match="introuvable"):
        author.apply_graph_tree_repair(raw, "1x", {}, contract)
    with pytest.raises(ValueError, match="inconnue"):
        author.question_selection_schema("1x")
    _, state = author.author_closed_prose_parts(
        closed.SelectionClient(),
        task,
        contract,
        [],
        None,
        run_identity=closed._identity(),
    )
    choices = [part["response"] for part in state["parts"]]
    first = choices[0]["questions"][0]
    with pytest.raises(ValueError, match="introuvable"):
        author.apply_closed_prose_repair(choices, "1x", first, task, contract)
    with pytest.raises(ValueError, match="rien changé"):
        author.apply_closed_prose_repair(choices, "1a", deepcopy(first), task, contract)


def test_lower_bound_seed_uses_in_range_legacy_family(monkeypatch):
    source = Mock(return_value=(0, 123, []))
    monkeypatch.setattr(expanded.retained, "_source", source)
    seed = -(2**63)
    family, source_seed, _ = expanded._source(seed)
    legacy = source.call_args.args[0]
    assert seed <= legacy < seed + expanded.retained.FAMILY_COUNT
    assert (
        family
        == legacy % expanded.retained.FAMILY_COUNT
        == seed % expanded.FAMILY_COUNT
    )
    assert source_seed == 123


@pytest.mark.parametrize(
    "error", [KeyboardInterrupt(), InterruptedError("cancel"), ValueError("invalid")]
)
def test_v35_preserves_refusals_and_resumes_only_valid_state(
    tmp_path, monkeypatch, error
):
    with monkeypatch.context() as patch:
        patch.setattr(expanded, "_build", Mock(side_effect=error))
        with pytest.raises(type(error)):
            generate(tmp_path)
    path = tmp_path / "checkpoint-270104.json"
    state = json.loads(path.read_text())
    assert state["package"] is None
    assert state["failures"] == [
        {"error": str(error), "cancelled": not isinstance(error, ValueError)}
    ]
    recovered = generate(tmp_path)
    assert expanded.validate(recovered)["structural_checks"] == "passed"
    state["failures"][0]["cancelled"] = 1
    path.write_text(json.dumps(state))
    with pytest.raises(ValueError, match="checkpoint identity"):
        generate(tmp_path)


def test_v35_valid_package_cannot_be_moved_between_checkpoints(tmp_path):
    generate(tmp_path)
    path = tmp_path / "checkpoint-270104.json"
    state = json.loads(path.read_text())
    state["package"] = generate(tmp_path, seed=270103)
    path.write_text(json.dumps(state))
    with pytest.raises(ValueError, match="another request"):
        generate(tmp_path)
    with pytest.raises(ValueError, match="Malformed"):
        expanded.validate({"identity": {}})


def test_v35_source_order_is_checked_independently(tmp_path, monkeypatch):
    family, seed, exercises = expanded._source(270104)
    monkeypatch.setattr(
        expanded, "_source", lambda _: (family, seed, list(reversed(exercises)))
    )
    with pytest.raises(ValueError, match="Invalid V35 paper structure"):
        generate(tmp_path)


class Pages(list):
    @property
    def page_count(self):
        return len(self)


@pytest.fixture(scope="module")
def worksheet(tmp_path_factory):
    path = activity.generate_case_study(tmp_path_factory.mktemp("worksheet"))[
        "question_paper"
    ]
    with activity.pymupdf.open(path) as pdf:
        return path, [
            (page.get_text(), page.get_text("dict"), page.rect) for page in pdf
        ]


@pytest.mark.parametrize(
    "change,reason",
    [
        ("empty", "aucune page"),
        ("notice", "mention"),
        ("table", "tableau"),
        ("order", "désordonnées"),
        ("code", "traitement Python"),
        ("size", "format A4"),
        ("folio", "pagination"),
        ("margin", "marges"),
    ],
)
def test_activity_rechecks_printed_pages(worksheet, monkeypatch, change, reason):
    path, original = worksheet
    pages = Pages()
    for text, layout, rect in original:
        if change == "empty":
            break
        if change == "notice":
            text = text.replace("Occitanie", "Région")
        elif change == "table":
            text = text.replace(activity.PINNED_IDS[0], "missing")
        elif change == "order":
            text = text.replace("\n6. ", "\n7. ")
        elif change == "code":
            text = text.replace("def indexer", "def autre")
        elif change == "size":
            rect = SimpleNamespace(width=300, height=400)
        elif change == "folio":
            text = text.replace("Page ", "Feuille ")
        else:
            layout = {"blocks": []}
        page = SimpleNamespace(rect=rect)
        page.get_text = lambda mode="text", text=text, layout=layout: (
            layout if mode == "dict" else text
        )
        pages.append(page)
    monkeypatch.setattr(activity.pymupdf, "open", lambda _: nullcontext(pages))
    with pytest.raises(ValueError, match=reason):
        activity.validate_case_pdf(path, correction=False)


def test_activity_does_not_publish_code_wider_than_page(tmp_path, monkeypatch):
    monkeypatch.setattr(activity, "BAD_INDEX", "x" * 500)
    with pytest.raises(ValueError, match="largeur"):
        activity.generate_case_study(tmp_path)
    assert not list(tmp_path.iterdir())


def test_activity_cli_reports_invalid_destination(tmp_path, monkeypatch, capsys):
    invalid = tmp_path / "file"
    invalid.write_text("preserve")
    monkeypatch.setattr(sys, "argv", ["activity", "--output", str(invalid)])
    with pytest.raises(SystemExit) as result:
        runpy.run_path(activity.__file__, run_name="__main__")
    assert result.value.code == 1
    assert "occitanie_case_study_failed" in capsys.readouterr().out
    assert invalid.read_text() == "preserve"


def test_activity_signal_handler_cancels_and_restores_previous_handler(
    tmp_path, monkeypatch
):
    previous = signal.getsignal(signal.SIGTERM)

    def interrupt(_):
        handler = signal.getsignal(signal.SIGTERM)
        assert callable(handler)
        handler(signal.SIGTERM, None)

    monkeypatch.setattr(activity, "generate_case_study", interrupt)
    assert activity.handle_generate_case_study(SimpleNamespace(output=tmp_path)) == 130
    assert signal.getsignal(signal.SIGTERM) == previous
