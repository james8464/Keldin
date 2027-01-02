"""Keep source page contents and resources as vector objects throughout export."""

from functools import cached_property
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pdfplumber
from pypdf import PdfReader, PdfWriter, Transformation
from pypdf.errors import PyPdfError
from pypdf.generic import DictionaryObject, IndirectObject, RectangleObject

from .geometry import Rect
from .layout import inspect_page
from .raster import has_valid_cross_reference, render


class FileDataError(RuntimeError):
    pass


class Document:
    def __init__(self, path=None, stream=None):
        self.content = Path(path).read_bytes() if path is not None else stream
        self.reader = None
        self.writer = None
        self.needs_pass = False
        self.pages = []
        if self.content is None:
            self.writer = PdfWriter()
            return
        try:
            self.reader = PdfReader(BytesIO(self.content), strict=True)
            self.needs_pass = self.reader.is_encrypted
            if not self.needs_pass:
                self.pages = [Page(self, p, i) for i, p in enumerate(self.reader.pages)]
        except (PyPdfError, TypeError, IndexError, KeyError, ValueError) as exc:
            raise FileDataError("Cannot read PDF") from exc

    @property
    def is_pdf(self) -> bool:
        return self.reader is not None and self.content.startswith(b"%PDF-")

    @cached_property
    def is_repaired(self) -> bool:
        if self.reader is None or self.needs_pass:
            return False
        return not has_valid_cross_reference(self.content)

    def __len__(self):
        return len(self.pages)

    @property
    def page_count(self):
        return len(self)

    def __iter__(self):
        return iter(self.pages)

    def __getitem__(self, i):
        return self.pages[i]

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        if "analysis" in vars(self):
            self.analysis.close()
        if self.reader:
            self.reader.close()
        if self.writer:
            self.writer.close()
        self.pages.clear()

    @cached_property
    def analysis(self):
        return pdfplumber.open(BytesIO(self.content))

    def _require_reader(self) -> PdfReader:
        if self.reader is None:
            raise ValueError("This operation requires an existing PDF")
        return self.reader

    def _require_writer(self) -> PdfWriter:
        if self.writer is None:
            raise ValueError("This operation requires a new PDF")
        return self.writer

    @property
    def metadata(self):
        return {
            key[1:].lower(): str(value)
            for key, value in (self._require_reader().metadata or {}).items()
        }

    def set_metadata(self, metadata):
        self._require_writer().add_metadata(
            {"/" + key.title(): value for key, value in metadata.items()}
        )

    def new_page(self, width, height):
        page = Page(
            self, self._require_writer().add_blank_page(width, height), len(self)
        )
        self.pages.append(page)
        return page

    def _prepare_edit(self) -> None:
        """Bind existing page handles to the cloned page tree before changes."""
        if self.writer is None:
            self.writer = PdfWriter(clone_from=self._require_reader())
            for handle, page in zip(self.pages, self.writer.pages, strict=True):
                handle.page = page

    def save(self, path):
        if self.writer is not None:
            self.writer.write(path)
        else:
            writer = PdfWriter(clone_from=self._require_reader())
            try:
                writer.write(path)
            finally:
                writer.close()

    def pdf_catalog(self):
        reference = self._require_reader().root_object.indirect_reference
        if reference is None:
            raise FileDataError("Missing PDF catalog reference")
        return reference.idnum

    def xref_get_key(self, xref, key):
        obj = self._require_reader().get_object(xref)
        for part in key.split("/"):
            name = "/" + part
            if not isinstance(obj, DictionaryObject) or name not in obj:
                return "null", "null"
            raw = obj.raw_get(name)
            obj = raw.get_object()
        if isinstance(raw, IndirectObject):
            return "xref", f"{raw.idnum} {raw.generation} R"
        if isinstance(obj, int):
            return "int", str(obj)
        return "value", str(obj)


