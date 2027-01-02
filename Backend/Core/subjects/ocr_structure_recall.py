"""Recall contracts for two related facts or one technical fact in OCR Computer Science."""

OCR_STRUCTURE_RECALL_SCOPE = "ocr-cs-paired-structure-recall-v1"
OCR_ALGORITHM_RECALL_SCOPE = "ocr-cs-single-algorithm-recall-v1"

_ASPECTS = {
    "calls": "further calls",
    "progress": "problem size",
    "access": "how stored values are accessed",
    "types": "whether stored values may have different data types",
    "insertion": "where new items are inserted",
    "removal": "which item is removed next",
    "entry": "where a traversal starts",
    "links": "what links a node may have to subsequent nodes",
    "resource": "which resource is measured",
    "growth": "how the measured resource relates to the input size",
    "purpose": "the purpose of the algorithm",
    "ordering": "whether the input must already be ordered",
    "function": "the main function",
    "input": "inputs during instruction execution",
    "flow": "which way data travels relative to the computer",
    "form": "the type of information each device handles",
    "abstraction": "how closely the code reflects the processor's instructions",
    "portability": "code portability across processor architectures",
    "reliability": "support for reliable operation",
    "delivery": "whether delivery is reliable",
    "base": "the number base",
    "digits": "which digits may be used",
    "connection": "whether communication requires a connection",
}

# Each pair comes from one syllabus point. The model chooses the shared aspect.
_PAIRS = {
    "recursive cases": (
        "a base case",
        "a recursive case",
        {
            "calls": (
                "It completes without another recursive call.",
                "It invokes the routine again on a subproblem.",
            ),
            "progress": (
                "The problem is simple enough to solve directly.",
                "A smaller instance of the problem is passed to the next call.",
            ),
        },
    ),
    "programming language levels and paradigms": (
        "assembly language",
        "a high-level language",
        {
            "abstraction": (
                "Assembly mnemonics correspond closely to the target processor's machine instructions.",
                "High-level statements abstract away processor instructions and can translate into several of them.",
            ),
            "portability": (
                "Assembly instructions depend on the target architecture's instruction set.",
                "High-level source code can often be used with a suitable translator on a different architecture.",
            ),
        },
    ),
    "operating systems and utilities": (
        "the operating system's memory manager",
        "a backup utility",
        {
            "function": (
                "It allocates and reclaims memory for processes.",
                "It creates a copy of data that can be restored after loss.",
            ),
            "reliability": (
                "Memory protection can prevent a faulty process from overwriting another's memory.",
                "A recoverable copy lets users restore data after corruption or accidental deletion.",
            ),
        },
    ),
    "input, output and storage devices": (
        "a keyboard",
        "a display",
        {
            "flow": (
                "A keyboard sends data to the computer.",
                "A display receives data from the computer.",
            ),
            "form": (
                "A keyboard captures key presses as input events.",
                "A display presents text or graphics as visible output.",
            ),
        },
    ),
    "processor components and buses": (
        "the control unit",
        "the arithmetic logic unit",
        {
            "function": (
                "It coordinates instruction execution by issuing control signals.",
                "It performs arithmetic and logical operations.",
            ),
            "input": (
                "It receives the current instruction for decoding.",
                "It receives the operand values on which it is to operate.",
            ),
        },
    ),
    "networks, protocols and topologies": (
        "TCP",
        "UDP",
        {
            "delivery": (
                "TCP acknowledges and retransmits data to provide reliable delivery or report connection failure.",
                "UDP sends datagrams without guaranteeing delivery.",
            ),
            "connection": (
                "TCP establishes a connection before exchanging application data.",
                "UDP can send datagrams without first establishing a connection.",
            ),
        },
    ),
    "binary, hexadecimal and arithmetic": (
        "binary notation",
        "hexadecimal notation",
        {
            "base": (
                "Binary is base two, so each place is worth a power of two.",
                "Hexadecimal is base sixteen, so each place is worth a power of sixteen.",
            ),
            "digits": (
                "Binary permits only 0 and 1.",
                "Hexadecimal permits 0 to 9 and A to F.",
            ),
        },
    ),
    "arrays and records": (
        "an array",
        "a record",
        {
            "access": (
                "Access an element by its index.",
                "Access a field by its name.",
            ),
            "types": (
                "All elements have the same data type.",
                "Different fields can have different data types.",
            ),
        },
    ),
    "stacks and queues": (
        "a stack",
        "a queue",
        {
            "insertion": (
                "Push a new item onto the top.",
                "Add a new item at the rear.",
            ),
            "removal": (
                "Remove the most recently added item.",
                "Remove the earliest item still in the queue.",
            ),
        },
    ),
    "linked lists and trees": (
        "a singly linked list",
        "a rooted binary tree",
        {
            "entry": ("Start at the head node.", "Start at the root node."),
            "links": (
                "Each node has a link to the next node, if any.",
                "Each node can have up to two child links.",
            ),
        },
    ),
    "time and space complexity": (
        "time complexity",
        "space complexity",
        {
            "resource": (
                "It measures time or the number of operations.",
                "It measures memory usage.",
            ),
            "growth": (
                "It describes how the time requirement grows with the input size.",
                "It describes how the memory requirement grows with the input size.",
            ),
        },
    ),
    "searching and sorting": (
        "binary search",
        "insertion sort",
        {
            "purpose": (
                "It locates a target in ordered data.",
                "It rearranges the items into order.",
            ),
            "ordering": (
                "The input must be ordered.",
                "It can take an unsorted input.",
            ),
        },
    ),
}

