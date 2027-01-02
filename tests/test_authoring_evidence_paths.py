"""Exercise the compact author, solver, checkpoint and editorial review together."""

from importlib import import_module
from pathlib import Path

import pytest

from Backend.Core import ai_assessment as ai
from Backend.Core.exam_blueprints import MarkSchemePoint
from tests.support.fixtures import OfflineAssessmentClient


class ScriptedEditor(OfflineAssessmentClient):
    compact_local_ollama = True

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []

    def generate_request(self, request):
        self.requests.append(request)
        assert self.replies, f"Unexpected {request.operation} request"
        return self.replies.pop(0)


@pytest.fixture(scope="module")
def papers():
    """Use the seeded, model-facing paper shapes for each generator."""
    cache = {}

    def load(package, number):
        if (package, number) not in cache:
            generator = import_module(f"{package}.generator")
            rule = import_module(f"{package}.configs").RULES[f"paper_{number}"]
            assert generator.__file__ is not None
            path = Path(generator.__file__).parents[1] / "data" / "syllabus.json"
            syllabus = import_module(f"{package}.syllabus").load_syllabus(path)
            per_generator: dict[str, dict[str, object]] = {
                "ocregen": {"live": True},
                "aqaaccountgen": {"live_choice_credit": True},
                "ocrcsgen": {"mode": "live"},
            }
            options = per_generator.get(package, {})
            paper = generator.build_paper(rule, syllabus, 26080100, **options)
            tasks = ai._tasks(paper, {t.id: t for t in syllabus.topics})
            cache[package, number] = {task.question.number: task for task in tasks}
        return cache[package, number]

    return load


def author_choice(task, reply):
    client = ScriptedEditor(reply)
    generate = ai._select_item_author(
        task,
        client,
        subject="economics_ocr",
        seed=572,
        attempt=2,
        failure="",
        accepted_prompts=[],
        demand_profile=None,
        previous_repair=None,
    )
    assert not client.requests
    raw = generate()
    (request,) = client.requests
    assert request.operation == "authoring_component"
    assert (request.generation_seed, request.attempt, request.output_budget) == (
        572,
        2,
        64,
    )
    assert request.schema["additionalProperties"] is False
    assert set(request.schema["required"]) == set(reply)
    for field, value in reply.items():
        assert value in request.schema["properties"][field]["enum"]
    (item,) = ai._parse_batch(raw, [task], client=client, policy=ai.GenerationPolicy())
    ai._validate_checkpoint_item(task, item)
    return item


def review(task, item, subject, solution, *replies):
    client = ScriptedEditor(*replies)
    verdict = ai._checkpointed_review(task, item, client, subject, solution, None)
    assert not client.replies
    assert all(request.operation == "review" for request in client.requests)
    assert verdict.approved is (not verdict.issues)
    return verdict, client.requests


@pytest.mark.parametrize(
    "number,selection,answer",
    [
        (
            "1",
            {"origin": "road repairs", "destination": "flood protection"},
            "The road repairs those workers would otherwise have completed",
        ),
        ("7", {"relation": "above"}, "Average cost rises"),
        ("7", {"relation": "below"}, "Average cost falls"),
        ("13", {"employer": "a hospital"}, "Lower wages and fewer staff employed"),
        ("13", {"employer": "a care provider"}, "Lower wages and fewer staff employed"),
        (
            "17",
            {"pollution": "water pollution"},
            "Output is too high because the last unit costs society more than it benefits society",
        ),
        (
            "17",
            {"pollution": "air pollution"},
            "Output is too high because the last unit costs society more than it benefits society",
        ),
        (
            "21",
            {"focus": "condition"},
            "The absolute export and import demand elasticities sum to more than one",
        ),
        (
            "21",
            {"focus": "threshold"},
            "The absolute export and import demand elasticities sum to more than one",
        ),
        (
            "22",
            {"focus": "households"},
            "Higher interest charges can reduce credit-financed household spending",
        ),
        (
            "22",
            {"focus": "firms"},
            "Higher interest charges can reduce credit-financed business investment",
        ),
        ("23", {"focus": "strong"}, "The trade balance moves into surplus"),
        ("23", {"focus": "weak"}, "The trade balance moves into deficit"),
    ],
)
def test_author_choice_survives_reordering_and_blind_review(
    papers, number, selection, answer
):
    task = papers("ocregen", 3)[number]
    item = author_choice(task, selection)
    solution = ai._independently_validate_candidate(task, item, client=ScriptedEditor())
    assert solution.answer == answer
    assert item.choices[item.correct_choice] == answer
    assert answer in item.mark_scheme[0]
    if number == "1":
        accepted = {"best_option": "ABCD"[item.correct_choice], "wording_issue": ""}
        rejected = {
            "best_option": "multiple",
            "wording_issue": "Two defensible options",
        }
    elif number == "7":
        accepted = selection
        rejected = {"relation": "unclear"}
    else:
        accepted, rejected = {"choice": "A"}, {"choice": "B"}
    for expected, reply in [(True, accepted), (False, rejected)]:
        verdict, requests = review(task, item, "economics_ocr", solution, reply)
        assert verdict.approved is expected
        assert item.prompt in requests[0].prompt
        assert "correct_choice" not in requests[0].prompt


