"""Live assessment decisions replayed offline against the original seeded tasks."""

from dataclasses import replace

import pytest

from Backend.Core import ai_assessment as ai
from Backend.Core.exam_blueprints import GeneratedQuestion, MarkSchemePoint
from Backend.Core.generation_diagnostics import GenerationEvidenceError
from Backend.Core.independent_solver import CanonicalSolution
from Backend.Core.reference_demand import profile_for
from tests import test_ai_assessment, test_authoring_evidence_paths
from tests.test_ai_assessment import (
    _position_owned_choice,
    _positioned_candidate,
)
from tests.test_authoring_evidence_paths import ScriptedEditor

papers = test_authoring_evidence_paths.papers
app_owned_choice_case = test_ai_assessment.app_owned_choice_case


@pytest.mark.parametrize(
    ("package", "number", "field"),
    [
        ("aqaecongen", "1", "preserve_prompt"),
        ("aqabizgen", "18", "preserve_mark_scheme"),
        ("ocregen", "1(d)", "case_specific_evaluation"),
    ],
)
def test_checkpoint_flags_survive_reordering_but_cannot_be_numbers(
    papers, package, number, field
):
    task = papers(package, 1)[number]
    question = task.question
    stored = question.model_dump(mode="json")
    context = dict(reversed(stored["authoring_context"].items()))
    stored["authoring_context"] = context
    assert context[field] is True
    ai._validate_checkpoint_item(task, GeneratedQuestion.model_validate(stored))
    context[field] = 1
    with pytest.raises(ValueError, match="immutable authoring context"):
        ai._validate_checkpoint_item(task, GeneratedQuestion.model_validate(stored))


def test_checkpoint_must_still_contain_an_issued_question(papers):
    task = papers("aqaecongen", 1)["2"]
    damaged = task.question.model_copy(update={"structured_mark_scheme": []})
    with pytest.raises(ValueError, match="verified marking"):
        ai._validate_checkpoint_item(task, damaged)


def test_bad_choice_indices_cannot_shift_credit(app_owned_choice_case):
    task, raw = app_owned_choice_case
    candidate = _positioned_candidate(task, raw)
    with pytest.raises(ValueError, match="invalid app-owned choice credit"):
        ai._validate_checkpoint_item(
            task, candidate.model_copy(update={"correct_choice": 4})
        )
    task, raw = _position_owned_choice()
    q = task.question.model_copy(update={"correct_choice": None})
    with pytest.raises(ValueError, match="no assigned choice"):
        _positioned_candidate(replace(task, question=q), raw)


def test_broken_checkpoint_is_rejected_before_semantic_review():
    task, raw = _position_owned_choice()
    candidate = _positioned_candidate(task, raw)
    original = task.question.model_copy(update={"authoring_context": {}})
    candidate = candidate.model_copy(update={"authoring_context": {}})
    task = replace(task, question=original)
    for change, reason in [
        ({"prompt": ""}, "incomplete"),
        ({"correct_choice": True}, "invalid choice key"),
    ]:
        with pytest.raises(ValueError, match=reason):
            ai._validate_checkpoint_item(task, candidate.model_copy(update=change))
    with pytest.raises(ValueError, match="do not state"):
        ai._normalise_multiple_choice_answer(original, [], "Option A")
    ai._validate_mcq_prompt_options(
        original,
        "Graph C. Data D. Data A. Data B. Show the differences.",
        candidate.choices,
    )


@pytest.mark.parametrize("value", [None, 0, [], "   ", "abcd"])
def test_author_field_limits_are_applied_to_trimmed_text(value):
    assert ai._bounded_text(" abc ", name="topic", limit=3) == "abc"
    with pytest.raises(ValueError, match="topic"):
        ai._bounded_text(value, name="topic", limit=3)


