# Original, source-comparable topic-bank tasks. Full-paper templates are untouched.
#
# Tariffs/AOs describe the actual work, not a scaled whole-paper target. Source
# comparability is independently checked by Backend.Core.topic_reference_evidence.
from __future__ import annotations

import random

from Backend.Core.subjects.aqa_functional_bank import (
    MAP_ROLES_TASK,
    WAYS_EFFICIENCY_TASK,
)
from Backend.Core.subjects.aqa_sql_derivation import (
    AQA_BOOKING_STEM,
    AQA_DATABASE_DESIGN_STEM,
)
from Backend.Core.subjects.computer_science_contracts import (
    AQA_CIRCULAR_DEQUEUE_CREDIT,
    AQA_CIRCULAR_DEQUEUE_TASK,
    AQA_CIRCULAR_QUEUE_STEMS,
    AQA_CIRCULAR_REUSE_TASK,
    AQA_GRAPH_TREE_TASK,
    AQA_HASH_LOAD_TASK,
    AQA_HASH_STEMS,
    AQA_LINEAR_PROBING_TASK,
    AQA_TREE_STACK_TASK,
    AQA_TWO_STEP_MATRIX_TASK,
)
from cspapergen.models import MarkingGuidance, Question, QuestionPart, Stimulus


def _part(
    label,
    marks,
    prompt,
    points,
    operation,
    ao="AO1",
    answers=None,
    options=None,
    dependency="self-contained",
    *,
    accept=(),
    reject=(),
):
    objectives = ao if isinstance(ao, dict) else {ao: marks}
    part = QuestionPart(
        label=str(label),
        marks=marks,
        prompt=prompt,
        answer_lines=max(4, marks * 2),
        task_operation=operation,
        assessment_objectives=objectives,
        reference_source_dependency=dependency,
        marking=MarkingGuidance(
            ao="/".join(objectives),
            assessment_objectives=objectives,
            points=points,
            accept=list(accept),
            reject=list(reject),
        ),
        options=options or [],
    )
    if answers:
        part.set_closed_answers({key: [value] for key, value in answers.items()})
    return part


def _question(number, topic, style, title, stem, parts, code=None, *, task_note=None):
    stimulus = None
    if code:
        stimulus = Stimulus(kind="code", title="Task data", code=code)
    elif task_note:
        stimulus = Stimulus(kind="text", title="Task constraint", lines=[task_note])
    return Question(
        number=number,
        topic_id=topic,
        style_id=style,
        title=title,
        stem=stem,
        parts=parts,
        stimulus=stimulus,
    )


def build_reference_bank_questions(topic: str, rng: random.Random) -> list[Question]:
    if topic == "4.2":
        return _data_structure_questions(topic, rng)
    if topic == "4.10":
        return _database_questions(topic, rng)
    if topic == "4.12":
        return _functional_questions(topic, rng)
    raise ValueError(f"No reviewed bank for topic {topic}")


