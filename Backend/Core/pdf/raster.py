"""Use PDFium for bounded raster evidence only, never for output composition."""

from io import BytesIO
from threading import RLock

import pypdfium2 as pdfium

# PDFium forbids concurrent calls even on different documents.
_lock = RLock()


def has_valid_cross_reference(content: bytes) -> bool:
    """Reject silent cross-reference reconstruction on private imports."""
    with _lock, pdfium.PdfDocument(content) as document:
        return bool(pdfium.raw.FPDF_DocumentHasValidCrossReferenceTable(document))


class Raster:
    def __init__(self, image):
        self.image = image
        self.width, self.height = image.size
        self.n = len(image.getbands())
        self.samples = image.tobytes()
        self.samples_mv = memoryview(self.samples)

    def tobytes(self, format):
        data = BytesIO()
        self.image.save(data, format=format)
        return data.getvalue()


def render(content, index, scale, clip, colorspace, annots):
    with _lock, pdfium.PdfDocument(content) as document:
        page = document[index]
        try:
            width, height = page.get_size()
            if (
                not 0 < width * scale <= 16384
                or not 0 < height * scale <= 16384
                or width * height * scale**2 > 40000000
            ):
                raise ValueError("Invalid source page dimensions")
            crop = (
                (clip.x0, height - clip.y1, width - clip.x1, clip.y0)
                if clip
                else (0, 0, 0, 0)
            )
            bitmap = page.render(
                scale=scale, crop=crop, draw_annots=annots, grayscale=colorspace == "L"
            )
            try:
                return Raster(bitmap.to_pil().convert(colorspace))
            finally:
                bitmap.close()
        finally:
            page.close()