@pytest.mark.parametrize(
    "number,selection",
    [
        ("1", {"origin": "road repairs", "destination": "road repairs"}),
        ("7", {"relation": "equal"}),
        ("13", {"employer": "a monopoly"}),
        ("17", {"pollution": "light pollution"}),
        ("21", {"focus": "demand"}),
        ("22", {"focus": "government"}),
        ("23", {"focus": "unchanged"}),
    ],
)
def test_unsupported_choice_selection_never_reaches_a_question(
    papers, number, selection
):
    with pytest.raises(ValueError):
        author_choice(papers("ocregen", 3)[number], selection)


def test_replayed_trade_scenario_cannot_exchange_a_surplus_for_a_deficit(papers):
    task = papers("ocregen", 3)["23"]
    strong = author_choice(task, {"focus": "strong"})
    weak = author_choice(task, {"focus": "weak"})
    changed = strong.model_copy(update={"prompt": weak.prompt})
    with pytest.raises(ValueError, match="trade adjustment"):
        ai._validate_checkpoint_item(task, changed)


SUBJECTS = {
    "ocregen": "economics_ocr",
    "aqaaccountgen": "accounting",
    "ocrcsgen": "computer_science_ocr",
    "aqabizgen": "business_aqa",
}


def verify_readings(task, subject, valid, invalid):
    """The first review must stand, even when it refuses the question."""
    item = task.question
    solution = ai._independently_validate_candidate(task, item, client=ScriptedEditor())
    for expected, replies in [(True, valid), (False, invalid)]:
        verdict, requests = review(task, item, subject, solution, *replies)
        assert verdict.approved is expected
        for request, reply in zip(requests, replies, strict=True):
            assert set(request.schema["properties"]) == set(reply)
            assert request.temperature == 0