def _graph_representation_question(topic: str, rng: random.Random) -> Question:
    # A labelled cycle preserves the second part's premise. An optional
    # chord changes the degree pattern. Derive every cell from the edges.
    vertices = "ABCD"
    cycle = rng.sample(vertices, 4)
    edges = list(zip(cycle, cycle[1:] + cycle[:1], strict=True))
    if rng.choice((True, False)):
        edges.append((cycle[0], cycle[2]))
    # Only part 1 loses an edge. Its two endpoints must be inferred from
    # the degree changes, leaving the original cycle intact for part 2.
    neighbours: dict[str, set[str]] = {v: set() for v in vertices}
    for left, right in edges:
        neighbours[left].add(right)
        neighbours[right].add(left)
    two_step_rows = {
        f"row-{u}": ",".join(
            "1" if u != v and neighbours[u] & neighbours[v] else "0" for v in vertices
        )
        for u in "AB"
    }
    remaining = edges.copy()
    remaining.pop(rng.randrange(len(remaining)))
    degrees = ", ".join(
        str(sum(vertex in edge for edge in remaining)) for vertex in vertices
    )
    rows = {
        f"row-{u}": ",".join(
            "1" if (u, v) in remaining or (v, u) in remaining else "0" for v in vertices
        )
        for u in vertices
    }
    return _question(
        4,
        topic,
        "data_structures_graph",
        "Graph representations",
        "An undirected graph has vertices A, B, C and D. Each listed edge joins two distinct vertices.",
        [
            _part(
                1,
                2,
                "Complete the adjacency matrix for a copy of this graph after one edge is removed. "
                f"Analyse the original edges to deduce which one was removed. The new degrees in vertex order A, B, C, D are {degrees}. "
                "Use this order for both axes, with 1 for an edge and 0 otherwise.",
                [
                    f"Rows A and B are {rows['row-A']} and {rows['row-B']}.",
                    f"Rows C and D are {rows['row-C']} and {rows['row-D']}; the matrix is symmetric.",
                ],
                "represent",
                "AO2",
                rows,
            ),
            _part(
                2,
                2,
                AQA_GRAPH_TREE_TASK,
                [
                    "Name a cycle using the listed edges and explain that a tree must be acyclic.",
                    "E has no incident edges, so the graph is disconnected whereas a tree must be connected.",
                ],
                "analyse",
                "AO2",
                accept=(
                    f"Example cycle: {'-'.join([*cycle, cycle[0]])}. Accept any cycle supported by the original edges.",
                ),
            ),
            _part(
                3,
                2,
                AQA_TWO_STEP_MATRIX_TASK,
                [
                    f"Row A is {two_step_rows['row-A']}.",
                    f"Row B is {two_step_rows['row-B']}.",
                ],
                "represent",
                "AO2",
                two_step_rows,
            ),
        ],
        "Edges: " + ", ".join(f"{u}-{v}" for u, v in edges),
    )


