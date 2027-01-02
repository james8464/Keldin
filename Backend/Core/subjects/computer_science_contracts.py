# Bounded CS source templates. Inputs are candidate data, never answer keys.
#
# No generated program is executed. Each declared template has fixed semantics;
# the independent solver derives every requested output from these typed inputs.
from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, localcontext
from itertools import pairwise, permutations
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from Backend.Core.numeric_integrity import (
    NUMBER,
    CheckedTextOutput,
    NumericOutput,
    numeric_result,
)
from Backend.Core.subjects.aqa_cpu_derivation import solve_cpu_application
from Backend.Core.subjects.aqa_floating_point import solve_floating_task
from Backend.Core.subjects.aqa_functional_bank import solve_aqa_functional_bank
from Backend.Core.subjects.aqa_media_contracts import solve_media_contract
from Backend.Core.subjects.aqa_paper_one_skeleton import (
    AQA_PAPER_ONE_SKELETON_CREDIT,
    AQA_PAPER_ONE_SKELETON_WORKLOADS,
    solve_paper_one_skeleton,
)
from Backend.Core.subjects.aqa_program_analysis import solve_program_analysis
from Backend.Core.subjects.aqa_sql_derivation import (
    AQA_SQL_NULL_SCOPE,
    solve_booking_relationships,
    solve_booking_rows,
    solve_booking_statement,
    solve_sql_null_task,
    solve_workshop_database,
)
from Backend.Core.subjects.aqa_truth_table import solve_printed_truth_table
from Backend.Core.subjects.ocr_programming_recall import (
    OCR_CONSTRUCT_EXAMPLE_SCOPE,
    construct_definition_points,
    construct_example_points,
    definition_scope,
)
from Backend.Core.subjects.ocr_structure_recall import (
    OCR_ALGORITHM_RECALL_SCOPE,
    OCR_STRUCTURE_RECALL_SCOPE,
    algorithm_recall_points,
    structure_recall_points,
)

AQA_ADJACENCY_MATRIX_SCOPE = "aqa-adjacency-matrix-rows"
AQA_ADJACENCY_MATRIX_CELLS_SCOPE = "aqa-adjacency-matrix-cells"
AQA_RECURSIVE_TRACE_SCOPE = "aqa-recursive-trace"
AQA_RECURSIVE_CALLS_SCOPE = "aqa-recursive-call-arguments"
AQA_CIRCULAR_DEQUEUE_SCOPE = "aqa-circular-array-dequeue-v1"
AQA_CIRCULAR_REUSE_SCOPE = "aqa-circular-array-reuse-v1"
AQA_SOFTWARE_CLASSIFICATION_SCOPE = "aqa-software-classification-v1"
AQA_SOFTWARE_PURPOSE_SCOPE = "aqa-software-purpose-contrast-v1"
AQA_COMPRESSION_REASONS_SCOPE = "aqa-compression-reasons-v1"
AQA_LOSSLESS_CONSEQUENCE_SCOPE = "aqa-lossless-consequence-v1"
_COMPRESSION_REASONS_TASK = "State two reasons why data is compressed."
_LOSSLESS_TASK = "Explain why lossless compression may be required for {data}."
_COMPRESSION_DATA = {
    "medical scan images": (
        "Preserving every original image detail gives the clinician the same diagnostic information to inspect.",
        "No diagnostic detail from the medical scan is discarded, so a clinician can inspect an exact reconstruction;",
    ),
    "executable software backups": (
        "Restoring the same instruction bytes avoids corruption or a change to the executable's behaviour.",
        "Every instruction byte in the executable software backup is restored exactly; a changed or missing byte could corrupt the program or alter its behaviour;",
    ),
    "archived financial records": (
        "Restoring every value unchanged preserves the accuracy needed to audit and reconcile the records later.",
        "Every value in the archived financial records is restored exactly, preserving the accuracy required for later audit and reconciliation;",
    ),
}
AQA_IPV4_APPROACHES_SCOPE = "aqa-ipv4-approaches-v1"
_IPV4_APPROACHES_STEM = (
    r"A (?:Regional University|Logistics Company|Hospital Group) is expanding "
    r"a large network while public IPv4 addresses remain scarce\."
)
_IPV4_APPROACHES_TASK = (
    "Explain the purpose and one operating mechanism of each of these six "
    "approaches: private addressing, network address translation (NAT), "
    "DHCP, IPv6, subnetting and firewalls."
)
AQA_CENTRAL_NETWORK_SCOPE = "aqa-central-network-v1"
_CENTRAL_NETWORK_STEM = r"A (?:College|Design Studio|Medical Practice) must revoke access when staff leave and recover shared files after a workstation fails\."
_CENTRAL_NETWORK_TASK = "Explain why a client-server network would be more suitable than a peer-to-peer network for managing staff access and backing up shared files. Compare both tasks."
AQA_LEGAL_SCENARIO_SCOPE = "aqa-legal-scenario-v1"
_LEGAL_SCENARIO_TASK = (
    r"Explain why laws governing (facial-recognition services|"
    r"generative artificial intelligence|automated recruitment systems) "
    r"can be difficult to write and enforce\."
)
AQA_FUNCTIONAL_BASE_SCOPE = "aqa-functional-list-base-v1"
AQA_FUNCTIONAL_RESULT_SCOPE = "aqa-functional-list-result-v1"
AQA_FUNCTIONAL_PATTERN_SCOPE = "aqa-functional-list-pattern-v1"
AQA_PARTIAL_APPLICATION_SCOPE = "aqa-functional-partial-application-v1"
AQA_FUNCTIONAL_PURITY_SCOPE = "aqa-functional-list-purity-v1"

_FUNCTIONAL_LITERAL_PROGRAM = (
    r"(?P<name>sumPositive|totalPositive|addPositives) \[\] = 0\n"
    r"(?P=name) \(x:xs\) =\n"
    r"    \(if x > 0 then x else 0\) \+ (?P=name) xs"
)
_FUNCTIONAL_PAPER_STEM = "Program 1 is written in a functional language and uses pattern matching over an immutable list."
AQA_LANGUAGE_LEVELS_SCOPE = "aqa-language-levels-comparison-v1"
AQA_BINARY_TREE_PROPERTIES_SCOPE = "aqa-bank-tree-properties-v1"
AQA_BINARY_TREE_INORDER_SCOPE = "aqa-bank-inorder-v1"
AQA_BINARY_TREE_STACK_SCOPE = "aqa-bank-tree-stack-v1"
AQA_GRAPH_TREE_CONTRAST_SCOPE = "aqa-bank-graph-tree-contrast-v1"
AQA_QUEUE_STACK_REVERSE_SCOPE = "aqa-bank-queue-stack-reverse-v1"
AQA_QUEUE_STORAGE_COMPARE_SCOPE = "aqa-bank-queue-storage-compare-v1"
AQA_LINEAR_PROBING_SCOPE = "aqa-linear-probing-insert-v1"
AQA_HASH_LOAD_SCOPE = "aqa-linear-probing-load-v1"
_ORIGINAL_ALGORITHMS_STEM = (
    "A data service stores records either in a hash table or in an ordered list."
)
AQA_PAPER_ONE_ALGORITHMS_STEM = (
    _ORIGINAL_ALGORITHMS_STEM
    + " The list is in ascending key order. An import appends one record at the end. All keys, including the imported key, are distinct."
)
AQA_PAPER_ONE_INDEX_STEM = (
    "A report displays records in descending adjusted-value order. "
    "A separate identifier index is used to locate records."
)
_AQA_PAPER_ONE_INDEX_TASK = "State the condition that must be true of the identifier index before binary search can be used."
_AQA_PAPER_ONE_INDEX_SCOPE = "aqa-paper1-index-search-v1"
_AQA_PAPER_ONE_ADD_STEM = re.compile(
    r"The ADD command must accept an unused integer identifier, one of "
    r"([A-Z]+(?:, [A-Z]+){2}), and a value from 0 to 100\."
)
_AQA_PAPER_ONE_VALIDATION_TASK = (
    "The identifier has already been validated. "
    "Write code that accepts a category from {categories}, ignoring case and "
    "surrounding spaces, and a number supplied as text. Return True for an "
    "allowed category and an integer from 0 to 100 inclusive. Return False otherwise."
)
_AQA_PAPER_ONE_BOUNDARY_TASK = (
    "Design one test case at or immediately outside either boundary of the numeric range. "
    "Give a valid category, the number as text and the expected Boolean result."
)
_AQA_PAPER_ONE_VALIDATION_SCOPE = "aqa-paper1-add-validation-v1"
_AQA_PAPER_ONE_BOUNDARY_SCOPE = "aqa-paper1-add-boundary-v1"
_AQA_PAPER_ONE_DECOMPOSITION_TASK = (
    "Define the term decomposition as used in computational thinking."
)
_AQA_PAPER_ONE_DECOMPOSITION_SCOPE = "aqa-paper1-decomposition-v1"
_AQA_PAPER_ONE_DFS_TASK = "State the purpose of a depth-first traversal of a graph."
_AQA_PAPER_ONE_CYCLE_TASK = "Using AL, identify one simple cycle and explain why it proves that this graph is not a tree."
_AQA_PAPER_ONE_BASE_TASK = "Describe the base case in reachable that returns True."
_AQA_PAPER_ONE_DFS_SCOPE = "aqa-paper1-traversal-purpose-v1"
AQA_PAPER_ONE_CYCLE_SCOPE = "aqa-paper1-printed-cycle-v1"
_AQA_PAPER_ONE_BASE_SCOPE = "aqa-paper1-reachable-base-v1"
_AQA_PAPER_ONE_TIMING_STEM = "Two algorithms solve the same problem. Algorithm X is O(n log n) and Algorithm Y is O(n²)."
_AQA_PAPER_ONE_TIMING_TASK = (
    "Write a program to compare algorithms X and Y for a supplied input size n. "
    "The function run_X(data) runs algorithm X and run_Y(data) runs algorithm Y. "
    "The function make_data(n) supplies the input, and timer() returns a monotonic "
    "time in seconds. Run five comparable trials of each algorithm, using fresh "
    "copies of the same data. Output both mean elapsed times and identify the faster "
    "algorithm, or report a tie if the means are equal. Use a programming language "
    "or unambiguous executable pseudocode."
)
_AQA_PAPER_ONE_TIMING_LIMIT = (
    "A single run on one input found X faster than Y. A student predicts X will be faster on every run for every input of this size. "
    "State one limitation of the evidence for this claim. You may refer to the trial or the stated time complexities."
)
AQA_PAPER_ONE_TIMING_SCOPE = "aqa-paper1-comparable-timing-v1"
_AQA_PAPER_ONE_TIMING_LIMIT_SCOPE = "aqa-paper1-timing-limitation-v1"
AQA_PAPER_ONE_FSM_TRANSITIONS_SCOPE = "aqa-paper1-fsm-transitions-v1"
AQA_PAPER_ONE_FSM_DETERMINISM_SCOPE = "aqa-paper1-fsm-determinism-v1"
_AQA_PAPER_ONE_CLASS_STEM = re.compile(
    r"The Skeleton Program represents each item using the ([A-Z][A-Za-z0-9]{0,40}) class\."
)
_AQA_PAPER_ONE_CLASS_SCOPE = "aqa-paper1-skeleton-class-v1"
_AQA_PAPER_ONE_ENCAPSULATION_SCOPE = "aqa-paper1-skeleton-encapsulation-v1"
_AQA_PAPER_ONE_CONVERSION_STEM = (
    "This function does not replace adjusted_value(record) in the Skeleton Program. "
    "THRESHOLD is a positive integer and MULTIPLIER is an integer greater than 1. raw_value is a string or None."
)
_AQA_PAPER_ONE_CONVERSION_CODE = "def parse_adjusted_value(raw_value):\n    # Return None if raw_value is malformed.\n    pass"
_AQA_PAPER_ONE_CONVERSION_TASK = (
    "Complete parse_adjusted_value. Convert raw_value to an integer, return None if conversion fails, "
    "return the converted value multiplied by MULTIPLIER when it is at least THRESHOLD, and otherwise "
    "return the converted integer value."
)
_AQA_PAPER_ONE_CONVERSION_BOUNDARY = (
    "Design one test case that would detect a fault where the multiplier is applied only to values "
    "strictly greater than THRESHOLD. Give the input and the expected return value."
)
_AQA_PAPER_ONE_CONVERSION_SCOPE = "aqa-paper1-parse-value-v1"
_AQA_PAPER_ONE_CONVERSION_BOUNDARY_SCOPE = "aqa-paper1-parse-boundary-v1"
_AQA_PAPER_ONE_FSM_TASKS = {
    AQA_PAPER_ONE_FSM_TRANSITIONS_SCOPE: (
        "Complete the missing transitions in the supplied state-transition table.",
        "analyse",
        2,
        (),
    ),
    "aqa-paper1-fsm-odd-regex-v1": (
        "Write a regular expression for the binary strings accepted by this validator.",
        "analyse",
        2,
        (
            "Requires an initial 1 and allows only binary symbols thereafter;",
            "Requires pairs of further 1s, with any number of 0s between or around the pairs;",
        ),
    ),
    "aqa-paper1-fsm-prefix-v1": (
        "Explain why the strings 01 and 10 give different results although each contains one 1.",
        "analyse",
        2,
        (
            "There is no transition from S0 on 0, so 01 is rejected;",
            "In 10 the 1 reaches S1 and the 0 loops at S1, so the string is accepted;",
        ),
    ),
    "aqa-paper1-fsm-regex-v1": (
        "Write a regular expression that accepts exactly the same strings as the finite-state machine.",
        "analyse",
        2,
        (
            "Requires an initial 1 and allows only binary symbols thereafter;",
            "Rejects an odd number of 0s and accepts all continuations with an even number of 0s, with 1s anywhere;",
        ),
    ),
    "aqa-paper1-fsm-examples-v1": (
        "State two test strings: one accepted and one rejected by the finite-state machine.",
        "analyse",
        2,
        ("Valid accepted string;", "Valid rejected string;"),
    ),
    "aqa-paper1-fsm-loop-v1": (
        "State what a self-loop does in a state-transition diagram.",
        "retrieve",
        1,
        ("Consumes the labelled input without changing the current state;",),
    ),
    AQA_PAPER_ONE_FSM_DETERMINISM_SCOPE: (
        "State whether a deterministic finite-state machine may have two transitions with the same input from one state.",
        "retrieve",
        1,
        ("No;",),
    ),
    "aqa-paper1-fsm-leading-zero-v1": (
        "Explain why an input beginning with 0 is rejected, but a 0 after the initial 1 can be processed by this machine.",
        "analyse",
        2,
        (
            "S0 has no transition on 0, so a leading 0 cannot be consumed;",
            "After the initial 1, S1 has a transition on 0 to S2;",
        ),
    ),
    "aqa-paper1-fsm-purpose-v1": (
        "State one reason for representing validation rules as a finite-state machine.",
        "retrieve",
        1,
        (
            "Accept any valid reason, such as unambiguous transitions, systematic testing of reachable states or bounded memory for tracking the current state;",
        ),
    ),
    "aqa-paper1-fsm-full-input-v1": (
        "Trace input 12. Explain why reaching an accepting state on the first symbol does not accept the complete input.",
        "trace",
        3,
        (
            "S0 goes to S1 when it reads the first symbol, 1;",
            "There is no transition for 2, so the machine cannot consume it;",
            "The complete input can be accepted only if every symbol is consumed and the last state is accepting;",
        ),
    ),
}
_AQA_PAPER_ONE_RECURSION_BASE_SCOPE = "aqa-paper1-recursion-purpose-v1"
_AQA_PAPER_ONE_RECURSION_LIMIT_SCOPE = "aqa-paper1-recursion-no-base-v1"
_AQA_PAPER_ONE_ALGORITHMS = {
    "collision": (
        "Explain why two different keys can produce the same hash value.",
        "explain",
        ("There can be more possible keys than available table indices;",),
        (
            "If the set of keys is larger than the set of indices, at least two keys must map to the same index.",
        ),
    ),
    "chain": (
        "A hash table uses a linked list at each index. Describe how to add a record at the front of the correct list, including when that list is empty.",
        "explain",
        (
            "Hash the record key to find the index;",
            "Create a node containing the record;",
            "Link the node to the previous head, using a null link for an empty list;",
            "Replace the head at this index with a pointer to the new node;",
        ),
        (
            "Compute the bucket from the key and allocate a record node.",
            "Set its next link to the current head, which may be null, before changing the bucket to point to this node.",
        ),
    ),
    "cluster": (
        "Explain why a poor hash function may make some searches as slow as a linear search.",
        "explain",
        ("If all keys map to one index, a search may examine every record;",),
        (
            "Under extreme clustering a failed lookup can visit all n records even with many unused buckets.",
        ),
    ),
    "binary-stop": (
        "State how a binary search detects that the target is absent.",
        "retrieve",
        ("The lower bound exceeds the upper bound of the inclusive search interval;",),
        ("When the remaining interval contains no records, no candidate key remains.",),
    ),
    "stable": (
        "Explain why a bubble sort that swaps only strictly out-of-order pairs is stable.",
        "explain",
        (
            "Equal keys are never swapped, so they retain their original relative order;",
        ),
        (
            "A pair can reverse its order only by being swapped when adjacent. Equal keys never satisfy the swap condition.",
        ),
    ),
    "lookup": (
        "Explain why a record can normally be found more quickly in a hash table than in an ordered list.",
        "explain",
        ("A hash function gives direct access to the expected storage location;",),
        (
            "The hash gives the likely slot directly, so with well-distributed keys and a modest load, lookup takes expected constant time.",
            "Even an ordered array using binary search needs comparisons to narrow the interval; collisions can make hashing slower in the worst case.",
        ),
    ),
    "insert": (
        "A fixed-size hash table uses linear probing, trying the next slot, wrapping to the first slot after the last. "
        "A lookup ends at an empty slot. Explain why insertion of a new key must start at its hash index "
        "and use the first empty slot. Justify why wrapping is necessary and how to prove all slots are occupied.",
        "explain",
        (
            "Use the hash of the key as the starting index because lookup follows the same probe sequence;",
            "Skipping the first empty slot would make lookup stop before reaching the new key;",
            "Wrapping is needed because there may be free slots before the starting index;",
            "Report that the table is full if every slot has been checked without success: returning to the start in unit steps proves no slot was missed;",
        ),
        (
            "Insertion and lookup must begin at the same hash index to follow the same search path.",
            "Insert at the first empty slot because leaving a gap makes lookup fail early.",
            "The only available space may lie between the start of the array and the hash index.",
            "Advancing one slot at a time with wraparound visits every index exactly once before repeating. Returning to the start without finding space proves the table is full.",
        ),
    ),
    "load": (
        "Explain why looking up a record may take longer as this hash table fills.",
        "explain",
        ("More occupied slots can mean more probes before reaching the key;",),
        (
            "A fuller table can have longer clusters of occupied slots, so a sequence of probes may need to inspect more slots before finding the key.",
        ),
    ),
    "linear": (
        "Explain why linear search has time complexity O(n).",
        "explain",
        ("In the worst case every item is examined once;",),
        (
            "A missing key or a key in the last position requires examining all n items.",
        ),
    ),
    "binary": (
        "Explain why binary search has time complexity O(log n).",
        "explain",
        ("Each comparison discards half of the remaining search interval;",),
        (
            "Each comparison reduces the interval to at most half, so reaching a single entry takes at most logarithmically many comparisons.",
        ),
    ),
    "search-comparison": (
        "Explain why the worst-case time complexity of linear search is O(n) but that of binary search on an ordered list is O(log n).",
        "explain",
        (
            "In the worst case every item is examined once;",
            "Each comparison discards half of the remaining search interval;",
        ),
        (
            "An absent key can require all n comparisons in a sequential scan.",
            "Binary search eliminates half of the sorted candidates at each step, requiring logarithmically many comparisons.",
        ),
    ),
    "unordered": (
        "State one advantage of linear search over binary search.",
        "retrieve",
        ("The records do not need to be ordered;",),
        ("Linear search works without sorting the records first.",),
    ),
    "linear-stop": (
        "State when a linear search for a single matching record can stop early.",
        "retrieve",
        ("The search may stop as soon as the first matching record is found;",),
        ("One hit satisfies the request, so subsequent records need not be checked.",),
    ),
    "binary-interval": (
        "State what happens to the search interval in binary search when the middle key is smaller than the target in an ascending list.",
        "retrieve",
        ("The interval is reduced to the keys after the middle key;",),
        ("Set the lower bound to the position immediately after the midpoint.",),
    ),
    "bubble-stop": (
        "Explain why bubble sort can stop after a complete pass with no swaps.",
        "explain",
        ("Every adjacent pair is already in order, so the list is sorted;",),
        (
            "A full pass checks each neighbouring pair. With no inversion, transitivity gives the required order for the whole list.",
        ),
    ),
    "merge": (
        "Explain why merge sort is considered tractable.",
        "explain",
        (
            "Its polynomial/log-linear time complexity is practical for realistic input sizes;",
        ),
        (
            "The recursion has logarithmically many levels, each taking linear time to merge; O(n log n) is bounded by a polynomial.",
        ),
    ),
}


