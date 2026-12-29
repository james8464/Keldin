# Build seeded OCR Economics paper content and its marking guidance.

from __future__ import annotations

import math
import random
import secrets
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import NotRequired, TypedDict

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
from Backend.Core.mark_scheme_enrichment import enrich_paper
from Backend.Core.subjects.economics_contracts import (
    OCR_ACTIVITY_POINTS_PROMPT,
    OCR_ECONOMICS_IDENTIFICATION_PROMPT,
    OCR_ECONOMICS_POLICY_EVALUATION_PROMPT,
    OCR_MACRO_INDEX_CREDIT,
    OCR_MACRO_INDEX_INSTRUCTION,
    OCR_MARKET_COST_DIAGRAM_PROMPT,
    OCR_SPECIALISATION_POINTS,
    ocr_activity_comparison_work,
    ocr_definition_term,
    ocr_economics_activity_prompt,
    ocr_economics_activity_work,
)
from Backend.Core.subjects.ocr_economics_choices import (
    CALCULATION_SLOTS,
    ocr_calculation_case,
    seeded_calculation_inputs,
)
from Backend.Core.subjects.ocr_macro_essays import (
    DIAGRAM_CREDIT,
    DIAGRAM_INSTRUCTION,
    OCR_ESSAY_POLICY,
    MacroEssay,
    build_ocr_macro_essay,
    build_ocr_micro_essay,
)
from Backend.Core.subjects.selected_response import selected_response_contract
from ocregen.investment_scenario import (
    INVESTMENT_SCENARIO,
    INVESTMENT_SLOT,
    SCENARIO_VERSION,
    investment_choice,
)
from ocregen.macro_relationships import OUTPUT, MacroRelationships
from ocregen.market_diagram import MarginalCostChange
from ocregen.market_structure_scenario import (
    MARKET_STRUCTURE_SCENARIO,
    MARKET_STRUCTURE_SLOT,
    MARKET_STRUCTURE_VERSION,
    market_structure_choice,
)
from ocregen.retrieval_choices import section_answer_positions, seeded_retrieval_choice
from ocregen.syllabus import Syllabus, Topic
from ocregen.themes_cases import (
    FIGURE_READINGS_LAYOUT,
    Decision,
    Theme,
    TrendEvidence,
    theme_for_seed,
)

_THEMES_LEVEL_POLICIES = {
    "extract_1_eval": "ocr-economics-themes-15-mark",
    "extract_2_eval": "ocr-economics-themes-15-mark",
    "extract_3_eval": "ocr-economics-themes-8-mark",
}

CONTEXTS = [
    "regional ferry services",
    "low-carbon construction",
    "digital banking",
    "urban rental housing",
    "medical diagnostics",
    "food-delivery platforms",
    "renewable electricity",
    "technical training",
]
CONTEXTS_BY_TOPIC = {
    "micro-1": ["technical training", "low-carbon construction"],
    "micro-2": ["regional ferry services", "food-delivery platforms"],
    "micro-3": ["medical diagnostics", "low-carbon construction"],
    "micro-4": ["digital banking", "food-delivery platforms"],
    "micro-5": ["technical training", "medical diagnostics"],
    "micro-6": ["renewable electricity", "urban rental housing"],
    "macro-1": ["low-carbon construction", "renewable electricity"],
    "macro-2": ["urban rental housing", "technical training"],
    "macro-3": ["renewable electricity", "low-carbon construction"],
    "macro-4": ["regional ferry services", "renewable electricity"],
    "macro-5": ["digital banking", "urban rental housing"],
}
ECONOMIES = [
    "Arden",
    "Bellmare",
    "Corvia",
    "Delsin",
    "Eland",
    "Faron",
    "Galen",
    "Helios",
]
STAKEHOLDERS = [
    "households on low incomes",
    "new market entrants",
    "established producers",
    "workers with specialist skills",
    "local authorities",
    "small exporters",
]
POLICY_OPTIONS = [
    "a targeted subsidy with a fixed three-year budget",
    "a gradually rising levy accompanied by information provision",
    "competition rules supported by stronger disclosure requirements",
    "public investment financed through a mix of taxation and borrowing",
    "a time-limited regulatory standard followed by an independent review",
]
_POLICY_ALLOCATION_MECHANISMS = dict(
    zip(
        POLICY_OPTIONS,
        [
            "A subsidy can lower marginal costs for the targeted activity and "
            "expand provision where the market supplies too little. Targeting matters "
            "because subsidising activity that would occur anyway wastes scarce funds.",
            "A levy can raise the private cost of the targeted activity and reduce "
            "its use. Information can help people choose substitutes. Allocative "
            "efficiency improves if the activity was overused and users can switch.",
            "Disclosure can help buyers compare offers, while competition rules can "
            "limit practices that reduce effective choice. Better-informed switching "
            "can move demand towards providers offering better value.",
            "Public investment can increase capacity where potential social benefits "
            "make private provision too low. Compare those benefits with the real "
            "resources diverted from other uses.",
            "A standard can raise minimum quality when buyers struggle to observe it. "
            "It can improve allocation if the benefit from higher quality exceeds "
            "the resources spent on compliance.",
        ],
        strict=True,
    )
)
EVIDENCE_LIMITS = [
    "the sample excluded informal activity",
    "the series covered only a short period",
    "the average concealed substantial regional variation",
    "the survey measured intentions rather than completed decisions",
    "a simultaneous change in input costs made causation uncertain",
]
MACRO_RETRIEVAL_FACTS = {
    "macro-4": (
        "When is depreciation more likely to improve net trade?",
        "When trade elasticities are sufficiently high",
        [
            "When all quantities are fixed",
            "When imports have no price",
            "When domestic output is zero",
        ],
    ),
    "macro-5": (
        "What is a likely short-run effect of higher interest rates?",
        "Weaker credit-financed spending",
        [
            "Cheaper borrowing",
            "An infinite money multiplier",
            "A guaranteed rise in asset prices",
        ],
    ),
}
ANALYTICAL_FACTS = {
    "micro-1": (
        "A region moves skilled workers from clinics to housebuilding. Which chain best explains the opportunity cost?",
        "Clinic output falls because the same scarce workers cannot produce both services",
        [
            "Both outputs rise because scarcity has ended",
            "Only money wages are an opportunity cost",
            "The forgone clinic output is irrelevant once houses are built",
        ],
    ),
    "micro-2": (
        "A firm raises price by 6% and quantity demanded falls by 2%. Which conclusion is supported?",
        "Demand is price inelastic, so total spending rises",
        [
            "Demand is price elastic, so total spending rises",
            "Supply must have shifted left by 4%",
            "Total spending falls because quantity demanded falls",
        ],
    ),
    "micro-3": (
        "A firm's marginal cost is below its average cost. Which effect follows while that remains true?",
        "The next units pull average cost down",
        [
            "Average cost must rise",
            "Fixed cost rises with each unit",
            "Revenue must equal zero",
        ],
    ),
    "micro-4": (
        "New firms can enter without large unrecoverable expenditure. Which chain best explains the effect?",
        "Low sunk costs make entry and exit more credible, increasing contestability",
        [
            "Low sunk costs create a legal monopoly",
            "Entry becomes impossible because fixed costs are low",
            "Contestability falls because customers have more choice",
        ],
    ),
    "micro-5": (
        "One employer buys most local specialist labour. Which chain is most likely?",
        "Employer buying power can hold wages and employment below competitive levels",
        [
            "Workers necessarily receive higher wages",
            "Labour demand becomes perfectly elastic",
            "Employer bargaining power disappears",
        ],
    ),
    "micro-6": (
        "A producer ignores pollution damage. Which rule identifies the efficient output?",
        "Choose output where social marginal benefit equals social marginal cost",
        [
            "Choose maximum output because private cost is lower",
            "Choose output where pollution is unpriced",
            "Choose zero private marginal cost",
        ],
    ),
    "macro-1": (
        "Firms increase planned investment while other AD components are unchanged. Which chain follows first?",
        "Aggregate demand rises, increasing real output in the short run when spare capacity exists",
        [
            "Aggregate demand falls because investment is an injection",
            "Long-run aggregate supply must fall immediately",
            "Imports fall to zero",
        ],
    ),
    "macro-2": (
        "Nominal GDP rises while prices and population also rise. Which measure best tests whether average material living standards improved?",
        "Real GDP per head",
        ["Nominal GDP alone", "The price index alone", "The money supply alone"],
    ),
    "macro-3": (
        "Government funds vocational training for workers lacking relevant skills. Which chain is most plausible?",
        "Skills and productivity can rise, shifting productive capacity right over time",
        [
            "Aggregate supply must fall immediately",
            "Training is a contractionary monetary policy",
            "Productive capacity is unchanged by skills",
        ],
    ),
    "macro-4": (
        "A currency depreciates and export and import demand are price elastic. Which chain is most plausible after adjustment?",
        "Trade volumes respond sufficiently for net trade to improve",
        [
            "Quantities remain fixed by definition",
            "Import prices fall in domestic currency",
            "Depreciation guarantees an immediate improvement regardless of elasticities",
        ],
    ),
    "macro-5": (
        "A central bank raises interest rates. Which transmission chain is most plausible?",
        "Borrowing costs rise, weakening credit-financed consumption and investment",
        [
            "Borrowing becomes cheaper and spending rises",
            "The money multiplier becomes infinite",
            "Every asset price must rise",
        ],
    ),
}
ALTERNATE_FACTS = {
    "micro-1": (
        "Which statement distinguishes a free good from an economic good?",
        "A free good has no opportunity cost at the point of use",
        [
            "A free good must have a money price",
            "An economic good is unlimited",
            "Scarcity is irrelevant to economic goods",
        ],
    ),
    "micro-2": (
        "What causes a movement along a demand curve?",
        "A change in the product's own price",
        [
            "A change in consumer income",
            "A change in the price of a substitute",
            "A change in tastes",
        ],
    ),
    "micro-3": (
        "Which expression defines profit?",
        "Total revenue minus total cost",
        [
            "Total cost minus fixed cost",
            "Average revenue plus marginal cost",
            "Fixed cost minus variable cost",
        ],
    ),
    "micro-4": (
        "Which feature is a barrier to entry?",
        "A legally protected patent",
        [
            "Low sunk costs",
            "Easy access to distribution",
            "Perfect information for entrants",
        ],
    ),
}
_OCR_TOPIC_IDS = [
    "micro-1",
    "micro-2",
    "micro-3",
    "micro-4",
    "micro-5",
    "micro-6",
    "macro-1",
    "macro-2",
    "macro-3",
    "macro-4",
    "macro-5",
]
_OCR_RETRIEVAL_TOPICS = {
    number: _OCR_TOPIC_IDS[index % len(_OCR_TOPIC_IDS)]
    for index, number in enumerate(
        (2, 4, 6, 8, 11, 12, 14, 16, 18, 21, 22, 24, 26, 27, 29)
    )
}
_OCR_ALTERNATE_NUMBERS = {24, 26, 27, 29}
_OCR_ANALYTICAL_TOPICS = {
    number: _OCR_TOPIC_IDS[index]
    for index, number in enumerate((1, 3, 7, 9, 13, 17, 19, 23, 28))
}