def _data_structure_questions(topic: str, rng: random.Random) -> list[Question]:
    nodes = rng.sample(range(10, 90), 7)
    # This is a binary tree, not a search tree. Sorting node labels must
    # not recover the traversal without reading the parent/child links.
    if nodes == sorted(nodes) or nodes == sorted(nodes, reverse=True):
        nodes = nodes[1:] + nodes[:1]
    a, b, c = nodes[1], nodes[3], nodes[5]
    queued_items = rng.choice(
        ["print jobs", "delivery requests", "maintenance requests"]
    )
    graph = _graph_representation_question(topic, rng)
    return [
        _question(
            1,
            topic,
            "data_structures_stack_queue",
            "Circular queues",
            rng.choice(AQA_CIRCULAR_QUEUE_STEMS),
            [
                _part(
                    1,
                    4,
                    AQA_CIRCULAR_DEQUEUE_TASK,
                    list(AQA_CIRCULAR_DEQUEUE_CREDIT),
                    "describe",
                ),
                _part(
                    2,
                    2,
                    AQA_CIRCULAR_REUSE_TASK,
                    [
                        "Positions freed at the beginning can be reused after the rear wraps.",
                        "This avoids a false full condition at the final index or shifting existing items.",
                    ],
                    "explain",
                ),
            ],
        ),
        _question(
            2,
            topic,
            "data_structures_hash",
            "Hash-table insertion and load",
            rng.choice(AQA_HASH_STEMS),
            [
                _part(
                    1,
                    4,
                    AQA_LINEAR_PROBING_TASK,
                    [
                        "Apply the hash function to obtain the initial index.",
                        "If occupied, inspect successive indices with wraparound until an empty slot is found.",
                        "Store the key at that empty slot.",
                        "Detect that all slots have been checked and report a full table rather than looping forever.",
                    ],
                    "describe",
                ),
                _part(
                    2,
                    2,
                    AQA_HASH_LOAD_TASK,
                    [
                        "Collisions produce long clusters of occupied slots.",
                        "Many probes may be needed, approaching linear rather than expected constant-time access.",
                    ],
                    "explain",
                ),
            ],
        ),
        _question(
            3,
            topic,
            "data_structures_tree",
            "Tree structure and traversal",
            "A rooted binary tree is supplied as parent/child links. A missing link is marked none.",
            [
                _part(
                    1,
                    2,
                    "State two characteristics of a rooted binary tree. Give the number of parents of each non-root node and the maximum number of children of any node.",
                    [
                        "Each non-root node has exactly one parent.",
                        "Each node has at most two children.",
                    ],
                    "retrieve",
                ),
                _part(
                    2,
                    2,
                    "State the in-order traversal of the supplied tree. "
                    "Give the first four visits, then the remaining three.",
                    [
                        f"One mark for positions 1 to 4 in order: {', '.join(map(str, nodes[:4]))}.",
                        f"One mark for positions 5 to 7 in order: {', '.join(map(str, nodes[4:]))}.",
                    ],
                    "analyse",
                    "AO2",
                    {f"visit-{i}": str(v) for i, v in enumerate(nodes, 1)},
                ),
                _part(
                    3,
                    2,
                    AQA_TREE_STACK_TASK,
                    [
                        "The minimum capacity is three nodes.",
                        "Identify the root, its left child and that child’s left child by their printed labels. All three are pushed before any is popped.",
                    ],
                    "analyse",
                    "AO2",
                ),
            ],
            f"Root: {b}\nNode {b}: left={a}, right={c}\nNode {a}: left={nodes[0]}, right={nodes[2]}\nNode {c}: left={nodes[4]}, right={nodes[6]}\nAll other nodes have no children.",
        ),
        graph,
        _question(
            5,
            topic,
            "data_structures_choice",
            "Storage and stacks",
            f"A service queues {queued_items}. "
            "Dynamic linked storage uses references; fixed arrays reserve capacity.",
            [
                _part(
                    1,
                    2,
                    "Explain how to reverse this same queue using a stack.",
                    [
                        "Dequeue each item and push it onto the stack.",
                        "Once the queue is empty, pop each item from the stack and enqueue it in the same queue. The last item removed is the first put back.",
                    ],
                    "explain",
                ),
                _part(
                    2,
                    4,
                    "Discuss advantages and disadvantages: dynamic vs static. Justify your choice.",
                    [
                        "Award up to three marks for distinct relevant comparisons. A linked queue can grow without reserving maximum capacity. A fixed array can fill up.",
                        "Linked nodes can be released when empty. A fixed array retains space but can reuse it on each refill without repeated allocation.",
                        "Also accept per-node reference space, allocation time, possible fragmentation and other valid trade-offs. Do not double count a reversed comparison.",
                        "One further mark for justifying either choice using likely size or refill frequency, for example frequent refills favour reusing a fixed array if the maximum size is known.",
                    ],
                    "judge",
                    {"AO1": 3, "AO3": 1},
                ),
            ],
            task_note="The same queue may be emptied and refilled.",
        ),
    ]