def aqa_algorithm_task(name: str) -> tuple[str, list[str]]:
    """Publish the fixed task and its credit, keeping solver reasoning separate."""
    prompt, _, points, _ = _AQA_PAPER_ONE_ALGORITHMS[name]
    return prompt, list(points)


_IMPORTED_RECORD_PASSES = re.compile(
    r"Deduce how many bubble-sort passes contain a swap when restoring the list after the import\. "
    r"Each pass compares adjacent keys from left to right\. Of the ([1-9][0-9]{1,2}) records "
    r"now in the list, exactly ([1-9][0-9]{0,2}) have smaller keys than the new record\."
)
_AQA_BUBBLE_PASSES = re.compile(
    r"State the maximum number of passes needed to bubble-sort a list containing ([1-9][0-9]{0,5}) items\."
)
AQA_BUBBLE_PASSES_SCOPE = "aqa-paper1-bubble-passes-v1"
AQA_PAPER_ONE_ALGORITHM_WORKLOADS = {
    f"aqa-paper1-{name}-v1": (
        operation,
        "standard" if len(credit) > 1 else "low",
        len(credit),
        prompt,
    )
    for name, (prompt, operation, credit, _) in _AQA_PAPER_ONE_ALGORITHMS.items()
} | {
    **AQA_PAPER_ONE_SKELETON_WORKLOADS,
    _AQA_PAPER_ONE_CONVERSION_SCOPE: (
        "transform",
        "standard",
        7,
        "convert the input and apply the inclusive adjustment",
    ),
    _AQA_PAPER_ONE_CONVERSION_BOUNDARY_SCOPE: (
        "design",
        "low",
        1,
        "distinguish inclusive and strict threshold comparisons",
    ),
    _AQA_PAPER_ONE_CLASS_SCOPE: (
        "retrieve",
        "low",
        1,
        "identify the paradigm used by the printed class",
    ),
    _AQA_PAPER_ONE_ENCAPSULATION_SCOPE: (
        "analyse",
        "low",
        2,
        "explain how controlled field access protects the record",
    ),
    **{
        scope: (operation, "low", marks, task)
        for scope, (task, operation, marks, _) in _AQA_PAPER_ONE_FSM_TASKS.items()
    },
    AQA_BUBBLE_PASSES_SCOPE: (
        "analyse",
        "low",
        1,
        "deduce bubble-sort passes using the printed list and ordering constraints",
    ),
    _AQA_PAPER_ONE_INDEX_SCOPE: (
        "retrieve",
        "low",
        1,
        "state how the identifier index must be ordered",
    ),
    _AQA_PAPER_ONE_VALIDATION_SCOPE: (
        "program",
        "standard",
        4,
        "implement the two validation conditions",
    ),
    _AQA_PAPER_ONE_BOUNDARY_SCOPE: (
        "design",
        "low",
        1,
        "give one complete boundary test",
    ),
    _AQA_PAPER_ONE_DECOMPOSITION_SCOPE: (
        "retrieve",
        "low",
        2,
        "recall how decomposition divides a problem for separate work",
    ),
    _AQA_PAPER_ONE_DFS_SCOPE: (
        "retrieve",
        "low",
        1,
        "recall the purpose of depth-first traversal",
    ),
    AQA_PAPER_ONE_CYCLE_SCOPE: (
        "analyse",
        "low",
        2,
        "locate a cycle and distinguish the graph from a tree",
    ),
    _AQA_PAPER_ONE_BASE_SCOPE: (
        "analyse",
        "low",
        1,
        "locate the terminating condition in the code",
    ),
    AQA_PAPER_ONE_TIMING_SCOPE: (
        "program",
        "high",
        12,
        "write a complete timing program and combine its results into a decision",
    ),
    _AQA_PAPER_ONE_TIMING_LIMIT_SCOPE: (
        "judge",
        "low",
        1,
        "state one limitation of a single timing comparison",
    ),
    _AQA_PAPER_ONE_RECURSION_BASE_SCOPE: (
        "explain",
        "low",
        2,
        "explain how the base case ends recursion",
    ),
    _AQA_PAPER_ONE_RECURSION_LIMIT_SCOPE: (
        "analyse",
        "low",
        1,
        "derive the effect of removing the termination case",
    ),
}


def aqa_paper_one_validation_categories(stem: object) -> tuple[str, ...]:
    match = _AQA_PAPER_ONE_ADD_STEM.fullmatch(str(stem))
    if match is None:
        return ()
    categories = tuple(match[1].split(", "))
    return categories if len(set(categories)) == len(categories) else ()


def aqa_paper_one_record_class(stem: object) -> str | None:
    match = _AQA_PAPER_ONE_CLASS_STEM.fullmatch(str(stem))
    return match[1] if match else None


AQA_HASH_STEM = (
    "Integer keys are stored in a fixed-size hash table with linear probing."
)
AQA_HASH_STEMS = (
    AQA_HASH_STEM,
    *(
        f"{AQA_HASH_STEM} For a key k, the initial index is k MOD {size} in a table of {size} slots."
        for size in (7, 11, 13, 17, 19, 23)
    ),
)
AQA_LINEAR_PROBING_TASK = (
    "Describe how to insert a new key into a hash table using linear probing. "
    "Include collision handling and the full-table case."
)
AQA_HASH_LOAD_TASK = "Explain why a hash table that is almost full can have slow insertion and search operations."
_SOFTWARE_CLASSIFICATION_TASK = (
    "Complete Figure 1 by naming the two missing categories of software."
)
AQA_SOFTWARE_PURPOSE_TASK = (
    "Explain one difference in purpose between the two numbered categories of software in Figure 1. "
    "You do not need to name specific software products."
)
_LEGACY_SOFTWARE_PURPOSE_TASK = (
    "Explain one difference in purpose between utility software and application software. "
    "You do not need to name specific software products."
)
AQA_LANGUAGE_LEVELS_TASK = (
    "Compare developing a program in assembly language and in a high-level language. "
    "Explain how the level of abstraction affects hardware control, development effort "
    "and portability. Explain why successful translation cannot replace testing in either language."
)
_TREE_STEM = "A rooted binary tree is supplied as parent/child links. A missing link is marked none."
_TREE_PROPERTIES_TASK = "State two characteristics of a rooted binary tree. Give the number of parents of each non-root node and the maximum number of children of any node."
_TREE_INORDER_TASK = (
    "State the in-order traversal of the supplied tree. "
    "Give the first four visits, then the remaining three."
)
AQA_TREE_STACK_TASK = (
    "Analyse the supplied tree to find the minimum stack capacity for the first left descent. "
    "Each node is pushed before following its left link. Justify the capacity by identifying "
    "the nodes held together before the first visit."
)
AQA_GRAPH_TREE_TASK = (
    "Analyse a copy of the original graph with vertex E added and the listed edges unchanged. "
    "Give two reasons why it is not a tree. Support each reason with specific vertices or edges."
)
AQA_TWO_STEP_MATRIX_TASK = (
    "Complete rows A and B of the adjacency matrix for a new graph on the same vertices. "
    "Two distinct vertices are linked in the new graph if and only if a path of exactly two edges "
    "joins them in the original graph. Use column order A, B, C, D and 1 for a link, 0 otherwise."
)
_QUEUE_REVERSE_TASK = "Explain how to reverse this same queue using a stack."
_QUEUE_STORAGE_COMPARE_TASK = (
    "Discuss advantages and disadvantages: dynamic vs static. Justify your choice."
)
AQA_CIRCULAR_QUEUE_STEM = (
    "A fixed-capacity circular queue uses an array, a front pointer and a count."
)
AQA_CIRCULAR_QUEUE_STEMS = (
    AQA_CIRCULAR_QUEUE_STEM,
    *(
        f"A circular queue uses {'an' if size == 8 else 'a'} {size}-slot array, a front pointer and a count."
        for size in (5, 8, 10, 12, 16, 20)
    ),
)
# Retain recognition of the previously printed stem without selecting it for new papers.
_CIRCULAR_QUEUE_INPUTS = (
    *AQA_CIRCULAR_QUEUE_STEMS,
    "A circular queue uses a 8-slot array, a front pointer and a count.",
)
AQA_CIRCULAR_DEQUEUE_CREDIT = (
    "1 mark: if count is zero, report underflow and stop without changing the queue.",
    "1 mark: Save the item at the current front index for a non-empty queue.",
    "1 mark: Advance front by one, wrapping modulo the array capacity.",
    "1 mark: Decrease count by one and return the saved item. A count of zero now means the queue is empty.",
)
AQA_CIRCULAR_DEQUEUE_TASK = (
    "Describe a safe dequeue operation for this circular queue, including how "
    "an empty queue is handled."
)
AQA_CIRCULAR_REUSE_TASK = "Explain why a circular queue can use a fixed array more effectively than a linear queue."
AQA_CIRCULAR_REUSE_REASONING = (
    "Dequeuing frees entries behind the current front. Appending at the "
    "physical end wraps the insertion index and can reuse those entries.",
    "The count decides if the queue is full, so reaching the final array "
    "index does not force either a false overflow or a shift of live entries.",
)


