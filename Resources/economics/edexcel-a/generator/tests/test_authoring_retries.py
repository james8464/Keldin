from pathlib import Path
from unittest.mock import Mock

import pytest
from pastpapergen import ollama_client
from pastpapergen.generator import build_paper_blueprint
from pastpapergen.ollama_client import _author_question, _resume_question
from pastpapergen.paper_configs import load_builtin_paper_config
from pastpapergen.syllabus import load_syllabus


@pytest.fixture(scope="module")
def paper_three():
    syllabus = load_syllabus(Path(__file__).parents[1] / "data" / "syllabus_seed.json")
    paper = build_paper_blueprint(
        load_builtin_paper_config("paper_3"), syllabus, seed=26080120
    )
    return paper, syllabus


@pytest.fixture
def labour_case(paper_three):
    paper, syllabus = paper_three
    question = paper.questions[1]
    assert question.number == "1(b)"
    return paper, question, syllabus.get_topic(question.topic_id)


@pytest.mark.parametrize(
    "opening",
    [
        "With reference to Figure 2, examine",
        "With reference to Figure 9 and Extract A, examine",
        "With reference to Figure 2 and Extract B, examine",
        "With reference to Figure 2 and Extract A, explain",
    ],
)
def test_source_and_command_errors_are_rejected_on_retry_and_replay(
    labour_case, opening
):
    paper, question, topic = labour_case
    stem = (
        f"{opening} two labour-market factors affecting tourism and "
        "hospitality firms' staffing and costs."
    )
    expected = "With reference to Figure 2 and Extract A, examine"
    requests = []

    class Writer:
        def generate_request(self, request):
            assert request.operation == "edexcel"
            requests.append(request)
            return {"question_text": stem, "graph_params": {}, "parts": []}

        def generate_json(self, prompt):
            raise AssertionError("Expected structured requests")

    with pytest.raises(ValueError, match=expected):
        _author_question(Writer(), paper, question, topic, "")
    assert [request.attempt for request in requests] == [1, 2, 3]
    assert all(request.generation_seed == paper.seed for request in requests)
    assert len({request.seed for request in requests}) == 3
    for request in requests[1:]:
        feedback = request.prompt.split("Previous attempt rejected: ", 1)[1]
        assert expected in feedback and "paraphrase" not in feedback

    saved = question.model_dump(mode="json")
    saved.update(prompt=stem, provenance="ai-authored-stem-reviewed-contract")
    with pytest.raises(ValueError, match=expected):
        _resume_question(question, saved)


def test_replay_requires_the_original_command_without_inventing_a_source():
    syllabus = load_syllabus(Path(__file__).parents[1] / "data" / "syllabus_seed.json")
    paper = build_paper_blueprint(
        load_builtin_paper_config("paper_2"), syllabus, seed=26080119
    )
    question = next(q for q in paper.questions if q.number == "7")
    assert not question.source_reference and question.command_word == "evaluate"
    stem = "Evaluate whether an increase in investment can improve both output and employment."
    saved = question.model_dump(mode="json")
    saved.update(prompt=stem, provenance="ai-authored-stem-reviewed-contract")
    assert _resume_question(question, saved).prompt == stem

    saved["prompt"] = stem.replace("Evaluate", "Explain", 1)
    with pytest.raises(ValueError, match="Begin with 'Evaluate'"):
        _resume_question(question, saved)


def test_selective_repair_keeps_shared_extract_through_difficulty_review(monkeypatch):
    syllabus = load_syllabus(Path(__file__).parents[1] / "data" / "syllabus_seed.json")
    config = load_builtin_paper_config("paper_3")
    paper = build_paper_blueprint(config, syllabus, seed=26094620)
    first, second = paper.questions[:2]
    extract = f"{first.source_text}\n{second.source_text}"
    stem = (
        "With reference to Figure 2 and Extract A, examine two labour-market factors "
        "that could affect capacity and costs in healthcare and pharmaceuticals."
    )
    replies = iter([stem.replace(" and Extract A", ""), stem])

    class Writer:
        def generate_json(self, prompt):
            return {"question_text": next(replies), "graph_params": {}, "parts": []}

    def review(_client, *, specification, candidate, **kwargs):
        assert specification["printed_sources"]["Extract A"] == extract
        assert candidate.prompt == stem

    def difficulty(_client, *, specification, **kwargs):
        assert specification["printed_sources"]["Extract A"] == extract
        return Mock(model_dump=Mock(return_value={"approved": True}))

    monkeypatch.setattr(ollama_client, "require_independent_review", review)
    monkeypatch.setattr(ollama_client, "require_difficulty_review", difficulty)
    result = ollama_client.repair_edexcel_question(
        paper, paper, syllabus, config, Writer(), None, "1(b)@questions.1", ()
    )
    repaired = result.questions[1]
    assert repaired.prompt == stem and repaired.source_text == second.source_text
    assert repaired.difficulty_evidence == {"approved": True}


@pytest.mark.parametrize("text", ["", "  ", "(8 marks)"])
def test_blank_stem_gets_actionable_feedback_instead_of_a_draft_copy(labour_case, text):
    paper, question, topic = labour_case
    writer = Mock(spec=["generate_json"])
    writer.generate_json.return_value = {
        "question_text": text,
        "parts": [],
        "graph_params": {},
    }
    with pytest.raises(ValueError, match="empty question text"):
        _author_question(writer, paper, question, topic, "")
    assert writer.generate_json.call_count == 3
    for call in writer.generate_json.call_args_list[1:]:
        assert "empty question text" in call.args[0]
        assert "only a paraphrase" not in call.args[0]


def test_compact_effect_prompt_keeps_the_task_without_copying_the_stem(paper_three):
    paper, syllabus = paper_three
    question = paper.questions[0]
    topic = syllabus.get_topic(question.topic_id)

    def instructions(item):
        return ollama_client.build_question_prompt(
            item, topic, paper.paper_id, compact=True
        )

    prompt = instructions(question)
    assert question.prompt not in prompt
    assert f"With reference to {question.source_reference}, explain" in prompt
    assert "demand for own-brand food" in prompt
    assert "a fall in real household incomes" in prompt
    assert "Leave its direction open." in prompt
    assert question.prompt in ollama_client.build_question_prompt(
        question, topic, paper.paper_id
    )
    qualified = question.model_copy(
        update={"prompt": question.prompt[:-1] + " in the short run."}
    )
    assert qualified.prompt in instructions(qualified)


@pytest.mark.parametrize(
    "ending",
    [
        "how a fall in real household incomes could lead to increased demand for own-brand food.",
        "why demand for own-brand food might fall after a fall in real household incomes.",
    ],
)
def test_open_effect_leaves_the_direction_to_the_candidate(paper_three, ending):
    paper, _ = paper_three
    question = paper.questions[0]
    leading = question.model_copy(
        update={
            "prompt": f"With reference to {question.source_reference}, explain {ending}"
        }
    )
    with pytest.raises(ValueError, match="direction"):
        ollama_client._validate_ai_question(question, leading)
    stored = leading.model_dump(mode="json")
    stored["provenance"] = "ai-authored-stem-reviewed-contract"
    with pytest.raises(ValueError, match="direction"):
        _resume_question(question, stored)
