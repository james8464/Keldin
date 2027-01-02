"""NSI print verification rejects damaged graph, table and page evidence."""

from types import SimpleNamespace
from typing import Any

import pymupdf
import pytest

from Backend.Core.france import graph_pdf, llm_pdf, table_pdf, whole_case_pdf
from Backend.Core.france.nsi import NSIWeightedGraphMaterial
from tests.test_french_extended_pipeline import generate
from tests.test_french_llm_pdf import exercises


def record(**fields: Any) -> Any:
    return SimpleNamespace(**fields)


GRAPH = NSIWeightedGraphMaterial(
    kind="weighted_graph",
    id="route",
    title="Trajet",
    nodes=("A", "B"),
    edges=(("A", "B", 5),),
    directed=True,
)
LEGACY = "fr-nsi-v36-model-review-v1"


def graph_page(*, labels="AB", number=0, font=10, half_width=4, arrow=True):
    circles = []
    spans = []
    traces = []
    for name in labels:
        x = 50 if name == "A" else 150
        circles.append(
            {"items": [("c",)] * 4, "rect": pymupdf.Rect(x - 16, 34, x + 16, 66)}
        )
        box = (x - half_width, 45, x + half_width, 55)
        spans.append({"text": name, "bbox": box})
        traces.append({"bbox": box, "chars": [(ord(name),)], "size": font})
    drawings = [
        *circles,
        {"rect": pymupdf.Rect(50, 50, 150, 50), "items": [("l", (50, 50), (150, 50))]},
    ]
    if arrow:
        points = [(75, 50), (70, 45), (70, 55)]
        drawings.append(
            {
                "rect": pymupdf.Rect(70, 45, 75, 55),
                "items": [
                    ("l", points[i - 1], point) for i, point in enumerate(points)
                ],
            }
        )

    def get_text(mode):
        if mode == "words":
            return [(*span["bbox"], span["text"]) for span in spans]
        return {"blocks": [{"lines": [{"spans": spans}]}]}

    return record(
        number=number,
        get_drawings=lambda: drawings,
        get_text=get_text,
        get_texttrace=lambda: traces,
    )


def test_graph_connections_and_direction():
    with pytest.raises(ValueError, match="Sommets"):
        graph_pdf.validate_graph([], GRAPH)
    with pytest.raises(ValueError, match="Sens"):
        graph_pdf.validate_graph([graph_page()], GRAPH)
    undirected = GRAPH.model_copy(update={"directed": False, "edges": (("B", "A", 5),)})
    graph_pdf.validate_graph([graph_page(arrow=False)], undirected)


@pytest.mark.parametrize(
    "page_opts,x,reason",
    [
        ({"labels": "A"}, 150, "Sommets"),
        ({}, 140, "Disposition"),
        ({"font": 12}, 150, "illisible"),
        ({"half_width": 15}, 150, "hors de son cercle"),
        ({}, 150, "Sens"),
    ],
)
def test_graph_routing_and_label_guards(page_opts, x, reason):
    route = record(
        start=(50, -50), end=(150, -50), arrow=[(134, -50), (128, -47), (128, -53)]
    )
    geometry = record(
        radius=16,
        font_size=10,
        positions={"A": (50, -50), "B": (x, -50)},
        routes=[route],
    )
    with pytest.raises(ValueError, match=reason):
        graph_pdf.validate_graph([graph_page(**page_opts)], GRAPH, geometry=geometry)


def test_graph_must_be_complete_on_one_page():
    source = [record(materials=[GRAPH])]
    with pytest.raises(ValueError, match="Nombre de sommets"):
        llm_pdf._check_graphs(
            [graph_page(labels="A")], source, [0], print_policy=LEGACY
        )
    with pytest.raises(ValueError, match="séparée"):
        llm_pdf._check_graphs(
            [graph_page(labels="A"), graph_page(labels="B", number=1)],
            source,
            [0],
            print_policy=LEGACY,
        )


def test_source_titles_materials_and_credit():
    exercise = exercises()[1].model_copy(
        update={"title": "Cet exercice présente un tableau."}
    )
    for text in [
        whole_case_pdf._expected(exercise, True),
        llm_pdf._expected_exercise(exercise, True, print_policy=LEGACY),
    ]:
        assert "Cetexerciceprésenteuntableau." in text
        assert "Donnéesducontexte—donnees" in text
        assert "Raisonnementcohérent" in text
    unused = exercise.materials[0].model_copy(update={"id": "unused"})
    with pytest.raises(ValueError, match="sans question"):
        whole_case_pdf._expected(
            exercise.model_copy(update={"materials": (unused,)}), False
        )
    invalid = exercise.model_copy(update={"materials": (record(id="donnees"),)})
    for expected in [whole_case_pdf._expected, llm_pdf._expected_exercise]:
        with pytest.raises(ValueError, match="non pris en charge"):
            expected(invalid, False)
    unsupported = exercise.questions[0].model_copy(
        update={"verification": {"kind": "other"}}
    )
    with pytest.raises(ValueError, match="générique"):
        llm_pdf._expected_exercise(
            exercise.model_copy(update={"questions": (unsupported,)}), False
        )


