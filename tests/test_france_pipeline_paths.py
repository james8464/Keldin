"""Exercise the failure boundaries of French authoring and archived replay."""

import json
from io import BytesIO
from types import SimpleNamespace

import pytest
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Spacer

from Backend.Core.france import pipeline, rendering


@pytest.mark.parametrize("version", range(11, 33))
def test_contract_identities_replay_and_reject_changed_digests(version):
    seed = 270100
    identity = {
        "assessment": {},
        "prompt_version": f"fr-nsi-written-2027-v{version}",
        "implementation_sha256": "c" * 64,
        "seed": seed,
        "provider": "test",
        "model": "synthetic",
        "model_digest": "a" * 64,
        "reference_digest": pipeline.digest([]),
        "blueprint": [],
        "originality_history_digest": pipeline.digest([]),
    }
    for bind, verify in (
        (pipeline._bind_graph_identity, pipeline._verify_graph_identity),
        (pipeline._bind_database_identity, pipeline._verify_database_identity),
        (pipeline._bind_network_identity, pipeline._verify_network_identity),
    ):
        original_keys = set(identity)
        bind(identity, seed, f"v{version}")
        verify(identity, seed)
        for field in identity.keys() - original_keys:
            with pytest.raises(ValueError):
                verify({**identity, field: "tampered"}, seed)
    pipeline._require_identity_fields(identity)
    if version >= 17:
        with pytest.raises(ValueError, match="mixte"):
            pipeline._require_identity_fields({**identity, "foreign_contract": True})


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"seed": True}, "graine entière"),
        ({"contract_authoring_version": "v36"}, "Version"),
        ({"contract_authoring_version": "v13"}, "Version"),
        ({"client": None}, "modèle"),
        ({"previous_texts": [" "]}, "Historique"),
        ({"previous_texts": ["texte"] * 21}, "Historique"),
        ({"previous_texts": ["a" * 100001]}, "Historique"),
    ],
)
def test_invalid_inputs_fail_before_reading_references(tmp_path, overrides, message):
    options = dict(
        index_path=tmp_path / "absent",
        client=SimpleNamespace(model_digest="a" * 64),
        seed=270100,
        checkpoint=tmp_path / "run.json",
    )
    with pytest.raises(ValueError, match=message):
        pipeline.generate_assessment(**{**options, **overrides})
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("exception", [KeyboardInterrupt, InterruptedError])
def test_cancellation_saves_one_failed_attempt_without_retry(tmp_path, exception):
    checkpoint = tmp_path / "run.json"
    state: pipeline._Checkpoint = {
        "identity": {"prompt_version": pipeline.PROMPT_VERSION},
        "accepted": {},
        "failed_attempts": [],
    }

    def cancel(_message):
        raise exception("cancelled")

    with pytest.raises(exception):
        pipeline._generate_exercise(
            client=None,
            task={},
            references=[],
            state=state,
            key="1",
            checkpoint=checkpoint,
            emit=cancel,
            originality_history=[],
        )
    assert json.loads(checkpoint.read_text()) == state
    assert state["accepted"] == {}
    assert state["failed_attempts"] == [
        {"exercise_id": "1", "attempt": 1, "error": "cancelled", "cancelled": True}
    ]


def test_archived_binding_does_not_rewrite_explicit_empty_links():
    raw: dict = {
        "materials": [{"id": "tab1"}],
        "questions": [
            None,
            {},
            {"id": "2a", "prompt": "Graphes tab1 et ?"},
            {"id": "2b", "prompt": "Tableaux tab1", "material_ids": []},
        ],
    }
    legacy, records = pipeline._legacy_bind_explicit_material_ids(raw)
    current, current_records = pipeline.bind_explicit_material_ids(raw)
    assert legacy["questions"][-1]["material_ids"] == []
    assert current["questions"][-1]["material_ids"] == ["tab1"]
    assert records == [{"question_id": "2a", "material_ids": ["tab1"]}]
    assert current_records == [
        *records,
        {"question_id": "2b", "material_ids": ["tab1"]},
    ]
    assert "material_ids" not in raw["questions"][2]
    for bind in (
        pipeline._legacy_bind_explicit_material_ids,
        pipeline.bind_explicit_material_ids,
    ):
        assert bind({}) == ({}, [])


