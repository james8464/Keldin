# Check rendered content and pagination against the selected layout policy.

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from Backend.Core import pdf as pdf_engine
from Backend.Core.accounting_scheme_content import (
    ACCOUNTING_PAPER_TWO_SCHEME_PAGINATION,
    ACCOUNTING_SCHEME_PAGES,
    ACCOUNTING_SCHEME_PAGINATION,
    verify_accounting_paper_two_scheme,
    verify_accounting_scheme,
)
from Backend.Core.business_scheme_content import (
    BUSINESS_PAPER_THREE_SCHEME_PAGINATION,
    BUSINESS_SCHEME_PAGINATION,
    verify_business_paper_three_scheme,
    verify_business_paper_two_scheme,
)
from Backend.Core.computer_science_question_content import (
    AQA_CS_PAPER1_QUESTION_PAGINATION,
    verify_cs_paper1_questions,
)
from Backend.Core.computer_science_reference_solutions import (
    PAPER1_PROGRAM_CHECKS,
    paper1_reference_code,
)
from Backend.Core.json_io import decode_evidence, read_json, same_json
from Backend.Core.layout_master import (
    LayoutConformanceError,
    PageCountPolicy,
    conform_pdf_to_box_template,
)
from Backend.Core.legacy_migration import LEGACY_PUBLISHER
from Backend.Core.ocr_scheme_content import (
    OCR_ECONOMICS_SCHEME_PAGINATION,
    verify_ocr_scheme_content,
)
from Backend.Core.paths import REPO_ROOT

REGISTRY_PATH = REPO_ROOT / "Resources" / "layout-master-runtime.json"
EDEXCEL_SCHEME_PAGINATION = "generated-edexcel-mark-scheme-content-v1"
AQA_CS_SCHEME_PAGINATION = "generated-aqa-cs-paper2-mark-scheme-content-v1"
AQA_CS_PAPER1_SCHEME_PAGINATION = "generated-aqa-cs-paper1-mark-scheme-content-v1"
AQA_ECONOMICS_SCHEME = "generated-aqa-economics-mark-scheme-content-v1"
OCR_CS_SCHEME_PAGINATION = "generated-ocr-cs-mark-scheme-content-v1"


# Generated-content policy is not an observed reference-count range.
def runtime_page_count_policy(
    family: str, role: str, reference_count: int, *, paper: str | None = None
) -> dict:
    if role in {"question-paper", "mark-scheme"}:
        output_role = role.replace("-", "_")
        for kind, policy in _CONTENT_POLICIES.items():
            if policy.accepts(family, output_role, paper):
                return {"kind": kind}
    return {"kind": "exact", "minimum": reference_count, "maximum": reference_count}


# Content-driven pagination must preserve every published marking statement.
def _verify_program_appendix(
    page: Any, words: list, blueprint: dict, appendix_questions: set[int]
) -> None:
    text = page.get_text(sort=True)
    match = re.search(r"Question\s+(\d{2}):\s+Example Python 3 solution", text)
    question = int(match[1]) if match else None
    if (
        question not in PAPER1_PROGRAM_CHECKS
        or question in appendix_questions
        or text.count("Example Python 3 solution") != 1
        or len(text.splitlines()) < 10
    ):
        raise LayoutConformanceError(
            "Content-driven CS scheme has blank or duplicate appendix padding"
        )
    # Read only the monospaced code, not a matching heading or prose.
    # Preserve line order, operators and literal values; whitespace
    # around a line is immaterial to this printed-content check.
    code_lines = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            spans = line.get("spans", [])
            if spans and all("courier" in span["font"].casefold() for span in spans):
                code_lines.append("".join(span["text"] for span in spans).strip())
    try:
        reference_code = paper1_reference_code(
            question, record_name=blueprint.get("program_record_name", "")
        )
    except ValueError as error:
        raise LayoutConformanceError(
            "CS reference solution has no valid program context"
        ) from error
    expected_code = [
        line.strip() for line in reference_code.splitlines() if line.strip()
    ]
    if [line for line in code_lines if line] != expected_code:
        raise LayoutConformanceError(
            "Content-driven CS scheme omits or changes a reference solution"
        )
    # Use drawing order here. Sorting would interleave the two columns.
    cases = "".join(
        "".join(cell.split()) for row in PAPER1_PROGRAM_CHECKS[question] for cell in row
    )
    if cases not in "".join(word[4] for word in words):
        raise LayoutConformanceError(
            "CS reference solution omits or changes its test data or expected results"
        )
    appendix_questions.add(question)


