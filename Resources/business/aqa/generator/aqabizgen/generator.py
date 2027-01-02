# Build seeded AQA Business paper content and its marking guidance.

from __future__ import annotations

import random
import secrets
from decimal import Decimal
from itertools import combinations

from aqabizgen.financials import FinancialPosition, format_number
from aqabizgen.paper_three_cases import (
    FORECAST_QUESTIONS,
    RESEARCH_QUESTIONS,
    SYNOPTIC_QUESTIONS,
)
from aqabizgen.paper_two_cases import (
    CASE_ANALYSES,
    CASE_EVALUATIONS,
    CASE_EXPLANATIONS,
    CASE_MARKETS,
    CASE_PRODUCT_MARKETS,
    REGIONAL_DISTRIBUTION,
    CaseAnalysis,
    CaseEvaluation,
    apply_case_explanation,
)
from aqabizgen.source_figures import index_series
from aqabizgen.syllabus import Syllabus, Topic
from Backend.Core.business_scheme_content import (
    BUSINESS_CASE_SOURCE_REVISION,
    BUSINESS_PAPER_THREE_CASE_REVISIONS,
    BUSINESS_PAPER_THREE_FORECAST,
    BUSINESS_PAPER_THREE_GRID,
    BUSINESS_PAPER_THREE_REGISTERED_MARKING,
    BUSINESS_PAPER_THREE_RESEARCH,
    BUSINESS_PAPER_THREE_RESEARCH_REVISIONS,
    BUSINESS_PAPER_THREE_WRITTEN_CREDIT,
    BUSINESS_PAPER_TWO_APPLIED_REVISIONS,
    BUSINESS_PAPER_TWO_BOUND_CASE_REVISIONS,
    BUSINESS_PAPER_TWO_CASE_EVALUATION,
    BUSINESS_PAPER_TWO_CASE_REVISIONS,
    BUSINESS_PAPER_TWO_VOLUME,
    BUSINESS_SCHEME_DATE,
    BUSINESS_SCHEME_MARKER,
    BUSINESS_SCHEME_POLICIES,
)
from Backend.Core.exam_blueprints import (
    GeneratedOption,
    GeneratedPaper,
    GeneratedQuestion,
    GeneratedSection,
    MarkSchemePoint,
    PaperRule,
    QuestionRule,
    resolve_question_rules,
    validate_generated_paper,
    validate_rule,
)
from Backend.Core.generation_date import generation_date
from Backend.Core.mark_scheme_enrichment import enrich_paper
from Backend.Core.numeric_integrity import (
    NumericOutput,
    display,
    percentage_change_context,
)
from Backend.Core.subjects.business_analysis import (
    FISCAL_POLICY_PROMPT,
    INNOVATION_HR_PROMPT,
    business_evaluation_work,
)
from Backend.Core.subjects.selected_response import AQA_BUSINESS_CHOICE_INSTRUCTION

_PRINTED_LEVEL_POLICIES = {
    "paper_1": {
        "analysis_1": "aqa-business-9-mark-analysis",
        "analysis_2": "aqa-business-9-mark-standalone",
        "analysis_3": "aqa-business-9-mark-standalone",
    },
    "paper_2": {
        "analyse": "aqa-business-9-mark-analysis",
        "analyse_1": "aqa-business-9-mark-analysis",
        "analyse_2": "aqa-business-9-mark-analysis",
    },
    "paper_3": {
        "analyse_1": "aqa-business-12-mark-analysis",
        "analyse_2": "aqa-business-12-mark-analysis",
        "evaluate_4": "aqa-business-24-mark-evaluation",
    },
}

BUSINESSES = [
    "Aster Cycles",
    "Beacon Foods",
    "Cobalt Learning",
    "Driftwood Furniture",
    "Elm Health",
    "Fjord Outdoor",
    "Grove Mobility",
    "Harbour Analytics",
]
MARKETS = [
    "urban delivery",
    "home energy",
    "specialist training",
    "plant-based food",
    "accessible tourism",
    "repairable electronics",
]
MCQ_TOPIC_IDS = {
    1: "business-1",
    2: "business-2",
    3: "business-3",
    4: "business-4",
    5: "business-5",
    6: "business-4",
    7: "business-5",
    8: "business-8",
    9: "business-9",
    10: "business-4",
    11: "business-6",
    12: "business-10",
    13: "business-7",
    14: "business-2",
    15: "business-10",
}
FACTS = {
    "business-1": (
        "Which objective is most directly concerned with owners' return?",
        "Profit",
        ["Market mapping", "Capacity utilisation", "Labour turnover"],
    ),
    "business-2": (
        "Which leadership style gives employees the greatest role in decisions?",
        "Democratic",
        ["Autocratic", "Paternalistic only", "Scientific"],
    ),
    "business-3": (
        "Which measure compares a firm's sales with total market sales?",
        "Market share",
        ["Labour productivity", "Gearing", "Payback"],
    ),
    "business-4": (
        "Which method aims to minimise inventory held?",
        "Just in Time",
        ["Market penetration", "Retrenchment", "Job rotation"],
    ),
    "business-5": (
        "Which item is a cash inflow?",
        "Receipts from customers",
        ["Depreciation", "Closing inventory", "Trade credit offered"],
    ),
    "business-6": (
        "Which measure records employees leaving during a period?",
        "Labour turnover",
        ["Capacity utilisation", "Gross margin", "Market growth"],
    ),
    "business-7": (
        "Which framework examines political and technological change?",
        "PEST analysis",
        ["Boston Matrix", "Payback", "Decision tree"],
    ),
    "business-8": (
        "Which Ansoff option combines new products with new markets?",
        "Diversification",
        ["Market penetration", "Market development", "Product development"],
    ),
    "business-9": (
        "Which method joins two businesses into one ownership structure?",
        "Merger",
        ["Organic growth", "Delegation", "Benchmarking"],
    ),
    "business-10": (
        "Which term describes the shared values and beliefs that shape how employees respond to change?",
        "Organisational culture",
        ["Economies of scale", "Market mapping", "Job enrichment"],
    ),
}
ALTERNATE_FACTS = {
    14: (
        "Which leadership style gives a manager sole authority over decisions?",
        "Autocratic",
        ["Democratic", "Laissez-faire", "Paternalistic only"],
    ),
}