def _workshop_design_question(topic: str, length: int, rng: random.Random) -> Question:
    extra = rng.choice(("Phone", "Postcode", "Organisation"))
    capacity = rng.randint(20, 90)
    first, last = rng.sample(range(1, 10), 2)
    return _question(
        3,
        topic,
        "database_extended",
        "Relational design and concurrent access",
        AQA_DATABASE_DESIGN_STEM,
        [
            _part(
                1,
                5,
                f"Develop a fully normalised design with three additional relations besides WORKSHOP(WorkshopID, Title). Include one {extra} per client. List attributes, primary keys and foreign keys.",
                [
                    f"CLIENT(ClientID, Name, Email, {extra}), primary key ClientID.",
                    "REGISTRATION(RegistrationID, ClientID, BookingDate), primary key RegistrationID.",
                    "REGISTRATION_LINE(RegistrationID, WorkshopID, Places).",
                    "The line relation has composite primary key (RegistrationID, WorkshopID).",
                    "REGISTRATION.ClientID references CLIENT. The two REGISTRATION_LINE keys reference REGISTRATION and WORKSHOP respectively.",
                ],
                "represent",
                "AO2",
                dependency="task-context",
            ),
            _part(
                2,
                3,
                f"Write a CREATE TABLE statement for WORKSHOP using the two workshop attributes described above. Choose its primary key, allow text up to {length} characters and add an integer Capacity.",
                [
                    "WorkshopID INTEGER PRIMARY KEY.",
                    f"Title VARCHAR({length}) and Capacity INTEGER.",
                    "CREATE TABLE WORKSHOP (...) with correct separators and complete syntax.",
                ],
                "program",
                "AO3",
                dependency="task-context",
            ),
            _part(
                3,
                2,
                f"Two concurrent users, A and B, both read {capacity} places remaining. A books {first} and B books {last}. A saves the new count first, then B saves theirs. Describe the lost update, giving the final and correct counts.",
                [
                    f"The second write overwrites the first, leaving {capacity - last} places because both users read {capacity}.",
                    f"The first booking is lost from the count. The correct number remaining is {capacity - first - last}.",
                ],
                "describe",
            ),
        ],
    )


