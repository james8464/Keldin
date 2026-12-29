# Build seeded OCR Computer Science paper content and its marking guidance.

from __future__ import annotations

import random
import secrets
from typing import Literal

from Backend.Core.exam_blueprints import (
    GeneratedOption,
    GeneratedPaper,
    GeneratedQuestion,
    GeneratedSection,
    MarkSchemePoint,
    PaperRule,
    QuestionRule,
    validate_generated_paper,
)
from Backend.Core.mark_scheme_enrichment import enrich_paper
from Backend.Core.subjects.computer_science_contracts import (
    SumTrace,
    ocr_binary_representation_stem,
    ocr_media_size_stem,
)
from Backend.Core.subjects.ocr_analysis_tasks import (
    ANALYSIS_TASKS,
    OCR_BUS_WIDTH_DRAFT,
    OCR_BUS_WIDTH_PROMPT,
    OCR_CIRCULAR_QUEUE_DRAFT,
    OCR_CIRCULAR_QUEUE_PROMPT,
    OCR_PROCESSOR_DESIGN_PROMPT,
    OCR_PROCESSOR_TABLE_PROMPT,
    OCR_SHORT_CIRCUIT_DRAFT,
    OCR_SHORT_CIRCUIT_PROMPT,
    OCR_SOFTWARE_TABLE_PROMPT,
)
from Backend.Core.subjects.ocr_case_discussion import (
    OCR_CONTACT_RECORDS_CASE,
    OCR_CONTACT_RECORDS_STEM,
    delayed_record_discussion_example,
    discussion_instruction,
    discussion_subject,
)
from Backend.Core.subjects.ocr_programming_recall import (
    RECALL_TERMS_BY_POINT,
    construct_definition_points,
    construct_example_points,
    construct_recall_stem,
)
from Backend.Core.subjects.ocr_structure_recall import (
    algorithm_recall_options,
    structure_aspects,
    structure_recall_points,
    structure_recall_stem,
)
from ocrcsgen.configs import SECTION_TOPICS
from ocrcsgen.discussion_marking import (
    contact_discussion_levels,
    record_discussion_levels,
)
from ocrcsgen.syllabus import Syllabus, Topic
from ocrcsgen.task_calibration import calibrated_task

CONTEXTS = [
    "a community transport service",
    "a wildlife monitoring network",
    "an independent cinema booking system",
    "a regional recycling centre",
    "a school robotics club",
    "a small medical appointment service",
    "a renewable-energy controller",
    "a multiplayer strategy game",
]
NAMES = ["Ari", "Bao", "Cleo", "Dev", "Esi", "Farah", "Gus", "Hana"]
SHORT_ANSWER_ASPECTS = (
    "advantage",
    "limitation",
    "requirement",
    "test condition",
    "implementation risk",
    "precondition",
    "validation check",
    "performance concern",
    "correctness condition",
)
type _ShortAnswerTask = tuple[GeneratedQuestion, QuestionRule, Topic, int, str]


def _short_answer_content(
    rule: QuestionRule,
    index: int,
    point: str,
    evidence: str,
    *,
    standalone: bool = False,
) -> tuple[str, list[str], bool]:
    if rule.marks == 1:
        aspect = SHORT_ANSWER_ASPECTS[(index - 1) % len(SHORT_ANSWER_ASPECTS)]
        if aspect == "limitation" and "fetch-decode-execute" in point.casefold():
            return (
                "State one reason why speeding up arithmetic alone will not "
                "remove every delay in the fetch-decode-execute cycle.",
                [
                    "The processor may still have to wait for an instruction to arrive "
                    "from memory before it can execute it.",
                    "Accept another specific delay unaffected by arithmetic speed, "
                    "such as the time taken by the control unit to decode the instruction.",
                    "Do not accept merely naming a stage without identifying the delay.",
                ],
                True,
            )
        prompt = (
            f"State one technical {aspect} associated with {point} in a computer system."
            if standalone
            else f"State one {aspect} associated with {point} when it is used in {evidence}."
        )
    elif standalone:
        # No service requirements are supplied for these AO1 recall items.
        if point == "processor performance and parallel processing" and rule.marks == 2:
            prompt = (
                "State 2 facts about the effect of parallel processing on processor performance. "
                "Cover how work is distributed and a constraint on the speed gained."
            )
        else:
            prompt = (
                f"{rule.command_word} {rule.marks} distinct technical features of {point}. "
                "Identify a different function or characteristic for each feature."
            )
    else:
        prompt = (
            f"{rule.command_word} {rule.marks} distinct features of {point} "
            f"that should be considered when developing {evidence}, with particular reference to {_technical_focus(point)}."
        )
    return (
        prompt,
        [
            f"One mark for each accurate, distinct point about {point}.",
            "Accept equivalent technical terminology for the requested facts."
            if standalone
            else f"Accept a technically equivalent answer applied to {evidence}.",
        ],
        False,
    )


