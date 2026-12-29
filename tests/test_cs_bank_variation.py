"""Seeded topic banks keep their reviewed workload and solver contracts."""

from __future__ import annotations

import re
from itertools import product

import pytest
from cspapergen.generator import (
    build_paper1_blueprint,
    build_paper2_blueprint,
    build_topic_question_bank,
)
from cspapergen.ollama_client import (
    _part_solver_item,
    _part_solver_projection,
    _solve_and_reconcile_part,
)
from cspapergen.syllabus import load_syllabus

from Backend.Core.assessment_package import _extract_items
from Backend.Core.subjects.aqa_functional_bank import solve_aqa_functional_bank
from Backend.Core.topic_reference_evidence import (
    audit_topic_bank,
    reviewed_topic_records,
)


@pytest.mark.parametrize("topic", ["4.2", "4.12"])
def test_bank_answers_vary_but_reconcile_with_printed_tasks(topic):
    syllabus = load_syllabus()
    tariffs = set()
    sources = set()
    answers = set()
    for seed in range(24):
        bank = build_topic_question_bank(syllabus, topic_id=topic, seed=seed)
        items = _extract_items(
            bank.model_dump(mode="json"),
            subject="computer_science",
            paper_number=f"bank-{topic}",
        )
        report = audit_topic_bank(items, topic, reviewed_topic_records(topic))
        assert report["passed"], report["coverage"]
        assert sum(item["marks"] for item in items) == 30
        tariffs.add(
            tuple((q.style_id, tuple(p.marks for p in q.parts)) for q in bank.questions)
        )
        if topic == "4.2":
            sources.add((bank.questions[0].stem, bank.questions[1].stem))
        else:
            sources.add(bank.questions[2].stimulus.code)
        for question in bank.questions:
            for part in question.parts:
                solution, _ = _solve_and_reconcile_part(
                    object(), part, _part_solver_projection(question, part)
                )
                if question is bank.questions[3] and part is question.parts[0]:
                    answers.add(solution.answer)
    assert len(tariffs) == 1
    assert len(sources) >= 3
    assert len(answers) >= 6


def test_weighted_trace_requires_four_calculations():
    bank = build_topic_question_bank(load_syllabus(), topic_id="4.12", seed=26080112)
    question = bank.questions[3]
    part = question.parts[0]
    assert "h [] = 0" in question.stimulus.code
    assert "h []" not in part.prompt
    assert part.marks == 4
    task = _part_solver_item(question, part)
    del task["marking"]
    solved = solve_aqa_functional_bank(task)
    assert solved is not None
    assert solved["answer"] == {
        "call-1": "6",
        "call-2": "14",
        "call-3": "31",
        "call-4": "66",
    }
    assert part.marking.points[-1] == "h [4,3,2,6] = 66."
    part.marking.closed_answers["call-4"] = ["0"]
    with pytest.raises(ValueError, match="closed response disagrees at slot call-4"):
        _solve_and_reconcile_part(
            object(), part, _part_solver_projection(question, part)
        )


@pytest.mark.parametrize(
    "calls",
    [
        "h [2], h [3,2], h [1,3,2], and h []",
        "h [2], h [3,9], h [1,3,2], and h [4,1,3,2]",
        "h [2], h [3,2], h [1,3,2], and h [4,9,3,2]",
    ],
)
def test_weighted_trace_rejects_a_given_answer_or_mismatched_suffix(calls):
    bank = build_topic_question_bank(load_syllabus(), topic_id="4.12", seed=31)
    question = bank.questions[3]
    task = _part_solver_item(question, question.parts[0])
    assert solve_aqa_functional_bank(task) is not None
    task["prompt"] = f"Complete a trace table giving the returned value for {calls}."
    assert solve_aqa_functional_bank(task) is None


