# Build seeded AQA Computer Science paper content and its marking guidance.

from __future__ import annotations

import random
import secrets
from itertools import pairwise

from Backend.Core.subjects.aqa_cpu_derivation import AQA_STORE_STEM, AQA_STORE_TASK
from Backend.Core.subjects.aqa_paper_one_skeleton import paper_one_supporting_lines
from Backend.Core.subjects.aqa_sql_derivation import PAPER2_SELECT_CREDIT
from Backend.Core.subjects.computer_science_contracts import (
    AQA_PAPER_ONE_ALGORITHMS_STEM,
    AQA_PARITY_STEMS,
    PAPER_TRACE_INSTRUCTIONS,
    aqa_algorithm_task,
    aqa_parity_table,
)
from Backend.Core.subjects.sql_contracts import (
    SQLSampleTableContract,
    SQLSelectIntent,
    render_sql_intent_prompt,
    render_sql_schema,
)
from cspapergen.models import (
    MarkingGuidance,
    Paper1Context,
    PaperBlueprint,
    Question,
    QuestionPart,
    Stimulus,
    Syllabus,
)
from cspapergen.objective_calibration import calibrate_blueprint
from cspapergen.question_bank import (
    QUESTION_STYLES,
    ao_for_marks,
    build_question,
)

QUESTION_TOTALS = [8, 8, 8, 3, 3, 12, 10, 12, 7, 4, 6, 9, 4, 6]
PAPER2_QUESTION_PLAN = [
    ("software_classification", (2, 2, 4)),
    ("sound_sampling", (2, 2, 2, 2)),
    ("bitmap_storage", (6, 2)),
    ("legal_issues_short", (3,)),
    ("client_server_short", (3,)),
    ("sql_normalisation", (1, 1, 2, 6, 2)),
    ("stored_program", (2, 6, 1, 1)),
    ("ipv4_extended", (12,)),
    ("truth_table_completion", (4, 2, 1)),
    ("compression_short", (2, 2)),
    ("fibonacci_recursion", (1, 1, 2, 2)),
    ("floating_point", (1, 1, 1, 2, 3, 1)),
    ("boolean_simplification", (4,)),
    ("assembly_program", (6,)),
]

Paper2Standardisation = tuple[tuple[str, ...], tuple[str, ...]]