def _apply_case_content(
    question: GeneratedQuestion,
    business: str,
    case_revision: str | None,
    case_details: dict[int, list[str]],
    *,
    with_case_analysis: bool,
    with_synoptic_case: bool,
) -> GeneratedQuestion:
    """Bind the question to its versioned case and collect public extract facts."""
    decision: CaseAnalysis | CaseEvaluation | None = (
        CASE_ANALYSES.get(question.number) if with_case_analysis else None
    )
    if (
        with_case_analysis
        and question.number == "03.1"
        and case_revision not in BUSINESS_PAPER_TWO_APPLIED_REVISIONS
    ):
        decision = REGIONAL_DISTRIBUTION
    if case_revision in (
        BUSINESS_PAPER_TWO_CASE_EVALUATION,
        *BUSINESS_PAPER_TWO_BOUND_CASE_REVISIONS,
    ):
        decision = decision or CASE_EVALUATIONS.get(question.number)
    if decision is not None:
        question = decision.apply(
            question,
            business,
            applied_credit=case_revision in BUSINESS_PAPER_TWO_APPLIED_REVISIONS,
        )
        case_details.setdefault(decision.extract, []).append(decision.facts)
        if case_revision in BUSINESS_PAPER_TWO_BOUND_CASE_REVISIONS:
            question.authoring_context["preserve_mark_scheme"] = True
    if (
        case_revision in BUSINESS_PAPER_TWO_BOUND_CASE_REVISIONS
        and question.number in CASE_EXPLANATIONS
    ):
        question = apply_case_explanation(question, business, revision=case_revision)
    if with_synoptic_case:
        marking_bands = [
            line for line in question.mark_scheme if line.startswith("Level ")
        ]
        cases = SYNOPTIC_QUESTIONS
        if case_revision == BUSINESS_PAPER_THREE_FORECAST:
            cases = FORECAST_QUESTIONS
        elif case_revision == BUSINESS_PAPER_THREE_RESEARCH:
            cases = RESEARCH_QUESTIONS
        question = cases[question.number].apply(question, business)
        question.authoring_context["preserve_mark_scheme"] = True
        if marking_bands and case_revision in (
            BUSINESS_PAPER_THREE_REGISTERED_MARKING,
            BUSINESS_PAPER_THREE_WRITTEN_CREDIT,
            BUSINESS_PAPER_THREE_GRID,
            *BUSINESS_PAPER_THREE_RESEARCH_REVISIONS,
        ):
            question.mark_scheme.extend(["Levels-based marking", *marking_bands])
    return question


def _choose_business(rng: random.Random, paper_id: str, case_names: set[str]) -> str:
    business = rng.choice(BUSINESSES)
    if paper_id == "paper_2":
        if business in case_names:
            # Keep the same RNG draw for the case and its numerical evidence.
            start = BUSINESSES.index(business)
            replacement = next(
                (
                    name
                    for name in BUSINESSES[start:] + BUSINESSES[:start]
                    if name not in case_names
                ),
                None,
            )
            if replacement is None:
                raise ValueError("Not enough distinct businesses for Paper 2.")
            business = replacement
        case_names.add(business)
    return business


_SALES_YEARS = ("2021", "2022", "2023", "2024", "2025")


def sales_periods(values: list[float]) -> dict[str, tuple[float, float]]:
    """Keep question 02.1 distinct from the full-period comparison in 01.1."""
    readings = zip(_SALES_YEARS[1:], values[1:], strict=True)
    return {
        f"{start} to {end}": (base, final)
        for (start, base), (end, final) in combinations(readings, 2)
        if base != final and base != 100 and (base, final) != (values[0], values[-1])
    }


