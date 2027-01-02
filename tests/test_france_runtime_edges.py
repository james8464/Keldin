"""Publication races and independent checks of printed NSI database contracts."""

import signal
from types import SimpleNamespace

import pytest
from reportlab.pdfgen.canvas import Canvas

from Backend.Core.france import runtime
from Backend.Core.france.rendering import render_assessment
from tests.test_french_database_reconciliation_pdf import _TextDocument
from tests.test_nsi_pipeline import (
    ControlledDatabaseAuditFrenchClient,
    ControlledReconciliationFrenchClient,
    make_index,
)


@pytest.mark.parametrize(
    "language,x,text,message",
    [
        ("en-GB", 30, "18 points 2 points non officiel", "PDF français invalide"),
        ("fr-FR", 30, "18 points 2 points", "Crédits ou statut"),
        ("fr-FR", 190, "18 points 2 points non officiel", "Texte hors page"),
        ("fr-FR", 10, "18 points 2 points non officiel", None),
    ],
)
def test_french_pdf_requires_visible_credits_and_status(
    tmp_path, language, x, text, message
):
    path = tmp_path / "credits.pdf"
    pdf = Canvas(str(path), pagesize=(200, 200), lang=language)
    pdf.drawString(x, 100, text)
    pdf.save()
    if message:
        with pytest.raises(ValueError, match=message):
            runtime.validate_pdf(path)
    else:
        runtime.validate_pdf(path)


@pytest.mark.parametrize(
    "change,message",
    [
        ("model", "modèle a changé"),
        ("implementation", "programme a changé"),
        ("index", "références ont changé"),
        ("before_render", "programme a changé"),
        ("invalid_flag", "explicit Boolean"),
        ("excluded", "exclusions require"),
    ],
)
def test_publication_drift_is_atomic(tmp_path, monkeypatch, change, message):
    index = tmp_path / "index.sqlite"
    index.write_bytes(b"initial")
    output = tmp_path / "saved"
    args = SimpleNamespace(
        assessment="fr-bac-general-nsi-written-2027",
        reference_index=index,
        output=output,
        provider="application-owned" if change == "before_render" else "ollama",
        seed=270100,
        model="local",
        ollama_url="http://127.0.0.1:11434",
        repeat_practice=1 if change == "invalid_flag" else False,
        exclude_family=["saved"] if change == "excluded" else [],
        large_print=False,
    )
    events = []
    monkeypatch.setattr(
        runtime, "emit", lambda event, **data: events.append((event, data))
    )
    monkeypatch.setattr(runtime, "model_identity", lambda *_: "model-v1")
    monkeypatch.setattr(runtime, "implementation_identity", lambda: "initial")
    monkeypatch.setattr(runtime, "choose_fresh_seed", lambda seed, **_: seed)
    package = {
        "identity": {
            "implementation_sha256": "changed"
            if change == "before_render"
            else "initial"
        }
    }
    monkeypatch.setattr(runtime, "generate_assessment", lambda **_: package)
    monkeypatch.setattr(runtime, "validate_package", lambda _: None)

    def render(args, staging, package, seed):
        assert change in {"model", "implementation", "index"}
        if change == "model":
            monkeypatch.setattr(runtime, "model_identity", lambda *_: "model-v2")
        elif change == "implementation":
            monkeypatch.setattr(runtime, "implementation_identity", lambda: "changed")
        else:
            index.write_bytes(b"reindexed")
        subject = staging / "subject.pdf"
        subject.write_bytes(b"staged")
        return {"subject": subject}, False

    monkeypatch.setattr(runtime, "_render_catalogue_documents", render)
    previous = signal.getsignal(signal.SIGTERM)
    assert runtime.handle_generate_assessment(args) == 1
    assert signal.getsignal(signal.SIGTERM) == previous
    assert len(events) == 1 and events[0][0] == "error"
    assert message in events[0][1]["message"]
    assert not list(output.glob(".nsi-*"))
    assert not list(output.glob("nsi-2027-*"))


@pytest.fixture(scope="module", params=["v21", "v24"])
def database_pdf(request, tmp_path_factory):
    version = request.param
    root = tmp_path_factory.mktemp(version)
    index = root / "index.sqlite"
    make_index(index)
    if version == "v21":
        client = ControlledDatabaseAuditFrenchClient()
        contract = runtime.build_database_audit_contract(270100)
        validate = runtime.validate_database_audit_pdf
    else:
        client = ControlledReconciliationFrenchClient()
        contract = runtime.build_database_reconciliation_contract(270100)
        validate = runtime.validate_database_reconciliation_pdf
    package = runtime.generate_assessment(
        index_path=index,
        client=client,
        seed=270100,
        checkpoint=root / "checkpoint.json",
        contract_graph_tree=True,
        contract_authoring_version=version,
    )
    exercises = [
        runtime.NSIExercise.model_validate(raw) for raw in package["exercises"]
    ]
    path = root / "paper.pdf"
    render_assessment(path, exercises, correction=False)
    validate(path, contract, correction=False, exercise=exercises[1])
    with runtime.pymupdf.open(path) as pdf:
        text = "\n".join(page.get_text() for page in pdf)
    return path, contract, validate, exercises, text


