"""Progress follows completed work and never runs backwards during a job."""

import json
import re
from dataclasses import replace
from pathlib import Path

import pytest

from Backend.Core.events import GenerationUpdate, progress_emitter
from tests.support.fixtures import RequestOnlyClient


@pytest.mark.parametrize(
    "prefix", ["Calibrating difficulty", "Checking reference demand"]
)
def test_independent_review_advances_at_each_real_item_boundary(capsys, prefix):
    progress = progress_emitter()
    progress("Generated question 10/10")
    capsys.readouterr()
    values = []
    for index in range(1, 4):
        progress(f"{prefix} {index}/3: 1a")
        values.append(json.loads(capsys.readouterr().out)["progress"])
    assert values[0] == pytest.approx(0.78)
    assert values[0] < values[1] < values[2] < 0.82
    progress("Validating paper")
    assert json.loads(capsys.readouterr().out)["progress"] == pytest.approx(0.82)


def test_legacy_status_messages_do_not_move_progress_backwards(capsys):
    progress = progress_emitter()
    progress(
        GenerationUpdate(
            stage="review", message="Reviewed", completed_units=1, total_units=1
        )
    )
    prior = json.loads(capsys.readouterr().out)["progress"]
    progress("Using built-in draft questions")
    assert json.loads(capsys.readouterr().out)["progress"] == prior


def test_family_done_does_not_report_publication(capsys):
    progress = progress_emitter()
    progress("Rendering mark scheme")
    capsys.readouterr()
    progress("Done")
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("counts", ["0/3", "4/3", "1/0"])
def test_invalid_review_counts_do_not_invent_progress(capsys, counts):
    progress = progress_emitter()
    progress("Generated question 10/10")
    prior = json.loads(capsys.readouterr().out)["progress"]
    progress(f"Calibrating difficulty {counts}: 1a")
    assert json.loads(capsys.readouterr().out)["progress"] == prior


def test_family_emits_real_whole_paper_counts_without_claiming_publication(
    capsys, tmp_path
):
    from cspapergen.cli import ADAPTER

    from Backend.Core.family_adapter import run_family_adapter

    class StopAfterOne(RuntimeError):
        pass

    class Reviewer(RequestOnlyClient):
        model = "test"
        provider = "test"
        calls = 0

        def generate_request(self, request):
            assert request.operation == "review"
            self.calls += 1
            if self.calls == 2:
                raise StopAfterOne
            return {"findings": []}

    adapter = replace(
        ADAPTER,
        improve=lambda paper, *_: paper,
        calibrate_difficulty=lambda paper, *_: paper,
    )
    with pytest.raises(StopAfterOne):
        run_family_adapter(
            adapter,
            paper="1",
            syllabus_path=Path(
                "Resources/computer-science/aqa/generator/data/syllabus_seed.json"
            ),
            output_dir=tmp_path / "output",
            seed=123,
            dry_run=False,
            client=Reviewer(),
            model="test",
            progress=progress_emitter(),
        )
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    lines = [
        event
        for event in events
        if event.get("message", "").startswith("Reviewing the paper:")
    ]
    assert len(lines) == 2
    initial = re.fullmatch(
        r"Reviewing the paper: 0 of (\d+) checks complete", lines[0]["message"]
    )
    assert initial is not None
    total = int(initial[1])
    assert total > 1
    assert lines[1]["message"] == f"Reviewing the paper: 1 of {total} checks complete"
    assert lines[0]["progress"] == lines[1]["progress"] < 1
    assert all(event["type"] == "progress" for event in events)
    assert not list(tmp_path.rglob("*.pdf"))


def test_review_only_and_resumed_questions_advance_before_demand_review(capsys):
    progress = progress_emitter()
    messages = [
        "Reviewing fixed question 1/5: 01",
        "Reviewed fixed question 1/5: 01",
        "Resumed reviewed question 2/5: 02",
        "Reviewing fixed question 3/5: 03",
        "Reviewed immutable question 3/5: 03",
        "Generated and reviewed question 4/5: 04",
        "Generating question 8/5",
        "Generated question 1/0",
        "Generating question 5/5",
        "Generated and reviewed question 5/5: 05",
        "Checking reference demand 1/12: 01(a)",
    ]
    for message in messages:
        progress(message)
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [event["message"] for event in events] == messages
    assert [event["progress"] for event in events] == pytest.approx(
        [0.08, 0.22, 0.36, 0.36, 0.50, 0.64, 0.64, 0.64, 0.64, 0.78, 0.78]
    )
