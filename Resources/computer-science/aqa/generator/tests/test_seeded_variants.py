"""Recalculate seeded answers from the candidate's tasks, including SQL execution."""

import sqlite3
from contextlib import closing
from itertools import pairwise

import pytest
from cspapergen.generator import (
    build_paper1_blueprint,
    build_paper2_blueprint,
    build_topic_question_bank,
)
from cspapergen.ollama_client import _part_solver_projection, _solve_and_reconcile_part
from cspapergen.syllabus import load_syllabus
from cspapergen.validation import validate_blueprint

from Backend.Core.subjects.sql_contracts import SQLSelectIntent


class NoModel:
    compact_local_ollama = True

    def generate_json(self, _prompt):
        pytest.fail("A seeded task attempted to call the model")


def solve(question, part):
    return _solve_and_reconcile_part(
        NoModel(), part, _part_solver_projection(question, part)
    )[0]


def test_distinct_seeded_papers_keep_independently_solvable_answer_keys():
    syllabus = load_syllabus()
    layouts, graphs, rows, registers = set(), set(), set(), set()
    for seed in range(20):
        paper, _ = build_paper1_blueprint(syllabus, seed)
        written = build_paper2_blueprint(syllabus, seed)
        validate_blueprint(paper, syllabus)
        validate_blueprint(written, syllabus)
        boundaries = (0, 3, 4, 8, 12)
        sections = tuple(
            sum(q.total_marks for q in paper.questions[start:end])
            for start, end in pairwise(boundaries)
        )
        layouts.add((sections, sum(len(q.parts) for q in paper.questions)))
        graph = paper.questions[2]
        sql, cpu = written.questions[5:7]
        assert graph.stimulus is not None
        graphs.add(graph.stimulus.code)
        assert sql.stimulus is not None
        rows.add(sql.stimulus.code)
        registers.add(cpu.parts[2].prompt)
        for question in (paper.questions[0], graph, paper.questions[4], sql, cpu):
            for part in question.parts:
                if not part.open_credit_contract:
                    solve(question, part)

    assert layouts == {
        (budget, parts)
        for budget in ((25, 13, 23, 39), (37, 13, 11, 39))
        for parts in (38, 39)
    }
    assert len(graphs) >= 10
    assert len(rows) == 20
    assert registers == {
        f"State the role of the {name}."
        for name in (
            "program counter",
            "current instruction register",
            "memory address register",
            "memory data register",
            "accumulator",
            "status register",
        )
    }


def test_swapped_register_marking_is_rejected():
    question = build_paper2_blueprint(load_syllabus(), 0).questions[6]
    part = question.parts[2].model_copy(deep=True)
    part.marking.points = ["It stores a count of the instructions already executed;"]
    with pytest.raises(ValueError):
        solve(question, part)


def test_database_bank_sql_matches_numeric_boundaries_and_printed_member_values():
    syllabus = load_syllabus()
    thresholds, inserts, updates = set(), set(), set()
    for seed in range(12):
        bank = build_topic_question_bank(syllabus, topic_id="4.10", seed=seed)
        validate_blueprint(bank, syllabus)
        question = bank.questions[0]
        select, insert, update, _ = [solve(question, p).answer for p in question.parts]
        assert question.stimulus is not None
        assert question.stimulus.sql_contract is not None
        intent = question.stimulus.sql_contract.intents["2"]
        assert isinstance(intent, SQLSelectIntent)
        minimum = intent.minimum_count
        thresholds.add(minimum)
        inserts.add(insert)
        updates.add(update)
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute(
                "CREATE TABLE MEMBER(MemberID INTEGER, FullName TEXT, Email TEXT)"
            )
            db.execute("CREATE TABLE SESSION(SessionID INTEGER, Activity TEXT)")
            db.execute(
                "CREATE TABLE BOOKING(MemberID INTEGER, SessionID INTEGER, Attended BOOL)"
            )
            db.execute(insert)
            for value in db.execute("SELECT * FROM MEMBER").fetchone():
                assert str(value) in question.parts[1].prompt
            for session, delta in enumerate((-1, 0, 1)):
                db.execute(
                    "INSERT INTO SESSION VALUES (?, ?)", (session, f"Sport {session}")
                )
                db.executemany(
                    "INSERT INTO BOOKING VALUES (?, ?, FALSE)",
                    [(member, session) for member in range(minimum + delta)],
                )
            assert db.execute(select).fetchall() == [
                ("Sport 2", minimum + 1),
                ("Sport 1", minimum),
            ]
        changed = question.parts[0].model_copy(deep=True)
        changed.marking.points[3] = f"Use HAVING COUNT(*) >= {minimum + 1}."
        with pytest.raises(ValueError, match="threshold"):
            solve(question, changed)
    assert len(thresholds) >= 4
    assert len(inserts) == len(updates) == 12