@pytest.mark.parametrize(
    "family,paper,number,valid,invalid",
    [
        (
            "aqaaccountgen",
            1,
            "12",
            {"requested_section": "non_current_assets", "issue": ""},
            {"requested_section": "other", "issue": ""},
        ),
        (
            "aqaaccountgen",
            1,
            "13.1",
            {
                "account": "sales ledger control account",
                "basis": "year-end total",
                "issue": "none",
            },
            {"account": "sales account", "basis": "year-end total", "issue": "none"},
        ),
        (
            "aqaaccountgen",
            1,
            "13.2",
            {"account": "sales account", "basis": "year-end total", "issue": "none"},
            {
                "account": "sales ledger control account",
                "basis": "year-end total",
                "issue": "none",
            },
        ),
        (
            "aqaaccountgen",
            1,
            "14.1",
            {"report": "income statement", "report_quote": "income statement"},
            {
                "report": "income statement",
                "report_quote": "the annual income statement for June",
            },
        ),
        (
            "aqaaccountgen",
            1,
            "15.1",
            {"deliverable": "capital accounts"},
            {"deliverable": "profit and loss appropriation account"},
        ),
        (
            "aqaaccountgen",
            1,
            "15.2",
            {"deliverable": "profit and loss appropriation account"},
            {"deliverable": "capital accounts"},
        ),
        (
            "aqaaccountgen",
            2,
            "12.1",
            {"requested_results": "total_contribution_and_profit", "issue": ""},
            {"requested_results": "other", "issue": ""},
        ),
        (
            "aqaaccountgen",
            2,
            "13",
            {"requested_results": "budgeted profit and closing cash", "issue": ""},
            {
                "requested_results": "budgeted profit and closing cash",
                "issue": "The opening balance is ambiguous.",
            },
        ),
        (
            "aqaaccountgen",
            2,
            "14.1",
            {
                "requested_variances": "Calculate the total direct-material price variance."
            },
            {"requested_variances": "Calculate the direct-material usage variance."},
        ),
        (
            "aqaaccountgen",
            2,
            "14.2",
            {
                "requested_variances": "Calculate the direct-labour rate and efficiency variances and the fixed-overhead expenditure variance."
            },
            {
                "requested_variances": "Calculate the direct-labour rate and efficiency variances."
            },
        ),
        (
            "aqaaccountgen",
            2,
            "14.3",
            {"verdict": "consistent", "reason": "The two explanations are distinct."},
            {"verdict": "conflict", "reason": "The second reason repeats the first."},
        ),
        (
            "aqaaccountgen",
            2,
            "14.4",
            {"verdict": "consistent", "reason": "The explanations are conditional."},
            {
                "verdict": "conflict",
                "reason": "A suggested cause contradicts the price movement.",
            },
        ),
        (
            "aqaaccountgen",
            2,
            "15.1",
            {"requested_result": "activity-based overhead cost per unit"},
            {"requested_result": "factory overhead cost per unit without inspections"},
        ),
        (
            "aqaaccountgen",
            2,
            "15.2",
            {"driver": "inspection duration"},
            {"driver": "number of items"},
        ),
        (
            "aqaaccountgen",
            2,
            "15.3",
            {"ranking_basis": "unrounded values"},
            {"ranking_basis": "rounded values"},
        ),
        (
            "ocregen",
            1,
            "1(c)(ii)",
            {"first_year": 2022, "last_year": 2024},
            {"first_year": 2021, "last_year": 2025},
        ),
        (
            "ocregen",
            2,
            "1(a)",
            {"requirements": "policy_and_limitation"},
            {"requirements": "policy_only"},
        ),
        (
            "ocregen",
            3,
            "2",
            {"best_option": "C", "wording_issue": ""},
            {"best_option": "multiple", "wording_issue": ""},
        ),
        (
            "ocregen",
            3,
            "3",
            {"price_change_percent": 6, "quantity_change_percent": -2},
            {"price_change_percent": 6, "quantity_change_percent": 2},
        ),
        (
            "ocregen",
            3,
            "4",
            {"best_option": "B", "wording_issue": ""},
            {"best_option": "B", "wording_issue": "No direction is specified."},
        ),
        ("ocregen", 3, "9", {"monthly_cost": 400}, {"monthly_cost": 200}),
        (
            "aqabizgen",
            1,
            "16",
            {"requested_quantity": "current_ratio", "wording_issue": ""},
            {"requested_quantity": "operating_profit", "wording_issue": ""},
        ),
        (
            "aqabizgen",
            1,
            "17",
            {"requested_quantity": "operating_profit", "wording_issue": ""},
            {"requested_quantity": "current_ratio", "wording_issue": ""},
        ),
        (
            "aqabizgen",
            2,
            "01.2",
            {"effect": "operating profit falls"},
            {"effect": "employees attend more shifts"},
        ),
        (
            "aqabizgen",
            2,
            "02.2",
            {"effect": "partnership opens markets but can delay decisions"},
            {"effect": "operating profit falls"},
        ),
        ("ocrcsgen", 2, "7(d)", {"choice": "A"}, {"choice": "B"}),
        ("ocrcsgen", 2, "8(b)", {"choice": "A"}, {"choice": "B"}),
        ("ocrcsgen", 2, "8(c)", {"choice": "A"}, {"choice": "B"}),
        ("ocrcsgen", 2, "9(a)", {"choice": "A"}, {"choice": "B"}),
        ("ocrcsgen", 2, "9(e)", {"choice": "A"}, {"choice": "B"}),
        ("ocrcsgen", 1, "6(b)", {"choice": "A"}, {"choice": "B"}),
        (
            "ocrcsgen",
            2,
            "1(d)",
            {"function_name": "firstAbove"},
            {"function_name": "lastAbove"},
        ),
        (
            "ocrcsgen",
            2,
            "3(a)",
            {"first_output": "count", "second_output": "last_index"},
            {"first_output": "count", "second_output": "first_index"},
        ),
        (
            "ocrcsgen",
            2,
            "3(b)",
            {"evidence": "before recursion", "mark_timing": "before"},
            {"evidence": "before recursion", "mark_timing": "after"},
        ),
    ],
)
def test_review_compares_the_editors_reading_with_the_verified_task(
    papers, family, paper, number, valid, invalid
):
    task = papers(family, paper)[number]
    verify_readings(task, SUBJECTS[family], [valid], [invalid])