def test_database_schemes_follow_the_printed_fields_and_booking_counts():
    from Backend.Core.subjects.aqa_sql_derivation import solve_booking_relationships

    syllabus = load_syllabus()
    schemas = set()
    outcomes = set()
    for seed in range(12):
        bank = build_topic_question_bank(syllabus, topic_id="4.10", seed=seed)
        items = _extract_items(
            bank.model_dump(mode="json"),
            subject="computer_science",
            paper_number="bank-4.10",
        )
        report = audit_topic_bank(items, "4.10", reviewed_topic_records("4.10"))
        assert report["passed"], report["coverage"]
        assert sum(item["marks"] for item in items) == 30
        _, booking, design = bank.questions
        schemas.add(booking.stimulus.code)
        for question in (booking, design):
            for part in question.parts:
                _solve_and_reconcile_part(
                    object(), part, _part_solver_projection(question, part)
                )
        copied = _part_solver_item(booking, booking.parts[3])
        copied["prompt"] = re.sub(r"redundant \w+", "redundant Room", copied["prompt"])
        assert solve_booking_relationships(copied) is None
        update = design.parts[2]
        start, first, last = map(int, re.findall(r"\d+", update.prompt))
        final, original, correct = map(
            int, re.findall(r"\d+", " ".join(update.marking.points))
        )
        assert (final, original, correct) == (start - last, start, start - first - last)
        outcomes.add((final, correct))
    assert len(schemas) >= 5
    assert len(outcomes) >= 8


def test_paper_one_hash_and_validator_variants_have_matching_solutions():
    syllabus = load_syllabus()
    insertions = set()
    rules = set()
    for seed in range(8):
        paper, _ = build_paper1_blueprint(syllabus, seed)
        hashing = paper.questions[0]
        machine = next(
            q for q in paper.questions if q.style_id == "finite_state_machine"
        )
        for question in (hashing, machine):
            for part in question.parts:
                _solve_and_reconcile_part(
                    object(), part, _part_solver_projection(question, part)
                )
        insertions.add(hashing.parts[1].prompt)
        rules.add(machine.stem)
        answer = machine.parts[0].marking.closed_answers
        transitions = {
            label.split()[0]: (
                zero or answer["S2-input-0"][0],
                one or answer["S2-input-1"][0],
            )
            for label, zero, one in machine.stimulus.rows
        }
        example = machine.parts[1].marking.accept[0].split(", ")[1].split(".")[0]
        for length in range(7):
            for bits in product("01", repeat=length):
                state = "S0"
                for bit in bits:
                    state = transitions[state][int(bit)]
                    if state == "-":
                        break
                word = "".join(bits)
                valid = word.startswith("1") and (
                    word.count("1") % 2 == 1
                    if "odd" in machine.stem
                    else word.count("0") % 2 == 0
                )
                assert (state == "S1") == valid
                assert bool(re.fullmatch(example, word)) == valid
    assert len(insertions) == len(rules) == 2


def test_paper_two_printed_examples_registers_and_cycle_credit_vary():
    syllabus = load_syllabus()
    diagrams, bitmaps, cycles, registers, numbers = set(), set(), set(), set(), set()
    for seed in range(12):
        paper = build_paper2_blueprint(syllabus, seed)
        software, image, cpu = (paper.questions[i] for i in (0, 2, 6))
        diagrams.add(software.stimulus.diagram)
        bitmaps.add(image.parts[0].marking.closed_answers["result"][0])
        cycles.add(tuple(cpu.parts[1].marking.points))
        registers.add(cpu.parts[2].prompt)
        floating = paper.questions[11]
        numbers.add(floating.parts[4].marking.closed_answers["result"][0])
        for question in (software, image, cpu, floating):
            for part in question.parts:
                if part.open_credit_contract:
                    continue
                _solve_and_reconcile_part(
                    object(), part, _part_solver_projection(question, part)
                )
    assert len(diagrams) >= 4
    assert len(bitmaps) >= 8
    assert len(numbers) >= 8
    assert len(cycles) == 2
    assert len(registers) >= 4