def _distinct_short_answer_points(tasks: list[_ShortAnswerTask]) -> None:
    groups: dict[tuple[str, str, int, str, int], list[_ShortAnswerTask]] = {}
    for task in tasks:
        _, rule, topic, index, evidence = task
        key = (
            topic.id,
            "state" if rule.marks == 1 else rule.command_word.casefold(),
            rule.marks,
            evidence,
            (index - 1) % len(SHORT_ANSWER_ASPECTS) if rule.marks == 1 else -1,
        )
        groups.setdefault(key, []).append(task)
    for group in groups.values():
        # Reserve future original tasks before choosing a replacement, so repairing
        # an early collision cannot steal a later, previously noncolliding concept.
        reserved = {
            topic.points[(index - 1) % len(topic.points)]
            for _, _, topic, index, _ in group
        }
        seen: set[str] = set()
        for question, rule, topic, index, evidence in group:
            point = topic.points[(index - 1) % len(topic.points)]
            if point in seen:
                unused = [
                    candidate for candidate in topic.points if candidate not in reserved
                ]
                if not unused:
                    raise ValueError(
                        f"No distinct short-answer syllabus point remains for {topic.id}."
                    )
                point = unused[0]
                reserved.add(point)
                prompt, scheme, verified = _short_answer_content(
                    rule, index, point, evidence
                )
                question.prompt = prompt
                question.mark_scheme = scheme
                question.authoring_context.update(
                    preserve_prompt=verified,
                    preserve_mark_scheme=verified,
                    authoring_syllabus_point=point,
                )
            seen.add(point)


def _technical_focus(point: str) -> str:
    value = point.casefold()
    if any(
        term in value
        for term in (
            "encryption",
            "hash",
            "protocol",
            "data protection",
            "computer misuse",
        )
    ):
        return "security"
    if any(
        term in value
        for term in (
            "processor performance",
            "parallel",
            "compression",
            "search",
            "sort",
            "complexity",
        )
    ):
        return "performance"
    if any(
        term in value
        for term in ("fetch-decode", "boolean", "logic", "representation", "arithmetic")
    ):
        return "correctness"
    if any(
        term in value
        for term in ("operating system", "storage", "network", "file handling")
    ):
        return "reliability"
    if any(
        term in value
        for term in (
            "software development",
            "translator",
            "paradigm",
            "object-oriented",
        )
    ):
        return "maintainability"
    return "fitness for purpose"


def _analysis_prompt(point: str, evidence: str, index: int) -> str:
    value = point.casefold()
    if "fetch-decode-execute" in value:
        emphasis = (
            "Show how the program counter changes.",
            "Show how an operand is transferred from memory.",
            "Explain the role of the control unit in decoding the instruction.",
            "Explain when the current instruction register is updated.",
        )[(index - 1) % 4]
        return (
            "Explain how one machine-code instruction is processed during the "
            f"fetch-decode-execute cycle in {evidence}. Refer to the program counter, memory address "
            "register, memory data register, current instruction register and control unit. "
            f"{emphasis}"
        )
    if "processor components and buses" in value:
        return (
            "Explain how the address, data and control buses are used when an instruction "
            "and its operand are transferred between memory and the processor."
        )
    if "processor performance" in value or "parallel processing" in value:
        return (
            f"Explain how cache size, clock speed and the number of processor cores could "
            f"affect the performance of {evidence}. Include one reason why a higher value "
            "does not always produce a proportional improvement."
        )
    if "input, output and storage" in value:
        return (
            f"Explain why the choice of input, output and secondary-storage devices for "
            f"{evidence} must consider capacity, speed, durability and accessibility."
        )
    return f"Explain how {point} affects the technical operation of {evidence}. Use the supplied evidence."


