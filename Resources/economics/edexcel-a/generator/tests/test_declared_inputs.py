"""Built-in papers must not discover optional notes in a source checkout."""

from pathlib import Path
from unittest.mock import patch

import pytest
from pastpapergen.generator import build_paper_blueprint
from pastpapergen.ollama_client import build_question_prompt
from pastpapergen.paper_configs import load_builtin_paper_config
from pastpapergen.render_pdf import _specific_answer_points
from pastpapergen.syllabus import load_syllabus

from tests.generator_fixtures import OfflineClient, json_object


@pytest.mark.parametrize("paper,seed", [("paper_1", 26080118), ("paper_2", 26080119)])
def test_paper_and_marking_use_only_declared_inputs(paper, seed):
    read_text = Path.read_text

    def reject_notes(path, *args, **kwargs):
        assert "notes" not in path.parts, f"Read undeclared input: {path}"
        return read_text(path, *args, **kwargs)

    with patch.object(Path, "read_text", reject_notes):
        syllabus = load_syllabus(Path("data/syllabus_seed.json"))
        config = load_builtin_paper_config(paper)
        blueprint = build_paper_blueprint(config, syllabus, seed)
        topics = {topic.id: topic for topic in syllabus.topics}
        for question in blueprint.questions:
            topic = topics[question.topic_id]
            assert topic.title in build_question_prompt(question, topic)
            _specific_answer_points(question, topic)


@pytest.mark.parametrize(
    "paper,seed,number,index",
    [("paper_1", 26094618, 3, 0), ("paper_2", 26094619, 1, 2)],
)
def test_printed_source_work_matches_independent_solution_and_demand(
    monkeypatch, paper, seed, number, index
):
    from types import SimpleNamespace

    from pastpapergen import ollama_client as client

    from Backend.Core import model_review
    from Backend.Core.subjects.edexcel_source_reasoning import printed_reasoning

    syllabus = load_syllabus(Path("data/syllabus_seed.json"))
    blueprint = build_paper_blueprint(load_builtin_paper_config(paper), syllabus, seed)
    question = blueprint.questions[number - 1]
    part = question.parts[index]
    projection = client._question_solver_projection(question, part)
    item = projection.item
    worked = printed_reasoning(item)
    assert worked is not None
    changed = dict(json_object(item["stimulus"]))
    if paper == "paper_1":
        changed["source_text"] = "Production has no external cost."
    else:
        changed["values"] = list(reversed(changed["values"]))
    assert printed_reasoning({**item, "stimulus": changed}) is None
    solution = client.IndependentSolver(OfflineClient()).solve(
        item, projection.evidence
    )
    assert solution.steps == worked.steps
    client.require_solution_matches_scheme(
        solution, item, expected_choice=projection.expected_choice
    )
    profile = client.profile_for(
        "pearson-edexcel/economics-a-2015", client._normalise_profile_paper_id(paper)
    )
    target = client.build_item_demand_target(
        client._question_demand_items(question)[index], profile
    )
    monkeypatch.setattr(
        model_review,
        "request_json",
        lambda *a, **kw: {"verdict": "pass", "failed_checks": []},
    )
    result = client.require_difficulty_review(
        SimpleNamespace(compact_local_ollama=True),
        item_id="source",
        subject="Edexcel A-level Economics A",
        candidate=client._difficulty_candidate(question, part, solver_item=item),
        target=target,
        specification={},
        canonical_solution=solution,
    )
    assert result.approved