def aqa_circular_dequeue_task(stem: object, prompt: object) -> bool:
    return stem in _CIRCULAR_QUEUE_INPUTS and prompt == AQA_CIRCULAR_DEQUEUE_TASK


def aqa_circular_reuse_task(stem: object, prompt: object) -> bool:
    return stem in _CIRCULAR_QUEUE_INPUTS and prompt == AQA_CIRCULAR_REUSE_TASK


def aqa_structure_credit_matches(scope: str, points: list[str]) -> bool:
    # This is deliberately limited to the supported template's reviewed
    # credit rows. A change to the rubric requires reviewing the contract too.
    # The dequeue scheme is procedural. Saving after advancing would remove the wrong item.
    if scope == AQA_CIRCULAR_DEQUEUE_SCOPE:
        return tuple(point.strip() for point in points) == AQA_CIRCULAR_DEQUEUE_CREDIT
    published = {
        **AQA_PAPER_ONE_SKELETON_CREDIT,
        _AQA_PAPER_ONE_CONVERSION_SCOPE: {
            "1 mark: converts raw_value to an integer, for example with int(raw_value);",
            "1 mark: handles both invalid integer text and a None input without raising an error. Accept validation or exception handling that covers both;",
            "1 mark: returns None for either failed conversion;",
            "1 mark: distinguishes values below THRESHOLD from those at or above it. Accept an equivalent comparison, including the inverse condition;",
            "1 mark: calculates the adjusted value by multiplying the converted integer by MULTIPLIER. Accept a precomputed adjusted value;",
            "1 mark: returns the adjusted value at or above THRESHOLD. Accept a single return or separate returns;",
            "1 mark: returns the unadjusted converted integer below THRESHOLD;",
        },
        _AQA_PAPER_ONE_CONVERSION_BOUNDARY_SCOPE: {
            "Pass the string representation of THRESHOLD and expect THRESHOLD * MULTIPLIER. Accept symbolic answers or the matching string and result using the supplied constants;",
        },
        _AQA_PAPER_ONE_CLASS_SCOPE: {"Object-oriented programming;"},
        _AQA_PAPER_ONE_ENCAPSULATION_SCOPE: {
            "1 mark: restrict category changes to a method or property so callers cannot write directly;",
            "1 mark: check membership of the permitted list before accepting a new category. Accept equivalent validation;",
        },
        **{
            scope: set(points)
            for scope, (_, _, _, points) in _AQA_PAPER_ONE_FSM_TASKS.items()
        },
        _AQA_PAPER_ONE_INDEX_SCOPE: {"The index must be ordered by identifier;"},
        _AQA_PAPER_ONE_VALIDATION_SCOPE: {
            "Input is normalised consistently;",
            "Membership of the allowed categories is tested;",
            "The text must represent an integer satisfying both inclusive bounds;",
            "Returns True when both inputs are valid and False otherwise;",
        },
        _AQA_PAPER_ONE_BOUNDARY_SCOPE: {
            "With a valid category, accept the string for 0 or 100 with True, "
            "or the string for -1 or 101 with False. Require both inputs and the expected result;",
        },
        _AQA_PAPER_ONE_DECOMPOSITION_SCOPE: {
            "Breaking a complex problem into smaller sub-problems;",
            "Each sub-problem can be solved or developed separately;",
        },
        _AQA_PAPER_ONE_DFS_SCOPE: {
            "To visit or search all reachable vertices by following a path as far as possible before backtracking;",
        },
        _AQA_PAPER_ONE_BASE_SCOPE: {"The current vertex is the target vertex;"},
        AQA_PAPER_ONE_TIMING_SCOPE: {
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
        },
        _AQA_PAPER_ONE_TIMING_LIMIT_SCOPE: {
            "Award one mark for either a trial limitation or a limit of the complexity evidence. A concise statement suffices. Accept that only one input was tested, that there were no repeated comparable trials or that caching, background activity or timer variation may affect a run. "
            "Alternatively, Big O describes growth as input size increases and omits constant factors and lower-order terms, so it does not rule out Y being faster at this input size;",
        },
        _AQA_PAPER_ONE_RECURSION_BASE_SCOPE: {
            "It supplies a result without another recursive call;",
            "It ensures that the recursion terminates;",
        },
        _AQA_PAPER_ONE_RECURSION_LIMIT_SCOPE: {
            "Calls continue until a recursion-depth or stack-overflow error occurs;",
        },
        **{
            f"aqa-paper1-{name}-v1": set(credit)
            for name, (_, _, credit, _) in _AQA_PAPER_ONE_ALGORITHMS.items()
        },
        AQA_CIRCULAR_REUSE_SCOPE: {
            "Positions freed at the beginning can be reused after the rear wraps.",
            "This avoids a false full condition at the final index or shifting existing items.",
        },
        AQA_LINEAR_PROBING_SCOPE: {
            "Apply the hash function to obtain the initial index.",
            "If occupied, inspect successive indices with wraparound until an empty slot is found.",
            "Store the key at that empty slot.",
            "Detect that all slots have been checked and report a full table rather than looping forever.",
        },
        AQA_HASH_LOAD_SCOPE: {
            "Collisions produce long clusters of occupied slots.",
            "Many probes may be needed, approaching linear rather than expected constant-time access.",
        },
        AQA_BINARY_TREE_PROPERTIES_SCOPE: {
            "Each non-root node has exactly one parent.",
            "Each node has at most two children.",
        },
        AQA_BINARY_TREE_STACK_SCOPE: {
            "The minimum capacity is three nodes.",
            "Identify the root, its left child and that child’s left child by their printed labels. All three are pushed before any is popped.",
        },
        AQA_SOFTWARE_PURPOSE_SCOPE: {
            "Utility software maintains, protects or configures the computer system;",
            "Application software helps a user perform a specific task;",
        },
        AQA_GRAPH_TREE_CONTRAST_SCOPE: {
            "Name a cycle using the listed edges and explain that a tree must be acyclic.",
            "E has no incident edges, so the graph is disconnected whereas a tree must be connected.",
        },
        AQA_QUEUE_STACK_REVERSE_SCOPE: {
            "Dequeue each item and push it onto the stack.",
            "Once the queue is empty, pop each item from the stack and enqueue it in the same queue. The last item removed is the first put back.",
        },
        AQA_SQL_NULL_SCOPE: {"The error is using equality to test for NULL."},
        AQA_FUNCTIONAL_BASE_SCOPE: {"The empty-list pattern returns 0;"},
        AQA_FUNCTIONAL_PATTERN_SCOPE: {
            "Separate patterns distinguish a base case from a recursive case;",
            "The matching pattern selects the corresponding result or recursive expression;",
        },
        AQA_FUNCTIONAL_PURITY_SCOPE: {
            "1 mark: the result depends only on the supplied immutable list and the function does not modify external state;",
            "1 development mark: the same input therefore always produces the same output and evaluating the function has no side effects;",
        },
        AQA_COMPRESSION_REASONS_SCOPE: {
            "Less secondary-storage capacity is required;",
            "Less data must be transmitted, reducing transfer time or bandwidth use;",
        },
        AQA_IPV4_APPROACHES_SCOPE: {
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
        },
        AQA_CENTRAL_NETWORK_SCOPE: {
            "AO1 (1 mark) A server manages shared accounts or resources for clients;",
            "AO2 (1 mark) Disabling a departing employee's server account blocks access to shared files in one step, whereas separate permissions on peers may remain active;",
            "AO2 (1 mark) A server backup can restore shared files after a workstation fails, whereas a file held only on the failed peer may be lost;",
        },
        AQA_LEGAL_SCENARIO_SCOPE: {
            "Technology and its uses change faster than legislation;",
            "Services and data cross national jurisdictions with different laws;",
            "Technical behaviour, responsibility or harm can be difficult to prove;",
        },
        AQA_LANGUAGE_LEVELS_SCOPE: {
            "Assembly can name registers directly, giving finer control than a high-level language that delegates register allocation to a translator (1 mark).",
            "A high-level statement can express several assembly instructions, so fewer implementation details need to be written (1 mark).",
            "Assembly targets a specific instruction set, whereas a suitable translator can generate code for another processor from the same high-level source (1 mark).",
            "Both translators can accept a valid instruction or expression that implements the wrong algorithm, so behaviour must still be tested (1 mark).",
        },
        AQA_QUEUE_STORAGE_COMPARE_SCOPE: {
            "Award up to three marks for distinct relevant comparisons. A linked queue can grow without reserving maximum capacity. A fixed array can fill up.",
            "Linked nodes can be released when empty. A fixed array retains space but can reuse it on each refill without repeated allocation.",
            "Also accept per-node reference space, allocation time, possible fragmentation and other valid trade-offs. Do not double count a reversed comparison.",
            "One further mark for justifying either choice using likely size or refill frequency, for example frequent refills favour reusing a fixed array if the maximum size is known.",
        },
    }
    accepted = published.get(scope)
    if accepted is None:
        return False
    return (
        len(points) == len(accepted) and {point.strip() for point in points} == accepted
    )


def aqa_lossless_credit_matches(steps: list[str], points: list[str]) -> bool:
    return len(steps) == 2 and any(
        steps[1] == reason
        and points == ["The original data can be reconstructed exactly;", consequence]
        for reason, consequence in _COMPRESSION_DATA.values()
    )


# Columns are state, destination on 0, and destination on 1. A dash rejects.
AQA_PARITY_STEMS = (
    "A validator accepts binary strings that begin with 1 and contain an even number of 0 digits.",
    "A validator accepts binary strings that begin with 1 and contain an odd number of 1 digits in total.",
)


def aqa_parity_table(toggle: int) -> list[list[str]]:
    # After the first 1 the machine accepts. Only the counted symbol changes parity.
    return [
        ["S0 (start)", "-", "S1"],
        ["S1 (accept)", *("S2" if bit == toggle else "S1" for bit in (0, 1))],
        ["S2", *("S1" if bit == toggle else "S2" for bit in (0, 1))],
    ]


_PAPER_MATRIX_PROMPT = (
    "Complete every cell of AL's adjacency matrix. "
    "Order rows and columns 1 to 6. Use 1 for an edge and 0 otherwise."
)
PAPER_TRACE_INSTRUCTIONS = (
    "List all current vertices and visited changes in order, including the initial call. "
    "Give the initial call's return value."
)
_LEGACY_TRACE_INSTRUCTIONS = (
    "The third argument is an initially empty set. "
    "Record, in order, every recursive call and every change made to visited."
)
_PAPER_TRACE_PROMPT = re.compile(
    r"Trace the call reachable\(([1-6]), ([1-6]), set\(\)\)\. "
    f"(?:{re.escape(PAPER_TRACE_INSTRUCTIONS)}|{re.escape(_LEGACY_TRACE_INSTRUCTIONS)})"
)
_REACHABLE_SOURCE = """
def reachable(current, target, visited):
    if current == target:
        return True
    visited.add(current)
    for neighbour in AL[current]:
        if neighbour not in visited:
            if reachable(neighbour, target, visited):
                return True
    return False
"""
_REACHABLE_AST = ast.dump(ast.parse(_REACHABLE_SOURCE).body[0])
_TRACE_SLOTS = (
    "called-current-vertices-in-order",
    "visited-additions-in-order",
    "result",
)
_CALL_TASK = "State the first two recursive calls made when evaluating the supplied function for n = "
_CALL_SLOTS = ("first-call-n", "second-call-n")
_VALUE_AST = ast.dump(
    ast.parse(
        "def value(n):\n    if n == 1:\n        return 2\n    return n + value(n - 1)"
    )
)
_MATRIX_STEM = (
    r"An undirected graph has vertices ([A-Z], [A-Z], [A-Z]) and ([A-Z])\. "
    r"Each listed edge joins two distinct vertices\."
)
_MATRIX_TASK = "Complete an adjacency matrix for this graph using the vertex order "
_MATRIX_PROMPT = (
    re.escape(_MATRIX_TASK)
    + r"([A-Z](?:, [A-Z]){3})\. Use 1 for an edge and 0 otherwise\."
)
_MATRIX_REMOVAL_TASK = (
    "Complete the adjacency matrix for a copy of this graph after one edge is removed. "
)
_MATRIX_REMOVAL_PROMPT = (
    re.escape(_MATRIX_REMOVAL_TASK)
    + r"Analyse the original edges to deduce which one was removed\. The new degrees in vertex order "
    r"([A-Z](?:, [A-Z]){3}) are ([0-3](?:, [0-3]){3})\. "
    r"Use this order for both axes, with 1 for an edge and 0 otherwise\."
)
_MATRIX_ISOLATED_TASK = "Complete the adjacency matrix after adding isolated vertex "
_MATRIX_ISOLATED_PROMPT = (
    re.escape(_MATRIX_ISOLATED_TASK)
    + r"([A-Z]) to the graph by stating its new row \1 and new column \1, including the diagonal\."
)
_MATRIX_EDGES = r"Edges: ([A-Z]-[A-Z](?:, [A-Z]-[A-Z]){0,5})"
_MATRIX_VECTOR = r"[01](?:[ ]*,[ ]*[01]| +[01]){3}"
_MATRIX_MARKING = (
    rf"Rows ([A-Z]) and ([A-Z]) are ({_MATRIX_VECTOR}) and ({_MATRIX_VECTOR})"
    r"(?:; the matrix is symmetric)?\."
)
_MATRIX_ISOLATED_MARKING = (
    r"All five entries of (row|column) ([A-Z]) are zero"
    r"(?: because \2 is isolated)?\."
)