def _processor_design(point: str) -> bool:
    return any(
        term in point.casefold()
        for term in ("processor components", "fetch-decode", "processor performance")
    )


def _programming_prompt(point: str, evidence: str) -> str:
    if _processor_design(point):
        return (
            "Develop a clearly labelled technical design showing how an input request is "
            "processed and stored. Include the processor, main memory, relevant registers, "
            "address/data/control buses, input and output, and the direction of each transfer."
        )
    return (
        f"Develop pseudocode or a clearly labelled technical design that applies {point} "
        f"to {evidence}. Include validation, exceptional-input handling and explanations "
        "of the important design decisions."
    )


def _programming_scheme(point: str, evidence: str) -> list[str]:
    if _processor_design(point):
        return [
            "The processor and main memory are identified and connected correctly.",
            "Relevant registers, such as the program counter, memory address register and memory data register, are labelled and used consistently.",
            "The address bus, data bus and control bus are labelled with technically correct roles or transfer directions.",
            "Input, processing, storage and output form a coherent transfer path.",
            "Credit an equivalent technically valid architecture or diagram.",
        ]
    return [
        "Inputs, outputs and identifiers are defined consistently.",
        "Sequence, selection and iteration or an equivalent suitable structure are correct.",
        "Boundary, invalid and exceptional inputs are handled.",
        f"The solution applies {point} to {evidence}.",
        "Award method credit for a coherent alternative design.",
    ]


def _task_operation(prompt: str) -> str:
    command = prompt.split(maxsplit=1)[0].casefold().strip(".,:;!?()[]{}")
    operations = {
        "calculate": "transform",
        "complete": "transform",
        "describe": "describe",
        "develop": "program",
        "discuss": "judge",
        "draw": "design",
        "evaluate": "judge",
        "explain": "explain",
        "state": "retrieve",
        "trace": "trace",
    }
    try:
        return operations[command]
    except KeyError as error:
        raise ValueError(f"unsupported OCR task command: {command}") from error


# The live author writes these open recall items freely. When a repeated
# topic is replaced, the offline preview still needs a concrete key.
_OPEN_RECALL = {
    "object-oriented programming": (
        "State the difference between a class and an object. Refer to both terms.",
        [
            "A class defines the attributes and methods of its instances.",
            "An object is an instance of a class with its own attribute values.",
        ],
    ),
    "file handling and validation": (
        "State two checks a program could make before accepting a file record containing a percentage score.",
        [
            "Check that the score field contains a numeric value.",
            "Check that the score lies between 0 and 100 inclusive.",
        ],
    ),
}


