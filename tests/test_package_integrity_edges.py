"""Saved assessment identity, printed evidence and marking boundaries."""

import json

import pytest
from cspapergen.generator import build_topic_question_bank
from pydantic import RootModel

from Backend.Core import assessment_package as package
from Backend.Core.subjects.sql_contracts import fitness_centre_sql_contract
from tests.test_accounting_objectives import paper_for
from tests.test_computer_science_objectives import AQA

ACCOUNTING = dict(
    subject="accounting_aqa", paper_number="1", preview=True, provider=None, model=None
)
BANK = dict(
    subject="computer_science",
    paper_number="bank-4.2",
    preview=True,
    provider=None,
    model=None,
)


@pytest.mark.parametrize(
    ("document", "message"),
    [
        ([], "JSON object"),
        ({"preview": True}, "incomplete"),
        (
            {
                "preview": True,
                "subject": "accounting",
                "paper": "1",
                "blueprint": {},
                "items": [],
            },
            "no items",
        ),
        (
            {
                "preview": True,
                "subject": "accounting",
                "paper": "1",
                "blueprint": {},
                "items": [{"marks": 2, "prompt": " "}],
            },
            "invalid item",
        ),
    ],
)
def test_unusable_legacy_package_cannot_be_migrated(tmp_path, document, message):
    path = tmp_path / "legacy.json"
    path.write_text(json.dumps(document))
    with pytest.raises(package.AssessmentPackageCompatibilityError, match=message):
        package.load_assessment_package(path)
    assert json.loads(path.read_text()) == document


@pytest.mark.parametrize(
    ("paper", "preview", "error", "message"),
    [
        ({}, 1, ValueError, "preview must be boolean"),
        (["question"], True, TypeError, "model or mapping"),
        (RootModel[list[str]](["question"]), True, TypeError, "serialise to an object"),
        (
            {"questions": [{"prompt": "Ungraded"}]},
            True,
            ValueError,
            "no marked question",
        ),
    ],
)
def test_invalid_export_never_overwrites_existing_file(
    tmp_path, paper, preview, error, message
):
    path = tmp_path / "saved.json"
    path.write_text("original")
    with pytest.raises(error, match=message):
        package.write_assessment_package(
            paper, path, **{**ACCOUNTING, "preview": preview}
        )
    assert path.read_text() == "original"


@pytest.fixture(scope="module")
def accounting(tmp_path_factory):
    path = tmp_path_factory.mktemp("accounting") / "paper.json"
    package.write_assessment_package(paper_for(), path, **ACCOUNTING)
    assert package.validate_assessment_package(path, **ACCOUNTING)[
        "fingerprints_verified"
    ]
    return path.read_text()


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"paper": "2"}, "identity"),
        ({"items": []}, "no items"),
        ({"form_id": "other"}, "form identity"),
        ({"reference_demand": {}}, "reference-demand evidence"),
    ],
)
def test_saved_paper_is_bound_to_its_original_request(
    tmp_path, accounting, change, message
):
    path = tmp_path / "modified.json"
    path.write_text(json.dumps({**json.loads(accounting), **change}))
    with pytest.raises(ValueError, match=message):
        package.validate_assessment_package(path, **ACCOUNTING)


def test_live_request_cannot_be_relabelled_or_skip_demand_review(tmp_path):
    request = {
        **ACCOUNTING,
        "preview": False,
        "provider": "ollama",
        "model": "offline-fixture",
    }
    path = tmp_path / "live.json"
    package.write_assessment_package(paper_for(), path, **request)
    with pytest.raises(ValueError, match="provider/model"):
        package.validate_assessment_package(path, **{**request, "model": "other"})
    with pytest.raises(ValueError, match="outside its reference-demand tolerance"):
        package.validate_assessment_package(path, **request)


def test_topic_bank_requires_current_computing_policy_and_supported_tasks(tmp_path):
    bank = build_topic_question_bank(AQA, topic_id="4.2", seed=26083125)
    path = tmp_path / "bank.json"
    package.write_assessment_package(bank, path, **BANK)
    doc = json.loads(path.read_text())
    assert doc["reference_demand"]["topic_evidence"]["passed"]
    policy = json.loads(path.read_text())["assessment_policy"]
    candidate = policy["candidate_paths"][0]
    candidate["marks"] = float(candidate["marks"])
    assert policy == doc["assessment_policy"]
    path.write_text(json.dumps({**doc, "assessment_policy": policy}))
    with pytest.raises(ValueError, match="policy evidence is stale"):
        package.validate_assessment_package(path, **BANK)
    items = doc["items"]
    items[0]["kind"] = "unsupported"
    args = dict(
        subject=BANK["subject"],
        paper_number=BANK["paper_number"],
        items=items,
        preview=True,
    )
    report = package._reference_demand_audit(**args, blueprint=doc["blueprint"])
    assert "topic_reference_evidence_insufficient" in report["failed_checks"]
    assert not report["passed"] and not report["build_eligible"]
    assert "topic_evidence" not in package._reference_demand_audit(**args)