_NUMERIC_CREDIT = re.compile(
    r"[+\-−]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+\-]?\d+)?(?:/[+\-]?\d+(?:\.\d*)?)?[;.]?"
)


def _normalise_credit(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _contains_credit(text: str, point: str) -> bool:
    # Keep the extracted word boundaries: removing all whitespace lets
    # "8;" match "18;". Optional internal spacing still accommodates line
    # wrapping and separately drawn mathematical symbols in the PDF.
    characters = _normalise_credit(point)
    if not characters:
        return False
    if _NUMERIC_CREDIT.fullmatch(characters):
        # A bare numerical answer is a whole printed statement, not a
        # suffix of a signed value, decimal, fraction or expression. Keep
        # physical lines so a preceding row heading does not become part
        # of the number, while A./R. prefixes remain valid guidance.
        return any(
            _normalise_credit(re.sub(r"^[AR]\.\s*", "", line.strip())) == characters
            for line in text.splitlines()
        )
    pattern = r"(?<!\w)" + r"\s*".join(map(re.escape, characters)) + r"(?!\w)"
    return re.search(pattern, text) is not None


def _aqa_cs_printed_credit(
    pdf_path: Path,
    assessment_path: Path | None,
    reference_count: int,
    *,
    paper: str = "2",
) -> dict:
    from Backend.Core.assessment_package import _extract_items
    from Backend.Core.open_credit import printed_credit_points

    if assessment_path is None:
        raise LayoutConformanceError(
            "Content-driven CS pagination requires its assessment package"
        )
    package = decode_evidence(assessment_path.read_bytes())
    if (
        package.get("subject") != "computer_science"
        or str(package.get("paper")) != paper
    ):
        raise LayoutConformanceError(
            "Content-driven CS pagination package identity differs"
        )
    blueprint = package.get("blueprint") or {}
    items = _extract_items(blueprint, subject="computer_science", paper_number=paper)
    if not items or not same_json(package.get("items"), items):
        raise LayoutConformanceError(
            "Content-driven CS pagination requires matching assessed items"
        )
    expected = {}
    levels = {}
    for question in blueprint.get("questions", []):
        for part in question["parts"]:
            identifier = (f"{int(question['number']):02d}", str(part["label"]))
            if identifier in expected:
                raise LayoutConformanceError(
                    "Content-driven CS package has duplicate assessed parts"
                )
            marking = part["marking"]
            expected[identifier] = [
                *printed_credit_points(marking),
                *marking.get("accept", []),
                *marking.get("reject", []),
            ]
            levels[identifier] = marking.get("levels", [])
    if len(expected) != len(items):
        raise LayoutConformanceError("Content-driven CS package omits assessed parts")

    printed_rows = {}
    continued_levels = {}
    previous = None
    previous_page = None
    appendix_questions: set[int] = set()
    appendix_started = False
    with pdf_engine.open(pdf_path) as document:
        actual_count = len(document)
        # The five front-matter pages are followed by the renderer's Qu / Pt /
        # guidance columns. Use those columns, not standalone digits in answers
        # or page furniture, to recover the owner of each credit statement.
        for page_number in range(5, actual_count):
            page = document[page_number]
            words = page.get_text("words", sort=False)
            anchors = sorted(
                (
                    word
                    for word in words
                    if 45 <= word[0] < 73 and re.fullmatch(r"\d{2}", word[4])
                ),
                key=lambda word: word[1],
            )
            if not anchors:
                if paper != "1":
                    raise LayoutConformanceError(
                        "Content-driven CS scheme has blank or unassessed padding"
                    )
                appendix_started = True
                _verify_program_appendix(page, words, blueprint, appendix_questions)
                continue
            if appendix_started:
                raise LayoutConformanceError(
                    "Content-driven CS scheme has assessed rows after its appendix"
                )
            for index, anchor in enumerate(anchors):
                bottom = (
                    anchors[index + 1][1] - 2
                    if index + 1 < len(anchors)
                    else page.rect.height - 65
                )
                part = "".join(
                    word[4]
                    for word in words
                    if 73 <= word[0] < 100 and abs(word[1] - anchor[1]) < 2
                )
                guidance_lines: dict[tuple[int, int], list[str]] = {}
                for word in words:
                    if 100 <= word[0] < 511 and anchor[1] - 2 <= word[1] < bottom:
                        guidance_lines.setdefault(word[5:7], []).append(word[4])
                text = "\n".join(" ".join(line) for line in guidance_lines.values())
                identifier = (anchor[4], part)
                if not part:
                    if (
                        index != 0
                        or previous is None
                        or previous_page != page_number - 1
                        or anchor[4] != previous[0]
                        or not levels[previous]
                        or previous in continued_levels
                        or not text.startswith("Extended response levels")
                    ):
                        raise LayoutConformanceError(
                            "Content-driven CS scheme has invalid or duplicate continuation"
                        )
                    identifier = previous
                    continued_levels[identifier] = text
                    row_points = levels[identifier]
                else:
                    if identifier not in expected:
                        raise LayoutConformanceError(
                            "Content-driven CS scheme has an unassessed question row"
                        )
                    if identifier in printed_rows:
                        raise LayoutConformanceError(
                            "Content-driven CS scheme has duplicate question rows or pages"
                        )
                    printed_rows[identifier] = text
                    row_points = [*expected[identifier], *levels[identifier]]
                if not any(_contains_credit(text, point) for point in row_points):
                    raise LayoutConformanceError(
                        "Content-driven CS scheme has blank or unassessed padding"
                    )
                previous, previous_page = identifier, page_number
    for identifier, points in expected.items():
        printed = printed_rows.get(identifier, "")
        level_text = continued_levels.get(identifier, printed)
        if (
            any(not _contains_credit(printed, point) for point in points)
            or any(
                not _contains_credit(level_text, point) for point in levels[identifier]
            )
            or identifier not in printed_rows
        ):
            raise LayoutConformanceError(
                f"Content-driven CS scheme omits or truncates marking guidance for {'.'.join(identifier)}"
            )
        if identifier in continued_levels and any(
            _contains_credit(printed, point) for point in levels[identifier]
        ):
            raise LayoutConformanceError(
                "Content-driven CS scheme has duplicate levels guidance"
            )
    if paper == "1" and appendix_questions != {4, 9, 10, 11, 12}:
        raise LayoutConformanceError(
            "Content-driven CS scheme omits reference solutions"
        )
    return {
        "policy": (
            AQA_CS_PAPER1_SCHEME_PAGINATION
            if paper == "1"
            else AQA_CS_SCHEME_PAGINATION
        ),
        "reference_page_count": reference_count,
        "actual_page_count": actual_count,
        "checked_parts": len(items),
        "checked_credit_statements": sum(
            len(expected[key]) + len(levels[key]) for key in expected
        ),
    }


def _edexcel_assessed_page_fingerprint(page: pdf_engine.Page) -> tuple[int, int, bytes]:
    """Compare the known marking-grid body, including its ownership headings."""
    from pastpapergen.render_pdf import MS_CONTENT_BOTTOM, MS_CONTENT_TOP

    # These are row-box limits, not text baselines. The renderer keeps every
    # assessed row between them; page furniture lies outside this region.
    body = pdf_engine.Rect(
        page.rect.x0,
        page.rect.y0 + MS_CONTENT_TOP,
        page.rect.x1,
        page.rect.y1 - MS_CONTENT_BOTTOM,
    )
    raster = page.get_pixmap(clip=body, dpi=72, alpha=False)
    return raster.width, raster.height, hashlib.sha256(raster.samples).digest()


def _edexcel_printed_credit(
    pdf_path: Path, assessment_path: Path | None, paper: str, reference_count: int
) -> dict:
    if assessment_path is None:
        raise LayoutConformanceError(
            "Content-driven Edexcel pagination requires its assessment package"
        )
    package = decode_evidence(assessment_path.read_bytes())
    if package.get("subject") != "economics" or str(package.get("paper")) != paper:
        raise LayoutConformanceError(
            "Content-driven pagination package identity differs"
        )
    from Backend.Core.assessment_package import _extract_items
    from Backend.Core.subjects.economics_contracts import ECONOMICS_CONTRACT_VERSION

    blueprint = package.get("blueprint") or {}
    extracted = _extract_items(blueprint, subject="economics", paper_number=paper)
    if not extracted or not same_json(package.get("items"), extracted):
        raise LayoutConformanceError(
            "Content-driven pagination requires complete matching assessed items"
        )
    expected = {}
    for question in blueprint.get("questions", []):
        for item in question.get("parts") or [question]:
            identifier = (
                f"{question['number']}({item['label']})"
                if question.get("parts")
                else question["number"]
            )
            contract = item.get("assessment_contract") or {}
            if (
                contract.get("version") != ECONOMICS_CONTRACT_VERSION
                or contract.get("published_scheme") != item.get("mark_scheme")
                or not item.get("mark_scheme")
            ):
                raise LayoutConformanceError(
                    "Content-driven pagination needs complete versioned Edexcel credit"
                )
            expected[identifier] = [
                "Question focus: " + item["prompt"],
                "Allocation: " + item["mark_breakdown"],
                *item["mark_scheme"],
            ]
    if len(expected) != len(extracted):
        raise LayoutConformanceError(
            "Content-driven pagination has missing or duplicate assessed part identifiers"
        )

    def normalise(text: str) -> str:
        return " ".join(text.split())

    def contains_point(text: str, normalised: str, point: str) -> bool:
        # Numeric answers retain physical row boundaries. Other credit may wrap.
        if _NUMERIC_CREDIT.fullmatch(_normalise_credit(point)):
            return _contains_credit(text, point)
        return bool(point.strip()) and normalise(point) in normalised

    by_part: dict[str, list[str]] = {identifier: [] for identifier in expected}
    with pdf_engine.open(pdf_path) as document:
        page_texts = [page.get_text(sort=False) for page in document]
        actual_count = document.page_count
        body_fingerprints = {
            index + 1: _edexcel_assessed_page_fingerprint(document[index])
            for index in range(3, actual_count)
        }
    current = None
    seen_bodies: set[tuple[int, int, bytes]] = set()
    for page_number, text in enumerate(page_texts, 1):
        if not re.search(r"[A-Za-z]{3}", text):
            raise LayoutConformanceError(
                f"Content-driven scheme has blank padding on page {page_number}"
            )
        # The first three pages are the existing cover and general guidance.
        body = normalise(text)
        colophon = body in {
            "Keldin. Independent practice material. Not produced, endorsed or approved by any examination board.",
            # Retained packages keep their original publisher label.
            f"{LEGACY_PUBLISHER}. Independent practice material. Not produced, endorsed or approved by any examination board.",
        }
        if page_number > 3 and not (colophon and page_number == actual_count):
            fingerprint = body_fingerprints[page_number]
            if fingerprint in seen_bodies:
                raise LayoutConformanceError(
                    f"Content-driven scheme has a repeated assessed page {page_number}"
                )
            seen_bodies.add(fingerprint)
        if (
            page_number > 3
            and not (colophon and page_number == actual_count)
            and not any(
                contains_point(text, body, point)
                for points in expected.values()
                for point in points[2:]
            )
        ):
            raise LayoutConformanceError(
                f"Content-driven scheme page {page_number} has no assessed credit"
            )
        for line in text.splitlines():
            if line.strip().endswith(" cont.") and line.strip()[:-6] in expected:
                current = line.strip()[:-6]
                continue
            if line.strip() in expected:
                current = line.strip()
            elif current is not None:
                by_part[current].append(line)
    for identifier, points in expected.items():
        printed = "\n".join(by_part[identifier])
        body = normalise(printed)
        for point in points:
            if not contains_point(printed, body, point):
                raise LayoutConformanceError(
                    f"Content-driven scheme omits or truncates credit for {identifier}: {point}"
                )
    return {
        "policy": EDEXCEL_SCHEME_PAGINATION,
        "reference_page_count": reference_count,
        "actual_page_count": actual_count,
        "checked_parts": len(expected),
        "checked_credit_statements": sum(
            len(points) - 2 for points in expected.values()
        ),
        "complete_printed_credit": True,
        "blank_padding_pages": 0,
    }


@dataclass(frozen=True, slots=True)
class _RenderedDocument:
    path: Path
    assessment_path: Path | None
    paper: str
    master: Mapping[str, Any]

    @property
    def reference_count(self) -> int:
        count = self.master.get("page_count")
        if type(count) is not int or count < 1:
            raise LayoutConformanceError("Invalid reference page count")
        return count

    def apply_boxes(self, *, strict: bool, page_count: int | None = None) -> None:
        conform_pdf_to_box_template(
            self.path,
            self.master.get("page_boxes") or self.master["boxes"],
            expected_page_count=(
                self.master["page_count"] if page_count is None else page_count
            ),
            strict_page_count=strict,
        )


type _ContentReport = dict[str, Any]
type _ContentVerifier = Callable[[Path, Path | None, int], _ContentReport | None]


@dataclass(frozen=True, slots=True)
class _ContentPolicy:
    family: str
    subject: str
    role: str
    paper: str | None
    check: Callable[[_RenderedDocument], _ContentReport | None]
    mismatch: str

    def accepts(self, family: str, role: str, paper: str | None) -> bool:
        return (
            self.family == family
            and self.role == role
            and (self.paper is None or self.paper == paper)
        )


def _verify_before_boxes(
    verifier: _ContentVerifier, *, fixed_count: int | None = None
) -> Callable[[_RenderedDocument], _ContentReport | None]:
    def check(document: _RenderedDocument) -> _ContentReport | None:
        report = verifier(
            document.path, document.assessment_path, document.reference_count
        )
        # Untagged older schemes retain their measured template. The compact
        # Accounting Paper 1 format has a fixed count once its credit is verified.
        document.apply_boxes(
            strict=fixed_count is not None or report is None,
            page_count=fixed_count if report else None,
        )
        return report

    return check


def _check_cs1_questions(document: _RenderedDocument) -> _ContentReport:
    report = verify_cs_paper1_questions(
        document.path, document.assessment_path, document.reference_count
    )
    document.apply_boxes(strict=False)
    return report


def _check_ocr_scheme(document: _RenderedDocument) -> _ContentReport:
    report = verify_ocr_scheme_content(
        document.path,
        document.assessment_path,
        paper=document.paper,
        reference_count=document.reference_count,
    )
    # Overflow keeps the landscape grid; only the final page uses the colophon.
    measured = document.master["page_boxes"]
    landscape = next(box for box in measured if box["media"][2] > box["media"][3])
    with pdf_engine.open(document.path) as pdf:
        page_count = pdf.page_count
    boxes = [
        measured[index]
        if index < 10
        else measured[-1]
        if index == page_count - 1
        else landscape
        for index in range(page_count)
    ]
    conform_pdf_to_box_template(document.path, boxes, strict_page_count=False)
    return report


def _check_cs_scheme(document: _RenderedDocument) -> _ContentReport:
    document.apply_boxes(strict=False)
    return _aqa_cs_printed_credit(
        document.path,
        document.assessment_path,
        document.reference_count,
        paper=document.paper,
    )


def _check_ocr_cs_scheme(document: _RenderedDocument) -> _ContentReport:
    from ocrcsgen.render_pdf import render_mark_scheme

    from Backend.Core.assessment_package import _extract_items
    from Backend.Core.exam_blueprints import GeneratedPaper
    from Backend.Core.preview_presentation import preview_presentation

    if document.assessment_path is None:
        raise LayoutConformanceError("OCR CS marking requires its assessment package")
    package = decode_evidence(document.assessment_path.read_bytes())
    blueprint = package.get("blueprint") or {}
    items = _extract_items(
        blueprint, subject="computer_science_ocr", paper_number=document.paper
    )
    if (
        package.get("subject") != "computer_science_ocr"
        or package.get("paper") != document.paper
        or type(package.get("preview")) is not bool
        or blueprint.get("paper_id") != f"paper_{document.paper}"
        or not items
        or not same_json(package.get("items"), items)
    ):
        raise LayoutConformanceError("OCR CS marking requires matching assessed items")

    def fingerprints(path: Path) -> list[bytes]:
        with pdf_engine.open(path) as pdf:
            if (
                not document.reference_count
                <= pdf.page_count
                <= 2 * document.reference_count
            ):
                raise LayoutConformanceError("Unexpected OCR CS mark scheme page count")
            result = []
            for index, page in enumerate(pdf):
                landscape = 2 <= index < pdf.page_count - 1
                if (page.rect.width > page.rect.height) != landscape:
                    raise LayoutConformanceError(
                        "OCR CS mark scheme page orientation changed"
                    )
                pixmap = page.get_pixmap(dpi=72, alpha=False)
                result.append(hashlib.sha256(pixmap.samples).digest())
            return result

    actual = fingerprints(document.path)
    with TemporaryDirectory(prefix="keldin-ocr-cs-scheme-") as directory:
        expected = Path(directory) / "scheme.pdf"
        with preview_presentation(package["preview"]):
            render_mark_scheme(GeneratedPaper.model_validate(blueprint), expected)
        if fingerprints(expected) != actual:
            raise LayoutConformanceError(
                "OCR CS mark scheme differs from its assessed blueprint"
            )

    # Continuations extend the landscape body, never the closing portrait leaf.
    boxes = document.master["page_boxes"]
    conform_pdf_to_box_template(
        document.path,
        [*boxes[:2], *([boxes[2]] * (len(actual) - 3)), boxes[-1]],
        expected_page_count=len(actual),
    )
    return {
        "policy": OCR_CS_SCHEME_PAGINATION,
        "reference_page_count": document.reference_count,
        "actual_page_count": len(actual),
        "checked_parts": len(items),
        "rendered_scheme_matches_blueprint": True,
    }


def _check_edexcel_scheme(document: _RenderedDocument) -> _ContentReport:
    document.apply_boxes(strict=False)
    return _edexcel_printed_credit(
        document.path,
        document.assessment_path,
        document.paper,
        document.reference_count,
    )


_CS_MISMATCH = "CS scheme pagination policy cannot apply to this document"


def _check_aqa_economics_scheme(document: _RenderedDocument) -> _ContentReport:
    from aqaecongen.render_pdf import render_mark_scheme

    from Backend.Core.assessment_package import _extract_items
    from Backend.Core.exam_blueprints import GeneratedPaper
    from Backend.Core.preview_presentation import preview_presentation

    item_count, minimum_pages = {"1": (14, 19), "2": (14, 19), "3": (33, 11)}[
        document.paper
    ]

    def fingerprints(path: Path) -> list[bytes]:
        with pdf_engine.open(path) as pdf:
            if not minimum_pages <= pdf.page_count <= 64:
                raise LayoutConformanceError(
                    "Unexpected Economics marking content page count"
                )
            return [
                hashlib.sha256(page.get_pixmap(dpi=72, alpha=False).samples).digest()
                for page in pdf
            ]

    if document.assessment_path is None:
        raise LayoutConformanceError(
            "Economics marking content requires its assessment package"
        )
    package = decode_evidence(document.assessment_path.read_bytes())
    blueprint = package.get("blueprint") or {}
    items = _extract_items(
        blueprint, subject="economics_aqa", paper_number=document.paper
    )
    if (
        package.get("subject") != "economics_aqa"
        or package.get("paper") != document.paper
        or type(package.get("preview")) is not bool
        or blueprint.get("paper_id") != f"paper_{document.paper}"
        or len(items) != item_count
        or not same_json(package.get("items"), items)
    ):
        raise LayoutConformanceError(
            "Economics marking content requires matching assessed items"
        )
    paper = GeneratedPaper.model_validate(blueprint)
    actual = fingerprints(document.path)
    with TemporaryDirectory(prefix="keldin-economics-scheme-") as directory:
        expected = Path(directory) / "scheme.pdf"
        with preview_presentation(package["preview"]):
            render_mark_scheme(paper, expected)
        if fingerprints(expected) != actual:
            raise LayoutConformanceError(
                "Economics marking content differs from its assessed blueprint"
            )
    document.apply_boxes(strict=False)
    return {
        "policy": AQA_ECONOMICS_SCHEME,
        "reference_page_count": document.reference_count,
        "actual_page_count": len(actual),
        "checked_parts": len(items),
        "rendered_scheme_matches_blueprint": True,
    }


_CONTENT_POLICIES: Mapping[str, _ContentPolicy] = {
    AQA_ECONOMICS_SCHEME: _ContentPolicy(
        "aqa-economics",
        "economics_aqa",
        "mark_scheme",
        None,
        _check_aqa_economics_scheme,
        "AQA Economics scheme policy cannot apply to this document",
    ),
    AQA_CS_PAPER1_QUESTION_PAGINATION: _ContentPolicy(
        "aqa-computer-science",
        "computer_science",
        "question_paper",
        "1",
        _check_cs1_questions,
        "CS1 question content policy cannot apply here",
    ),
    ACCOUNTING_SCHEME_PAGINATION: _ContentPolicy(
        "aqa-accounting",
        "accounting_aqa",
        "mark_scheme",
        "1",
        _verify_before_boxes(
            verify_accounting_scheme, fixed_count=ACCOUNTING_SCHEME_PAGES
        ),
        "Accounting scheme policy cannot apply to this document",
    ),
    ACCOUNTING_PAPER_TWO_SCHEME_PAGINATION: _ContentPolicy(
        "aqa-accounting",
        "accounting_aqa",
        "mark_scheme",
        "2",
        _verify_before_boxes(verify_accounting_paper_two_scheme),
        "Accounting Paper 2 policy cannot apply to this document",
    ),
    BUSINESS_SCHEME_PAGINATION: _ContentPolicy(
        "aqa-business",
        "business_aqa",
        "mark_scheme",
        "2",
        _verify_before_boxes(verify_business_paper_two_scheme),
        "Business Paper 2 policy cannot apply to this document",
    ),
    BUSINESS_PAPER_THREE_SCHEME_PAGINATION: _ContentPolicy(
        "aqa-business",
        "business_aqa",
        "mark_scheme",
        "3",
        _verify_before_boxes(verify_business_paper_three_scheme),
        "Business Paper 3 policy cannot apply to this document",
    ),
    AQA_CS_PAPER1_SCHEME_PAGINATION: _ContentPolicy(
        "aqa-computer-science",
        "computer_science",
        "mark_scheme",
        "1",
        _check_cs_scheme,
        _CS_MISMATCH,
    ),
    AQA_CS_SCHEME_PAGINATION: _ContentPolicy(
        "aqa-computer-science",
        "computer_science",
        "mark_scheme",
        "2",
        _check_cs_scheme,
        _CS_MISMATCH,
    ),
    OCR_ECONOMICS_SCHEME_PAGINATION: _ContentPolicy(
        "ocr-economics",
        "economics_ocr",
        "mark_scheme",
        None,
        _check_ocr_scheme,
        "OCR scheme pagination policy cannot apply to this document",
    ),
    OCR_CS_SCHEME_PAGINATION: _ContentPolicy(
        "ocr-computer-science",
        "computer_science_ocr",
        "mark_scheme",
        None,
        _check_ocr_cs_scheme,
        "OCR CS scheme pagination policy cannot apply to this document",
    ),
    EDEXCEL_SCHEME_PAGINATION: _ContentPolicy(
        "edexcel-economics",
        "economics",
        "mark_scheme",
        None,
        _check_edexcel_scheme,
        "Edexcel scheme pagination policy cannot apply to this document",
    ),
}


def _check_measured_pagination(
    document: _RenderedDocument, declared: Mapping[str, Any] | None
) -> None:
    reference = document.reference_count
    if declared is None:
        policy = PageCountPolicy.exact(reference)
    else:
        if declared.get("kind") not in ("exact", "range"):
            raise LayoutConformanceError("Unknown generated-document page-count policy")
        try:
            policy = PageCountPolicy(declared["minimum"], declared["maximum"])
        except (KeyError, ValueError) as error:
            raise LayoutConformanceError("Invalid page-count policy bounds") from error
        if policy.kind != declared["kind"] or not policy.accepts(reference):
            raise LayoutConformanceError(
                "Page-count policy conflicts with layout master"
            )
    with pdf_engine.open(document.path) as pdf:
        page_count = pdf.page_count
    if not policy.accepts(page_count):
        expectation = (
            str(policy.minimum)
            if policy.kind == "exact"
            else f"{policy.minimum}–{policy.maximum} from the measured multi-year range"
        )
        raise LayoutConformanceError(
            f"{document.path.name} has {page_count} pages; expected {expectation}"
        )
    document.apply_boxes(strict=policy.kind == "exact")


def conform_generated_documents(
    subject: str, paper: str, paths: dict[str, Path]
) -> dict[str, _ContentReport]:
    if not REGISTRY_PATH.exists():
        return {}
    registry = read_json(REGISTRY_PATH)
    record = registry.get("papers", {}).get(f"{subject}:{paper}")
    if not record:
        return {}
    results: dict[str, _ContentReport] = {}
    for role in ("question_paper", "mark_scheme", "source_booklet"):
        path = paths.get(role)
        master = record.get(role.replace("_", "-"))
        if not path or not master:
            continue
        document = _RenderedDocument(
            path, paths.get("assessment_package"), paper, master
        )
        declared = master.get("page_count_policy")
        kind = declared.get("kind") if declared else None
        content_policy = _CONTENT_POLICIES.get(kind) if isinstance(kind, str) else None
        if content_policy is None:
            _check_measured_pagination(document, declared)
            continue
        if subject != content_policy.subject or not content_policy.accepts(
            record.get("family"), role, paper
        ):
            raise LayoutConformanceError(content_policy.mismatch)
        report = content_policy.check(document)
        if report is not None:
            results[role] = report
    return results