_ABSTRACTION = {
    "model": (
        "State 2 facts about abstraction in a model of a real system, covering what it keeps and what it leaves out.",
        "It keeps details relevant to the purpose of the model.",
        "It leaves out details that do not affect that purpose.",
    ),
    "procedural": (
        "State 2 facts about procedural abstraction, covering what it provides to a caller and what it hides.",
        "It provides the procedure's interface, such as its name and parameters.",
        "It hides the steps the procedure uses to perform the operation.",
    ),
}

_PARALLEL_PROCESSING = {
    "coordination": (
        ("how workers share the work", "what happens when one needs another's result"),
        (
            "Workers execute separate portions of the workload concurrently.",
            "A dependent worker must wait for the required result to become available.",
        ),
    ),
    "overhead": (
        ("how work is assigned", "why combining results can take extra time"),
        (
            "The workload is split into tasks and distributed to available workers.",
            "Workers may need to transfer or synchronise their partial results before they can be combined.",
        ),
    ),
}


def _parallel_processing_stem(aspect: str) -> str:
    (first, second), _ = _PARALLEL_PROCESSING[aspect]
    return f"State 2 facts about parallel processing, covering {first} and {second}."


_ALGORITHM_FACTS = {
    ("floating-point representation", "limitation"): {
        "precision": (
            "State one precision limitation of using binary floating-point representation to store decimal measurements.",
            "Some decimal fractions have no finite binary expansion and must be rounded.",
        ),
        "range": (
            "State one limitation of using a fixed-width exponent in floating-point representation.",
            "A fixed-width exponent limits the range of magnitudes that can be represented.",
        ),
    },
    ("applications and software development", "limitation"): {
        "typical_test_data": (
            "State one limitation of testing booking software using only typical appointment records.",
            "Tests using only typical records may miss faults that occur at boundary values or with invalid input.",
        ),
        "unit_tests": (
            "State one limitation of testing each part of the booking software in isolation.",
            "Testing components in isolation can miss failures when those components exchange data.",
        ),
    },
    ("object-oriented programming", "requirement"): {
        "instantiation": (
            "State what must be defined before a game object can be instantiated in a class-based language.",
            "A class must define the type of the game object.",
        ),
        "encapsulation": (
            "State one requirement for protecting an object's attributes from direct external changes.",
            "Restrict direct access to the attributes, for example by making them private.",
        ),
    },
    ("concurrent processing", "test condition"): {
        "lost_update": (
            "State one test condition that could reveal lost updates to a counter shared by threads.",
            "Run simultaneous increments from different threads and check the final count against the total number of increments.",
        ),
        "contention": (
            "State one test condition that could reveal missing mutual exclusion for a shared device.",
            "Make two tasks request the shared device at the same time and check that only one can use it at once.",
        ),
    },
    ("pathfinding and graph traversal", "limitation"): {
        "breadth_first": (
            "State one limitation of using breadth-first search to find a lowest-cost route on a weighted graph.",
            "Breadth-first search minimises the number of edges, which may not minimise their total weight.",
        ),
        "depth_first": (
            "State one limitation of using depth-first search to find a shortest route.",
            "It can find a longer route first and does not guarantee a shortest route.",
        ),
    },
    ("pathfinding and graph traversal", "precondition"): {
        "dijkstra": (
            "State one condition on edge weights needed for Dijkstra's algorithm to guarantee a shortest route.",
            "All edge weights must be non-negative.",
        ),
        "fresh_traversal": (
            "State how the visited set should be initialised before starting a fresh graph traversal.",
            "The visited set should be empty.",
        ),
    },
    ("algorithm design and trace tables", "validation check"): {
        "initialisation": (
            "State one check to make on the first row of a trace table before tracing a loop.",
            "Check that the variables have their specified initial values.",
        ),
        "assignment": (
            "State one check to make on a variable's trace-table entry immediately after it is assigned.",
            "Check that the recorded value is the result of the assignment.",
        ),
    },
}