def test_sql_intent_must_belong_to_the_printed_schema():
    question = {
        "stimulus": {
            "sql_contract": fitness_centre_sql_contract().model_dump(mode="json")
        },
        "parts": [
            {"prompt": "Write a SELECT query.", "marks": 3, "sql_intent_id": "absent"}
        ],
    }
    with pytest.raises(ValueError, match="unknown intent"):
        package._discover_assessment_items({"questions": [question]})


def test_legacy_item_identity_and_evidence_order():
    task = {
        "prompt": "Use the table to explain one effect.",
        "marks": 2,
        "source_references": ["Table 1"],
        "contract": {"allowed_evidence_ids": [" Table 1 ", "", "Extract A"]},
    }
    first, second = package._extract_items(
        {"questions": [task, {**task, "rule_id": "explain"}]},
        subject="legacy",
        paper_number="1",
    )
    assert first["id"] == "item-1@questions.0"
    assert second["id"] == "explain@questions.1"
    assert first["evidence_ids"] == ["Table 1", "Extract A"]


def test_nonstandard_review_policy_or_missing_answer_key_is_rejected():
    request = dict(subject="legacy", paper_number="1")
    with pytest.raises(
        package.AssessmentPackageCompatibilityError, match="Unsupported whole-paper"
    ):
        package.whole_paper_review_items({}, **request, policy="future")
    task = {
        "prompt": "Which is a liability?",
        "marks": 1,
        "options": [{"label": "A", "text": "Stock"}],
        "correct_option": "B",
    }
    with pytest.raises(ValueError, match="could not resolve the key"):
        package.whole_paper_review_items({"questions": [task]}, **request)


def test_irrelevant_or_unowned_sources_are_never_injected():
    path = "metadata.0"
    assert not package._edexcel_section_a_review_context({}, path)
    assert package._edexcel_section_b_review_context({}, path) is None
    assert package._edexcel_paper_three_review_context({}, path) is None
    assert (
        package._edexcel_paper_three_review_context(
            {"questions": [{"section": "A"}]}, "questions.0"
        )
        is None
    )
    assert not package._business_case_figure_context({}, path, "2")
    assert not package._business_case_figure_context(
        {}, "sections.1.options.0.questions.0", "3"
    )
    assert package._aqa_cs_printed_review_label({}, path, {}) is None
    assert (
        package._aqa_cs_printed_review_label(
            {"questions": [{"number": True}]}, "questions.0.parts.0", {"label": "a"}
        )
        is None
    )
    assert not package._accounting_paper_one_review_context(
        {"sections": [{}, {"options": [{}]}]},
        "sections.1.options.0.questions.0",
        {"number": "16", "rule_id": "decision_1"},
    )
    with pytest.raises(ValueError, match="requires its printed source"):
        package._accounting_decision_review_context(
            "sections.2.options.0.questions.0",
            {"number": "16", "rule_id": "decision_1"},
        )


def test_ocr_macro_legacy_figure_requires_consistent_references_before_upgrade():
    source = {}
    blueprint = {"sections": [{"options": [{"questions": [{}, {}, source]}]}]}
    args = (blueprint, "sections.0.options.0.questions.1", {"rule_id": "calculation"})
    assert package._ocr_macro_review_context(*args) is None
    source["authoring_context"] = {"figure": {"series": [[1], [2]]}}
    with pytest.raises(ValueError, match="missing source reference Figure 1"):
        package._ocr_macro_review_context(*args)
    source["source_references"] = ["Figure 1"]
    with pytest.raises(ValueError, match="disagree on Figure 1"):
        package._ocr_macro_review_context(*args)


def test_ocr_case_credit_is_preserved_outside_bound_scope():
    raw = {
        "number": "33",
        "task_operation": "judge",
        "authoring_context": {
            "case_specific_evaluation": True,
            "preserve_prompt": True,
            "preserve_mark_scheme": True,
        },
    }
    item = {"id": "33@sections.0.options.0.questions.0"}
    assert package._ocr_themes_answer_item(item, raw, {}) is item
    item["id"] = "33@sections.1.options.0.questions.0"
    assert (
        package._ocr_themes_answer_item(
            item, raw, {"sections": [{}, {"options": [{}]}]}
        )
        is item
    )