def _activity_title(context: str) -> str:
    return f"National activity index for {context} (2020 = 100)"


def build_paper(
    rule: PaperRule, syllabus: Syllabus, seed: int | None = None, *, live: bool = False
) -> GeneratedPaper:
    # Resolve optional timing/demand before enrichment without warming the
    if seed is not None and type(seed) is not int:
        raise ValueError("Paper seed must be an integer")
    # caller's reusable rule or making output depend on previous builds.
    rule = rule.model_copy(deep=True)
    validate_rule(rule, syllabus.topic_ids)
    run_seed = seed if seed is not None else secrets.randbits(64)
    rng = random.Random(run_seed)
    topics = [topic for topic in syllabus.topics if topic.id in rule.allowed_topic_ids]
    topics_by_id = {topic.id: topic for topic in topics}
    rng.shuffle(topics)
    sections: list[GeneratedSection] = []
    topic_cursor = 0
    for section_rule in rule.sections:
        options: list[GeneratedOption] = []
        is_choice_section = rule.id == "paper_3" and section_rule.id == "A"
        positions = (
            section_answer_positions(section_rule.option_count, run_seed)
            if is_choice_section
            else []
        )
        for option_index in range(section_rule.option_count):
            question_rules = resolve_question_rules(section_rule, option_index + 1)
            topic = topics[topic_cursor % len(topics)]
            topic_cursor += 1
            if is_choice_section:
                number = option_index + 1
                topic_id = _OCR_RETRIEVAL_TOPICS.get(
                    number
                ) or _OCR_ANALYTICAL_TOPICS.get(number)
                if topic_id:
                    topic = next(item for item in topics if item.id == topic_id)
                option = _mcq(
                    number,
                    topic,
                    rng,
                    question_rules[0],
                    positions[option_index],
                    run_seed,
                    live=live,
                )
            else:
                option = _written_option(
                    rule,
                    section_rule.id,
                    option_index,
                    topic,
                    question_rules,
                    rng,
                    theme=theme_for_seed(run_seed) if rule.id == "paper_3" else None,
                    topics_by_id=topics_by_id,
                    live=live,
                )
            options.append(option)
        instructions = _instructions(rule.id, section_rule.id)
        sections.append(
            GeneratedSection(
                id=section_rule.id,
                title=section_rule.title,
                instructions=instructions,
                options=options,
                answer_options=section_rule.answer_options,
                candidate_marks=section_rule.candidate_marks,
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
    paper = enrich_paper(
        paper,
        syllabus.topics,
        subject="economics",
        printed_level_policies=_THEMES_LEVEL_POLICIES
        if rule.id == "paper_3"
        else {"essay": OCR_ESSAY_POLICY},
    )
    validate_generated_paper(paper, rule, syllabus.topic_ids)
    return paper


@dataclass(frozen=True)
class _SourceExtract:
    text: str
    proposed_policy: str
    evidence_limitation: str


def _written_option(
    paper_rule: PaperRule,
    section_id: str,
    option_index: int,
    topic: Topic,
    rules: list[QuestionRule],
    rng: random.Random,
    *,
    theme: Theme | None,
    topics_by_id: dict[str, Topic],
    live: bool,
) -> GeneratedOption:
    case_id = rng.randint(1000, 9999)
    context = rng.choice(CONTEXTS_BY_TOPIC.get(topic.id, CONTEXTS))
    values = [float(rng.randint(70, 135))]
    for _ in range(4):
        values.append(round(values[-1] * (1 + rng.randint(-8, 13) / 100), 1))
    figure_contexts: list[_ThemeFigure] = []
    marginal_cost_change = None
    macro = (
        MacroRelationships(tuple(values), case_id)
        if paper_rule.id == "paper_2" and section_id == "A"
        else None
    )
    if theme is not None:
        context = theme.title
        title = f"Synoptic theme: {context}"
        strand_topics = [
            topics_by_id[decision.topic_id] for decision in theme.decisions
        ]
        figure_contexts = [
            _theme_figure(
                strand,
                context,
                rng,
                index,
                primary_label=theme.opening_trend.label if index == 1 else None,
                comparison_label=theme.comparison_labels[index - 2]
                if index > 1
                else None,
            )
            for index, strand in enumerate(strand_topics, 1)
        ]
        extracts = []
        for index, (decision, figure) in enumerate(
            zip(theme.decisions, figure_contexts, strict=True), 1
        ):
            # Keep numerical readings in the figure, rather than answering
            # the data-reading questions in the adjoining extract.
            measures = " and ".join(
                series["label"].lower() for series in figure["series"]
            )
            evidence = (
                f"Figure {figure['number']} shows the {measures} before the proposal."
            )
            if index == 1:
                first, *_, last = figure["labels"]
                evidence = f"{evidence} {theme.opening_trend.observations(first, last)}"
            extract = decision.extract(index, evidence)
            figure["extract_text"] = extract
            extracts.append(
                _SourceExtract(extract, decision.policy, decision.constraint)
            )
        numbers = [str(31 + index) for index in range(len(rules))]
    elif section_id == "A":
        title = f"Question 1: {context.title()}"
        extracts = [
            _extract(topic, context, case_id, rng, index) for index in range(1, 4)
        ]
        if paper_rule.id == "paper_1":
            numbers = ["1(a)", "1(b)", "1(c)(i)", "1(c)(ii)", "1(d)", "1(e)"]
            marginal_cost_change = (
                MarginalCostChange.RISE if case_id % 2 else MarginalCostChange.FALL
            )
            extracts[0] = replace(
                extracts[0],
                text=(
                    f"{extracts[0].text} For part (b) only, suppose an industry-wide "
                    f"change in input prices for {context} means suppliers' marginal costs "
                    f"{marginal_cost_change.value}. Assume market demand remains unchanged."
                ),
            )
        else:
            numbers = [f"1({chr(97 + index)})" for index in range(len(rules))]
    else:
        base = 2 if section_id == "B" else 4
        number = str(base + option_index)
        title = f"Question {number}"
        extracts = []
        numbers = [number]
    questions = []
    for rule, number in zip(rules, numbers, strict=True):
        question_topic, decision = topic, None
        if theme is not None:
            extract_number = _extract_number(rule.id)
            if extract_number is None:
                raise ValueError(f"OCR Themes question {number} has no extract")
            decision = theme.decisions[extract_number - 1]
            question_topic = topics_by_id[decision.topic_id]
        questions.append(
            _question(
                rule,
                number,
                question_topic,
                context,
                case_id,
                values,
                rng,
                live=live,
                figure_contexts=figure_contexts,
                identification_extract=extracts[0]
                if rule.id == "identification"
                else None,
                policy_extract=extracts[0]
                if rule.id == "evaluation_8"
                and (macro is not None or (live and paper_rule.id == "paper_1"))
                else None,
                activity_extracts=[extract.text for extract in extracts[1:]]
                if rule.id == "evaluation_12"
                and (macro is not None or (live and paper_rule.id == "paper_1"))
                else None,
                marginal_cost_change=marginal_cost_change
                if rule.id == "diagram"
                else None,
                theme_decision=decision,
                opening_trend=theme.opening_trend if theme is not None else None,
                macro=macro,
                macro_essay=build_ocr_macro_essay(
                    topic.id, case_id, diagram=section_id == "B"
                )
                if paper_rule.id == "paper_2" and rule.kind == "essay"
                else build_ocr_micro_essay(topic.id, case_id, diagram=section_id == "B")
                if paper_rule.id == "paper_1" and rule.kind == "essay"
                else None,
            )
        )
    chart_values = (
        list(figure_contexts[0]["series"][0]["values"])
        if figure_contexts
        else values
        if extracts
        else []
    )
    return GeneratedOption(
        id=f"{section_id}{option_index + 1}",
        title=title,
        stimulus=[extract.text for extract in extracts],
        chart_title=(
            str(figure_contexts[0]["title"])
            if figure_contexts
            else str(macro.figure()["title"])
            if macro is not None
            else f"Figure 1: {_activity_title(context)}"
            if extracts
            else f"Figure 1: Index for {context} (base = 100)"
        ),
        chart_labels=(
            list(figure_contexts[0]["labels"])
            if figure_contexts
            else [str(2021 + index) for index in range(5)]
        ),
        chart_values=chart_values,
        questions=questions,
    )


def _check_comparison_source(
    rule: QuestionRule, figure: _ThemeFigure | None, question_values: list[float]
) -> None:
    if len(question_values) < 2:
        raise ValueError("An index comparison requires two readings")
    if not all(
        type(value) in {float, int} and math.isfinite(value)
        for value in question_values
    ):
        raise ValueError("Index readings must be finite numbers")
    if figure is None:
        if rule.id == "extract_2_compare":
            raise ValueError("Missing paired comparison figure")
        return
    series = figure["series"]
    if not series or series[0]["values"] != question_values:
        raise ValueError("The primary comparison values differ from the printed figure")
    if any(
        len(row["values"]) != len(figure["labels"])
        or not all(
            type(value) in {int, float} and math.isfinite(value)
            for value in row["values"]
        )
        for row in series
    ):
        raise ValueError("Index readings must be finite and match the printed labels")
    if rule.id == "extract_2_compare" and (
        len(series) != 2
        or len({row["label"] for row in series}) != 2
        or any(row["label"] not in _INDEX_DEFINITIONS for row in series)
    ):
        raise ValueError("The paired comparison requires two known index definitions")


def _data_response(
    rule: QuestionRule,
    point: str,
    evidence: str,
    figure: _ThemeFigure | None,
    question_values: list[float],
    authoring_context: dict[str, object],
    source_references: list[str],
) -> tuple[str, list[str]]:
    """Build the prompt and credit together from the printed series."""
    _check_comparison_source(rule, figure, question_values)
    comparison_series = (
        figure["series"][1]
        if figure is not None and len(figure["series"]) > 1
        else None
    )
    if rule.id.startswith("extract_"):
        extract_number = int(rule.id.split("_")[1])
        figure_number = f"{extract_number}.1"
        if (
            rule.command_word == "Compare"
            and comparison_series is not None
            and figure is not None
        ):
            primary_series = figure["series"][0]
            first, *_, last = figure["labels"]
            if rule.id == "extract_2_compare":
                prompt = (
                    f"Using Figure {figure_number}, compare what the {primary_series['label'].lower()} "
                    f"and the {comparison_series['label'].lower()} measure. State each overall change from "
                    f"{first} to {last} in index points."
                )
            else:
                prompt = (
                    f"Using Figure {figure_number}, compare the overall change from "
                    f"{first} to {last} in the "
                    f"{primary_series['label'].lower()} with the "
                    f"{comparison_series['label'].lower()}."
                )
            authoring_context["required_prompt_terms"] = [
                primary_series["label"],
                comparison_series["label"],
            ]
        else:
            verb = "compare" if rule.command_word == "Compare" else "explain"
            prompt = (
                f"Using Figure {figure_number}, {verb} the changes shown and relate them to "
                f"{point}."
            )
        source_references.append(f"Figure {figure_number}")
    elif rule.id == "comparison":
        raw_figure = authoring_context.get("figure")
        if not isinstance(raw_figure, dict):
            raise ValueError("Missing comparison figure")
        comparison_figure = raw_figure
        labels = comparison_figure.get("labels")
        if (
            not isinstance(labels, list)
            or len(labels) < 4
            or comparison_figure.get("series")
            != [{"label": "Activity index", "values": question_values}]
        ):
            raise ValueError(
                "The comparison requires two interior Activity index readings"
            )
        prompt = OCR_ACTIVITY_POINTS_PROMPT.format(first=labels[1], last=labels[-2])
        source_references.append("Figure 1")
    else:
        verb = "compare" if rule.command_word == "Compare" else "explain"
        prompt = f"Using the data in {evidence}, {verb} the observed changes and relate them to {point}."
    if (
        rule.id.startswith("extract_")
        and comparison_series is not None
        and figure is not None
    ):
        primary_series = figure["series"][0]
        figure_prefix = f"In Figure {figure['number']}, the "
        primary_change = Decimal(str(question_values[-1])) - Decimal(
            str(question_values[0])
        )
        comparison_values = [float(value) for value in comparison_series["values"]]
        comparison_change = Decimal(str(comparison_values[-1])) - Decimal(
            str(comparison_values[0])
        )

        def change_text(value: Decimal) -> str:
            if value == 0:
                return "has no net change"
            direction = "increases" if value > 0 else "decreases"
            return f"{direction} by {abs(value):.1f} index points"

        if primary_change == comparison_change == 0:
            relationship = "Neither index has a net change."
        elif primary_change == 0 or comparison_change == 0:
            relationship = "Only one index has a nonzero net change."
        elif primary_change * comparison_change > 0:
            relationship = "The indices move in the same direction."
        else:
            relationship = "The indices move in opposite directions."
        comparison = (
            f"{relationship} Their signed changes differ by "
            f"{abs(primary_change - comparison_change):.1f} index points."
        )
        if rule.id == "extract_2_compare":
            primary_label = primary_series["label"]
            comparison_label = comparison_series["label"]
            scheme = [
                _INDEX_DEFINITIONS[primary_label],
                _INDEX_DEFINITIONS[comparison_label],
                f"{figure_prefix}{primary_label.lower()} {change_text(primary_change)} "
                f"and the {comparison_label.lower()} {change_text(comparison_change)}. "
                f"{relationship} Award only for both correct net changes, including direction. "
                "Accept signed changes or equivalent words. Endpoints alone earn no mark.",
            ]
        else:
            scheme = [
                f"{figure_prefix}{primary_series['label'].lower()} {change_text(primary_change)} while "
                f"the {comparison_series['label']} {change_text(comparison_change)}.",
                comparison,
            ]
        authoring_context["item_specific_mark_scheme"] = True
    elif rule.id == "comparison":
        comparison_work = ocr_activity_comparison_work(prompt, comparison_figure)
        if comparison_work is None:
            raise ValueError("The OCR comparison must use the printed Activity index")
        authoring_context["item_specific_mark_scheme"] = True
        authoring_context["observable_mark_points"] = comparison_work
        scheme = [
            *comparison_work,
            "Do not award marks for quoting two readings alone. Award one mark for "
            "direction and one for size in index points. Accept a correct signed "
            "change for both marks. A percentage cannot earn the size mark.",
        ]
    else:
        difference = question_values[-1] - question_values[0]
        direction = "an increase" if difference > 0 else "a decrease"
        scheme = [
            "Accurate comparison: the primary index changes from "
            f"{question_values[0]} to {question_values[-1]}.",
            f"This is {direction} of {abs(difference):.1f} index points."
            if difference
            else "The primary index is unchanged (0.0 index points).",
            f"Developed economic reasoning involving {point}.",
            "Recognition of the limits of the comparison.",
        ]
    if (
        comparison_series is not None
        and not rule.id.startswith("extract_")
        and rule.id
        not in {
            "relationship_3",
            "relationship_4",
        }
    ):
        scheme.insert(
            2,
            f"The {comparison_series['label'].lower()} changes from "
            f"{comparison_series['values'][0]} to "
            f"{comparison_series['values'][-1]}.",
        )
    return prompt, scheme


def _calculation_credit(
    rule: QuestionRule,
    question_values: list[float],
    extract_number: int | None,
    figure: _ThemeFigure | None,
    evidence: str,
    macro: MacroRelationships | None,
    authoring_context: dict[str, object],
    source_references: list[str],
) -> tuple[str, list[str], list[MarkSchemePoint]]:
    from Backend.Core.numeric_integrity import (
        NumericOutput,
        display,
        percentage_change_context,
    )

    start = Decimal(str(question_values[0]))
    end = Decimal(str(question_values[-1]))
    calculation_context = percentage_change_context(
        question_values[0], question_values[-1]
    )
    output = NumericOutput.model_validate(calculation_context["calculation_output"])
    change = display((end - start) / start * Decimal(100), output)
    authoring_context.update(calculation_context)
    authoring_context.update(
        {
            "preserve_prompt": True,
            "preserve_mark_scheme": True,
            "item_specific_mark_scheme": True,
        }
    )
    figure_reference = (
        f"Figure {extract_number}.1" if extract_number is not None else "Figure 1"
    )
    if extract_number is not None:
        if figure is None:
            raise ValueError("Missing primary index figure")
        first, *_, last = figure["labels"]
        series_label = figure["series"][0]["label"]
        prompt = (
            f"Using {figure_reference} and the information in {evidence}, "
            f"calculate the percentage change in the {series_label} from {first} to {last}. "
            "Give a signed percentage to one decimal place."
        )
    elif macro is not None:
        prompt = (
            f"Using {figure_reference}, calculate the percentage change in the "
            f"{OUTPUT.lower()} index from 2021 to 2025. Give your answer to one decimal place."
        )
    else:
        prompt = (
            f"Using {figure_reference}, calculate the percentage change in the activity "
            "index from 2021 to 2025. Give your answer to one decimal place."
        )
    source_references.append(figure_reference)
    mark_label = "mark" if rule.marks == 1 else "marks"
    method_marks = rule.marks - 1
    scheme = [
        f"Substitute the first and last index values from {figure_reference}: "
        f"({end} − {start}) ÷ {start} × 100.",
        (
            f"Calculation: (({question_values[-1]} - {question_values[0]}) / "
            f"{question_values[0]}) "
            f"x 100 = {change}."
        ),
        f"Correct answer: {change}.",
        f"Award {rule.marks} {mark_label} for the correct answer, even without working.",
        "If the answer is incorrect or missing, award 1 mark for correct substitution."
        if method_marks
        else "Do not award a mark for method alone.",
        f"Maximum {rule.marks} {mark_label}.",
    ]
    structured_scheme = [
        MarkSchemePoint(
            text=scheme[0],
            marks=method_marks,
            assessment_objective="AO2" if method_marks else None,
            credit_type="point" if method_marks else "guidance",
        ),
        MarkSchemePoint(text=scheme[1], marks=0, credit_type="guidance"),
        MarkSchemePoint(
            text=scheme[2],
            marks=1,
            assessment_objective="AO2",
            credit_type="answer",
        ),
        *[
            MarkSchemePoint(text=text, marks=0, credit_type="guidance")
            for text in scheme[3:]
        ],
    ]
    return prompt, scheme, structured_scheme


def _identification_credit(
    identification_extract: _SourceExtract | None,
    authoring_context: dict[str, object],
    source_references: list[str],
) -> tuple[str, list[str], list[MarkSchemePoint]]:
    if identification_extract is None:
        raise ValueError("OCR Paper 2 identification requires Extract 1")
    prompt = OCR_ECONOMICS_IDENTIFICATION_PROMPT
    source_references.append("Extract 1")
    structured_scheme = [
        MarkSchemePoint(
            text=f"Award 1 mark for the proposed policy: {identification_extract.proposed_policy}.",
            marks=1,
            assessment_objective="AO2",
        ),
        MarkSchemePoint(
            text=f"Award 1 mark for one evidence limitation: {identification_extract.evidence_limitation}.",
            marks=1,
            assessment_objective="AO2",
            allow=["Any other limitation supported by Extract 1."],
            do_not_accept=["A generic limitation without a basis in Extract 1."],
        ),
    ]
    scheme = [row.text for row in structured_scheme]
    authoring_context.update(
        {
            "preserve_prompt": True,
            "preserve_mark_scheme": True,
            "item_specific_mark_scheme": True,
            "required_prompt_terms": ["Extract 1"],
        }
    )
    return prompt, scheme, structured_scheme


def _evaluation_credit(
    rule: QuestionRule,
    topic: Topic,
    point: str,
    evidence: str,
    context: str,
    authoring_context: dict[str, object],
    source_references: list[str],
    *,
    extract_number: int | None,
    theme_decision: Decision | None,
    policy_extract: _SourceExtract | None,
    activity_extracts: list[str] | None,
    macro_essay: MacroEssay | None,
) -> tuple[str, list[str]]:
    if theme_decision is not None and rule.id in _THEMES_LEVEL_POLICIES:
        if extract_number is None:
            raise ValueError("Missing extract for theme decision")
        prompt = theme_decision.prompt(extract_number)
        scheme = theme_decision.guidance(extract_number)
        authoring_context.update(
            {
                "case_specific_evaluation": True,
                "item_specific_mark_scheme": True,
                "required_prompt_terms": [
                    evidence,
                    theme_decision.policy,
                    theme_decision.outcome,
                ],
            }
        )
    elif policy_extract is not None:
        prompt = OCR_ECONOMICS_POLICY_EVALUATION_PROMPT
        source_references[:] = ["Extract 1"]
        mechanism = _POLICY_ALLOCATION_MECHANISMS[policy_extract.proposed_policy]
        scheme = [
            f"Apply the proposal in Extract 1: {policy_extract.proposed_policy}.",
            mechanism,
            "Assess how administrative costs, avoidance or unequal regional effects "
            "could offset the gains described in Extract 1. Develop a relevant limitation.",
            f"Consider the evidence limitation in Extract 1: "
            f"{policy_extract.evidence_limitation}. The reported change alone cannot show "
            "how effective the proposed policy would be.",
            "Make a supported judgement about whether the allocation gains would outweigh "
            "the costs in this market. Credit any defensible judgement supported by the extract.",
            *_evaluation_scheme(topic, point, rule.marks)[4:],
        ]
        authoring_context.update(
            {
                "preserve_prompt": True,
                "preserve_mark_scheme": True,
                "case_specific_evaluation": True,
                "item_specific_mark_scheme": True,
            }
        )
    elif activity_extracts is not None:
        prompt = ocr_economics_activity_prompt(topic.id)
        source_references[:] = ["Extract 2", "Extract 3"]
        work = ocr_economics_activity_work(prompt, activity_extracts)
        if work is None:
            raise ValueError(
                "OCR Economics index evaluation has no public source contract"
            )
        readings_credit = (
            OCR_MACRO_INDEX_CREDIT
            if prompt.endswith(OCR_MACRO_INDEX_INSTRUCTION)
            else "Use the printed readings to support an argument."
        )
        scheme = [
            f"{readings_credit} {work[0]}",
            f"Develop a chain linking the named factor to an index movement. {work[1]}",
            f"Develop an expectations-based explanation. {work[2]}",
            f"Evaluate what the two extracts can establish about causation. {work[3]}",
            "Credit a supported comparative judgement in either direction. A candidate "
            "may explain that the effects interact, if they use the evidence to weigh their importance.",
            *_evaluation_scheme(topic, point, rule.marks)[4:],
        ]
        authoring_context.update(
            {
                "preserve_prompt": True,
                "preserve_mark_scheme": True,
                "case_specific_evaluation": True,
                "item_specific_mark_scheme": True,
            }
        )
    elif macro_essay is not None:
        prompt = macro_essay.prompt
        application, effect, counter_effect, conditions, judgement = macro_essay.work
        scheme = [
            f"Apply the economic analysis to the printed conditions. {application}",
            f"Develop a reason why the proposed effect could occur. {effect}",
            f"Develop a counter-effect and explain what limits the outcome. {counter_effect}",
            f"Weigh the competing effects under the stated assumptions. {conditions}",
            f"Credit a supported judgement in either direction. One defensible judgement is: {judgement}",
        ]
        if DIAGRAM_INSTRUCTION in prompt:
            scheme.append(DIAGRAM_CREDIT)
        authoring_context.update(
            {
                "preserve_prompt": True,
                "preserve_mark_scheme": True,
                "case_specific_evaluation": True,
                "item_specific_mark_scheme": True,
            }
        )
    else:
        if rule.id.startswith("extract_"):
            extract_number = int(rule.id.split("_")[1])
            prompt = (
                f"Evaluate, using the information in Extract {extract_number}, whether {point} "
                f"is the main influence on outcomes in {context}."
            )
        elif rule.id == "evaluation_8":
            prompt = (
                f"Evaluate, using evidence from {evidence}, the effectiveness of a policy "
                f"designed to change {point}."
            )
        else:
            prompt = (
                f"Evaluate, using evidence from {evidence}, the extent to which {point} is the "
                "main influence on outcomes."
            )
        scheme = _evaluation_scheme(
            topic, point, rule.marks, registered=rule.id in _THEMES_LEVEL_POLICIES
        )
    return prompt, scheme


# Each row supplies two separately awardable AO1 points for the printed draft.
# Live authors supply their own credit and the solver sees only the question.
_DEFINITION_CREDIT = {
    "scarcity": (
        "Resources are limited relative to human wants.",
        "Meeting one want can therefore require giving up another.",
    ),
    "resource allocation": (
        "Scarce resources are assigned to competing uses.",
        "This determines which goods and services are produced and in what quantities.",
    ),
    "opportunity cost": (
        "A decision involves forgoing an alternative.",
        "The cost is the value of the next best alternative forgone.",
    ),
    "specialisation and trade": OCR_SPECIALISATION_POINTS,
    "market equilibrium": (
        "Quantity demanded equals quantity supplied at the market price.",
        "There is no excess demand or supply to put pressure on price.",
    ),
    "price elasticity of demand": (
        "It measures how responsive quantity demanded is to a change in the good's own price, other things equal.",
        "Divide the percentage change in quantity demanded by the percentage change in price.",
    ),
    "economic profit": (
        "Economic profit is total revenue less total economic cost.",
        "Economic cost includes the opportunity cost of the owner's own resources.",
    ),
    "productive efficiency": (
        "It means achieving the maximum possible output with given inputs.",
        "On a production possibility frontier, producing more of one good requires producing less of another.",
    ),
    "profit maximisation": (
        "A firm chooses the output that gives the largest possible profit.",
        "It maximises the difference between total revenue and total cost.",
    ),
    "monopoly": (
        "In a pure monopoly a single firm supplies the market.",
        "Buyers have no close substitute for its product.",
    ),
    "market contestability": (
        "It concerns how easily firms can enter and leave a market.",
        "Low sunk costs make the threat of entry more credible.",
    ),
    "price discrimination": (
        "A seller charges different prices for the same good or service.",
        "Differences in the cost of supply do not explain the price differences.",
    ),
    "derived demand for labour": (
        "Firms demand workers to produce goods or services.",
        "Demand for those products therefore influences demand for labour.",
    ),
    "wage determination": (
        "Labour demand and labour supply interact in a competitive labour market.",
        "At the equilibrium wage, quantity of labour demanded equals quantity supplied.",
    ),
    "monopsony": (
        "A pure monopsony has a single buyer in a market.",
        "In a labour market this means workers face just one employer.",
    ),
    "a public good": (
        "It is non-rival, so one person's use does not reduce availability to others.",
        "It is non-excludable, so non-payers cannot readily be prevented from using it.",
    ),
    "information failure": (
        "People make decisions with missing or inaccurate information.",
        "Their choices can differ from those they would make with full information.",
    ),
    "a subsidy": (
        "A government gives financial support to producers or consumers.",
        "For example, a payment per unit of output reduces a producer's effective marginal cost.",
    ),
}


def _question_source(
    rule: QuestionRule,
    topic: Topic,
    context: str,
    values: list[float],
    rng: random.Random,
    figure_contexts: list[_ThemeFigure] | None,
    theme_decision: Decision | None,
    macro: MacroRelationships | None,
):
    extract_number = _extract_number(rule.id)
    if extract_number is None:
        point = rng.choice(topic.points)
        bound_concepts: list[str] = []
    else:
        primary_concept = topic.points[(extract_number - 1) % len(topic.points)]
        secondary_concept = topic.points[extract_number % len(topic.points)]
        bound_concepts = [primary_concept, secondary_concept]
        point = (
            primary_concept
            if rule.kind in {"extended_response", "short_answer"}
            else secondary_concept
        )
    figure = (
        figure_contexts[extract_number - 1]
        if figure_contexts and extract_number is not None
        else None
    )
    question_values = (
        [float(value) for value in figure["series"][0]["values"]]
        if figure is not None
        else values
    )
    evidence = (
        f"Extract {extract_number}"
        if extract_number is not None
        else f"the extracts about {context}"
    )
    authoring_context: dict[str, object] = {}
    source_references: list[str] = []
    if figure is not None:
        authoring_context = {
            "bound_extract_id": f"Extract {extract_number}",
            "task_scope": (
                f"Use only Extract {extract_number} and its bound Figure "
                f"{extract_number}.1 when answering this item."
            ),
            "figure": {
                key: value for key, value in figure.items() if key != "extract_text"
            },
            "extract_text": figure.get("extract_text", ""),
            "required_prompt_terms": [context, point],
            "preserve_prompt": True,
            "preserve_mark_scheme": True,
        }
        if theme_decision is None:
            authoring_context["bound_concepts"] = bound_concepts
        source_references = [f"Extract {extract_number}"]
    elif rule.id in {"calculation", "comparison"}:
        authoring_context = {
            "figure": macro.figure()
            if macro is not None
            else {
                "number": "1",
                "title": _activity_title(context),
                "labels": [str(2021 + index) for index in range(len(question_values))],
                "series": [
                    {
                        "label": "Activity index",
                        "values": question_values,
                    }
                ],
                "units": "index points",
            },
            "preserve_prompt": True,
            "preserve_mark_scheme": True,
        }
    return (
        extract_number,
        point,
        figure,
        question_values,
        evidence,
        authoring_context,
        source_references,
    )


def _question(
    rule: QuestionRule,
    number: str,
    topic: Topic,
    context: str,
    case_id: int,
    values: list[float],
    rng: random.Random,
    *,
    live: bool = False,
    figure_contexts: list[_ThemeFigure] | None = None,
    identification_extract: _SourceExtract | None = None,
    policy_extract: _SourceExtract | None = None,
    activity_extracts: list[str] | None = None,
    marginal_cost_change: MarginalCostChange | None = None,
    theme_decision: Decision | None = None,
    opening_trend: TrendEvidence | None = None,
    macro: MacroRelationships | None = None,
    macro_essay: MacroEssay | None = None,
) -> GeneratedQuestion:
    (
        extract_number,
        point,
        figure,
        question_values,
        evidence,
        authoring_context,
        source_references,
    ) = _question_source(
        rule, topic, context, values, rng, figure_contexts, theme_decision, macro
    )
    topic_id = topic.id
    structured_scheme: list[MarkSchemePoint] = []
    if rule.kind == "calculation":
        prompt, scheme, structured_scheme = _calculation_credit(
            rule,
            question_values,
            extract_number,
            figure,
            evidence,
            macro,
            authoring_context,
            source_references,
        )
    elif rule.id == "identification":
        prompt, scheme, structured_scheme = _identification_credit(
            identification_extract, authoring_context, source_references
        )
    elif rule.id == "extract_2_identify":
        if figure is None:
            raise ValueError("OCR Paper 3 identification requires its printed figure")
        prompt, structured_scheme = _extract_relationship_credit(figure)
        reference = f"Figure {figure['number']}"
        source_references.append(reference)
        scheme = [row.text for row in structured_scheme]
        authoring_context.update(
            {
                "task_scope": f"Use the paired index values from {reference} for this item.",
                "item_specific_mark_scheme": True,
                "required_prompt_terms": [
                    reference,
                    *(series["label"] for series in figure["series"]),
                ],
            }
        )
    elif rule.kind == "short_answer":
        term = ocr_definition_term(point) if rule.id == "definition" else point
        prompt = f"Explain what is meant by '{term}'."
        if not live and rule.id == "definition" and term in _DEFINITION_CREDIT:
            authoring_context["item_specific_mark_scheme"] = True
            scheme = list(_DEFINITION_CREDIT[term])
        else:
            scheme = [
                f"Accurate explanation of {term}.",
                "Accept an equivalent economic definition.",
            ]
        if live and rule.id == "definition":
            authoring_context.update(
                authoring_syllabus_point=point,
                task_scope=(
                    f"Explain the meaning of the term '{term}'. "
                    "Use a noun phrase after Explain, avoiding the draft construction "
                    "'what is meant by'. Require two distinct definition credits."
                ),
                required_prompt_terms=[term],
                preserve_mark_scheme=False,
            )
    elif rule.kind == "diagram_analysis":
        if marginal_cost_change is None:
            raise ValueError(
                "OCR Microeconomics diagram requires its printed cost change"
            )
        change = marginal_cost_change
        topic_id = "micro-2"
        prompt = OCR_MARKET_COST_DIAGRAM_PROMPT
        structured_scheme = [
            MarkSchemePoint(text=text, marks=1, assessment_objective=objective)
            for objective, text in zip(
                ("AO1", "AO1", "AO2", "AO2"), change.credit(context), strict=True
            )
        ]
        scheme = [criterion.text for criterion in structured_scheme]
        source_references.append("Extract 1")
        authoring_context.update(
            {
                "market_marginal_cost_change": change.value,
                "preserve_prompt": True,
                "preserve_mark_scheme": True,
                "item_specific_mark_scheme": True,
            }
        )
    elif rule.id == "extract_1_explain":
        if figure is None or opening_trend is None:
            raise ValueError("OCR Paper 3 explanation requires its printed evidence")
        prompt, structured_scheme = _extract_explanation_credit(opening_trend, figure)
        source_references.append(f"Figure {figure['number']}")
        scheme = [row.text for row in structured_scheme]
        authoring_context.update(
            {
                "item_specific_mark_scheme": True,
                "required_prompt_terms": ["Figure 1.1", "Extract 1"],
            }
        )
    elif macro is not None and rule.id in {"relationship_3", "relationship_4"}:
        topic_id = "macro-2"
        if rule.id == "relationship_3":
            source = macro.figure()
            prompt, structured_scheme = macro.figure_credit(source)
            source_references = ["Figure 1"]
            authoring_context["figure"] = source
        else:
            source = macro.table()
            prompt, structured_scheme = macro.table_credit(source)
            source_references = ["Table 1"]
            authoring_context["table"] = source
        scheme = [row.text for row in structured_scheme]
        authoring_context.update(
            {
                "preserve_prompt": True,
                "preserve_mark_scheme": True,
                "item_specific_mark_scheme": True,
            }
        )
    elif rule.kind == "data_response":
        prompt, scheme = _data_response(
            rule,
            point,
            evidence,
            figure,
            question_values,
            authoring_context,
            source_references,
        )
    else:
        prompt, scheme = _evaluation_credit(
            rule,
            topic,
            point,
            evidence,
            context,
            authoring_context,
            source_references,
            extract_number=extract_number,
            theme_decision=theme_decision,
            policy_extract=policy_extract,
            activity_extracts=activity_extracts,
            macro_essay=macro_essay,
        )
    return GeneratedQuestion(
        rule_id=rule.id,
        number=number,
        marks=rule.marks,
        kind=rule.kind,
        command_word=rule.command_word,
        topic_id=topic_id,
        prompt=prompt,
        mark_scheme=scheme,
        structured_mark_scheme=structured_scheme,
        source_references=source_references,
        authoring_context=authoring_context,
        assessment_objectives=dict(rule.assessment_objectives),
        intended_demand=rule.intended_demand or "standard",
        expected_minutes=rule.expected_minutes,
        task_operation=rule.task_operation,
        source_dependency=rule.source_dependency,
    )


def _extract_explanation_credit(
    evidence: TrendEvidence, figure: _ThemeFigure
) -> tuple[str, list[MarkSchemePoint]]:
    series = figure["series"][0]
    index = series["label"]
    start, end = series["values"][0], series["values"][-1]
    reference = f"Figure {figure['number']}"
    direction = "rose" if end > start else "fell" if end < start else "ended unchanged"
    trend = (
        f"the {index.lower()} {direction} from {start:g} to {end:g} index points"
        if start != end
        else f"the {index.lower()} ended unchanged at {start:g} index points"
    )
    prompt = (
        f"Using {reference} and Extract 1, state the overall change, if any, in the "
        f"{index.lower()}. Use figures. Explain one possible reason using a detail from the extract."
    )
    return prompt, [
        MarkSchemePoint(
            text=(
                "Award 1 mark for a relevant economic mechanism. For example: "
                + evidence.mechanism(start, end)
            ),
            marks=1,
            assessment_objective="AO1",
            do_not_accept=[
                "Chart readings alone for the mechanism mark; the figure-reading mark is independent."
            ],
        ),
        MarkSchemePoint(
            text=f"Award 1 mark for the overall change in {reference}: {trend}.",
            marks=1,
            assessment_objective="AO2",
            allow=[
                "Accept the correct net change with direction or the correct start and end values; no working is required."
            ],
        ),
        MarkSchemePoint(
            text=(
                "Award 1 mark for a reasoned link between a specific detail in Extract 1 "
                f"and why {trend}. For example: {evidence.example(start, end)}"
            ),
            marks=1,
            assessment_objective="AO2",
            allow=["Offsetting effects or a mechanism with little net effect."]
            if start == end
            else [],
            do_not_accept=[
                "For the extract-link mark: quoting or naming the case without a link to the observed change.",
                "For the extract-link mark: claiming the index alone proves a cause or an unobserved price or supply movement.",
            ],
        ),
    ]


_INDEX_DEFINITIONS = {
    "Export volume index": "The export volume index tracks the quantity of goods and services sold abroad, excluding the effect of price changes.",
    "Freight cost index": "The freight cost index tracks the price of transporting goods, rather than the quantity shipped.",
    "Productive capacity index": "The productive capacity index tracks maximum sustainable output with available resources and technology.",
    "Vacancy index for skilled installers": "The vacancy index for skilled installers tracks unfilled posts for which employers are recruiting, rather than the number already employed.",
}


def _extract_relationship_credit(
    figure: _ThemeFigure,
) -> tuple[str, list[MarkSchemePoint]]:
    primary, comparison = figure["series"]
    start, end = figure["labels"][:2]
    reference = f"Figure {figure['number']}"
    primary_label, comparison_label = (
        primary["label"].lower(),
        comparison["label"].lower(),
    )
    primary_start, primary_end = primary["values"][:2]
    comparison_start, comparison_end = comparison["values"][:2]

    def direction(before: float, after: float) -> str:
        if before == after:
            return "did not change"
        return "rose" if after > before else "fell"

    inverse = (primary_end - primary_start) * (comparison_end - comparison_start) < 0
    finding = "show" if inverse else "do not show"
    prompt = (
        "Identify what an inverse relationship means. "
        f"Using {reference}, state whether the {primary_label} and the "
        f"{comparison_label} show this relationship from {start} to {end}. "
        "Support your answer with figures for both indices."
    )
    return prompt, [
        MarkSchemePoint(
            text=(
                "Award 1 mark for knowing that an inverse relationship means one variable increases as the other decreases. "
                f"Do not award for merely stating that the {primary_label} {direction(primary_start, primary_end)} "
                f"and the {comparison_label} {direction(comparison_start, comparison_end)}."
            ),
            marks=1,
            assessment_objective="AO1",
            allow=[
                "Accept an equivalent definition, including opposite directions of change."
            ],
            do_not_accept=[
                "Figures alone or a claim that one variable causes the other."
            ],
        ),
        MarkSchemePoint(
            text=(
                f"Award 1 mark for applying the definition to {reference} in Extract 2: the changes from {start} to {end} "
                f"{finding} an inverse relationship: {primary_label}, {primary_start:g} to {primary_end:g}; "
                f"{comparison_label}, {comparison_start:g} to {comparison_end:g}."
            ),
            marks=1,
            assessment_objective="AO2",
            allow=[
                "Award independently for the correct conclusion supported by both pairs of values or both signed changes in index points."
            ],
            do_not_accept=[
                "A conclusion without both series or a claim based only on the levels of the two indices."
            ],
        ),
    ]


def _extract_number(rule_id: str) -> int | None:
    if not rule_id.startswith("extract_"):
        return None
    part = rule_id.split("_", 2)[1]
    return int(part) if part.isdigit() else None


class _Series(TypedDict):
    label: str
    values: list[float]


class _ThemeFigure(TypedDict):
    number: str
    title: str
    labels: list[str]
    series: list[_Series]
    units: str
    reading_table_layout: str
    extract_text: NotRequired[str]


def _theme_figure(
    topic: Topic,
    context: str,
    rng: random.Random,
    index: int,
    *,
    primary_label: str | None,
    comparison_label: str | None,
) -> _ThemeFigure:
    labels = [str(year) for year in range(2019, 2024)]

    def series_values() -> list[float]:
        start = float(rng.randint(84, 118))
        end = round(start * (1 + rng.randint(-10, 16) / 100), 1)
        values = [start]
        for step in range(1, 4):
            trend = start + (end - start) * step / 4
            values.append(round(trend + rng.uniform(-2.4, 2.4), 1))
        values.append(end)
        return values

    primary_label = (
        primary_label
        or {
            "micro-1": "Productive output index",
            "micro-2": "Market demand index",
            "micro-3": "Operating profit index",
            "micro-4": "Market entry index",
            "micro-5": "Employment index",
            "micro-6": "Environmental quality index",
            "macro-1": "Real output index",
            "macro-2": "Real income per head index",
            "macro-3": "Productive capacity index",
            "macro-4": "Export volume index",
            "macro-5": "Credit activity index",
        }[topic.id]
    )
    series: list[_Series] = [
        {
            "label": primary_label,
            "values": series_values(),
        }
    ]
    if comparison_label is not None:
        series.append({"label": comparison_label, "values": series_values()})
    return {
        "number": f"{index}.1",
        "title": f"Indices for {context.title()} (index points)",
        "labels": labels,
        "series": series,
        "units": "index points",
        "reading_table_layout": FIGURE_READINGS_LAYOUT,
    }


def _evaluation_scheme(
    topic: Topic, point: str, marks: int, *, registered: bool = False
) -> list[str]:
    indicative = [
        f"Accurate knowledge and application of {topic.title}.",
        f"Developed analysis of {point} through incentives, behaviour and outcomes.",
        "Evaluation of assumptions, magnitude, time period, distribution and alternatives.",
        "A supported judgement that answers the precise question.",
    ]
    if registered:
        # The shared enrichment path prints the exact board tariff used by validation.
        return indicative
    level_bands = {
        12: [
            "Level 4 (10–12): accurate contextual knowledge, developed analysis, balanced evaluation and a supported judgement.",
            "Level 3 (7–9): good knowledge and linked analysis; evaluation is relevant but may be uneven.",
            "Level 2 (4–6): some accurate knowledge and analysis; evaluation is limited or generic.",
            "Level 1 (1–3): fragmentary knowledge, undeveloped reasoning or unsupported assertions.",
        ],
        8: [
            "Level 4 (7–8): accurate application, developed analysis, relevant evaluation and a concise supported judgement.",
            "Level 3 (5–6): good application with linked analysis and some evaluation.",
            "Level 2 (3–4): some relevant knowledge and a short analytical chain; evaluation is limited.",
            "Level 1 (1–2): isolated relevant points or unsupported assertions.",
        ],
    }
    return [
        *indicative,
        *level_bands[marks],
        "Level 0 (0): no creditworthy material.",
    ]


def _mcq(
    number: int,
    topic: Topic,
    rng: random.Random,
    rule: QuestionRule,
    answer_position: int,
    run_seed: int,
    *,
    live: bool = False,
) -> GeneratedOption:
    authoring_context: dict[str, object] = {}
    structured_scheme: list[MarkSchemePoint] = []
    calculation = CALCULATION_SLOTS.get(number)
    topic_id = topic.id
    if calculation:
        # Reserve the old index-case draws so unrelated seeded content stays intact.
        rng.randint(60, 180)
        rng.choice([5, 8, 10, 12, 15])
        rng.choice(ECONOMIES)
        rng.choice(topic.points)
        operation, topic_id = calculation
        inputs = seeded_calculation_inputs(operation, run_seed)
        case = ocr_calculation_case(operation, inputs)
        choices = list(case.choices)
        correct = choices[0]
        prompt = case.prompt
        authoring_context = {
            "preserve_prompt": True,
            "preserve_mark_scheme": True,
            "selected_response_contract": selected_response_contract(
                operation, inputs={**inputs}
            ),
        }
    else:
        authoring_context = {"app_owned_choice_position": True}
        retrieval = seeded_retrieval_choice(number, run_seed)
        if retrieval:
            competency, choice = retrieval
            stem, correct, distractors = (
                choice.prompt,
                choice.correct,
                list(choice.distractors),
            )
            authoring_context.update(
                retrieval_competency=competency,
                preserve_prompt=True,
                preserve_mark_scheme=True,
            )
            structured_scheme = [choice.credit()]
        elif number == INVESTMENT_SLOT:
            investment = investment_choice(run_seed)
            stem, correct, distractors = (
                investment.prompt,
                investment.correct,
                list(investment.distractors),
            )
            authoring_context.update(
                {
                    INVESTMENT_SCENARIO: SCENARIO_VERSION,
                    "preserve_prompt": True,
                    "preserve_mark_scheme": True,
                }
            )
            structured_scheme = [investment.credit()]
        elif number == MARKET_STRUCTURE_SLOT:
            market = market_structure_choice(run_seed)
            stem, correct, distractors = (
                market.prompt,
                market.correct,
                list(market.distractors),
            )
            authoring_context.update(
                {
                    MARKET_STRUCTURE_SCENARIO: MARKET_STRUCTURE_VERSION,
                    "preserve_prompt": True,
                    "preserve_mark_scheme": True,
                }
            )
            structured_scheme = [market.credit()]
        elif rule.task_operation == "analyse":
            stem, correct, distractors = ANALYTICAL_FACTS[topic.id]
            if live and number == 3:
                authoring_context.update(
                    preserve_prompt=True,
                    preserve_mark_scheme=True,
                    verify_elasticity_spending=True,
                )
                structured_scheme = [
                    MarkSchemePoint(
                        text=correct,
                        marks=1,
                        assessment_objective="AO3",
                        credit_type="answer",
                    )
                ]
        else:
            source = (
                ALTERNATE_FACTS
                if number in _OCR_ALTERNATE_NUMBERS
                else MACRO_RETRIEVAL_FACTS
            )
            stem, correct, distractors = source[topic.id]
        if live and not authoring_context.get("preserve_mark_scheme"):
            authoring_context["app_owned_choice_credit"] = True
            if number == 21:
                authoring_context["retrieval_competency"] = "trade_elasticity"
            elif number == 22:
                authoring_context["interest_rate_transmission"] = True
            elif number == 23:
                authoring_context["trade_adjustment"] = True
        choices = [correct, *distractors]
        prompt = stem
    rng.shuffle(choices)
    choices.insert(answer_position, choices.pop(choices.index(correct)))
    question = GeneratedQuestion(
        rule_id="mcq",
        number=str(number),
        marks=1,
        kind="multiple_choice",
        command_word="Select",
        topic_id=topic_id,
        prompt=prompt,
        choices=choices,
        structured_mark_scheme=structured_scheme,
        correct_choice=answer_position,
        mark_scheme=[
            correct
            if authoring_context.get("app_owned_choice_position") is True
            else f"Option {'ABCD'[answer_position]}: {correct}."
        ],
        authoring_context=authoring_context,
        assessment_objectives=dict(rule.assessment_objectives),
        intended_demand=rule.intended_demand or "low",
        expected_minutes=rule.expected_minutes,
        task_operation=rule.task_operation,
        source_dependency=rule.source_dependency,
    )
    return GeneratedOption(
        id=f"A{number}", title=f"Question {number}", questions=[question]
    )


def _extract(
    topic: Topic,
    context: str,
    case_id: int,
    rng: random.Random,
    index: int,
    *,
    figure: _ThemeFigure | None = None,
) -> _SourceExtract:
    focus = topic.points[(index - 1) % len(topic.points)]
    share = rng.randint(18, 76)
    years = rng.randint(2, 7)
    if figure is None:
        start_index = float(rng.randint(82, 126))
        end_index = round(start_index * (1 + rng.randint(-9, 17) / 100), 1)
        comparison_sentence = ""
    else:
        primary_values = figure["series"][0]["values"]
        primary_label = figure["series"][0]["label"]
        start_index = float(primary_values[0])
        end_index = float(primary_values[-1])
        comparison_sentence = ""
        if len(figure["series"]) > 1:
            comparison = figure["series"][1]
            comparison_sentence = (
                f" The {comparison['label'].lower()} changed from "
                f"{comparison['values'][0]} to {comparison['values'][-1]}."
            )
    stakeholder = rng.choice(STAKEHOLDERS)
    second_stakeholder = rng.choice(
        [item for item in STAKEHOLDERS if item != stakeholder]
    )
    policy = rng.choice(POLICY_OPTIONS)
    limitation = rng.choice(EVIDENCE_LIMITS)
    response = rng.choice(
        [
            "changed purchases sooner than firms changed production",
            "became more price-sensitive as substitutes entered the market",
            "revised investment plans only after borrowing conditions changed",
            "responded differently according to income, information and access to credit",
        ]
    )
    measure = {
        "micro-1": "output per unit of scarce land and skilled labour",
        "micro-2": "the average price and number of transactions",
        "micro-3": "average cost, revenue and operating profit",
        "micro-4": "market share and the rate of new entry",
        "micro-5": "vacancy rates, employment and median hourly pay",
        "micro-6": "emissions, consumption and third-party costs",
        "macro-1": "real output, investment and spare capacity",
        "macro-2": "real income per head, inflation and employment",
        "macro-3": "government borrowing and productive capacity",
        "macro-4": "export volumes, import expenditure and the exchange rate",
        "macro-5": "lending, arrears and the cost of credit",
    }.get(topic.id, "the main activity index")
    measure_label = (
        f"An index of {measure}" if figure is None else f"The {primary_label.lower()}"
    )
    # The three regional surveys have independent readings and market shares.
    # Figure 1 describes national activity over the same period.
    region = f", Region {index}, 2021–2025" if figure is None else ""
    text = (
        f"Extract {index}: {context.title()}{region}. The available evidence concerns {focus}. "
        f"{measure_label} changed from {start_index:g} to {end_index:g}."
        f"{comparison_sentence} The four largest "
        f"participants accounted for {share}% of recorded activity. Over the same period, households "
        f"and firms {response}. The effect was strongest for {stakeholder}; {second_stakeholder} "
        "experienced a different balance of costs and benefits. "
        f"<br/><br/>Researchers linked the movement to {topic.points[index % len(topic.points)]}. "
        "They reported changes in price, output, quality and investment rather than assuming that "
        "every participant responded in the same way. Expectations were important: a movement "
        f"expected to last more than {years} years produced a larger response than a temporary one. "
        f"However, {limitation}. The figures therefore show an association, not proof of causation. "
        f"<br/><br/>Policy-makers considered {policy}. Supporters predicted stronger incentives and "
        "more efficient resource allocation. Critics expected administrative costs, avoidance and "
        "unequal regional effects. The outcome would depend on elasticities, opportunity cost, the "
        "time period and the response of affected groups."
    )
    return _SourceExtract(text, policy, limitation)


def _instructions(paper_id: str, section_id: str) -> str:
    if paper_id == "paper_3" and section_id == "A":
        return "Answer all 30 questions. Select one answer for each question."
    if paper_id == "paper_3":
        return (
            "Answer all questions. Use the three extracts and figures where instructed."
        )
    if section_id == "A":
        return "Answer all parts of Question 1."
    return "Answer one question from this section. Write the chosen question number clearly."
