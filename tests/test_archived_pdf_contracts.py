"""Exercise historical NSI contract routing and independently damaged PDFs."""

from unittest.mock import Mock

import pytest

from Backend.Core.france import runtime
from Backend.Core.france.rendering import _AssessmentStory, render_assessment
from tests.test_french_network_incident_pdf import _exercise as incident
from tests.test_french_network_incident_timeline_pdf import _exercise as timeline

SEED = 270100


@pytest.mark.parametrize(
    "version,graph,database,network,revision",
    [
        (21, "resilience", "audit", "reasoning_contract", None),
        (22, "route_trace", "audit", "reasoning_contract", None),
        (23, "route_trace", "audit", "incident", None),
        (24, "route_trace", "reconciliation", "incident", None),
        (25, "two_outage", "reconciliation", "incident", None),
        (26, "two_outage", "reconciliation", "incident_timeline", 1),
        *[
            (v, "two_outage", "reconciliation", "incident_timeline", 2)
            for v in range(27, 32)
        ],
    ],
)
@pytest.mark.parametrize("large_print", [True, False])
def test_archive_routes_each_exercise_to_its_own_validator(
    version, graph, database, network, revision, large_print, monkeypatch, tmp_path
):
    prompt = f"fr-nsi-written-2027-v{version}"
    db = runtime.database_pdf_contract_version(prompt)
    net = runtime.network_pdf_contract_version(prompt)
    kinds = [f"graph_{graph}", f"database_{database}", f"network_{network}"]
    checks = [Mock() for _ in kinds]
    for kind, check in zip(kinds, checks, strict=True):
        monkeypatch.setattr(runtime, f"validate_{kind}_pdf", check)
    contracts = [
        runtime._graph_pdf_contract(prompt, SEED),
        runtime._database_pdf_contract(db, SEED),
        runtime._network_pdf_contract(net, SEED),
    ]
    exercises = [object(), object(), object()]
    path = tmp_path / "archive.pdf"
    runtime._validate_exercise_documents(
        path,
        exercises,
        correction=True,
        graph_tree_contract=contracts[0],
        database_contract=contracts[1],
        network_contract=contracts[2],
        database_pdf_version=db,
        network_pdf_version=net,
        human_readable_graph_titles=True,
        large_print=large_print,
    )
    for index, check in enumerate(checks):
        flags = {}
        if index == 0 and graph == "two_outage":
            flags = dict(
                human_readable_titles=True,
                coherent_material_flow=version >= 28 and not large_print,
            )
        if index == 2 and revision:
            flags = dict(revision=revision)
        check.assert_called_once_with(
            path, contracts[index], correction=True, exercise=exercises[index], **flags
        )


@pytest.mark.parametrize("missing", ["graph tree", "database", "network"])
def test_incomplete_pdf_contract_is_refused(missing, monkeypatch, tmp_path):
    contracts = {
        "graph tree": runtime.build_graph_two_outage_contract(SEED),
        "database": runtime.build_database_reconciliation_contract(SEED),
        "network": runtime.build_network_incident_contract(SEED),
    }
    contracts[missing] = None
    monkeypatch.setattr(runtime, "validate_graph_two_outage_pdf", Mock())
    monkeypatch.setattr(runtime, "validate_database_reconciliation_pdf", Mock())
    with pytest.raises(ValueError, match=f"Missing {missing} contract"):
        runtime._validate_exercise_documents(
            tmp_path / "partial.pdf",
            [None] * 3,
            correction=False,
            graph_tree_contract=contracts["graph tree"],
            database_contract=contracts["database"],
            network_contract=contracts["network"],
            database_pdf_version="v24",
            network_pdf_version="v23",
            human_readable_graph_titles=False,
            large_print=False,
        )


@pytest.mark.parametrize(
    "factory,build,validate",
    [
        (
            incident,
            runtime.build_network_incident_contract,
            runtime.validate_network_incident_pdf,
        ),
        (
            timeline,
            runtime.build_network_incident_timeline_contract,
            runtime.validate_network_incident_timeline_pdf,
        ),
    ],
)
@pytest.mark.parametrize(
    "defect,correction,error",
    [
        ("title", False, "heading or material missing"),
        ("context", False, "printed premise differs"),
        ("table", False, "table links differs"),
        ("prompt", False, "prompt 3a differs"),
        ("role", False, "answer role 3a invalid"),
        ("answer", True, "answer 3a missing"),
        ("criterion", True, "criterion 3a missing"),
        ("credit", True, "credit 3a missing"),
        ("answer_leak", False, "answer 3a leaked"),
        ("criterion_leak", False, "criterion 3a leaked"),
    ],
)
def test_printed_exercise_must_match_the_verified_source(
    tmp_path, factory, build, validate, defect, correction, error, monkeypatch
):
    verified = factory()
    raw = verified.model_dump(mode="json")
    first = raw["questions"][0]
    material = raw["materials"][0]
    if defect == "title":
        material["title"] = "Autre tableau"
    elif defect == "context":
        raw["context"] = "Un autre contexte."
    elif defect == "table":
        material["rows"][0][-1] = "99"
    elif defect in {"prompt", "answer"}:
        first[defect] = "Un autre texte."
    elif defect == "criterion":
        first["marking"][0]["criterion"] = "Un autre critère."
    elif defect == "credit":
        # Simulate a printing error without corrupting the verified mark total.
        monkeypatch.setattr(
            _AssessmentStory, "point_label", staticmethod(lambda value: "0,50 point")
        )
    elif defect.endswith("_leak"):
        leak = (
            first["answer"]
            if defect == "answer_leak"
            else first["marking"][0]["criterion"]
        )
        first["prompt"] += " " + leak
    path = tmp_path / "changed.pdf"
    rendered = verified.model_validate(raw)
    render_assessment(path, [rendered], correction=correction or defect == "role")
    with pytest.raises(ValueError, match=error):
        validate(path, build(SEED), correction=correction, exercise=verified)