class Page:
    def __init__(self, doc, page, number):
        self.doc = doc
        self.page = page
        self.number = number

    @property
    def xref(self):
        return self.page.indirect_reference.idnum

    @property
    def rotation(self):
        return self.page.rotation % 360

    @property
    def mediabox(self):
        return Rect(self.page.mediabox)

    def _flip(self, box):
        left, bottom, right, upper = box
        top = self.mediabox.y1
        return Rect(left, top - upper, right, top - bottom)

    @property
    def cropbox(self):
        return self._flip(self.page.cropbox)

    @property
    def bleedbox(self):
        return self._flip(self.page.bleedbox)

    @property
    def trimbox(self):
        return self._flip(self.page.trimbox)

    @property
    def artbox(self):
        return self._flip(self.page.artbox)

    @property
    def rect(self):
        w, h = self.cropbox.width, self.cropbox.height
        return Rect(0, 0, h, w) if self.rotation in {90, 270} else Rect(0, 0, w, h)

    def set_mediabox(self, rect):
        self.doc._prepare_edit()
        self.page.mediabox = RectangleObject(tuple(rect))

    def set_cropbox(self, rect):
        self.doc._prepare_edit()
        self.page.cropbox = RectangleObject(tuple(self._flip(rect)))

    def set_trimbox(self, rect):
        self.doc._prepare_edit()
        self.page.trimbox = RectangleObject(tuple(self._flip(rect)))

    def set_bleedbox(self, rect):
        self.doc._prepare_edit()
        self.page.bleedbox = RectangleObject(tuple(self._flip(rect)))

    def set_artbox(self, rect):
        self.doc._prepare_edit()
        self.page.artbox = RectangleObject(tuple(self._flip(rect)))

    def show_pdf_page(self, rect, source, index):
        original = source[index].page
        box = original.cropbox
        scale = min(rect.width / float(box.width), rect.height / float(box.height))
        dest = self._flip(rect)
        x = dest.x0 + (dest.width - float(box.width) * scale) / 2
        y = dest.y0 + (dest.height - float(box.height) * scale) / 2
        transform = (
            Transformation()
            .translate(-float(box.left), -float(box.bottom))
            .scale(scale)
            .translate(x, y)
        )
        self.page.merge_transformed_page(original, transform)

    def read_contents(self):
        contents = self.page.get_contents()
        return contents.get_data() if contents is not None else b""

    def get_pixmap(
        self,
        *,
        matrix=None,
        dpi=72,
        clip=None,
        colorspace="RGB",
        alpha=False,
        annots=True,
    ):
        return render(
            self.doc.content,
            self.number,
            matrix.x if matrix else dpi / 72,
            clip,
            colorspace,
            annots,
        )

    def get_fonts(self, full=True):
        def walk(resources, seen):
            if id(resources) in seen:
                return
            seen.add(id(resources))
            for name, ref in (
                resources.get("/Font", {}).get_object().items()
                if "/Font" in resources
                else []
            ):
                font = ref.get_object()
                yield (
                    # Direct font dictionaries have no cross-reference. Keep
                    # the font visible to validation without claiming embedding.
                    ref.idnum if isinstance(ref, IndirectObject) else 0,
                    "ttf" if "/FontDescriptor" in font else "n/a",
                    str(font.get("/Subtype", ""))[1:],
                    str(font.get("/BaseFont", ""))[1:],
                    name[1:],
                    str(font.get("/Encoding", "")),
                )
            if "/XObject" in resources:
                for ref in resources["/XObject"].values():
                    obj = ref.get_object()
                    if "/Resources" in obj:
                        yield from walk(obj["/Resources"], seen)

        if "/Resources" not in self.page:
            return []
        return list(walk(self.page["/Resources"], set()))

    @property
    def first_annot(self):
        return next(
            (
                a
                for a in self.page.annotations or []
                if a.get_object().get("/Subtype") != "/Widget"
            ),
            None,
        )

    def widgets(self):
        for ref in self.page.annotations or []:
            obj = ref.get_object()
            if obj.get("/Subtype") == "/Widget":
                r = self._flip(obj["/Rect"])
                c = self.cropbox
                yield SimpleNamespace(
                    rect=Rect(r.x0 - c.x0, r.y0 - c.y0, r.x1 - c.x0, r.y1 - c.y0)
                )

    @cached_property
    def layout(self):
        # PDF object IDs are document-local. Share decoded fonts only within
        # this reader, even when two files use the same resource numbers.
        analysis = self.doc.analysis
        return inspect_page(analysis.pages[self.number].page_obj, analysis.rsrcmgr)

    def release_layout(self) -> None:
        """Drop per-glyph data when walking through large private sources."""
        self.__dict__.pop("layout", None)

    def find_tables(self):
        return SimpleNamespace(
            tables=self.doc.analysis.pages[self.number].find_tables()
        )

    def get_text(self, mode="text", *, sort=False, clip=None):
        return self.layout.text(mode, sort, clip)

    def get_image_info(self, hashes=False):
        return self.layout.images

    def get_bboxlog(self):
        return self.layout.operations

    def get_drawings(self):
        return self.layout.drawings

    def get_texttrace(self):
        return self.layout.traces

    def search_for(self, text):
        return self.layout.search(text)
