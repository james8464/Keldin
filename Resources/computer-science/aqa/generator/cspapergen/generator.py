# Build seeded AQA Computer Science paper content and its marking guidance.

from __future__ import annotations

import random
import secrets

from Backend.Core.subjects.computer_science_contracts import (
    AQA_START_ONE_PARITY_TABLE,
    PAPER_TRACE_INSTRUCTIONS,
)
from Backend.Core.subjects.sql_contracts import (
    SQLSampleTableContract,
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
    ("sql_normalisation", (1, 6, 2, 2, 1)),
    ("stored_program", (2, 6, 1, 1)),
    ("ipv4_extended", (12,)),
    ("truth_table_completion", (4, 2, 1)),
    ("compression_short", (2, 2)),
    ("fibonacci_recursion", (1, 1, 2, 2)),
    ("floating_point", (1, 3, 1, 1, 2, 1)),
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
                "A clear contrast in purpose earns full credit without examples: utility software maintains or configures the system, while applications help a user complete a task.",
                "Alternatively, accept a paired example if the two functions make the contrast clear. This is another way to show the same difference, not an extra requirement.",
            ),
            (
                "Do not award two independent descriptions that never establish a difference between the categories.",
            ),
        ),
        (
            (
                "Accept assembly language as the low-level language and any compiled or interpreted high-level language as a valid comparison.",
                "Credit linked contrasts involving abstraction, portability, hardware control, development time, maintainability or translation.",
            ),
            (
                "Do not credit the absolute claim that every high-level program is slower or that low-level code needs no translation.",
            ),
        ),
    ),
    "sound_sampling": (
        (
            (
                "For the answer mark, accept the correct MiB value, rounded to two decimal places or given exactly. For method credit, check the working uses the MiB conversion shown above.",
                "Allow a single arithmetic slip after a correct rate × duration × resolution × channels method; award subsequent method marks consistently.",
            ),
            (
                "Do not accept MB in place of MiB unless the candidate explicitly converts using 1024 squared and merely mislabels the final unit.",
            ),
        ),
        (
            (
                "Accept 36 kHz or 36 000 Hz; the numerical answer and the twice-the-highest-frequency justification are separately creditworthy.",
                "Accept a rate greater than 36 kHz only if it is explicitly identified as sufficient rather than the requested minimum.",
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
                "Treat sampling rate and sample resolution as separate dimensions; credit a linked accuracy and storage consequence for each.",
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
                "Accept any equivalent staged calculation using width × height × colour depth, division by eight, then division by 1024 squared.",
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
                "Accept dedicated service availability or consistent data as a third reason if it is contrasted with peer-to-peer responsibility.",
            ),
            (
                "Do not credit 'faster', 'more secure' or 'more reliable' unless the answer explains which central server feature produces that outcome.",
            ),
        ),
    ),
    "sql_normalisation": (
        (
            (
                "Accept ISNULL(Email) only for a named SQL dialect that supports it; standard SQL uses Email IS NULL.",
                "The identification mark may be earned by stating that NULL is not compared using the equality operator.",
            ),
            (
                "Do not accept Email = 'NULL', Email = 0 or Email = an empty string as equivalent to a null value.",
            ),
        ),
        (
            (
                "Accept INNER JOIN or an unambiguous equi-join, COUNT of any non-null booking field, and an alias used consistently in HAVING and ORDER BY.",
                "Allow GROUP BY Activity with SESSION.Activity qualified or unqualified where no ambiguity exists; the ordering must be descending by the aggregate.",
            ),
            (
                "Do not accept a WHERE condition on COUNT, DISTINCT activities without grouping, or ordering alphabetically instead of by booking count.",
            ),
        ),
        (
            (
                "Accept omission of the column list only when all three values are supplied in the schema order and the statement remains syntactically valid.",
                "Allow double-quoted string literals only if the candidate consistently states a database dialect in which they are valid.",
            ),
            (
                "Do not credit a statement that omits either quote-delimited text value or places the email and name against the wrong columns.",
            ),
        ),
        (
            (
                "Accept TRUE, 1 or the dialect's equivalent Boolean literal; both composite-key fields must constrain the same WHERE clause.",
                "Award the update and assignment mark even if one key predicate is wrong, provided no other column is unintentionally changed.",
            ),
            (
                "Do not award full credit for filtering only by MemberID or only by SessionID because that can alter multiple bookings.",
            ),
        ),
        (
            (
                "Accept FALSE, 0 or an equivalent Boolean literal and either order of the two AND-connected predicates.",
                "A valid table alias may qualify both SessionID and Attended without affecting credit.",
            ),
            (
                "Do not accept DELETE * FROM BOOKING, and do not award the selection mark if attended bookings could also be removed.",
            ),
        ),
    ),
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
                "Use the level descriptors holistically; a top-level response should compare at least two approaches and reach a context-based recommendation.",
                "Credit accurate development of private addressing with NAT, DHCP lease management, IPv6 migration, dual stack, routing and firewall policy.",
                "Accept carrier-grade NAT or address sharing when limitations for inbound services, logging or troubleshooting are considered.",
            ),
            (
                "Do not treat NAT as a firewall, IPv6 as automatically secure, or DHCP as creating additional public IPv4 addresses.",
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
                "The termination point must be linked to repeatedly shortening the immutable list until [] matches.",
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
                "Award separate marks for the signed mantissa, signed exponent, and correctly scaled denary result. Accept equivalent exact fractions or decimals.",
            ),
            (
                "Do not read either field as unsigned, place the binary point before the sign bit, or award the final-result mark for an unscaled mantissa.",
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
    styles = {style.id: style for style in QUESTION_STYLES}
    questions = [
        _repartition_paper2_question(
            build_question(styles[style_id], index, sum(part_marks), rng),
            part_marks,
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
) -> Question:
    if question.style_id == "sql_normalisation":
        return _paper2_sql_task(question)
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
    rebuilt: list[QuestionPart] = []
    for index, marks in enumerate(target_marks):
        if index < desired_count - 1:
            part = source[min(index, len(source) - 1)]
            points = list(part.marking.points)
            prompt = part.prompt
        else:
            remaining = source[min(index, len(source) - 1) :]
            part = remaining[0]
            points = [point for item in remaining for point in item.marking.points]
            prompt = (
                " ".join(item.prompt for item in remaining)
                if len(remaining) > 1
                else part.prompt
            )
        if index >= len(source):
            dimension = (
                "technical requirement",
                "implementation consequence",
                "limitation or trade-off",
            )[(index - len(source)) % 3]
            prompt = (
                f"Using the same scenario, explain one further {dimension} associated "
                f"with {question.title.lower()}."
            )
            points = [
                f"Credit a technically accurate point about {question.title.lower()};",
                "The point must be developed and applied to the stated scenario;",
            ]
        accept, reject = standardisation[index]
        guidance = part.marking.model_copy(
            update={
                "ao": (
                    part.marking.ao
                    if question.style_id == "sql_normalisation"
                    else ao_for_marks(marks)
                ),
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
        rebuilt[0].marking.accept = [
            "Credit each distinct correct purpose and mechanism, up to two marks per named approach."
        ]
        rebuilt[0].marking.reject = [
            "Do not credit a bare product name or an unsupported claim of security.",
            "Do not treat network address translation as packet filtering or as a firewall.",
        ]
    if question.style_id == "fibonacci_recursion":
        rebuilt[
            2
        ].prompt = "Explain how pattern matching can control recursion in functional programming."
        rebuilt[2].marking.points = [
            "Separate patterns distinguish a base case from a recursive case;",
            "The matching pattern selects the corresponding result or recursive expression;",
        ]
    return question.model_copy(update={"parts": rebuilt})


# Six marks for the compound query; finite row analysis replaces two writes.
def _paper2_sql_task(question: Question) -> Question:
    assert question.stimulus is not None
    stimulus = question.stimulus.model_copy(deep=True)
    assert stimulus.sql_contract is not None
    sql_contract = stimulus.sql_contract.model_copy(
        update={
            "source_id": "aqa-7517-fitness-centre-paper2-source-v1",
            "sample_tables": [
                SQLSampleTableContract(
                    table="BOOKING",
                    columns=["MemberID", "SessionID", "Attended"],
                    rows=[
                        [1842, 27, False],
                        [1842, 28, False],
                        [1843, 27, False],
                        [1844, 27, True],
                    ],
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
        question.parts[1].prompt,
        question.parts[2].prompt,
        "Identify both bookings affected by UPDATE BOOKING SET Attended = TRUE WHERE MemberID = 1842. Give each (MemberID, SessionID) pair in ascending SessionID order.",
        "Identify the booking removed by DELETE FROM BOOKING WHERE SessionID = 27 AND Attended = TRUE. Give its (MemberID, SessionID) pair.",
    ]
    points = [
        ["NULL is incorrectly compared using equality; a null test requires IS NULL."],
        [
            "AO2: select Activity and count bookings rather than members.",
            "AO2: join SESSION and BOOKING on their matching SessionID.",
            "AO2: group on Activity to combine sessions for the same activity.",
            "AO2: select groups with at least five bookings and sort by count descending.",
            "AO3: express the projection, FROM/JOIN and GROUP BY as a coherent SELECT statement.",
            "AO3: implement the aggregate condition using HAVING COUNT(*) >= 5 and ordering using ORDER BY COUNT(*) DESC.",
        ],
        [point.replace("1842", "1900") for point in question.parts[2].marking.points],
        ["First affected booking: (1842, 27).", "Second affected booking: (1842, 28)."],
        ["Removed booking: (1844, 27)."],
    ]
    parts = [
        QuestionPart(
            label=str(i + 1),
            prompt=prompt,
            marks=marks,
            answer_lines=8 if i == 1 else 4,
            marking=MarkingGuidance(ao="pending", points=points[i]),
            sql_intent_id={1: "2", 2: "3"}.get(i, ""),
        )
        for i, (prompt, marks) in enumerate(zip(prompts, (1, 6, 2, 2, 1), strict=True))
    ]
    parts[1].marking.accept = [
        "Accept an equivalent equi-join, valid aliases and COUNT of a non-null booking field.",
        "Each of the four analysis requirements and two programming requirements is worth one mark.",
        "Worked exemplar (non-additive): SELECT S.Activity, COUNT(*) FROM SESSION AS S JOIN BOOKING AS B ON S.SessionID = B.SessionID GROUP BY S.Activity HAVING COUNT(*) >= 5 ORDER BY COUNT(*) DESC;",
    ]
    parts[3].set_closed_answers(
        {
            "first-booking": ["(1842,27)", "1842,27"],
            "second-booking": ["(1842,28)", "1842,28"],
        }
    )
    parts[4].set_closed_answers({"removed-booking": ["(1844,27)", "1844,27"]})
    return question.model_copy(
        update={
            "stimulus": stimulus,
            "parts": parts,
            "stem": question.stem
            + " Members 1842, 1843 and 1844 and sessions 27 and 28 already exist; MemberID 1900 is not yet used. Each SQL statement runs independently on the original supplied rows.",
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
    # Candidate task: validate and append a new record.
    pass


def print_report(records):
    # Candidate task: display categories in descending adjusted-total order.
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


def _build_paper1_questions(
    context: Paper1Context, rng: random.Random
) -> list[Question]:
    first_value = rng.randint(20, 45)
    second_value = rng.randint(65, 90)
    questions = [
        _paper1_question(
            1,
            "4.1",
            "programming_trace",
            "Program execution",
            "A short function processes two integer values.",
            Stimulus(
                kind="code",
                title="Code fragment",
                code=(
                    "def transform(a, b):\n"
                    "    while a < b:\n"
                    "        a = a + 3\n"
                    "        b = b - 2\n"
                    "    return a - b"
                ),
            ),
            [
                _paper1_part(
                    "1",
                    4,
                    f"State the value returned by transform({first_value}, {second_value}) and describe how you obtained it.",
                    [
                        "Trace updates to both variables in the correct order;",
                        "Stop when the loop condition first becomes false;",
                        "Use the final values in the subtraction;",
                        "Award the final value if consistent with the trace;",
                    ],
                    8,
                )
            ],
        ),
        _paper1_question(
            2,
            "4.4",
            "regular_language",
            "Regular languages",
            "A system accepts identifiers that begin with one letter followed by one or more digits.",
            Stimulus(kind="code", title="Candidate expression", code="[A-Z][0-9]+"),
            [
                _paper1_part(
                    "1",
                    4,
                    "Explain how the regular expression recognises valid identifiers and give one valid and one invalid example.",
                    [
                        "First character must be an uppercase letter;",
                        "Remaining part contains one or more digits;",
                        "Valid example satisfies both components;",
                        "Invalid example fails a stated component;",
                    ],
                    8,
                )
            ],
        ),
        _paper1_question(
            3,
            "4.2",
            "stack_queue",
            "Stacks and queues",
            "A service processes urgent requests in last-in, first-out order and routine requests in first-in, first-out order.",
            None,
            [
                _paper1_part(
                    "1",
                    5,
                    "Name the abstract data structure appropriate to each request type and explain the operations used to add and remove requests.",
                    [
                        "Urgent requests use a stack;",
                        "Stack uses push and pop;",
                        "Routine requests use a queue;",
                        "Queue uses enqueue and dequeue;",
                        "Explanation links removal order to LIFO and FIFO;",
                    ],
                    10,
                )
            ],
        ),
        _paper1_question(
            4,
            "4.3",
            "complexity",
            "Algorithm complexity",
            "Two algorithms solve the same problem. Algorithm X is O(n log n) and Algorithm Y is O(n²).",
            None,
            [
                _paper1_part(
                    "1",
                    5,
                    "Compare the likely performance of the algorithms as n increases. Explain why Big O alone does not determine the faster algorithm for every input.",
                    [
                        "O(n log n) grows more slowly than O(n squared);",
                        "Algorithm X is therefore likely to scale better;",
                        "Big O describes asymptotic growth;",
                        "Constant factors or implementation details are omitted;",
                        "Small inputs or data characteristics may change actual running time;",
                    ],
                    10,
                )
            ],
        ),
        _paper1_question(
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
            [
                _paper1_part(
                    "1",
                    6,
                    f"Trace value({rng.choice([4, 5, 6])}). Explain the purpose of the base case.",
                    [
                        "Expand recursive calls in the correct order;",
                        "Reach the call with n equal to 1;",
                        "Return 2 from the base case;",
                        "Combine returned values correctly;",
                        "Base case stops further recursive calls;",
                        "Without it the recursion would not terminate normally;",
                    ],
                    12,
                )
            ],
        ),
        _paper1_question(
            6,
            "4.2",
            "graph_traversal",
            "Graph traversal",
            "Locations are represented by an unweighted graph. A route with the fewest edges is required.",
            Stimulus(
                kind="network",
                title="Graph",
                diagram=rng.choice(["mesh-wan", "star-lan"]),
            ),
            [
                _paper1_part(
                    "1",
                    6,
                    "Describe how breadth-first search can find a route with the fewest edges. Identify the main data structure it uses.",
                    [
                        "Start at the source vertex;",
                        "Use a queue;",
                        "Visit adjacent unvisited vertices;",
                        "Record each vertex as visited and/or its predecessor;",
                        "Process vertices level by level;",
                        "First discovery of target gives a minimum-edge route;",
                    ],
                    12,
                )
            ],
        ),
        _paper1_question(
            7,
            "4.1",
            "oop_design",
            "Object-oriented design",
            f"The Skeleton Program represents each item using the {context.record_name} class.",
            None,
            [
                _paper1_part(
                    "1",
                    8,
                    "Explain how encapsulation, composition and inheritance could be used in an extended version of this system. Include one justified design choice.",
                    [
                        "Encapsulation groups state and operations in a class;",
                        "Attributes can be protected through methods or properties;",
                        "Composition models a has-a relationship;",
                        "A container object could own record objects;",
                        "Inheritance models an is-a relationship;",
                        "A specialised record could inherit common behavior;",
                        "Design choice is relevant to the scenario;",
                        "Justification considers reuse, maintainability or validity;",
                    ],
                    15,
                )
            ],
        ),
        _paper1_question(
            8,
            "4.3",
            "search_sort",
            "Searching and sorting",
            "A report displays records in descending adjusted-value order. A separate identifier index is used to locate records.",
            None,
            [
                _paper1_part(
                    "1",
                    8,
                    "Recommend a sorting algorithm and a searching algorithm. Explain the conditions needed for the search algorithm and compare their time complexities.",
                    [
                        "Suitable efficient comparison sort identified;",
                        "Expected average/worst complexity stated accurately;",
                        "Binary search identified for repeated lookup;",
                        "Binary search requires data ordered by search key;",
                        "Binary search has logarithmic time complexity;",
                        "Linear search does not require sorted data;",
                        "Linear search has linear time complexity;",
                        "Recommendation is justified for the stated use;",
                    ],
                    15,
                )
            ],
        ),
        _paper1_question(
            9,
            "4.13",
            "test_design",
            "Systematic testing",
            f"The ADD command must accept an unused integer identifier, one of {', '.join(context.category_names)}, and a value from 0 to 100.",
            None,
            [
                _paper1_part(
                    "1",
                    10,
                    "Design a compact test plan containing normal, boundary, erroneous and duplicate-identifier cases. State the expected outcome for each case.",
                    [
                        "Normal valid case with expected acceptance;",
                        "Lower boundary value 0;",
                        "Upper boundary value 100;",
                        "Value immediately below range;",
                        "Value immediately above range;",
                        "Invalid category;",
                        "Non-integer input;",
                        "Duplicate identifier;",
                        "Expected outcome stated for each case;",
                        "Set is representative without redundant cases;",
                    ],
                    18,
                )
            ],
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
            [
                _paper1_part(
                    "1",
                    10,
                    "Using the supplied constants and data file, explain how adjusted values and category totals are produced. Identify two robustness weaknesses in the supplied program.",
                    [
                        "Threshold comparison is described correctly;",
                        "Multiplier is applied only at or above threshold;",
                        "Records are accumulated by category;",
                        "Example uses supplied data consistently;",
                        "File open can fail;",
                        "Malformed row can fail during unpacking;",
                        "Integer conversion can fail;",
                        "Unknown category can cause a key error;",
                        "Two weaknesses clearly identified;",
                        "Relevant handling or validation suggested;",
                    ],
                    18,
                )
            ],
        ),
        _paper1_question(
            11,
            "4.1",
            "adapt_program",
            "Programming task: complete ADD",
            "Open the supplied Skeleton Program in your development environment.",
            None,
            [
                _paper1_part(
                    "1",
                    14,
                    "Complete add_record so that it validates all three inputs, rejects duplicate identifiers and appends a new object only when every value is valid. Test your code.",
                    [
                        "Identifier input obtained and converted safely;",
                        "Duplicate identifiers detected;",
                        "Category input normalised;",
                        "Category checked against allowed values;",
                        "Numeric value obtained and converted safely;",
                        "Lower bound checked;",
                        "Upper bound checked;",
                        "Object constructed with correct fields;",
                        "Object appended only after all validation;",
                        "Clear feedback for invalid input;",
                        "No existing data corrupted;",
                        "Code is structured and readable;",
                        "Normal test succeeds;",
                        "At least one erroneous/boundary test succeeds;",
                    ],
                    4,
                )
            ],
        ),
        _paper1_question(
            12,
            "4.3",
            "extend_program",
            "Programming task: report and analysis",
            "Extend the supplied program without changing the existing command behavior.",
            None,
            [
                _paper1_part(
                    "1",
                    20,
                    "Complete print_report so that categories are displayed in descending total order, ties are resolved alphabetically, and the best record in each category is shown. Add a suitable efficient helper algorithm and test the complete feature.",
                    [
                        "Category totals calculated from current records;",
                        "Adjusted rather than raw values used;",
                        "All categories represented;",
                        "Descending total order produced;",
                        "Alphabetical tie break implemented;",
                        "Best record found separately for each category;",
                        "Empty category handled;",
                        "Output includes category name;",
                        "Output includes total;",
                        "Output includes best record identifier;",
                        "Suitable decomposition into helper function(s);",
                        "Algorithm terminates for all valid data;",
                        "No unintended mutation of source records;",
                        "Efficient use of dictionary/list structures;",
                        "Normal dataset tested;",
                        "Tie case tested;",
                        "Empty-category case tested;",
                        "Expected and actual outcomes compared;",
                        "Code is readable and documented;",
                        "Complete solution meets every stated requirement;",
                    ],
                    4,
                )
            ],
        ),
    ]
    return _align_paper1_structure(questions, context, rng)


# Match the recurring 7517/1 sub-question and mark pattern.
def _align_paper1_structure(
    questions: list[Question],
    context: Paper1Context,
    rng: random.Random,
) -> list[Question]:
    recursive_n = rng.choice([5, 6])
    first_recursive_argument, second_recursive_argument = (
        recursive_n - 1,
        recursive_n - 2,
    )
    skeleton = Stimulus(
        kind="external-skeleton",
        title="Supplied Skeleton Program",
        code=context.skeleton_program,
        lines=[questions[8].stem],
    )
    parts_by_question: dict[int, list[QuestionPart]] = {
        1: [
            _paper1_part(
                "1",
                1,
                "Explain why a record can normally be found more quickly in a hash table than in an ordered list.",
                [
                    "A hash function gives direct access to the expected storage location;"
                ],
                2,
                "AO1",
            ),
            _paper1_part(
                "2",
                4,
                "On a collision, this fixed-size hash table rehashes by trying the next "
                "slot, wrapping to the first slot after the last. Describe how to insert a new "
                "record, including what happens if all slots are occupied.",
                [
                    "Use the hash of the key as the starting index;",
                    "If a slot is occupied, probe each successive slot with wraparound;",
                    "Store the record in the first empty slot;",
                    "Report that the table is full if every slot has been checked and none is empty;",
                ],
                6,
                "AO2",
            ),
            _paper1_part(
                "3",
                1,
                "Explain why looking up a record may take longer as this hash table fills.",
                ["More occupied slots can mean more probes before reaching the key;"],
                2,
                "AO2",
            ),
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
                "State one advantage of linear search over binary search.",
                ["The records do not need to be ordered;"],
                2,
                "AO1",
            ),
            _paper1_part(
                "7",
                1,
                "Explain why merge sort is considered tractable.",
                [
                    "Its polynomial/log-linear time complexity is practical for realistic input sizes;"
                ],
                2,
                "AO1",
            ),
            _paper1_part(
                "8",
                1,
                "State the maximum number of passes needed to bubble-sort a list containing 80 items.",
                ["79 passes;"],
                2,
                "AO2",
            ),
        ],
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
        3: [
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
                    "One valid simple cycle, for example 1–2–5–4–1;",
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
                "Complete every cell of the adjacency matrix for the graph represented by AL. Use 1 for an edge and 0 otherwise.",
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
                "Trace the call reachable(3, 6, set()). " + PAPER_TRACE_INSTRUCTIONS,
                [
                    "Initial call has current vertex 3: visited changes from {} to {3};",
                    "Next call has current vertex 2: visited becomes {3,2};",
                    "Calls at current vertices 1, then 4: visited becomes {3,2,1}, then {3,2,1,4};",
                    "Next call has current vertex 5: visited becomes {3,2,1,4,5}; already visited neighbours are skipped;",
                    "Next call has current vertex 6: it returns True before visited.add, so 6 is not added;",
                    "The initial call returns True;",
                ],
                10,
                "AO2",
                accept=("Any order of elements within each visited set.",),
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
                    "Use the same data or equivalent copies;",
                    "Calculate each arithmetic mean as its sum of elapsed times divided by five;",
                    "Select the algorithm with the lower mean time, or report a tie if the means are equal;",
                    "Return or display the selection and evidence;",
                    "Algorithm is complete, unambiguous and terminates;",
                ],
                18,
                "AO3",
            ),
            _paper1_part(
                "2",
                1,
                "One trial found X faster than Y. A student claims that X will always be faster at this input size. "
                "State one limitation of the evidence for this claim. You may refer to the trial or the stated time complexities.",
                [
                    "Award one mark for either explanation: a single trial may be affected by caching, background processes or timer variation, so repeated comparable trials are needed. "
                    "Alternatively, Big O describes growth as input size increases and omits constant factors and lower-order terms, so it does not rule out Y being faster at this input size;"
                ],
                3,
                "AO3",
            ),
        ],
        5: [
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
                [
                    "Calls continue until a recursion-depth or stack-overflow error occurs;"
                ],
                3,
                "AO2",
            ),
        ],
        6: [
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
                    "It provides an unambiguous, implementable model of every valid transition;"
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
        ],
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
                "Explain one benefit of encapsulating the record fields.",
                [
                    "Fields can be accessed through controlled methods or properties;",
                    "This protects invariants and reduces unintended changes;",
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
                "For each non-empty category, also show record.identifier for the record with the greatest adjusted value. "
                "Include categories with no records and leave the list and its records unchanged. You may define helper functions.",
                [
                    "1 mark: traverses every current record exactly once when accumulating report data;",
                    "1 mark: calls adjusted_value, or implements the same threshold rule, instead of adding each raw value;",
                    "1 mark: maintains a separate accumulated total for every category, including categories with no records;",
                    "1 mark: tracks the record with the greatest adjusted value separately within each non-empty category;",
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
                "State one input data set and its expected output order that tests the alphabetical tie break.",
                [
                    "1 mark: gives two categories with equal adjusted totals and expects those category names in alphabetical order;"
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
    parts_by_question[1][7].set_closed_answers({"passes": ["79", "79 passes"]})
    parts_by_question[5][0].set_closed_answers(
        {
            "first-call-n": [str(first_recursive_argument)],
            "second-call-n": [str(second_recursive_argument)],
        }
    )
    matrix_rows = ["010100", "101010", "010001", "100010", "010101", "001010"]
    parts_by_question[3][2].set_closed_answers(
        {
            f"r{r}c{c}": [value]
            for r, row in enumerate(matrix_rows, 1)
            for c, value in enumerate(row, 1)
        }
    )
    parts_by_question[3][4].set_closed_answers(
        {
            "called-current-vertices-in-order": ["3,2,1,4,5,6", "[3,2,1,4,5,6]"],
            "visited-additions-in-order": ["3,2,1,4,5", "[3,2,1,4,5]"],
            "result": ["True"],
        }
    )
    incomplete_state, *destinations = AQA_START_ONE_PARITY_TABLE[-1]
    parts_by_question[6][0].set_closed_answers(
        {
            f"{incomplete_state}-input-{symbol}": [destination]
            for symbol, destination in enumerate(destinations)
        }
    )
    parts_by_question[6][0].marking.points = [
        f"{incomplete_state} with input {symbol} transitions to {destination};"
        for symbol, destination in enumerate(destinations)
    ]
    parts_by_question[6][1].marking.accept = [
        "For example, 1(1|01*0)*. Accept any equivalent expression applied to the whole string.",
    ]
    parts_by_question[6][4].set_closed_answers({"answer": ["no"]})
    question_updates = {
        1: {
            "topic_id": "4.3",
            "style_id": "hash_search_sort",
            "title": "Hashing, searching and sorting",
            "stem": "A data service stores records either in a hash table or in an ordered list.",
            "stimulus": None,
        },
        2: {
            "topic_id": "4.3",
            "style_id": "decomposition",
            "title": "Computational thinking",
            "stem": "",
            "stimulus": None,
        },
        3: {
            "topic_id": "4.2",
            "style_id": "recursive_graph_traversal",
            "title": "Graph representation and traversal",
            "stem": "A graph is stored as the adjacency list AL. The recursive function searches for a path between two vertices.",
            "stimulus": Stimulus(
                kind="code",
                title="Adjacency list and recursive traversal",
                code=(
                    "AL = {1:[2,4], 2:[1,3,5], 3:[2,6],\n"
                    "      4:[1,5], 5:[2,4,6], 6:[3,5]}\n"
                    "def reachable(current, target, visited):\n"
                    "    if current == target: return True\n"
                    "    visited.add(current)\n"
                    "    for neighbour in AL[current]:\n"
                    "        if neighbour not in visited:\n"
                    "            if reachable(neighbour, target, visited):\n"
                    "                return True\n"
                    "    return False"
                ),
            ),
        },
        6: {
            "topic_id": "4.4",
            "style_id": "finite_state_machine",
            "title": "Finite-state machines",
            "stem": "A validator accepts binary strings that begin with 1 and contain an even number of 0 digits.",
            "stimulus": Stimulus(
                kind="fsm",
                title="Finite-state machine and incomplete transition table",
                headers=["Current state", "Input 0", "Input 1"],
                rows=[
                    *map(list, AQA_START_ONE_PARITY_TABLE[:-1]),
                    [incomplete_state, "", ""],
                ],
            ),
        },
        11: {"stimulus": skeleton},
        12: {"stimulus": skeleton},
    }
    return [
        question.model_copy(
            update={
                **question_updates.get(question.number, {}),
                "parts": parts_by_question[question.number],
            }
        )
        for question in questions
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
