from pathlib import Path

import pytest
from ocregen.configs import RULES
from ocregen.generator import build_paper
from ocregen.render_pdf import render_mark_scheme, render_question_paper
from ocregen.syllabus import load_syllabus

from Backend.Core import ai_assessment
from Backend.Core.ai_assessment import _tasks, _validate_checkpoint_item
from Backend.Core.model_review import _verified_source_workload
from Backend.Core.subjects.economics_contracts import (
    OCR_TRADE_ELASTICITY_FOCUSES,
    ocr_investment_change_work,
    ocr_trade_elasticity_choice,
    ocr_trade_elasticity_work,
)
from tests.generator_fixtures import OfflineClient

SYLLABUS = load_syllabus(Path(__file__).resolve().parents[1] / "data/syllabus.json")


def test_investment_variants_bind_output_to_printed_short_run_conditions() -> None:
    directions = set()
    for seed in range(12):
        question = (
            build_paper(RULES["paper_3"], SYLLABUS, seed)
            .sections[0]
            .options[18]
            .questions[0]
        )
        assert (
            "upward-sloping short-run aggregate supply curve does not shift"
            in question.prompt
        )
        assert "spare capacity" in question.prompt
        assert (
            "All other components of aggregate demand are unchanged" in question.prompt
        )
        assert question.assessment_objectives == {"AO3": 1}
        assert question.marks == 1
        assert question.task_operation == "analyse"
        assert len(set(question.choices)) == 4
        assert question.correct_choice is not None
        direction = (
            "rise" if "increase planned investment" in question.prompt else "fall"
        )
        assert (
            f"Aggregate demand and real output both {direction}"
            == question.choices[question.correct_choice]
        )
        verb = "rises" if direction == "rise" else "falls"
        assert (
            f"Aggregate demand {verb} but real output does not change"
            in question.choices
        )
        assert (
            question.structured_mark_scheme[0].text
            == question.choices[question.correct_choice]
        )
        directions.add(direction)
    assert directions == {"rise", "fall"}


def test_solver_and_difficulty_read_the_same_printed_investment_inference() -> None:
    directions = set()
    for seed in range(12):
        paper = build_paper(RULES["paper_3"], SYLLABUS, seed)
        task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[18]
        question = task.question
        answer = ai_assessment._independently_validate_candidate(
            task, question, client=OfflineClient()
        )
        workload = _verified_source_workload(
            ai_assessment._difficulty_candidate(task, question)
        )
        assert question.correct_choice is not None
        assert answer.answer == question.choices[question.correct_choice]
        assert workload is not None and workload.steps == answer.steps
        assert len(workload.steps) == 2
        directions.add(answer.answer)

        altered = question.prompt.replace("upward-sloping", "horizontal")
        assert ocr_investment_change_work(altered, question.choices) is None

    assert len(directions) == 2


@pytest.mark.parametrize("focus", OCR_TRADE_ELASTICITY_FOCUSES)
def test_trade_elasticity_keeps_one_creditworthy_threshold(focus: str) -> None:
    stem, choices = ocr_trade_elasticity_choice(focus)
    answer = ocr_trade_elasticity_work(stem, list(reversed(choices)))
    assert answer is not None
    assert answer[0] == choices[0]
    assert "more than one" in answer[0]
    assert ocr_trade_elasticity_work(stem, [*choices[1:], choices[1]]) is None
    assert (
        ocr_trade_elasticity_work(stem.replace("Marshall", "Phillips"), choices) is None
    )


def test_checkpoint_cannot_drop_the_investment_supply_assumption() -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[18]
    original = task.question
    _validate_checkpoint_item(task, original)
    narrowed = original.model_copy(
        update={"prompt": "Firms change investment. What follows?"}
    )
    with pytest.raises(ValueError, match="preserved prompt"):
        _validate_checkpoint_item(task, narrowed)


@pytest.mark.parametrize("remove_marker", [False, True])
def test_export_refuses_an_investment_answer_detached_from_its_scenario(
    tmp_path: Path,
    remove_marker: bool,
) -> None:
    paper = build_paper(RULES["paper_3"], SYLLABUS, 123)
    question = paper.sections[0].options[18].questions[0]
    question.prompt = "Investment changes. What happens to output?"
    if remove_marker:
        question.authoring_context.pop("investment_scenario")
    destination = tmp_path / "altered.pdf"
    with pytest.raises(ValueError, match="OCR investment scenario"):
        render_mark_scheme(paper, destination)
    assert not destination.exists()


@pytest.mark.parametrize("focus, outcome", [("strong", "surplus"), ("weak", "deficit")])
def test_live_trade_adjustment_binds_approved_inputs_and_key(
    monkeypatch, focus, outcome
):
    paper = build_paper(RULES["paper_3"], SYLLABUS, 26094617, live=True)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[22]
    monkeypatch.setattr(ai_assessment, "request_json", lambda *args: {"focus": focus})
    raw = ai_assessment._author_ocr_macro_policy_choice(
        task, OfflineClient(), seed=1, attempt=1
    )["questions"][0]

    def candidate():
        return ai_assessment._candidate_question(
            task, raw, client=OfflineClient(), policy=ai_assessment.GenerationPolicy()
        )

    q = candidate()
    assert q.choices[q.correct_choice].endswith(outcome)
    ai_assessment._independently_validate_candidate(task, q, client=OfflineClient())
    raw["prompt"] = raw["prompt"].replace("0.6", "0.9")
    with pytest.raises(ValueError, match="trade adjustment"):
        candidate()