def aqa_paper_one_fsm_stimulus(stimulus: dict[str, Any]) -> dict[str, Any] | None:
    """Project the arrows drawn alongside the incomplete transition table."""
    if not isinstance(stimulus, dict):
        raise ValueError("invalid finite-state machine stimulus")
    rows = stimulus.get("rows")
    toggle = next(
        (bit for bit in (0, 1) if rows == [*aqa_parity_table(bit)[:2], ["S2", "", ""]]),
        None,
    )
    if (
        stimulus.get("kind") != "fsm"
        or stimulus.get("headers") != ["Current state", "Input 0", "Input 1"]
        or toggle is None
        or any(
            stimulus.get(key) for key in ("code", "lines", "diagram", "sql_contract")
        )
    ):
        return None
    transitions = [
        [state.split()[0], str(symbol), destination]
        for state, *destinations in aqa_parity_table(toggle)
        for symbol, destination in enumerate(destinations)
        if destination != "-"
    ]
    transitions.sort(key=lambda edge: edge[0] == edge[2])
    graph = {
        "start_state": "S0",
        "accepting_states": ["S1"],
        "transitions": transitions,
    }
    if any(key in stimulus and value != stimulus[key] for key, value in graph.items()):
        raise ValueError(
            "finite-state machine evidence differs from the printed diagram"
        )
    return {**stimulus, **graph}


def _topic_bank_adjacency(stem: Any, stimulus: Any) -> dict[str, set[str]]:
    if not isinstance(stem, str) or not isinstance(stimulus, dict):
        raise ValueError("adjacency matrix lacks the printed graph")
    printed_edges = stimulus.get("code")
    stem_match = re.fullmatch(_MATRIX_STEM, stem)
    edge_match = (
        re.fullmatch(_MATRIX_EDGES, printed_edges)
        if stimulus.get("kind") == "code" and isinstance(printed_edges, str)
        else None
    )
    if (
        not stem_match
        or not edge_match
        or any(
            stimulus.get(field)
            for field in ("diagram", "headers", "rows", "lines", "sql_contract")
        )
    ):
        raise ValueError("adjacency matrix uses an unsupported printed graph or task")
    vertices = set(stem_match[1].split(", ")) | {stem_match[2]}
    if len(vertices) != 4:
        raise ValueError(
            "adjacency matrix must declare four distinct original vertices"
        )
    adjacency: dict[str, set[str]] = {vertex: set() for vertex in vertices}
    for edge in edge_match[1].split(", "):
        left, right = edge.split("-")
        if (
            left not in adjacency
            or right not in adjacency
            or left == right
            or right in adjacency[left]
        ):
            raise ValueError("adjacency matrix has an invalid or repeated edge")
        adjacency[left].add(right)
        adjacency[right].add(left)
    return adjacency


def aqa_adjacency_matrix_rows(item: dict[str, Any]) -> dict[str, str] | None:
    """Derive the supported topic-bank matrix from only what the candidate sees."""
    prompt = item.get("prompt")
    if (
        item.get("subject") != "AQA Computer Science"
        or item.get("kind") != "data_structures_graph"
        or not isinstance(prompt, str)
        or not prompt.startswith(
            (
                _MATRIX_TASK,
                _MATRIX_REMOVAL_TASK,
                _MATRIX_ISOLATED_TASK,
                "Complete rows A and B of the adjacency matrix",
            )
        )
    ):
        return None
    if prompt == AQA_TWO_STEP_MATRIX_TASK:
        adjacency = _topic_bank_adjacency(item.get("context"), item.get("stimulus"))
        if set(adjacency) != set("ABCD") or item.get("response_slots") != [
            "row-A",
            "row-B",
        ]:
            raise ValueError(
                "adjacency matrix must have the declared vertices and both requested rows"
            )
        rows = {}
        for start in "AB":
            ends = {end for via in adjacency[start] for end in adjacency[via]} - {start}
            rows[f"row-{start}"] = ",".join("1" if v in ends else "0" for v in "ABCD")
        return rows
    removal = re.fullmatch(_MATRIX_REMOVAL_PROMPT, prompt)
    task_match = removal or re.fullmatch(_MATRIX_PROMPT, prompt)
    isolated_match = re.fullmatch(_MATRIX_ISOLATED_PROMPT, prompt)
    if not (task_match or isolated_match):
        raise ValueError("adjacency matrix uses an unsupported printed graph or task")
    adjacency = _topic_bank_adjacency(item.get("context"), item.get("stimulus"))
    vertices = set(adjacency)
    isolated = isolated_match[1] if isolated_match else None
    if isolated is not None and isolated in vertices:
        raise ValueError("adjacency matrix isolated vertex must be new")
    order = task_match[1].split(", ") if task_match else sorted(vertices)
    expected_slots = (
        {f"row-{isolated}", f"column-{isolated}"}
        if isolated
        else {f"row-{vertex}" for vertex in order}
    )
    slots = item.get("response_slots")
    if (
        set(order) != vertices
        or not isinstance(slots, list)
        or len(slots) != len(expected_slots)
        or not all(isinstance(slot, str) for slot in slots)
        or set(slots) != expected_slots
    ):
        raise ValueError(
            "adjacency matrix vertex order or response slots are incomplete"
        )
    if removal:
        degrees = map(int, removal[2].split(", "))
        changes = {
            vertex: len(adjacency[vertex]) - degree
            for vertex, degree in zip(order, degrees, strict=True)
        }
        if sorted(changes.values()) != [0, 0, 1, 1]:
            raise ValueError("adjacency matrix degrees must reflect one lost edge")
        u, v = (vertex for vertex, delta in changes.items() if delta)
        if v not in adjacency[u]:
            raise ValueError("adjacency matrix degrees imply removal of a missing edge")
        adjacency[u].remove(v)
        adjacency[v].remove(u)
    if isolated is not None:
        adjacency[isolated] = set()
        order.append(isolated)

    def row(vertex: str) -> str:
        return ",".join(
            "1" if neighbour in adjacency[vertex] else "0" for neighbour in order
        )

    if isolated is not None:
        # The graph is undirected, so the column is the transpose of this row.
        return {f"row-{isolated}": row(isolated), f"column-{isolated}": row(isolated)}
    return {f"row-{vertex}": row(vertex) for vertex in order}


def aqa_published_adjacency_rows(points: list[str]) -> dict[str, str] | None:
    rows: dict[str, str] = {}
    for point in points:
        match = re.fullmatch(_MATRIX_MARKING, point)
        if match is not None:
            entries: tuple[tuple[str, str], ...] = (
                (f"row-{match[1]}", match[3]),
                (f"row-{match[2]}", match[4]),
            )
        elif single := re.fullmatch(rf"Row ([AB]) is ({_MATRIX_VECTOR})\.", point):
            entries = ((f"row-{single[1]}", single[2]),)
        else:
            match = re.fullmatch(_MATRIX_ISOLATED_MARKING, point)
            if match is None:
                return None
            entries = ((f"{match[1]}-{match[2]}", ",".join(["0"] * 5)),)
        for slot, row in entries:
            if slot in rows:
                return None
            rows[slot] = row
    return rows


def _paper_matrix_vertex(node: ast.expr | None) -> int:
    if (
        isinstance(node, ast.Constant)
        and type(node.value) is int
        and 1 <= node.value <= 6
    ):
        return node.value
    raise ValueError("adjacency matrix vertex must be an integer from 1 to 6")


def _printed_paper_graph(
    item: dict[str, Any],
) -> tuple[dict[int, tuple[int, ...]], ast.FunctionDef]:
    stimulus = item.get("stimulus")
    code = stimulus.get("code") if isinstance(stimulus, dict) else None
    if (
        not isinstance(stimulus, dict)
        or not isinstance(code, str)
        or len(code) > 4096
        or stimulus.get("kind") != "code"
        or any(
            stimulus.get(key)
            for key in ("diagram", "headers", "rows", "lines", "sql_contract")
        )
    ):
        raise ValueError("adjacency matrix lacks the printed adjacency list")
    # The first, literal AL assignment defines the graph. Never execute the listing.
    try:
        statements = ast.parse(code).body
    except SyntaxError as error:
        raise ValueError("adjacency matrix has a malformed listing") from error
    if len(statements) != 2:
        raise ValueError(
            "adjacency matrix requires one AL assignment and its traversal"
        )
    statement, traversal = statements
    if (
        not isinstance(statement, ast.Assign)
        or len(statement.targets) != 1
        or not isinstance(target := statement.targets[0], ast.Name)
        or target.id != "AL"
        or not isinstance(statement.value, ast.Dict)
        or not isinstance(traversal, ast.FunctionDef)
        or traversal.name != "reachable"
        or traversal.decorator_list
    ):
        raise ValueError("adjacency matrix requires a literal AL dictionary")
    adjacency: dict[int, tuple[int, ...]] = {}
    literal = statement.value
    for key, value in zip(literal.keys, literal.values, strict=True):
        vertex = _paper_matrix_vertex(key)
        if vertex in adjacency or not isinstance(value, ast.List):
            raise ValueError("adjacency matrix requires one neighbour list per vertex")
        neighbours = tuple(_paper_matrix_vertex(node) for node in value.elts)
        if vertex in neighbours or len(set(neighbours)) != len(neighbours):
            raise ValueError("adjacency matrix has a loop or repeated neighbour")
        adjacency[vertex] = neighbours
    order = range(1, 7)
    if set(adjacency) != set(order) or any(
        vertex not in adjacency[neighbour]
        for vertex in order
        for neighbour in adjacency[vertex]
    ):
        raise ValueError(
            "adjacency matrix requires all six vertices and symmetric edges"
        )
    return adjacency, traversal


def aqa_graph_adjacency(stimulus: dict[str, object]) -> dict[int, tuple[int, ...]]:
    """Read the same six-vertex graph for the drawing and for marking."""
    adjacency, _ = _printed_paper_graph({"stimulus": stimulus})
    return adjacency


def _paper_matrix_cells(item: dict[str, Any]) -> dict[str, str] | None:
    if (
        item.get("subject") != "AQA Computer Science"
        or item.get("kind") != "recursive_graph_traversal"
        or item.get("prompt") != _PAPER_MATRIX_PROMPT
    ):
        return None
    adjacency, _ = _printed_paper_graph(item)
    order = range(1, 7)
    cells = {
        f"r{row}c{column}": "1" if column in adjacency[row] else "0"
        for row in order
        for column in order
    }
    slots = item.get("response_slots")
    if (
        not isinstance(slots, list)
        or len(slots) != len(cells)
        or not all(isinstance(slot, str) for slot in slots)
        or set(slots) != set(cells)
    ):
        raise ValueError("adjacency matrix requires a slot for every printed cell")
    return cells


@dataclass(frozen=True)
class RecursiveTrace:
    target: int
    calls: tuple[int, ...]
    additions: tuple[int, ...]
    found: bool

    def answer_slots(self) -> dict[str, str]:
        return dict(
            zip(
                _TRACE_SLOTS,
                (
                    ",".join(map(str, self.calls)),
                    ",".join(map(str, self.additions)),
                    str(self.found),
                ),
                strict=True,
            )
        )


def aqa_recursive_trace(item: dict[str, Any]) -> RecursiveTrace | None:
    prompt = item.get("prompt")
    if (
        item.get("subject") != "AQA Computer Science"
        or item.get("kind") != "recursive_graph_traversal"
        or not isinstance(prompt, str)
        or not prompt.startswith("Trace the call reachable(")
    ):
        return None
    match = _PAPER_TRACE_PROMPT.fullmatch(prompt)
    if not match or item.get("response_slots") != list(_TRACE_SLOTS):
        raise ValueError("recursive trace task or response slots are unsupported")
    adjacency, traversal = _printed_paper_graph(item)
    if ast.dump(traversal) != _REACHABLE_AST:
        raise ValueError("unsupported recursive trace algorithm in the printed listing")
    start, target = map(int, match.groups())
    calls: list[int] = []
    visited: set[int] = set()
    additions: list[int] = []

    def visit(current: int) -> bool:
        calls.append(current)
        if current == target:
            return True
        visited.add(current)
        additions.append(current)
        return any(
            visit(neighbour)
            for neighbour in adjacency[current]
            if neighbour not in visited
        )

    found = visit(start)
    if not additions:
        raise ValueError(
            "recursive trace task must visit at least one non-target vertex"
        )
    return RecursiveTrace(target, tuple(calls), tuple(additions), found)


