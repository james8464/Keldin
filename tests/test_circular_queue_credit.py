"""Printed circular queue credit must describe the same operation as the solver."""

from cspapergen.generator import build_topic_question_bank
from cspapergen.ollama_client import _part_solver_projection, _solve_and_reconcile_part
from cspapergen.render_pdf import render_mark_scheme
from cspapergen.syllabus import load_syllabus
from pypdf import PdfReader

from Backend.Core.subjects import computer_science_contracts as contracts


def test_eight_slot_queue_stem_and_historical_reader():
    bank = build_topic_question_bank(load_syllabus(), topic_id="4.2", seed=26080110)
    question = bank.questions[0]
    assert "uses an 8-slot array" in question.stem
    prior = question.stem.replace("an 8-slot", "a 8-slot")
    assert prior not in contracts.AQA_CIRCULAR_QUEUE_STEMS
    assert contracts.aqa_circular_dequeue_task(prior, question.parts[0].prompt)
    assert contracts.aqa_circular_reuse_task(prior, question.parts[1].prompt)
    assert not contracts.aqa_circular_dequeue_task(
        prior.replace("8-slot", "0-slot"), question.parts[0].prompt
    )


def test_printed_singleton_and_underflow_credit(tmp_path):
    bank = build_topic_question_bank(load_syllabus(), topic_id="4.2", seed=26080110)
    q = bank.questions[0]
    part = q.parts[0]
    solution, _ = _solve_and_reconcile_part(
        object(), part, _part_solver_projection(q, part)
    )
    assert solution.verified_scope == contracts.AQA_CIRCULAR_DEQUEUE_SCOPE
    assert "return the saved entry" in solution.answer
    path = tmp_path / "mark-scheme.pdf"
    render_mark_scheme(bank, path)
    text = " ".join(" ".join(p.extract_text() for p in PdfReader(path).pages).split())
    checklist = [
        "report underflow",
        "Save the item",
        "Advance front",
        "Decrease count",
        "return the saved item",
    ]
    indices = [text.index(fragment) for fragment in checklist]
    assert indices == sorted(indices)
    assert "new front identifies the next available item" not in text
    assert part.marks == 4 and len(part.marking.points) == 4


def test_unsafe_dequeue_order_cannot_reconcile():
    bank = build_topic_question_bank(load_syllabus(), topic_id="4.2", seed=1)
    points = bank.questions[0].parts[0].marking.points
    scope = contracts.AQA_CIRCULAR_DEQUEUE_SCOPE
    assert contracts.aqa_structure_credit_matches(scope, points)
    moved = [points[i] for i in [0, 2, 1, 3]]
    assert not contracts.aqa_structure_credit_matches(scope, moved)
    assert not contracts.aqa_structure_credit_matches(
        scope, [*points[:3], "Return the new front."]
    )