# These notes play the same role as question-specific standardisation guidance in
# an awarding-body mark scheme.  Attach them here, after the
# Paper 2 repartitioning step, because the source question-bank items can be used
# with different part structures and mark totals elsewhere in the application.
PAPER2_STANDARDISATION: dict[str, tuple[Paper2Standardisation, ...]] = {
    "software_classification": (
        (
            (
                "Award one mark independently for each correctly identified blank. For Blank 1, accept application software or the category label ‘applications’. For Blank 2, accept utility software.",
                "If only one blank is correct, award one mark. A named product does not earn a mark. Answer order is immaterial only when each blank number is explicitly identified.",
            ),
            (
                "Do not accept system software for the user-task examples or a named package where the question asks for a category.",
            ),
        ),
        (
            (
                "Award 1 mark for one correct purpose. Award 2 marks for contrasting both purposes: utilities maintain or configure the system, while applications help a user complete a task.",
                "Alternatively, accept a paired example if the two functions make the contrast clear. This is another way to show the same difference, not an extra requirement.",
            ),
            (
                "Cap at 1 mark if the response gives correct descriptions without establishing the difference. Do not credit product names alone.",
            ),
        ),
        (
            (
                "Award one mark per explained effect on hardware control, development effort and portability. Each must link the contrast to abstraction.",
                "Award one further mark for explaining why a logic error can survive translation in both languages. Accept equivalent reasoning.",
            ),
            (
                "Do not credit isolated descriptions, repeated comparisons or a claim that every high-level program is slower.",
            ),
        ),
    ),
    "sound_sampling": (
        (
            (
                "Award 1 mark for a correct bit calculation and conversion to MiB, including as one expression. Award 1 mark for the correct MiB result rounded to two decimal places.",
                "An arithmetic slip loses the answer mark but not a demonstrated correct method. An unrounded result earns method credit only.",
            ),
            (
                "Do not accept MB in place of MiB unless the candidate explicitly converts using 1024 squared and merely mislabels the final unit.",
            ),
        ),
        (
            (
                "Accept 36 kHz or 36 000 Hz; the numerical answer and the twice-the-highest-frequency justification are separately creditworthy.",
                "A higher rate may accompany the correct minimum but cannot replace it. Award the numerical mark only for the stated minimum of 36 kHz or its equivalent.",
            ),
            (
                "Do not accept 18 kHz, or a bare 36 with no unit where its scale is ambiguous.",
            ),
        ),
        (
            (
                "Accept a clearly described false lower-frequency signal, frequency folding, or two different analogue signals producing the same samples.",
                "Accept the term aliasing only when accompanied by a consequence for reconstruction or the represented waveform.",
            ),
            (
                "Do not credit only 'lower quality', 'distortion' or 'data is lost' without explaining the sampling effect.",
            ),
        ),
        (
            (
                "Award 1 mark for any two distinct explained effects and 2 marks for all four. For example, explaining both fidelity effects without discussing storage earns 1 mark.",
                "Accept bit depth for sample resolution and amplitude levels or quantisation levels for the representable values.",
            ),
            (
                "Do not credit a higher sampling rate as creating more amplitude levels or a higher resolution as taking samples more often.",
            ),
        ),
    ),
    "bitmap_storage": (
        (
            (
                "Award each method mark shown by a combined expression, even without intermediate totals. Require the final answer in MiB.",
                "Award subsequent method marks after one numerical slip when the candidate carries their value forward consistently and states MiB.",
            ),
            (
                "Do not use a 1000-based megabyte conversion for a mebibyte answer, and do not omit the bits-to-bytes division.",
            ),
        ),
        (
            (
                "Award one mark for each explained effect: a wider range of representable colours and a larger uncompressed file size.",
                "Accept improved colour accuracy or reduced banding if linked to more representable colours.",
            ),
            (
                "Do not credit increased spatial resolution, pixel count or image dimensions because those properties are held constant.",
            ),
        ),
    ),
    "legal_issues_short": (
        (
            (
                "Credit distinct developed reasons about technological change, cross-border jurisdiction, attribution of responsibility, evidence or enforceability.",
                "Accept a relevant contemporary example when it explains why a particular legal definition or enforcement action becomes difficult.",
            ),
            (
                "Do not award a list of named laws or a generic statement that technology is complicated without a linked legal difficulty.",
            ),
        ),
    ),
    "client_server_short": (
        (
            (
                "Credit centrally managed authentication, permissions, backups or shared files when the benefit is applied to the organisation in the stem.",
                "For each application mark require a contrast with peer-to-peer management of the same task. Accept equivalent comparisons.",
            ),
            (
                "Do not credit 'faster', 'more secure' or 'more reliable' unless the answer explains which central server feature produces that outcome.",
            ),
        ),
    ),
    # SQL standardisation is built from the selected contract in _paper2_sql_task.
    "stored_program": (
        (
            (
                "Accept equivalent wording for machine-code instructions in main memory and their sequential fetch and execution by the processor.",
                "For both marks, include storage and execution in either order; award one mark for either correct point alone.",
            ),
            (
                "Do not accept only that programs are saved on secondary storage or that the processor itself permanently stores every instruction.",
            ),
        ),
        (
            (
                "Award bus marks only where the address bus carries an address, the data bus carries the instruction, and the control bus carries a read signal.",
                "Accept MDR or MBR, and accept PC increment before or after transfer to MAR when the sequence remains logically consistent.",
            ),
            (
                "Do not interchange MAR with MDR, or claim that the program counter contains the instruction currently being decoded.",
            ),
        ),
        (
            (
                "Accept the current instruction, the instruction being decoded, or the instruction presently being executed as equivalent descriptions.",
            ),
            (
                "Do not accept the address of the next instruction; that is the role of the program counter.",
            ),
        ),
        (
            (
                "Accept reprogrammability, loading a different instruction sequence, or treating instructions as data, with no hardware rewiring required.",
            ),
            (
                "Do not credit only 'it is faster' or 'it stores programs' without explaining the resulting benefit.",
            ),
        ),
    ),
    "ipv4_extended": (
        (
            (
                "For each named approach, award 1 mark for its purpose and 1 mark independently for an operating mechanism. Accept equivalent technical explanations.",
                "Two purposes or two mechanisms alone earn at most 1 mark for that approach.",
            ),
            (
                "Do not credit a bare product name or an unsupported claim of security.",
                "Do not treat network address translation as packet filtering or as a firewall.",
            ),
        ),
    ),
    "truth_table_completion": (
        (
            (
                "Award one mark for each correct output row; a copied input value in the output column is not sufficient working.",
                "If a candidate evaluates an unprinted intermediate column, use it to apply positive marking to the final output where possible.",
            ),
            (
                "Do not infer a correct row from an altered input combination; mark only the output for the supplied row.",
            ),
        ),
        (
            (
                "Accept any one complete A, B and C combination whose output is 1; allocate the two marks according to the published split.",
                "The values may be written as a binary triple if their variable order is clear.",
            ),
            ("Do not combine A and B from one valid row with C from another row.",),
        ),
        (
            (
                "Accept systematic coverage of inputs, comparison with an expected result, or isolation of the input that exposes a circuit fault.",
            ),
            (
                "Do not credit only that a truth table 'shows whether it works' without identifying what is checked.",
            ),
        ),
    ),
    "compression_short": (
        (
            (
                "Accept reduced storage, shorter transfer time, lower bandwidth use or lower transmission cost as distinct reasons where appropriate.",
                "Two marks require two consequences rather than two phrasings of the same storage saving.",
            ),
            (
                "Do not credit improved data quality, greater security or automatic removal of redundant records.",
            ),
        ),
        (
            (
                "Accept exact reconstruction or no permanently discarded source data, followed by a consequence specific to the named data in the stem.",
                "For executable data, the consequence must concern unchanged instructions or correct execution; for records, it must concern exact values or auditability.",
            ),
            (
                "Do not credit a generic statement that lossless is 'better quality' without explaining why exact recovery matters here.",
            ),
        ),
    ),
    "fibonacci_recursion": (
        (
            (
                "Accept the empty-list pattern, the [] clause, or the expression returning 0 as the base case.",
            ),
            (
                "Do not accept x:xs or the recursive call, which belongs to the recursive case.",
            ),
        ),
        (
            (
                "Accept 8 with or without a shown expansion; zero and the negative value contribute nothing to the total.",
            ),
            (
                "Do not accept 6 from summing every list member or 10 from treating the negative value as positive.",
            ),
        ),
        (
            (
                "Accept head and tail terminology for x and xs when the answer explains how the matching clause selects the recursive definition.",
                "Award one mark for distinguishing the base and recursive patterns and one for explaining how the match selects a result or recursive expression. Examples such as list processing or factorial are optional.",
            ),
            (
                "Do not credit only that the function calls itself; the role of the two patterns is required.",
            ),
        ),
        (
            (
                "Accept referential transparency expressed as the same immutable input giving the same output with no externally visible state change.",
                "Credit absence of file, global-variable or input/output side effects as a valid development.",
            ),
            (
                "Do not claim that every recursive function is pure; purity depends on its data dependencies and side effects.",
            ),
        ),
    ),
    "floating_point": (
        (
            (
                "Accept the named direction only; judge it from the signed exponent rather than the mantissa sign.",
            ),
            (
                "Do not reverse the movement by describing movement of digits instead of movement of the binary point.",
            ),
        ),
        (
            (
                "Accept 'normalised' with the first-two-bits-differ test, namely 01 for a positive fraction or 10 for a negative fraction.",
            ),
            (
                "Do not accept that normalisation merely means there are no leading zeroes in the printed bit pattern.",
            ),
        ),
        (
            (
                "Accept increased precision, smaller representable steps or reduced quantisation error as the effect of the extra mantissa bits.",
            ),
            (
                "Do not credit increased range because the exponent field is explicitly unchanged.",
            ),
        ),
        (
            (
                "Credit wider exponent/magnitude range separately from the loss of mantissa precision; one mark for each side of the trade-off.",
                "Accept increased rounding or quantisation error as the consequence of fewer mantissa bits.",
            ),
            (
                "Do not claim that more exponent bits increase precision or that fewer mantissa bits reduce the range.",
            ),
        ),
        (
            (
                "Award separate marks for the signed mantissa, signed exponent, and correctly scaled denary result. Accept equivalent exact fractions or decimals.",
            ),
            (
                "Do not read either field as unsigned, place the binary point before the sign bit, or award the final-result mark for an unscaled mantissa.",
            ),
        ),
        (
            (
                "Accept underflow; accept underflow error, but no explanation is required for the single mark.",
            ),
            (
                "Do not accept overflow, truncation or rounding error for a non-zero magnitude too close to zero.",
            ),
        ),
    ),
    "boolean_simplification": (
        (
            (
                "Accept any sequence of named or visibly correct Boolean identities provided every intermediate expression is equivalent and the final form is minimal.",
                "Use the symbols ·, +, overbar, ⊕, ⊼ and ⊽ consistently with the operation being shown; accept conventional prime notation for NOT.",
            ),
            (
                "Do not credit an arithmetic cancellation rule, an unexplained final answer after invalid working, or words used in place of the required Boolean expression.",
            ),
        ),
    ),
    "assembly_program": (
        (
            (
                "Credit purpose, application to the supplied immediate value, stored result and implementation as separate marking dimensions.",
                "Accept floor(log2(n)) + 1 as the bit length for the positive input, or a correct iteration trace showing the same count.",
                "Accept division by two only when the answer respects unsigned, zero-fill logical shifting and integer bit behaviour.",
            ),
            (
                "Do not describe the loop as counting set bits: R0 increments for every shift, including when the discarded least-significant bit is zero.",
                "Do not treat # as an address or [100] as the literal value 100; those meanings are stated explicitly in the question.",
            ),
        ),
    ),
}


def build_paper2_blueprint(
    syllabus: Syllabus, seed: int | None = None
) -> PaperBlueprint:
    run_seed = seed if seed is not None else secrets.randbits(64)
    rng = random.Random(run_seed)
    examples = random.Random(f"aqa-7517/2-examples:{run_seed}")
    styles = {style.id: style for style in QUESTION_STYLES}
    questions = [
        _repartition_paper2_question(
            build_question(styles[style_id], index, sum(part_marks), rng),
            part_marks,
            examples,
        )
        for index, (style_id, part_marks) in enumerate(
            PAPER2_QUESTION_PLAN,
            start=1,
        )
    ]

    return calibrate_blueprint(PaperBlueprint(seed=run_seed, questions=questions))


