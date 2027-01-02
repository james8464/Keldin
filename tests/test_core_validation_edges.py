"""Fail closed on partial renders, invalid model responses and malformed evidence."""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from Backend.Core import generation_diagnostics as diagnostics
from Backend.Core import generator_entry_points as entry
from Backend.Core import pdf, pdf_accessibility
from Backend.Core import render_transaction as render
from Backend.Core.assessment_checkpoints import AssessmentCheckpointStore
from Backend.Core.generation_requests import (
    GenerationRequest,
    request_json,
    response_replay,
)
from Backend.Core.item_stage_checkpoints import (
    checkpoint_stage,
    whole_paper_repair_stage,
)
from Backend.Core.response_simulation import ResponseSimulator
from tests.test_assessment_checkpoints import identity


def test_render_guards_run_before_temporary_creation(tmp_path):
    output = tmp_path / "new" / "paper.pdf"
    renderer = Mock()
    with pytest.raises(ValueError, match="role"):
        render.render_pdf_atomically(output, renderer, role=" ")
    with ThreadPoolExecutor(max_workers=1) as worker:
        result = worker.submit(
            render.render_pdf_atomically, output, renderer, role="paper"
        )
        with pytest.raises(render.RenderTransactionError, match="main thread"):
            result.result()
    renderer.assert_not_called()
    assert not output.parent.exists()


def test_deadline_restore_failure_after_success_is_reported(monkeypatch):
    timer = Mock(side_effect=[None, OSError("cannot disarm")])
    monkeypatch.setattr(render.signal, "setitimer", timer)
    monkeypatch.setattr(render.signal, "getitimer", lambda _: (0, 0))
    monkeypatch.setattr(render.signal, "signal", Mock())
    with (
        pytest.raises(OSError, match="cannot disarm") as caught,
        render._render_deadline("paper", 30),
    ):
        pass
    assert "restoration failed" in caught.value.__notes__[0]


@pytest.mark.parametrize("outcome", ["missing", "no pages", "wrong format"])
def test_bad_render_preserves_destination(tmp_path, monkeypatch, outcome):
    target = tmp_path / "output.pdf"
    target.write_bytes(b"previous")
    document = SimpleNamespace(
        is_pdf=outcome != "wrong format", page_count=int(outcome != "no pages")
    )
    monkeypatch.setattr(pdf, "open", lambda _: nullcontext(document))

    def bad_render(path):
        if outcome == "missing":
            path.unlink()
        else:
            path.write_bytes(b"candidate")

    with pytest.raises(render.InvalidRenderOutput, match=r"no PDF|empty or non-PDF"):
        render.render_pdf_atomically(target, bad_render, role="paper")
    assert list(tmp_path.iterdir()) == [target]
    assert target.read_bytes() == b"previous"


@pytest.mark.parametrize("timeout_at", [1, 2])
def test_deadline_covers_both_pdf_reads_and_preserves_timeout(
    tmp_path, monkeypatch, timeout_at
):
    armed = False

    @contextmanager
    def deadline(*_):
        nonlocal armed
        armed = True
        try:
            yield
        finally:
            armed = False

    monkeypatch.setattr(render, "_render_deadline", deadline)
    monkeypatch.setattr(pdf_accessibility, "add_page_structure_tree", Mock())
    reads = []

    def open_pdf(path):
        reads.append(armed)
        if len(reads) == timeout_at:
            raise render.RenderTimeout("expired")
        return nullcontext(SimpleNamespace(is_pdf=True, page_count=1))

    monkeypatch.setattr(pdf, "open", open_pdf)
    with pytest.raises(render.RenderTimeout, match="expired"):
        render.render_pdf_atomically(
            tmp_path / "paper.pdf",
            lambda path: path.write_bytes(b"draft"),
            role="paper",
        )
    assert reads == [True] * timeout_at
    assert not armed
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "result",
    [None, {}, {"responses": {}}, {"responses": [{"band": "other", "text": "test"}]}],
)
def test_response_simulation_requires_requested_bands(result):
    client = Mock()
    client.generate_json.return_value = result
    with pytest.raises(ValueError, match=r"no responses|wrong ability bands"):
        ResponseSimulator(client).responses({}, bands=("strong",))


def test_simulation_uses_only_textual_evidence_from_serialized_model():
    model = Mock()
    model.model_dump.return_value = {
        "authoring_context": {
            "observable_mark_points": [" first ", None, False, {}, "second"],
            "misconception_targets": "not a list",
        }
    }
    (response,) = ResponseSimulator().responses(model, bands=("strong",))
    model.model_dump.assert_called_once_with(mode="json")
    assert response.demonstrated_mark_points == ["first", "second"]
    assert response.available_mark_points == 2
    assert not response.misconceptions


