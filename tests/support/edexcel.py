# Shared Edexcel test fixtures, importable in full and family-only runs.

import random


def forced_part(kind, command, marks, topic_id="1.2.2", part_index=0):
    from pastpapergen.assessment_contracts import bind_question
    from pastpapergen.generator import _build_part
    from pastpapergen.models import QuestionBlueprint, SyllabusTopic

    topic = SyllabusTopic(id=topic_id, theme=int(topic_id[0]), title="Demand")
    part = _build_part("a", marks, command, topic, kind, part_index, random.Random(7))
    q = QuestionBlueprint(
        section="A",
        number="1",
        marks=marks,
        command_word=command,
        topic_id=topic_id,
        prompt="Use the information below.",
        parts=[part],
        stimulus_kind=kind,
    )
    return bind_question(q, 7)


def economic_answer(request):
    """Choose by meaning in the private marking probes, independent of position."""
    supported = (
        "A relevant determinant of demand elasticity",
        "Continue producing, because the loss is smaller",
        "Deliberately sharing information to distort",
        "Buyers misjudge quality",
        "Social cost above private cost",
        "A smaller effective labour supply",
        "Lower inflation pressure with weaker output",
        "Private costs omit the third-party cost",
        "Time and barriers to train specialists",
        "Fixed capacity, contracts or input delays",
        "Explain likely effects and assess",
        "Use the extract to weigh effects",
        "Weigh conditions with source evidence",
        "Examine two distinct factors",
        "Quantity demanded exceeds quantity supplied",
        "Training and purchases from local suppliers",
        "Compare how policy changes incentives",
    )
    options = request.prompt.splitlines()[-4:]
    assert [option[:3] for option in options] == ["A. ", "B. ", "C. ", "D. "]
    (letter,) = [option[0] for option in options if option[3:].startswith(supported)]
    return {"best_option": letter, "wording_issue": ""}