def _database_questions(topic: str, rng: random.Random) -> list[Question]:
    from Backend.Core.subjects.sql_contracts import (
        fitness_centre_sql_contract,
        render_sql_intent_prompt,
        render_sql_schema,
    )

    minimum = rng.randint(2, 12)
    member = rng.randint(1000, 1899)
    new_member = rng.randint(1900, 2999)
    session = rng.randint(10, 99)
    length = rng.choice((40, 50, 60, 80, 100, 120))
    name = rng.choice(("Amira Khan", "Sam Patel", "Alex Chen", "Eva Jones"))
    email = name.split()[0].lower() + "@example.org"
    contract = fitness_centre_sql_contract(
        source_id="aqa-7517-fitness-centre-bank-v1",
        minimum_count=minimum,
        member_id=new_member,
        full_name=name,
        email=email,
    )
    selected = _part(
        1,
        5,
        render_sql_intent_prompt(contract.intents["2"]),
        [
            "Join SESSION to BOOKING on SessionID.",
            "Select Activity and COUNT(*).",
            "Group by Activity.",
            f"Use HAVING COUNT(*) >= {minimum}.",
            "Sort COUNT(*) descending.",
        ],
        "program",
        ao={"AO2": 3, "AO3": 2},
    )
    selected.sql_intent_id = "2"
    selected.marking.accept = [
        "AO2: award one mark each for linking bookings to the correct session key, projecting the activity and booking count, and grouping by activity across sessions. Require correct use of this schema.",
        "AO3: award one mark each for implementing the aggregate threshold and the descending output order. Accept an alias or any equivalent count of booking rows, including COUNT(B.MemberID) or COUNT(B.SessionID) for BOOKING B.",
        "Worked exemplar (non-additive): SELECT S.Activity, COUNT(*) FROM SESSION AS S "
        "JOIN BOOKING AS B ON S.SessionID = B.SessionID GROUP BY S.Activity "
        f"HAVING COUNT(*) >= {minimum} ORDER BY COUNT(*) DESC;",
    ]
    inserted = _part(
        2,
        2,
        render_sql_intent_prompt(contract.intents["3"]),
        [
            "INSERT INTO MEMBER (MemberID, FullName, Email) used;",
            f"VALUES ({new_member}, '{name}', '{email}') used in matching order;",
        ],
        "program",
        "AO3",
    )
    inserted.sql_intent_id = "3"
    inserted.marking.accept.append(
        "Accept other column orders with matching values, or no column list when the values follow schema order."
    )
    updated = _part(
        3,
        3,
        f"Write one UPDATE statement that marks member {member} as having attended session {session}. Your statement must not change any other booking.",
        [
            "UPDATE BOOKING SET Attended = TRUE (or an equivalent valid Boolean value);",
            f"WHERE MemberID = {member} used;",
            f"AND SessionID = {session} used in the same WHERE condition;",
        ],
        "program",
        "AO3",
    )
    deleted = _part(
        4,
        2,
        f"Describe two errors in this DELETE statement intended to remove only unattended bookings for session {session}:\nDELETE FROM BOOKING, SESSION WHERE BOOKING.SessionID = {session} OR Attended = FALSE;",
        [
            "DELETE must target BOOKING only, not two tables.",
            "Use AND, not OR, so both session and attendance restrictions apply.",
        ],
        "analyse",
        "AO2",
    )
    sql = _question(
        1,
        topic,
        "sql_normalisation",
        "Relational databases",
        "A community fitness centre stores members, activity sessions and bookings in a relational database.",
        [selected, inserted, updated, deleted],
    )
    sql.stimulus = Stimulus(
        kind="code",
        title="Database schema",
        code=render_sql_schema(contract),
        sql_contract=contract,
    )
    contact = rng.choice(("Email", "Phone", "Postcode"))
    detail = rng.choice(("Venue", "Duration", "Activity"))
    repeated, parent = rng.choice(((contact, "MEMBER"), (detail, "SESSION")))
    attempts = rng.randint(2, 6)
    return [
        sql,
        _question(
            2,
            topic,
            "erd_keys",
            "Relationships, keys and redundancy",
            AQA_BOOKING_STEM,
            [
                _part(
                    1,
                    2,
                    "Draw an entity-relationship diagram for MEMBER, BOOKING and SESSION. Show the minimum and maximum cardinalities at both ends of each relationship.",
                    [
                        "Draw a link in the ERD with MEMBER 1..1 and BOOKING 0..*. Require the connecting line and both ends. Accept equivalent diagram notation.",
                        "Draw a link in the ERD with SESSION 1..1 and BOOKING 0..*. Require the connecting line and both ends. Accept equivalent diagram notation.",
                    ],
                    "represent",
                    "AO2",
                ),
                _part(
                    2,
                    2,
                    f"Member {member} has made {attempts} successive booking attempts for session {session}. Describe why the composite primary key (MemberID, SessionID) cannot store this history and how to fix it.",
                    [
                        f"All {attempts} attempts have key ({member}, {session}), so only one can be stored.",
                        "Give each attempt its own BookingID or include an attempt number in the composite key.",
                    ],
                    "analyse",
                    "AO2",
                ),
                _part(
                    3,
                    2,
                    "Describe two problems that can occur when a database is not fully normalised.",
                    [
                        "One mark per distinct problem, up to two. Update anomaly: editing only some copies leaves inconsistent facts.",
                        "Also credit separately: insertion requires an unrelated fact, deletion loses an unrelated fact, or redundant copies waste storage. Accept other valid problems.",
                    ],
                    "describe",
                ),
                _part(
                    4,
                    2,
                    f"Describe one advantage and one disadvantage of an additional redundant {repeated} field in BOOKING when {parent} already stores this value.",
                    [
                        f"Queries can obtain {repeated} from BOOKING without joining {parent}. Accept other valid advantages, including retaining the value at booking time if the copy is kept unchanged.",
                        f"A change to {repeated} in {parent} must reach all corresponding bookings or their values may disagree. Accept other valid disadvantages such as extra storage per booking or additional writes to update copies.",
                    ],
                    "analyse",
                    "AO2",
                ),
            ],
            f"MEMBER(MemberID, FullName, {contact})\nSESSION(SessionID, {detail})\nBOOKING(MemberID, SessionID, Attended)",
        ),
        _workshop_design_question(topic, length, rng),
    ]