@pytest.mark.parametrize(
    "paper,number", [(1, "1(b)"), (3, "5"), (3, "14"), (3, "18"), (3, "19"), (3, "20")]
)
def test_ocr_review_distinguishes_the_requested_quantity_or_premise(
    papers, paper, number
):
    task = papers("ocregen", paper)[number]
    verify_readings(task, "economics_ocr", [{"choice": "A"}], [{"choice": "B"}])


@pytest.mark.parametrize(
    "family,paper,number",
    [("aqabizgen", 2, "01.1"), ("ocregen", 1, "1(c)(i)"), ("ocregen", 2, "1(b)")],
)
def test_review_rejects_wrong_precision_even_with_correct_index_method(
    papers, family, paper, number
):
    task = papers(family, paper)[number]
    valid = {"requested_result": "percentage_change", "decimal_places": "one"}
    verify_readings(
        task, SUBJECTS[family], [valid], [{**valid, "decimal_places": "two"}]
    )


@pytest.mark.parametrize(
    "number,cause,benefit",
    [
        (
            "1(c)",
            "Higher real output per head",
            "allowing households to spend more in real terms",
        ),
        ("1(d)", "More or better equipment", "raising output per hour"),
    ],
)
def test_economic_relationship_requires_a_matching_mechanism(
    papers, number, cause, benefit
):
    task = papers("ocregen", 2)[number]
    verify_readings(
        task,
        "economics_ocr",
        [{"choice": "A"}, {"cause": cause, "benefit": benefit}],
        [{"choice": "A"}, {"cause": "", "benefit": ""}],
    )


@pytest.mark.parametrize(
    "paper,number,premise", [(1, "2", "B"), (2, "2", "A"), (2, "3", "B")]
)
def test_economics_essay_rejects_inverted_premise_or_locked_judgement(
    papers, paper, number, premise
):
    task = papers("ocregen", paper)[number]
    solution = ai._independently_validate_candidate(
        task, task.question, client=ScriptedEditor()
    )
    from Backend.Core.subjects.ocr_macro_essays import ocr_economics_essay_for_prompt

    essay = ocr_economics_essay_for_prompt(task.question.prompt)
    assert essay is not None
    correct = essay.premise_options["AB".index(premise)]
    opposite = essay.premise_options["BA".index(premise)]
    for quote, credit in [
        (correct, "A"),
        (opposite, "A"),
        (correct, "B"),
        (task.question.prompt, "A"),
    ]:
        verdict, _ = review(
            task,
            task.question,
            "economics_ocr",
            solution,
            {"premise": quote},
            {"choice": credit},
        )
        assert bool(verdict.source_issues) is (quote != correct)
        assert bool(verdict.marking_issues) is (credit != "A")


@pytest.mark.parametrize(
    "paper,number", [(1, "1(d)"), (1, "1(e)"), (2, "1(e)"), (2, "1(f)")]
)
def test_policy_review_keeps_judgement_and_evidence_independent(papers, paper, number):
    task = papers("ocregen", paper)[number]
    item = task.question
    solution = ai._independently_validate_candidate(task, item, client=ScriptedEditor())
    for credit, reason in [("A", "A"), ("A", "B"), ("B", "A"), ("B", "B")]:
        verdict, requests = review(
            task,
            item,
            "economics_ocr",
            solution,
            {"choice": credit},
            {"choice": reason},
        )
        assert item.mark_scheme[4] in requests[0].prompt
        assert solution.steps[-1] in requests[1].prompt
        assert bool(verdict.marking_issues) is (credit == "B")
        assert bool(verdict.factual_issues) is (reason == "B")


@pytest.mark.parametrize("paper,number", [(1, "05"), (2, "01.3"), (3, "01")])
def test_business_review_refuses_specific_contradictions(papers, paper, number):
    task = papers("aqabizgen", paper)[number]
    verify_readings(
        task,
        "business_aqa",
        [{"verdict": "sound", "issue": ""}],
        [{"verdict": "defect", "issue": "The causal direction is reversed."}],
    )