def _paper_recursive_calls(item: dict[str, Any]) -> dict[str, str] | None:
    prompt = item.get("prompt")
    if (
        item.get("subject") != "AQA Computer Science"
        or item.get("kind") != "recursion"
        or not isinstance(prompt, str)
        or not prompt.startswith(_CALL_TASK)
    ):
        return None
    match = re.fullmatch(re.escape(_CALL_TASK) + r"([4-9]|[12]\d)\.", prompt)
    if not match or item.get("response_slots") != list(_CALL_SLOTS):
        raise ValueError("unsupported recursive call function or public inputs")
    _require_printed_value_function(item)
    n = int(match[1])
    return {_CALL_SLOTS[0]: str(n - 1), _CALL_SLOTS[1]: str(n - 2)}


def _require_printed_value_function(item: dict[str, Any]) -> None:
    stimulus = item.get("stimulus")
    code = stimulus.get("code") if isinstance(stimulus, dict) else None
    if (
        not isinstance(stimulus, dict)
        or not isinstance(code, str)
        or len(code) > 1024
        or stimulus.get("kind") != "code"
        or any(
            stimulus.get(key)
            for key in ("diagram", "headers", "rows", "lines", "sql_contract")
        )
    ):
        raise ValueError("unsupported recursive call function or public inputs")
    try:
        tree = ast.parse(code)
    except SyntaxError as error:
        raise ValueError("unsupported recursive call function syntax") from error
    if ast.dump(tree) != _VALUE_AST:
        raise ValueError("unsupported recursive call function in the printed listing")


def aqa_published_recursive_calls(points: list[str]) -> dict[str, str] | None:
    if len(points) != 2:
        return None
    first = re.fullmatch(
        r"The initial call makes the recursive call value\(([1-9]\d?)\);", points[0]
    )
    second = re.fullmatch(
        r"That call then makes the recursive call value\(([1-9]\d?)\);", points[1]
    )
    if first is None or second is None:
        return None
    return {_CALL_SLOTS[0]: first[1], _CALL_SLOTS[1]: second[1]}


class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class SumTrace(Inputs):
    kind: Literal["bounded-sum-trace"] = "bounded-sum-trace"
    values: list[int] = Field(min_length=3, max_length=7)
    initial_total: int
    threshold: int
    mode: Literal["add-qualifying", "add-or-subtract"] = "add-qualifying"

    def prompt(self) -> str:
        iterations = len(self.values)
        if self.mode == "add-or-subtract":
            return (
                f"Trace the code over all {iterations} array values. Record the signed total "
                "after each iteration and the single final output. The loop bound is inclusive."
            )
        return (
            f"Trace all {iterations} iterations of the supplied pseudocode. "
            "Record total after each iteration, then give the single final output. "
            "Array indices start at zero and the loop's upper bound is inclusive."
        )

    def totals(self) -> list[int]:
        total = self.initial_total
        results = []
        for value in self.values:
            if value > self.threshold:
                total += value
            elif self.mode == "add-or-subtract":
                total -= value
            results.append(total)
        return results

    def code(self) -> str:
        lines = [
            f"total = {self.initial_total}",
            f"for index = 0 to {len(self.values) - 1}",
            f"    if values[index] > {self.threshold} then",
            "        total = total + values[index]",
        ]
        if self.mode == "add-or-subtract":
            lines.extend(["    else", "        total = total - values[index]"])
        lines.extend(["    endif", "next index", "print(total)"])
        return "\n".join(
            f"{line_number:02} {line}" for line_number, line in enumerate(lines, 1)
        )


class DenaryHex(Inputs):
    kind: Literal["denary-hex"] = "denary-hex"
    value: int = Field(ge=0, le=255)


class BitmapBytes(Inputs):
    kind: Literal["bitmap-bytes"] = "bitmap-bytes"
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    depth: int = Field(gt=0)


class SoundBytes(Inputs):
    kind: Literal["sound-bytes"] = "sound-bytes"
    sample_rate: int = Field(gt=0)
    sample_depth: int = Field(gt=0)
    duration: int = Field(gt=0)
    channels: int = Field(gt=0)


def ocr_media_size_stem(raw: dict) -> str | None:
    if raw.get("kind") == "bitmap-bytes":
        image = BitmapBytes.model_validate(raw)
        return (
            f"Calculate the uncompressed size in bytes of a {image.width} by {image.height} "
            f"pixel bitmap with a colour depth of {image.depth} bits. Show your working."
        )
    if raw.get("kind") == "sound-bytes":
        sound = SoundBytes.model_validate(raw)
        if sound.channels == 1:
            return (
                f"Calculate the uncompressed size in bytes of a mono sound sampled at {sound.sample_rate} Hz "
                f"with a {sound.sample_depth}-bit sample depth for {sound.duration} seconds. Show your working."
            )
    return None


class UnsignedSum(Inputs):
    kind: Literal["unsigned-sum"] = "unsigned-sum"
    left: int = Field(ge=0, le=255)
    right: int = Field(ge=0, le=255)


class FloatingEncode(Inputs):
    kind: Literal["floating-encode"] = "floating-encode"
    value: str
    mantissa_bits: int = Field(ge=2, le=16)
    exponent_bits: int = Field(ge=2, le=8)


def ocr_binary_representation_stem(raw: dict) -> str | None:
    if raw.get("kind") == "unsigned-sum":
        operands = UnsignedSum.model_validate(raw)
        return (
            f"Calculate the sum of the two 8-bit unsigned binary values {operands.left:08b} and {operands.right:08b}. "
            "Give the 8-bit result and state whether overflow occurs. Show your working."
        )
    if raw.get("kind") == "floating-encode":
        encoding = FloatingEncode.model_validate(raw)
        return (
            f"Calculate the representation of denary {encoding.value} in an "
            f"{encoding.mantissa_bits + encoding.exponent_bits}-bit normalised floating-point format "
            f"using a {encoding.mantissa_bits}-bit two's complement mantissa followed by a "
            f"{encoding.exponent_bits}-bit two's complement exponent. The binary point is after the mantissa sign bit."
        )
    return None


class BooleanEvaluation(Inputs):
    kind: Literal["boolean-evaluation"] = "boolean-evaluation"
    expression: Literal["A OR B", "(NOT A) AND B", "A XOR B"]
    inputs: list[dict[str, Literal[0, 1]]] = Field(min_length=1, max_length=8)


def ocr_boolean_inputs(stem: str) -> dict | None:
    single = re.fullmatch(
        r"Calculate the output (?P<output>Q|R) when A = ([01]) and B = ([01]) for (?P=output) = (A OR B|\(NOT A\) AND B)\.",
        stem,
    )
    if single:
        _, a, b, expression = single.groups()
        return {
            "kind": "boolean-evaluation",
            "expression": expression,
            "inputs": [{"A": int(a), "B": int(b)}],
        }
    pair = re.fullmatch(
        r"Calculate the output of Q = A XOR B for A = ([01]), B = ([01]) and for A = ([01]), B = ([01])\.",
        stem,
    )
    if pair:
        a, b, c, d = map(int, pair.groups())
        return {
            "kind": "boolean-evaluation",
            "expression": "A XOR B",
            "inputs": [{"A": a, "B": b}, {"A": c, "B": d}],
        }
    return None


class FunctionalListOperations(Inputs):
    kind: Literal["functional-list-operations"] = "functional-list-operations"
    values: list[int] = Field(min_length=3, max_length=7)
    filter_greater_than: int
    map_multiplier: int


ComputerScienceInput = (
    SumTrace
    | DenaryHex
    | BitmapBytes
    | SoundBytes
    | UnsignedSum
    | FloatingEncode
    | BooleanEvaluation
    | FunctionalListOperations
)
CS_INPUTS: TypeAdapter[ComputerScienceInput] = TypeAdapter(
    Annotated[ComputerScienceInput, Field(discriminator="kind")]
)


def _floating_encoding(source: FloatingEncode) -> str:
    try:
        # Invalid spelling must not leave a signal flag in the caller's context.
        with localcontext():
            value = Decimal(source.value)
    except InvalidOperation as error:
        raise ValueError(
            "floating template requires a finite positive value"
        ) from error
    if not value.is_finite() or value <= 0:
        raise ValueError("floating template requires a finite positive value")
    limit = 2 ** (source.exponent_bits - 1)
    digits = value.as_tuple().digits
    end = len(digits)
    while end > 1 and digits[end - 1] == 0:
        end -= 1
    # A supported value is M * 2**(e - (mantissa_bits - 1)). Its canonical
    # decimal coefficient needs fewer than 2*mantissa_bits + limit digits.
    # Check that bound and decimal magnitude before allocating powers/ratios.
    if (
        end > 2 * source.mantissa_bits + limit
        or not -limit - source.mantissa_bits <= value.adjusted() <= limit
    ):
        raise ValueError("floating source is not exactly representable")
    coefficient = 0
    for digit in digits[:end]:
        coefficient = coefficient * 10 + digit
    decimal_exponent = int(value.as_tuple().exponent) + len(digits) - end
    numerator = coefficient * 10 ** max(decimal_exponent, 0)
    denominator = 10 ** max(-decimal_exponent, 0)
    order = numerator.bit_length() - denominator.bit_length()
    below_power = (
        numerator < denominator << order
        if order >= 0
        else numerator << -order < denominator
    )
    exponent = order if below_power else order + 1
    if not -limit <= exponent < limit:
        raise ValueError("floating source is not exactly representable")
    shift = source.mantissa_bits - 1 - exponent
    scaled, remainder = divmod(
        numerator << max(shift, 0), denominator << max(-shift, 0)
    )
    if remainder:
        raise ValueError("floating source is not exactly representable")
    return (
        f"{scaled:0{source.mantissa_bits}b}"
        f"{exponent % (2**source.exponent_bits):0{source.exponent_bits}b}"
    )


