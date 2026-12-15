"""Independently verify AQA stored-program and register tasks."""

from typing import Any

AQA_STORED_PROGRAM_SCOPE = "aqa-stored-program-v1"
AQA_STORE_STEM = (
    "A computer executes machine-code instructions on a processor with a single accumulator. Its STORE instruction copies the "
    "accumulator value to the memory address given in the instruction."
)
AQA_STORE_TASK = (
    "Describe how the processor fetches, decodes and executes STORE. Include "
    "the registers, buses and control signals used for both memory transfers."
)
_CPU_STEMS = (
    "A computer executes machine-code instructions using the stored program concept.",
    AQA_STORE_STEM,
)
_STORE_SCOPE = "aqa-register-store-cycle-v1"


def stored_program_steps(item: dict[str, Any]) -> list[str] | None:
    if (
        item.get("kind") == "stored_program"
        and item.get("subject") == "AQA Computer Science"
        and item.get("context") in _CPU_STEMS
        and item.get("prompt") == "Explain the stored program concept."
        and item.get("marks") == 2
        and not item.get("stimulus")
        and not item.get("response_slots")
    ):
        return [
            "The program's machine instructions are held in main memory.",
            "The processor fetches and executes the instructions sequentially.",
        ]
    return None


AQA_CPU_CYCLE_SCOPE = "aqa-fetch-decode-execute-v1"
AQA_CPU_CIR_SCOPE = "aqa-current-instruction-register-v1"
AQA_CPU_BENEFIT_SCOPE = "aqa-stored-program-benefit-v1"

_CPU_TASKS = {
    (
        "Describe how one instruction is processed during the fetch-decode-execute cycle. "
        "Cover all three stages and state when the program counter is advanced."
    ): (
        AQA_CPU_CYCLE_SCOPE,
        [
            "Copy the address from the program counter to the memory address register and send it on the address bus.",
            "Signal a memory read over the control bus.",
            "Fetch the instruction over the data bus into the memory data register, then copy it to the current instruction register.",
            "Advance the program counter during fetch so it points to the next instruction.",
            "Decode the instruction held in the current instruction register.",
            "Execute the decoded operation by directing the needed processor components.",
        ],
        [
            "The program counter value is copied to the memory address register, then the address bus carries that address to memory",
            "The control unit sends a memory-read signal on the control bus",
            "The data bus carries the instruction from memory to the memory data register, and it is copied to the current instruction register",
            "The program counter is incremented so that it identifies the next instruction",
            "The control unit decodes the instruction in the current instruction register",
            "The control unit issues control signals and the instruction is executed using the ALU, registers or memory as required",
        ],
    ),
    AQA_STORE_TASK: (
        _STORE_SCOPE,
        [
            "Copy the address of the next instruction from PC into MAR.",
            "Send that address over the address bus and request a read on the control bus.",
            "Receive the instruction on the data bus into MDR and copy it to CIR.",
            "Advance PC for the next fetch and decode the STORE opcode in CIR.",
            "Copy the operand address to MAR and the accumulator contents to MDR.",
            "Signal a write on the control bus with the destination on the address bus and the value on the data bus.",
        ],
        [
            "The program counter supplies the instruction address to the memory address register",
            "The address bus carries the address and the control bus carries a read signal",
            "The instruction travels over the data bus via the memory data register to the current instruction register",
            "The program counter advances and the control unit decodes the store instruction",
            "The memory address register receives the destination address and the memory data register receives the accumulator value",
            "A write signal causes the value on the data bus to be stored at the address on the address bus",
        ],
    ),
    "State the role of the accumulator.": (
        "aqa-accumulator-v1",
        [
            "The ALU can place its intermediate result in the accumulator for a subsequent operation."
        ],
        ["It holds intermediate results from arithmetic or logic operations"],
    ),
    "State the role of the status register.": (
        "aqa-status-register-v1",
        [
            "The processor records condition flags such as zero or carry for later tests."
        ],
        ["It holds flags indicating the result of processor operations"],
    ),
    "State the role of the current instruction register.": (
        AQA_CPU_CIR_SCOPE,
        [
            "It holds the current instruction while the processor decodes and executes it."
        ],
        ["It stores the instruction currently being decoded or executed"],
    ),
    "State the role of the program counter.": (
        "aqa-program-counter-v1",
        ["The next fetch takes its instruction address from the program counter."],
        ["It holds the address of the next instruction to be fetched"],
    ),
    "State the role of the memory address register.": (
        "aqa-memory-address-register-v1",
        ["It specifies which location in memory is accessed in the current transfer."],
        ["It holds the address of the memory location being read from or written to"],
    ),
    "State the role of the memory data register.": (
        "aqa-memory-data-register-v1",
        ["It buffers the contents read from memory or the value about to be written."],
        ["It holds the data or instruction being transferred to or from memory"],
    ),
    "State one benefit of the stored program concept.": (
        AQA_CPU_BENEFIT_SCOPE,
        [
            "Loading a different sequence of instructions into memory lets the same hardware perform a different task."
        ],
        [
            "Because instructions are held as addressable data in memory, a different instruction sequence can be loaded and run without redesigning the processor's hardware circuits"
        ],
    ),
}
_CPU_CREDIT = {scope: credit for scope, _, credit in _CPU_TASKS.values()}
AQA_CPU_APPLICATION_SCOPES = frozenset(_CPU_CREDIT)
AQA_CPU_REGISTER_WORKLOADS = {
    scope: ("retrieve", "low", 1, prompt)
    for prompt, (scope, _, _) in _CPU_TASKS.items()
    if prompt.startswith("State the role of the ")
} | {_STORE_SCOPE: ("describe", "standard", 6, AQA_STORE_TASK)}


def solve_cpu_application(item: dict[str, Any]) -> dict[str, Any] | None:
    if (
        item.get("kind") != "stored_program"
        or item.get("subject") != "AQA Computer Science"
        or item.get("context") not in _CPU_STEMS
        or item.get("stimulus")
        or item.get("response_slots")
    ):
        return None
    task = _CPU_TASKS.get(str(item.get("prompt")))
    if task is None or item.get("marks") != len(task[2]):
        return None
    scope, steps, _ = task
    if scope in (_STORE_SCOPE, AQA_CPU_CYCLE_SCOPE) and (scope == _STORE_SCOPE) != (
        item["context"] == AQA_STORE_STEM
    ):
        return None
    return {
        "answer": " ".join(steps),
        "mark_points": steps,
        "steps": steps,
        "verified_scope": scope,
    }


def cpu_application_credit_matches(scope: str, points: list[str]) -> bool:
    return [point.strip().removesuffix(";") for point in points] == _CPU_CREDIT[scope]
