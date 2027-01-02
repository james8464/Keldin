# Build seeded AQA Accounting paper content and its marking guidance.

from __future__ import annotations

import random
import secrets
from decimal import Decimal
from json import dumps

from aqaaccountgen.case_data import (
    AccountingSystemCase,
    CostingCase,
    IncomeStatementCase,
    NonCurrentAssetCase,
    PartnershipCase,
    SalesLedgerCase,
    ShareholderCase,
)
from aqaaccountgen.marking_policy import (
    RETIREMENT_TABLE_KEY,
    RETIREMENT_TABLE_POLICY,
    apply_marking_policy,
    finalise_marking_policy,
)
from aqaaccountgen.numbering import question_number
from aqaaccountgen.selected_response import (
    build_accounting_choice,
    build_accounting_recall_choice,
    build_liquidity_choice,
    build_prime_entry_choice,
)
from aqaaccountgen.syllabus import Syllabus, Topic
from Backend.Core.accounting_levels import accounting_level_policy
from Backend.Core.exam_blueprints import (
    GeneratedOption,
    GeneratedPaper,
    GeneratedQuestion,
    GeneratedSection,
    MarkSchemePoint,
    PaperRule,
    QuestionRule,
    validate_generated_paper,
    validate_rule,
)
from Backend.Core.mark_scheme_enrichment import enrich_paper
from Backend.Core.numeric_integrity import rounded
from Backend.Core.paper_review_contract import PaperFinding
from Backend.Core.shared_source_scope import (
    owns_shared_source,
    uses_shared_option_source,
)
from Backend.Core.subjects.accounting import (
    ACCOUNTING_INSPECTION_TASK,
    ACCOUNTING_SPECIAL_ORDER_CONTEXT,
    ACCOUNTING_STANDARDS_PROMPT,
    ACCOUNTING_TRADE_ENTRY_PROMPT,
    BUDGET_PUBLIC_ASSUMPTIONS,
    accounting_abc_marking,
    accounting_abc_prompt,
    accounting_budget_marking,
    accounting_employee_assessment_prompt,
    accounting_labour_variance_facts,
    accounting_scarce_labour_marking,
    accounting_scarce_labour_prompt,
    invoice_variance_facts,
    management_input_contract,
    mixed_cost_facts,
    mixed_cost_marking,
)
from Backend.Core.subjects.accounting import (
    accounting_budget_prompt as _budget_prompt,
)
from Backend.Core.subjects.accounting_selected_response import (
    accounting_selected_response_contract,
    derive_accounting_choice,
    material_variance_prompt,
    planned_standard_production_cost_prompt,
)

BUSINESSES = [
    "Alder Manufacturing",
    "Bracken Retail",
    "Copper Lane Foods",
    "Dales Engineering",
    "Evergreen Services",
    "Foundry Components",
    "Glenmore Trading",
    "Harbour Textiles",
]

PAPER_TWO_SHAREHOLDER_COMPANIES = (
    "Ashdown Packaging plc",
    "Merefield Equipment plc",
    "Ridgewell Materials plc",
    "Westmere Systems plc",
)

_PAPER_TWO_FACTS = {
    0: "credit_sale",
    1: "capital_employed_return",
    2: "inventory_efficiency",
    6: "blanket_absorption",
    7: "discounted_cash_flows",
    8: "ordinary_share_issuer",
    9: "professional_bias",
}


def _paper_two_recall_task(topic: str, index: int) -> tuple[str, str, str, list[str]]:
    """Keep preview wording and alternatives aligned with the public recall contract."""
    contract = accounting_selected_response_contract(
        "paper_two_recall", {"fact": _PAPER_TWO_FACTS[index]}
    )
    item = derive_accounting_choice(contract)
    if not item.paper_one_prompt:
        raise ValueError("Missing Accounting recall prompt")
    distractors = [text for text in item.classification_choices if text != item.answer]
    return topic, item.paper_one_prompt, item.answer, distractors


# Each task carries its own topic so changing a component bank cannot leave a
# separate topic list pointing at an unrelated question.
MCQ_TASKS = {
    "paper_1": [
        (
            "accounting-3",
            "Which book of prime entry records credit purchases of inventory?",
            "Purchases journal",
            ["Sales journal", "Cash book", "General journal"],
        ),
        (
            "accounting-8",
            "Which formula calculates gross profit margin?",
            "Gross profit ÷ revenue × 100",
            [
                "Profit for the year ÷ capital × 100",
                "Current assets ÷ current liabilities",
                "Revenue ÷ gross profit × 100",
            ],
        ),
        (
            "accounting-5",
            "Which concept records income when it is earned?",
            "Accruals",
            ["Prudence", "Materiality", "Business entity"],
        ),
        (
            "accounting-8",
            "Which ratio measures short-term liquidity?",
            "Current ratio",
            ["Gearing", "Return on capital employed", "Asset turnover"],
        ),
        (
            "accounting-8",
            "Which source of finance normally increases gearing?",
            "A long-term loan",
            ["A rights issue", "Retained earnings", "Ordinary share capital"],
        ),
        (
            "accounting-6",
            "Where is carriage inwards normally included?",
            "Cost of sales",
            ["Finance costs", "Distribution costs", "Other income"],
        ),
        (
            "accounting-6",
            "Which item is a current asset?",
            "Trade receivables",
            ["Share capital", "Bank loan repayable in ten years", "Trade payables"],
        ),
        (
            "accounting-3",
            "What is the double entry for a credit sale?",
            "Debit receivables, credit sales",
            [
                "Debit sales, credit receivables",
                "Debit bank, credit sales",
                "Debit purchases, credit payables",
            ],
        ),
        (
            "accounting-16",
            "A company issues ordinary shares above their nominal value. Where is the excess recorded?",
            "Share premium account",
            [
                "Revenue account",
                "Revaluation reserve",
                "Ordinary share capital account",
            ],
        ),
        (
            "accounting-18",
            "Which principle requires professional honesty?",
            "Integrity",
            ["Consistency", "Realisation", "Duality"],
        ),
    ],
    "paper_2": [
        (
            "accounting-3",
            "What is the double entry for a credit sale?",
            "Debit receivables, credit sales",
            [
                "Debit sales, credit receivables",
                "Debit bank, credit sales",
                "Debit purchases, credit payables",
            ],
        ),
        _paper_two_recall_task("accounting-8", 1),
        _paper_two_recall_task("accounting-8", 2),
        (
            "accounting-9",
            "Which transaction reduces the closing balance in a cash budget when paid?",
            "Purchase of machinery",
            [
                "Depreciation charge",
                "Credit sale not yet collected",
                "Increase in an inventory valuation",
            ],
        ),
        (
            "accounting-10",
            "Which formula calculates contribution per unit?",
            "Selling price per unit minus variable cost per unit",
            [
                "Selling price per unit minus fixed cost per unit",
                "Revenue minus total fixed costs",
                "Profit divided by units sold",
            ],
        ),
        (
            "accounting-11",
            "A business buys a positive quantity of material below the standard price. What is the material price variance?",
            "Favourable",
            ["Adverse", "Zero", "Not measurable without the selling price"],
        ),
        (
            "accounting-12",
            "Which description identifies a blanket production overhead absorption rate?",
            "A single rate used for all production cost centres",
            [
                "A separate rate for each production cost centre",
                "A separate rate for each support activity",
                "A fixed overhead charge for every product line regardless of activity",
            ],
        ),
        (
            "accounting-13",
            "Which method discounts future cash flows?",
            "Net present value",
            ["Payback", "Contribution per unit", "Inventory turnover"],
        ),
        (
            "accounting-2",
            "Which form of business can issue ordinary shares?",
            "Limited company",
            [
                "Sole trader",
                "Unincorporated partnership",
                "An individual trading under a business name",
            ],
        ),
        _paper_two_recall_task("accounting-18", 9),
    ],
}