@pytest.mark.parametrize(
    "number,field,expected,wrong",
    [
        ("19", "direction", ("rise", "rise", "rise", "fall"), "rise"),
        ("20", "action", ("hire", "train"), "hire"),
    ],
)
def test_business_review_checks_every_fiscal_or_staffing_link(
    papers, number, field, expected, wrong
):
    task = papers("aqabizgen", 1)[number]
    valid = [{field: value} for value in expected]
    verify_readings(task, "business_aqa", valid, [*valid[:-1], {field: wrong}])


@pytest.mark.parametrize(
    "paper,number,analysis,invalid",
    [
        (1, "21", {"outcome": "customer_retention"}, {"outcome": "staff_retention"}),
        (
            2,
            "01.4",
            {"verdict": "sound", "issue": ""},
            {"verdict": "defect", "issue": "No causal link is credited."},
        ),
        (
            3,
            "05",
            {"verdict": "sound", "issue": ""},
            {"verdict": "defect", "issue": "No causal link is credited."},
        ),
    ],
)
def test_business_evaluation_checks_judgement_only_after_analysis_passes(
    papers, paper, number, analysis, invalid
):
    task = papers("aqabizgen", paper)[number]
    verify_readings(task, "business_aqa", [analysis, {"judging": "open"}], [invalid])
    verify_readings(
        task,
        "business_aqa",
        [analysis, {"judging": "open"}],
        [analysis, {"judging": "fixed"}],
    )


@pytest.mark.parametrize(
    "paper,number,response",
    [
        (
            1,
            "14.2",
            {
                "usefulness": "Employees can use the corrected profit in pay negotiations.",
                "limitation": "Timely wages also depend on the cash available.",
                "judgement": "Assess performance alongside a cash forecast before relying on profits.",
            },
        ),
        (
            1,
            "15.3",
            {
                "usefulness": "Written profit sharing rules give partners a common basis to resolve disputes.",
                "limitation": "Unexpected events may fall outside the agreement.",
                "judgement": "Adopt written terms if partners can periodically review them.",
            },
        ),
        (
            1,
            "16",
            {
                "choice": "bookkeeper",
                "reason": "The extra check could reduce lost profit but requires paying a fee.",
                "condition_for_changing": "Keep current records if the savings would be small.",
            },
        ),
        (
            1,
            "17",
            {
                "recommendation": "retain",
                "reason": "Expansion may improve future profits despite the risk of lower income now.",
                "condition_for_changing": "An investor who needs dependable income may prefer to sell.",
            },
        ),
        (
            2,
            "15.4",
            {
                "usefulness": "A higher overhead allocation could raise price at the same markup.",
                "limitation": "Measuring drivers takes staff time.",
                "judgement": "Switch if more accurate pricing justifies the administration cost.",
            },
        ),
    ],
)
def test_linked_accounting_review_keeps_independent_evidence(
    papers, paper, number, response
):
    task = papers("aqaaccountgen", paper)[number]
    item = task.question
    client = ScriptedEditor(response)
    solution = ai._independently_validate_candidate(task, item, client=client)
    (request,) = client.requests
    assert request.operation == "solver"
    assert "accounting_source_content" not in request.prompt
    for verdict in ["consistent", "conflict"]:
        result, requests = review(
            task,
            item,
            "accounting",
            solution,
            {
                "verdict": verdict,
                "reason": "The figures support the reasoning."
                if verdict == "consistent"
                else "The answer contradicts the figures.",
            },
        )
        assert result.approved is (verdict == "consistent")
        assert item.prompt in requests[0].prompt
        assert solution.answer in requests[0].prompt


@pytest.mark.parametrize(
    "mutation,message",
    [
        ("partial", "missing required checks"),
        ("duplicate", "identifiers do not match"),
        ("unknown", "identifiers do not match"),
        ("missing", "exactly one review"),
    ],
)
def test_batch_review_refuses_to_cross_assign_or_invent_evidence(
    papers, mutation, message
):
    paper = papers("ocregen", 3)
    tasks = [paper["1"], paper["7"]]
    rows = [
        {"id": task.id, **ai.ReviewResult(approved=True).model_dump()} for task in tasks
    ]
    if mutation == "partial":
        del rows[1]["source_issues"]
    elif mutation == "duplicate":
        rows[1]["id"] = tasks[0].id
    elif mutation == "unknown":
        rows[1]["id"] = "nonexistent"
    else:
        rows.pop()
    client = ScriptedEditor({"reviews": rows})
    with pytest.raises(ValueError, match=message):
        ai._review_batch(
            tasks, [t.question for t in tasks], client=client, subject="economics_ocr"
        )
    assert len(client.requests) == 1