def test_malformed_guidance_cannot_be_silently_converted_to_marks(papers):
    levels = papers("aqabizgen", 1)["21"].question
    with pytest.raises(ValueError, match="no substantive"):
        ai._normalise_level_allocations(
            levels,
            [MarkSchemePoint(text="Use the grid.", marks=0, credit_type="guidance")],
        )
    q = papers("aqabizgen", 1)["16"].question
    points = [MarkSchemePoint(text="Accept correct working in pounds.", marks=1)]
    assert ai._normalise_calculation_guidance(q, points) == points
    bad = q.model_copy(update={"authoring_context": {"max_prompt_words": "five"}})
    with pytest.raises(ValueError, match="invalid prompt word limit"):
        ai._validate_prompt_length(bad, "test")


def author(task, client, prior=()):
    return ai._select_item_author(
        task,
        client,
        subject="Computer Science"
        if task.paper_code.startswith("H446")
        else "Economics",
        seed=43,
        attempt=1,
        failure="",
        accepted_prompts=list(prior),
        demand_profile=None,
        previous_repair=None,
    )()


def test_later_paired_task_chooses_only_unseen_constructs(papers):
    tasks = papers("ocrcsgen", 2)
    first = author(tasks["1(b)"], ScriptedEditor({"constructs": ["function"]}))[
        "questions"
    ]
    second = ScriptedEditor({"constructs": ["procedure", "recursion"]})
    item = author(tasks["7(b)"], second, first)["questions"][0]
    assert second.requests[0].schema["properties"]["constructs"]["items"]["enum"] == [
        "procedure",
        "recursion",
    ]
    assert ai.named_programming_constructs(item["prompt"]) == ("procedure", "recursion")
    assert sum(point["marks"] for point in item["mark_scheme"]) == 2


def test_bad_ocr_author_focus_is_refused(papers):
    cs = papers("ocrcsgen", 2)["4(a)"]
    with pytest.raises(ValueError, match="permitted recall"):
        author(cs, ScriptedEditor({"aspect": "private"}))
    with pytest.raises(ValueError, match="record problems"):
        ai._author_ocr_discussion_item(
            cs,
            ScriptedEditor({"issue": "private"}),
            ("Choose a printed problem.", ("a", "b", "c")),
            seed=44,
            attempt=1,
        )
    econ = papers("ocregen", 1)["1(a)"]
    with pytest.raises(ValueError, match="definition phrases"):
        author(econ, ScriptedEditor({"phrase": "Write an extended essay"}))
    reply = ScriptedEditor(
        {"phrase": "the meaning of"}, {"points": ["One point only."]}
    )
    with pytest.raises(ValueError, match="distinct marking"):
        author(econ, reply)
    assert "meaning of the whole phrase" in reply.requests[-1].prompt


@pytest.mark.parametrize(
    "flag",
    [
        "require_model_review",
        "require_independent_solution",
        "require_difficulty_review",
        "review_fixed_items_first",
    ],
)
@pytest.mark.parametrize("bad", [0, 1, None, "false"])
def test_generation_gates_require_boolean_settings(flag, bad):
    with pytest.raises(ValueError, match=flag):
        ai.GenerationPolicy(**{flag: bad})


def test_solver_numeric_contract_cannot_replace_precision_with_boolean(papers):
    task = papers("aqaecongen", 1)["1"]
    changed = task.question.model_copy(deep=True)
    precision = changed.authoring_context["calculation_output"]
    assert precision["decimal_places"] == 1
    precision["decimal_places"] = True
    with pytest.raises(ValueError, match="immutable numeric source"):
        ai._verified_solver_sources(task, changed)


@pytest.mark.parametrize(
    "package,paper,number,matcher",
    [
        ("aqaecongen", 1, "9", "printed proposition"),
        ("aqabizgen", 1, "21", "strategy comparison"),
        ("ocregen", 2, "1(c)", "derive its answer"),
        ("ocregen", 2, "1(e)", "derive its response"),
        ("ocregen", 2, "2", "verified printed proposition"),
    ],
)
def test_independent_solver_cannot_silently_drop_owned_work(
    papers, monkeypatch, package, paper, number, matcher
):
    task = papers(package, paper)[number]
    seen = []

    def unavailable(self, question, sources):
        seen.append(question)
        return None

    monkeypatch.setattr(ai.IndependentSolver, "solve_if_deterministic", unavailable)
    with pytest.raises(ValueError, match=matcher):
        ai._independently_validate_candidate(
            task, task.question, client=ScriptedEditor()
        )
    assert len(seen) == 1 and "mark_scheme" not in seen[0]