CALCULATION_TASKS = {
    "statement_extract": "Prepare the requested extract from the statement of financial position",
    "ledger_calculation": "Calculate the closing balance on the relevant ledger account",
    "company_statement": "Prepare the required section of the limited-company financial statements",
    "partnership_1": "Calculate the partners' residual profit shares",
    "partnership_2": "Prepare the partners' current accounts",
    "contribution": "Calculate contribution and profit",
    "budget": "Calculate the budgeted profit and closing cash position",
    "variance_1": "Calculate the direct-material price variance",
    "variance_2": "Calculate the direct-labour and overhead variances",
    "costing_1": "Calculate the overhead cost per unit using activity-based costing",
    "costing_3": "Calculate the contribution per unit of limiting factor",
}

DECISIONS = [
    "accept a long-term supply contract",
    "invest in automated production equipment",
    "replace absorption costing with activity-based costing",
    "raise finance through a new loan",
    "change its credit-control policy",
    "launch a product with uncertain forecast demand",
]


# Format whole-pound values in the style used by AQA accounting papers.
def _gbp(value: int) -> str:

    sign = "−" if value < 0 else ""
    return f"{sign}£{abs(value):,}"


def _variance_direction(value: int) -> str:
    if value == 0:
        return "nil"
    return "favourable" if value > 0 else "adverse"


def _gbp_decimal(value: Decimal) -> str:
    displayed = rounded(value, 2)
    sign = "−" if displayed < 0 else ""
    return f"{sign}£{abs(displayed):,.2f}"


RULE_TOPIC_IDS = {
    ("paper_1", "explain_trade"): "accounting-3",
    ("paper_1", "statement_extract"): "accounting-6",
    ("paper_1", "ledger_calculation"): "accounting-4",
    ("paper_1", "accounting_concept"): "accounting-3",
    ("paper_1", "company_statement"): "accounting-7",
    ("paper_1", "company_adjustment"): "accounting-17",
    ("paper_1", "partnership_1"): "accounting-15",
    ("paper_1", "partnership_2"): "accounting-15",
    ("paper_1", "partnership_3"): "accounting-15",
    ("paper_1", "decision_1"): "accounting-1",
    ("paper_1", "decision_2"): "accounting-17",
    ("paper_2", "frc"): "accounting-1",
    ("paper_2", "contribution"): "accounting-10",
    ("paper_2", "limitation"): "accounting-10",
    ("paper_2", "budget"): "accounting-9",
    ("paper_2", "variance_1"): "accounting-11",
    ("paper_2", "variance_2"): "accounting-11",
    ("paper_2", "variance_3"): "accounting-11",
    ("paper_2", "variance_4"): "accounting-11",
    ("paper_2", "costing_1"): "accounting-12",
    ("paper_2", "costing_2"): "accounting-12",
    ("paper_2", "costing_3"): "accounting-10",
    ("paper_2", "costing_4"): "accounting-12",
    ("paper_2", "decision_1"): "accounting-1",
    ("paper_2", "decision_2"): "accounting-17",
}