def test_issue_overrides_approval_only_for_its_own_item(papers):
    paper = papers("ocregen", 3)
    tasks = [paper["1"], paper["7"]]
    rows = [
        {"id": task.id, **ai.ReviewResult(approved=True).model_dump()} for task in tasks
    ]
    rows[1]["factual_issues"] = ["The direction of change is reversed."]
    client = ScriptedEditor({"reviews": rows[::-1]})
    result = ai._review_batch(
        tasks, [t.question for t in tasks], client=client, subject="economics_ocr"
    )
    assert result[tasks[0].id].approved
    assert not result[tasks[1].id].approved
    assert result[tasks[1].id].issues == rows[1]["factual_issues"]


def test_invalid_batch_identity_stops_before_parsing_credit(papers):
    task = papers("ocregen", 3)["1"]
    with pytest.raises(ValueError, match="identifiers do not match"):
        ai._parse_batch(
            {"questions": [{"id": "wrong"}]},
            [task],
            client=ScriptedEditor(),
            policy=ai.GenerationPolicy(),
        )


@pytest.mark.parametrize(
    "mutation,reason",
    [
        ("too_many", "maximum"),
        ("overlong", "overlong"),
        ("too_few", "distinct awarded"),
        ("levels", "level descriptors"),
        ("total", "do not trace"),
        ("duplicate", "repeats"),
        ("unclassified", "unclassified"),
        ("objective", "AO allocation"),
    ],
)
def test_credit_is_complete_distinct_and_classified(papers, mutation, reason):
    original = papers("ocregen", 1)["1(a)"].question
    item = original.model_copy(
        update={
            "marks": 2,
            "assessment_objectives": {"AO1": 2},
            "scheme_mode": "points",
        }
    )
    points = [
        MarkSchemePoint(text="The price rises.", marks=1, assessment_objective="AO1"),
        MarkSchemePoint(
            text="Quantity supplied increases.", marks=1, assessment_objective="AO1"
        ),
    ]
    ai._validate_mark_points(item, points)
    if mutation == "too_many":
        points.extend(
            MarkSchemePoint(text=f"Unit guidance {i}", marks=0, credit_type="guidance")
            for i in range(7)
        )
    elif mutation == "overlong":
        points[0].text = "x" * 401
    elif mutation == "too_few":
        points.pop()
        points[0].marks = 2
    elif mutation == "levels":
        item.scheme_mode = "levels"
    elif mutation == "total":
        points[0].marks = 2
    elif mutation == "duplicate":
        points[1].text = " THE   price rises. "
    elif mutation == "unclassified":
        points[0].assessment_objective = None
    else:
        points[1].assessment_objective = "AO2"
    with pytest.raises(ValueError, match=reason):
        ai._validate_mark_points(item, points)


def test_checkpoint_budget_upgrade_preserves_evidence_without_repairing_other_changes(
    papers,
):
    task = papers("ocregen", 3)["1"]
    context = {**task.question.authoring_context, "max_prompt_words": 30}
    question = task.question.model_copy(update={"authoring_context": context})
    current = ai._Task(task.key, question, task.option, task.topic, task.paper_code)
    old = {**context, "difficulty_evidence": {"review": "original"}}
    old.pop("max_prompt_words")
    saved = question.model_copy(update={"authoring_context": old})
    restored = ai._upgrade_checkpoint_metadata(current, saved)
    assert restored.authoring_context == {**old, "max_prompt_words": 30}
    assert "max_prompt_words" not in saved.authoring_context
    changed = saved.model_copy(
        update={"authoring_context": {**old, "unverified": True}}
    )
    assert ai._upgrade_checkpoint_metadata(current, changed) is changed


