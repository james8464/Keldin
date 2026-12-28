"""Extract private, page-bound evidence without invoking a model or network."""

from __future__ import annotations

import os
import stat
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Literal, cast

from Backend.Core import pdf as pdf_engine

SourceRole = Literal["question-paper", "mark-scheme", "syllabus", "expected-content"]
_ROLES = frozenset({"question-paper", "mark-scheme", "syllabus", "expected-content"})
MAX_SOURCES = 12
MAX_SOURCE_BYTES = 20 * 1024 * 1024
MAX_TOTAL_BYTES = 80 * 1024 * 1024
MAX_PAGES_PER_SOURCE = 80
MAX_PAGE_CHARACTERS = 40_000
MAX_TOTAL_CHARACTERS = 600_000
_SCAN_FINGERPRINT_EDGE = 512


@dataclass(frozen=True)
class LocalSource:
    role: SourceRole
    content: bytes


@dataclass(frozen=True)
class LocalPageEvidence:
    number: int
    text: str


@dataclass(frozen=True)
class LocalDocumentEvidence:
    role: SourceRole
    sha256: str
    pages: tuple[LocalPageEvidence, ...]


def inspect_custom_files(
    selections: Sequence[tuple[str, Path]],
) -> tuple[LocalDocumentEvidence, ...]:
    """Read selected local regular files without blocking on special files."""
    if len(selections) > MAX_SOURCES:
        raise ValueError("Too many assessment sources")
    if any(role not in _ROLES for role, _ in selections):
        raise ValueError("Unknown assessment source role")
    if sum(role == "question-paper" for role, _ in selections) < 3:
        raise ValueError("Provide at least three distinct question papers")
    sources = []
    remaining = MAX_TOTAL_BYTES
    for number, (role, path) in enumerate(selections, start=1):
        source = read_custom_source(
            role, path, source_number=number, remaining=remaining
        )
        sources.append(source)
        remaining -= len(source.content)
    return build_custom_evidence(sources)


def read_custom_source(
    role: str, path: Path, *, source_number: int = 1, remaining: int = MAX_SOURCE_BYTES
) -> LocalSource:
    if role not in _ROLES:
        raise ValueError("Unknown assessment source role")
    limit = min(MAX_SOURCE_BYTES, remaining)
    try:
        with open(path, "rb", opener=_open_source) as stream:
            metadata = os.fstat(stream.fileno())
            if not stat.S_ISREG(metadata.st_mode):
                raise OSError("Not a regular file")
            if metadata.st_size > limit:
                raise ValueError(
                    f"Source {source_number} exceeds the import size limit"
                )
            content = stream.read(limit + 1)
    except OSError:
        raise ValueError(
            f"Could not read source {source_number}. Choose the file again."
        ) from None
    if len(content) > limit or len(content) != metadata.st_size:
        raise ValueError(
            f"Source {source_number} changed during import. Choose the file again."
        )
    return LocalSource(cast(SourceRole, role), content)


def _open_source(filename: str, flags: int) -> int:
    return os.open(filename, flags | os.O_NONBLOCK | os.O_NOFOLLOW)


_MAX_ANNOTATIONS = 10_000
_ACTIVE_PDF = "Use a PDF without embedded files or automatic actions."


def _check_action(action: object, *, navigation_only: bool) -> None:
    # A local navigation action may itself chain further actions through /Next.
    if not isinstance(action, dict) or "/Next" in action:
        raise ValueError(_ACTIVE_PDF)
    kind = action.get("/S")
    if kind == "/GoTo" or (not navigation_only and kind == "/URI"):
        return
    raise ValueError(_ACTIVE_PDF)


def _check_annotations(entries: object) -> None:
    """Inspect annotation and form-field dictionaries, including child widgets."""
    if not isinstance(entries, list) or len(entries) > _MAX_ANNOTATIONS:
        raise ValueError(_ACTIVE_PDF)
    pending = list(entries)
    count = len(entries)
    seen: set[int] = set()
    while pending:
        obj = pending.pop().get_object()
        if not isinstance(obj, dict):
            raise ValueError(_ACTIVE_PDF)
        if id(obj) in seen:
            continue
        seen.add(id(obj))
        if obj.get("/Subtype") in (
            "/FileAttachment",
            "/RichMedia",
            "/Movie",
            "/Sound",
            "/3D",
            "/Screen",
        ) or any(key in obj for key in ("/AA", "/AF", "/FS", "/RichMediaContent")):
            raise ValueError(_ACTIVE_PDF)
        if "/A" in obj:
            _check_action(obj["/A"], navigation_only=False)
        if "/Kids" in obj:
            children = obj["/Kids"]
            if not isinstance(children, list):
                raise ValueError(_ACTIVE_PDF)
            count += len(children)
            if count > _MAX_ANNOTATIONS:
                raise ValueError("Too many annotation or form entries")
            pending.extend(children)