def build_paper(
    rule: PaperRule,
    syllabus: Syllabus,
    seed: int | None = None,
    *,
    legacy_paper_two: bool = False,
    legacy_paper_three: bool = False,
    case_revision: str | None = None,
    sales_period: str | None = None,
) -> GeneratedPaper:
    run_seed = seed if seed is not None else secrets.randbits(64)
    with_case_analysis = rule.id == "paper_2" and not legacy_paper_two
    with_synoptic_case = rule.id == "paper_3" and not legacy_paper_three
    if rule.id == "paper_1" or with_case_analysis or with_synoptic_case:
        # Validation fills in demand and timing. Enrich from a private rule so
        # a first build and a repeat build have the same authoring context.
        rule = rule.model_copy(deep=True)
        validate_rule(rule, syllabus.topic_ids)
    if with_case_analysis:
        if case_revision is None:
            case_revision = BUSINESS_PAPER_TWO_VOLUME
        if case_revision not in BUSINESS_PAPER_TWO_CASE_REVISIONS:
            raise ValueError("Unsupported Business Paper 2 case source revision.")
    elif with_synoptic_case:
        if case_revision is None:
            case_revision = BUSINESS_PAPER_THREE_FORECAST
        if case_revision not in BUSINESS_PAPER_THREE_CASE_REVISIONS:
            raise ValueError("Unsupported Business Paper 3 case source revision.")
    elif case_revision is not None:
        raise ValueError(
            "A case source revision requires a versioned Business case paper."
        )
    if sales_period is not None and case_revision != BUSINESS_PAPER_TWO_VOLUME:
        raise ValueError(
            "A chosen sales period requires the current Business Paper 2 case"
        )
    scheme_policy = BUSINESS_SCHEME_POLICIES.get(rule.id)
    scheme_date = generation_date().isoformat() if scheme_policy else None
    rng = random.Random(run_seed)
    topics = [topic for topic in syllabus.topics if topic.id in rule.allowed_topic_ids]
    rng.shuffle(topics)
    topic_cursor = 0
    sections: list[GeneratedSection] = []
    case_names: set[str] = set()
    for section_rule in rule.sections:
        options: list[GeneratedOption] = []
        for option_index in range(section_rule.option_count):
            question_rules = resolve_question_rules(section_rule, option_index + 1)
            business = _choose_business(rng, rule.id, case_names)
            market = rng.choice(MARKETS)
            case_id = rng.randint(1000, 9999)
            values = index_series(rng)
            questions: list[GeneratedQuestion] = []
            case_details: dict[int, list[str]] = {}
            for question_index, question_rule in enumerate(question_rules):
                topic = topics[topic_cursor % len(topics)]
                topic_cursor += 1
                if question_rule.kind == "multiple_choice":
                    required_topic = MCQ_TOPIC_IDS.get(option_index + 1)
                    if required_topic:
                        topic = next(
                            item for item in topics if item.id == required_topic
                        )
                    question = _mcq(option_index + 1, topic, rng, question_rule)
                else:
                    # Fiscal policy is an external influence in the PEST analysis.
                    if rule.id == "paper_1" and question_rule.id == "analysis_2":
                        topic = next(item for item in topics if item.id == "business-7")
                    if rule.id == "paper_1" and question_rule.id == "analysis_3":
                        topic = next(item for item in topics if item.id == "business-6")
                    if (
                        case_revision in BUSINESS_PAPER_TWO_APPLIED_REVISIONS
                        and question_rule.id == "calculate"
                    ):
                        topic = next(item for item in topics if item.id == "business-5")
                    question = _written_question(
                        question_rule,
                        _number(rule.id, section_rule.id, option_index, question_index),
                        topic,
                        business,
                        case_id,
                        values,
                        rng,
                        distinct_index_credit=case_revision
                        in BUSINESS_PAPER_TWO_APPLIED_REVISIONS,
                        sales_period=sales_period,
                    )
                    question = _apply_case_content(
                        question,
                        business,
                        case_revision,
                        case_details,
                        with_case_analysis=with_case_analysis,
                        with_synoptic_case=with_synoptic_case,
                    )
                if scheme_policy:
                    question.authoring_context[BUSINESS_SCHEME_MARKER] = scheme_policy
                    question.authoring_context[BUSINESS_SCHEME_DATE] = scheme_date
                if with_case_analysis or with_synoptic_case:
                    question.authoring_context[BUSINESS_CASE_SOURCE_REVISION] = (
                        case_revision
                    )
                questions.append(question)
            stimulus_count = _stimulus_count(rule.id, section_rule.id)
            has_shared_chart = not (rule.id == "paper_1" and section_rule.id == "A")
            chart_title = ""
            if case_revision in BUSINESS_PAPER_THREE_RESEARCH_REVISIONS:
                chart_title = f"Historical indices for {business} (2020 = 100)"
            elif has_shared_chart:
                metric = (
                    "Business sales index"
                    if rule.id == "paper_2"
                    else "Performance index"
                )
                chart_title = f"{metric} for {business}"
            chart_labels = list(_SALES_YEARS) if has_shared_chart else []
            chart_values = values if has_shared_chart else []
            stimulus = [
                _extract(
                    topics[(topic_cursor + index) % len(topics)],
                    business,
                    market,
                    case_id,
                    rng,
                    index + 1,
                    case_revision=case_revision,
                    case_number=len(sections) + 1
                    if case_revision in BUSINESS_PAPER_TWO_APPLIED_REVISIONS
                    else None,
                )
                for index in range(stimulus_count)
            ]
            for index, facts in case_details.items():
                stimulus[index - 1] = " ".join((stimulus[index - 1], *facts))
            options.append(
                GeneratedOption(
                    id=f"{section_rule.id}{option_index + 1}",
                    title=(
                        business
                        if stimulus_count
                        else f"Question {_number(rule.id, section_rule.id, option_index, 0)}"
                    ),
                    stimulus=stimulus,
                    chart_title=chart_title,
                    chart_labels=chart_labels,
                    chart_values=chart_values,
                    questions=questions,
                )
            )
        sections.append(
            GeneratedSection(
                id=section_rule.id,
                answer_options=section_rule.answer_options,
                candidate_marks=section_rule.candidate_marks,
                title=section_rule.title,
                instructions=_instructions(rule.id, section_rule.id),
                options=options,
            )
        )
    paper = GeneratedPaper(
        paper_id=rule.id,
        paper_code=rule.code,
        title=rule.title,
        duration_minutes=rule.duration_minutes,
        total_marks=rule.total_marks,
        seed=run_seed,
        sections=sections,
    )
    printed_policies = _PRINTED_LEVEL_POLICIES.get(rule.id)
    if rule.id == "paper_2" and legacy_paper_two:
        printed_policies = None
    elif case_revision in (
        BUSINESS_PAPER_TWO_CASE_EVALUATION,
        *BUSINESS_PAPER_TWO_BOUND_CASE_REVISIONS,
    ):
        printed_policies = {
            **_PRINTED_LEVEL_POLICIES["paper_2"],
            "evaluate": "aqa-business-16-mark-evaluation",
        }
    paper = enrich_paper(
        paper,
        syllabus.topics,
        subject="business",
        printed_level_policies=printed_policies,
    )
    validate_paper(paper, rule, syllabus)
    return paper


def validate_paper(paper: GeneratedPaper, rule: PaperRule, syllabus: Syllabus) -> None:
    validate_generated_paper(paper, rule, syllabus.topic_ids)
    if rule.id != "paper_1":
        return
    for section in paper.sections:
        for option in section.options:
            financial_tasks = {question.rule_id for question in option.questions} & {
                "current_ratio",
                "roce_calculation",
            }
            if financial_tasks:
                financials = FinancialPosition.from_chart_values(option.chart_values)
                if "current_ratio" in financial_tasks:
                    _ = financials.current_ratio
                if (
                    "roce_calculation" in financial_tasks
                    and financials.capital_employed == 0
                ):
                    raise ValueError("ROCE requires nonzero capital employed")


def _number(
    paper_id: str, section_id: str, option_index: int, question_index: int
) -> str:
    if paper_id == "paper_1":
        if section_id == "B":
            return str(16 + question_index)
        if section_id == "C":
            return str(21 + option_index)
        if section_id == "D":
            return str(23 + option_index)
    if paper_id == "paper_2":
        return f"0{section_id}.{question_index + 1}"
    return f"0{question_index + 1}"


def _stimulus_count(paper_id: str, section_id: str) -> int:
    if paper_id == "paper_3":
        return 6
    if paper_id == "paper_2":
        return 3
    if paper_id == "paper_1" and section_id == "B":
        return 2
    return 0