@pytest.mark.parametrize(
    ("evidence", "message"),
    [
        ({"targeted_repairs": [{}] * 3}, "Historique"),
        ({"targeted_repairs": [], "initial_candidate": {}}, "superflu"),
        ({"targeted_repairs": [{}]}, "manquant"),
        ({"targeted_repairs": [{}], "initial_candidate": {}}, "Chaîne"),
        (
            {
                "targeted_repairs": [{"before_sha256": pipeline.digest({})}],
                "initial_candidate": {},
            },
            "Questions",
        ),
    ],
)
def test_invalid_repair_history_is_rejected(evidence, message):
    with pytest.raises(ValueError, match=message):
        pipeline._replay_targeted_repairs(evidence, {}, {})


def test_repair_replay_binds_replacement_and_both_digests():
    before = {"questions": [{"id": "1a", "prompt": "Avant"}]}
    after = {"questions": [{"id": "1a", "prompt": "Après"}]}
    repair = {
        "question_id": "1a",
        "replacement": after["questions"][0],
        "before_sha256": pipeline.digest(before),
        "after_sha256": pipeline.digest(after),
    }
    evidence = {"initial_candidate": before, "targeted_repairs": [repair]}
    pipeline._replay_targeted_repairs(evidence, after, {})
    with pytest.raises(ValueError, match="reproduit"):
        pipeline._replay_targeted_repairs(evidence, before, {})
    repair["after_sha256"] = pipeline.digest(before)
    with pytest.raises(ValueError, match="Empreinte"):
        pipeline._replay_targeted_repairs(evidence, after, {})
    repair["question_id"] = "1b"
    with pytest.raises(ValueError, match="Question"):
        pipeline._replay_targeted_repairs(evidence, after, {})


@pytest.mark.parametrize(
    ("solution_change", "review_change", "message"),
    [
        ({"answers": {"1a": " "}}, {}, "Réponses"),
        ({"minutes": True}, {}, "Durée"),
        ({}, {"rationale": "court"}, "Justification"),
        ({}, {"question_ids": ["1a", "1a"]}, "incomplet"),
    ],
)
def test_independent_review_requires_complete_evidence(
    solution_change, review_change, message
):
    exercise = SimpleNamespace(questions=[SimpleNamespace(id="1a")])
    solution = {"issues": [], "answers": {"1a": "Solution"}, "minutes": 40}
    review = {
        **dict.fromkeys(pipeline.REVIEW_FLAGS, True),
        "issues": [],
        "rationale": "La réponse couvre tous les éléments requis.",
        "question_ids": ["1a"],
    }
    with pytest.raises(ValueError, match=message):
        pipeline._check_review(
            exercise, {**solution, **solution_change}, {**review, **review_change}
        )


def test_incomplete_network_trace_does_not_append_partial_work(tmp_path):
    story = rendering._AssessmentStory(tmp_path / "paper.pdf", [], correction=True)
    prior = story.story.copy()
    with pytest.raises(ValueError, match="incomplete"):
        story.network_depth_trace_answer("Trace manquante")
    assert story.story == prior


def test_question_split_remeasures_for_changed_frame_width():
    items = [Spacer(1, 20), Spacer(1, 30)]
    group = rendering._QuestionGroup(items, space_before=0)
    canvas = Canvas(BytesIO())
    group.wrapOn(canvas, 240, 100)
    split = group.splitOn(canvas, 120, 90)
    assert split == items
    assert group._wrapInfo == (120, 90)