def _recursive_composition_question(
    topic: str, operands: list[int], first: int, second: int
) -> Question:
    a, b, c = operands
    # The code gives h [] = 0. Award one mark for each non-empty suffix.
    calls = [f"[{c}]", f"[{b},{c}]", f"[{a},{b},{c}]", f"[{first},{a},{b},{c}]"]
    values = [c]
    for head in (b, a, first):
        values.append(head + 2 * values[-1])
    return _question(
        4,
        topic,
        "functional_extended",
        "Recursive cost and composition",
        "The code below defines two functions. Assume n is a positive integer and h operates on lists of integers.",
        [
            _part(
                1,
                4,
                f"Complete a trace table giving the returned value for h {calls[0]}, h {calls[1]}, h {calls[2]}, and h {calls[3]}.",
                [
                    f"h {call} = {value}."
                    for call, value in zip(calls, values, strict=True)
                ],
                "trace",
                "AO2",
                {f"call-{i}": str(v) for i, v in enumerate(values, 1)},
            ),
            _part(
                2,
                2,
                WAYS_EFFICIENCY_TASK,
                [
                    "Each non-base call makes two recursive calls.",
                    "Overlapping subproblems repeatedly evaluate the same arguments, so the number of calls grows exponentially without memoisation.",
                ],
                "analyse",
                "AO2",
            ),
            _part(
                3,
                2,
                f"Given add a b = a + b, describe which of add {first} and add {first} {second} is a partial application, and what the other expression returns.",
                [
                    f"add {first} is the partial application because b is still to be supplied.",
                    f"add {first} {second} supplies both arguments and returns the number {first + second}.",
                ],
                "describe",
            ),
            _part(
                4,
                2,
                MAP_ROLES_TASK,
                [
                    "map takes ways itself as an argument and can apply it to each list element.",
                    "ways is passed to map, but its own input and output are numbers, not functions.",
                ],
                "explain",
            ),
        ],
        "ways 1 = 1\nways 2 = 2\nways n = ways (n - 1) + ways (n - 2)\nh [] = 0\nh (x:xs) = x + 2 * h xs",
    )