TOPIC_QUESTION_BANK_PLANS: dict[str, tuple[tuple[str, int], ...]] = {
    "4.2": (
        ("data_structures_stack_queue", 6),
        ("data_structures_hash", 6),
        ("data_structures_tree", 6),
        ("data_structures_graph", 6),
        ("data_structures_choice", 6),
    ),
    "4.10": (
        ("sql_normalisation", 12),
        ("erd_keys", 8),
        ("database_extended", 10),
    ),
    "4.12": (
        ("functional_programming", 8),
        ("functional_recursion", 8),
        ("functional_type_short", 4),
        ("functional_extended", 10),
    ),
}


def build_topic_question_bank(
    syllabus: Syllabus,
    *,
    topic_id: str,
    seed: int | None = None,
) -> PaperBlueprint:
    try:
        plan = TOPIC_QUESTION_BANK_PLANS[topic_id]
    except KeyError as error:
        raise ValueError(
            f"No question bank is available for topic {topic_id}"
        ) from error
    topic = syllabus.get_topic(topic_id)
    run_seed = seed if seed is not None else secrets.randbits(64)
    rng = random.Random(run_seed)
    from cspapergen.topic_bank import build_reference_bank_questions

    questions = build_reference_bank_questions(topic_id, rng)
    if (
        tuple((question.style_id, question.total_marks) for question in questions)
        != plan
    ):
        raise ValueError("Reviewed topic-bank tasks do not match the declared plan")
    return calibrate_blueprint(
        PaperBlueprint(
            assessment_kind="question-bank",
            focus_topic_id=topic_id,
            paper_code="7517/QB",
            title=f"A-level COMPUTER SCIENCE {topic.title} Question Bank",
            paper_number="QB",
            delivery_mode="written",
            session="Practice",
            duration_minutes=45,
            total_marks=sum(question.total_marks for question in questions),
            seed=run_seed,
            questions=questions,
        )
    )


def _repartition_paper2_question(
    question: Question,
    target_marks: tuple[int, ...],
    rng: random.Random,
) -> Question:
    if question.style_id == "sql_normalisation":
        return _paper2_sql_task(question, target_marks, rng)
    source = question.parts
    desired_count = len(target_marks)
    try:
        standardisation = PAPER2_STANDARDISATION[question.style_id]
    except KeyError as error:
        raise ValueError(
            f"Paper 2 standardisation is missing for {question.style_id}"
        ) from error
    if len(standardisation) != desired_count:
        raise ValueError(
            f"Paper 2 standardisation for {question.style_id} has "
            f"{len(standardisation)} parts; expected {desired_count}"
        )
    if len(source) != desired_count:
        raise ValueError(
            f"Paper 2 source for {question.style_id} has {len(source)} parts; "
            f"expected {desired_count}"
        )
    rebuilt: list[QuestionPart] = []
    for index, (part, marks) in enumerate(zip(source, target_marks, strict=True)):
        prompt = part.prompt
        points = list(part.marking.points)
        accept, reject = standardisation[index]
        if question.style_id == "stored_program" and index == 2:
            # Keep the original current-instruction-register task as one choice.
            register = rng.choice((None, *_REGISTER_QUESTIONS))
            if register is not None:
                point, alternative, misconception = _REGISTER_QUESTIONS[register]
                prompt = f"State the role of the {register}."
                points, accept, reject = [point], (alternative,), (misconception,)
        guidance = part.marking.model_copy(
            update={
                "ao": ao_for_marks(marks),
                "points": points,
                "accept": list(accept),
                "reject": list(reject),
            }
        )
        rebuilt.append(
            part.model_copy(
                update={
                    "label": str(index + 1),
                    "marks": marks,
                    "prompt": prompt,
                    "answer_lines": max(part.answer_lines, marks + 2),
                    "marking": guidance,
                }
            )
        )
    if question.style_id == "stored_program" and rng.choice((True, False)):
        question = question.model_copy(update={"stem": AQA_STORE_STEM})
        cycle = rebuilt[1]
        cycle.prompt = AQA_STORE_TASK
        cycle.marking.points = [
            "The program counter supplies the instruction address to the memory address register;",
            "The address bus carries the address and the control bus carries a read signal;",
            "The instruction travels over the data bus via the memory data register to the current instruction register;",
            "The program counter advances and the control unit decodes the store instruction;",
            "The memory address register receives the destination address and the memory data register receives the accumulator value;",
            "A write signal causes the value on the data bus to be stored at the address on the address bus;",
        ]
        cycle.marking.accept = [
            "Accept MAR, MDR or MBR, CIR and PC. Allow the PC to advance at any appropriate point during fetch.",
        ]
        cycle.marking.reject = [
            "Do not credit reading the operand instead of writing the accumulator to memory.",
        ]
    if question.style_id == "ipv4_extended":
        rebuilt[0].prompt = (
            "Explain the purpose and one operating mechanism of each of these six "
            "approaches: private addressing, network address translation (NAT), "
            "DHCP, IPv6, subnetting and firewalls."
        )
        rebuilt[0].marking.points = [
            "Private addresses identify devices inside a private network.",
            "They are not globally routed, so separate networks may reuse them.",
            "NAT permits private hosts to communicate using a public address.",
            "It maintains translation mappings to route returning traffic.",
            "DHCP automatically supplies host configuration.",
            "Leases allocate addresses for a controlled period and permit reuse.",
            "IPv6 provides a much larger address space.",
            "Its 128-bit addresses reduce reliance on sharing scarce IPv4 addresses.",
            "Subnetting divides an address space into smaller networks.",
            "A prefix distinguishes network and host portions for routing.",
            "A firewall enforces a network traffic policy.",
            "Rules accept or reject traffic using fields such as address, port or connection state.",
        ]
        rebuilt[0].marking.levels = []
    if question.style_id == "fibonacci_recursion":
        rebuilt[
            2
        ].prompt = "Explain how pattern matching can control recursion in functional programming."
        rebuilt[2].marking.points = [
            "Separate patterns distinguish a base case from a recursive case;",
            "The matching pattern selects the corresponding result or recursive expression;",
        ]
    return question.model_copy(update={"parts": rebuilt})


_REGISTER_QUESTIONS = {
    "accumulator": (
        "It holds intermediate results from arithmetic or logic operations;",
        "Accept the register holding the result of an ALU calculation.",
        "Do not accept a generic reference to storing data.",
    ),
    "status register": (
        "It holds flags indicating the result of processor operations;",
        "Accept a specific flag and its meaning, such as a zero flag set when the result is zero.",
        "Do not confuse condition flags with a count of the instructions executed.",
    ),
    "program counter": (
        "It holds the address of the next instruction to be fetched;",
        "Accept the location in memory from which the next instruction will be read.",
        "Do not credit a count of the instructions already executed.",
    ),
    "memory address register": (
        "It holds the address of the memory location being read from or written to;",
        "Accept the memory address for the current transfer.",
        "Do not credit the contents of the addressed location.",
    ),
    "memory data register": (
        "It holds the data or instruction being transferred to or from memory;",
        "Accept a temporary buffer for values read from or written to main memory.",
        "Do not credit the address used for a memory transfer.",
    ),
}