def table_page(*, separator=None, box=None, count=1, marker=True):
    left, right = table_pdf.LEFT_MARGIN, 600 - table_pdf.RIGHT_MARGIN
    lines = [(x, 100, x, 140) for x in (left, 300, right)]
    lines.extend((left, y, right, y) for y in (100, 120, 140))
    if separator:
        lines.append(separator)
    header = {
        "type": "f",
        "items": [("re", (left, 100, right, 120))],
        "fill": (232 / 255,) * 3,
        "fill_opacity": 1,
    }
    rules = {
        "type": "s",
        "stroke_opacity": 1,
        "items": [
            ("l", pymupdf.Point(x, y), pymupdf.Point(u, v)) for x, y, u, v in lines
        ],
    }

    def get_text(mode):
        if mode == "words":
            return [(left + 12, 200, 130, 212, "1.", 1, 0, 0)] if marker else []
        chars = [{"c": "A", "bbox": box}] * count if box else []
        return {
            "blocks": [
                {
                    "lines": [
                        {
                            "spans": [{"text": "Titre", "chars": chars}],
                            "bbox": (left, 65, 160, 80),
                        }
                    ]
                }
            ]
        }

    return record(
        rect=pymupdf.Rect(0, 0, 600, 800),
        get_drawings=lambda: [header, rules],
        get_text=get_text,
    )


def test_table_evidence_limits():
    with pytest.raises(ValueError, match="glyphes"):
        table_pdf._glyphs(table_page(box=(80, 105, 85, 115), count=100001))
    with pytest.raises(ValueError, match="tracés"):
        table_pdf._grids(record(get_drawings=lambda: [{}] * 10001), 0)


@pytest.mark.parametrize(
    "separator,box,reason",
    [
        ((100, 120, float("inf"), 120), None, "non finies"),
        ((150, 120, 150, 140), None, "colonne"),
        ((120, 130, 280, 130), None, "ligne"),
        (None, (295, 105, 302, 115), "déplacé"),
    ],
)
def test_invalid_table_ink(separator, box, reason):
    with pytest.raises(ValueError, match=reason):
        table_pdf._grids(table_page(separator=separator, box=box), 0)


def test_material_grid_count_and_question_start():
    source = record(id="1", questions=[record(id="1")])

    def check(page, rows):
        return table_pdf.check_material_tables(
            [page],
            [source],
            [(0, 0)],
            [[("Titre", record(id="t", columns=["", ""], rows=rows))]],
        )

    with pytest.raises(ValueError, match="Début"):
        check(table_page(marker=False), [["", ""]])
    with pytest.raises(ValueError, match="absente"):
        check(table_page(), [["", ""], ["", ""]])
    with pytest.raises(ValueError, match="supplémentaire"):
        check(table_page(), [])


def write_page(path, *, width=595.276, body=True, footer=True, headings=()):
    with pymupdf.open() as document:
        document.xref_set_key(document.pdf_catalog(), "Lang", "(fr-FR)")
        page = document.new_page(width=width, height=841.89)
        page.insert_text((50, 80 if body else 780), "18 points 2 points non officiel")
        for index, heading in enumerate(headings):
            page.insert_text((50, 120 + index * 40), heading)
        if footer:
            page.insert_text((50, 800), whole_case_pdf.V34_FOOTER)
            page.insert_text((420, 800), "Page : 1 / 1")
        document.save(path)


def test_invalid_role_policy_and_exercise_order(tmp_path):
    path = tmp_path / "missing.pdf"
    with pytest.raises(ValueError, match="Rôle"):
        whole_case_pdf.validate_whole_case_pdf(path, {}, correction=record())
    with pytest.raises(ValueError, match="Politique"):
        llm_pdf.validate_llm_pdf(path, [], correction=False, print_policy="unknown")
    with pytest.raises(ValueError, match="ordonnés"):
        llm_pdf.validate_llm_pdf(path, exercises()[::-1], correction=False)


@pytest.mark.parametrize(
    "change,reason",
    [
        ({"width": 600}, "A4"),
        ({"body": False}, "sans contenu"),
        ({"footer": False}, "Pied"),
    ],
)
def test_generic_pdf_invalid_page(tmp_path, change, reason):
    path = tmp_path / "generic.pdf"
    write_page(path, **change)
    with pytest.raises(ValueError, match=reason):
        llm_pdf.validate_llm_pdf(path, exercises(), correction=False)


def test_whole_case_page_sequence(tmp_path):
    package = generate(tmp_path)
    path = tmp_path / "whole.pdf"
    headings = [
        whole_case_pdf._heading(whole_case_pdf.NSIExercise.model_validate(raw))
        for raw in package["exercises"]
    ]
    for change, reason in [
        ({"body": False}, "sans contenu"),
        ({}, "En-têtes"),
        ({"headings": headings[::-1]}, "Ordre"),
    ]:
        write_page(path, **change)
        with pytest.raises(ValueError, match=reason):
            whole_case_pdf.validate_whole_case_pdf(path, package, correction=False)


def test_legacy_package_cannot_be_checked_as_whole_case(tmp_path):
    from Backend.Core.france.pipeline import generate_assessment
    from tests.test_nsi_pipeline import ControlledTwoOutageFrenchClient, make_index

    index = tmp_path / "references.sqlite"
    make_index(index)
    package = generate_assessment(
        index_path=index,
        client=ControlledTwoOutageFrenchClient(),
        seed=270100,
        checkpoint=tmp_path / "checkpoint.json",
        contract_graph_tree=True,
        contract_authoring_version="v26",
    )
    with pytest.raises(ValueError, match="sujet complet"):
        whole_case_pdf.validate_whole_case_pdf(
            tmp_path / "missing.pdf", package, correction=False
        )
