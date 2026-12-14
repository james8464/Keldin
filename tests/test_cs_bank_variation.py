"""Seeded topic banks keep their reviewed workload and solver contracts."""

from __future__ import annotations

import pytest
from cspapergen.generator import build_topic_question_bank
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


def test_weighted_trace_rejects_a_mismatched_list_suffix():
    bank = build_topic_question_bank(load_syllabus(), topic_id="4.12", seed=31)
    question = bank.questions[3]
    task = _part_solver_item(question, question.parts[0])
    assert solve_aqa_functional_bank(task) is not None
    task["prompt"] = (
        "Complete a trace table giving the returned value for h [2], h [3,9], h [1,3,2], and h []."
    )
    assert solve_aqa_functional_bank(task) is None