# Six marks for the compound query; finite row analysis replaces two writes.
def _paper2_sql_task(
    question: Question, target_marks: tuple[int, ...], rng: random.Random
) -> Question:
    if question.stimulus is None:
        raise ValueError("Paper 2 SQL requires a printed schema")
    stimulus = question.stimulus.model_copy(deep=True)
    if stimulus.sql_contract is None:
        raise ValueError("Paper 2 SQL requires a source contract")
    member, other, removed = rng.sample(range(1000, 1900), 3)
    session, distractor = rng.sample(range(10, 100), 2)
    first, second = sorted((session, distractor))
    # One row satisfies both delete predicates. Separate distractors satisfy
    # only one, so ignoring either condition leads to the wrong answer.
    rows: list[list[int | str | bool]] = [
        [member, first, False],
        [member, second, False],
        [other, session, False],
        [other, distractor, True],
        [removed, session, True],
    ]
    rng.shuffle(rows)
    intents = dict(stimulus.sql_contract.intents)
    select = intents.get("2")
    if not isinstance(select, SQLSelectIntent):
        raise ValueError("Paper 2 requires a grouped SELECT task")
    intents["2"] = select.model_copy(update={"require_analysis": True})
    sql_contract = stimulus.sql_contract.model_copy(
        update={
            "intents": intents,
            "source_id": "aqa-7517-fitness-centre-paper2-source-v1",
            "sample_tables": [
                SQLSampleTableContract(
                    table="BOOKING",
                    columns=["MemberID", "SessionID", "Attended"],
                    rows=rows,
                )
            ],
        }
    )
    stimulus = stimulus.model_copy(
        update={
            "sql_contract": sql_contract,
            "code": render_sql_schema(sql_contract),
        }
    )
    prompts = [
        "Identify the error in this SQL condition: Email = NULL.",
        f"Identify the booking removed by DELETE FROM BOOKING WHERE SessionID = {session} AND Attended = TRUE. Give its (MemberID, SessionID) pair.",
        question.parts[2].prompt,
        render_sql_intent_prompt(intents["2"]),
        f"Identify both bookings affected by UPDATE BOOKING SET Attended = TRUE WHERE MemberID = {member}. Give each (MemberID, SessionID) pair in ascending SessionID order.",
    ]
    points = [
        ["The error is using equality to test for NULL."],
        [f"Removed booking: ({removed}, {session})."],
        list(question.parts[2].marking.points),
        list(PAPER2_SELECT_CREDIT),
        [
            f"First affected booking: ({member}, {first}).",
            f"Second affected booking: ({member}, {second}).",
        ],
    ]
    parts = [
        QuestionPart(
            label=str(i + 1),
            prompt=prompt,
            marks=marks,
            answer_lines=14 if marks == 6 else 4,
            marking=MarkingGuidance(ao="pending", points=points[i]),
            sql_intent_id={3: "2", 2: "3"}.get(i, ""),
        )
        for i, (prompt, marks) in enumerate(zip(prompts, target_marks, strict=True))
    ]
    parts[0].marking.accept = [
        "Identifying the misuse of equality earns the mark. No correction is required. Accept Email IS NULL as an implicit identification."
    ]
    parts[2].marking.accept = list(question.parts[2].marking.accept)
    parts[3].marking.accept = [
        "Accept an equivalent equi-join, valid aliases and COUNT of a non-null booking field.",
        "Award one mark per distinct justification in the notes. SQL clauses alone earn no AO2 marks.",
        "Award each AO3 mark independently for the complete corresponding SQL requirement. Accept equivalent syntax.",
        "Worked exemplar (non-additive): SELECT S.Activity, COUNT(*) FROM SESSION AS S JOIN BOOKING AS B ON S.SessionID = B.SessionID GROUP BY S.Activity HAVING COUNT(*) >= 5 ORDER BY COUNT(*) DESC;",
    ]

    def booking_pair(member_id: int, session_id: int) -> list[str]:
        pair = f"{member_id},{session_id}"
        return [f"({pair})", pair]

    parts[4].set_closed_answers(
        {
            "first-booking": booking_pair(member, first),
            "second-booking": booking_pair(member, second),
        }
    )
    parts[1].set_closed_answers({"removed-booking": booking_pair(removed, session)})
    a, b, c = sorted((member, other, removed))
    return question.model_copy(
        update={
            "stimulus": stimulus,
            "parts": parts,
            "stem": question.stem
            + f" Members {a}, {b} and {c} and sessions {first} and {second} already exist; MemberID 1900 is not yet used. Each SQL statement runs independently on the original supplied rows.",
        }
    )


def build_paper1_blueprint(
    syllabus: Syllabus,
    seed: int | None = None,
) -> tuple[PaperBlueprint, Paper1Context]:
    run_seed = seed if seed is not None else secrets.randbits(64)
    rng = random.Random(run_seed)
    context = _build_paper1_context(rng)
    questions = _build_paper1_questions(context, rng)
    # June 2024 allocated 37/13/11/39, June 2025 allocated 25/13/23/39.
    # Move whole theory tasks, never scale the credit for an unchanged task.
    if run_seed % 4 in (1, 2):
        questions[1], questions[5] = questions[5], questions[1]
        questions[1].number, questions[5].number = 2, 6
    blueprint = PaperBlueprint(
        paper_code="7517/1",
        title="A-level COMPUTER SCIENCE Paper 1",
        program_record_name=context.record_name,
        paper_number="1",
        delivery_mode="on-screen",
        session="Afternoon",
        materials=[
            "a computer with Python 3",
            "the Electronic Answer Document",
            "the supplied Skeleton Program",
            "the supplied Preliminary Material and data file",
        ],
        seed=run_seed,
        questions=questions,
    )
    return calibrate_blueprint(blueprint), context