def aqa_classification_public_stimulus(stimulus: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(stimulus, dict) or not stimulus.get("lines"):
        raise ValueError(
            "classification figure lacks candidate-visible maintenance examples"
        )
    diagram = stimulus.get("diagram")
    fields = diagram.split("|", 2) if isinstance(diagram, str) else []
    if len(fields) < 2 or not all(label.strip() for label in fields[:2]):
        raise ValueError("classification figure requires two application examples")
    first, second = fields[:2]
    return {
        **{key: value for key, value in stimulus.items() if key != "diagram"},
        "links": [
            {"parent": parent, "child": child}
            for parent, child in (
                ("Software", "1"),
                ("Software", "System software"),
                ("1", first),
                ("1", second),
                ("System software", "2"),
                ("System software", "Translators"),
            )
        ],
    }


def _validate_software_figure(source: Any) -> None:
    links = source.get("links") if isinstance(source, dict) else None
    if (
        not isinstance(source, dict)
        or source.get("kind") != "classification"
        or source.get("title") != "Figure 1"
        or not isinstance(links, list)
        or len(links) != 6
        or not all(
            isinstance(link, dict)
            and isinstance(link.get("parent"), str)
            and isinstance(link.get("child"), str)
            for link in links
        )
    ):
        raise ValueError("unsupported software classification source")
    edges = {(link["parent"], link["child"]) for link in links}
    fixed_edges = {
        ("Software", "1"),
        ("Software", "System software"),
        ("System software", "2"),
        ("System software", "Translators"),
    }
    applications = {
        ("1", name)
        for name in (
            "Spreadsheet",
            "Image editor",
            "Word processor",
            "Video editor",
            "Presentation software",
            "Audio editor",
        )
    }
    if (
        len(edges) != 6
        or not fixed_edges <= edges
        or not edges - fixed_edges <= applications
        or source.get("lines")
        != [
            "Category 2 includes Aster Backup, which makes recovery copies of files,",
            "and Lumen Scan, which detects and removes malware.",
        ]
    ):
        raise ValueError("unsupported software classification source")


def _software_classification(item: dict[str, Any]) -> dict[str, Any] | None:
    if item.get("kind") != "software_classification" or (
        item.get("prompt") != _SOFTWARE_CLASSIFICATION_TASK
    ):
        return None
    if item.get("response_slots") != ["1", "2"]:
        raise ValueError("unsupported software classification source")
    _validate_software_figure(item.get("stimulus"))
    return {
        "answer": {"1": "Application software", "2": "Utility software"},
        "mark_points": {"1": "Application software", "2": "Utility software"},
        "steps": [
            "Classify the two end-user programs under blank 1 by their user-facing tasks.",
            "Classify the backup and malware protection examples under blank 2 as system maintenance tools.",
        ],
        "verified_scope": AQA_SOFTWARE_CLASSIFICATION_SCOPE,
    }


def aqa_software_classification_credit_matches(
    answers: dict[str, str], closed_answers: Any, points: list[str]
) -> bool:
    allowed = {slot: {value.casefold()} for slot, value in answers.items()}
    if set(allowed) != {"1", "2"} or not isinstance(closed_answers, dict):
        return False
    allowed["1"].add("applications")
    if set(closed_answers) != allowed.keys() or not all(
        isinstance(values, list)
        and bool(values)
        and all(
            isinstance(value, str) and value.strip().casefold() in allowed[slot]
            for value in values
        )
        for slot, values in closed_answers.items()
    ):
        return False
    displayed = {}
    for point in points:
        match = re.fullmatch(r"Blank ([12]): ([^,]+), for .+;", point)
        if match is None or match[1] in displayed:
            return False
        displayed[match[1]] = match[2].casefold()
    return displayed.keys() == allowed.keys() and all(
        value in allowed[slot] for slot, value in displayed.items()
    )


def _topic_tree_solution(item: dict[str, Any]) -> dict[str, Any] | None:
    prompt = item.get("prompt")
    if item.get("kind") != "data_structures_tree" or prompt not in (
        _TREE_PROPERTIES_TASK,
        _TREE_INORDER_TASK,
        AQA_TREE_STACK_TASK,
    ):
        return None
    source = item.get("stimulus")
    if (
        item.get("context") != _TREE_STEM
        or not isinstance(source, dict)
        or source.get("kind") != "code"
        or not isinstance(source.get("code"), str)
        or any(
            source.get(field)
            for field in ("diagram", "headers", "lines", "rows", "sql_contract")
        )
    ):
        raise ValueError("unsupported printed binary tree source")
    lines = source["code"].splitlines()
    root = re.fullmatch(r"Root: ([0-9]{1,3})", lines[0]) if lines else None
    if (
        root is None
        or not 2 <= len(lines) <= 9
        or lines[-1] != "All other nodes have no children."
    ):
        raise ValueError("unsupported printed binary tree format")
    children = {}
    for line in lines[1:-1]:
        row = re.fullmatch(
            r"Node ([0-9]{1,3}): left=([0-9]{1,3}|none), right=([0-9]{1,3}|none)", line
        )
        if row is None or row[1] in children:
            raise ValueError("invalid or duplicate link in printed binary tree")
        children[row[1]] = (row[2], row[3])
    seen = set()
    visits = []

    def traverse(node: str) -> None:
        if node == "none":
            return
        if node in seen:
            raise ValueError("printed binary tree has a cycle or multiple parents")
        seen.add(node)
        left, right = children.get(node, ("none", "none"))
        traverse(left)
        visits.append(node)
        traverse(right)

    traverse(root[1])
    if len(visits) != 7 or not seen.issuperset(children):
        raise ValueError("printed binary tree must contain seven reachable nodes")
    if prompt == _TREE_INORDER_TASK:
        answers = {f"visit-{i}": node for i, node in enumerate(visits, 1)}
        if item.get("response_slots") != list(answers):
            raise ValueError(
                "printed binary tree traversal needs all seven visit positions"
            )
        return {
            "answer": answers,
            "mark_points": answers.copy(),
            "steps": [
                "Follow each node's left links before recording that node.",
                "Visit its right subtree after recording the node, preserving the visit order across both answer groups.",
            ],
            "verified_scope": AQA_BINARY_TREE_INORDER_SCOPE,
        }
    if item.get("response_slots"):
        raise ValueError("printed binary tree concept task requires a written response")
    if prompt == _TREE_PROPERTIES_TASK:
        return _written_structure_result(
            AQA_BINARY_TREE_PROPERTIES_SCOPE,
            [
                "A rooted tree is acyclic and every node except its root has exactly one parent.",
                "Each node in a binary tree can have at most two children.",
            ],
        )
    descent: list[str] = []
    current = root[1]
    while current != "none":
        descent.append(current)
        current = children.get(current, ("none", "none"))[0]
    if len(descent) != 3:
        raise ValueError("printed left descent disagrees with the stack capacity key")
    return _written_structure_result(
        AQA_BINARY_TREE_STACK_SCOPE,
        [
            f"The minimum capacity is {len(descent)} nodes.",
            f"The stack holds {', '.join(descent)} in push order before the first pop.",
        ],
    )


def aqa_tree_traversal_credit_matches(
    answers: dict[str, str], points: list[str]
) -> bool:
    expected = []
    for first, last in ((1, 4), (5, 7)):
        if any(f"visit-{i}" not in answers for i in range(first, last + 1)):
            return False
        sequence = ", ".join(answers[f"visit-{i}"] for i in range(first, last + 1))
        expected.append(
            f"One mark for positions {first} to {last} in order: {sequence}."
        )
    return points == expected


def _written_structure_result(scope: str, steps: list[str]) -> dict[str, Any]:
    return {
        "answer": " ".join(steps),
        "mark_points": steps,
        "steps": steps,
        "verified_scope": scope,
    }


def _program_stimulus(item: dict[str, Any]) -> dict[str, Any]:
    source = item.get("stimulus")
    if source is None:
        return {}
    if not isinstance(source, dict):
        raise ValueError("program stimulus must be an object")
    return source


def _paper2_functional_list(item: dict[str, Any]) -> dict[str, Any] | None:
    if (
        item.get("kind") != "fibonacci_recursion"
        or item.get("context") != _FUNCTIONAL_PAPER_STEM
    ):
        return None
    source = _program_stimulus(item)
    code = source.get("code")
    program = re.fullmatch(_FUNCTIONAL_LITERAL_PROGRAM, str(code))
    if (
        source.get("kind") != "code"
        or source.get("title") != "Program 1"
        or program is None
    ):
        raise ValueError("the functional task requires the exact printed list program")
    prompt = item.get("prompt")
    if prompt == "State the base case in Program 1.":
        return _written_structure_result(
            AQA_FUNCTIONAL_BASE_SCOPE,
            [
                "The first clause matches the empty list [] and returns 0 without making another call."
            ],
        )
    if (
        prompt
        == "Explain how pattern matching can control recursion in functional programming."
    ):
        return _written_structure_result(
            AQA_FUNCTIONAL_PATTERN_SCOPE,
            [
                "Match the empty list with the base clause and a non-empty list with the head-and-tail clause.",
                "Evaluate only the expression belonging to the matching clause, so recursion progresses on the tail and stops on an empty list.",
            ],
        )
    if prompt == "Explain why the function is a pure function.":
        return _written_structure_result(
            AQA_FUNCTIONAL_PURITY_SCOPE,
            [
                "Only the supplied list is read, and the function leaves both the list and any external state unchanged.",
                "Each clause makes a fixed calculation on that input, so the same list always gives the same result.",
            ],
        )
    call = re.fullmatch(
        r"State the value returned by "
        + re.escape(program["name"])
        + r" \[(-?\d{1,8}(?:, -?\d{1,8}){0,14})\]\.",
        str(prompt),
    )
    if call is None:
        return None
    if item.get("response_slots") != ["result"]:
        raise ValueError("the printed functional calculation needs one result slot")
    values = [int(value) for value in call[1].split(", ")]
    positives = [value for value in values if value > 0]
    answer = {"result": str(sum(positives))}
    return {
        "answer": answer,
        "mark_points": answer,
        "steps": [
            f"Keep the positive values {positives} while recurring over the list.",
            f"Add those values and the base-case zero, giving {answer['result']}.",
        ],
        "verified_scope": AQA_FUNCTIONAL_RESULT_SCOPE,
    }


def aqa_paper_one_cycle_credit_matches(item: dict[str, Any], points: list[str]) -> bool:
    if (
        item.get("kind") != "recursive_graph_traversal"
        or item.get("prompt") != _AQA_PAPER_ONE_CYCLE_TASK
    ):
        return False
    if (
        len(points) != 2
        or points[1] != "A tree has no cycles, so this graph is not a tree;"
    ):
        return False
    match = re.fullmatch(
        r"One valid simple cycle, for example ([1-6](?:[–-][1-6]){3,6});", points[0]
    )
    if match is None:
        return False
    path = [int(vertex) for vertex in re.split("[–-]", match[1])]
    adjacency, _ = _printed_paper_graph(item)
    return (
        path[0] == path[-1]
        and len(set(path[:-1])) == len(path) - 1
        and all(right in adjacency[left] for left, right in pairwise(path))
    )


def _paper_one_graph_explanation(item: dict[str, Any]) -> dict[str, Any] | None:
    if item.get("kind") != "recursive_graph_traversal" or item.get("response_slots"):
        return None
    prompt = item.get("prompt")
    marks = item.get("marks")
    if (prompt, marks) == (_AQA_PAPER_ONE_DFS_TASK, 1):
        return _written_structure_result(
            _AQA_PAPER_ONE_DFS_SCOPE,
            [
                "Explore each reachable branch as far as possible before backtracking to explore other branches."
            ],
        )
    if (prompt, marks) == (_AQA_PAPER_ONE_BASE_TASK, 1):
        _, traversal = _printed_paper_graph(item)
        if ast.dump(traversal) != _REACHABLE_AST:
            raise ValueError("unsupported base case in the printed traversal")
        return _written_structure_result(
            _AQA_PAPER_ONE_BASE_SCOPE,
            [
                "The initial test current == target returns True without another recursive call."
            ],
        )
    if (prompt, marks) != (_AQA_PAPER_ONE_CYCLE_TASK, 2):
        return None
    adjacency, _ = _printed_paper_graph(item)

    def find_cycle(path: tuple[int, ...]) -> tuple[int, ...] | None:
        for neighbour in adjacency[path[-1]]:
            if neighbour == path[0] and len(path) > 2:
                return (*path, neighbour)
            if neighbour not in path and (cycle := find_cycle((*path, neighbour))):
                return cycle
        return None

    for vertex in adjacency:
        if cycle := find_cycle((vertex,)):
            return _written_structure_result(
                AQA_PAPER_ONE_CYCLE_SCOPE,
                [
                    f"Follow the printed edges {'–'.join(map(str, cycle))}; the path returns to its first vertex without revisiting any other vertex.",
                    "A tree cannot contain a cycle, so the printed graph is not a tree.",
                ],
            )
    raise ValueError("the printed graph has no simple cycle")


def _paper_one_fsm_solution(item: dict[str, Any]) -> dict[str, Any] | None:
    if (
        item.get("kind") != "finite_state_machine"
        or item.get("context") not in AQA_PARITY_STEMS
    ):
        return None
    scope = next(
        (
            key
            for key, (task, _, marks, _) in _AQA_PAPER_ONE_FSM_TASKS.items()
            if (item.get("prompt"), item.get("marks")) == (task, marks)
        ),
        None,
    )
    if scope is None:
        return None
    stimulus = aqa_paper_one_fsm_stimulus(item.get("stimulus") or {})
    if stimulus is None:
        raise ValueError("unsupported printed finite-state machine")
    edges = {(left, value): right for left, value, right in stimulus["transitions"]}
    counted = str(AQA_PARITY_STEMS.index(item["context"]))
    if edges["S1", counted] != "S2":
        raise ValueError("the validator rule disagrees with the printed transitions")
    if scope in (
        ("aqa-paper1-fsm-odd-regex-v1", "aqa-paper1-fsm-prefix-v1")
        if counted == "0"
        else ("aqa-paper1-fsm-regex-v1", "aqa-paper1-fsm-leading-zero-v1")
    ):
        return None
    if scope == AQA_PAPER_ONE_FSM_TRANSITIONS_SCOPE:
        answers = {f"S2-input-{symbol}": edges["S2", symbol] for symbol in ("0", "1")}
        return {
            "answer": answers,
            "mark_points": answers,
            "steps": [
                f"Read the two arrows leaving S2: 0 reaches {answers['S2-input-0']} and 1 reaches {answers['S2-input-1']}."
            ],
            "verified_scope": scope,
        }
    if scope == AQA_PAPER_ONE_FSM_DETERMINISM_SCOPE:
        return {
            "answer": {"answer": "no"},
            "mark_points": {"answer": "no"},
            "steps": [
                "A deterministic transition is uniquely determined by the state and input symbol."
            ],
            "verified_scope": scope,
        }
    steps = {
        "aqa-paper1-fsm-odd-regex-v1": [
            "The required 1 enters S1. Reading 0 leaves either parity unchanged.",
            "Each additional pair of 1s leaves and re-enters S1, giving 1(0|10*1)*.",
        ],
        "aqa-paper1-fsm-prefix-v1": [
            "The first 0 cannot be consumed at S0, so 01 fails.",
            "In 10 the first 1 enters S1 and 0 stays there. The final state is accepting.",
        ],
        "aqa-paper1-fsm-regex-v1": [
            "The only first transition reads 1, and its destination is accepting.",
            "The accepting state can loop on 1, or leave on 0 and return on a second 0 with any number of intervening 1s, giving 1(1|01*0)*.",
        ],
        "aqa-paper1-fsm-examples-v1": [
            f"The string 1 ends at {edges['S0', '1']}, an accepting state.",
            f"The string 1{counted} ends at {edges['S1', counted]}, a non-accepting state.",
        ],
        "aqa-paper1-fsm-loop-v1": [
            "Read the input on the loop and leave the current state unchanged.",
        ],
        "aqa-paper1-fsm-leading-zero-v1": [
            "No 0 arrow leaves S0, so a leading 0 cannot be consumed.",
            f"An initial 1 reaches {edges['S0', '1']}, where 0 is processed by moving to {edges['S1', '0']}.",
        ],
        "aqa-paper1-fsm-purpose-v1": [
            "The diagram specifies each valid transition unambiguously so a validator can implement it.",
        ],
        "aqa-paper1-fsm-full-input-v1": [
            f"Reading 1 moves the machine from S0 to the accepting state {edges['S0', '1']}.",
            "It cannot consume 2 because 2 has no outgoing transition.",
            "The whole input is rejected because reaching an accepting state early does not consume all symbols.",
        ],
    }[scope]
    return _written_structure_result(scope, steps)


def aqa_partial_application_points(prompt: str) -> list[str] | None:
    call = re.fullmatch(
        r"Given add a b = a \+ b, describe which of add (-?\d{1,8}) "
        r"and add (-?\d{1,8}) (-?\d{1,8}) is a partial application, "
        r"and what the other expression returns\.",
        prompt,
    )
    if call is None or call[1] != call[2]:
        return None
    result = int(call[2]) + int(call[3])
    return [
        f"add {call[1]} is the partial application because b is still to be supplied.",
        f"add {call[2]} {call[3]} supplies both arguments and returns the number {result}.",
    ]


def solve_computer_science_contract(item: dict[str, Any]) -> dict[str, Any] | None:
    """Resolve the printed task first. Only unmatched tasks may use typed inputs."""
    for solve in (
        _functional_and_recall,
        _program_design,
        _recursion_and_timing,
        _testing_and_decomposition,
    ):
        result = solve(item)
        if result is not None:
            return result

    # A malformed request for a pass count must not fall through to an
    # unrelated calculation supplied in the authoring context.
    if (
        item.get("kind") == "hash_search_sort"
        and item.get("context")
        in (_ORIGINAL_ALGORITHMS_STEM, AQA_PAPER_ONE_ALGORITHMS_STEM)
        and not item.get("stimulus")
    ):
        if item.get("marks") == 1 and item.get("response_slots") == ["passes"]:
            return _bubble_passes(item)
        result = _algorithm_explanation(item)
        if result is not None:
            return result

    for solve in (
        _network_and_legal,
        solve_program_analysis,
        solve_floating_task,
        _paper2_functional_list,
        solve_printed_truth_table,
        solve_cpu_application,
        solve_sql_null_task,
        solve_booking_rows,
        solve_booking_statement,
        solve_booking_relationships,
        solve_workshop_database,
        solve_media_contract,
        _topic_tree_solution,
        _graph_and_queue,
        _software_questions,
        _hash_and_stack,
        _traversal_and_matrix,
    ):
        result = solve(item)
        if result is not None:
            return result
    raw = (item.get("authoring_context") or {}).get("cs_input_contract")
    if raw is None:
        return None
    return _solve_typed_inputs(CS_INPUTS.validate_python(raw))


def _functional_and_recall(item: dict[str, Any]) -> dict[str, Any] | None:
    if functional_bank := solve_aqa_functional_bank(item):
        return functional_bank
    if (
        item.get("kind") == "functional_extended"
        and item.get("subject") == "AQA Computer Science"
        and item.get("marks") == 2
        and not item.get("response_slots")
        and (points := aqa_partial_application_points(str(item.get("prompt"))))
    ):
        return _written_structure_result(AQA_PARTIAL_APPLICATION_SCOPE, points)
    if (
        item.get("kind") == "short_answer"
        and item.get("marks") == 2
        and not item.get("response_slots")
        and (points := construct_example_points(str(item.get("prompt"))))
    ):
        return _written_structure_result(OCR_CONSTRUCT_EXAMPLE_SCOPE, points)
    if (
        item.get("kind") == "short_answer"
        and item.get("marks") == 1
        and not item.get("response_slots")
        and (points := algorithm_recall_points(str(item.get("prompt"))))
    ):
        return _written_structure_result(OCR_ALGORITHM_RECALL_SCOPE, points)
    if (
        item.get("kind") == "short_answer"
        and item.get("marks") == 2
        and not item.get("response_slots")
        and (points := structure_recall_points(str(item.get("prompt"))))
    ):
        return _written_structure_result(OCR_STRUCTURE_RECALL_SCOPE, points)
    if (
        item.get("kind") == "short_answer"
        and not item.get("response_slots")
        and (definitions := construct_definition_points(str(item.get("prompt"))))
        and item.get("marks") == len(definitions)
    ):
        return _written_structure_result(definition_scope(item["prompt"]), definitions)
    return None


def _program_design(item: dict[str, Any]) -> dict[str, Any] | None:
    if skeleton_answer := solve_paper_one_skeleton(item):
        return skeleton_answer
    if (
        item.get("kind") == "skeleton_analysis"
        and item.get("context") == _AQA_PAPER_ONE_CONVERSION_STEM
        and not item.get("response_slots")
        and (source := _program_stimulus(item)).get("kind") == "code"
        and source.get("code") == _AQA_PAPER_ONE_CONVERSION_CODE
    ):
        task = (item.get("prompt"), item.get("marks"))
        if task == (_AQA_PAPER_ONE_CONVERSION_TASK, 7):
            return _written_structure_result(
                _AQA_PAPER_ONE_CONVERSION_SCOPE,
                [
                    "Convert raw_value to an integer.",
                    "Return None when the conversion fails, including for None and malformed integer text.",
                    "At or above the threshold, return the converted integer multiplied by MULTIPLIER.",
                    "Below the threshold, return the converted integer unchanged.",
                ],
            )
        if task == (_AQA_PAPER_ONE_CONVERSION_BOUNDARY, 1):
            return _written_structure_result(
                _AQA_PAPER_ONE_CONVERSION_BOUNDARY_SCOPE,
                [
                    "Pass str(THRESHOLD) and expect THRESHOLD * MULTIPLIER; a strict greater-than test would return THRESHOLD unchanged."
                ],
            )
    if (
        item.get("kind") == "oop_design"
        and not item.get("stimulus")
        and not item.get("response_slots")
        and (name := aqa_paper_one_record_class(item.get("context")))
    ):
        task = (item.get("prompt"), item.get("marks"))
        if task == (f"State the programming paradigm used to define {name}.", 1):
            return _written_structure_result(
                _AQA_PAPER_ONE_CLASS_SCOPE,
                [
                    f"{name} is defined as a class, which is an object-oriented programming construct."
                ],
            )
        if task == (
            "Each record stores an identifier, category and value. Explain how encapsulation could prevent a category outside the permitted list being stored.",
            2,
        ):
            return _written_structure_result(
                _AQA_PAPER_ONE_ENCAPSULATION_SCOPE,
                [
                    f"Prevent direct assignment to the category field of {name} by controlling access through a setter.",
                    "The setter rejects any category absent from the permitted list, leaving the previous value intact.",
                ],
            )
    return None


def _recursion_and_timing(item: dict[str, Any]) -> dict[str, Any] | None:
    if fsm_answer := _paper_one_fsm_solution(item):
        return fsm_answer
    if item.get("kind") == "recursion" and not item.get("response_slots"):
        task = (item.get("prompt"), item.get("marks"))
        if task == ("Explain the purpose of the base case.", 2):
            _require_printed_value_function(item)
            return _written_structure_result(
                _AQA_PAPER_ONE_RECURSION_BASE_SCOPE,
                [
                    "At n == 1 the function returns 2 without making another call.",
                    "When the recursive calls reach that branch, they stop recursing and can return their results.",
                ],
            )
        if task == ("State one consequence of removing the base case.", 1):
            _require_printed_value_function(item)
            return _written_structure_result(
                _AQA_PAPER_ONE_RECURSION_LIMIT_SCOPE,
                [
                    "Each call would make another call with n - 1 until the recursion limit is exhausted."
                ],
            )
    if (
        item.get("kind") == "complexity"
        and item.get("context") == _AQA_PAPER_ONE_TIMING_STEM
        and not item.get("stimulus")
        and not item.get("response_slots")
    ):
        task = (item.get("prompt"), item.get("marks"))
        if task == (_AQA_PAPER_ONE_TIMING_TASK, 12):
            return _written_structure_result(
                AQA_PAPER_ONE_TIMING_SCOPE,
                [
                    "Receive n, create a baseline input with make_data(n), and set both elapsed totals to zero.",
                    "For each of five trials, prepare separate fresh equivalent copies outside the timed interval.",
                    "For each implementation, record timer() just before and just after the run on its copy.",
                    "Subtract the start from the end and add the duration to the corresponding total.",
                    "Divide each total by five and output both means.",
                    "Output X if its mean is lower, Y if its mean is lower, and a tie otherwise.",
                ],
            )
        if task == (_AQA_PAPER_ONE_TIMING_LIMIT, 1):
            return _written_structure_result(
                _AQA_PAPER_ONE_TIMING_LIMIT_SCOPE,
                [
                    "A single trial may be affected by caching or background activity, so one observed ordering does not establish a consistent ranking."
                ],
            )
    return None


def _testing_and_decomposition(item: dict[str, Any]) -> dict[str, Any] | None:
    if graph_answer := _paper_one_graph_explanation(item):
        return graph_answer
    if (
        item.get("kind") == "decomposition"
        and item.get("prompt") == _AQA_PAPER_ONE_DECOMPOSITION_TASK
        and item.get("marks") == 2
        and not any(
            item.get(field) for field in ("context", "stimulus", "response_slots")
        )
    ):
        return _written_structure_result(
            _AQA_PAPER_ONE_DECOMPOSITION_SCOPE,
            [
                "Divide the original problem into smaller sub-problems.",
                "Develop or solve those sub-problems separately.",
            ],
        )
    if (
        item.get("kind") == "test_design"
        and not item.get("stimulus")
        and not item.get("response_slots")
        and (categories := aqa_paper_one_validation_categories(item.get("context")))
    ):
        task = item.get("prompt", "")
        if item.get("marks") == 4 and task == _AQA_PAPER_ONE_VALIDATION_TASK.format(
            categories=", ".join(categories)
        ):
            return _written_structure_result(
                _AQA_PAPER_ONE_VALIDATION_SCOPE,
                [
                    "Strip surrounding spaces and convert the category to a consistent case.",
                    f"Return False if the category is outside {', '.join(categories)}.",
                    "Parse the number text as an integer, returning False if conversion fails.",
                    "Return the Boolean result of the inclusive test 0 <= number <= 100.",
                ],
            )
        if item.get("marks") == 1 and task == _AQA_PAPER_ONE_BOUNDARY_TASK:
            return _written_structure_result(
                _AQA_PAPER_ONE_BOUNDARY_SCOPE,
                [
                    f'Supply {categories[0]} and "0"; both inputs meet the conditions at the lower boundary, so expect True.'
                ],
            )
    if (
        item.get("kind") == "search_sort"
        and item.get("context") == AQA_PAPER_ONE_INDEX_STEM
        and item.get("prompt") == _AQA_PAPER_ONE_INDEX_TASK
        and item.get("marks") == 1
        and not item.get("stimulus")
        and not item.get("response_slots")
    ):
        return _written_structure_result(
            _AQA_PAPER_ONE_INDEX_SCOPE,
            [
                "The separate index must be ordered by identifier, regardless of how the report orders adjusted value."
            ],
        )
    return None


def _algorithm_explanation(item: dict[str, Any]) -> dict[str, Any] | None:
    if item.get("response_slots"):
        return None
    for name, (prompt, _, credit, steps) in _AQA_PAPER_ONE_ALGORITHMS.items():
        if item.get("prompt") == prompt and item.get("marks") == len(credit):
            return _written_structure_result(f"aqa-paper1-{name}-v1", list(steps))
    return None


def _bubble_passes(item: dict[str, Any]) -> dict[str, Any] | None:
    prompt = str(item.get("prompt"))
    if item.get("context") == AQA_PAPER_ONE_ALGORITHMS_STEM:
        match = _IMPORTED_RECORD_PASSES.fullmatch(prompt)
        if match is None:
            return None
        size, smaller = map(int, match.groups())
        if smaller >= size:
            raise ValueError("The imported record cannot be smaller than itself.")
        target = smaller + 1
        passes = size - target
        steps = [
            f"The new record starts at position {size} and belongs in position {target}, after {smaller} smaller keys.",
            f"Scanning left to right moves it left once per pass. The other records are already ordered, so {size} - {target} = {passes} passes contain swaps.",
        ]
    elif count := _AQA_BUBBLE_PASSES.fullmatch(prompt):
        passes = int(count[1]) - 1
        steps = [
            f"Each full pass settles one position. The last item needs no pass, so the maximum is {passes} passes."
        ]
    else:
        return None
    result = _written_structure_result(AQA_BUBBLE_PASSES_SCOPE, steps)
    result.update(answer={"passes": str(passes)}, mark_points={"passes": str(passes)})
    return result


def _network_and_legal(item: dict[str, Any]) -> dict[str, Any] | None:
    if (
        item.get("kind") == "legal_issues_short"
        and item.get("subject") == "AQA Computer Science"
        and (law := re.fullmatch(_LEGAL_SCENARIO_TASK, str(item.get("prompt"))))
    ):
        technology = law[1]
        if (
            item.get("context") != f"Lawmakers are reviewing the use of {technology}."
            or item.get("stimulus")
            or item.get("response_slots")
        ):
            raise ValueError("the task does not match the printed legal scenario")
        return _written_structure_result(
            AQA_LEGAL_SCENARIO_SCOPE,
            [
                f"New uses of {technology} can appear faster than legislation can define them.",
                "If the service and its data cross national boundaries, different laws can apply and complicate enforcement.",
                "If it is hard to establish how the system reached a result or who was responsible, it is harder to prove a breach or resulting harm.",
            ],
        )
    if (
        item.get("kind") == "client_server_short"
        and item.get("subject") == "AQA Computer Science"
        and item.get("prompt") == _CENTRAL_NETWORK_TASK
        and re.fullmatch(_CENTRAL_NETWORK_STEM, str(item.get("context")))
        and not item.get("stimulus")
        and not item.get("response_slots")
    ):
        return _written_structure_result(
            AQA_CENTRAL_NETWORK_SCOPE,
            [
                "The server manages client accounts. Revoking one account cuts off access to shared files, whereas peers may retain separate permissions for a former employee.",
                "Server backups allow recovery after a workstation fails. Files stored only on the failed peer could be lost.",
            ],
        )
    if (
        item.get("kind") == "compression_short"
        and item.get("subject") == "AQA Computer Science"
        and not item.get("stimulus")
        and not item.get("response_slots")
    ):
        prompt = item.get("prompt", "")
        stem = str(item.get("context"))
        data = stem.removeprefix("An organisation stores and transmits ").removesuffix(
            "."
        )
        if (
            data in _COMPRESSION_DATA
            and stem == f"An organisation stores and transmits {data}."
        ):
            if prompt == _COMPRESSION_REASONS_TASK:
                return _written_structure_result(
                    AQA_COMPRESSION_REASONS_SCOPE,
                    [
                        "Reduce storage space by representing the data with fewer bits.",
                        "Send fewer bits over a link, reducing transfer time or bandwidth use.",
                    ],
                )
            if prompt == _LOSSLESS_TASK.format(data=data):
                return _written_structure_result(
                    AQA_LOSSLESS_CONSEQUENCE_SCOPE,
                    [
                        "Lossless decompression reproduces the original data bit for bit.",
                        _COMPRESSION_DATA[data][0],
                    ],
                )
    if (
        item.get("kind") == "ipv4_extended"
        and item.get("subject") == "AQA Computer Science"
        and item.get("prompt") == _IPV4_APPROACHES_TASK
        and re.fullmatch(_IPV4_APPROACHES_STEM, str(item.get("context")))
        and not item.get("stimulus")
        and not item.get("response_slots")
    ):
        return _written_structure_result(
            AQA_IPV4_APPROACHES_SCOPE,
            [
                "Use private addresses to identify hosts internally. Routers do not advertise those ranges on the public Internet, so different organisations can reuse them.",
                "Use NAT to let privately addressed hosts communicate through public addresses. The translator records mappings so return traffic reaches the corresponding internal host.",
                "Use DHCP to configure hosts automatically. It assigns an address for a lease period and can return an expired lease to the pool.",
                "Use IPv6 to obtain more unique addresses. Its 128-bit addresses make the address space much larger than IPv4.",
                "Use subnetting to form separate, smaller networks. A prefix determines which bits identify the network so routers can distinguish destinations.",
                "Use a firewall to enforce access policy. Rules allow or block traffic using characteristics such as the destination address, port or connection state.",
            ],
        )
    return None


def _graph_and_queue(item: dict[str, Any]) -> dict[str, Any] | None:
    if (
        item.get("kind") == "data_structures_graph"
        and item.get("prompt") == AQA_GRAPH_TREE_TASK
    ):
        adjacency = _topic_bank_adjacency(item.get("context"), item.get("stimulus"))
        # Exactly four printed vertices. Enumerate the possible triangles
        # and four-cycles to give a concrete, independently derived witness.
        cycle = next(
            (
                path + path[:1]
                for size in (3, 4)
                for path in permutations(sorted(adjacency), size)
                if all(v in adjacency[u] for u, v in pairwise(path + path[:1]))
            ),
            None,
        )
        if "E" in adjacency or cycle is None:
            raise ValueError(
                "printed tree contrast requires a cycle and a new isolated vertex"
            )
        return _written_structure_result(
            AQA_GRAPH_TREE_CONTRAST_SCOPE,
            [
                f"The listed edges form the cycle {'-'.join(cycle)}, while a tree must be acyclic.",
                "Adding the new vertex E without edges disconnects the enlarged graph.",
            ],
        )
    if item.get("kind") == "data_structures_choice" and item.get("prompt") in (
        _QUEUE_REVERSE_TASK,
        _QUEUE_STORAGE_COMPARE_TASK,
    ):
        source = item.get("stimulus")
        if (
            re.fullmatch(
                r"A service queues (?:print jobs|delivery requests|maintenance requests)\. "
                r"Dynamic linked storage uses references; fixed arrays reserve capacity\.",
                str(item.get("context", "")),
            )
            is None
            or not isinstance(source, dict)
            or source.get("kind") != "text"
            or source.get("lines") != ["The same queue may be emptied and refilled."]
            or any(
                source.get(field)
                for field in ("diagram", "headers", "code", "rows", "sql_contract")
            )
        ):
            raise ValueError("unsupported printed queue reversal constraint")
        if item["prompt"] == _QUEUE_STORAGE_COMPARE_TASK:
            return _written_structure_result(
                AQA_QUEUE_STORAGE_COMPARE_SCOPE,
                [
                    "A linked queue can allocate a node when a request arrives. A fixed array must reserve capacity in advance.",
                    "As requests leave, the linked nodes can be released, while the array retains its reserved slots.",
                    "A linked node needs an extra link. Indexed array access addresses a slot directly without following links.",
                    "Node allocation and release take time and an unreleased allocation can leak. Flexible capacity helps when queue size varies, while a known size can favour reserving an array.",
                ],
            )
        return _written_structure_result(
            AQA_QUEUE_STACK_REVERSE_SCOPE,
            [
                "Remove each front item from the queue and push it on the stack.",
                "Pop items from the stack into the same queue, so the first removal returns last.",
            ],
        )
    return None


def _software_questions(item: dict[str, Any]) -> dict[str, Any] | None:
    if (
        item.get("kind") == "software_classification"
        and item.get("prompt") == AQA_LANGUAGE_LEVELS_TASK
        and not item.get("response_slots")
    ):
        return _written_structure_result(
            AQA_LANGUAGE_LEVELS_SCOPE,
            [
                "An assembly programmer can select registers that a high-level translator normally selects on the programmer's behalf.",
                "High-level constructs hide instruction sequences, reducing the work of implementing each operation compared with writing assembly.",
                "Assembly encodes processor-specific operations. A different compiler can implement the same portable high-level source for a new instruction set.",
                "A wrong comparison operator can translate successfully in either language. Testing is needed to reveal incorrect behaviour.",
            ],
        )
    if (
        item.get("kind") == "software_classification"
        and item.get("prompt")
        in (AQA_SOFTWARE_PURPOSE_TASK, _LEGACY_SOFTWARE_PURPOSE_TASK)
        and not item.get("response_slots")
    ):
        if item["prompt"] == AQA_SOFTWARE_PURPOSE_TASK:
            _validate_software_figure(item.get("stimulus"))
        return _written_structure_result(
            AQA_SOFTWARE_PURPOSE_SCOPE,
            [
                "Utility software maintains, protects or configures the computer system itself.",
                "Application software supports a task the user wants to carry out.",
            ],
        )
    classification = _software_classification(item)
    if classification is not None:
        return classification
    return None


def _hash_and_stack(item: dict[str, Any]) -> dict[str, Any] | None:
    if (
        item.get("kind") == "data_structures_hash"
        and item.get("context") in AQA_HASH_STEMS
        and not item.get("stimulus")
        and not item.get("response_slots")
    ):
        prompt = item.get("prompt", "")
        if prompt == AQA_LINEAR_PROBING_TASK:
            scope = AQA_LINEAR_PROBING_SCOPE
            steps = [
                "Hash the new integer key to find its initial slot.",
                "When a collision occurs, check the next slot modulo the capacity.",
                "Insert the key at the first free slot.",
                "If every slot has been checked and none is free, report a full table.",
            ]
        elif prompt == AQA_HASH_LOAD_TASK:
            scope = AQA_HASH_LOAD_SCOPE
            steps = [
                "With few free slots, collisions and linear probing build clusters of occupied slots.",
                "Insertion and search may scan a long cluster, requiring up to a number of probes proportional to capacity.",
            ]
        else:
            steps = []
        if steps:
            return _written_structure_result(scope, steps)
    if (
        item.get("kind") == "data_structures_stack_queue"
        and not item.get("stimulus")
        and not item.get("response_slots")
        and aqa_circular_dequeue_task(item.get("context"), item.get("prompt"))
    ):
        # Derive the operation from the public representation. No question
        # rubric is read by this interpreter.
        steps = [
            "If count is zero, report an empty queue without reading or changing it.",
            "Save the array entry addressed by front before changing front.",
            "Advance front by one modulo the array capacity.",
            "Decrement count and return the saved entry.",
        ]
        return {
            "answer": " ".join(steps),
            "mark_points": steps,
            "steps": steps,
            "verified_scope": AQA_CIRCULAR_DEQUEUE_SCOPE,
        }
    if (
        item.get("kind") == "data_structures_stack_queue"
        and not item.get("stimulus")
        and not item.get("response_slots")
        and aqa_circular_reuse_task(item.get("context"), item.get("prompt"))
    ):
        steps = list(AQA_CIRCULAR_REUSE_REASONING)
        return {
            "answer": " ".join(steps),
            "mark_points": steps,
            "steps": steps,
            "verified_scope": AQA_CIRCULAR_REUSE_SCOPE,
        }
    return None


def _traversal_and_matrix(item: dict[str, Any]) -> dict[str, Any] | None:
    calls = _paper_recursive_calls(item)
    if calls is not None:
        return {
            "answer": calls,
            "mark_points": dict(calls),
            "steps": [
                "Read the starting n and use n - 1 for the first call.",
                "Apply n - 1 again in that call; neither starting argument is the base case.",
            ],
            "verified_scope": AQA_RECURSIVE_CALLS_SCOPE,
        }
    trace = aqa_recursive_trace(item)
    if trace is not None:
        answers = trace.answer_slots()
        return {
            "answer": answers,
            "mark_points": dict(answers),
            "steps": [
                "Record the call before checking whether the current vertex is the target.",
                "For each non-target vertex, add it to visited and try unvisited neighbours in printed order.",
                "Stop when a call reaches the target; otherwise return False after all reachable vertices are tried.",
            ],
            "verified_scope": AQA_RECURSIVE_TRACE_SCOPE,
        }
    cells = _paper_matrix_cells(item)
    if cells is not None:
        return {
            "answer": cells,
            "mark_points": dict(cells),
            "steps": [
                "Mark each cell from the printed adjacency list in vertex order 1 to 6."
            ],
            "verified_scope": AQA_ADJACENCY_MATRIX_CELLS_SCOPE,
        }
    matrix = aqa_adjacency_matrix_rows(item)
    if matrix is not None:
        if any(slot.startswith("column-") for slot in matrix):
            steps = [
                "Add the declared isolated vertex without introducing an edge; its row and column have no neighbours."
            ]
        elif item.get("prompt") == AQA_TWO_STEP_MATRIX_TASK:
            steps = [
                "Follow each original edge from A and B, then follow a second edge from each neighbour.",
                "Exclude the start vertex and encode the reachable endpoints in column order A to D.",
            ]
        elif str(item.get("prompt")).startswith(_MATRIX_REMOVAL_TASK):
            steps = [
                "Compare original and new degrees. Remove the edge between the two vertices that lost one neighbour.",
                "Mark both symmetric cells for each remaining edge in the requested vertex order.",
            ]
        else:
            steps = [
                "Mark both symmetric cells for each printed edge in the requested vertex order."
            ]
        return {
            "answer": matrix,
            "mark_points": dict(matrix),
            "steps": steps,
            "verified_scope": AQA_ADJACENCY_MATRIX_SCOPE,
        }
    return None


def _solve_typed_inputs(source: ComputerScienceInput) -> dict[str, Any]:
    numbers: dict[str, Decimal | int | float] = {}
    outputs: list[NumericOutput] = []
    texts: list[CheckedTextOutput] = []

    def number(
        role: str, label: str, value: int | Decimal, unit: Literal["1", "bytes"] = "1"
    ) -> None:
        numbers[role] = Decimal(value)
        outputs.append(
            NumericOutput(
                role=role,
                unit=unit,
                decimal_places=0,
                scheme_pattern=rf"^{re.escape(label)}:[ \t]*(?P<value>{NUMBER})",
            )
        )

    def text(role: str, label: str, value: str) -> None:
        texts.append(
            CheckedTextOutput(
                role=role,
                value=value,
                whole_statement=True,
                scheme_pattern=rf"^{re.escape(label)}:[ \t]*(.*?)\.[ \t]*$",
            )
        )

    if isinstance(source, SumTrace):
        totals = source.totals()
        for index, total in enumerate(totals, 1):
            number(f"iteration-{index}-total", f"After iteration {index}, total", total)
        number("output", "Final output", totals[-1])
        accumulation = (
            "For each reading, add it if it exceeds the threshold, otherwise subtract it."
            if source.mode == "add-or-subtract"
            else "Apply the strict greater-than test and conditional accumulation at each iteration."
        )
        steps = [
            "Initialise total; use zero-based indexing and the inclusive loop bound.",
            accumulation,
            "Print once, after the complete loop; intermediate totals are not printed outputs.",
        ]
    elif isinstance(source, DenaryHex):
        text("hexadecimal", "Hexadecimal", f"{source.value:02X}")
        steps = [
            "Divide the denary value by sixteen; encode the quotient and remainder as hexadecimal digits."
        ]
    elif isinstance(source, BitmapBytes):
        bits = source.width * source.height * source.depth
        if bits % 8:
            raise ValueError("bitmap source must occupy a whole number of bytes")
        number("file-size", "File size", bits // 8, "bytes")
        steps = [
            "Multiply width by height and bits per pixel.",
            "Divide bits by eight to obtain bytes.",
        ]
    elif isinstance(source, SoundBytes):
        bits = (
            source.sample_rate * source.sample_depth * source.duration * source.channels
        )
        if bits % 8:
            raise ValueError("sound source must occupy a whole number of bytes")
        number("file-size", "File size", bits // 8, "bytes")
        steps = [
            "Multiply sample rate, duration, depth and channel count.",
            "Convert bits to bytes by dividing by eight.",
        ]
    elif isinstance(source, UnsignedSum):
        total = source.left + source.right
        text("8-bit-result", "8-bit result", f"{total % 256:08b}")
        text("overflow", "Overflow", "yes" if total > 255 else "no")
        steps = [
            "Add corresponding binary place values with carries.",
            "Retain the low eight bits as the requested result.",
            "Use the carry beyond bit seven to decide whether unsigned overflow occurred.",
        ]
    elif isinstance(source, FloatingEncode):
        text("representation", "Floating representation", _floating_encoding(source))
        steps = [
            "Normalise the positive binary fraction to a leading 01 mantissa.",
            "Encode the exact signed mantissa and two's-complement exponent in the declared widths.",
        ]
    elif isinstance(source, FunctionalListOperations):
        filtered = [
            value for value in source.values if value > source.filter_greater_than
        ]
        mapped = [value * source.map_multiplier for value in source.values]
        texts.extend(
            [
                CheckedTextOutput(
                    role="filtered-values",
                    value=str(filtered),
                    whole_statement=True,
                    scheme_pattern=r"^filtered values = (\[.*\])\.$",
                ),
                CheckedTextOutput(
                    role="mapped-values",
                    value=str(mapped),
                    whole_statement=True,
                    scheme_pattern=r"^mapped values = (\[.*\])\.$",
                ),
            ]
        )
        number(
            "total-values",
            "total values =",
            sum(source.values),
        )
        number(
            "total-mapped",
            "total (mapped values) =",
            sum(mapped),
        )
        outputs[-2] = outputs[-2].model_copy(
            update={"scheme_pattern": rf"^total values = (?P<value>{NUMBER})\."}
        )
        outputs[-1] = outputs[-1].model_copy(
            update={
                "scheme_pattern": rf"^total \(mapped values\) = (?P<value>{NUMBER})\."
            }
        )
        steps = [
            "Filter the supplied values using the strict greater-than threshold.",
            "Apply the multiplier independently to every original list item.",
            "Fold each requested list from zero using addition.",
        ]
    else:
        operation = {
            "A OR B": lambda a, b: a or b,
            "(NOT A) AND B": lambda a, b: (not a) and b,
            "A XOR B": lambda a, b: a != b,
        }[source.expression]
        for index, inputs in enumerate(source.inputs, 1):
            if set(inputs) != {"A", "B"}:
                raise ValueError("Boolean input rows must bind every variable")
            number(
                f"case-{index}",
                f"Case {index} output",
                int(operation(inputs["A"], inputs["B"])),
            )
        steps = [
            "Apply operator precedence to each separately supplied input case; equal results are permitted."
        ]
    result: dict[str, Any] = (
        numeric_result(numbers, outputs, steps)
        if outputs
        else {
            "answer": {},
            "mark_points": {},
            "numeric_results": {},
            "numeric_checks": [],
            "steps": steps,
            "evidence_ids": [],
        }
    )
    for check in texts:
        result["answer"][check.role] = result["mark_points"][check.role] = check.value
    result["text_checks"] = [check.model_dump(mode="json") for check in texts]
    return result