def _performance_statements(
    business: str,
) -> tuple[str, str, list[str], dict[str, object]]:
    correct = "Statement 1 is true, Statement 2 is false"
    choices = [
        correct,
        "Statement 1 is false, Statement 2 is true",
        "Both statements are true",
        "Both statements are false",
    ]
    prompt = (
        f"The performance table for {business} is shown below. Statement 1: labour "
        "turnover is worse than target. Statement 2: capacity utilisation exceeded "
        "target. Which option is correct?"
    )
    authoring_context: dict[str, object] = {
        "preserve_prompt": True,
        "preserve_mark_scheme": True,
        "selected_response_contract": {
            "version": "selected-response-v1",
            "operation": "performance_statements",
            "inputs": {},
            "rows": [
                {
                    "label": "Capacity utilisation",
                    "target": "90",
                    "actual": "88",
                    "better_when": "higher",
                },
                {
                    "label": "Labour turnover",
                    "target": "12",
                    "actual": "17",
                    "better_when": "lower",
                },
                {
                    "label": "Market share",
                    "target": "13",
                    "actual": "15",
                    "better_when": "higher",
                },
                {
                    "label": "ROCE",
                    "target": "16",
                    "actual": "12",
                    "better_when": "higher",
                },
            ],
            "unit": "classification",
            "decimal_places": 0,
        },
    }
    return prompt, correct, choices, authoring_context


def _mcq(
    number: int,
    topic: Topic,
    rng: random.Random,
    rule: QuestionRule,
) -> GeneratedQuestion:
    business = rng.choice(BUSINESSES)
    authoring_context: dict[str, object] = {}
    if number == 6:
        correct = "A rise in selling price and a fall in variable cost per unit"
        choices = [
            correct,
            "A fall in selling price and a rise in variable cost per unit",
            "A rise in fixed costs and a fall in output",
            "A fall in capacity and a rise in fixed costs",
        ]
        prompt = (
            "Figure 1 shows a change in the break-even point of a product from M to N. "
            "Which combination of changes is most likely to explain the movement?"
        )
        authoring_context = {
            "preserve_prompt": True,
            "preserve_mark_scheme": True,
            "selected_response_contract": {
                "version": "selected-response-v1",
                "operation": "break_even_change",
                "inputs": {
                    "fixed_cost_before": "60",
                    "price_before": "5",
                    "variable_cost_before": "3",
                    "fixed_cost_after": "60",
                    "price_after": "6",
                    "variable_cost_after": "2",
                },
                "unit": "effect",
                "decimal_places": 0,
            },
        }
    elif number == 7:
        correct = "£3m"
        choices = [correct, "£7m", "£10m", "£14m"]
        prompt = (
            f"The financial data shown apply to {business}. What was its profit for "
            "the year after taxation?"
        )
        authoring_context = {
            "preserve_prompt": True,
            "preserve_mark_scheme": True,
            "selected_response_contract": {
                "version": "selected-response-v1",
                "operation": "after_tax_profit",
                "inputs": {
                    "revenue": "20",
                    "cost_of_sales": "6",
                    "operating_expenses": "4",
                    "taxation": "7",
                },
                "unit": "GBPm",
                "decimal_places": 0,
            },
        }
    elif number == 10:
        correct = "Factory B"
        choices = [correct, "Factory A", "Factory C", "Factory D"]
        prompt = (
            f"{business} compares four factories. Which factory has the highest labour "
            "productivity?"
        )
        authoring_context = {
            "preserve_prompt": True,
            "preserve_mark_scheme": True,
            "selected_response_contract": {
                "version": "selected-response-v1",
                "operation": "highest_productivity",
                "inputs": {},
                "rows": [
                    {"label": "Factory A", "output": "900", "employees": "60"},
                    {"label": "Factory B", "output": "840", "employees": "40"},
                    {"label": "Factory C", "output": "800", "employees": "50"},
                    {"label": "Factory D", "output": "750", "employees": "50"},
                ],
                "unit": "classification",
                "decimal_places": 0,
            },
        }
    elif number == 12:
        correct = "Strategic drift"
        choices = [correct, "Strategic fit", "Market penetration", "Retrenchment"]
        prompt = (
            "Use the evidence table to compare change in the external environment "
            "with change in the business's strategy. Which concept best describes "
            "the relationship shown?"
        )
        authoring_context = {
            "preserve_prompt": True,
            "preserve_mark_scheme": True,
            "selected_response_contract": {
                "version": "selected-response-v1",
                "operation": "strategic_drift",
                "inputs": {"external_change": "high", "strategic_change": "low"},
                "unit": "classification",
                "decimal_places": 0,
            },
        }
    elif number == 13:
        prompt, correct, choices, authoring_context = _performance_statements(business)
    elif number == 5:
        revenue = rng.randint(14, 48)
        cost = rng.randint(4, revenue - 3)
        correct = f"£{revenue - cost}m"
        choices = [
            correct,
            f"£{revenue + cost}m",
            f"£{cost}m",
            f"£{max(1, revenue - cost - 2)}m",
        ]
        choices = list(dict.fromkeys(choices))
        while len(choices) < 4:
            choices.append(f"£{revenue + len(choices)}m")
        prompt = (
            f"{business} has revenue of £{revenue}m and cost of sales of "
            f"£{cost}m. What is its gross profit?"
        )
        authoring_context = {
            # The revenue and cost roles must agree with the calculated key.
            "preserve_prompt": True,
            "preserve_mark_scheme": True,
            "selected_response_contract": {
                "version": "selected-response-v1",
                "operation": "gross_profit",
                "inputs": {"revenue": str(revenue), "cost_of_sales": str(cost)},
                "unit": "GBPm",
                "decimal_places": 0,
            },
        }
    else:
        stem, correct, distractors = ALTERNATE_FACTS.get(number, FACTS[topic.id])
        choices = [correct, *distractors]
        prompt = stem
    rng.shuffle(choices)
    answer = choices.index(correct)
    return GeneratedQuestion(
        rule_id="mcq",
        number=f"{number:02d}",
        marks=1,
        kind="multiple_choice",
        command_word="Select",
        topic_id=topic.id,
        prompt=prompt,
        choices=choices,
        correct_choice=answer,
        mark_scheme=[f"Option {'ABCD'[answer]}: {correct}."],
        authoring_context=authoring_context,
        assessment_objectives=dict(rule.assessment_objectives),
        intended_demand=rule.intended_demand or "low",
        expected_minutes=rule.expected_minutes,
        task_operation=rule.task_operation,
        source_dependency=rule.source_dependency,
    )


def _growth_from_index(values: list[float]) -> tuple[str, dict[str, object]]:
    context = percentage_change_context(values[0], values[-1])
    start, end = Decimal(str(values[0])), Decimal(str(values[-1]))
    change = (end - start) / start * 100
    output = NumericOutput.model_validate(context["calculation_output"])
    return display(change, output), context