def require_passive_pdf(document: pdf_engine.Document) -> None:
    """Admit ordinary page navigation and inert links, never automatic scripts."""
    from pypdf.errors import PyPdfError

    if document.reader is None:
        raise ValueError("Each source must be a readable PDF")
    try:
        catalog = document.reader.root_object
        if any(key in catalog for key in ("/AA", "/AF", "/Collection")):
            raise ValueError(_ACTIVE_PDF)
        if "/Names" in catalog:
            names = catalog["/Names"]
            if (
                not isinstance(names, dict)
                or "/EmbeddedFiles" in names
                or "/JavaScript" in names
            ):
                raise ValueError(_ACTIVE_PDF)
        if "/OpenAction" in catalog:
            action = catalog["/OpenAction"]
            # A destination array has no executable behavior.
            if not isinstance(action, list):
                _check_action(action, navigation_only=True)
        if "/AcroForm" in catalog:
            form = catalog["/AcroForm"]
            if not isinstance(form, dict) or "/XFA" in form:
                raise ValueError(_ACTIVE_PDF)
            if "/Fields" in form:
                _check_annotations(form["/Fields"])
        for page in document:
            if any(key in page.page for key in ("/AA", "/AF")):
                raise ValueError(_ACTIVE_PDF)
            if "/Annots" in page.page:
                _check_annotations(page.page["/Annots"])
    except (PyPdfError, AttributeError, IndexError, KeyError, TypeError) as error:
        raise ValueError("Each source must be a readable PDF") from error


def _extract_pages(
    source: LocalSource, remaining: int
) -> tuple[tuple[LocalPageEvidence, ...], str | None]:
    content = source.content
    if not content.startswith(b"%PDF-"):
        raise ValueError("Each source must be a readable PDF")
    try:
        with pdf_engine.open(stream=content, filetype="pdf") as document:
            if document.needs_pass:
                raise ValueError("Password-protected PDFs are not supported")
            if document.is_repaired or not document.page_count:
                raise ValueError("Each source must be a readable PDF")
            if document.page_count > MAX_PAGES_PER_SOURCE:
                raise ValueError("A source exceeds the page limit")
            require_passive_pdf(document)
            pages = []
            has_visual_content = False
            for number, page in enumerate(document, start=1):
                text = page.get_text("text", sort=True).strip()
                remaining -= len(text)
                if len(text) > MAX_PAGE_CHARACTERS or remaining < 0:
                    raise ValueError("Source text exceeds the import limit")
                pages.append(LocalPageEvidence(number, text))
                if not text and not has_visual_content:
                    has_visual_content = bool(
                        page.get_image_info() or page.get_drawings()
                    )
                page.release_layout()
            has_text = any(page.text for page in pages)
            if not has_visual_content and not has_text:
                raise ValueError("A source has no extractable text or visual content")
            scan_digest = (
                _scan_fingerprint(document)
                if source.role == "question-paper" and not has_text
                else None
            )
            return tuple(pages), scan_digest
    except (pdf_engine.FileDataError, RuntimeError) as error:
        raise ValueError("Each source must be a readable PDF") from error


def _scan_fingerprint(document: pdf_engine.Document) -> str:
    """Compare bounded page rasters, ignoring metadata and PDF compression."""
    digest = sha256()
    for page in document:
        dimensions = (page.rect.width, page.rect.height)
        if not all(0 < value < float("inf") for value in dimensions):
            raise ValueError("Invalid source page dimensions")
        scale = min(1.0, (_SCAN_FINGERPRINT_EDGE - 2) / max(dimensions))
        pixmap = page.get_pixmap(
            matrix=pdf_engine.Matrix(scale, scale),
            colorspace=pdf_engine.csRGB,
            alpha=False,
            annots=False,
        )
        if not all(
            1 <= axis <= _SCAN_FINGERPRINT_EDGE
            for axis in (pixmap.width, pixmap.height)
        ):
            raise ValueError("Invalid source scan dimensions")
        digest.update(pixmap.width.to_bytes(2, "big"))
        digest.update(pixmap.height.to_bytes(2, "big"))
        digest.update(pixmap.samples_mv)
    return digest.hexdigest()


def build_custom_evidence(
    sources: Sequence[LocalSource],
) -> tuple[LocalDocumentEvidence, ...]:
    """Validate three or more private examples and keep exact page ordinals.

    Empty pages in otherwise readable files remain visible for review.
    This does not infer a format, confirm rights, or qualify any output.
    """
    if len(sources) > MAX_SOURCES:
        raise ValueError("Too many assessment sources")
    for source in sources:
        if source.role not in _ROLES:
            raise ValueError("Unknown assessment source role")
        if len(source.content) > MAX_SOURCE_BYTES:
            raise ValueError("A source exceeds the file size limit")
    if sum(len(source.content) for source in sources) > MAX_TOTAL_BYTES:
        raise ValueError("Sources exceed the combined file size limit")
    if sum(source.role == "question-paper" for source in sources) < 3:
        raise ValueError("Provide at least three distinct question papers")

    seen_bytes: set[str] = set()
    seen_text: set[str] = set()
    seen_scans: set[str] = set()
    evidence = []
    remaining = MAX_TOTAL_CHARACTERS
    for source in sources:
        digest = sha256(source.content).hexdigest()
        if digest in seen_bytes:
            raise ValueError("Duplicate assessment source")
        pages, scan_digest = _extract_pages(source, remaining)
        remaining -= sum(len(page.text) for page in pages)
        if scan_digest is not None:
            if scan_digest in seen_scans:
                raise ValueError("Duplicate scanned question paper")
            seen_scans.add(scan_digest)
        elif source.role == "question-paper":
            normalized = unicodedata.normalize(
                "NFKC", " ".join(page.text for page in pages)
            ).casefold()
            text_digest = sha256(
                " ".join(normalized.split()).encode("utf-8")
            ).hexdigest()
            if text_digest in seen_text:
                raise ValueError("Duplicate question-paper text")
            seen_text.add(text_digest)
        seen_bytes.add(digest)
        evidence.append(LocalDocumentEvidence(source.role, digest, pages))
    return tuple(evidence)