@pytest.mark.parametrize(
    "package,number,expected",
    [
        ("aqabizgen", "18", "restructuring table"),
        ("aqaecongen", "2", "printed Extract A"),
    ],
)
def test_independent_answer_must_cite_specific_printed_evidence(
    papers, monkeypatch, package, number, expected
):
    task = papers(package, 1)[number]

    def wrong_source(self, question, sources):
        assert sources and "Wrong source" not in {s.id for s in sources}
        return CanonicalSolution(
            item_id=task.id,
            answer="Supported conclusion",
            evidence_ids=["Wrong source"],
        )

    monkeypatch.setattr(ai.IndependentSolver, "solve", wrong_source)
    with pytest.raises(ValueError, match=expected):
        ai._independently_validate_candidate(
            task, task.question, client=ScriptedEditor()
        )


def test_changed_printed_economics_inputs_stop_before_model_request(papers):
    task = papers("ocregen", 2)["1(b)"]
    with pytest.raises(ValueError, match="Figure 1 endpoints"):
        ai._verified_solver_sources(
            task, task.question.model_copy(update={"source_references": ["Table 1"]})
        )
    task = papers("ocregen", 2)["1(e)"]
    with pytest.raises(ValueError, match="named printed extracts"):
        ai._independently_validate_candidate(
            task,
            task.question.model_copy(update={"source_references": []}),
            client=ScriptedEditor(),
        )
    task = papers("aqaecongen", 1)["1"]
    with pytest.raises(ValueError, match="printed request"):
        ai._aqa_index_endpoints(
            task,
            task.question.model_copy(update={"prompt": "Calculate total expenditure."}),
        )
    for sources in ([], [ai.EvidenceRecord(id="Extract A", text="Evidence")] * 2):
        with pytest.raises(ValueError, match="one printed Extract A"):
            ai._aqa_extract_a(sources)


def test_extended_sources_require_complete_printed_evidence_and_derived_work(
    papers, monkeypatch
):
    task = papers("aqaecongen", 3)["33"]
    assert len(ai._aqa_economics_extended_sources(task)) == 4
    altered = replace(
        task,
        question=task.question.model_copy(
            update={"prompt": "Evaluate the government's tax reforms."}
        ),
    )
    assert ai._aqa_economics_extended_sources(altered) == ()
    monkeypatch.setattr(ai, "_task_source", lambda _: {"evidence": []})
    assert ai._aqa_economics_extended_sources(task) == ()


def test_review_assesses_the_actual_business_response_and_printed_table(papers):
    task = papers("aqabizgen", 1)["18"]
    editor = ScriptedEditor({"verdict": "defect", "issue": "The effect is reversed."})
    solution = CanonicalSolution(
        item_id=task.id, answer="Restructuring slows decisions."
    )
    result = ai._SolvedQuestionReview(
        task, task.question, editor, solution, True
    ).select("Business")
    assert not result.approved and result.issues
    prompt = editor.requests[0].prompt
    assert solution.answer in prompt and task.question.prompt in prompt
    assert ai._task_source(task)["evidence"][0]["text"] in prompt


def test_ocr_analysis_requires_identification_of_the_failed_assignment(papers):
    task = papers("ocrcsgen", 2)["6(a)"]
    editor = ScriptedEditor({"update": "low = mid"})
    solution = CanonicalSolution(
        item_id=task.id,
        answer="The lower bound is unchanged.",
        verified_scope="ocr-cs-binary-search-progress-v1",
    )
    review = ai._SolvedQuestionReview(task, task.question, editor, solution, True)
    assert review._ocr_computing().approved
    assert task.question.prompt in editor.requests[0].prompt