def _build_paper1_context(rng: random.Random) -> Paper1Context:
    scenarios = [
        (
            "Habitat Survey Manager",
            "Field teams record species observations at monitored habitats.",
            "Observation",
            ["WOODLAND", "WETLAND", "GRASSLAND"],
        ),
        (
            "Community Library Tracker",
            "Volunteers record loans and reading activity for community libraries.",
            "LoanRecord",
            ["FICTION", "SCIENCE", "HISTORY"],
        ),
        (
            "Renewable Energy Monitor",
            "Technicians record output readings from local renewable-energy sites.",
            "SiteReading",
            ["SOLAR", "WIND", "HYDRO"],
        ),
        (
            "Youth Sports League",
            "Officials record results and fair-play points for local teams.",
            "MatchRecord",
            ["JUNIOR", "INTERMEDIATE", "SENIOR"],
        ),
    ]
    title, summary, record_name, categories = rng.choice(scenarios)
    rng.shuffle(categories)
    command_names = ["ADD", "REPORT", "BEST", "QUIT"]
    threshold = rng.choice([40, 50, 60, 75])
    multiplier = rng.choice([2, 3, 4])
    data_rows = []
    identifiers: set[int] = set()
    for _ in range(8):
        identifier = rng.randint(100, 999)
        # Keep the existing seeded sequence for datasets that already satisfy
        # the unique-key contract. Resolve collisions without drawing new rows.
        while identifier in identifiers:
            identifier = 100 if identifier == 999 else identifier + 1
        identifiers.add(identifier)
        data_rows.append(f"{identifier},{rng.choice(categories)},{rng.randint(12, 95)}")
    program = f"""from dataclasses import dataclass
from pathlib import Path
from random import Random
from time import perf_counter as timer


# Section B. These supplied algorithms sort their argument in place.
def make_data(n):
    values = list(range(n))
    Random(7517).shuffle(values)
    return values


def run_X(data):
    data.sort()


def run_Y(data):
    for i in range(1, len(data)):
        value = data[i]
        j = i
        while j > 0 and data[j - 1] > value:
            data[j] = data[j - 1]
            j -= 1
        data[j] = value


# Section D
CATEGORIES = {categories!r}
THRESHOLD = {threshold}
MULTIPLIER = {multiplier}


@dataclass
class {record_name}:
    identifier: int
    category: str
    value: int


def load_records(filename):
    records = []
    path = Path(__file__).resolve().parent / filename
    with path.open(encoding="utf-8") as source:
        for line in source:
            identifier, category, value = line.strip().split(",")
            records.append({record_name}(int(identifier), category, int(value)))
    return records


def adjusted_value(record):
    if record.value >= THRESHOLD:
        return record.value * MULTIPLIER
    return record.value


def category_totals(records):
    totals = {{category: 0 for category in CATEGORIES}}
    for record in records:
        totals[record.category] += adjusted_value(record)
    return totals


def find_best(records):
    best = records[0]
    for record in records[1:]:
        if adjusted_value(record) > adjusted_value(best):
            best = record
    return best


def add_record(records):
    # Question 11: validate and append a new record.
    pass


def print_report(records):
    # Question 12: display categories in descending adjusted-total order.
    pass


def main():
    records = load_records("cs-paper-1-practice-data.txt")
    command = ""
    while command != "QUIT":
        command = input("Command: ").strip().upper()
        if command == "ADD":
            add_record(records)
        elif command == "REPORT":
            print_report(records)
        elif command == "BEST":
            print(find_best(records))
        elif command != "QUIT":
            print("Unknown command")


if __name__ == "__main__":
    main()
"""
    return Paper1Context(
        scenario_title=title,
        scenario_summary=summary,
        record_name=record_name,
        category_names=categories,
        command_names=command_names,
        skeleton_program=program,
        data_file="\n".join(data_rows) + "\n",
    )


def _traversal_case(
    rng: random.Random,
) -> tuple[dict[int, list[int]], list[int], str]:
    # The outer cycle follows a 2 by 3 grid. At most one diagonal in each
    # square keeps the vector drawing legible, regardless of vertex labels.
    chords = rng.choice(
        (
            ((1, 5),),
            ((2, 4),),
            ((2, 5),),
            ((3, 5),),
            ((2, 6),),
            ((2, 4), (3, 5)),
            ((1, 5), (2, 6)),
            ((1, 5), (2, 5), (2, 6)),
        )
    )
    # Preserve the original ladder as one of the worked examples.
    labels = list(range(1, 7))
    if chords != ((2, 5),):
        rng.shuffle(labels)
    adjacency: dict[int, list[int]] = {vertex: [] for vertex in labels}
    ring = (1, 2, 3, 6, 5, 4, 1)
    for left, right in (*pairwise(ring), *chords):
        u, v = labels[left - 1], labels[right - 1]
        adjacency[u].append(v)
        adjacency[v].append(u)
    for neighbours in adjacency.values():
        neighbours.sort()

    # The last discovery gives six calls and five visited additions. The
    # independent solver instead reads the printed list and recurses to target.
    pending = [labels[2]]
    calls = []
    while pending:
        vertex = pending.pop()
        if vertex not in calls:
            calls.append(vertex)
            pending.extend(reversed(adjacency[vertex]))
    cycle = "–".join(str(labels[index - 1]) for index in ring)
    return adjacency, calls, cycle


def _paper1_design_and_program_parts(
    context: Paper1Context,
) -> dict[int, list[QuestionPart]]:
    """Build questions 7 to 12 covering design, searching, testing and programming."""
    return {
        7: [
            _paper1_part(
                "1",
                1,
                f"State the programming paradigm used to define {context.record_name}.",
                ["Object-oriented programming;"],
                2,
                "AO1",
            ),
            _paper1_part(
                "2",
                2,
                "Each record stores an identifier, category and value. Explain how encapsulation could prevent a category outside the permitted list being stored.",
                [
                    "1 mark: restrict category changes to a method or property so callers cannot write directly;",
                    "1 mark: check membership of the permitted list before accepting a new category. Accept equivalent validation;",
                ],
                4,
                "AO2",
            ),
        ],
        8: [
            _paper1_part(
                "1",
                1,
                "State the condition that must be true of the identifier index before binary search can be used.",
                ["The index must be ordered by identifier;"],
                1,
                "AO1",
            ),
        ],
        9: [
            _paper1_part(
                "1",
                4,
                "The identifier has already been validated. "
                f"Write code that accepts a category from {', '.join(context.category_names)}, "
                "ignoring case and surrounding spaces, and a number supplied as text. "
                "Return True for an allowed category and an integer from 0 to 100 inclusive. Return False otherwise.",
                [
                    "Input is normalised consistently;",
                    "Membership of the allowed categories is tested;",
                    "The text must represent an integer satisfying both inclusive bounds;",
                    "Returns True when both inputs are valid and False otherwise;",
                ],
                8,
                "AO3",
            ),
            _paper1_part(
                "2",
                1,
                "Design one test case at or immediately outside either boundary of the numeric range. "
                "Give a valid category, the number as text and the expected Boolean result.",
                [
                    "With a valid category, accept the string for 0 or 100 with True, "
                    "or the string for -1 or 101 with False. Require both inputs and the expected result;",
                ],
                3,
                "AO3",
            ),
        ],
        10: [
            _paper1_part(
                "1",
                7,
                "Complete parse_adjusted_value. Convert raw_value to an integer, return None if conversion fails, return the converted value multiplied by MULTIPLIER when it is at least THRESHOLD, and otherwise return the converted integer value.",
                [
                    "1 mark: converts raw_value to an integer, for example with int(raw_value);",
                    "1 mark: handles both invalid integer text and a None input without raising an error. "
                    "Accept validation or exception handling that covers both;",
                    "1 mark: returns None for either failed conversion;",
                    "1 mark: distinguishes values below THRESHOLD from those at or above it. "
                    "Accept an equivalent comparison, including the inverse condition;",
                    "1 mark: calculates the adjusted value by multiplying the converted integer by MULTIPLIER. "
                    "Accept a precomputed adjusted value;",
                    "1 mark: returns the adjusted value at or above THRESHOLD. Accept a single return or separate returns;",
                    "1 mark: returns the unadjusted converted integer below THRESHOLD;",
                ],
                12,
                "AO3",
            ),
            _paper1_part(
                "2",
                1,
                "Design one test case that would detect a fault where the multiplier is applied only "
                "to values strictly greater than THRESHOLD. Give the input and the expected return value.",
                [
                    "Pass the string representation of THRESHOLD and expect THRESHOLD * MULTIPLIER. "
                    "Accept symbolic answers or the matching string and result using the supplied constants;"
                ],
                3,
                "AO3",
            ),
        ],
        11: [
            _paper1_part(
                "1",
                11,
                "Complete add_record so that all inputs are validated, duplicate identifiers are rejected, "
                "and a new object is appended only when every value is valid. Ignore category case and surrounding "
                "spaces, but store the matching name from CATEGORIES. Always preserve existing records and their order.",
                [
                    "Identifier is converted safely;",
                    "Existing identifiers are checked;",
                    "Duplicate identifiers are rejected;",
                    "Category input is normalised;",
                    "Category is checked against the allowed values;",
                    "Numeric value is converted safely;",
                    "Lower bound is checked;",
                    "Upper bound is checked;",
                    "A record object stores the converted identifier and value and the matching CATEGORIES name;",
                    "The object is appended only after all validation succeeds;",
                    "The supplied list is updated in place without changing existing records and their order;",
                ],
                18,
                "AO3",
            ),
            _paper1_part(
                "2",
                1,
                "Design one test case for a duplicate identifier. "
                "Give a valid starting record, all three entered values and the expected effect on the list.",
                [
                    "Give a valid starting record including its identifier, category and value. "
                    "Repeat its identifier with otherwise valid input values. "
                    "Expect that no record is appended and the list is unchanged;"
                ],
                3,
                "AO3",
            ),
        ],
        12: [
            _paper1_part(
                "1",
                11,
                "Complete print_report. Use one pass through records to calculate the adjusted totals and find the best record in each category. "
                "Display each category and its adjusted total in descending adjusted-total order, breaking ties alphabetically. "
                "For each non-empty category, also show record.identifier for the first record in input order with the greatest adjusted value. "
                "Include categories with no records and leave the list and its records unchanged. You may define helper functions.",
                [
                    "1 mark: traverses every current record exactly once when accumulating report data;",
                    "1 mark: calls adjusted_value, or implements the same threshold rule, instead of adding each raw value;",
                    "1 mark: maintains a separate accumulated total for every category, including categories with no records;",
                    "1 mark: tracks the greatest adjusted value per non-empty category, keeping the first record in a tie;",
                    "1 mark: represents an empty category without attempting to access a missing best record;",
                    "1 mark: orders categories using the adjusted total as a descending primary key;",
                    "1 mark: uses the category name as an ascending secondary key when adjusted totals are equal;",
                    "1 mark: displays every category name once;",
                    "1 mark: displays the corresponding adjusted total for every category;",
                    "1 mark: displays record.identifier for the tracked best record in each non-empty category;",
                    "1 mark: leaves the records list and its Record objects unchanged after producing the report;",
                ],
                18,
                "AO3",
            ),
            _paper1_part(
                "2",
                1,
                "State an input data set of records testing the alphabetical tie break. Give the expected output order of all category names, including empty categories. No other output is required.",
                [
                    "1 mark: gives valid input records producing equal adjusted totals for at least two categories and lists all categories in descending total order with ties alphabetical;"
                ],
                3,
                "AO3",
            ),
            _paper1_part(
                "3",
                2,
                "Explain why a dictionary is suitable for storing the category totals.",
                [
                    "A category key gives direct access to its accumulated total;",
                    "Lookup and update are efficient on average;",
                ],
                4,
                "AO2",
            ),
        ],
    }