def test_simulation_requires_object_item_and_allows_absent_context():
    model = Mock()
    model.model_dump.return_value = []
    with pytest.raises(TypeError, match="assessment item"):
        ResponseSimulator().responses(model)
    assert all(r.available_mark_points == 0 for r in ResponseSimulator().responses({}))


@pytest.mark.parametrize(
    ("failure", "digest", "path", "message"),
    [
        ("missing", "a" * 64, [], "Catégorie"),
        ("schema_mismatch", "f" * 63, ["questions"], "Preuve"),
        ("schema_mismatch", "a" * 64, [True], "Chemin"),
        ("invalid_json", "a" * 64, ["questions"], "Chemin"),
    ],
)
def test_rejection_requires_consistent_evidence(failure, digest, path, message):
    with pytest.raises(ValueError, match=message):
        diagnostics.ProviderOutputContractError(
            failure=failure, response_sha256=digest, schema_path=path, diagnostic={}
        )


def test_private_diagnostics_skip_cycles_and_oversized_context(tmp_path):
    error = RuntimeError("private data")
    error.__cause__ = error
    assert diagnostics.save_failure_diagnostic(tmp_path, error) is None
    failure = diagnostics.GenerationEvidenceError("private data", details={})
    assert (
        diagnostics.save_failure_diagnostic(
            tmp_path, failure, context={"trace": ["x" * 2048] * 20}
        )
        is None
    )
    assert not list(tmp_path.iterdir())


def test_diagnostic_excerpt_is_redacted_before_truncation(tmp_path):
    secret = "sensitive-provider-detail"
    failure = diagnostics.GenerationEvidenceError(
        "error", details={"records": [secret + "x" * 2000] * 20}
    )
    report = diagnostics.save_failure_diagnostic(tmp_path, failure, secrets=(secret,))
    text = report.read_text()
    assert secret not in text
    details = json.loads(text)["details"]
    assert details["truncated"]
    assert "[redacted]" in details["excerpt"]
    assert len(details["excerpt"]) <= 8000


def test_invalid_generator_declarations_are_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "path", sys.path.copy())
    with pytest.raises(ValueError, match="invalid generator entry point"):
        entry.load_generator_entry_point(tmp_path, "missing_separator")
    with pytest.raises(TypeError, match="not callable"):
        entry.load_generator_entry_point(tmp_path, "sys:version")


def test_legacy_generator_passes_notes_and_rejects_unsupported_parameters(tmp_path):
    request = entry.FamilyGenerationRequest(
        paper="1",
        syllabus_path=tmp_path / "syllabus",
        output_dir=tmp_path,
        seed=0,
        model="test",
        ollama_url="",
        dry_run=True,
        notes_source=tmp_path / "notes",
    )

    def bind(generator):
        return entry.bind_generator_entry_point(
            generator,
            request,
            contract="keywords-v1",
            family_id="example",
            uses_ai=False,
        )

    assert bind(lambda notes_source: {"notes": notes_source})() == {
        "notes": request.notes_source
    }
    with pytest.raises(RuntimeError, match=r"unsupported arguments.*unsupported"):
        bind(lambda unsupported: {})


@pytest.mark.parametrize(
    "path",
    [
        "sections.1.options.2",
        "sections.1.options.2.questions.-3",
        "sections.1.options.2.questions.３",
    ],
)
def test_whole_paper_repair_requires_unambiguous_indices(path):
    with pytest.raises(ValueError, match="question path"):
        whole_paper_repair_stage(f"paper@{path}")


def test_stage_rejection_discards_only_cached_operation(tmp_path):
    store = AssessmentCheckpointStore(tmp_path / "checkpoint.json", identity())
    client = Mock()
    client.generate_json.side_effect = [{"answer": 1}, {"answer": 2}, {"answer": 3}]
    solver = GenerationRequest("solve", "solver", {"type": "object"})
    review = GenerationRequest("check", "review", {"type": "object"})

    def solve():
        return request_json(client, solver)

    def reconsider():
        assert request_json(client, review) == {"answer": 2}
        return solve()

    assert checkpoint_stage(store, "item", "solver", solve) == {"answer": 1}
    assert checkpoint_stage(
        store, "item", "solver", reconsider, approved=lambda _: False
    ) == {"answer": 1}
    assert checkpoint_stage(store, "item", "solver", solve) == {"answer": 3}
    assert client.generate_json.call_count == 3


def test_fresh_validation_errors_never_trigger_replay(tmp_path):
    store = AssessmentCheckpointStore(tmp_path / "checkpoint.json", identity())
    original = response_replay.get()
    validate = Mock(side_effect=ValueError("unsupported evidence"))
    with pytest.raises(ValueError, match="unsupported evidence"):
        checkpoint_stage(store, "item", "solver", validate)
    validate.assert_called_once_with()
    assert response_replay.get() is original