def _financial_calculation(
    rule: QuestionRule, business: str, values: list[float]
) -> tuple[str, list[str], list[MarkSchemePoint], dict[str, object]]:
    authoring_context: dict[str, object]
    financials = FinancialPosition.from_chart_values(values)
    if rule.id == "current_ratio":
        ratio = format_number(financials.current_ratio)
        prompt = (
            f"Calculate the current ratio for {business} for 2024. Show your working."
        )
        scheme = [
            "Current ratio = current assets ÷ current liabilities.",
            (
                f"Current assets = {financials.inventories} + "
                f"{financials.receivables} + {financials.cash} = "
                f"£{financials.current_assets}m."
            ),
            (f"Substitution: {financials.current_assets} ÷ {financials.payables}."),
            f"Answer: {ratio}:1 (accept {ratio} without :1).",
        ]
        financial_inputs = {
            "inventories": financials.inventories,
            "receivables": financials.receivables,
            "cash": financials.cash,
            "current_liabilities": financials.payables,
        }
        authoring_context = {
            "preserve_prompt": True,
            "preserve_mark_scheme": True,
            "source_data": financial_inputs,
            "verified_answers": {"current_ratio": financials.current_ratio},
        }
    elif rule.id == "roce_calculation":
        operating_profit = format_number(financials.operating_profit_at_twelve_percent)
        prompt = (
            f"{business} achieved a Return on Capital Employed (ROCE) of 12%. "
            "Using the extract from its statement of financial position, calculate "
            "its operating profit. Show your working."
        )
        scheme = [
            "ROCE = operating profit ÷ capital employed × 100.",
            (
                f"Capital employed = {financials.total_equity} + "
                f"{financials.non_current_liabilities} = "
                f"£{financials.capital_employed}m."
            ),
            f"Substitution and rearrangement: 12 × {financials.capital_employed} ÷ 100.",
            f"Operating profit = £{operating_profit}m.",
        ]
        financial_inputs = {
            "total_equity": financials.total_equity,
            "non_current_liabilities": financials.non_current_liabilities,
            "capital_employed": financials.capital_employed,
            "roce_percent": 12,
        }
        authoring_context = {
            "preserve_prompt": True,
            "preserve_mark_scheme": True,
            "source_data": financial_inputs,
            "verified_answers": {
                "operating_profit": financials.operating_profit_at_twelve_percent
            },
        }
    else:
        raise ValueError(f"Unsupported financial calculation {rule.id}")
    structured_scheme = [
        MarkSchemePoint(
            text=scheme[0],
            marks=1,
            assessment_objective="AO1",
        ),
        *[
            MarkSchemePoint(
                text=text,
                marks=1,
                assessment_objective="AO2",
            )
            for text in scheme[1:]
        ],
    ]
    from Backend.Core.numeric_integrity import (
        AQA_BUSINESS_FINANCIAL_WORK,
        MONEY,
        NUMBER,
    )

    is_ratio = rule.id == "current_ratio"
    expressions, _ = AQA_BUSINESS_FINANCIAL_WORK[rule.id]
    source = {
        key: value
        for key, value in financial_inputs.items()
        if key != "capital_employed"
    }
    outputs = (
        [
            NumericOutput(
                role="current_assets",
                unit="GBPm",
                decimal_places=0,
                scheme_pattern=rf"^Current assets =[^\n=]*=\s*{MONEY}m",
            ),
            NumericOutput(
                role="current_ratio",
                unit="1",
                decimal_places=2,
                scheme_pattern=rf"^Answer: (?P<value>{NUMBER}):1",
            ),
        ]
        if is_ratio
        else [
            NumericOutput(
                role="capital_employed",
                unit="GBPm",
                decimal_places=0,
                scheme_pattern=rf"^Capital employed =[^\n=]*=\s*{MONEY}m",
            ),
            NumericOutput(
                role="operating_profit",
                unit="GBPm",
                decimal_places=2,
                scheme_pattern=rf"^Operating profit =\s*{MONEY}m",
            ),
        ]
    )
    authoring_context.update(
        {
            "calculation_variables": source,
            "calculation_input_units": {
                key: "%" if key == "roce_percent" else "GBPm" for key in source
            },
            "calculation_expressions": expressions,
            "calculation_outputs": [output.model_dump() for output in outputs],
            "item_specific_mark_scheme": True,
        }
    )
    return prompt, scheme, structured_scheme, authoring_context


def _essay_content(
    rule: QuestionRule,
    topic: Topic,
    point: str,
    values: list[float],
    rng: random.Random,
) -> tuple[str, list[str], dict[str, object]]:
    visible_growth, _ = _growth_from_index(values)
    market = rng.choice(MARKETS)
    alternatives = [candidate for candidate in topic.points if candidate != point]
    if not alternatives:
        raise ValueError("A comparative essay requires two distinct syllabus points")
    comparator = rng.choice(alternatives)
    objective = rng.choice(
        [
            "operating profit",
            "market share",
            "long-term cash flow",
            "customer retention",
        ]
    )
    horizon = rng.randint(3, 6)
    investment_budget = rng.randint(2, 15)
    prompt = (
        f"A business operating in {market} recorded revenue growth of "
        f"{visible_growth} last year and has an investment budget of "
        f"£{investment_budget}m. Evaluate whether prioritising {point} rather than "
        f"{comparator} is likely to be the better way to improve {objective} over the next "
        f"{horizon} years."
    )
    content = [
        f"Accurate explanation of {point} and how it could affect {objective}.",
        (
            f"A developed route for {point}: identify an intermediate effect on "
            f"revenue, cost, capability or risk in {market}, then link it to "
            f"{objective}."
        ),
        (
            f"Use the visible evidence of {visible_growth} revenue growth, the "
            f"£{investment_budget}m budget and the {horizon}-year horizon to assess "
            "scale, affordability and timing."
        ),
        (
            f"A developed counter-route for {comparator}: explain an intermediate "
            f"effect and why it could have a stronger impact on {objective}."
        ),
        (
            f"Interaction and contingency: the effect of {point} may depend on "
            f"{comparator}, competitor responses and implementation constraints in "
            f"{market}."
        ),
        (
            f"Comparative judgement: decide between {point} and {comparator} using "
            f"relative magnitude, timing, likelihood and the stated objective of "
            f"improving {objective}."
        ),
    ]
    scheme = _levels(rule.marks, content)
    authoring_context: dict[str, object] = {
        "task_context": {
            "driver": point,
            "comparator": comparator,
            "market": market,
            "objective": objective,
            "revenue_growth": visible_growth,
            "investment_budget": f"£{investment_budget}m",
            "horizon": f"{horizon} years",
        },
        "required_prompt_terms": [
            point,
            comparator,
            market,
            objective,
            visible_growth,
            f"£{investment_budget}m",
            f"{horizon} years",
        ],
        "required_mark_scheme_terms": [
            point,
            comparator,
            market,
            objective,
            visible_growth,
            f"£{investment_budget}m",
            f"{horizon}-year",
        ],
        "observable_mark_points": content,
    }
    if business_evaluation_work(prompt):
        authoring_context["preserve_prompt"] = True
    return prompt, scheme, authoring_context