@pytest.mark.parametrize(
    "number,selection",
    [
        (1, {"origin": "road repairs", "destination": "park restoration"}),
        (7, {"relation": "above"}),
        (13, {"employer": "a hospital"}),
        (17, {"pollution": "air pollution"}),
        (21, {"focus": "threshold"}),
        (22, {"focus": "firms"}),
        (23, {"focus": "weak"}),
    ],
)
def test_live_choices_bind_the_printed_task_to_the_awarded_answer(
    monkeypatch, number, selection
):
    paper = build_paper(RULES["paper_3"], SYLLABUS, 26080100, live=True)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[number - 1]
    client = OfflineClient()
    author = ai_assessment._select_item_author(
        task,
        client,
        subject="OCR Economics",
        seed=1,
        attempt=1,
        failure="",
        accepted_prompts=[],
        demand_profile=None,
        previous_repair=None,
    )
    monkeypatch.setattr(ai_assessment, "request_json", lambda *args: selection)
    raw = author()["questions"][0]

    def assemble(data):
        return ai_assessment._candidate_question(
            task, data, client=client, policy=ai_assessment.GenerationPolicy()
        )

    question = assemble(raw)
    _validate_checkpoint_item(task, question)
    key = question.correct_choice
    assert key is not None
    other = (key + 1) % len(question.choices)
    # Keep the answer position, printed key and credit in agreement while
    # substituting a distractor. Only the underlying economics can reject it.
    altered = question.model_copy(deep=True)
    altered.choices[key], altered.choices[other] = (
        altered.choices[other],
        altered.choices[key],
    )
    credit = ai_assessment._app_owned_choice_credit_point(
        task.question, altered.choices[key]
    )
    altered.mark_scheme = [credit.text]
    altered.structured_mark_scheme = [credit]
    with pytest.raises(ValueError, match="scenario or answer"):
        _validate_checkpoint_item(task, altered)
    with pytest.raises(ValueError, match="scenario or answer"):
        assemble({**raw, "correct_choice": (raw["correct_choice"] + 1) % 4})
    if number == 7:
        missing = question.model_copy(
            update={"prompt": "Which option should be chosen?"}
        )
        with pytest.raises(ValueError, match="scenario or answer"):
            _validate_checkpoint_item(task, missing)


def test_free_response_choice_keeps_its_independent_review_path():
    paper = build_paper(RULES["paper_3"], SYLLABUS, 26080100, live=True)
    task = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})[27]
    assert task.question.number == "28"
    assert ai_assessment.app_owns_choice_credit(task.question)
    assert ai_assessment._validate_ocr_choice(task, task.question) is None


@pytest.fixture
def live_policy_paper(monkeypatch):
    paper = build_paper(RULES["paper_3"], SYLLABUS, 26080100, live=True)
    tasks = _tasks(paper, {topic.id: topic for topic in SYLLABUS.topics})
    client = OfflineClient()
    for number, focus in ((21, "threshold"), (22, "firms"), (23, "weak")):
        task = tasks[number - 1]
        monkeypatch.setattr(
            ai_assessment, "request_json", lambda *args, focus=focus: {"focus": focus}
        )
        raw = ai_assessment._author_ocr_macro_policy_choice(
            task, client, seed=1, attempt=1
        )["questions"][0]
        candidate = ai_assessment._candidate_question(
            task, raw, client=client, policy=ai_assessment.GenerationPolicy()
        )
        _validate_checkpoint_item(task, candidate)
        paper.sections[0].options[number - 1].questions[0] = candidate
    return paper


@pytest.mark.parametrize("render", [render_question_paper, render_mark_scheme])
def test_live_trade_retrieval_exports_with_the_seeded_set(
    live_policy_paper, render, tmp_path
):
    path = tmp_path / "complete.pdf"
    render(live_policy_paper, path)
    assert path.stat().st_size > 0


@pytest.mark.parametrize(
    "change",
    ["missing", "moved", "stripped", "relabelled", "draft", "answer", "credit"],
)
def test_live_trade_retrieval_rejects_changed_content_or_placement(
    live_policy_paper, change, tmp_path
):
    options = live_policy_paper.sections[0].options
    question = options[20].questions[0]
    if change == "missing":
        options[20].questions.clear()
    elif change == "moved":
        options[20], options[21] = options[21], options[20]
    elif change == "stripped":
        question.authoring_context.pop("retrieval_competency")
    elif change == "relabelled":
        question.authoring_context["retrieval_competency"] = "disinflation"
    elif change == "draft":
        question.prompt = "When is depreciation more likely to improve net trade?"
    elif change == "answer":
        key = question.correct_choice
        other = (key + 1) % 4
        choices = question.choices
        choices[key], choices[other] = choices[other], choices[key]
        question.mark_scheme = [choices[key]]
        question.structured_mark_scheme = [
            ai_assessment._app_owned_choice_credit_point(question, choices[key])
        ]
    else:
        question.structured_mark_scheme[0].allow.append("Accept any answer")
    path = tmp_path / "altered.pdf"
    with pytest.raises(ValueError, match="OCR retrieval"):
        render_question_paper(live_policy_paper, path)
    assert not path.exists()