@pytest.mark.parametrize("number", ["01.2", "02.2"])
@pytest.mark.parametrize(
    "damage",
    [
        "missing",
        "duplicate",
        "direction",
        "marks",
        "objective",
        "alternative",
        "printed",
        "observable",
        "topic",
        "reference",
        "allocation",
        "extra",
        "permission",
        "boundaries",
        "prompt",
        "total",
        "renumber",
        "revision",
        "previous",
        "extended",
    ],
)
def test_business_case_rejects_changed_credit_before_editor(papers, number, damage):
    task = papers("aqabizgen", 2)[number]
    solution = ai._independently_validate_candidate(
        task, task.question, client=ScriptedEditor()
    )
    item = task.question.model_copy(deep=True)
    points = item.structured_mark_scheme
    if damage == "missing":
        points.pop()
    elif damage == "duplicate":
        points[-1] = points[-2]
    elif damage == "direction":
        points[-1].text = "The opposite effect will always occur."
        item.mark_scheme[len(points) - 1] = points[-1].text
        item.authoring_context["observable_mark_points"][-1] = points[-1].text
    elif damage == "marks":
        points[0].marks = 2
        points[1].marks = 0
    elif damage == "objective":
        points[-1].assessment_objective = "AO1"
    elif damage == "alternative":
        points[0].allow.append("Any response.")
    elif damage == "printed":
        item.mark_scheme[0] = "Award the mark for an unsupported statement."
    elif damage == "extra":
        item.mark_scheme.append("Give a further mark for any answer.")
    elif damage == "boundaries":
        item.authoring_context["partial_credit_boundaries"] = []
    elif damage == "permission":
        item.authoring_context["alternative_permission_version"] = "unknown"
    elif damage == "prompt":
        item.prompt += " Accept any effect."
    elif damage == "total":
        item.marks += 1
    elif damage == "renumber":
        item.number = "03.2"
    elif damage == "extended":
        item.marks = 9
    elif damage == "previous":
        from Backend.Core.business_scheme_content import BUSINESS_PAPER_TWO_GRID

        item.authoring_context["business_case_source_revision"] = (
            BUSINESS_PAPER_TWO_GRID
        )
    elif damage == "revision":
        item.authoring_context["business_case_source_revision"] = "unknown"
    elif damage == "observable":
        item.authoring_context["observable_mark_points"].pop()
    elif damage == "topic":
        item.topic_id = "business-1"
    elif damage == "reference":
        item.source_references = ["Extract 1"]
    else:
        item.assessment_objectives["AO2"] -= 1
        item.assessment_objectives["AO1"] += 1

    verdict, requests = review(task, item, "business_aqa", solution)
    assert not requests
    assert not verdict.approved
    assert verdict.marking_issues


@pytest.mark.parametrize(
    "selection,issue,approved",
    [
        ("B", "", True),
        ("C", "", False),
        ("multiple", "", False),
        ("B", "The printed units do not agree.", False),
    ],
)
def test_expenditure_reviewer_must_solve_without_seeing_key(
    papers, selection, issue, approved
):
    task = papers("aqaecongen", 3)["3"]
    item = task.question
    solution = ai._independently_validate_candidate(task, item, client=ScriptedEditor())
    verdict, (request,) = review(
        task,
        item,
        "economics_aqa",
        solution,
        {"best_option": selection, "wording_issue": issue},
    )
    assert verdict.approved is approved
    assert item.prompt in request.prompt
    assert "10 × 100 = 1000. 12 × 88 = 1056. Change = +56." in request.prompt
    assert request.prompt.count(solution.answer) == 1
    assert "Verified answer:" not in request.prompt
    assert "Calculation to check" not in item.prompt


@pytest.mark.parametrize("paper", [1, 2])
def test_standalone_theory_requires_context_fit_and_exact_stem(papers, paper):
    from Backend.Core import model_review as editor

    task = papers("aqaecongen", paper)["9"]
    projection = ai._difficulty_candidate(task, task.question)
    workload = editor._verified_source_workload(projection)
    assert workload and workload.scope == editor.AQA_ECONOMICS_THEORY_SCOPE
    checks = dict.fromkeys(editor._compact_workload_schema()["required"], True)
    client = ScriptedEditor({**checks, "context": False, "verdict": "pass"})
    client.uses_fixed_workload_checks = True
    decision = editor._review_source_workload(
        client, task.id, projection, workload, {"requires_context": False}
    )
    assert not decision.approved and not decision.context_fit
    assert '"source_requirement":"standalone"' in client.requests[0].prompt
    changed = task.question.model_copy(
        update={"prompt": "Using Figure 2, " + task.question.prompt}
    )
    assert (
        editor._verified_source_workload(ai._difficulty_candidate(task, changed))
        is None
    )
    with pytest.raises(ValueError, match="printed proposition"):
        ai._independently_validate_candidate(task, changed, client=ScriptedEditor())