def test_accounting_special_order_requires_opportunity_cost_credit(papers):
    task = papers("aqaaccountgen", 2)["12.2"]
    solution = CanonicalSolution(
        item_id=task.id,
        answer="Contribution ignores opportunity cost.",
        verified_scope=ai.ACCOUNTING_SPECIAL_ORDER_SCOPE,
    )
    editor = ScriptedEditor({"omitted_cost": "relevant_fixed_cost", "finding": "none"})
    result = ai._SolvedQuestionReview(
        task, task.question, editor, solution, True
    )._accounting_explanation()
    assert not result.approved
    assert "opportunity" in result.issues[0]
    assert task.question.prompt in editor.requests[0].prompt
    other = papers("aqaaccountgen", 2)["15.4"]
    assert (
        ai._SolvedQuestionReview(
            other, other.question, editor, solution, True
        )._accounting_explanation()
        is None
    )


def test_fixed_and_authored_items_never_skip_mandatory_demand_review(papers):
    policy = ai.GenerationPolicy(
        attempts=2, require_model_review=False, require_difficulty_review=True
    )
    task = papers("aqabizgen", 1)["18"]
    with pytest.raises(ValueError, match="requires a paper profile"):
        ai._review_verified_contract(
            task,
            client=ScriptedEditor(),
            subject="Business",
            policy=policy,
            progress=None,
            demand_profile=None,
        )
    task = papers("ocrcsgen", 2)["1(b)"]
    editor = ScriptedEditor({"constructs": ["function"]}, {"constructs": ["procedure"]})
    updates = []
    with pytest.raises(RuntimeError, match="requires a paper profile"):
        ai._generate_item_transaction(
            task,
            client=editor,
            subject="Computer Science",
            policy=policy,
            progress=updates.append,
            seed=110,
            accepted_prompts=[],
        )
    assert len(editor.requests) == 2
    assert any("Refining AI item" in str(update) for update in updates)


def _generate_ocr_item(task, client, updates=None):
    return ai._generate_item_transaction(
        task,
        client=client,
        subject="computer_science_ocr",
        seed=26080114,
        policy=ai.GenerationPolicy(
            attempts=3,
            require_independent_solution=True,
            require_difficulty_review=True,
        ),
        progress=updates.append if updates is not None else None,
        accepted_prompts=[],
        demand_profile=profile_for("ocr/computer-science", "2"),
    )


@pytest.mark.parametrize("revision", [False, True])
def test_repeated_compact_item_keeps_the_difficulty_veto(papers, revision):
    task = papers("ocrcsgen", 2)["1(a)"]
    draft = {"constructs": ["sequence", "iteration"]}
    editor = {"first": "sequence", "second": "iteration"}
    rejection = {"verdict": "reject", "failed_checks": ["shortcut"]}
    last = "selection" if revision else "iteration"
    client = ScriptedEditor(
        draft,
        editor,
        rejection,
        draft,
        editor,
        {"constructs": ["sequence", last]},
        {"first": "sequence", "second": last},
        {"verdict": "pass", "failed_checks": []},
    )
    updates = []

    if revision:
        result = _generate_ocr_item(task, client, updates)
        assert "selection" in result.prompt
        assert result.authoring_context["difficulty_evidence"]["approved"] is True
    else:
        with pytest.raises(RuntimeError, match="shortcut check failed") as failure:
            _generate_ocr_item(task, client, updates)
        error = failure.value.__cause__
        assert isinstance(error, GenerationEvidenceError)
        assert error.details["kind"] == "reference_demand_rejection"
    calls = [request.operation for request in client.requests]
    assert calls.count("authoring_component") == calls.count("review") == 3
    assert calls.count("difficulty") == 1 + revision
    feedback = [text for text in updates if isinstance(text, str)]
    assert len(feedback) == 2 and feedback[0] == feedback[1]
    assert "shortcut check failed" in feedback[0]