def _functional_questions(topic: str, rng: random.Random) -> list[Question]:
    x, y, z = rng.sample(range(2, 10), 3)
    operands = rng.sample(range(1, 10), 3)
    first, second = rng.choice(((4, 8), (9, 6), (7, 3)))
    codomain, meaning = rng.choice(
        (
            ("Real", "real numbers"),
            ("Integer", "integers"),
            ("Boolean", "Boolean values"),
        )
    )
    filtered_answer = str([value for value in (x, y, z) if value > 4])
    mapped_answer = str([2 * value for value in (x, y, z)])
    return [
        _question(
            1,
            topic,
            "functional_programming",
            "Higher-order list processing",
            "The code below processes a list of integers.",
            [
                _part(
                    1,
                    4,
                    "Complete a trace table giving the result of each call: filtered values; mapped values; total values; total (mapped values).",
                    [
                        f"filtered values = {filtered_answer}.",
                        f"mapped values = {mapped_answer}.",
                        f"total values = {x + y + z}.",
                        f"total (mapped values) = {2 * (x + y + z)}.",
                    ],
                    "trace",
                    "AO2",
                    {
                        "filtered-values": filtered_answer,
                        "mapped-values": mapped_answer,
                        "total-values": str(x + y + z),
                        "total-mapped": str(2 * (x + y + z)),
                    },
                ),
                _part(
                    2,
                    2,
                    "Explain what makes a function a higher-order function.",
                    [
                        "It accepts a function as an argument.",
                        "It can instead or additionally return a function as a result.",
                    ],
                    "explain",
                ),
                _part(
                    3,
                    2,
                    "Describe partial function application.",
                    [
                        "Fix some, but not all, arguments of a function.",
                        "The result is a new function taking the remaining arguments.",
                    ],
                    "describe",
                ),
            ],
            f"values = [{x}, {y}, {z}]\ndouble n = 2 * n\nfiltered xs = filter (>4) xs\nmapped xs = map double xs\ntotal xs = fold (+) 0 xs",
        ),
        _question(
            2,
            topic,
            "functional_recursion",
            "Recursive accumulation",
            "In the functional code below, [] is empty and (x:xs) splits a list into head x and tail xs. "
            f"Consider the input list [{x}, {y}, {z}].",
            [
                _part(
                    1,
                    3,
                    f"Complete a trace table showing the argument and returned value for every call when total [{x}, {y}, {z}] is evaluated.",
                    [
                        f"One mark for the arguments in call order: [{x},{y},{z}], [{y},{z}], [{z}], [].",
                        f"One mark for pairing [] with 0 and [{z}] with {z}.",
                        f"One mark for pairing [{y},{z}] with {y + z} and [{x},{y},{z}] with {x + y + z}. Allow consistent addition to a carried return value. Accept rows in reverse order if correctly paired.",
                    ],
                    "trace",
                    "AO2",
                    {
                        "arguments": f"[{x},{y},{z}];[{y},{z}];[{z}];[]",
                        "returns": f"{x + y + z},{y + z},{z},0",
                    },
                ),
                _part(
                    2,
                    3,
                    f"Analyse the effect on total [{x}, {y}, {z}] if the recursive expression x + total xs is replaced by x + total (x:xs). Compare the next arguments and explain whether the modified function can return a result.",
                    [
                        f"The original next argument is the tail [{y}, {z}].",
                        f"The replacement rebuilds [{x}, {y}, {z}] on every call.",
                        "The list never shortens to [], so the base case cannot be reached and no total is returned.",
                    ],
                    "analyse",
                    "AO2",
                ),
                _part(
                    3,
                    1,
                    f"For this part only, use the transaction list [{x}, -{y}, {z}]. Positive entries are payments and negative entries are refunds. State the purpose of the original function total in this context.",
                    [
                        "It finds net receipts by subtracting refunds from payments received."
                    ],
                    "analyse",
                    "AO2",
                ),
                _part(
                    4,
                    1,
                    f"The result of fold (+) k [{x}, {z}] must equal total [{x}, {y}, {z}] where k is the initial accumulator. Deduce k. Write your answer as a call to total on a one-element list.",
                    [
                        f"total [{y}]. Accept equivalent singleton notation such as total ({y}:[]). A number alone does not show the required call."
                    ],
                    "analyse",
                    "AO2",
                    {"result": f"total [{y}]"},
                ),
            ],
            "total [] = 0\ntotal (x:xs) = x + total xs",
        ),
        _question(
            3,
            topic,
            "functional_type_short",
            "Function types and distribution",
            "The function type of f is shown below. Square brackets denote a list.",
            [
                _part(
                    1,
                    1,
                    "Use the function type shown to deduce the type of the whole expression "
                    "[f n], where n is a natural number.",
                    [f"A list of {meaning}."],
                    "analyse",
                    "AO2",
                    accept=(f"Accept [{codomain}] or equivalent list type notation.",),
                    reject=(
                        f"Do not credit {codomain} alone: that is the element type.",
                    ),
                ),
                _part(
                    2,
                    3,
                    "Describe how functional programming supports distributing work across servers. Give two distinct ways to avoid shared-state conflicts and one way to divide work.",
                    [
                        "Servers can safely share immutable values because no server can change them.",
                        "Pure functions have no side effects, so concurrent calls cannot overwrite shared state.",
                        "Map lets servers process groups in parallel, applying the same pure function independently to produce one result for each item.",
                    ],
                    "describe",
                    accept=(
                        "Award one mark per distinct mechanism linked to avoiding conflicting writes, up to two. Names alone do not earn credit.",
                        "Award one separate mark for dividing independent work. Accept filtering different partitions with a pure predicate or any equivalent valid example.",
                    ),
                ),
            ],
            f"f: Natural -> {codomain}",
        ),
        _recursive_composition_question(topic, operands, first, second),
    ]
