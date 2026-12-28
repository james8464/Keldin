"""Exercise final package ownership and the family-specific repair handoff."""

from dataclasses import replace
from unittest.mock import Mock

import pytest

from Backend.Core import document_publication as publication
from Backend.Core import family_adapter as adapter
from Backend.Core.whole_paper_review import ReviewedPaper, ReviewItem
from tests.test_family_publication import owned_adapter
from tests.test_publication_concurrency import document_set


@pytest.mark.parametrize("seconds", [-1, float("inf"), float("nan")])
def test_unbounded_lease_wait_is_invalid(tmp_path, seconds):
    with (
        pytest.raises(ValueError, match="timeout"),
        publication.publication_lease(tmp_path, timeout_seconds=seconds),
    ):
        pytest.fail("Invalid timeout admitted")


def test_no_incomplete_or_colliding_set_is_published(tmp_path):
    paths = document_set(tmp_path, "stage")
    with pytest.raises(publication.OutputPublicationError, match="manifest"):
        publication.publish_new_document_set(
            {"question": paths["question_paper"]}, tmp_path
        )
    paths["duplicate"] = paths["question_paper"]
    for publish in (
        publication.publish_new_document_set,
        publication.publish_document_set_locked,
    ):
        with pytest.raises(OSError, match="distinct"):
            publish(paths, tmp_path)


def test_directory_cannot_be_installed_as_document(tmp_path):
    paths = document_set(tmp_path, "stage")
    paths["mark_scheme"] = tmp_path / "stage" / "folder"
    paths["mark_scheme"].mkdir()
    with pytest.raises(publication.OutputPublicationError, match="regular"):
        publication.publish_new_document_set(paths, tmp_path)
    assert not (tmp_path / "question.pdf").exists()


@pytest.mark.parametrize("during", ["scheme.pdf", "manifest.json"])
def test_concurrent_replacement_removes_only_our_outputs(tmp_path, monkeypatch, during):
    paths = document_set(tmp_path, "stage")
    changed = tmp_path / "question.pdf"
    other = tmp_path / "updated.pdf"
    other.write_bytes(b"newer paper")
    link = publication.os.link

    def replace_after_link(source, destination, **kwargs):
        link(source, destination, **kwargs)
        if destination.name == during:
            other.replace(changed)

    monkeypatch.setattr(publication.os, "link", replace_after_link)
    with pytest.raises(publication.OutputPublicationError, match="output changed"):
        publication.publish_new_document_set(paths, tmp_path)
    assert changed.read_bytes() == b"newer paper"
    assert not (tmp_path / "scheme.pdf").exists()
    assert not (tmp_path / "manifest.json").exists()


def test_rollback_failure_reports_owned_name(tmp_path, monkeypatch):
    paths = document_set(tmp_path, "stage")
    link = publication.os.link
    unlink = type(tmp_path).unlink

    def fail_late(source, destination, **kwargs):
        if destination.name == "manifest.json":
            raise OSError("out of space")
        link(source, destination, **kwargs)

    def protect(path, **kwargs):
        if path == tmp_path / "question.pdf":
            raise PermissionError("locked")
        unlink(path, **kwargs)

    monkeypatch.setattr(publication.os, "link", fail_late)
    monkeypatch.setattr(type(tmp_path), "unlink", protect)
    with pytest.raises(
        publication.OutputPublicationError, match=r"could not be removed.*question.pdf"
    ):
        publication.publish_new_document_set(paths, tmp_path)
    assert (tmp_path / "question.pdf").exists()
    assert not (tmp_path / "scheme.pdf").exists()


def test_default_hosted_client_is_local_without_credentials():
    client = adapter._hosted_client("test-model", "http://127.0.0.1:11434")
    assert client.provider == "ollama" and not client.api_key
    assert client.model == "test-model"


@pytest.mark.parametrize("mode", ["repair", "unresolved", "stale"])
def test_specialised_repair_is_bound_to_reviewed_content(monkeypatch, mode):
    item = ReviewItem("1@questions.0.parts.0", "Explain the result.", "Credit a cause.")
    peer = ReviewItem("2@questions.1.parts.0", "State the cost.", "Credit the price.")
    original = (item, peer)
    fixed = (replace(item, prompt="State the cause."), peer)
    validate = Mock()
    check = Mock()
    redundant = Mock(return_value=False)
    repair = Mock(return_value=fixed)
    finding = object()
    family = replace(
        owned_adapter(),
        improve=Mock(),
        validate=validate,
        repair_whole_paper_item=None if mode == "unresolved" else repair,
        check_whole_paper_finding=check,
        redundant_whole_paper_finding=redundant,
    )

    def review(items, client, **callbacks):
        callbacks["check_finding"](finding)
        assert not callbacks["redundant_finding"](finding)
        assert callbacks["repair"](item, (finding,)) == (fixed[0],)
        return ReviewedPaper(original if mode == "stale" else fixed, (item.id,))

    monkeypatch.setattr(adapter, "review_and_repair_paper", review)
    monkeypatch.setattr(adapter, "whole_paper_review_items", lambda value, **kw: value)

    def run():
        return adapter._review_family_paper(
            family,
            paper="1",
            original=original,
            assessment=original,
            rule="rule",
            syllabus="topics",
            question_client=Mock(),
            progress=None,
            generation_policy=None,
            demand_profile=None,
            checkpoint_store=None,
        )

    if mode == "repair":
        assert run()[0] == fixed
        validate.assert_called_once_with(fixed, "rule", "topics")
        repair.assert_called_once()
    else:
        with pytest.raises(
            ValueError,
            match="unresolved" if mode == "unresolved" else "rendered assessment",
        ):
            run()
        validate.assert_not_called()
    check.assert_called_once_with(original, "rule", finding)
    redundant.assert_called_once_with(original, "rule", finding)