def test_malformed_difficulty_output_is_not_a_veto(papers):
    task = papers("ocrcsgen", 2)["1(a)"]
    draft = {"constructs": ["sequence", "iteration"]}
    editor = {"first": "sequence", "second": "iteration"}
    client = ScriptedEditor(
        draft, editor, {}, draft, editor, {"verdict": "pass", "failed_checks": []}
    )
    result = _generate_ocr_item(task, client)
    assert result.authoring_context["difficulty_evidence"]["approved"] is True
    assert client.requests[2] == client.requests[5]


def test_difficulty_veto_is_scoped_to_the_solver_evidence(papers):
    task = papers("ocrcsgen", 2)["1(a)"]
    editor = ScriptedEditor(
        {"constructs": ["sequence", "iteration"]},
        {"first": "sequence", "second": "iteration"},
        {"verdict": "pass", "failed_checks": []},
    )
    item = _generate_ocr_item(task, editor)
    solution = ai._independently_validate_candidate(task, item, client=editor)
    reviewer = ScriptedEditor(
        {"verdict": "reject", "failed_checks": ["timing"]},
        {"verdict": "pass", "failed_checks": []},
    )
    vetoes = {}

    def review(solution):
        return ai._checkpointed_difficulty(
            task,
            item,
            client=reviewer,
            subject="computer_science_ocr",
            demand_profile=profile_for("ocr/computer-science", "2"),
            canonical_solution=solution,
            store=None,
            stage_id=task.id,
            vetoes=vetoes,
        )

    with pytest.raises(GenerationEvidenceError, match="timing"):
        review(solution)
    revised = solution.model_copy(update={"alternatives": ["Equivalent wording"]})
    assert review(revised).approved
    with pytest.raises(GenerationEvidenceError, match="timing"):
        review(solution)
    assert len(reviewer.requests) == 2


def test_printed_choice_review_is_blind_to_the_app_owned_key(app_owned_choice_case):
    task, raw = app_owned_choice_case
    q = _positioned_candidate(task, raw)
    assert q.correct_choice == 2
    client = ScriptedEditor({"best_option": "A", "wording_issue": ""})
    solution = CanonicalSolution(
        item_id=task.id, answer=q.choices[q.correct_choice], is_choice=True
    )
    result = ai._SolvedQuestionReview(
        task, q, client, solution, True
    )._accounting_choice()
    assert not result.approved and "credited choice is C" in result.issues[0]
    assert "credited choice" not in client.requests[0].prompt


def test_missing_verified_scheme_fails_closed(papers):
    task = papers("aqaecongen", 1)["1"]
    broken = replace(
        task, question=task.question.model_copy(update={"structured_mark_scheme": []})
    )
    with pytest.raises(ValueError, match="no verified structured mark scheme"):
        _positioned_candidate(broken, {"prompt": task.question.prompt})


def test_trade_adjustment_author_rejects_unverified_variant(papers, monkeypatch):
    monkeypatch.setattr(ai, "ocr_trade_adjustment_work", lambda *_: None)
    with pytest.raises(ValueError, match="unrecognised trade adjustment"):
        author(papers("ocregen", 3)["23"], ScriptedEditor({"focus": "strong"}))


def test_named_extracts_alone_are_not_a_verified_economic_argument(papers, monkeypatch):
    task = papers("aqaecongen", 3)["32"]
    assert len(ai._aqa_economics_extended_sources(task)) == 2
    monkeypatch.setattr(
        ai, "aqa_economics_multiplier_explanation_steps", lambda *_: None
    )
    assert ai._aqa_economics_extended_sources(task) == ()


def mini_paper(tasks):
    questions = [task.question for task in tasks]
    option = tasks[0].option.model_copy(update={"questions": questions})
    section = ai.GeneratedSection(
        id="A",
        title="Section A",
        instructions="Answer all questions.",
        options=[option],
    )
    return ai.GeneratedPaper(
        paper_id="paper_2",
        paper_code=tasks[0].paper_code,
        title="Sample",
        duration_minutes=15,
        total_marks=sum(q.marks for q in questions),
        seed=99,
        sections=[section],
    )


