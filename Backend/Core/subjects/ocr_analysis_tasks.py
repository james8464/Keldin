"""Code-derived verification for fixed OCR algorithm and data-structure questions."""

import re
from copy import copy
from dataclasses import dataclass
from itertools import product
from typing import ClassVar

BINARY_PROGRESS_SCOPE = "ocr-cs-binary-search-progress-v1"
OCR_BUS_WIDTH_DRAFT = "Explain how address-bus width and data-bus width affect a processor's memory transfers, and distinguish the directions of information flow on these buses."
OCR_BUS_WIDTH_PROMPT = (
    "Explain why adding one line to an address bus has a different effect from adding "
    "one line to a data bus. Account for the exact change in each capacity and why only "
    "one of these buses reverses direction between processor reads and writes."
)
OCR_BUS_WIDTH_SCOPE = "ocr-cs-memory-bus-width-v2"
OCR_CIRCULAR_QUEUE_DRAFT = (
    "Explain the two separate roles of modulo arithmetic and the full-queue test in a circular queue. "
    "The implementation reserves one empty position and advances tail using (tail + 1) MOD capacity."
)
OCR_CIRCULAR_QUEUE_SCOPE = "ocr-cs-modulo-and-full-test-v2"
OCR_CIRCULAR_QUEUE_PROMPT = (
    "Explain how (tail + 1) MOD capacity advances tail in a zero-based circular queue "
    "and why this helps after removals. Explain how to test for full and empty. "
    "One slot is reserved, head is the removal index and tail is the insertion index."
)
OCR_SHORT_CIRCUIT_DRAFT = (
    "Explain why index < length AND values[index] > limit must use short-circuit evaluation, "
    "in that order, when index might be outside the array."
)
OCR_SHORT_CIRCUIT_PROMPT = (
    "Assume index is non-negative. Explain why index < length AND values[index] > limit "
    "must use short-circuit evaluation in that order."
)
OCR_MEMORY_READ_PROMPT = "Explain how a processor reads memory location 42, which holds 17. Include what each bus carries, in which direction and how the value transfer differs for a write."
OCR_PROCESSOR_DESIGN_PROMPT = (
    "Develop a register-transfer trace using memory-mapped input 240 and output 241. "
    "Increment the input, store the result at main memory address 42, then output it. "
    "Show registers and all address, data and control bus directions."
)
OCR_PROCESSOR_DESIGN_SCOPE = "ocr-cs-processor-input-storage-design-v1"
OCR_WARNING_CIRCUIT_SCOPE = "ocr-cs-warning-circuit-design-v1"
OCR_WARNING_CIRCUIT_PROMPT = (
    "Draw a labelled logic circuit for a warning system. The warning W must be on when "
    "sensor A is on and sensor B is off, or whenever override C is on. "
    "Show the intermediate signal and all gate connections."
)
OCR_NORMAL_FORMS_PROMPT = (
    "Describe the conditions for first, second and third normal form, "
    "and one purpose of normalising a relational database."
)
OCR_NORMAL_FORMS_SCOPE = "ocr-cs-relational-normal-forms-v1"
OCR_WEB_LOG_PROMPT = (
    "Develop pseudocode for a web-log routine that reads URL strings until end of file, "
    "counts visits to each URL and outputs every URL with its count. Use a dictionary and "
    "do not discard repeat visits."
)
OCR_WEB_LOG_SCOPE = "ocr-cs-web-log-count-v1"
OCR_RECORD_TRANSFER_PROMPT = (
    "Develop pseudocode for a record-transfer routine. For each received record, compare its "
    "supplied digest with hash(record.data). Store only records whose digests match, and "
    "report a failed check without stopping later records."
)
OCR_RECORD_TRANSFER_SCOPE = "ocr-cs-record-transfer-digest-v1"
OCR_QUEUE_URGENCY_SCOPE = "ocr-cs-fifo-urgency-v1"
OCR_QUEUE_URGENCY_PROMPT = (
    "Evaluate the suitability of a queue for a service required to process accepted requests in "
    "arrival order, but also to respond quickly to urgent requests. Explain the queue's operation "
    "and reach a conditional conclusion."
)
OCR_DATA_RULES_SCOPE = "ocr-cs-data-protection-and-access-v1"
OCR_DATA_RULES_PROMPT = (
    "Describe two data-protection principles and the unauthorised-access offence "
    "under computer-misuse legislation."
)
OCR_LICENSE_SCOPE = "ocr-cs-software-copyright-and-licensing-v1"
OCR_LICENSE_PROMPT = (
    "Describe how copyright protects software and how proprietary and open-source "
    "licences differ in permitted use of source code."
)
OCR_PROCESSOR_TABLE_SCOPE = "ocr-cs-controller-processor-table-v2"
OCR_SOFTWARE_TABLE_SCOPE = "ocr-cs-appointment-software-table-v1"
OCR_SOFTWARE_TABLE_PROMPT = (
    "Complete the table for a clinic that books appointments and shares a printer. "
    "Give one answer in each blank response cell. The five row labels are "
    "operating system role, application role, benefit of OS services, reliability limitation and clinic use."
)
OCR_PROCESSOR_TABLE_PROMPT = (
    "Complete the table. Explain the single-core instruction cycle, multicore operation, "
    "parallel benefit and dependency hazard. A 3-core controller runs 7 independent 6 ms tasks. "
    "Once all finish, it runs 2 sequential 4 ms tasks. Each occupies one core. "
    "Ignore overheads. Calculate minimum time with working."
)