def algorithm_recall_options(
    point: str, original_prompt: str
) -> dict[str, tuple[str, str]]:
    for (topic, instruction), options in _ALGORITHM_FACTS.items():
        if topic == point and original_prompt.startswith(
            (
                f"State one {instruction} associated with ",
                f"State one technical {instruction} associated with ",
            )
        ):
            return options
    return {}


def algorithm_recall_points(prompt: str) -> list[str] | None:
    if prompt == (
        "State one reason why speeding up arithmetic alone will not remove every delay "
        "in the fetch-decode-execute cycle."
    ):
        return [
            "The processor may still have to wait for an instruction to arrive from memory before it can execute it."
        ]
    for options in _ALGORITHM_FACTS.values():
        for stem, answer in options.values():
            if stem == prompt:
                return [answer]
    return None


def structure_aspects(syllabus_point: str) -> tuple[str, ...]:
    if syllabus_point == "abstraction":
        return tuple(_ABSTRACTION)
    if syllabus_point == "processor performance and parallel processing":
        return tuple(_PARALLEL_PROCESSING)
    pair = _PAIRS.get(syllabus_point)
    return tuple(pair[2]) if pair else ()


def structure_recall_stem(syllabus_point: str, aspect: str) -> str:
    if syllabus_point == "abstraction":
        return _ABSTRACTION[aspect][0]
    if syllabus_point == "processor performance and parallel processing":
        return _parallel_processing_stem(aspect)
    first, second, _ = _PAIRS[syllabus_point]
    return (
        f"State 2 facts about {_ASPECTS[aspect]}, one for {first} and one for {second}."
    )


def structure_recall_points(prompt: str) -> list[str] | None:
    for stem, specified, hidden in _ABSTRACTION.values():
        if stem == prompt:
            return [specified, hidden]
    for aspect, (_, facts) in _PARALLEL_PROCESSING.items():
        if prompt == _parallel_processing_stem(aspect):
            return list(facts)
    for syllabus_point, (first, second, aspects) in _PAIRS.items():
        for aspect, facts in aspects.items():
            if prompt == structure_recall_stem(syllabus_point, aspect):
                return [
                    f"{term}: {fact}"
                    for term, fact in zip((first, second), facts, strict=True)
                ]
    return None