@pytest.mark.parametrize(
    "damage,error",
    [
        ("heading", "heading"),
        ("label", "question 2a missing"),
        ("order", "questions out of order"),
        ("source", "source .*misplaced|source tables not before"),
        ("working", "wrong phase|misplaced"),
        ("solution", "answer leaked"),
        ("marker", "answer or rubric role leaked|correction leaked"),
        ("prompt", "prompt 2a missing"),
        ("sql", "faulty source missing"),
    ],
)
def test_damaged_database_paper(database_pdf, monkeypatch, damage, error):
    path, contract, validate, exercises, text = database_pdf
    exercise = exercises[1]
    if damage == "heading":
        changed = text.replace("Exercice 2 (", "Activité 2 (")
    elif damage == "label":
        changed = text + "\n2a. Doublon"
    elif damage == "order":
        changed = (
            text.replace("\n2a.", "\nZZ.")
            .replace("\n2b.", "\n2a.")
            .replace("\nZZ.", "\n2b.")
        )
    elif damage in {"source", "working"}:
        title = exercise.materials[0 if damage == "source" else -1].title
        changed = text.replace(title, "Autre titre") + "\n" + title
    elif damage == "solution":
        changed = text + "\n" + contract.to_dict()["group_sql"]
    elif damage == "marker":
        changed = text + "\nRéponse attendue"
    elif damage == "prompt":
        word = exercise.questions[0].prompt.split()[0]
        before, after = text.split("\n2a.", 1)
        changed = before + "\n2a." + after.replace(word, "Ailleurs", 1)
    else:
        line = contract.to_dict()["faulty_sql"].splitlines()[0]
        changed = text.replace(line, "SELECT NULL")
    assert changed != text
    monkeypatch.setattr(runtime.pymupdf, "open", lambda _: _TextDocument([changed]))
    with pytest.raises(ValueError, match=error):
        validate(path, contract, correction=False, exercise=exercise)


@pytest.mark.parametrize(
    "change,error",
    [
        ("exercise", "exercise differs"),
        ("materials", "material differs"),
    ],
)
def test_database_paper_cannot_be_rebound(database_pdf, change, error):
    path, contract, validate, exercises, _ = database_pdf
    exercise = exercises[1]
    changes = (
        {"id": "3"} if change == "exercise" else {"materials": exercise.materials[:-1]}
    )
    rebound = exercise.model_copy(update=changes)
    with pytest.raises(ValueError, match=error):
        validate(path, contract, correction=False, exercise=rebound)


@pytest.mark.parametrize(
    "change,error", [("value", "credit 2a"), ("page", "answer/rubric 2a separated")]
)
def test_database_credit_cannot_change_value_or_page(
    database_pdf, tmp_path, monkeypatch, change, error
):
    _, contract, validate, exercises, _ = database_pdf
    exercise = exercises[1]
    path = tmp_path / "key.pdf"
    render_assessment(path, exercises, correction=True)
    validate(path, contract, correction=True, exercise=exercise)
    with runtime.pymupdf.open(path) as pdf:
        pages = [page.get_text() for page in pdf]
    rubric = "Barème indicatif — question 2a"
    (index,) = [i for i, text in enumerate(pages) if rubric in text]
    prefix, section = pages[index].split(rubric, 1)
    if change == "page":
        pages[index : index + 1] = [prefix, rubric + section]
    else:
        first = exercise.questions[0]
        label = first.marking[0].points.replace(".", ",") + " point"
        assert label in section
        pages[index] = prefix + rubric + section.replace(label, "9 point", 1)
    monkeypatch.setattr(runtime.pymupdf, "open", lambda _: _TextDocument(pages))
    with pytest.raises(ValueError, match=error):
        validate(path, contract, correction=True, exercise=exercise)


@pytest.mark.parametrize("failure", ["unavailable", "link"])
def test_saved_assessment_rechecked_before_reading(tmp_path, monkeypatch, failure):
    output = tmp_path / "history"
    assert runtime.load_originality_history(output) == []
    bundle = output / "nsi-2027-001"
    bundle.mkdir(parents=True)
    assessment = bundle / "assessment.json"
    assessment.write_text("{}")
    path_type = type(assessment)
    is_symlink = path_type.is_symlink
    checks = []

    def simulate_race(path):
        if path == assessment:
            checks.append(path)
            if failure == "unavailable":
                raise OSError("Assessment removed")
            if len(checks) == 2:
                path.unlink()
                path.symlink_to(tmp_path / "private")
        return is_symlink(path)

    def unexpected_read(*args, **kwargs):
        pytest.fail("Unreadable or redirected history should not be opened")

    monkeypatch.setattr(path_type, "is_symlink", simulate_race)
    monkeypatch.setattr(path_type, "read_text", unexpected_read)
    assert runtime.load_originality_history(output) == []
    assert len(checks) == (1 if failure == "unavailable" else 2)