def _written_question(
    rule: QuestionRule,
    number: str,
    topic: Topic,
    business: str,
    case_id: int,
    values: list[float],
    rng: random.Random,
    *,
    distinct_index_credit: bool = False,
    sales_period: str | None = None,
) -> GeneratedQuestion:
    point = rng.choice(topic.points)
    context = f"the extracts about {business}"
    structured_scheme: list[MarkSchemePoint] = []
    authoring_context: dict[str, object] = {}
    if rule.id not in {"current_ratio", "roce_calculation"}:
        FinancialPosition.validate_chart_values(values)
    if values and values[0] == 0:
        raise ValueError("The starting index must be positive.")
    if rule.id in {"current_ratio", "roce_calculation"}:
        prompt, scheme, structured_scheme, authoring_context = _financial_calculation(
            rule, business, values
        )
    elif rule.id == "analysis_1" and rule.marks == 9:
        authoring_context.update(preserve_prompt=True, item_specific_mark_scheme=True)
        prompt = (
            f"Analyse how the restructuring shown in the table might affect {business}'s "
            "speed of response to customer enquiries."
        )
        scheme = [
            "The span of control widens from 5 to 15 and the number of levels falls from 6 to 4.",
            "Fewer management levels can reduce approval steps, so employees may resolve enquiries sooner.",
            "A manager with more direct reports may have less time for escalations, delaying complex enquiries.",
            "Credit either direction when the response explains how the changed structure affects enquiry handling.",
        ]
    elif rule.id == "analysis_2" and rule.marks == 9:
        authoring_context.update(preserve_prompt=True, item_specific_mark_scheme=True)
        prompt = FISCAL_POLICY_PROMPT
        scheme = [
            "Higher public health spending could increase orders from hospitals and clinics, increasing the supplier's sales.",
            "Additional orders could spread fixed costs over more units if the supplier has spare capacity.",
            "Higher employer taxes could raise labour costs, reducing margins if procurement contracts fix selling prices.",
            "Credit other fiscal changes with a linked effect on a healthcare products business.",
        ]
    elif rule.id == "analysis_3" and rule.marks == 9:
        authoring_context.update(preserve_prompt=True, item_specific_mark_scheme=True)
        prompt = INNOVATION_HR_PROMPT
        scheme = [
            "The factory needs specialist skills, so HR could recruit staff to program and test its new robots.",
            "Retraining current staff to operate the robots safely could reduce errors when assembly starts.",
            "Taking assemblers off the line for training reduces output unless HR arranges shift cover.",
            "Credit other developed HR responses applied to the factory’s move to robotic assembly.",
        ]
    elif rule.kind == "calculation":
        period = "2021 to 2025"
        if number == "02.1" and sales_period is not None:
            periods = sales_periods(values)
            if not isinstance(sales_period, str) or sales_period not in periods:
                raise ValueError("Invalid comparison period for Business question 02.1")
            period = sales_period
            values = list(periods[period])
            authoring_context["sales_period"] = period
        visible_growth, growth_context = _growth_from_index(values)
        authoring_context.update(growth_context)
        if "." in number:
            prompt = (
                f"Using the business sales index for {business}, calculate the "
                f"percentage change from {period}. Give your answer to one "
                "decimal place."
            )
        else:
            prompt = (
                f"Using the performance data for {business}, calculate the percentage "
                "change in the index. Give your answer to one decimal place."
            )
        scheme = [
            "Method: (final index − initial index) ÷ initial index × 100.",
            f"Substitution: ({values[-1]} − {values[0]}) ÷ {values[0]} × 100.",
            f"Answer: {visible_growth}.",
            "Award method credit: 1 for formula, 1 for substitution; the correct answer alone earns 3.",
        ]
        if distinct_index_credit:
            # The first case requires selecting business sales from two series.
            # The second supplies a single series and tests the calculation alone.
            scheme[3] = (
                "Award method credit for the formula (1) and selecting and substituting the business sales figures rather than market values (1). A correct final percentage earns 3."
                if "AO2" in rule.assessment_objectives
                else "Award method credit for the formula (1) and correct use of the initial value as the denominator in the substitution (1). A correct final percentage earns 3."
            )
        # Only substitution assesses applying the source figures where AO2 is
        # allocated; formula knowledge and numerical execution remain AO1.
        structured_scheme = [
            MarkSchemePoint(text=scheme[0], marks=1, assessment_objective="AO1"),
            MarkSchemePoint(
                text=scheme[1],
                marks=1,
                assessment_objective=(
                    "AO2" if "AO2" in rule.assessment_objectives else "AO1"
                ),
            ),
            MarkSchemePoint(
                text=scheme[2],
                marks=1,
                assessment_objective="AO1",
                credit_type="answer",
            ),
            MarkSchemePoint(text=scheme[3], marks=0, credit_type="guidance"),
        ]
        authoring_context["item_specific_mark_scheme"] = True
    elif rule.kind == "analysis":
        # A topic-level draft is not an authoritative key. Case-specific tasks
        # that replace it supply their own credit and lock policy.
        authoring_context["preserve_mark_scheme"] = False
        prompt = (
            f"{rule.command_word} how {point} may affect {business}. Use the information "
            f"in {context} and develop linked business reasoning."
        )
        scheme = [
            f"Accurate knowledge of {topic.title}.",
            f"Application to the figures and circumstances of {business}.",
            f"Developed cause-and-effect reasoning involving {point}.",
            "Credit a relevant calculation, model or counter-effect.",
        ]
    elif rule.kind == "essay":
        prompt, scheme, authoring_context = _essay_content(
            rule, topic, point, values, rng
        )
    else:
        prompt = (
            f"Evaluate whether action on {point} is the best strategic response for "
            f"{business}. Use the evidence in {context} and make a supported judgement."
        )
        if rule.id == "evaluate_4":
            scheme = [
                f"Explain what action on {point} would involve for {business}.",
                f"Use a specific figure, constraint or event in the extracts about {business} to establish why the action may be needed.",
                "Link the proposed action to an intermediate effect and a relevant strategic outcome.",
                "Develop a credible alternative and explain what it would achieve in the same case.",
                "Weigh the routes using a case-specific constraint, risk or timescale that could change the decision.",
                f"Make a supported judgement on whether action on {point} is the best strategic response for {business}.",
            ]
            authoring_context["item_specific_mark_scheme"] = True
        else:
            scheme = _levels(rule.marks, _evaluation_content(topic, point))
    return GeneratedQuestion(
        rule_id=rule.id,
        number=number,
        marks=rule.marks,
        kind=rule.kind,
        command_word=rule.command_word,
        topic_id=topic.id,
        prompt=prompt,
        mark_scheme=scheme,
        structured_mark_scheme=structured_scheme,
        authoring_context=authoring_context,
        assessment_objectives=dict(rule.assessment_objectives),
        intended_demand=rule.intended_demand or "standard",
        expected_minutes=rule.expected_minutes,
        task_operation=rule.task_operation,
        source_dependency=rule.source_dependency,
    )