def test_compact_serial_authoring_sees_already_reviewed_fixed_tasks(
    papers, monkeypatch
):
    tasks = papers("ocrcsgen", 2)
    fixed, open_task = tasks["1(c)"], tasks["1(b)"]
    paper = mini_paper([fixed, open_task])
    updates = []
    seen = []

    class ArrivedAtAuthoring(Exception):
        pass

    def inspect(task, **options):
        seen.extend(options["accepted_prompts"])
        raise ArrivedAtAuthoring

    monkeypatch.setattr(ai, "_generate_item_transaction", inspect)
    with pytest.raises(ArrivedAtAuthoring):
        ai.generate_unique_paper(
            paper,
            rule=None,
            syllabus_topics=[fixed.topic, open_task.topic],
            syllabus_topic_ids=[],
            client=ScriptedEditor(),
            subject="Computer Science",
            progress=updates.append,
            policy=ai.GenerationPolicy(
                require_model_review=False, review_fixed_items_first=True
            ),
        )
    assert seen == [{"id": "0/0/0", "prompt": fixed.question.prompt}]
    assert any("Generating 1 original items" in str(item) for item in updates)


def test_repair_checks_current_peer_prompts_and_protects_compact_tasks(
    papers, monkeypatch
):
    tasks = papers("aqaecongen", 1)
    original = mini_paper([tasks["2"], tasks["9"]])
    current = original.model_copy(deep=True)
    current.sections[0].options[0].questions[1].prompt = "Latest approved wording."

    class AtRepair(Exception):
        pass

    def inspect(task, **options):
        assert options["accepted_prompts"] == [
            {"id": "0/0/1", "prompt": "Latest approved wording."}
        ]
        raise AtRepair

    monkeypatch.setattr(ai, "_generate_item_transaction", inspect)
    for compact, expected in [(True, ValueError), (False, AtRepair)]:
        editor = ScriptedEditor()
        editor.compact_local_ollama = compact
        with pytest.raises(expected, match="cannot rewrite" if compact else None):
            ai.regenerate_generic_paper_item(
                original,
                current,
                item_id="paper@sections.0.options.0.questions.0",
                findings=(),
                rule=None,
                syllabus_topics=[tasks["2"].topic, tasks["9"].topic],
                syllabus_topic_ids=[],
                client=editor,
                subject="Economics",
                policy=ai.GenerationPolicy(),
                demand_profile=None,
                progress=None,
            )


def test_resumed_fixed_question_does_not_request_a_second_review(papers):
    from unittest.mock import Mock

    task = papers("aqaecongen", 1)["1"]
    saved = task.question.model_copy(
        update={"provenance": "verified-contract-reviewed"}
    )
    store = Mock()
    store.load_item.return_value = saved
    client = ScriptedEditor()
    result = ai._generate_batch(
        [task],
        client=client,
        subject="Economics",
        seed=55,
        policy=ai.GenerationPolicy(),
        progress=None,
        checkpoint_store=store,
    )
    assert result == {task.key: saved}
    store.load_item.assert_called_once_with(task.id)
    assert not client.requests


@pytest.mark.parametrize("key", [None, True, -1, 4])
def test_source_owned_choice_requires_an_existing_integer_key(papers, key):
    source = papers("aqaecongen", 3)["1"].question
    assert source.authoring_context.get("selected_response_contract")
    damaged = source.model_copy(update={"correct_choice": key})
    with pytest.raises(ValueError, match="source-owned choice key"):
        ai._candidate_choices(
            damaged,
            {},
            damaged.prompt,
            damaged.structured_mark_scheme,
            has_selected_response_contract=True,
            app_owned_credit=False,
        )