OCR_TABLE_ROWS = {
    OCR_SOFTWARE_TABLE_PROMPT: (
        "Operating system role",
        "Application role",
        "Benefit of OS services",
        "Reliability limitation",
        "Clinic use",
    ),
    OCR_PROCESSOR_TABLE_PROMPT: (
        "Single-core instruction cycle",
        "Multicore operation",
        "Parallel benefit",
        "Dependency hazard",
        "Minimum time",
    ),
}


def _table_credit(prompt: str, entries: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(
        f"{label}: {entry}"
        for label, entry in zip(OCR_TABLE_ROWS[prompt], entries, strict=True)
    )


@dataclass(frozen=True)
class AnalysisTask:
    scope: str
    marks: int
    objective: str
    operation: str
    band: str
    points: tuple[str, ...]
    steps: tuple[str, ...] = ()
    credit_weights: tuple[int, ...] = ()
    credit_objectives: tuple[str, ...] = ()

    @property
    def kind(self) -> str:
        if self.scope == OCR_WARNING_CIRCUIT_SCOPE:
            return "diagram"
        return {"program": "programming", "transform": "table"}.get(
            self.operation, "analysis"
        )


ANALYSIS_TASKS = {
    OCR_QUEUE_URGENCY_PROMPT: AnalysisTask(
        OCR_QUEUE_URGENCY_SCOPE,
        4,
        "AO3",
        "judge",
        "high",
        (
            "The queue inserts requests at the rear.",
            "Removing from the front processes requests in arrival order.",
            "A queue meets the fairness requirement, but an urgent arrival still waits behind earlier requests.",
            "It is suitable if arrival order has priority; a priority queue is preferable if urgency must override that order.",
        ),
        credit_objectives=("AO1", "AO1", "AO3", "AO3"),
    ),
    OCR_DATA_RULES_PROMPT: AnalysisTask(
        OCR_DATA_RULES_SCOPE,
        3,
        "AO1",
        "describe",
        "low",
        (
            "Personal data is collected for specified legitimate purposes and not incompatibly reused.",
            "Personal data must be protected against unauthorised processing or accidental loss.",
            "Knowingly securing unauthorised access to computer programs or data is an offence.",
        ),
    ),
    OCR_LICENSE_PROMPT: AnalysisTask(
        OCR_LICENSE_SCOPE,
        3,
        "AO1",
        "describe",
        "low",
        (
            "Copyright restricts unauthorised copying or adaptation of the software.",
            "A proprietary licence normally withholds permission to inspect, modify or redistribute the source.",
            "An open-source licence permits source inspection, modification and redistribution subject to its stated conditions.",
        ),
    ),
    OCR_NORMAL_FORMS_PROMPT: AnalysisTask(
        OCR_NORMAL_FORMS_SCOPE,
        4,
        "AO1",
        "describe",
        "standard",
        (
            "First normal form uses atomic attribute values with no repeating groups.",
            "Second normal form is in first normal form with no partial dependency on a composite key.",
            "Third normal form is in second normal form with no transitive non-key dependency.",
            "Normalisation reduces redundant storage and the associated update, insertion or deletion anomalies.",
        ),
    ),
    OCR_WEB_LOG_PROMPT: AnalysisTask(
        OCR_WEB_LOG_SCOPE,
        6,
        "AO3",
        "program",
        "standard",
        (
            "Initialise an empty dictionary.",
            "Read each line until end of file.",
            "Use the URL string as the dictionary key.",
            "Initialise a previously unseen URL's count.",
            "Increment the count on each occurrence.",
            "Iterate over dictionary entries and output each URL and count.",
        ),
    ),
    OCR_RECORD_TRANSFER_PROMPT: AnalysisTask(
        OCR_RECORD_TRANSFER_SCOPE,
        5,
        "AO3",
        "program",
        "standard",
        (
            "Iterate over all received records.",
            "Compute the hash of each record's data.",
            "Compare the computed and supplied digest.",
            "Store the record only on a matching digest.",
            "Report a mismatch and continue processing subsequent records.",
        ),
    ),
    OCR_WARNING_CIRCUIT_PROMPT: AnalysisTask(
        OCR_WARNING_CIRCUIT_SCOPE,
        4,
        "AO3",
        "design",
        "standard",
        (
            "A NOT gate produces NOT B.",
            "An AND gate combines A and NOT B.",
            "An OR gate combines the AND output with C.",
            "A, B, C and W are labelled and connected without ambiguity.",
        ),
        (
            "Invert B to detect when the B sensor is off.",
            "Combine A with the inverted B to make the intermediate sensor signal.",
            "OR the sensor signal with C to make output W.",
            "Check W for inputs ABC from 000 through 111: "
            + "".join(
                str(int((a and not b) or c)) for a, b, c in product((0, 1), repeat=3)
            ),
        ),
    ),
    "Describe the separate roles of a translator, a linker and a loader when preparing and running a program.": AnalysisTask(
        "ocr-cs-translator-linker-loader-v1",
        3,
        "AO1",
        "describe",
        "low",
        (
            "A translator converts source code into an executable or intermediate form.",
            "A linker combines object code with required library code and resolves external references.",
            "A loader places the executable and its required data into memory ready for execution.",
        ),
    ),
    OCR_SOFTWARE_TABLE_PROMPT: AnalysisTask(
        OCR_SOFTWARE_TABLE_SCOPE,
        5,
        "AO1",
        "transform",
        "standard",
        _table_credit(
            OCR_SOFTWARE_TABLE_PROMPT,
            (
                "The operating system manages hardware resources and provides services to running programs.",
                "An application performs a task for the user using services provided by the operating system.",
                "Shared operating-system device services allow applications to use hardware without implementing device drivers separately.",
                "A driver fault can prevent applications using the device.",
                "The clinic’s booking application stores appointment times or the OS queues print jobs for the shared printer.",
            ),
        ),
        credit_objectives=("AO1", "AO1", "AO1", "AO1", "AO2"),
    ),
    OCR_PROCESSOR_TABLE_PROMPT: AnalysisTask(
        OCR_PROCESSOR_TABLE_SCOPE,
        5,
        "AO1",
        "transform",
        "standard",
        _table_credit(
            OCR_PROCESSOR_TABLE_PROMPT,
            (
                "The core fetches an instruction, decodes it to identify the operation and executes it.",
                "Separate cores can follow different instruction streams concurrently because each has its own execution resources.",
                "Overlapping independent work reduces elapsed time compared with running the same jobs in sequence.",
                "Running a dependent task too early can use a stale value because its predecessor has not supplied the new result.",
                "3 × 6 + 2 × 4 = 26 ms.",
            ),
        ),
        credit_objectives=("AO1", "AO1", "AO1", "AO1", "AO2"),
    ),
    OCR_PROCESSOR_DESIGN_PROMPT: AnalysisTask(
        OCR_PROCESSOR_DESIGN_SCOPE,
        4,
        "AO3",
        "program",
        "standard",
        (
            "Design a read cycle that addresses input 240, asserts READ and loads its data into a register.",
            "Increment the input in a register and retain the result for both writes.",
            "Write that result to main memory at 42 using WRITE. Require the transfer directions on all three buses for this cycle.",
            "Complete the trace with a WRITE of the same result to output 241. For each I/O mark require its address, control and data directions.",
        ),
        (
            "Send address 240 and READ to the input controller, then load the returned data into ACC.",
            "Compute ACC + 1 and copy the result into MDR without losing it after the first write.",
            "Drive address 42, the incremented data and WRITE from the CPU to memory.",
            "Drive address 241, the retained data and WRITE from the CPU to the output controller.",
        ),
    ),
    "Explain how a larger cache, a higher clock speed and additional processor cores can each improve processor performance.": AnalysisTask(
        "ocr-cs-processor-performance-v1",
        3,
        "AO1",
        "explain",
        "low",
        (
            "A larger cache can retain more frequently needed instructions or data, reducing slower main-memory accesses.",
            "A higher clock speed provides more clock cycles per second, potentially executing more instructions per second.",
            "Additional cores can execute independent tasks in parallel when the workload and software permit it.",
        ),
    ),
    "Explain why capacity, access speed and durability are separate considerations when selecting a secondary-storage device.": AnalysisTask(
        "ocr-cs-secondary-storage-selection-v1",
        3,
        "AO1",
        "explain",
        "low",
        (
            "Capacity determines whether the required quantity of data can be retained.",
            "Access speed affects the time taken to retrieve or save data.",
            "Durability affects whether data remains available despite wear or physical handling.",
        ),
    ),
    "Explain the fetch stage of the fetch-decode-execute cycle. Include how the instruction address is selected, "
    "how the instruction reaches the current instruction register and how the next address is prepared.": AnalysisTask(
        "ocr-cs-instruction-fetch-v1",
        3,
        "AO1",
        "explain",
        "low",
        (
            "The program counter's address is copied to the memory address register and sent to memory.",
            "The memory-read signal retrieves the instruction into the memory data register, then the current instruction register.",
            "The program counter is incremented to address the next sequential instruction.",
        ),
    ),
    "Explain the fetch, decode and execute stages for an instruction that adds a stored operand to the accumulator.": AnalysisTask(
        "ocr-cs-accumulator-add-v1",
        4,
        "AO1",
        "explain",
        "standard",
        (
            "The program counter identifies the instruction address, copied to the memory address register.",
            "The instruction is read through the memory data register into the current instruction register.",
            "The control unit decodes the opcode and identifies the operand address.",
            "The operand is fetched and the arithmetic logic unit adds it to the accumulator, storing the result there.",
        ),
    ),
    "Explain why increasing clock speed, cache size or core count does not guarantee a proportional performance improvement.": AnalysisTask(
        "ocr-cs-processor-performance-limits-v1",
        3,
        "AO1",
        "explain",
        "low",
        (
            "A processor may wait for memory or input/output, so faster clock cycles do not remove every delay.",
            "Increasing cache size gives little benefit if the working set already fits or has poor reuse.",
            "Sequential dependencies prevent all work being divided between additional cores.",
        ),
    ),
    OCR_BUS_WIDTH_PROMPT: AnalysisTask(
        OCR_BUS_WIDTH_SCOPE,
        4,
        "AO1",
        "explain",
        "standard",
        (
            "Each old address pattern gains two possible values for the extra bit, doubling the number of distinct addresses.",
            "One extra data line carries one more bit in parallel per transfer, without selecting extra addresses.",
            "The processor selects the memory location for both operations, so the address travels towards memory in both.",
            "The data source changes from memory on a read to the processor on a write, reversing the data flow.",
        ),
    ),
    OCR_BUS_WIDTH_DRAFT: AnalysisTask(
        "ocr-cs-memory-bus-width-v1",
        4,
        "AO1",
        "explain",
        "standard",
        (
            "An n-bit address bus can identify at most 2 to the power n distinct addresses.",
            "A wider data bus can transfer more bits in one transfer.",
            "Addresses are sent from the processor to the addressed device.",
            "The data bus is bidirectional because data can be read from or written to memory.",
        ),
    ),
    OCR_MEMORY_READ_PROMPT: AnalysisTask(
        "ocr-cs-memory-read-buses-v1",
        4,
        "AO1",
        "explain",
        "standard",
        (
            "The address bus carries address 42 from the processor to memory.",
            "The data bus carries value 17 from memory to the processor.",
            "The control bus carries the memory-read request from the processor to memory.",
            "On a write the direction on the data bus reverses, with the processor supplying the new value to memory.",
        ),
        (
            "Send address 42 from the processor to memory.",
            "Assert the read signal on the control bus so memory reads the addressed location.",
            "Transfer the addressed value 17 back to the processor on the data bus. A write sends data the other way, from processor to memory.",
        ),
    ),
    "Develop a Record class constructor that accepts an identifier and name, stores both in instance "
    "fields, sets status to 'new' and creates a separate empty bookings list for each instance.": AnalysisTask(
        "ocr-cs-record-constructor-v1",
        5,
        "AO3",
        "program",
        "standard",
        (
            "Define the constructor in Record.",
            "Accept identifier and name parameters.",
            "Assign both supplied values to the corresponding instance fields.",
            "Initialise the instance status to 'new'.",
            "Create a new empty list for that instance's bookings.",
        ),
        (
            "Define the class constructor with identifier and name inputs.",
            "Store the two inputs on the instance.",
            "Set the instance's initial status.",
            "Allocate a separate list during construction.",
        ),
        (2, 0, 1, 1, 1),
    ),
    "Explain the behaviour of visit(node): if node is not null, call visit(node.next), "
    "then print node.name. Consider output order, termination and memory for a long acyclic linked list.": AnalysisTask(
        "ocr-cs-reverse-recursive-visit-v1",
        5,
        "AO2",
        "analyse",
        "standard",
        (
            "The recursive call happens before printing the current node.",
            "Each call waits for the remaining suffix of the list.",
            "Names are printed as calls return, so their order is reversed.",
            "The null link ends recursion.",
            "Suspended calls occupy stack space proportional to the list length.",
        ),
        (
            "Calls move along the list before printing and stop at the null link.",
            "On return, each suspended call prints its own name, reversing the output.",
            "A longer list keeps more calls suspended, so the stack grows linearly.",
        ),
    ),
    "Explain why a shallow copy of an object with a mutable bookings list does not provide "
    "an independent backup. Contrast copying scalar fields and copying the list's contents; "
    "consider both appending an entry and editing a mutable entry.": AnalysisTask(
        "ocr-cs-shallow-bookings-copy-v1",
        6,
        "AO2",
        "analyse",
        "standard",
        (
            "A shallow copy creates a separate outer object.",
            "Its list field still references the same list.",
            "Appending via either object changes the shared list.",
            "Copying the list itself separates later appends.",
            "Mutable entries can still be shared between the two lists.",
            "Independent edits to those entries require copying the relevant nested objects too.",
        ),
        (
            "A separate outer object allows a scalar field to be reassigned independently.",
            "The shared list still exposes appends through either outer object.",
            "Copying that list stops appends from propagating across objects.",
            "Entries are still shared, so independent changes need copies of the mutable entries.",
        ),
    ),
    "Explain why a routine that validates a file path and then opens the file must still "
    "handle an open error. Another process may rename the file between these operations.": AnalysisTask(
        "ocr-cs-file-open-after-check-v1",
        4,
        "AO2",
        "analyse",
        "standard",
        (
            "Validation and opening are separate operations.",
            "The path can become invalid after the successful check.",
            "The open can therefore fail despite earlier validation.",
            "Handling the open failure permits a controlled error report instead of an unhandled exception.",
        ),
        (
            "The old path passes the initial validity check.",
            "A rename between check and open can make the old path unavailable.",
            "Handling the failed open gives the caller a controlled error.",
        ),
    ),
    "Explain why placing one mutable bookings list on the class, rather than "
    "creating a list for each object, can mix different customers' bookings.": AnalysisTask(
        "ocr-cs-shared-bookings-v1",
        3,
        "AO2",
        "analyse",
        "low",
        (
            "The class-level list is a single shared object.",
            "Appending through one customer's object changes that shared list.",
            "Other customers' objects therefore observe entries not belonging exclusively to them.",
        ),
        (
            "Both customers' objects access one class-level bookings list.",
            "An append through either object changes the list observed through both objects.",
        ),
    ),
    "Explain why returning from inside a file-reading loop immediately after "
    "storing a valid record fails the requirement to import the entire file.": AnalysisTask(
        "ocr-cs-return-inside-import-v1",
        3,
        "AO2",
        "analyse",
        "low",
        (
            "Return exits the whole routine, not just the current iteration.",
            "The first valid record can therefore end the import.",
            "Later lines are never read or validated, so the stored data is incomplete.",
        ),
        (
            "Returning after storing the first valid line exits the routine.",
            "The remaining lines are never validated or stored.",
        ),
    ),
    OCR_SHORT_CIRCUIT_PROMPT: AnalysisTask(
        "ocr-cs-short-circuit-bounds-v1",
        3,
        "AO2",
        "analyse",
        "low",
        (
            "The bounds test is evaluated before accessing the element.",
            "If it fails, short-circuit evaluation skips the array access.",
            "Evaluating the element test first or evaluating both operands can cause an out-of-bounds error.",
        ),
        (
            "A false bounds check short-circuits the expression before it reads the array.",
            "Without that short-circuit, accessing an index at or beyond length can fail.",
        ),
    ),
    "Explain the effect of backup = active when active refers to a mutable record. "
    "A later statement changes backup.status. Contrast this with constructing a new record containing copies of active's fields.": AnalysisTask(
        "ocr-cs-record-aliasing-v1",
        5,
        "AO2",
        "analyse",
        "standard",
        (
            "Assignment copies the object reference.",
            "Both names therefore identify the same record.",
            "Changing status through backup also changes the status seen through active.",
            "A separately constructed record has a different identity.",
            "Changing its copied scalar status field does not change the original record.",
        ),
        (
            "Assignment makes backup and active refer to the same mutable record.",
            "A write through backup changes the shared status.",
            "Constructing a new record gives the copy a different identity.",
            "A write to the new record's scalar status leaves the original unchanged.",
        ),
    ),
    "Explain why a file-processing routine must handle conversion errors around each record rather than "
    "around the whole loop when the requirement is to reject invalid lines but process all later valid lines.": AnalysisTask(
        "ocr-cs-record-error-handler-v1",
        3,
        "AO1",
        "explain",
        "low",
        (
            "An exception exits the protected block.",
            "A handler outside the loop therefore skips the remaining records after the first failure.",
            "A per-record handler rejects that line and permits the next iteration.",
        ),
    ),
    "Explain which information is relevant to checking whether a booking overlaps an existing booking. "
    "The records contain resource ID, start time, end time, customer name and invoice colour. Justify excluding irrelevant fields.": AnalysisTask(
        "ocr-cs-booking-abstraction-v1",
        4,
        "AO2",
        "analyse",
        "standard",
        (
            "The resource ID establishes whether the bookings compete for the same resource.",
            "Start and end times establish interval overlap.",
            "Customer name does not change whether the resource is occupied.",
            "Invoice colour has no bearing on resource availability; omitting it simplifies the model without losing the required decision.",
        ),
    ),
    "Explain why the sequence save(record); validate(record) violates a requirement that invalid records "
    "must never be stored. Identify the dependency between these two operations.": AnalysisTask(
        "ocr-cs-validation-before-save-v1",
        3,
        "AO2",
        "analyse",
        "low",
        (
            "The record is persisted before its validity is known.",
            "A failed validation does not undo that earlier write.",
            "Saving must depend on successful validation, rather than merely following an unconditional validation call.",
        ),
        (
            "An invalid input is already stored by the time validation can reject it.",
            "Guard the save with a successful validation result to prevent the write.",
        ),
    ),
    "Explain how two threads can lose an update when each reads the same counter, "
    "increments its local copy and writes back without coordination.": AnalysisTask(
        "ocr-cs-lost-counter-update-v1",
        3,
        "AO1",
        "explain",
        "low",
        (
            "Both threads can read the same original value before either writes.",
            "They compute their updates independently from that same starting state.",
            "The later write overwrites the other update instead of combining both increments.",
        ),
    ),
    "Explain the consequences of this record-entry sequence using parallel arrays: "
    "append the name; validate the score; append the score only if valid. "
    "Consider a rejected score followed by an accepted entry.": AnalysisTask(
        "ocr-cs-parallel-array-rejection-v1",
        4,
        "AO2",
        "analyse",
        "standard",
        (
            "The rejected entry leaves a name without a corresponding score.",
            "The array lengths can differ.",
            "A later accepted score can occupy the index of the rejected name.",
            "Looking up matching indices can associate a score with the wrong person.",
        ),
    ),
    OCR_CIRCULAR_QUEUE_PROMPT: AnalysisTask(
        OCR_CIRCULAR_QUEUE_SCOPE,
        4,
        "AO1",
        "explain",
        "standard",
        (
            "MOD makes the next index zero after the last array slot.",
            "This allows slots freed by removals to be reused without shifting items.",
            "The queue is full when the proposed next tail equals head.",
            "An empty queue instead has the current tail equal to head.",
        ),
    ),
    OCR_CIRCULAR_QUEUE_DRAFT: AnalysisTask(
        "ocr-cs-modulo-and-full-test-v1",
        4,
        "AO1",
        "explain",
        "standard",
        (
            "Modulo wraps the tail index to the start of the array.",
            "It keeps the index within the allocated array.",
            "The full test detects when advancing tail would meet head.",
            "Reserving the empty position distinguishes full from empty and prevents overwriting unread entries.",
        ),
    ),
    "Explain why inserting new before current in a linked list must preserve the old link. "
    "Compare new.next = previous.next followed by previous.next = new with performing those assignments "
    "in the opposite order.": AnalysisTask(
        "ocr-cs-linked-insertion-order-v1",
        4,
        "AO2",
        "analyse",
        "standard",
        (
            "In the stated order, new.next retains the old successor.",
            "previous.next then makes the new node reachable.",
            "In the opposite order, previous.next already refers to new when copied.",
            "This makes a self-link and loses the route to the original successor.",
        ),
    ),
    "Explain why the update low = mid can fail to make progress in a binary search when low and high "
    "are adjacent and the target is above the lower item. Contrast low = mid + 1.": AnalysisTask(
        BINARY_PROGRESS_SCOPE,
        3,
        "AO2",
        "analyse",
        "low",
        (
            "Integer midpoint calculation can select the current low index.",
            "Assigning that same index leaves the search interval unchanged.",
            "Adding one removes the tested item and makes the interval shrink.",
        ),
        (
            "For low = 0 and high = 1, integer mid is 0, so low = mid repeats the interval.",
            "Setting low = mid + 1 excludes the tested item and shrinks the interval.",
        ),
    ),
    "Explain the operation of merge sort, including its base case, division, recursive sorting, "
    "merge comparison and handling of remaining items.": AnalysisTask(
        "ocr-cs-merge-sort-operation-v1",
        5,
        "AO1",
        "explain",
        "standard",
        (
            "A list of at most one item is the base case.",
            "Split a larger list into two sublists.",
            "Sort each sublist recursively.",
            "Repeatedly copy the smaller front item while both sublists contain items.",
            "Copy the remaining items once the other sublist is exhausted.",
        ),
    ),
}

ANALYSIS_SCOPES = {task.scope: task for task in ANALYSIS_TASKS.values()}

EDITOR_CHECKS = {
    OCR_QUEUE_URGENCY_SCOPE: (
        "Which conflict does this task ask the candidate to resolve?",
        "Arrival order may leave a later urgent request waiting behind earlier requests.",
        "Urgent requests must always be served first even when arrival order is the strict requirement.",
        "A",
    ),
    OCR_DATA_RULES_SCOPE: (
        "Which pair of topics is the candidate asked to describe?",
        "Storage hardware and file compression",
        "Data-protection principles and unauthorised access",
        "B",
    ),
    OCR_LICENSE_SCOPE: (
        "Which contrast is relevant to the question?",
        "Whether a software licence permits source-code use and modification",
        "Whether a program uses more primary memory than another program",
        "A",
    ),
    OCR_NORMAL_FORMS_SCOPE: (
        "Which condition does second normal form add to first normal form?",
        "No partial dependency on a composite key",
        "No transitive dependency through a non-key attribute",
        "A",
    ),
    OCR_WEB_LOG_SCOPE: (
        "If the same URL occurs three times, what output does the prompt require for it?",
        "One entry with a count of three",
        "One entry with a count of one",
        "A",
    ),
    OCR_RECORD_TRANSFER_SCOPE: (
        "What should the routine do after finding a mismatched digest?",
        "Store the failed record and stop",
        "Report the failure and continue to the next record",
        "B",
    ),
    OCR_WARNING_CIRCUIT_SCOPE: (
        "Which condition must activate W even when the sensor combination is false?",
        "Override C is on",
        "Sensor B is on",
        "A",
    ),
    "ocr-cs-translator-linker-loader-v1": (
        "Which component prepares the executable in memory for execution?",
        "The linker",
        "The loader",
        "B",
    ),
    OCR_SOFTWARE_TABLE_SCOPE: (
        "Which software is responsible for booking appointments in this scenario?",
        "The booking application",
        "The printer's device service",
        "A",
    ),
    OCR_PROCESSOR_TABLE_SCOPE: (
        "What condition does the printed task give for starting sequential work? Suppose one independent task is still running.",
        "A free core is sufficient",
        "All independent tasks must have finished",
        "B",
    ),
    OCR_BUS_WIDTH_SCOPE: (
        "What can a further address line change when the data bus stays the same?",
        "The number of data bits per transfer",
        "The number of distinct address patterns",
        "B",
    ),
    "ocr-cs-memory-bus-width-v1": (
        "What does widening only the data bus change in a single transfer?",
        "The number of bits the transfer can carry",
        "The number of distinct addresses the address bus can identify",
        "A",
    ),
    "ocr-cs-accumulator-add-v1": (
        "Where is the sum stored once the specified addition has executed?",
        "The accumulator",
        "The current instruction register",
        "A",
    ),
    "ocr-cs-processor-performance-limits-v1": (
        "Can more cores run a sequence of instructions at the same time if each needs the preceding result?",
        "Yes, the sequence can always be split between the cores",
        "No, each dependent instruction must wait for the preceding result",
        "B",
    ),
    "ocr-cs-secondary-storage-selection-v1": (
        "A drive holds enough data and retrieves it quickly but breaks when handled. Which consideration does it fail?",
        "Access speed",
        "Durability",
        "B",
    ),
    OCR_PROCESSOR_DESIGN_SCOPE: (
        "When the processed value is saved to main memory, which bus carries that value?",
        "The address bus",
        "The data bus",
        "B",
    ),
    "ocr-cs-processor-performance-v1": (
        "When can additional cores improve performance?",
        "When the software can execute independent work in parallel",
        "When every step must wait for the preceding step to finish",
        "A",
    ),
    "ocr-cs-instruction-fetch-v1": (
        "Which register holds the instruction address before the fetch starts?",
        "The program counter",
        "The current instruction register",
        "A",
    ),
    "ocr-cs-memory-read-buses-v1": (
        "Which bus carries the requested value back from memory to the processor?",
        "The data bus",
        "The address bus",
        "A",
    ),
    "ocr-cs-record-constructor-v1": (
        "What must be true of the bookings lists immediately after creating two separate records?",
        "Both are empty, and each record has its own list",
        "One empty list is shared by the two records",
        "A",
    ),
    "ocr-cs-reverse-recursive-visit-v1": (
        "Which happens first in the printed routine for a non-null node?",
        "The call to visit(node.next)",
        "Printing node.name",
        "A",
    ),
    "ocr-cs-shallow-bookings-copy-v1": (
        "Which reference can still be shared after a shallow copy of the list itself?",
        "References to existing mutable entries",
        "The outer list object itself",
        "A",
    ),
    "ocr-cs-file-open-after-check-v1": (
        "What can make the checked path unavailable before the file is opened?",
        "Another process renames the file",
        "The routine reads the previously validated path",
        "A",
    ),
    "ocr-cs-shared-bookings-v1": (
        "After one customer appends to the class-level list, can another customer's object see that entry through the same list?",
        "Yes, both objects use the class-level list",
        "No, each object uses a different list",
        "A",
    ),
    "ocr-cs-return-inside-import-v1": (
        "Which records cannot be imported if the routine returns after the first valid record?",
        "Valid records later in the file",
        "The first valid record that was already stored",
        "A",
    ),
    "ocr-cs-short-circuit-bounds-v1": (
        "Which expression is skipped when the left side of the short-circuit AND is false?",
        "values[index] > limit",
        "index < length",
        "A",
    ),
    "ocr-cs-record-aliasing-v1": (
        "Immediately after backup = active, how many records do those two names refer to?",
        "The same single record",
        "Two independent records",
        "A",
    ),
    "ocr-cs-record-error-handler-v1": (
        "Which placement lets the loop process valid lines that follow a conversion error?",
        "Handle the error inside the loop",
        "Handle the error outside the loop",
        "A",
    ),
    "ocr-cs-booking-abstraction-v1": (
        "Which field must match for the two bookings to compete for the same resource?",
        "Resource ID",
        "Invoice colour",
        "A",
    ),
    "ocr-cs-validation-before-save-v1": (
        "What does save(record); validate(record) do before the validation?",
        "Write the record",
        "No write",
        "A",
    ),
    "ocr-cs-lost-counter-update-v1": (
        "Just after both reads, before any increment, are the two local copies equal?",
        "Equal",
        "Different",
        "A",
    ),
    "ocr-cs-parallel-array-rejection-v1": (
        "Which append operation does the printed sequence explicitly make conditional on validation?",
        "Appending the name",
        "Appending the score",
        "B",
    ),
    OCR_CIRCULAR_QUEUE_SCOPE: (
        "Which comparison detects a full queue in this implementation?",
        "Current tail equals head",
        "Proposed next tail equals head",
        "B",
    ),
    "ocr-cs-modulo-and-full-test-v1": (
        "What does wrapping the tail to the start tell you about whether the queue is full?",
        "The queue is full only if the next tail would meet head",
        "Any wrap to the start means the queue is full",
        "A",
    ),
    "ocr-cs-linked-insertion-order-v1": (
        "If previous.next is set to new first, what will new.next refer to after the second assignment?",
        "The original successor",
        "The new node itself",
        "B",
    ),
    "ocr-cs-merge-sort-operation-v1": (
        "Once one sorted sublist is empty during the merge, what happens to the rest of the other?",
        "It must be sorted again before use",
        "It is copied in its existing order",
        "B",
    ),
}


def worked_analysis(task: AnalysisTask) -> str:
    if task.scope == OCR_PROCESSOR_TABLE_SCOPE:
        # Read the fixed task's quantities in printed order, independently of the key.
        cores, jobs, job_ms, serial, serial_ms = map(
            int, re.findall(r"\d+", OCR_PROCESSOR_TABLE_PROMPT)
        )
        waves = (jobs + cores - 1) // cores
        elapsed = waves * job_ms + serial * serial_ms
        timing = (
            f"Minimum time: {waves} × {job_ms} + {serial} × {serial_ms} = {elapsed} ms. "
            f"The {jobs} independent tasks need {waves} batches on {cores} cores. "
            "The sequential work starts only after the last batch completes."
        )
        return "\n".join((*task.points[:-1], timing))
    if task.scope == OCR_SOFTWARE_TABLE_SCOPE:
        return "\n".join(task.points)
    if task.scope == OCR_BUS_WIDTH_SCOPE:
        return (
            "For example, extending eight address bits to nine gives "
            f"{2**9} addresses instead of {2**8} because each pattern can be prefixed by either binary digit. "
            "A seventeenth data line adds only one bit per transfer to sixteen parallel bits. "
            "The processor always selects the location, so it sends the address both times. "
            "Memory supplies data for reads but receives it for writes, so only the data direction changes."
        )
    if task.scope == "ocr-cs-memory-bus-width-v1":
        address_bits = 8
        data_bits = 16
        address_count = 1 << address_bits
        return (
            f"For example, {address_bits} address lines can select {address_count} locations, "
            f"while {data_bits} data lines can carry {data_bits} bits per transfer. "
            "The processor sends an address to the device, and a read or write determines the direction of data."
        )
    if task.scope == OCR_PROCESSOR_DESIGN_SCOPE:
        return (
            "MAR ← 240. CPU MAR → input controller (address bus), CPU → input controller "
            "(READ on control bus), input controller → CPU accumulator (data bus). "
            "ACC ← ACC + 1. MDR ← ACC. MAR ← 42. "
            "CPU MAR → main memory (address bus), CPU MDR → main memory (data bus), "
            "CPU → main memory (the control bus requests a write). "
            "MAR ← 241. CPU MAR → output controller (address bus), CPU MDR → output "
            "controller (data bus), CPU → output controller (WRITE on control bus)."
        )
    if task.scope == OCR_WEB_LOG_SCOPE:
        return (
            "counts ← empty dictionary\n"
            "WHILE another URL string can be read from the log\n"
            "    url ← READ one URL string\n"
            "    IF url is not a key in counts THEN counts[url] ← 0\n"
            "    counts[url] ← counts[url] + 1\n"
            "END WHILE\n"
            "FOR EACH url IN counts: OUTPUT url, counts[url]"
        )
    if task.scope == OCR_RECORD_TRANSFER_SCOPE:
        return (
            "FOR EACH record IN receivedRecords\n"
            "    calculatedDigest ← hash(record.data)\n"
            "    IF calculatedDigest = record.suppliedDigest THEN\n"
            "        STORE record\n"
            "    ELSE\n"
            "        REPORT failed check for record\n"
            "    END IF\n"
            "END FOR"
        )
    if task.scope == "ocr-cs-record-constructor-v1":
        return (
            "class Record:\n"
            "    def __init__(self, identifier, name):\n"
            "        self.identifier = identifier\n"
            "        self.name = name\n"
            "        self.status = 'new'\n"
            "        self.bookings = []"
        )
    return _worked_counterexample(task)


def _premature_import(lines: tuple[str, ...]) -> list[int]:
    """Demonstrate the premature return in the printed algorithm."""
    imported = []
    for line in lines:
        if line.isdecimal():
            imported.append(int(line))
            return imported
    return imported


def _worked_counterexample(task: AnalysisTask) -> str:
    # Minimal counterexamples expose the behaviour of each operation.
    if task.scope == "ocr-cs-reverse-recursive-visit-v1":
        names = ("A", "B", "C")
        output = []

        def visit(index: int) -> int:
            if index == len(names):
                return 1
            peak_depth = visit(index + 1)
            output.append(names[index])
            return peak_depth + 1

        depth = visit(0)
        return f"For {names}, output is {output}. Peak depth is {depth} calls including the null case."
    if task.scope == "ocr-cs-shallow-bookings-copy-v1":

        @dataclass
        class Record:
            status: str
            bookings: list[dict[str, int]]

        original = Record("new", [{"slot": 1}])
        backup = copy(original)
        backup.status = "saved"
        backup.bookings.append({"slot": 2})
        shared_count = len(original.bookings)
        backup.bookings = list(backup.bookings)
        backup.bookings.append({"slot": 3})
        backup.bookings[0]["slot"] = 4
        return (
            f"Original status stays {original.status}. The shared append leaves {shared_count} entries, "
            f"and after copying the list the original still has {len(original.bookings)} entries. "
            f"The shared first entry changes to slot {original.bookings[0]['slot']}."
        )
    if task.scope == "ocr-cs-file-open-after-check-v1":
        files = {"bookings.csv": "records"}
        path = "bookings.csv"
        valid_at_check = path in files
        files["archive.csv"] = files.pop(path)
        return (
            f"Validation before the rename is {valid_at_check}; an open using the old path "
            f"can locate the file after the rename: {path in files}."
        )
    if task.scope == "ocr-cs-shared-bookings-v1":

        class Customer:
            bookings: ClassVar[list[str]] = []

        first, second = Customer(), Customer()
        first.bookings.append("A")
        return f"After the first customer's append, the second object sees {second.bookings} through its bookings field."
    if task.scope == "ocr-cs-return-inside-import-v1":
        lines = ("bad", "4", "7")
        return f"For {lines}, the routine returns {_premature_import(lines)} and never reaches the later valid record."
    if task.scope == "ocr-cs-short-circuit-bounds-v1":
        values, limit = [7], 3
        index = length = len(values)
        guarded = index < length and values[index] > limit
        access_first: bool | str
        try:
            access_first = values[index] > limit
        except IndexError:
            access_first = "IndexError"
        return f"At index = length = {length}, the guarded result is {guarded}; evaluating the access first gives {access_first}."
    if task.scope == "ocr-cs-parallel-array-rejection-v1":
        submitted_names: list[str] = []
        scores: list[int] = []
        for name, score in (("Rey", None), ("Jo", 8)):
            submitted_names.append(name)
            if score is not None:
                scores.append(score)
        return f"The arrays are {submitted_names} and {scores}, so the first score is now paired with {submitted_names[0]}."
    if task.scope in {"ocr-cs-modulo-and-full-test-v1", OCR_CIRCULAR_QUEUE_SCOPE}:
        capacity, tail, head = 4, 3, 0
        advance = (tail + 1) % capacity
        return (
            f"For example, with capacity {capacity}, tail {tail} and head {head}, "
            f"the proposed next tail wraps to {advance} and equals head ({head}). "
            "The queue is full, so insertion must be blocked. After a removal advances "
            "head, the same wrap is safe and makes a freed slot available for reuse "
            "without shifting items. An empty queue has current tail equal to head."
        )
    if task.scope == "ocr-cs-linked-insertion-order-v1":
        correct = {"previous": "current"}
        correct["new"] = correct["previous"]
        correct["previous"] = "new"
        reversed_order = {"previous": "new"}
        reversed_order["new"] = reversed_order["previous"]
        return (
            f"In the stated order, previous links to {correct['previous']}, then {correct['new']}. "
            f"Reversing the assignments makes new link to {reversed_order['new']}."
        )
    if task.scope == "ocr-cs-record-aliasing-v1":
        active = {"status": "ready"}
        alias = active
        alias["status"] = "paused"
        copied = dict(active)
        copied["status"] = "finished"
        return (
            f"After both changes, active.status is {active['status']} and the copy "
            f"has status {copied['status']}. Mutating the alias changed active; mutating the new record did not."
        )
    if task.scope == "ocr-cs-record-error-handler-v1":
        lines = ("4", "bad", "7")
        outer, inner = [], []
        try:
            for line in lines:
                outer.append(int(line))
        except ValueError:
            pass
        for line in lines:
            try:
                inner.append(int(line))
            except ValueError:
                continue
        return f"For {lines}, the outer handler processes {outer}; per-line handling processes {inner}."
    if task.scope == "ocr-cs-lost-counter-update-v1":
        counter = 0
        first_read, second_read = counter, counter
        counter = first_read + 1
        counter = second_read + 1
        return f"Both reads see {first_read}. The final value is {counter}, even though two increments were attempted."
    if task.scope == "ocr-cs-booking-abstraction-v1":
        resource, start, end = "A", 2, 5
        booking = ("A", 3, 6)
        overlaps = resource == booking[0] and start < booking[2] and booking[1] < end
        return (
            f"The bookings use resource {resource} and their intervals intersect: {overlaps}. "
            "Changing a name or invoice colour does not change that calculation."
        )
    if task.scope == "ocr-cs-validation-before-save-v1":
        stored = []
        record = {"valid": False}
        stored.append(record)
        return f"Validation returns {record['valid']} after save, but the rejected record is still stored: {record in stored}."
    return " ".join(task.steps or task.points)