def test_linked_decision_export_rechecks_printed_case(accounting):
    blueprint = json.loads(accounting)["blueprint"]
    question = blueprint["sections"][2]["options"][0]["questions"][0]
    question["difficulty_evidence"] = {
        "public_task_operation_evidence": {
            "source": package.ACCOUNTING_SYSTEM_ASSESSMENT_SCOPE
        }
    }
    request = dict(subject="accounting_aqa", paper_number="1")
    assert package._extract_items(blueprint, **request)
    question["authoring_context"]["candidate_source"] = {}
    with pytest.raises(ValueError, match="differs from the printed case"):
        package._extract_items(blueprint, **request)


def test_unscoped_duplicate_detection_normalises_whitespace():
    with pytest.raises(ValueError, match="duplication at item b"):
        package.validate_cross_paper_quality(
            [
                {"id": "a", "prompt": "Explain one reason."},
                {"id": "b", "prompt": "explain   ONE reason."},
            ]
        )


@pytest.fixture
def level_item():
    return {
        "id": "essay",
        "scheme_mode": "levels",
        "marks": 12,
        "assessment_contract": {"level_policy_id": "aqa-standard-4-level"},
        "structured_mark_scheme": [
            {"text": "Uncredited note", "marks": 0},
            {"text": " ", "marks": 1},
            {"text": "Identifies cause", "marks": 1},
            {"text": "Links evidence", "marks": 2},
            {"text": "Explains mechanism", "marks": 3},
            {"text": "Weighs alternatives", "marks": 6},
        ],
    }


def test_level_fallback_simulates_positive_credit_only(level_item):
    result = package._validate_response_bands(level_item)
    assert result["bands"] == ["weak", "average", "excellent"]
    assert result["marks"][0] < result["marks"][1] < result["marks"][2] == 12
    level_item["structured_mark_scheme"] = level_item["structured_mark_scheme"][:2]
    with pytest.raises(ValueError, match="without observable mark points"):
        package._validate_response_bands(level_item)


def test_level_simulation_handles_legacy_and_unknown_policies(level_item):
    level_item["assessment_contract"] = None
    assert package._validate_response_bands(level_item) is None
    level_item["assessment_contract"] = {"level_policy_id": "invented"}
    with pytest.raises(ValueError, match="unknown level policy invented"):
        package._validate_response_bands(level_item)


def test_level_simulation_rejects_indistinguishable_responses(level_item):
    level_item["assessment_contract"]["observable_mark_points"] = ["Identifies cause"]
    with pytest.raises(ValueError, match="cannot distinguish"):
        package._validate_response_bands(level_item)


@pytest.fixture
def grouped(accounting):
    return next(
        item
        for item in json.loads(accounting)["items"]
        if "grouped_level_policy" in item["assessment_contract"]
    )


@pytest.mark.parametrize(
    ("defect", "error"),
    [
        ("blank", "identification, development"),
        ("gap", "zero-to-three grid"),
        ("threshold", "invalid per-reason"),
        ("budget", "no structured reason budgets"),
    ],
)
def test_grouped_reason_contract_is_complete(grouped, defect, error):
    policy = grouped["assessment_contract"]["grouped_level_policy"]
    if defect == "blank":
        policy["groups"][1]["observable_mark_points"][2] = "  "
    elif defect == "gap":
        policy["levels"].pop()
    elif defect == "threshold":
        policy["levels"][0]["minimum_coverage"] = False
    else:
        grouped["structured_mark_scheme"] = [None]
    with pytest.raises(ValueError, match=error):
        package._validate_response_bands(grouped)


def test_partial_annotation_cannot_certify_either_grid(
    monkeypatch, grouped, level_item
):
    original = package.LevelOfResponseEngine.mark

    def incomplete(self, response, policy):
        decision = original(self, response, policy)
        return decision.model_copy(update={"annotations": decision.annotations[:-1]})

    monkeypatch.setattr(package.LevelOfResponseEngine, "mark", incomplete)
    with pytest.raises(ValueError, match="incomplete mark annotations"):
        package._validate_response_bands(level_item)
    with pytest.raises(ValueError, match="complete annotations"):
        package._validate_response_bands(grouped)


def test_legacy_question_without_marking_material_is_not_replayable(tmp_path):
    path = tmp_path / "no-scheme.json"
    request = {**ACCOUNTING, "subject": "legacy"}
    paper = {"questions": [{"prompt": "State the purpose of an invoice.", "marks": 1}]}
    package.write_assessment_package(paper, path, **request)
    with pytest.raises(ValueError, match="no usable mark scheme"):
        package.validate_assessment_package(path, **request)