def _preview_questions(sections: list[GeneratedSection], rng: random.Random) -> None:
    """Choose from the same syllabus-bound stems and keys as the live author."""
    used: set[str] = set()
    for section in sections:
        option = section.options[0]
        for question in option.questions:
            context = question.authoring_context
            if subject := discussion_subject(question.prompt):
                prompt = discussion_instruction(*subject, "delayed")
                if example := delayed_record_discussion_example(
                    prompt, option.stimulus[0]
                ):
                    question.prompt = prompt
                    method, risk, alternative, test = example
                    question.mark_scheme[:3] = [
                        f"Indicative content (AO1). {method}",
                        f"Application (AO2). {risk}",
                        f"(AO3) {alternative} {test}",
                    ]
                continue
            if question.kind != "short_answer" or context.get("preserve_prompt"):
                continue
            point = context["authoring_syllabus_point"]
            marks = question.marks
            terms = RECALL_TERMS_BY_POINT.get((point, marks))
            answers: list[str] | None
            if point in _OPEN_RECALL and marks == 2:
                prompt, answers = _OPEN_RECALL[point]
            elif terms:
                # A second item on control flow should test recognition in code.
                examples = "sequence" in terms and point in used
                chosen = rng.sample(terms, marks)
                prompt = construct_recall_stem(chosen, examples=examples)
                if prompt in used:
                    chosen[-1] = next(term for term in terms if term not in chosen)
                    prompt = construct_recall_stem(chosen, examples=examples)
                answers = (
                    construct_example_points
                    if examples
                    else construct_definition_points
                )(prompt)
            elif marks == 1:
                options = algorithm_recall_options(point, question.prompt)
                prompt, answer = rng.choice(list(options.values()))
                answers = [answer]
            else:
                aspect = rng.choice(structure_aspects(point))
                prompt = structure_recall_stem(point, aspect)
                answers = structure_recall_points(prompt)
            if not answers or len(answers) != marks or prompt in used:
                raise ValueError(
                    f"{question.number}: no distinct OCR recall key for {point}"
                )
            used.update((point, prompt))
            question.prompt = prompt
            question.mark_scheme = list(answers)
            context.update(preserve_prompt=True, preserve_mark_scheme=True)


def build_paper(
    rule: PaperRule,
    syllabus: Syllabus,
    seed: int | None = None,
    *,
    mode: Literal["draft", "preview", "live"] = "draft",
) -> GeneratedPaper:
    """Retain the base draft for calibration. Only exported previews fill the author slots."""
    run_seed = seed if seed is not None else secrets.randbits(64)
    rng = random.Random(run_seed)
    topics = {topic.id: topic for topic in syllabus.topics}
    sections: list[GeneratedSection] = []
    short_tasks: list[_ShortAnswerTask] = []
    for section_index, section_rule in enumerate(rule.sections):
        topic = topics[SECTION_TOPICS[rule.id][section_index]]
        context = rng.choice(CONTEXTS)
        case_id = rng.randint(1000, 9999)
        threshold = rng.randint(18, 40)
        values = [
            threshold - rng.randint(1, 6),
            threshold,
            threshold + rng.randint(1, 8),
        ]
        values.extend(rng.randint(12, 48) for _ in range(rng.randint(0, 3)))
        rng.shuffle(values)
        trace = SumTrace(
            values=values,
            initial_total=rng.randint(2, 9),
            threshold=threshold,
            mode=(
                "add-or-subtract"
                if mode == "live" and rule.id == "paper_1" and section_rule.id == "8"
                else "add-qualifying"
            ),
        )
        chart_values = [float(value) for value in trace.values]
        option = GeneratedOption(
            id=f"Q{section_rule.id}",
            title=f"Question {section_rule.id}",
            stimulus=_stimulus(topic, context, case_id, rng, trace),
            chart_title="Array values (zero-based)",
            chart_labels=[str(index) for index in range(len(values))],
            chart_values=chart_values,
            questions=[
                _question(
                    question_rule,
                    section_rule.id,
                    question_index,
                    topic,
                    context,
                    case_id,
                    rng,
                    trace,
                    live=mode != "draft",
                )
                for question_index, question_rule in enumerate(
                    section_rule.questions, start=1
                )
            ],
        )
        if mode == "live" and rule.id == "paper_1":
            for question in option.questions:
                if question.kind == "trace":
                    # The loop operates on an array even in a processor section.
                    question.topic_id = "systems-4"
        if mode != "draft" and rule.id == "paper_1" and section_rule.id == "7":
            option.stimulus[0] = OCR_CONTACT_RECORDS_CASE
        if rule.id == "paper_2":
            for index, (question, question_rule) in enumerate(
                zip(option.questions, section_rule.questions, strict=True), start=1
            ):
                if (
                    question_rule.kind == "short_answer"
                    and calibrated_task(topic.id, section_rule.id, index) is None
                ):
                    evidence = f"the {context.removeprefix('a ').removeprefix('an ')}"
                    short_tasks.append(
                        (question, question_rule, topic, index, evidence)
                    )
        sections.append(
            GeneratedSection(
                id=section_rule.id,
                answer_options=section_rule.answer_options,
                candidate_marks=section_rule.candidate_marks,
                title=section_rule.title,
                instructions="Answer all parts of this question.",
                options=[option],
            )
        )
    _distinct_short_answer_points(short_tasks)
    if mode == "live":
        for question, *_ in short_tasks:
            if (
                question.marks == 2
                and question.authoring_context.get("authoring_syllabus_point")
                == "stacks and queues"
            ):
                question.prompt = "State 2 features of the removal order, one for a stack and one for a queue."
                question.authoring_context["authoring_requirement"] = (
                    "Ask explicitly for one fact per structure about the same operation. "
                    "Give separate credit for the stack and queue."
                )
    if mode == "preview":
        _preview_questions(sections, rng)
    paper = GeneratedPaper(
        paper_id=rule.id,
        paper_code=rule.code,
        title=rule.title,
        duration_minutes=rule.duration_minutes,
        total_marks=rule.total_marks,
        seed=run_seed,
        sections=sections,
    )
    paper = enrich_paper(paper, syllabus.topics, subject="computer science")
    for section in paper.sections:
        for option in section.options:
            for question in option.questions:
                if question.kind == "trace":
                    _allocate_trace_marks(question)
    validate_generated_paper(paper, rule, syllabus.topic_ids)
    return paper