def test_ocr_definition_asks_for_one_concept_from_the_selected_heading(papers):
    task = papers("ocregen", 1)["1(a)"]
    context = task.question.authoring_context
    assert context["authoring_syllabus_point"] == "elasticity and economic welfare"
    assert context["required_prompt_terms"] == ["price elasticity of demand"]
    assert (
        task.question.prompt == "Explain what is meant by 'price elasticity of demand'."
    )
    editor = ScriptedEditor(
        {"phrase": "the economic concept of"},
        {
            "points": [
                "It measures how responsive quantity demanded is to a change in price.",
                "Divide the percentage change in quantity demanded by the percentage change in price, other things equal.",
            ]
        },
    )
    item = author(task, editor)["questions"][0]
    assert (
        item["prompt"] == "Explain the economic concept of price elasticity of demand."
    )
    assert sum(row["marks"] for row in item["mark_scheme"]) == 2
    assert len(editor.requests) == 2
    for request in editor.requests:
        assert "price elasticity of demand" in request.prompt
        assert "economic welfare" not in request.prompt


@pytest.mark.parametrize(
    "mutation",
    ["extract", "source", "figure", "year", "value", "method", "guidance", "result"],
)
def test_synoptic_index_binds_printed_sources_and_marking_before_review(
    papers, mutation
):
    task = papers("ocregen", 3)["31"]
    item = task.question.model_copy(deep=True)
    context = item.authoring_context
    if mutation == "extract":
        context["extract_text"] = "Extract 1: See Figure 1.1 in another paper."
    elif mutation == "source":
        item.source_references = ["Figure 1.1"]
    elif mutation == "figure":
        context["figure"]["number"] = "2.1"
    elif mutation == "year":
        context["figure"]["labels"][-1] = "2099"
    elif mutation == "value":
        context["figure"]["series"][0]["values"][0] += 1
    else:
        index = ["method", "guidance", "result"].index(mutation)
        item.structured_mark_scheme[
            index
        ].text = "Use the final value as the denominator."
    with pytest.raises(ValueError, match="OCR Economics calculation"):
        ai._independently_validate_candidate(task, item, client=ScriptedEditor())


def test_synoptic_index_review_uses_bound_figure_and_signed_percentage(papers):
    from Backend.Core import model_review as editor

    task = papers("ocregen", 3)["31"]
    item = task.question
    candidate = ai._difficulty_candidate(task, item)
    workload = editor._verified_source_workload(candidate)
    assert workload is not None
    assert workload.scope == editor.OCR_ECONOMICS_FIGURE_PERCENTAGE_SCOPE
    assert "Figure 1.1" in workload.steps[0]
    for precision in ["one", "two"]:
        client = ScriptedEditor(
            {"requested_result": "percentage_change", "decimal_places": precision}
        )
        solution = ai._independently_validate_candidate(task, item, client=client)
        checked = ai._checkpointed_review(
            task, item, client, "economics_ocr", solution, None
        )
        assert checked.approved is (precision == "one")
        assert len(client.requests) == 1
        assert item.prompt in client.requests[0].prompt
        assert (
            solution.answer_slots["percentage_change"] not in client.requests[0].prompt
        )


@pytest.mark.parametrize(
    "change",
    ["figure", "series", "label", "precision", "extract", "variables", "number"],
)
def test_synoptic_workload_refuses_unbound_figure_evidence(papers, change):
    from Backend.Core.subjects.economics_contracts import (
        ocr_economics_figure_percentage_work,
    )

    item = papers("ocregen", 3)["31"].question.model_copy(deep=True)
    context = item.authoring_context
    figure = context["figure"]
    if change == "figure":
        context["figure"] = None
    elif change == "series":
        figure["series"] = []
    elif change == "label":
        figure["series"][0]["label"] = ""
    elif change == "precision":
        item.prompt = item.prompt.replace("one decimal place", "two decimal places")
    elif change == "extract":
        context["extract_text"] = "Extract 1: a different source."
    elif change == "variables":
        context["calculation_variables"]["end"] += 10
    else:
        figure["number"] = "1"
    assert (
        ocr_economics_figure_percentage_work(context, item.prompt, synoptic=True)
        is None
    )