def build_paper(
    rule: PaperRule,
    syllabus: Syllabus,
    seed: int | None = None,
    *,
    live_choice_credit: bool = False,
) -> GeneratedPaper:
    validate_rule(rule, syllabus.topic_ids)
    run_seed = seed if seed is not None else secrets.randbits(64)
    rng = random.Random(run_seed)
    choice_positions = (
        _paper_two_answer_positions(run_seed)
        if rule.id == "paper_2" and live_choice_credit
        else ()
    )
    topics = [topic for topic in syllabus.topics if topic.id in rule.allowed_topic_ids]
    topics_by_id = {topic.id: topic for topic in topics}
    rng.shuffle(topics)
    sections: list[GeneratedSection] = []
    for section_rule in rule.sections:
        business = rng.choice(BUSINESSES)
        case_id = rng.randint(1000, 9999)
        values = _values(rng)
        questions: list[GeneratedQuestion] = []
        for index, question_rule in enumerate(section_rule.questions):
            if question_rule.kind == "multiple_choice":
                topic_id: str | None = MCQ_TASKS[rule.id][index][0]
            else:
                topic_id = RULE_TOPIC_IDS.get((rule.id, question_rule.id))
            if topic_id is None or topic_id not in topics_by_id:
                raise ValueError(
                    f"task {question_rule.id} requires unavailable topic {topic_id}"
                )
            topic = topics_by_id[topic_id]
            number = _number(rule.id, section_rule.id, index)
            if question_rule.kind == "multiple_choice":
                question = _mcq(
                    rule.id,
                    question_rule,
                    number,
                    index,
                    topic,
                    rng,
                    seed=run_seed,
                    live_choice_credit=live_choice_credit,
                )
                if choice_positions:
                    _place_answer(question, choice_positions[index])
            else:
                question = _written(
                    rule.id,
                    question_rule,
                    number,
                    topic,
                    business,
                    case_id,
                    values,
                    rng,
                    prior_questions=questions,
                    live_choice_credit=live_choice_credit,
                )
            question.assessment_objectives = dict(question_rule.assessment_objectives)
            if question.kind != "multiple_choice":
                question = apply_marking_policy(question)
            references = {
                "company_adjustment": ("company_statement",),
                "partnership_3": ("partnership_1", "partnership_2"),
                "costing_4": ("costing_1",),
            }.get(question.rule_id, ())
            if references:
                question.authoring_context["referenced_question_data"] = {
                    prior.rule_id: {
                        key: value
                        for key, value in prior.authoring_context.items()
                        if key
                        in {
                            "source_data",
                            "adjustment_source_data",
                            "adjustment_policy",
                        }
                    }
                    for prior in questions
                    if prior.rule_id in references
                }
            if len(question.assessment_objectives) > 1:
                question.scheme_mode = "levels"
                question.authoring_context["level_policy_id"] = accounting_level_policy(
                    question.marks
                ).id
                if question.marks == 6:
                    question.mark_scheme.append(
                        "Levels-based marking: assess application and developed reasoning together; "
                        "require a judgement only where the command asks for one."
                    )
            questions.append(question)
        # Preserve seeded draws while publishing only the single printed extract.
        planning_extracts = [
            _extract(section_rule.id, business, case_id, rng, 1),
            _extract(section_rule.id, business, case_id, rng, 2),
        ]
        option = GeneratedOption(
            id=f"{section_rule.id}1",
            title=business,
            stimulus=(
                planning_extracts[:1]
                if rule.id == "paper_2" and section_rule.id in {"A", "B"}
                else []
            ),
            chart_title=f"Five-year accounting index for {business}",
            chart_labels=["2021", "2022", "2023", "2024", "2025"],
            chart_values=values,
            questions=questions,
        )
        if rule.id == "paper_2" and section_rule.id in {"A", "B"}:
            # Only the first section extract is printed. Keep planning draws and
            # chart values for seeded arithmetic, not as candidate evidence.
            public_option = option.model_dump(mode="json")
            for question in questions:
                public_question = question.model_dump(mode="json")
                if not owns_shared_source(
                    public_question
                ) and uses_shared_option_source(public_question, public_option):
                    question.authoring_context["candidate_source"] = {
                        "source_type": "accounting_printed_section_extract_v1",
                        "business": business,
                        "printed_extract": planning_extracts[0],
                    }
        sections.append(
            GeneratedSection(
                id=section_rule.id,
                answer_options=section_rule.answer_options,
                candidate_marks=section_rule.candidate_marks,
                title=section_rule.title,
                instructions="Answer all questions in this section.",
                options=[option],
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
    paper = enrich_paper(paper, syllabus.topics, subject="accounting")
    for section in paper.sections:
        for question in section.options[0].questions:
            finalised = finalise_marking_policy(question)
            question.structured_mark_scheme = finalised.structured_mark_scheme
            if question.scheme_mode == "levels" and not question.authoring_context.get(
                "accounting_marking_policy"
            ):
                question.structured_mark_scheme = _level_credit(question)
    validate_generated_paper(paper, rule, syllabus.topic_ids)
    if paper.paper_id == "paper_2":
        from aqaaccountgen.scheme_policy import POLICY_KEY
        from Backend.Core.accounting_scheme_content import (
            ACCOUNTING_PAPER_TWO_SCHEME_PAGINATION,
        )

        for section in paper.sections:
            for question in section.options[0].questions:
                question.authoring_context[POLICY_KEY] = (
                    ACCOUNTING_PAPER_TWO_SCHEME_PAGINATION
                )
    return paper


# Best-fit AO budgets are not marks awarded repeatedly to indicative examples.
def _level_credit(question: GeneratedQuestion) -> list[MarkSchemePoint]:
    return [
        *[
            MarkSchemePoint(
                text=f"{ao} allocation within the best-fit levels grid; apply the item-specific indicative content.",
                marks=marks,
                credit_type="level",
                assessment_objective=ao,
            )
            for ao, marks in question.assessment_objectives.items()
        ],
        *[
            MarkSchemePoint(
                text=text,
                marks=0,
                credit_type="level"
                if text.lower().startswith("level ")
                else "guidance",
            )
            for text in question.mark_scheme
        ],
    ]


def _number(paper_id: str, section_id: str, index: int) -> str:
    return question_number(paper_id, section_id, index)


def _values(rng: random.Random) -> list[float]:
    values = [float(rng.randint(70, 120))]
    for _ in range(4):
        values.append(round(values[-1] * (1 + rng.randint(-10, 15) / 100), 1))
    return values


def _paper_two_answer_positions(seed: int) -> tuple[int, ...]:
    # Keep the choice-position stream separate from all case/scenario draws.
    rng = random.Random(f"aqa-7127-paper-2-answer-positions-v1:{seed}")
    positions = [0, 1, 2, 3] * 2 + rng.sample(range(4), 2)
    rng.shuffle(positions)
    return tuple(positions)


def _place_answer(question: GeneratedQuestion, position: int) -> None:
    key = question.correct_choice
    if type(key) is not int or len(question.choices) != 4 or key not in range(4):
        raise ValueError(f"Question {question.number} has no valid answer to place")
    if type(position) is not int or position not in range(4):
        raise ValueError("The answer position must identify one of the four options")
    answer = question.choices.pop(key)
    question.choices.insert(position, answer)
    question.correct_choice = position
    question.mark_scheme = [f"Option {'ABCD'[position]}: {answer}."]


def _recall_contract(
    paper_one: bool, index: int
) -> tuple[str, dict[str, str], str] | None:
    if not paper_one:
        fact = _PAPER_TWO_FACTS.get(index)
        if fact is None:
            return None
        return "paper_two_recall", {"fact": fact}, f"accounting-paper-two-{fact}-v1"
    if index == 9:
        return (
            "professional_integrity",
            {"ethical_requirement": "professional_honesty"},
            "accounting-integrity-v1",
        )
    return {
        1: (
            "gross_profit_margin_formula",
            {"measure": "gross_profit_margin"},
            "accounting-gross-margin-v1",
        ),
        2: (
            "accruals_concept",
            {"recognition_basis": "income_earned"},
            "accounting-accruals-v1",
        ),
        4: ("gearing_finance", {"measure": "gearing"}, "accounting-gearing-v1"),
    }.get(index)


def _mcq(
    paper_id: str,
    rule: QuestionRule,
    number: str,
    index: int,
    topic: Topic,
    rng: random.Random,
    *,
    seed: int,
    live_choice_credit: bool,
) -> GeneratedQuestion:
    paper_one = paper_id == "paper_1"
    prime_entry = paper_one and live_choice_credit and index == 0
    liquidity = paper_one and live_choice_credit and index == 3
    recall = _recall_contract(paper_one, index) if live_choice_credit else None
    if (
        recall is not None
        or prime_entry
        or liquidity
        or (paper_one and index in {5, 6, 7, 8})
    ):
        _consume_previous_choice_draws(index if paper_one else -1, rng)
        if recall is not None:
            operation, inputs, seed_namespace = recall
            scenario = build_accounting_recall_choice(
                random.Random(f"{seed_namespace}:{seed}"),
                operation,
                inputs,
            )
        elif prime_entry:
            scenario = build_prime_entry_choice(
                random.Random(f"accounting-prime-entry-v1:{seed}")
            )
        elif liquidity:
            scenario = build_liquidity_choice(
                random.Random(f"accounting-liquidity-v1:{seed}")
            )
        else:
            scenario = build_accounting_choice(
                index, random.Random(f"accounting-selected-response-v1:{seed}:{index}")
            )
        return GeneratedQuestion(
            rule_id=rule.id,
            number=number,
            marks=rule.marks,
            kind=rule.kind,
            command_word=rule.command_word,
            topic_id=topic.id,
            task_operation=rule.task_operation,
            source_dependency=rule.source_dependency,
            prompt=scenario.prompt,
            choices=scenario.choices,
            correct_choice=scenario.correct_choice,
            mark_scheme=[scenario.choices[scenario.correct_choice]],
            authoring_context={
                "preserve_prompt": True,
                "preserve_mark_scheme": True,
                "selected_response_contract": scenario.public_contract,
                "source_data": scenario.public_contract["inputs"],
            },
        )
    _, stem, correct, distractors = MCQ_TASKS[paper_id][index]
    public_contract = None
    if (paper_id, index) == ("paper_2", 3):
        opening = rng.randrange(10, 30, 5) * 1_000
        receipts = rng.randrange(40, 80, 5) * 1_000
        payments = rng.randrange(30, 40, 5) * 1_000
        stem = (
            f"A cash budget has an opening balance of {_gbp(opening)}, "
            f"receipts of {_gbp(receipts)} and payments of {_gbp(payments)}. "
            "What is the closing cash balance?"
        )
        correct = _gbp(opening + receipts - payments)
        distractors = [
            _gbp(receipts - payments),
            _gbp(opening + receipts),
            _gbp(opening + receipts + payments),
        ]
        public_contract = accounting_selected_response_contract(
            "cash_budget_balance",
            {
                "opening_balance": str(opening),
                "receipts": str(receipts),
                "payments": str(payments),
            },
        )
    elif (paper_id, index) == ("paper_2", 4):
        price = rng.randrange(30, 50, 5)
        variable = rng.randrange(10, 20, 5)
        fixed = 5
        stem = (
            f"Selling price is £{price} per unit, variable cost is £{variable} "
            f"per unit and allocated fixed cost is £{fixed} per unit. "
            "What is contribution per unit?"
        )
        correct = _gbp(price - variable)
        distractors = [
            _gbp(price - variable - fixed),
            _gbp(price + variable),
            _gbp(price),
        ]
        public_contract = accounting_selected_response_contract(
            "contribution_per_unit",
            {
                "selling_price": str(price),
                "variable_cost": str(variable),
                "allocated_fixed_cost": str(fixed),
            },
        )
    if (paper_id, index) == ("paper_2", 5):
        if live_choice_credit:
            # The later case already assesses the direction of variances.
            public_contract = accounting_selected_response_contract(
                "planned_standard_production_cost",
                {
                    "previous_unit_cost": "18",
                    "planned_quantity": "100",
                    "planned_total_cost": "2100",
                    "unit_price": "34",
                },
            )
            stem = planned_standard_production_cost_prompt(public_contract)
            working = derive_accounting_choice(public_contract)
            correct = working.answer
            distractors = [
                item for item in working.classification_choices if item != correct
            ]
        else:
            public_contract = accounting_selected_response_contract(
                "material_variance_classification",
                {
                    "variance": "price",
                    "quantity_basis": "purchased",
                    "quantity": "positive",
                    "comparison": "below",
                },
            )
            stem = material_variance_prompt(public_contract)
            correct = derive_accounting_choice(public_contract).answer
    if live_choice_credit and public_contract is None:
        raise ValueError(f"Accounting question {number} lacks a public choice contract")
    choices = [correct, *distractors]
    rng.shuffle(choices)
    answer = choices.index(correct)
    return GeneratedQuestion(
        rule_id=rule.id,
        number=number,
        marks=rule.marks,
        kind=rule.kind,
        command_word=rule.command_word,
        topic_id=topic.id,
        task_operation=rule.task_operation,
        source_dependency=rule.source_dependency,
        prompt=stem,
        choices=choices,
        correct_choice=answer,
        mark_scheme=[f"Option {'ABCD'[answer]}: {correct}."],
        authoring_context={
            "preserve_prompt": True,
            "preserve_mark_scheme": True,
            "selected_response_contract": public_contract,
            "source_data": public_contract["inputs"],
        }
        if public_contract is not None
        else {},
    )


def _consume_previous_choice_draws(index: int, rng: random.Random) -> None:
    # Keep the already-reviewed non-MCQ case values attached to their seeds.
    # New choice scenarios use their own RNG; this compatibility shim consumes
    # only the former amount and option-order draws, not an old question bank.
    if index == 6:
        rng.randrange(120, 220, 5)
        rng.randrange(35, 55, 5)
    elif index == 8:
        rng.randrange(10, 50, 5)
    order = list(range(4))
    rng.shuffle(order)


_WrittenContent = tuple[str, list[str], dict[str, object]]


def _financial_accounting_content(
    paper_id: str,
    rule: QuestionRule,
    business: str,
    case_id: int,
    values: list[float],
    *,
    live_choice_credit: bool,
) -> _WrittenContent | None:
    authoring_context: dict[str, object]
    if rule.id == "explain_trade" and live_choice_credit:
        prompt = ACCOUNTING_TRADE_ENTRY_PROMPT
        scheme = [
            "Receivables: A trade discount reduces the invoiced amount before the credit sale is recorded;",
            "Debit the customer's account with the net amount owed;",
            "Charging the list price would overstate the receivable and could lead to collecting too much;",
            "Revenue: The seller earns only the agreed net selling price;",
            "Credit sales with the net amount, without a separate discount allowed entry;",
            "Recording list price as revenue would overstate sales and distort the reported gross profit;",
        ]
        authoring_context = {"preserve_prompt": True, "preserve_mark_scheme": True}
    elif rule.id == "explain_trade":
        prompt = (
            f"Explain two reasons why {business} might offer this customer a trade "
            "discount only on orders of at least 100 cases. The customer usually "
            "orders 80 cases at a time. The same van and driver can deliver up "
            "to 120 cases in one trip at the same delivery cost. Use these facts "
            "in your answer."
        )
        scheme = [
            "Sales volume: The usual 80-case order does not qualify;",
            "The lower price per case can encourage the customer to order at least 100 cases;",
            f"If the customer qualifies, the order contains at least 20 more cases than usual, therefore {business} could increase sales volume;",
            "Delivery efficiency: The van can carry up to 120 cases without another trip;",
            "An order of 100 cases can use the same trip as an 80-case order at the same delivery cost;",
            f"The same delivery cost is spread over more cases, therefore {business} pays less per case delivered;",
        ]
        authoring_context = {"preserve_prompt": True}
    elif rule.id == "statement_extract":
        case = NonCurrentAssetCase.from_chart_values(business, values)
        prompt = (
            f"Prepare an extract from the statement of financial position for {business}, "
            "showing the non-current assets section. Show all workings."
        )
        scheme = case.mark_scheme_points()
        authoring_context = case.authoring_context()
    elif rule.id == "ledger_calculation":
        case = SalesLedgerCase.from_chart_values(business, values)
        prompt = (
            f"Prepare the sales ledger control account for {business}. Balance the "
            "account and bring the balance down at the start of the next period."
        )
        scheme = case.ledger_mark_scheme_points()
        authoring_context = case.ledger_authoring_context()
    elif rule.id == "accounting_concept":
        case = SalesLedgerCase.from_chart_values(business, values)
        prompt = (
            f"Prepare the sales account for {business}. Show clearly the amount "
            "transferred to the income statement."
        )
        scheme = case.sales_account_mark_scheme_points()
        authoring_context = case.sales_account_authoring_context()
    elif rule.id == "company_statement":
        case = IncomeStatementCase.from_chart_values(business, values)
        prompt = (
            f"Prepare the income statement for {business} for the year ended {case.YEAR_END}. "
            "Show all workings."
        )
        scheme = case.mark_scheme_points()
        authoring_context = case.authoring_context()
    elif rule.id == "company_adjustment":
        case = IncomeStatementCase.from_chart_values(business, values)
        prompt = f"Assess the usefulness of the income statement to the employees of {business}."
        authoring_context = {
            "independent_solver_instructions": [
                "Use the independently derived profit for the year, recomputed from every "
                "referenced company-statement source amount and adjustment, when assessing "
                "usefulness.",
                "Use the supplier invoice and irrecoverable debt figures when assessing "
                "whether the reported result is reliable.",
                "Relate the recomputed profit and adjustment uncertainty to employee pay, "
                "job security, cash availability and a supported overall judgement.",
            ]
        }
        if live_choice_credit:
            prompt = accounting_employee_assessment_prompt(business)
            authoring_context.update(preserve_prompt=True, preserve_mark_scheme=True)
        scheme = [
            f"AO2: Use the calculated profit for the year of {_gbp(case.profit_for_year)} when considering the employer's capacity to sustain jobs and pay;",
            "AO2: Apply the unrecorded supplier invoice and irrecoverable debt adjustments to the reliability of the reported result;",
            "AO3: Explain why positive profit may support pay negotiations but does not show whether cash is available when wages fall due;",
            "AO3: Develop how estimates and one-off income could make current profit a poor guide to continuing job security;",
            "AO3: Reach a supported judgement on usefulness, weighing the corrected profit against missing cash forecasts and employment plans.",
        ]
    elif rule.id == "partnership_1":
        case = PartnershipCase.from_chart_values(values)
        prompt = (
            "Using the information provided, prepare Alex and Morgan's capital accounts "
            "following Riley's retirement. Balance the accounts and bring down the "
            "remaining balances."
        )
        scheme = case.retirement_mark_scheme_points()
        authoring_context = case.retirement_authoring_context()
        authoring_context[RETIREMENT_TABLE_KEY] = RETIREMENT_TABLE_POLICY
    elif rule.id == "partnership_2":
        case = PartnershipCase.from_chart_values(values)
        prompt = (
            "Using the information provided, prepare the partnership profit and loss "
            "appropriation account for both periods of the year."
        )
        scheme = case.appropriation_mark_scheme_points()
        authoring_context = case.appropriation_authoring_context()
    elif rule.id == "partnership_3":
        case = PartnershipCase.from_chart_values(values)
        prompt = (
            "Assess the importance of a formal partnership agreement for Alex, "
            "Morgan and Riley, using the retirement and profit-sharing information."
        )
        authoring_context = {
            "preserve_prompt": True,
            "preserve_mark_scheme": True,
            "candidate_source": case.agreement_candidate_source(),
            "task_scope": (
                "Assess the formal agreement using only the named partners' "
                "retirement, capital and two-period profit-sharing arrangements."
            ),
            "required_prompt_terms": [
                "Alex",
                "Morgan",
                "Riley",
                "partnership agreement",
            ],
        }
        scheme = [
            "AO2: Apply the agreement to Riley's retirement and the reallocation of capital between Alex and Morgan;",
            "AO2: Show how omitting the salary or interest terms would change Morgan's entitlement before residual profits are shared;",
            "AO3: Explain how agreed retirement and remuneration terms reduce disputes about entitlement and protect the continuing partners' liquidity;",
            "AO3: Weigh this certainty against professional costs and the inability to anticipate every future change;",
            "AO3: Reach a supported conclusion on whether relying on default arrangements would meet these partners' particular needs.",
        ]
    elif rule.id == "decision_1":
        return _records_decision(
            paper_id, AccountingSystemCase.from_chart_values(business, values)
        )
    elif rule.id == "decision_2":
        # Use the existing case ID so naming does not change any seeded draws.
        company = (
            f"{business} plc"
            if paper_id == "paper_1"
            else PAPER_TWO_SHAREHOLDER_COMPANIES[
                case_id % len(PAPER_TWO_SHAREHOLDER_COMPANIES)
            ]
        )
        return _investment_decision(
            paper_id,
            ShareholderCase.from_chart_values(company, values),
            live_choice_credit=live_choice_credit,
        )
    else:
        return None
    return prompt, scheme, authoring_context


def _records_decision(paper_id: str, case: AccountingSystemCase) -> _WrittenContent:
    points = case.mark_scheme_points()
    if paper_id == "paper_2":
        prompt = (
            f"Advise the owner of {case.business} how to improve the accounting records. "
            "The bank now requires monthly management accounts. "
            "Use the case evidence to justify your recommendation."
        )
        points.append(
            "AO3: Weigh the bookkeeper's expected monthly reports against the bank's deadline. "
            "The accountant's quarterly reports alone would not suffice. Consider whether "
            "trained staff could produce reliable monthly accounts using the software."
        )
    else:
        prompt = (
            f"Advise the owner of {case.business} which approach should be used to improve "
            "the accounting records. Use the information in the case and reach a "
            "justified conclusion."
        )
    return prompt, [*points, *_decision_levels()], case.authoring_context()


def _investment_decision(
    paper_id: str, case: ShareholderCase, *, live_choice_credit: bool
) -> _WrittenContent:
    prompt = f"Advise the investor whether the shares in {case.business} should be retained or sold. "
    points = case.mark_scheme_points()
    if paper_id == "paper_2":
        prompt += "The investor depends on regular dividend income. "
        points.append(
            "AO3: Assess whether the proposed retention of profits threatens reliable income. "
            "Compare yields, recognising that past payments do not guarantee future dividends "
            "and that selling would require another source of income."
        )
    prompt += (
        "Use the financial and non-financial evidence and reach a justified conclusion."
    )
    context = case.authoring_context()
    if live_choice_credit:
        context["preserve_prompt"] = True
    return prompt, [*points, *_decision_levels()], context


def _management_content(
    rule: QuestionRule, business: str, values: list[float], *, live_choice_credit: bool
) -> _WrittenContent | None:
    authoring_context: dict[str, object]
    if rule.id == "frc":
        prompt = ACCOUNTING_STANDARDS_PROMPT
        scheme = [
            "Accounting standards require consistent recognition, measurement and presentation of transactions;",
            "This makes financial statements more reliable and easier to compare between companies;",
            "Investors can therefore assess performance and risk more confidently before deciding whether to invest.",
        ]
        authoring_context = {
            "preserve_prompt": True,
            "preserve_mark_scheme": True,
        }
    elif rule.id == "contribution" and live_choice_credit:
        case = CostingCase.from_chart_values(values)
        low = case.units_sold - 2000
        high = case.units_sold + 3000
        production_rate = case.variable_cost_per_unit - 1
        observations = {
            "low_units": low,
            "low_cost": case.fixed_cost + low * production_rate,
            "high_units": high,
            "high_cost": case.fixed_cost + high * production_rate,
            "units_sold": case.units_sold,
            "selling_price_per_unit": case.selling_price_per_unit,
            "commission_per_unit": 1,
        }
        prompt = f"{business} {mixed_cost_facts(observations)}"
        scheme = mixed_cost_marking(observations)
        authoring_context = case.authoring_context()
        authoring_context["source_data"] = observations
        authoring_context["numeric_input_contract"] = management_input_contract(
            "contribution", observations
        )
    elif rule.id == "contribution":
        case = CostingCase.from_chart_values(values)
        prompt = (
            f"{business} expects to sell {case.units_sold:,} units at "
            f"£{case.selling_price_per_unit} each. Variable cost is "
            f"£{case.variable_cost_per_unit} per unit and fixed cost is "
            f"£{case.fixed_cost:,}. Calculate total contribution and profit. "
            "Show all workings."
        )
        scheme = [
            (
                "Method: contribution per unit = selling price per unit − "
                "variable cost per unit."
            ),
            (
                f"Contribution per unit: £{case.selling_price_per_unit} − "
                f"£{case.variable_cost_per_unit} = "
                f"£{case.contribution_per_unit}."
            ),
            "Method: total contribution = contribution per unit × units sold.",
            (
                f"Total contribution: £{case.contribution_per_unit} × "
                f"{case.units_sold:,} = £{case.contribution:,}."
            ),
            "Method: profit = total contribution − fixed cost.",
            (
                f"Profit: £{case.contribution:,} − £{case.fixed_cost:,} "
                f"= £{case.profit:,}."
            ),
        ]
        authoring_context = case.authoring_context()
        source_data = authoring_context["source_data"]
        if not isinstance(source_data, dict):
            raise ValueError("Missing contribution inputs")
        authoring_context["numeric_input_contract"] = management_input_contract(
            "contribution", source_data
        )
    elif rule.id == "limitation":
        prompt = (
            f"Explain one limitation of using contribution alone when deciding whether "
            f"{business} should accept a special order. {ACCOUNTING_SPECIAL_ORDER_CONTEXT}"
        )
        scheme = [
            "Contribution is sales revenue less variable costs. It excludes contribution "
            "forgone from regular sales and any additional fixed cost of taking the order.",
            "The order could displace more profitable regular sales. Alternatively, taking it "
            "could incur a fixed cost that the business would avoid by rejecting it.",
            "If the lost contribution or additional fixed cost exceeds the special order's "
            "contribution, accepting the order would reduce total profit despite its positive contribution.",
        ]
        authoring_context = {
            "preserve_prompt": True,
            "preserve_mark_scheme": True,
        }
    elif rule.id == "variance_3":
        prompt = (
            f"State two possible purchasing decisions that could explain {business}'s "
            "direct-material price variance calculated above. Link each to the "
            "difference between its standard and actual price."
        )
        scheme = [
            "A larger order may have secured a bulk discount, reducing the actual price below the standard price;",
            "Switching to a lower-priced supplier may have reduced the actual price below standard, producing the favourable variance.",
        ]
        authoring_context = {
            "preserve_prompt": True,
            "preserve_mark_scheme": True,
        }
    elif rule.id == "variance_4":
        prompt = (
            f"Explain two reasons why {business} should investigate the direct-material "
            "price variance calculated above before changing its purchasing policy."
        )
        scheme = [
            "AO2: The actual material price is below the standard price, producing the calculated favourable price variance;",
            "AO2: Apply the saving to a possible change of supplier or order size, rather than assuming the budgeted material standard was maintained;",
            "AO3: Cheaper material could be lower quality, increasing waste or production time and offsetting the price saving;",
            "AO3: Investigating quality and usage therefore establishes whether the apparent saving improves overall profit;",
            "AO3: A bulk discount could require larger orders, tying up cash in inventory and increasing storage costs;",
            "AO3: Investigating order size and stock costs therefore distinguishes a repeatable net saving from a price saving accompanied by extra costs.",
        ]
        authoring_context = {
            "preserve_prompt": True,
            "preserve_mark_scheme": True,
        }
    elif rule.id == "costing_2":
        if live_choice_credit:
            prompt = f"At {business}, {ACCOUNTING_INSPECTION_TASK}"
            scheme = [
                "Total inspection time for each product line. Accept hours or minutes spent inspecting each line."
            ]
        else:
            prompt = (
                f"{business} inspects finished goods one batch at a time before dispatch. "
                "State one suitable cost driver for the inspection cost pool."
            )
            scheme = [
                "Number of batches inspected. Accept number of batch inspections."
            ]
        authoring_context = {
            "preserve_prompt": True,
            "preserve_mark_scheme": True,
        }
    else:
        return None
    return prompt, scheme, authoring_context


def _costing_comparison(
    business: str, prior_questions: list[GeneratedQuestion]
) -> _WrittenContent:
    abc_task = next(
        (question for question in prior_questions if question.rule_id == "costing_1"),
        None,
    )
    if abc_task is None:
        raise ValueError("The costing comparison needs the preceding ABC case")
    data = abc_task.authoring_context["source_data"]
    planned_total_units = data["product_units"] * 40
    absorption = rounded(
        Decimal(data["setup_cost_pool"] + data["purchase_order_cost_pool"])
        / planned_total_units,
        2,
    )
    abc = rounded(
        (
            Decimal(data["setup_cost_pool"])
            / data["total_setups"]
            * data["product_setups"]
            + Decimal(data["purchase_order_cost_pool"])
            / data["total_purchase_orders"]
            * data["product_purchase_orders"]
        )
        / data["product_units"],
        2,
    )
    if abc == absorption:
        difference = "equal to the current charge"
        price_effect = "stay the same"
    elif abc > absorption:
        difference = "higher than the current charge"
        price_effect = "rise"
    else:
        difference = "lower than the current charge"
        price_effect = "fall"
    prompt = (
        f"Assess whether {business} should replace traditional absorption costing "
        "with activity-based costing when setting this product's price. Under the "
        "current method the same two overhead pools are spread over a budgeted "
        f"{planned_total_units:,} units, giving a charge of {_gbp_decimal(absorption)} "
        f"per unit. Use your result from question {abc_task.number} and the activity "
        "data in your assessment. Do not repeat the calculation."
    )
    scheme = [
        f"AO2: The ABC overhead charge of {_gbp_decimal(abc)} per unit is {difference} "
        f"of {_gbp_decimal(absorption)} per unit. Follow through a consistent "
        f"comparison using the candidate's result from {abc_task.number};",
        f"AO2: Link the ABC charge to this product's {data['product_setups']:,} set-ups "
        f"and {data['product_purchase_orders']:,} orders across {data['product_units']:,} units;",
        "AO3: With the same markup and no change to other costs, the indicated price "
        f"would therefore {price_effect}. The comparison cannot establish how other "
        "products consume overheads or how buyers would respond to a price change;",
        "AO3: Maintaining activity records has a cost and the allocation still depends on choosing appropriate drivers;",
        "AO3: Where products consume support activities similarly, greater detail may change costs very little and therefore fail to improve pricing decisions;",
        "AO3: Reach a conditional judgement based on whether better pricing decisions justify implementation and measurement costs.",
    ]
    authoring_context: dict[str, object] = {
        "preserve_prompt": True,
        "preserve_mark_scheme": True,
        "candidate_source": {
            "source_type": "accounting_absorption_comparison_v1",
            "business": business,
            "planned_total_units": planned_total_units,
            "absorption_overhead_per_unit": f"{absorption:.2f}",
        },
    }
    return prompt, scheme, authoring_context


def _written(
    paper_id: str,
    rule: QuestionRule,
    number: str,
    topic: Topic,
    business: str,
    case_id: int,
    values: list[float],
    rng: random.Random,
    *,
    prior_questions: list[GeneratedQuestion],
    live_choice_credit: bool = False,
) -> GeneratedQuestion:
    point = rng.choice(topic.points)
    authoring_context: dict[str, object] = {}
    content = _financial_accounting_content(
        paper_id, rule, business, case_id, values, live_choice_credit=live_choice_credit
    )
    if content is None:
        content = _management_content(
            rule, business, values, live_choice_credit=live_choice_credit
        )
    if content is not None:
        prompt, scheme, authoring_context = content
    elif rule.id == "costing_4":
        prompt, scheme, authoring_context = _costing_comparison(
            business, prior_questions
        )
    elif rule.kind == "calculation":
        prompt, scheme, authoring_context = _management_calculation(
            rule.id,
            business,
            values,
            contextual_variance=live_choice_credit,
        )
    elif rule.kind == "analysis":
        prompt = (
            f"{rule.command_word} how {point} should be treated or interpreted by "
            f"{business}. Use the evidence in the extracts."
        )
        scheme = [
            f"Accurate knowledge of {topic.title}.",
            f"Application to {business} and the supplied figures.",
            f"Developed accounting reasoning about {point}.",
            "Credit relevant limitations or alternative treatments.",
        ]
    else:
        decision = rng.choice(DECISIONS)
        prompt = (
            f"{rule.command_word} the directors of {business} whether it should {decision}. "
            f"Use quantitative and qualitative evidence from the extracts, including "
            f"{point}, and reach a justified conclusion."
        )
        scheme = _levels(topic, point, case_id)
    if rule.id in {"variance_3", "variance_4"}:
        # The candidate sees these same inputs in 14.1, not the adverse labour
        # variances in 14.2. Carry that dependency into independent review/solving.
        price_context = next(
            (
                question.authoring_context
                for question in prior_questions
                if question.rule_id == "variance_1"
            ),
            None,
        )
        if price_context is None or "source_data" not in price_context:
            raise ValueError(
                "The price variance needs the preceding material calculation"
            )
        authoring_context.update(
            {
                "source_question": "14.1",
                "source_data": price_context["source_data"],
            }
        )
    return GeneratedQuestion(
        rule_id=rule.id,
        number=number,
        marks=rule.marks,
        kind=rule.kind,
        command_word=rule.command_word,
        topic_id=topic.id,
        prompt=prompt,
        mark_scheme=scheme,
        authoring_context=authoring_context,
    )


# Build a complete, internally solved data contract for each numeric task.
def redundant_budget_leakage(
    paper: GeneratedPaper, rule: PaperRule, finding: PaperFinding
) -> bool:
    """A bare option cannot disclose an amount already supplied as an input."""
    if rule.id != "paper_2" or finding.kind != "answer_leakage":
        return False
    questions = {
        f"{question.number}@sections.{s}.options.{o}.questions.{q}": (option, question)
        for s, section in enumerate(paper.sections)
        for o, option in enumerate(section.options)
        for q, question in enumerate(option.questions)
    }
    target_entry = questions.get(finding.target_id)
    peer_entry = questions.get(finding.peer_id)
    if target_entry is None or peer_entry is None:
        return False
    _, target = target_entry
    peer_option, peer = peer_entry
    if target.kind != "multiple_choice" or peer.rule_id != "budget":
        return False
    context = peer.authoring_context
    source = context.get("source_data")
    if not (
        context.get("preserve_prompt") is True
        and context.get("preserve_mark_scheme") is True
        and isinstance(source, dict)
        and set(source)
        == {
            "sales_receipts",
            "variable_cost_payments",
            "fixed_cost_payments",
            "opening_cash",
            "capital_payment",
        }
        and all(type(value) is int and value >= 0 for value in source.values())
        and peer.prompt == _budget_prompt(peer_option.title, source)
    ):
        return False
    # Python equates True with 1. Compare their JSON representations instead.
    try:
        contract = dumps(context.get("numeric_input_contract"), sort_keys=True)
    except (TypeError, ValueError):
        return False
    if contract != dumps(management_input_contract("budget", source), sort_keys=True):
        return False
    given = {_gbp(value) for value in source.values()}
    return any(
        choice in given and finding.target_quote == f"{chr(65 + index)}. {choice}"
        for index, choice in enumerate(target.choices)
    )


_VarianceAnswers = dict[str, float | str | dict[str, str]]
_VarianceContent = tuple[str, list[str], dict[str, int], _VarianceAnswers]


def _material_variance(
    business: str, seeds: list[int], contextual: bool
) -> _VarianceContent:
    answers: _VarianceAnswers
    if contextual:
        standard_price = seeds[0] + 4
        quantity_a = seeds[4] * 25
        quantity_b = seeds[4] * 75
        total_a = quantity_a * (standard_price - 5)
        total_b = quantity_b * (standard_price - 1)
        actual = total_a + total_b
        standard = (quantity_a + quantity_b) * standard_price
        variance = standard - actual
        direction = _variance_direction(variance)
        source = {
            "standard_price_per_kg": standard_price,
            "invoice_a_quantity_kg": quantity_a,
            "invoice_a_total": total_a,
            "invoice_b_quantity_kg": quantity_b,
            "invoice_b_total": total_b,
        }
        answers = {
            "total_quantity_purchased": quantity_a + quantity_b,
            "actual_purchase_cost": actual,
            "standard_cost_for_actual_quantity": standard,
            "direct_material_price_variance": variance,
            "direction": direction,
        }
        prompt = (
            f"Calculate the total direct-material price variance for {business}. "
            "The two invoices cover all of the material purchased this period. "
            f"{invoice_variance_facts(source)} "
            "Show the total quantity and the total amount invoiced in your workings. "
            "State whether the variance is favourable or adverse."
        )
        scheme = [
            f"Total quantity purchased: {quantity_a:,} + {quantity_b:,} = {quantity_a + quantity_b:,} kg.",
            f"Actual purchase cost: {_gbp(total_a)} + {_gbp(total_b)} = {_gbp(actual)}.",
            f"Standard cost for actual quantity: {quantity_a + quantity_b:,} × "
            f"{_gbp(standard_price)} = {_gbp(standard)}.",
            f"Direct-material price variance: {_gbp(standard)} − "
            f"{_gbp(actual)} = {_gbp(abs(variance))} {direction}.",
            "Accept an equivalent calculation using the two invoice variances separately.",
        ]
    else:
        standard_price = seeds[0] + 4
        actual_price = max(1, standard_price - 2)
        actual_quantity = seeds[4] * 100
        variance = (standard_price - actual_price) * actual_quantity
        source = {
            "standard_price_per_kg": standard_price,
            "actual_price_per_kg": actual_price,
            "actual_quantity_kg": actual_quantity,
        }
        answers = {
            "direct_material_price_variance": variance,
            "direction": "favourable",
        }
        prompt = (
            f"Calculate the direct-material price variance for {business}. The standard "
            f"price is {_gbp(standard_price)} per kg, the actual price is "
            f"{_gbp(actual_price)} per kg and {actual_quantity:,} kg were purchased and "
            "used. Show all workings and state whether the variance is favourable or adverse."
        )
        scheme = [
            "Method: price difference = standard price − actual price;",
            f"Price difference: {_gbp(standard_price)} − {_gbp(actual_price)} = "
            f"{_gbp(standard_price - actual_price)} per kg.",
            "Method: direct-material price variance = price difference × actual quantity;",
            f"Direct-material price variance: {_gbp(standard_price - actual_price)} × "
            f"{actual_quantity:,} = {_gbp(variance)} favourable.",
        ]
    return prompt, scheme, source, answers


def _labour_variance(
    business: str, seeds: list[int], contextual: bool
) -> _VarianceContent:
    answers: _VarianceAnswers
    if contextual:
        rate = seeds[0] + 8
        units = seeds[3] * 200
        minutes = 30
        hours = units * minutes // 60
        actual_hours = hours + 100
        wages = actual_hours * (rate + 2)
        budget = seeds[4] * 1_000
        overhead = budget - 2_000
        allowed_labour = hours * rate
        at_rate = actual_hours * rate
        allowed_total = allowed_labour + budget
        actual_total = wages + overhead
        rate_variance = at_rate - wages
        efficiency = allowed_labour - at_rate
        spending = budget - overhead
        net = rate_variance + efficiency + spending
        source = {
            "output_units": units,
            "standard_minutes_per_unit": minutes,
            "standard_hourly_rate": rate,
            "actual_hours": actual_hours,
            "actual_wages": wages,
            "budgeted_fixed_overhead": budget,
            "actual_fixed_overhead": overhead,
        }
        answers = {
            "standard_labour_cost": allowed_labour,
            "actual_hours_at_standard_rate": at_rate,
            "labour_rate_variance": abs(rate_variance),
            "labour_efficiency_variance": abs(efficiency),
            "fixed_overhead_expenditure_variance": abs(spending),
            "allowed_total_cost": allowed_total,
            "actual_total_cost": actual_total,
            "net_cost_variance": abs(net),
            "directions": {
                "labour_rate_variance": _variance_direction(rate_variance),
                "labour_efficiency_variance": _variance_direction(efficiency),
                "fixed_overhead_expenditure_variance": _variance_direction(spending),
                "net_cost_variance": _variance_direction(net),
            },
        }
        prompt = (
            "Calculate the direct-labour rate and efficiency variances and the fixed-overhead "
            f"expenditure variance for {business}. {accounting_labour_variance_facts(source)} "
            "Show all workings and state whether each variance is favourable or adverse."
        )
        scheme = [
            f"Standard labour cost: {units:,} × {minutes} ÷ 60 × {_gbp(rate)} = {_gbp(allowed_labour)}.",
            f"Actual hours at standard rate: {actual_hours:,} × {_gbp(rate)} = {_gbp(at_rate)}.",
            f"Labour rate variance: {_gbp(at_rate)} − {_gbp(wages)} = {_gbp(abs(rate_variance))} {_variance_direction(rate_variance)}.",
            f"Labour efficiency variance: {_gbp(allowed_labour)} − {_gbp(at_rate)} = {_gbp(abs(efficiency))} {_variance_direction(efficiency)}.",
            f"Fixed-overhead expenditure variance: {_gbp(budget)} − {_gbp(overhead)} = {_gbp(abs(spending))} {_variance_direction(spending)}.",
            f"Allowed total cost: {_gbp(allowed_labour)} + {_gbp(budget)} = {_gbp(allowed_total)}.",
            f"Actual total cost: {_gbp(wages)} + {_gbp(overhead)} = {_gbp(actual_total)}.",
            f"Net cost variance: match {_gbp(actual_total)} − {_gbp(allowed_total)} to {_gbp(abs(rate_variance))} + {_gbp(abs(efficiency))} − {_gbp(spending)} = {_gbp(abs(net))} {_variance_direction(net)}.",
        ]
    else:
        standard_rate = seeds[0] + 8
        actual_rate = standard_rate + 2
        standard_hours = seeds[3] * 100
        actual_hours = standard_hours + 100
        budgeted_overhead = seeds[4] * 1_000
        actual_overhead = budgeted_overhead + 2_000
        rate_variance = (standard_rate - actual_rate) * actual_hours
        efficiency_variance = (standard_hours - actual_hours) * standard_rate
        overhead_variance = budgeted_overhead - actual_overhead
        rate_direction = _variance_direction(rate_variance)
        efficiency_direction = _variance_direction(efficiency_variance)
        overhead_direction = _variance_direction(overhead_variance)
        source = {
            "standard_hourly_rate": standard_rate,
            "actual_hourly_rate": actual_rate,
            "standard_hours": standard_hours,
            "actual_hours": actual_hours,
            "budgeted_fixed_overhead": budgeted_overhead,
            "actual_fixed_overhead": actual_overhead,
        }
        answers = {
            "labour_rate_variance": abs(rate_variance),
            "labour_efficiency_variance": abs(efficiency_variance),
            "fixed_overhead_expenditure_variance": abs(overhead_variance),
            "direction": "adverse",
        }
        prompt = (
            f"Calculate the direct-labour rate and efficiency variances and the fixed-overhead "
            f"expenditure variance for {business}. {accounting_labour_variance_facts(source)} "
            "Show all workings and state whether each "
            "variance is favourable or adverse."
        )
        scheme = [
            "Method: labour rate variance = (standard hourly rate − actual hourly rate) × actual hours;",
            f"Labour rate variance: ({_gbp(standard_rate)} − {_gbp(actual_rate)}) × "
            f"{actual_hours:,} = {_gbp(abs(rate_variance))} {rate_direction}.",
            f"Direction of labour rate variance: {rate_direction}, attached to an amount.",
            "Method: labour efficiency variance = (standard hours − actual hours) × standard hourly rate;",
            f"Labour efficiency variance: ({standard_hours:,} − {actual_hours:,}) × "
            f"{_gbp(standard_rate)} = {_gbp(abs(efficiency_variance))} {efficiency_direction}.",
            f"Direction of labour efficiency variance: {efficiency_direction}, attached to an amount.",
            f"Fixed-overhead expenditure variance: {_gbp(budgeted_overhead)} − "
            f"{_gbp(actual_overhead)} = {_gbp(abs(overhead_variance))} {overhead_direction}.",
            f"Direction of fixed-overhead expenditure variance: {overhead_direction}, attached to an amount. "
            "Award each amount mark even if its direction label is wrong or absent.",
        ]
    return prompt, scheme, source, answers


def _management_calculation(
    rule_id: str,
    business: str,
    values: list[float],
    *,
    contextual_variance: bool = False,
) -> tuple[str, list[str], dict[str, object]]:

    seeds = [max(2, round(value)) for value in values]
    required = 4 if rule_id == "costing_3" else 5
    if len(seeds) < required and rule_id in CALCULATION_TASKS:
        raise ValueError(f"{rule_id} needs at least {required} chart values")
    if rule_id == "budget":
        sales = seeds[4] * 1_000
        variable_cost = seeds[2] * 1_000
        fixed_cost = seeds[1] * 1_000
        opening_cash = seeds[0] * 500
        capital_payment = seeds[3] * 400
        contribution = sales - variable_cost
        profit = sales - variable_cost - fixed_cost
        net_cash_flow = profit - capital_payment
        closing_cash = opening_cash + net_cash_flow
        source = {
            "sales_receipts": sales,
            "variable_cost_payments": variable_cost,
            "fixed_cost_payments": fixed_cost,
            "opening_cash": opening_cash,
            "capital_payment": capital_payment,
        }
        answers: dict[str, float | str | dict[str, str]] = {
            "contribution": contribution,
            "budgeted_profit": profit,
            "net_cash_flow": net_cash_flow,
            "closing_cash": closing_cash,
        }
        prompt = _budget_prompt(business, source)
        scheme = accounting_budget_marking(source)
    elif rule_id == "variance_1":
        prompt, scheme, source, answers = _material_variance(
            business, seeds, contextual_variance
        )
    elif rule_id == "variance_2":
        prompt, scheme, source, answers = _labour_variance(
            business, seeds, contextual_variance
        )
    elif rule_id == "costing_1":
        setup_cost_pool = seeds[4] * 6_000
        purchase_order_cost_pool = seeds[2] * 4_000
        total_setups = seeds[0] * 10
        total_purchase_orders = seeds[1] * 20
        product_setups = max(5, seeds[3] // 4)
        product_purchase_orders = max(8, seeds[0] // 2)
        product_units = seeds[4] * 10
        setup_rate = setup_cost_pool / total_setups
        purchase_order_rate = purchase_order_cost_pool / total_purchase_orders
        setup_overhead = setup_rate * product_setups
        purchase_order_overhead = purchase_order_rate * product_purchase_orders
        total_overhead = setup_overhead + purchase_order_overhead
        overhead_per_unit = total_overhead / product_units
        source = {
            "setup_cost_pool": setup_cost_pool,
            "purchase_order_cost_pool": purchase_order_cost_pool,
            "total_setups": total_setups,
            "total_purchase_orders": total_purchase_orders,
            "product_setups": product_setups,
            "product_purchase_orders": product_purchase_orders,
            "product_units": product_units,
        }
        answers = {
            "setup_rate": setup_rate,
            "purchase_order_rate": purchase_order_rate,
            "setup_overhead": setup_overhead,
            "purchase_order_overhead": purchase_order_overhead,
            "total_overhead": total_overhead,
            "overhead_per_unit": overhead_per_unit,
        }
        prompt = accounting_abc_prompt(business, source)
        scheme = accounting_abc_marking(source)
    elif rule_id == "costing_3":
        contribution_a = seeds[4] + 8
        hours_a = max(2, seeds[0] // 3)
        contribution_b = seeds[3] + 6
        hours_b = max(2, seeds[1] // 3)
        return_a = contribution_a / hours_a
        return_b = contribution_b / hours_b
        ranked_first = (
            "Product A"
            if return_a > return_b
            else "Product B"
            if return_b > return_a
            else "Equal priority"
        )
        source = {
            "product_a_contribution": contribution_a,
            "product_a_scarce_hours": hours_a,
            "product_b_contribution": contribution_b,
            "product_b_scarce_hours": hours_b,
        }
        answers = {
            "product_a_contribution_per_scarce_hour": return_a,
            "product_b_contribution_per_scarce_hour": return_b,
            "ranked_first": ranked_first,
        }
        prompt = accounting_scarce_labour_prompt(business, source)
        scheme = accounting_scarce_labour_marking(source, ranked_first)
    else:
        raise ValueError(f"unsupported accounting calculation rule: {rule_id}")

    prompt_values = list(source.values())
    return (
        prompt,
        scheme,
        {
            "preserve_prompt": True,
            "preserve_mark_scheme": True,
            "source_data": source,
            "numeric_input_contract": management_input_contract(rule_id, source),
            "verified_answers": answers,
            "prompt_values": prompt_values,
            "task_scope": CALCULATION_TASKS[rule_id],
            **(
                {"independent_solver_instructions": [BUDGET_PUBLIC_ASSUMPTIONS]}
                if rule_id == "budget"
                else {}
            ),
        },
    )


def _levels(topic: Topic, point: str, case_id: int) -> list[str]:
    return [
        f"Indicative content: {topic.title}; {point}; application to the business.",
        "Use accurate calculations, accounting principles and relevant non-financial evidence.",
        "Level 5 (21–25): fully integrated analysis, balanced evaluation and a justified recommendation.",
        "Level 4 (16–20): developed analysis and relevant evaluation with a supported recommendation.",
        "Level 3 (11–15): sound accounting analysis and some evaluation.",
        "Level 2 (6–10): partial calculations or limited analytical links.",
        "Level 1 (1–5): isolated relevant points.",
        "Level 0 (0): no creditworthy material.",
    ]


def _decision_levels() -> list[str]:
    return [
        "Level 5 (21–25): fully integrated analysis of the published case, balanced evaluation and a justified recommendation.",
        "Level 4 (16–20): developed, case-applied analysis and relevant evaluation with a supported recommendation.",
        "Level 3 (11–15): sound accounting analysis using some case evidence and some evaluation.",
        "Level 2 (6–10): partial calculations or limited analytical links with weak application.",
        "Level 1 (1–5): isolated relevant points with little or no development.",
        "Level 0 (0): no creditworthy material.",
    ]


def _extract(
    section: str,
    business: str,
    case_id: int,
    rng: random.Random,
    index: int,
) -> str:
    revenue = rng.randrange(320, 1800, 10)
    profit = rng.randrange(20, max(30, revenue // 4), 5)
    current_assets = rng.randrange(90, 520, 10)
    current_liabilities = rng.randrange(60, 430, 10)
    if index == 1:
        return (
            f"Extract 1. {business} reported revenue of £{revenue}000 and profit "
            f"for the year of £{profit}000. Current assets were £{current_assets}000 and "
            f"current liabilities were £{current_liabilities}000. Management expects sales "
            f"volume to change by {rng.randint(-8, 18)}% next year. The figures are provisional "
            "and include estimates for inventory and doubtful debts."
        )
    return (
        f"Extract 2. The directors are considering investment of "
        f"£{rng.randrange(100, 700, 25)}000, financed over {rng.randint(3, 8)} years. Staff "
        f"turnover is {rng.randint(5, 24)}% and a customer survey response rate was "
        f"{rng.randint(8, 36)}%. The accountant has warned that forecasts depend on demand, "
        f"cost inflation and the chosen treatment of overheads. Section {section} decisions "
        "should therefore use both financial and non-financial evidence."
    )