def _trace_groups(iterations: int, marks: int) -> list[range]:
    # Reserve the last mark for output. Each other mark covers a complete
    # interval of iteration results in both the printed and structured keys.
    count = marks - 1
    if not 1 <= count <= iterations:
        raise ValueError("Trace credit must cover every iteration and the output")
    return [
        range(1 + i * iterations // count, 1 + (i + 1) * iterations // count)
        for i in range(count)
    ]


def _allocate_trace_marks(question: GeneratedQuestion) -> None:
    trace = SumTrace.model_validate(question.authoring_context["cs_input_contract"])
    size = len(trace.values)
    lines = question.mark_scheme
    groups = _trace_groups(size, question.marks)
    question.structured_mark_scheme = (
        [
            MarkSchemePoint(text=text, marks=0, credit_type="answer")
            for text in lines[:size]
        ]
        + [
            MarkSchemePoint(
                text=f"Correct totals for iterations {', '.join(map(str, group))}.",
                marks=1,
                assessment_objective="AO2",
            )
            for group in groups
        ]
        + [MarkSchemePoint(text=lines[size], marks=1, assessment_objective="AO2")]
        + [
            MarkSchemePoint(text=text, marks=0, credit_type="guidance")
            for text in lines[size + 1 :]
        ]
    )


def _stimulus(
    topic: Topic, context: str, case_id: int, rng: random.Random, trace: SumTrace
) -> list[str]:
    first = rng.choice(topic.points)
    second = rng.choice([point for point in topic.points if point != first])
    user = rng.choice(NAMES)
    size = rng.randint(120, 980)
    paragraph = (
        f"{user} is developing {context}. During its busiest interval, the system processes "
        f"{size} records. It must continue to behave predictably when data is missing, duplicated "
        f"or delayed. The design uses {first}. The team is also considering {second}."
    )
    code = trace.code()
    return [paragraph, code]


def _boolean_calculation(index: int) -> tuple[str, list[str], dict]:
    boolean_tasks = {
        2: (
            "Calculate the output Q when A = 0 and B = 1 for Q = A OR B.",
            ["Case 1 output: 1."],
        ),
        3: (
            "Calculate the output R when A = 1 and B = 0 for R = (NOT A) AND B.",
            ["NOT A = 0.", "Case 1 output: 0."],
        ),
        4: (
            "Calculate the output of Q = A XOR B for A = 0, B = 0 and for A = 1, B = 1.",
            [
                "Case 1 output: 0.",
                "Case 2 output: 0.",
            ],
        ),
    }
    if index not in boolean_tasks:
        raise ValueError(f"Unsupported Boolean calculation index {index}")
    prompt, scheme = boolean_tasks[index]
    expression, inputs = {
        2: ("A OR B", [{"A": 0, "B": 1}]),
        3: ("(NOT A) AND B", [{"A": 1, "B": 0}]),
        4: ("A XOR B", [{"A": 0, "B": 0}, {"A": 1, "B": 1}]),
    }[index]
    return (
        prompt,
        scheme,
        {
            "kind": "boolean-evaluation",
            "expression": expression,
            "inputs": inputs,
        },
    )


def _trace_content(trace: SumTrace, marks: int) -> tuple[str, list[str], dict]:
    iterations = len(trace.values)
    prompt = trace.prompt()
    totals = trace.totals()
    total = totals[-1]
    scheme = [
        f"After iteration {position}, total: {value:,}."
        for position, value in enumerate(totals, 1)
    ]
    groups = _trace_groups(iterations, marks)
    credit = "; ".join(
        f"1 mark for correct totals in iterations {','.join(map(str, group))}"
        for group in groups
    )
    scheme.extend(
        [
            f"Final output: {total:,}.",
            f"Credit: {credit}; 1 mark for the single final output. Total {marks} marks.",
            "Allow follow-through from one arithmetic error when subsequent control flow is correct.",
        ]
    )
    return (
        prompt,
        scheme,
        trace.model_dump(
            mode="json", exclude={"mode"} if trace.mode == "add-qualifying" else None
        ),
    )


def _question(
    rule: QuestionRule,
    group: str,
    index: int,
    topic: Topic,
    context: str,
    case_id: int,
    rng: random.Random,
    trace: SumTrace,
    *,
    live: bool = False,
) -> GeneratedQuestion:
    letter = chr(96 + index)
    number = f"{group}({letter})"
    point = topic.points[(index - 1) % len(topic.points)]
    evidence = f"the {context.removeprefix('a ').removeprefix('an ')}"
    focus = _technical_focus(point)
    authoring_context: dict[str, object] = (
        {"allow_additional_numeric_values": True}
        if rule.kind in {"analysis", "extended_response", "programming"}
        else {}
    )
    authoring_context["objective_subject"] = "computer science"
    structured_scheme: list[MarkSchemePoint] = []
    authoring_context["max_prompt_words"] = (
        45
        if rule.kind == "programming"
        else 65
        if rule.kind == "extended_response"
        else 55
    )
    if "fetch-decode-execute" in point.casefold():
        authoring_context.update(
            {
                "preserve_prompt": True,
                "preserve_mark_scheme": True,
            }
        )
    if rule.kind == "short_answer":
        # A short mark budget does not make an indicative draft a verified key.
        prompt, scheme, verified = _short_answer_content(
            rule,
            index,
            point,
            evidence,
            standalone=live
            and topic.id.startswith("systems-")
            and rule.assessment_objectives == {"AO1": rule.marks},
        )
        authoring_context.update(
            preserve_prompt=verified,
            preserve_mark_scheme=verified,
            authoring_syllabus_point=point,
        )
    elif rule.kind == "analysis":
        prompt = _analysis_prompt(point, evidence, index)
        scheme = [
            f"Accurate knowledge of {point}.",
            "A linked technical chain from design choice to system behaviour.",
            f"Application to the constraints and data for {evidence}.",
            "Credit a correct trace, calculation, diagram or equivalent reasoning.",
        ]
    elif rule.kind in {"calculation", "trace"}:
        if rule.kind == "trace":
            prompt, scheme, source = _trace_content(trace, rule.marks)
        elif topic.id == "systems-5":
            prompt, scheme, source = _boolean_calculation(index)
        else:
            prompt, scheme, source = _representation_calculation(
                index, marks=rule.marks, rng=rng
            )
        authoring_context.update(
            preserve_prompt=True, preserve_mark_scheme=True, cs_input_contract=source
        )
    elif rule.kind == "diagram":
        prompt = (
            f"Draw a clearly labelled logic or data-structure diagram that applies {point} "
            f"to {evidence}, with particular reference to {focus}. Show inputs, processing "
            "relationships and output."
        )
        scheme = [
            "Inputs and output are labelled.",
            f"The diagram implements {point} correctly.",
            "Connections, direction or Boolean operators are unambiguous.",
            f"The result is applied to the requirements of {evidence}.",
        ]
    elif live and (group, index, topic.id, rule.kind) in {
        ("2", 6, "systems-1", "table"),
        ("3", 1, "systems-2", "table"),
    }:
        prompt = (
            OCR_PROCESSOR_TABLE_PROMPT if group == "2" else OCR_SOFTWARE_TABLE_PROMPT
        )
        analysis = ANALYSIS_TASKS[prompt]
        scheme = list(analysis.points)
        structured_scheme = [
            MarkSchemePoint(text=text, marks=1, assessment_objective=objective)
            for text, objective in zip(scheme, analysis.credit_objectives, strict=True)
        ]
        authoring_context.update(preserve_prompt=True, preserve_mark_scheme=True)
    elif rule.kind == "table":
        comparison = topic.points[index % len(topic.points)]
        prompt = (
            f"Complete a comparison table for {point} and {comparison} in the context of "
            f"{evidence}. Include operation, one benefit, one limitation concerning {focus} "
            "and a scenario-specific use."
        )
        scheme = [
            f"Accurate operation of {point}.",
            f"Accurate operation of {comparison}.",
            "A technically valid benefit and limitation.",
            f"A valid use linked to the constraints of {evidence}.",
            "Award one mark per distinct correct table entry up to the maximum.",
        ]
    elif rule.kind == "programming":
        prompt = _programming_prompt(point, evidence)
        scheme = _programming_scheme(point, evidence)
        if live and _processor_design(point):
            prompt = OCR_PROCESSOR_DESIGN_PROMPT
            scheme = [
                *ANALYSIS_TASKS[prompt].points,
                "Credit an equivalent valid register-transfer trace with all required directions.",
            ]
            authoring_context.update(preserve_prompt=True, preserve_mark_scheme=True)
    elif rule.kind == "extended_response":
        if live and topic.id == "systems-6" and group == "7":
            prompt = OCR_CONTACT_RECORDS_STEM
            scheme = contact_discussion_levels()
            authoring_context.update(preserve_prompt=True, preserve_mark_scheme=True)
        else:
            prompt = (
                f"Discuss the consequences of using {point} in {evidence}, focusing on {focus}. "
                "Consider technical operation, users, risks, alternatives and the evidence "
                "needed before deployment."
            )
            scheme = (
                record_discussion_levels(rule.marks, point, evidence, focus)
                if live
                else _levels(rule.marks, topic, point, evidence)
            )
    else:
        raise ValueError(f"unsupported OCR H446 question kind: {rule.kind}")
    calibrated = calibrated_task(topic.id, group, index)
    if calibrated:
        prompt, scheme = calibrated
        if live:
            revised = {
                OCR_BUS_WIDTH_DRAFT: OCR_BUS_WIDTH_PROMPT,
                OCR_CIRCULAR_QUEUE_DRAFT: OCR_CIRCULAR_QUEUE_PROMPT,
                OCR_SHORT_CIRCUIT_DRAFT: OCR_SHORT_CIRCUIT_PROMPT,
            }
            if prompt in revised:
                prompt = revised[prompt]
                scheme = list(ANALYSIS_TASKS[prompt].points)
        authoring_context.update(
            {"preserve_prompt": True, "preserve_mark_scheme": True}
        )
    task_operation = (
        "analyse"
        if rule.kind == "analysis" and rule.assessment_objectives.get("AO2", 0) > 0
        else _task_operation(prompt)
    )
    authoring_context["task_operation"] = task_operation
    return GeneratedQuestion(
        rule_id=rule.id,
        number=number,
        marks=rule.marks,
        kind=rule.kind,
        command_word=rule.command_word,
        assessment_objectives=dict(rule.assessment_objectives),
        expected_minutes=rule.expected_minutes,
        topic_id=topic.id,
        prompt=prompt,
        mark_scheme=scheme,
        structured_mark_scheme=structured_scheme,
        authoring_context=authoring_context,
    )


def _representation_calculation(
    index: int,
    *,
    marks: int,
    rng: random.Random,
) -> tuple[str, list[str], dict]:
    if index == 1:
        value = rng.randint(18, 238)
        return (
            f"Calculate the hexadecimal representation of the denary value {value}.",
            [f"Hexadecimal: {value:02X}."],
            {"kind": "denary-hex", "value": value},
        )
    if index == 3:
        width = rng.choice([64, 128, 256])
        height = rng.choice([32, 64, 128])
        depth = rng.choice([4, 8])
        bits = width * height * depth
        source = {
            "kind": "bitmap-bytes",
            "width": width,
            "height": height,
            "depth": depth,
        }
        prompt = ocr_media_size_stem(source)
        assert prompt is not None
        return (
            prompt,
            [
                f"Method: {width} × {height} × {depth} = {bits} bits.",
                f"File size: {bits // 8:,} bytes.",
            ],
            source,
        )
    if index == 4:
        sample_rate = rng.choice([8_000, 12_000])
        sample_depth = rng.choice([8, 16])
        duration = rng.choice([2, 3])
        size = sample_rate * sample_depth * duration // 8
        source = {
            "kind": "sound-bytes",
            "sample_rate": sample_rate,
            "sample_depth": sample_depth,
            "duration": duration,
            "channels": 1,
        }
        prompt = ocr_media_size_stem(source)
        assert prompt is not None
        return (
            prompt,
            [
                f"Method: {sample_rate} × {sample_depth} × {duration} bits.",
                "Divide the result by 8 to convert bits to bytes.",
                f"File size: {size:,} bytes.",
            ],
            source,
        )
    if index == 5:
        # One high bit is set, so overflow depends on the carry from the lower bits.
        left = rng.randint(40, 90)
        right = rng.randint(165, 215)
        carry, result = divmod(left + right, 256)
        source = {"kind": "unsigned-sum", "left": left, "right": right}
        prompt = ocr_binary_representation_stem(source)
        assert prompt is not None
        return (
            prompt,
            [
                f"Method: align {left:08b} and {right:08b} by place value.",
                "Add corresponding bits from right to left, carrying where required.",
                f"8-bit result: {result:08b}.",
                "Overflow: yes." if carry else "Overflow: no.",
                "The unsigned sum exceeds 255."
                if carry
                else "The unsigned sum is no greater than 255.",
            ],
            source,
        )
    if index == 6:
        source = {
            "kind": "floating-encode",
            "value": "6.5",
            "mantissa_bits": 5,
            "exponent_bits": 3,
        }
        prompt = ocr_binary_representation_stem(source)
        assert prompt is not None
        return (
            prompt,
            [
                "6.5 is 110.1 in binary, which normalises to 0.1101 × 2³.",
                "Mantissa 01101 and exponent 011.",
                "Floating representation: 01101011.",
            ],
            source,
        )
    raise ValueError(f"unsupported representation calculation {index} ({marks} marks)")


def _levels(marks: int, topic: Topic, point: str, evidence: str) -> list[str]:
    if marks == 12:
        bands = [
            "Level 3 (9–12): thorough technical knowledge, sustained contextual reasoning, balanced discussion and a supported conclusion.",
            "Level 2 (5–8): relevant technical knowledge and developed reasoning, though balance or context may be uneven.",
            "Level 1 (1–4): isolated relevant facts or assertions with limited development or application.",
        ]
    else:
        bands = [
            f"Level 3 ({marks - 2}–{marks}): accurate, developed and contextual reasoning with a supported conclusion.",
            f"Level 2 (4–{marks - 3}): some linked technical reasoning and relevant application, but limited balance.",
            "Level 1 (1–3): isolated correct points or unsupported assertions.",
        ]
    return [
        f"Indicative content: {topic.title}; {point}; application to {evidence}.",
        "Consider correctness, performance, security, maintainability, users and realistic alternatives where relevant.",
        *bands,
        "Level 0 (0): no creditworthy material.",
    ]
