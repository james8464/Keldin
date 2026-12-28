# Find local AQA Computer Science notes and cache their extracted text for topic context.

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from Backend.Core.legacy_migration import LEGACY_APP_FOLDER, copy_missing_tree

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_NOTES_SOURCE = PROJECT_ROOT.parent / "notes"
DEFAULT_NOTES_CACHE = Path.home() / "Library" / "Caches" / "Keldin" / "cs-notes"


@dataclass(frozen=True)
class NotesManifest:
    source_dir: Path
    cache_dir: Path
    pdf_count: int
    text_count: int


def discover_note_pdfs(source_dir: Path = DEFAULT_NOTES_SOURCE) -> list[Path]:
    if not source_dir.exists():
        return []
    return sorted(
        p for p in source_dir.glob("*.pdf") if p.is_file() and not p.is_symlink()
    )


def cache_notes(
    source_dir: Path = DEFAULT_NOTES_SOURCE, cache_dir: Path = DEFAULT_NOTES_CACHE
) -> NotesManifest:
    _migrate_cache(cache_dir)
    raw_dir = cache_dir / "raw"
    text_dir = cache_dir / "text"
    raw_dir.mkdir(parents=True, exist_ok=True)
    text_dir.mkdir(parents=True, exist_ok=True)

    pdfs = discover_note_pdfs(source_dir)
    text_count = 0
    for pdf in pdfs:
        copied = raw_dir / pdf.name
        changed = (
            copied.is_symlink()
            or not copied.is_file()
            or _content_hash(pdf) != _content_hash(copied)
        )
        text_path = text_dir / f"{pdf.stem}.txt"
        if (
            changed
            or text_path.is_symlink()
            or not text_path.is_file()
            or text_path.stat().st_size == 0
            or text_path.stat().st_mtime < copied.stat().st_mtime
        ):
            # Propagated extraction failures/cancellation preserve the old pair.
            # Publish text first: if the raw replace fails, its old hash forces retry.
            with tempfile.TemporaryDirectory(prefix=".note-", dir=cache_dir) as staging:
                staged_pdf = Path(staging) / "source.pdf"
                staged_text = Path(staging) / "text.txt"
                shutil.copy2(pdf, staged_pdf)
                _extract_text(staged_pdf, staged_text)
                staged_text.replace(text_path)
                staged_pdf.replace(copied)
        if text_path.exists() and text_path.stat().st_size > 0:
            text_count += 1

    return NotesManifest(
        source_dir=source_dir,
        cache_dir=cache_dir,
        pdf_count=len(pdfs),
        text_count=text_count,
    )


def _content_hash(path: Path) -> bytes:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.digest()


def note_context_for_topic(
    topic_id: str,
    title: str,
    cache_dir: Path = DEFAULT_NOTES_CACHE,
    max_chars: int = 2200,
) -> str:
    _migrate_cache(cache_dir)
    text_dir = cache_dir / "text"
    if not text_dir.exists():
        return ""
    if max_chars <= 0:
        return ""
    files = sorted(
        p for p in text_dir.glob("*.txt") if p.is_file() and not p.is_symlink()
    )
    prefixes = _topic_prefixes(topic_id)
    chunks: list[str] = []
    remaining = max_chars
    for path in files:
        if path.name.startswith(prefixes):
            with path.open(encoding="utf-8", errors="ignore") as stream:
                chunk = stream.read(remaining)
            chunks.append(chunk)
            remaining -= len(chunk) + 2
            if remaining <= 0:
                break
    if chunks:
        return "\n\n".join(chunks)[:max_chars]

    # The fallback keyword can occur beyond the returned excerpt.
    words = title.lower().split()
    if not words:
        return ""
    keyword = words[0]
    for path in files:
        with path.open(encoding="utf-8", errors="ignore") as stream:
            overlap = ""
            while block := stream.read(8192):
                content = overlap + block.lower()
                if keyword in content:
                    stream.seek(0)
                    return stream.read(max_chars)
                overlap = content[-len(keyword) :]
    return ""


def _topic_prefixes(topic_id: str) -> tuple[str, ...]:
    mapping = {
        "4.5": ("5.",),
        "4.6": ("6.",),
        "4.7": ("7.",),
        "4.8": ("8.",),
        "4.9": ("9.",),
        "4.10": ("10.",),
        "4.11": ("11.",),
        "4.12": ("12.",),
    }
    return mapping.get(topic_id, (topic_id,))


def _extract_text(pdf: Path, text_path: Path) -> None:
    if getattr(sys, "frozen", False):
        _extract_bundled_text(pdf, text_path)
        return
    try:
        subprocess.run(
            ["pdftotext", "-layout", str(pdf), str(text_path)],
            check=True,
            timeout=60,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except InterruptedError:
        raise
    except (OSError, subprocess.SubprocessError):
        _extract_bundled_text(pdf, text_path)


def _extract_bundled_text(pdf: Path, text_path: Path) -> None:
    from Backend.Core import pdf as pdf_engine

    try:
        with (
            pdf_engine.open(pdf) as document,
            text_path.open("w", encoding="utf-8") as output,
        ):
            for page in document:
                text = page.get_text(sort=True)
                if text.strip():
                    output.write(text)
                    output.write("\n")
                page.release_layout()
    except pdf_engine.FileDataError:
        text_path.write_text("", encoding="utf-8")


def _migrate_cache(cache_dir: Path) -> None:
    if any(
        directory.is_symlink()
        for directory in (cache_dir, cache_dir / "text", cache_dir / "raw")
    ):
        raise OSError("A notes cache directory cannot be a symbolic link.")
    if cache_dir == DEFAULT_NOTES_CACHE:
        legacy = cache_dir.parent.parent / LEGACY_APP_FOLDER / "cs-notes"
        copy_missing_tree(legacy, cache_dir)
