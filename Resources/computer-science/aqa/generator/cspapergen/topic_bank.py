# Original, source-comparable topic-bank tasks. Full-paper templates are untouched.
#
# Tariffs/AOs describe the actual work, not a scaled whole-paper target. Source
# comparability is independently checked by Backend.Core.topic_reference_evidence.
from __future__ import annotations

import random

from Backend.Core.subjects.aqa_sql_derivation import AQA_DATABASE_DESIGN_STEM
from Backend.Core.subjects.computer_science_contracts import (
    AQA_CIRCULAR_DEQUEUE_TASK,
    AQA_CIRCULAR_QUEUE_STEMS,
    AQA_CIRCULAR_REUSE_TASK,
    AQA_HASH_LOAD_TASK,
    AQA_HASH_STEMS,
    AQA_LINEAR_PROBING_TASK,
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
):
    part = QuestionPart(
        label=str(label),
        marks=marks,
        prompt=prompt,
        answer_lines=max(4, marks * 2),
        task_operation=operation,
        assessment_objectives={ao: marks},
        reference_source_dependency=dependency,
        marking=MarkingGuidance(ao=ao, points=points),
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
        nodes = rng.sample(range(10, 90), 7)
        # This is a binary tree, not a search tree. Sorting node labels must
        # not recover the traversal without reading the parent/child links.
        if nodes == sorted(nodes) or nodes == sorted(nodes, reverse=True):
            nodes = nodes[1:] + nodes[:1]
        a, b, c = nodes[1], nodes[3], nodes[5]
        queued_items = rng.choice(
            ["print jobs", "delivery requests", "maintenance requests"]
        )
        # A labelled cycle preserves the second part's premise. An optional
        # chord changes the degree pattern. Derive every cell from the edges.
        vertices = "ABCD"
        cycle = rng.sample(vertices, 4)
        edges = list(zip(cycle, cycle[1:] + cycle[:1], strict=True))
        if rng.choice((True, False)):
            edges.append((cycle[0], cycle[2]))
        rows = {
            f"row-{u}": ",".join(
                "1" if (u, v) in edges or (v, u) in edges else "0" for v in vertices
            )
            for u in vertices
        }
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
                        [
                            "Check whether count is zero; report underflow without reading/removing an item.",
                            "Otherwise return the item at the front index.",
                            "Advance front by one, wrapping modulo the array capacity.",
                            "Decrease count by one; the new front identifies the next available item.",
                        ],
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
                        "State two characteristics that distinguish a binary tree from an arbitrary graph.",
                        [
                            "There is a designated root and no cycles, with every other node having one parent.",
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
                        "Describe the shape of a binary tree that would require a traversal's stack capacity to equal the number of nodes when descending left links before visiting nodes.",
                        [
                            "Every node except the last has only a left child, producing a single left chain.",
                            "The descent stores every node before any node is removed/visited.",
                        ],
                        "analyse",
                        "AO2",
                    ),
                ],
                f"Root: {b}\nNode {b}: left={a}, right={c}\nNode {a}: left={nodes[0]}, right={nodes[2]}\nNode {c}: left={nodes[4]}, right={nodes[6]}\nAll other nodes have no children.",
            ),
            _question(
                4,
                topic,
                "data_structures_graph",
                "Graph representations",
                "An undirected graph has vertices A, B, C and D. Each listed edge joins two distinct vertices.",
                [
                    _part(
                        1,
                        2,
                        "Complete an adjacency matrix for this graph using the vertex order A, B, C, D. Use 1 for an edge and 0 otherwise.",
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
                        "State two reasons why these graph properties do not define a tree: the graph contains a cycle and an additional isolated vertex E is then introduced.",
                        [
                            "The cycle violates the acyclic requirement for a tree.",
                            "The isolated vertex makes the extended graph disconnected.",
                        ],
                        "analyse",
                        "AO2",
                    ),
                    _part(
                        3,
                        2,
                        "Complete the adjacency matrix after adding isolated vertex E to the graph by stating its new row E and new column E, including the diagonal.",
                        [
                            "All five entries of row E are zero.",
                            "All five entries of column E are zero because E is isolated.",
                        ],
                        "represent",
                        "AO2",
                        {"row-E": "0,0,0,0,0", "column-E": "0,0,0,0,0"},
                    ),
                ],
                "Edges: " + ", ".join(f"{u}-{v}" for u, v in edges),
            ),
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
                        "Discuss advantages and disadvantages: dynamic vs static.",
                        [
                            "Dynamic allocation can grow as needed without reserving unused maximum capacity.",
                            "Unused storage can be released as the workload shrinks.",
                            "Linked implementations require extra storage for references and may have slower direct access than arrays.",
                            "Allocation/deallocation adds overhead and unreleased storage can cause memory leaks; weigh these costs against flexible capacity.",
                        ],
                        "judge",
                    ),
                ],
                task_note="The same queue may be emptied and refilled.",
            ),
        ]
    if topic == "4.10":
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
        )
        selected.assessment_objectives = {"AO2": 3, "AO3": 2}
        selected.sql_intent_id = "2"
        selected.marking.accept = [
            "Worked exemplar (non-additive): SELECT S.Activity, COUNT(*) FROM SESSION AS S "
            "JOIN BOOKING AS B ON S.SessionID = B.SessionID GROUP BY S.Activity "
            f"HAVING COUNT(*) >= {minimum} ORDER BY COUNT(*) DESC;"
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
            f"Describe two errors in this DELETE statement intended to remove only unattended bookings for session {session}:\nDELETE FROM BOOKING, SESSION WHERE SessionID = {session} OR Attended = FALSE;",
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
        extra = rng.choice(("Phone", "Postcode", "Organisation"))
        capacity = rng.randint(20, 90)
        first, last = rng.sample(range(1, 10), 2)
        return [
            sql,
            _question(
                2,
                topic,
                "erd_keys",
                "Relationships, keys and redundancy",
                "Each member may make many bookings. Each session may have many bookings. A booking belongs to exactly one member and one session; members may rebook the same session after cancellation.",
                [
                    _part(
                        1,
                        2,
                        "Draw an entity-relationship diagram showing MEMBER, BOOKING and SESSION, and label both relationships with their degrees.",
                        [
                            "MEMBER one-to-many BOOKING.",
                            "SESSION one-to-many BOOKING; no direct many-to-many link is needed once BOOKING resolves it.",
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
                            "Repeated facts can become inconsistent when only some copies are updated.",
                            "Insertion/deletion anomalies can prevent storing a fact independently or remove an unrelated fact.",
                        ],
                        "describe",
                    ),
                    _part(
                        4,
                        2,
                        f"Describe one advantage and one disadvantage of an additional redundant {repeated} field in BOOKING when {parent} already stores this value.",
                        [
                            f"Queries can obtain {repeated} from BOOKING without joining {parent}.",
                            f"A change to {repeated} in {parent} must reach all corresponding bookings or their values may disagree.",
                        ],
                        "analyse",
                        "AO2",
                    ),
                ],
                f"MEMBER(MemberID, FullName, {contact})\nSESSION(SessionID, {detail})\nBOOKING(MemberID, SessionID, Attended)",
            ),
            _question(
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
                        f"Write a CREATE TABLE statement for WORKSHOP with integer WorkshopID as its primary key, a text Title up to {length} characters, and an integer Capacity.",
                        [
                            "WorkshopID INTEGER PRIMARY KEY.",
                            f"Title VARCHAR({length}) and Capacity INTEGER.",
                            "CREATE TABLE WORKSHOP (...) with correct separators and complete syntax.",
                        ],
                        "program",
                        "AO3",
                    ),
                    _part(
                        3,
                        2,
                        f"Two concurrent users both read {capacity} places remaining. One books {first} and the other books {last}. Each saves a new count, in that order. Describe the lost update, giving the final and correct counts.",
                        [
                            f"The second write overwrites the first, leaving {capacity - last} places because both users read {capacity}.",
                            f"The first booking is lost from the count. The correct number remaining is {capacity - first - last}.",
                        ],
                        "describe",
                    ),
                ],
            ),
        ]
    if topic == "4.12":
        x, y, z = rng.sample(range(2, 10), 3)
        a, b, c = rng.sample(range(1, 10), 3)
        first, second = rng.choice(((4, 8), (9, 6), (7, 3)))
        codomain, meaning = rng.choice(
            (
                ("Real", "real numbers"),
                ("Integer", "integers"),
                ("Boolean", "Boolean values"),
            )
        )
        calls = [f"[{c}]", f"[{b},{c}]", f"[{a},{b},{c}]", "[]"]
        values = [c, b + 2 * c, a + 2 * (b + 2 * c), 0]
        filtered_answer = str([value for value in (x, y, z) if value > 4])
        mapped_answer = str([2 * value for value in (x, y, z)])
        return [
            _question(
                1,
                topic,
                "functional_programming",
                "Higher-order list processing",
                "The functions below are pure. map applies its function to each item; fold combines a list using the given initial value.",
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
                            f"Arguments are [{x},{y},{z}], [{y},{z}], [{z}], [].",
                            f"Returned values in call order are {x + y + z}, {y + z}, {z}, 0.",
                            "The empty-list base case is reached and returned values accumulate while calls unwind.",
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
                        "Describe how the recursive total function processes the list, including its termination condition.",
                        [
                            "It separates the current list into head and tail.",
                            "It adds the head to a recursive call on the tail.",
                            "The empty list returns zero, stopping further recursion.",
                        ],
                        "analyse",
                        "AO2",
                    ),
                    _part(
                        3,
                        1,
                        "State the purpose of the function total.",
                        ["It sums all numeric values in its input list."],
                        "analyse",
                        "AO2",
                    ),
                    _part(
                        4,
                        1,
                        f"State the result of fold (+) 0 [{x}, {y}, {z}].",
                        [f"{x + y + z}."],
                        "analyse",
                        "AO2",
                        {"result": str(x + y + z)},
                    ),
                ],
                "total [] = 0\ntotal (x:xs) = x + total xs",
            ),
            _question(
                3,
                topic,
                "functional_type_short",
                "Function types and distribution",
                f"The function f maps natural numbers to {meaning}.",
                [
                    _part(
                        1,
                        1,
                        "Describe the co-domain of function f.",
                        [f"The set of {meaning}."],
                        "analyse",
                        "AO2",
                    ),
                    _part(
                        2,
                        3,
                        "Describe features of functional languages that support distributing processing across servers, including why shared-state conflicts are reduced.",
                        [
                            "Immutable values cannot be changed after creation.",
                            "Pure functions depend on inputs rather than shared mutable state, avoiding conflicting writes.",
                            "Map applies a function to each item independently. Servers can work on different groups in parallel, with a result for each item.",
                        ],
                        "describe",
                    ),
                ],
                f"f: Natural -> {codomain}",
            ),
            _question(
                4,
                topic,
                "functional_extended",
                "Recursive cost and composition",
                "The code below is functional. The positive-integer function ways counts routes with step sizes one or two; h is applied to integer lists.",
                [
                    _part(
                        1,
                        4,
                        f"Complete a trace table giving the returned value for h {calls[0]}, h {calls[1]}, h {calls[2]}, and h [].",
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
                        "Explain why the recursive ways function is inefficient for large arguments because of repeated calculations.",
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
                        "Explain why map is the higher-order function in map ways [2, 3], rather than ways. In this example, ways takes an integer and returns an integer.",
                        [
                            "map takes ways itself as an argument and can apply it to each list element.",
                            "ways is passed to map, but its own input and output are numbers, not functions.",
                        ],
                        "explain",
                    ),
                ],
                "ways 1 = 1\nways 2 = 2\nways n = ways (n - 1) + ways (n - 2)\nh [] = 0\nh (x:xs) = x + 2 * h xs",
            ),
        ]
    raise ValueError(f"No reviewed bank for topic {topic}")