def _parity_question(toggle: int) -> Question:
    table = aqa_parity_table(toggle)
    parts = [
        _paper1_part(
            "1",
            2,
            "Complete the missing transitions in the supplied state-transition table.",
            [
                "Correct transition from state S1;",
                "Correct transition from state S2;",
            ],
            4,
            "AO2",
        ),
        _paper1_part(
            "2",
            2,
            "Write a regular expression that accepts exactly the same strings as the finite-state machine.",
            [
                "Requires an initial 1 and allows only binary symbols thereafter;",
                "Rejects an odd number of 0s and accepts all continuations with an even number of 0s, with 1s anywhere;",
            ],
            4,
            "AO2",
        ),
        _paper1_part(
            "3",
            2,
            "State two test strings: one accepted and one rejected by the finite-state machine.",
            ["Valid accepted string;", "Valid rejected string;"],
            4,
            "AO2",
        ),
        _paper1_part(
            "4",
            1,
            "State what a self-loop does in a state-transition diagram.",
            ["Consumes the labelled input without changing the current state;"],
            2,
            "AO1",
        ),
        _paper1_part(
            "5",
            1,
            "State whether a deterministic finite-state machine may have two transitions with the same input from one state.",
            ["No;"],
            2,
            "AO1",
        ),
        _paper1_part(
            "6",
            2,
            "Explain why an input beginning with 0 is rejected, but a 0 after the initial 1 can be processed by this machine.",
            [
                "S0 has no transition on 0, so a leading 0 cannot be consumed;",
                "After the initial 1, S1 has a transition on 0 to S2;",
            ],
            4,
            "AO2",
        ),
        _paper1_part(
            "7",
            1,
            "State one reason for representing validation rules as a finite-state machine.",
            [
                "Accept any valid reason, such as unambiguous transitions, systematic testing of reachable states or bounded memory for tracking the current state;"
            ],
            3,
            "AO2",
        ),
        _paper1_part(
            "8",
            3,
            "Trace input 12. Explain why reaching an accepting state on the first symbol does not accept the complete input.",
            [
                "S0 goes to S1 when it reads the first symbol, 1;",
                "There is no transition for 2, so the machine cannot consume it;",
                "The complete input can be accepted only if every symbol is consumed and the last state is accepting;",
            ],
            6,
            "AO2",
        ),
    ]
    incomplete_state, *destinations = table[-1]
    parts[0].set_closed_answers(
        {
            f"{incomplete_state}-input-{symbol}": [destination]
            for symbol, destination in enumerate(destinations)
        }
    )
    parts[0].marking.points = [
        f"{incomplete_state} with input {symbol} transitions to {destination};"
        for symbol, destination in enumerate(destinations)
    ]
    if toggle == 1:
        parts[1] = _paper1_part(
            "2",
            2,
            "Write a regular expression for the binary strings accepted by this validator.",
            [
                "Requires an initial 1 and allows only binary symbols thereafter;",
                "Requires pairs of further 1s, with any number of 0s between or around the pairs;",
            ],
            4,
            "AO2",
        )
        parts[5] = _paper1_part(
            "6",
            2,
            "Explain why the strings 01 and 10 give different results although each contains one 1.",
            [
                "There is no transition from S0 on 0, so 01 is rejected;",
                "In 10 the 1 reaches S1 and the 0 loops at S1, so the string is accepted;",
            ],
            4,
            "AO2",
        )
    regex = ("1(1|01*0)*", "1(0|10*1)*")[toggle]
    parts[1].marking.accept = [
        f"For example, {regex}. Accept any equivalent expression applied to the whole string.",
    ]
    parts[4].set_closed_answers({"answer": ["no"]})
    return _paper1_question(
        6,
        "4.4",
        "finite_state_machine",
        "Finite-state machines",
        AQA_PARITY_STEMS[toggle],
        Stimulus(
            kind="fsm",
            title="Finite-state machine and incomplete transition table",
            headers=["Current state", "Input 0", "Input 1"],
            rows=[
                *table[:-1],
                [incomplete_state, "", ""],
            ],
        ),
        parts,
    )