def _levels(marks: int, content: list[str]) -> list[str]:
    bands = {
        16: [
            "Level 4 (13–16): excellent knowledge, sustained contextual analysis, balanced evaluation and a supported judgement.",
            "Level 3 (9–12): good knowledge and developed analysis with relevant evaluation, though balance or context may be uneven.",
            "Level 2 (5–8): some accurate knowledge and linked reasoning; evaluation is limited.",
            "Level 1 (1–4): isolated relevant points or assertions.",
        ],
        20: [
            "Level 5 (17–20): excellent contextual analysis, sustained evaluation and a fully supported strategic judgement.",
            "Level 4 (13–16): good developed analysis and balanced evaluation with a supported judgement.",
            "Level 3 (9–12): sound analysis and some evaluation, with uneven context or balance.",
            "Level 2 (5–8): limited analytical chains and weak evaluation.",
            "Level 1 (1–4): isolated points or unsupported assertions.",
        ],
        25: [
            "Level 5 (21–25): excellent knowledge, sustained analysis, balanced evaluation and a fully supported judgement.",
            "Level 4 (16–20): good developed analysis and relevant evaluation with a supported judgement.",
            "Level 3 (11–15): sound analysis and some evaluation, with uneven context or balance.",
            "Level 2 (6–10): limited analytical chains and weak evaluation.",
            "Level 1 (1–5): isolated points or unsupported assertions.",
        ],
    }
    return [
        *content,
        *bands[marks],
        "Level 0 (0): no creditworthy material.",
    ]


def _evaluation_content(topic: Topic, point: str) -> list[str]:
    return [
        f"Indicative content: {topic.title}; {point}; application to the business.",
        "Consider objectives, stakeholder effects, quantitative evidence, risk, time and alternatives.",
    ]