@pytest.mark.parametrize("number", ["13.1", "13.2"])
def test_ledger_review_sees_the_printed_owner_and_reporting_period(papers, number):
    task = papers("aqaaccountgen", 1)[number]
    item = task.question
    solution = ai._independently_validate_candidate(task, item, client=ScriptedEditor())
    account = "sales ledger control account" if number == "13.1" else "sales account"
    verdict, (request,) = review(
        task,
        item,
        SUBJECTS["aqaaccountgen"],
        solution,
        {"account": account, "basis": "year-end total", "issue": "none"},
    )
    assert verdict.approved
    assert f"{task.option.title}, a sole trader" in request.prompt
    assert "books of prime entry for the year." in request.prompt


def test_income_gap_review_requires_the_correct_option_and_no_issue(papers):
    task = papers("aqaecongen", 3)["7"]
    item = task.question
    solution = ai._independently_validate_candidate(task, item, client=ScriptedEditor())
    for i, text in enumerate(item.choices):
        result, (request,) = review(
            task,
            item,
            "economics_aqa",
            solution,
            {"gap_change": "falls", "best_option": "ABCD"[i], "wording_issue": ""},
        )
        assert result.approved is (text == solution.answer)
        assert request.prompt.count(solution.answer) == 1
        assert "Income share gap in percentage points" in request.prompt
        assert "Verified answer:" not in request.prompt


@pytest.mark.parametrize(
    "gap,issue",
    [
        ("rises", ""),
        ("unchanged", ""),
        ("unclear", ""),
        ("falls", "The dates conflict."),
    ],
)
def test_income_gap_rejects_conflicting_reasoning_even_with_correct_letter(
    papers, gap, issue
):
    task = papers("aqaecongen", 3)["7"]
    item = task.question
    solution = ai._independently_validate_candidate(task, item, client=ScriptedEditor())
    letter = "ABCD"[item.choices.index(solution.answer)]
    result, (request,) = review(
        task,
        item,
        "economics_aqa",
        solution,
        {"gap_change": gap, "best_option": letter, "wording_issue": issue},
    )
    assert not result.approved
    assert request.prompt.index("Income share gap") < request.prompt.index("A. ")
    assert bool(result.ambiguity_issues) is bool(issue)
    assert bool(result.factual_issues) is not bool(issue)


@pytest.mark.parametrize(
    "first,second",
    [("A", "B"), ("A", "A"), ("B", "B"), ("unclear", "B"), ("A", "unclear")],
)
def test_linked_list_insertion_checks_both_update_orders(papers, first, second):
    task = papers("ocrcsgen", 2)["5(c)"]
    editor = ScriptedEditor({"choice": first}, {"choice": second})
    solution = ai._independently_validate_candidate(task, task.question, client=editor)
    verdict = ai._checkpointed_review(
        task, task.question, editor, "computer_science_ocr", solution, None
    )
    assert verdict.approved is ((first, second) == ("A", "B"))
    assert "b = a\na = new" in editor.requests[0].prompt
    if first == "A":
        assert "a = new\nb = a" in editor.requests[1].prompt


@pytest.mark.parametrize("aspect", ["calls", "progress"])
def test_exhausted_subroutine_definitions_use_distinct_recall_work(papers, aspect):
    from Backend.Core.subjects.ocr_structure_recall import structure_recall_points

    task = papers("ocrcsgen", 2)["9(b)"]
    editor = ScriptedEditor({"aspect": aspect})
    result = ai._author_recall_item(
        task,
        editor,
        ("State", task.question.prompt),
        seed=26080114,
        attempt=1,
        subject=SUBJECTS["ocrcsgen"],
        prior_terms=frozenset({"function", "procedure"}),
    )["questions"][0]
    assert "a base case" in result["prompt"] and "a recursive case" in result["prompt"]
    awarded = [row for row in result["mark_scheme"] if row["marks"]]
    assert [row["marks"] for row in awarded] == [1, 1]
    assert [row["text"] for row in awarded] == structure_recall_points(result["prompt"])