def _algorithm_question(
    *,
    hash_recall: str,
    hash_insert: str,
    hash_search: str,
    search_task: str,
    sort: str,
    list_size: int,
    smaller_keys: int,
    combine_search: bool,
) -> Question:
    swap_passes = list_size - 1 - smaller_keys
    parts = [
        _paper1_part(
            "1",
            1,
            *aqa_algorithm_task(hash_recall),
            2,
            "AO1",
        ),
        _paper1_part("2", 4, *aqa_algorithm_task(hash_insert), 6, "AO2"),
        _paper1_part("3", 1, *aqa_algorithm_task(hash_search), 2, "AO2"),
        _paper1_part(
            "4",
            1,
            "Explain why linear search has time complexity O(n).",
            ["In the worst case every item is examined once;"],
            2,
            "AO1",
        ),
        _paper1_part(
            "5",
            1,
            "Explain why binary search has time complexity O(log n).",
            ["Each comparison discards half of the remaining search interval;"],
            2,
            "AO1",
        ),
        _paper1_part(
            "6",
            1,
            *aqa_algorithm_task(search_task),
            2,
            "AO1",
        ),
        _paper1_part("7", 1, *aqa_algorithm_task(sort), 2, "AO1"),
        _paper1_part(
            "8",
            1,
            "Deduce how many bubble-sort passes contain a swap when restoring the list after the import. "
            "Each pass compares adjacent keys from left to right. "
            f"Of the {list_size} records now in the list, exactly {smaller_keys} have smaller keys than the new record.",
            [f"{swap_passes} passes;"],
            2,
            "AO2",
            accept=(
                f"The new record crosses {list_size - 1} - {smaller_keys} larger keys, one per pass. "
                "Accept the correct number alone. Exclude any final check with no swaps.",
            ),
        ),
    ]
    bubble = parts[7]
    bubble.reference_source_dependency = "task-context"
    bubble.set_closed_answers({"passes": [str(swap_passes), f"{swap_passes} passes"]})
    if combine_search:
        # An alternative two-mark explanation tests both search methods in a
        # single comparison. Each reason retains independent AO1 credit.
        parts[3:5] = [
            _paper1_part(
                "4",
                2,
                "Explain why the worst-case time complexity of linear search is O(n) but that of binary search on an ordered list is O(log n).",
                [parts[3].marking.points[0], parts[4].marking.points[0]],
                4,
                "AO1",
            )
        ]
        for index, part in enumerate(parts, 1):
            part.label = str(index)
    return _paper1_question(
        1,
        "4.3",
        "hash_search_sort",
        "Hashing, searching and sorting",
        AQA_PAPER_ONE_ALGORITHMS_STEM,
        None,
        parts,
    )


def _traversal_question(
    adjacency: dict[int, list[int]], calls: list[int], cycle: str
) -> Question:
    entries = [
        f"{v}:[{','.join(map(str, neighbours))}]" for v, neighbours in adjacency.items()
    ]
    listing = (
        "AL = {" + ", ".join(entries[:3]) + ",\n      " + ", ".join(entries[3:]) + "}\n"
    )
    visited = ["{" + ",".join(map(str, calls[:n])) + "}" for n in range(6)]
    parts = [
        _paper1_part(
            "1",
            1,
            "State the purpose of a depth-first traversal of a graph.",
            [
                "To visit or search all reachable vertices by following a path as far as possible before backtracking;"
            ],
            2,
            "AO1",
        ),
        _paper1_part(
            "2",
            2,
            "Using AL, identify one simple cycle and explain why it proves that this graph is not a tree.",
            [
                f"One valid simple cycle, for example {cycle};",
                "A tree has no cycles, so this graph is not a tree;",
            ],
            4,
            "AO2",
            accept=(
                "Any valid simple cycle of at least three edges in AL, in either direction and from any starting vertex.",
            ),
        ),
        _paper1_part(
            "3",
            2,
            "Complete every cell of AL's adjacency matrix. Order rows and columns 1 to 6. Use 1 for an edge and 0 otherwise.",
            [
                "At least 32 cells correct (1 mark);",
                "All 36 cells correct (1 additional mark);",
            ],
            5,
            "AO2",
        ),
        _paper1_part(
            "4",
            1,
            "Describe the base case in reachable that returns True.",
            ["The current vertex is the target vertex;"],
            2,
            "AO2",
        ),
        _paper1_part(
            "5",
            6,
            f"Trace the call reachable({calls[0]}, {calls[-1]}, set()). "
            + PAPER_TRACE_INSTRUCTIONS,
            [
                f"Initial call has current vertex {calls[0]}: visited changes from {visited[0]} to {visited[1]};",
                f"Next call has current vertex {calls[1]}: visited becomes {visited[2]};",
                f"Calls at current vertices {calls[2]}, then {calls[3]}: visited becomes {visited[3]}, then {visited[4]};",
                f"Next call has current vertex {calls[4]}: visited becomes {visited[5]}; already visited neighbours are skipped;",
                f"Next call has current vertex {calls[5]}: it returns True before visited.add, so {calls[5]} is not added;",
                "The initial call returns True;",
            ],
            10,
            "AO2",
            accept=("Any order of elements within each visited set.",),
        ),
    ]
    parts[2].set_closed_answers(
        {
            f"r{r}c{c}": [str(int(c in adjacency[r]))]
            for r in range(1, 7)
            for c in range(1, 7)
        }
    )
    trace = ",".join(map(str, calls))
    additions = ",".join(map(str, calls[:-1]))
    parts[4].set_closed_answers(
        {
            "called-current-vertices-in-order": [trace, f"[{trace}]"],
            "visited-additions-in-order": [additions, f"[{additions}]"],
            "result": ["True"],
        }
    )
    return _paper1_question(
        3,
        "4.2",
        "recursive_graph_traversal",
        "Graph representation and traversal",
        "A graph is stored as the adjacency list AL. The recursive function searches for a path between two vertices.",
        Stimulus(
            kind="code",
            title="Adjacency list and recursive traversal",
            code=(
                listing + "def reachable(current, target, visited):\n"
                "    if current == target: return True\n"
                "    visited.add(current)\n"
                "    for neighbour in AL[current]:\n"
                "        if neighbour not in visited:\n"
                "            if reachable(neighbour, target, visited):\n"
                "                return True\n"
                "    return False"
            ),
        ),
        parts,
    )


def _recursion_question(recursive_n: int) -> Question:
    first_recursive_argument, second_recursive_argument = (
        recursive_n - 1,
        recursive_n - 2,
    )
    parts = [
        _paper1_part(
            "1",
            2,
            f"State the first two recursive calls made when evaluating the supplied function for n = {recursive_n}.",
            [
                f"The initial call makes the recursive call value({first_recursive_argument});",
                f"That call then makes the recursive call value({second_recursive_argument});",
            ],
            4,
            "AO1",
        ),
        _paper1_part(
            "2",
            2,
            "Explain the purpose of the base case.",
            [
                "It supplies a result without another recursive call;",
                "It ensures that the recursion terminates;",
            ],
            4,
            "AO1",
        ),
        _paper1_part(
            "3",
            1,
            "State one consequence of removing the base case.",
            ["Calls continue until a recursion-depth or stack-overflow error occurs;"],
            3,
            "AO2",
        ),
    ]
    parts[0].set_closed_answers(
        {
            "first-call-n": [str(first_recursive_argument)],
            "second-call-n": [str(second_recursive_argument)],
        }
    )
    return _paper1_question(
        5,
        "4.1",
        "recursion",
        "Recursive programming",
        "A recursive function calculates a value from a positive integer.",
        Stimulus(
            kind="code",
            title="Recursive function",
            code="def value(n):\n    if n == 1:\n        return 2\n    return n + value(n - 1)",
        ),
        parts,
    )