def _extract(
    topic: Topic,
    business: str,
    market: str,
    case_id: int,
    rng: random.Random,
    index: int,
    *,
    case_revision: str | None = None,
    case_number: int | None = None,
) -> str:
    employee_count = rng.randint(80, 2400)
    share = rng.randint(9, 58)
    growth = rng.randint(-8, 19)
    point = topic.points[(index - 1) % len(topic.points)]
    unit_cost = rng.randint(18, 95)
    price = unit_cost + rng.randint(8, 70)
    capacity = rng.randint(62, 94)
    engagement = rng.randint(48, 86)
    investment = rng.randint(2, 18)
    time_horizon = rng.randint(2, 6)
    role = (index - 1) % 6
    paper_two = case_revision in BUSINESS_PAPER_TWO_CASE_REVISIONS
    research = case_revision in BUSINESS_PAPER_THREE_RESEARCH_REVISIONS
    if research:
        market = CASE_PRODUCT_MARKETS[business]
    if role == 0:
        sales_measure = ""
        if case_revision == BUSINESS_PAPER_TWO_VOLUME:
            market = CASE_PRODUCT_MARKETS[business]
            sales_measure = "The business sales index tracks the number of units sold. "
        elif paper_two:
            market = CASE_MARKETS[business]
        review = "" if paper_two else f"Managers are reviewing {point}. "
        profile = (
            f"Extract {index}. {business} competes in the {market} market. It employs "
            f"{employee_count} people, holds an estimated {share}% market share and recorded "
            f"revenue growth of {growth}% last year. Its average selling price is £{price}, "
            f"compared with a unit cost of £{unit_cost}. {sales_measure}"
        )
        if research:
            return (
                f"{profile}Only customers who had placed at least three orders were invited "
                f"to take part in a survey. Of those who replied, {capacity}% chose "
                "reliable delivery as the main reason for ordering. Based on these "
                "results, managers plan to advertise reliable delivery to attract first-time buyers."
            )
        return (
            f"{profile}Demand is strongest among customers who value reliability and transparent "
            "pricing, but two new entrants are offering "
            f"lower prices. {review}The forecast assumes that current "
            "customer preferences continue, although the market-research sample was small and "
            "competitor responses are uncertain."
        )
    if role == 1:
        # Keep the staffing and supplier warnings specific to the first case.
        if case_number == 2:
            return (
                f"Extract {index}. Operations at {business} are running at {capacity}% capacity. "
                f"A proposed £{investment}m investment would connect orders to the "
                "scheduling system. The operations director expects the redesign to improve consistency and reduce waste. Staff enter customer instructions twice, once "
                "at booking and again when allocating work. The accounts team pays "
                "a separate fee each time the software supplier updates the system."
            )
        if case_number == 3:
            return (
                f"Extract {index}. Operations at {business} are running at {capacity}% capacity. "
                f"In a staff survey, {engagement}% said that they would like to learn "
                "another role. Most orders arrive at the end of the working day. "
                "Shift supervisors cannot approve overtime without a week's notice."
            )
        forecast = (
            "expects the redesign to improve"
            if paper_two or research
            else f"argues that {point} would improve"
        )
        period = " as of January 2026" if research else ""
        return (
            f"Extract {index}. Operations at {business} are running at {capacity}% capacity{period}. "
            f"Employee engagement is {engagement}%, while absence and labour turnover have "
            "increased in the busiest site. A proposed process redesign would require £"
            f"{investment}m of investment and six weeks of training. The operations director "
            f"{forecast} consistency and reduce waste. Employee "
            "representatives support better training but are concerned about workload, job "
            "security and the reliability of the implementation timetable. Suppliers have "
            "also warned that energy and transport costs may remain volatile."
        )
    if role == 2:
        regions = rng.randint(4, 14)
        if case_number == 3:
            return (
                f"Extract {index}. The board of {business} must choose how to improve order handling across {regions} regions. "
                f"The board has set a {time_horizon}-year sales growth target. "
                "Customers have cancelled orders after long waits even though "
                "the company has spare capacity. Organic expansion would be funded from retained profit. Management is reviewing "
                "the reliability of its order fulfilment and its supply contracts."
            )
        if case_number == 1:
            return (
                f"Extract {index}. The board of {business} must choose a service policy following a survey in {regions} regions. "
                "Many buyers rank delivery reliability above unit price. "
                f"The directors plan to review the survey every {time_horizon} years. "
                "Only customers who ordered more than once were invited to respond."
            )
        review = "" if paper_two or research else f"{point}, "
        expansion = (
            "Organic expansion would be funded from retained profit."
            if paper_two
            else "Organic growth would be slower and funded from retained profit."
        )
        return (
            f"Extract {index}. The board of {business} must choose between organic expansion "
            f"and a partnership with a larger rival. The partnership could provide access to "
            f"{regions} new regional markets within {time_horizon} years, but it "
            "would reduce management control and require shared investment decisions. "
            f"{expansion} Directors are assessing "
            f"{review}the effect on the brand and whether expected economies of scale would "
            "actually be achieved. Forecast cash flows are sensitive to demand growth and the "
            "partner's future pricing policy."
        )
    if role == 3:
        if research:
            return (
                f"Extract {index}. Conditions in the {market} market are changing. "
                f"A new regulation could add {rng.randint(2, 9)}% to operating costs. "
                "A rival offers a comparable product online at a price "
                f"{rng.randint(5, 18)}% below {business}'s offer. Both prices include delivery. "
                "More customers are asking for less packaging. Orders have fallen "
                "since the rival entered the market, but the available evidence comes "
                "from one quarter. Managers do not know how many customers have switched."
            )
        return (
            f"Extract {index}. Conditions in the {market} market are changing. A new "
            f"regulation could add {rng.randint(2, 9)}% to operating costs, while a rival has "
            f"introduced a digital service priced {rng.randint(5, 18)}% below {business}'s "
            "offer. Consumer interest in repairability and lower environmental impact is also "
            f"growing. Managers are considering {point}. Acting quickly could protect market "
            "share, but the available evidence comes from one quarter and may not represent "
            "long-term demand. Delaying the decision would preserve cash but could allow the "
            "rival to establish customer loyalty."
        )
    if role == 4:
        if case_revision == BUSINESS_PAPER_THREE_FORECAST:
            return (
                f"Extract {index}. Stakeholders disagree about the next stage of {business}'s "
                f"strategy. Investors want a return within {time_horizon} years through higher "
                "dividends. Employees favour training and predictable hours. Local residents "
                "want less traffic and lower emissions. A customer survey reports satisfaction "
                f"of {rng.randint(63, 91)}%, although only {rng.randint(4, 12)}% of customers "
                "replied. The managing director favours projects with a short payback period. "
                "The finance director instead prioritises liquidity and wants to keep enough "
                "cash to pay suppliers on time."
            )
        if case_revision == BUSINESS_PAPER_THREE_RESEARCH:
            point = "the time needed to recover the investment"
        return (
            f"Extract {index}. Stakeholders disagree about the next stage of {business}'s "
            f"strategy. Investors want a return within {time_horizon} years; employees favour "
            "training and predictable hours; local residents want lower traffic and emissions. "
            f"A customer survey reports satisfaction of {rng.randint(63, 91)}%, although only "
            f"{rng.randint(4, 12)}% of customers replied. The managing director believes "
            f"{point} should guide the decision. The finance director instead prioritises "
            "liquidity and warns that benefits which are difficult to measure should not be "
            "ignored or treated as certain."
        )
    if case_revision == BUSINESS_PAPER_THREE_FORECAST:
        return (
            f"Extract {index}. A scenario analysis for {business} gives three possible "
            f"outcomes over the next {time_horizon} years. The central forecast puts sales "
            f"volume in the final year {rng.randint(5, 14)}% above this year's level. The "
            f"downside case puts it {rng.randint(3, 11)}% below that level. Managers expect "
            "that under the upside case, capacity becomes a constraint before the period "
            "ends. Directors are reviewing how long it would take to install new equipment "
            "and the cost of cancelling an order. None of the scenarios includes an "
            "unexpected competitor acquisition or a major supply interruption."
        )
    if case_revision == BUSINESS_PAPER_THREE_RESEARCH:
        point = "the time needed to install new equipment"
    return (
        f"Extract {index}. A scenario analysis for {business} gives three possible outcomes. "
        f"Under the central forecast, sales rise by {rng.randint(5, 14)}%; under the downside "
        f"case, they fall by {rng.randint(3, 11)}%; and under the upside case, capacity becomes "
        f"a constraint within {time_horizon} years. The board is reviewing {point}. Directors "
        "must decide how much weight to give the forecasts, the reversibility of the investment "
        "and the opportunity cost of waiting. None of the scenarios includes an unexpected "
        "competitor acquisition or a major supply interruption, so the estimates should be "
        "used as decision evidence rather than treated as predictions."
    )


def _instructions(paper_id: str, section_id: str) -> str:
    if paper_id == "paper_1" and section_id == "A":
        return AQA_BUSINESS_CHOICE_INSTRUCTION
    if paper_id == "paper_1" and section_id in {"C", "D"}:
        return "Answer one question from this section."
    if paper_id == "paper_1" and section_id == "B":
        return "Answer all questions in this section."
    return "Answer all questions in this section using the case evidence."