@pytest.mark.parametrize(
    ("invalid", "error", "message"),
    [
        ("not an object", TypeError, "invalid item"),
        (
            {"marks": 1, "prompt": "State a benefit.", "fingerprint": "stale"},
            ValueError,
            "invalid fingerprint",
        ),
    ],
)
def test_validator_rechecks_malformed_exporter_output(
    monkeypatch, tmp_path, accounting, invalid, error, message
):
    # Model a faulty exporter where the persisted and recomputed views agree.
    doc = json.loads(accounting)
    doc["items"] = [invalid]
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps(doc))
    monkeypatch.setattr(package, "_extract_items", lambda *args, **kwargs: doc["items"])
    with pytest.raises(error, match=message):
        package.validate_assessment_package(path, **ACCOUNTING)


@pytest.fixture(scope="module")
def economics_papers():
    from pathlib import Path

    from ocregen.configs import RULES
    from ocregen.generator import build_paper
    from ocregen.syllabus import load_syllabus

    root = Path(__file__).resolve().parents[1]
    syllabus = load_syllabus(
        root / "Resources/economics/ocr/generator/data/syllabus.json"
    )
    return {
        n: build_paper(RULES[f"paper_{n}"], syllabus, 123).model_dump(mode="json")
        for n in (2, 3)
    }


def test_unprinted_ocr_figure_cannot_be_reviewed(monkeypatch, economics_papers):
    blueprint = economics_papers[2]
    question = blueprint["sections"][0]["options"][0]["questions"][1]
    args = (blueprint, "sections.0.options.0.questions.1", question)
    assert package._ocr_macro_review_context(*args)[0].startswith("Figure 1:")
    monkeypatch.setattr(package, "task_source", lambda task: {"evidence": []})
    with pytest.raises(ValueError, match="missing printed evidence"):
        package._ocr_macro_review_context(*args)


def test_bound_ocr_extract_requires_visible_review_evidence(
    monkeypatch, economics_papers
):
    blueprint = economics_papers[3]
    request = dict(subject="economics_ocr", paper_number="3")
    items = package._extract_items(blueprint, **request)
    raw = blueprint["sections"][1]["options"][0]["questions"][2]
    assert raw["number"] == "33"
    item = next(row for row in items if row["id"].startswith("33@"))
    stripped = {**item, "context": []}
    assert package._ocr_themes_answer_item(stripped, raw, blueprint) is stripped
    monkeypatch.setattr(package, "task_source", lambda task: {})
    with pytest.raises(ValueError, match="requires printed review evidence"):
        package._extract_items(blueprint, **request)


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("preview", 1, "preview must be boolean"),
        ("require_whole_paper_review", 0, "review requirement must be boolean"),
    ],
)
def test_replay_requires_boolean_flags(tmp_path, accounting, field, value, error):
    path = tmp_path / "paper.json"
    path.write_text(accounting)
    with pytest.raises(ValueError, match=error):
        package.validate_assessment_package(path, **{**ACCOUNTING, field: value})


@pytest.mark.parametrize(
    ("defect", "error"),
    [
        ("demand", "reference-demand evidence"),
        ("credit", "differ from the blueprint"),
    ],
)
def test_replay_rejects_type_drift_despite_numeric_equality(
    tmp_path, accounting, defect, error
):
    doc = json.loads(accounting)
    if defect == "demand":
        demand = doc["reference_demand"]
        demand["passed"] = int(demand["passed"])
    else:
        point = doc["items"][0]["structured_mark_scheme"][0]
        point["marks"] = float(point["marks"])
    assert doc == json.loads(accounting)
    path = tmp_path / "paper.json"
    path.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match=error):
        package.validate_assessment_package(path, **ACCOUNTING)


@pytest.mark.parametrize(
    "fragment,reason",
    [
        ('"preview":true,"preview":false', "Duplicate"),
        ('"item":{"marks":1,"marks":2}', "Duplicate"),
        ('"price":NaN', "Non-finite"),
        ('"price":-Infinity', "Non-finite"),
        ('"price":1e999', "Non-finite"),
    ],
)
def test_ambiguous_packages_are_refused_before_migration(tmp_path, fragment, reason):
    path = tmp_path / "paper.json"
    path.write_text('{"schema_version":0,' + fragment + "}")
    with pytest.raises(ValueError, match=reason):
        package.load_assessment_package(path)