def _program_questions(context: Paper1Context) -> list[Question]:
    test_stem = f"The ADD command must accept an unused integer identifier, one of {', '.join(context.category_names)}, and a value from 0 to 100."
    skeleton = Stimulus(
        kind="external-skeleton",
        title="Supplied Skeleton Program",
        code=context.skeleton_program,
        lines=paper_one_supporting_lines(test_stem, context.data_file),
    )
    parts_by_question = _paper1_design_and_program_parts(context)
    return [
        _paper1_question(
            7,
            "4.1",
            "oop_design",
            "Object-oriented design",
            f"The Skeleton Program represents each item using the {context.record_name} class.",
            None,
            parts_by_question[7],
        ),
        _paper1_question(
            8,
            "4.3",
            "search_sort",
            "Searching and sorting",
            "A report displays records in descending adjusted-value order. A separate identifier index is used to locate records.",
            None,
            parts_by_question[8],
        ),
        _paper1_question(
            9,
            "4.13",
            "test_design",
            "Systematic testing",
            test_stem,
            None,
            parts_by_question[9],
        ),
        _paper1_question(
            10,
            "4.1",
            "skeleton_analysis",
            "Skeleton Program analysis",
            "This function does not replace adjusted_value(record) in the Skeleton Program. "
            "THRESHOLD is a positive integer and MULTIPLIER is an integer greater than 1. raw_value is a string or None.",
            Stimulus(
                kind="code",
                title="Separate function to complete",
                code="def parse_adjusted_value(raw_value):\n    # Return None if raw_value is malformed.\n    pass",
            ),
            parts_by_question[10],
        ),
        _paper1_question(
            11,
            "4.1",
            "adapt_program",
            "Programming task: complete ADD",
            "Open the supplied Skeleton Program in your development environment.",
            skeleton,
            parts_by_question[11],
        ),
        _paper1_question(
            12,
            "4.3",
            "extend_program",
            "Programming task: report and analysis",
            "Extend the supplied program without changing the existing command behavior.",
            skeleton,
            parts_by_question[12],
        ),
    ]


def _build_paper1_questions(
    context: Paper1Context, rng: random.Random
) -> list[Question]:
    recursive_n = rng.randint(4, 29)
    list_size = rng.randint(55, 80)
    search_task = rng.choice(("unordered", "linear-stop", "binary-interval"))
    sort = rng.choice(("merge", "bubble-stop"))
    combine_search = rng.choice((False, True))
    adjacency, calls, cycle = _traversal_case(rng)
    # Draw the new theory choices after traversal to preserve existing graph seeds.
    hash_insert = "chain" if rng.getrandbits(1) else "insert"
    hash_recall = "collision" if rng.getrandbits(1) else "lookup"
    hash_search = "cluster" if rng.getrandbits(1) else "load"
    toggle = rng.getrandbits(1)
    if rng.randrange(4) == 0:
        search_task = "binary-stop"
    if rng.randrange(3) == 0:
        sort = "stable"
    smaller_keys = rng.randint(2, list_size - 4)
    parts_by_question: dict[int, list[QuestionPart]] = {
        2: [
            _paper1_part(
                "1",
                2,
                "Define the term decomposition as used in computational thinking.",
                [
                    "Breaking a complex problem into smaller sub-problems;",
                    "Each sub-problem can be solved or developed separately;",
                ],
                4,
                "AO1",
            ),
        ],
        4: [
            _paper1_part(
                "1",
                12,
                "Write a program to compare algorithms X and Y for a supplied input size n. "
                "The function run_X(data) runs algorithm X and run_Y(data) runs algorithm Y. "
                "The function make_data(n) supplies the input, and timer() returns a monotonic "
                "time in seconds. Run five comparable trials of each algorithm, using fresh "
                "copies of the same data. Output both mean elapsed times and identify the faster "
                "algorithm, or report a tie if the means are equal. Use a programming language "
                "or unambiguous executable pseudocode.",
                [
                    "Accept or receive the input size;",
                    "Generate equivalent input data for both algorithms;",
                    "Use the supplied monotonic timer;",
                    "Record the start time immediately before execution;",
                    "Record the end time immediately after execution;",
                    "Calculate elapsed time;",
                    "Repeat exactly five trials for each implementation;",
                    "Use a fresh copy of the same input for each run of each algorithm;",
                    "Calculate each arithmetic mean as its sum of elapsed times divided by five;",
                    "Select the algorithm with the lower mean time, or report a tie if the means are equal;",
                    "Output both mean elapsed times and the faster algorithm or a tie;",
                    "Algorithm is complete, unambiguous and terminates;",
                ],
                18,
                "AO3",
            ),
            _paper1_part(
                "2",
                1,
                "A single run on one input found X faster than Y. A student predicts X will be faster on every run for every input of this size. "
                "State one limitation of the evidence for this claim. You may refer to the trial or the stated time complexities.",
                [
                    "Award one mark for either a trial limitation or a limit of the complexity evidence. A concise statement suffices. Accept that only one input was tested, that there were no repeated comparable trials or that caching, background activity or timer variation may affect a run. "
                    "Alternatively, Big O describes growth as input size increases and omits constant factors and lower-order terms, so it does not rule out Y being faster at this input size;"
                ],
                3,
                "AO3",
            ),
        ],
    }
    return [
        _algorithm_question(
            hash_recall=hash_recall,
            hash_insert=hash_insert,
            hash_search=hash_search,
            search_task=search_task,
            sort=sort,
            list_size=list_size,
            smaller_keys=smaller_keys,
            combine_search=combine_search,
        ),
        _paper1_question(
            2,
            "4.3",
            "decomposition",
            "Computational thinking",
            "",
            None,
            parts_by_question[2],
        ),
        _traversal_question(adjacency, calls, cycle),
        _paper1_question(
            4,
            "4.3",
            "complexity",
            "Algorithm complexity",
            "Two algorithms solve the same problem. Algorithm X is O(n log n) and Algorithm Y is O(n²).",
            None,
            parts_by_question[4],
        ),
        _recursion_question(recursive_n),
        _parity_question(toggle),
        *_program_questions(context),
    ]


def _paper1_question(
    number: int,
    topic_id: str,
    style_id: str,
    title: str,
    stem: str,
    stimulus: Stimulus | None,
    parts: list[QuestionPart],
) -> Question:
    return Question(
        number=number,
        topic_id=topic_id,
        style_id=style_id,
        title=title,
        stem=stem,
        stimulus=stimulus,
        parts=parts,
    )


def _paper1_part(
    label: str,
    marks: int,
    prompt: str,
    points: list[str],
    answer_lines: int,
    ao: str | None = None,
    *,
    accept: tuple[str, ...] = (),
) -> QuestionPart:
    return QuestionPart(
        label=label,
        prompt=prompt,
        marks=marks,
        answer_lines=answer_lines,
        marking=MarkingGuidance(
            ao=ao or ("AO1/AO2/AO3" if marks >= 10 else "AO1/AO2"),
            points=points,
            accept=list(accept),
        ),
    )
