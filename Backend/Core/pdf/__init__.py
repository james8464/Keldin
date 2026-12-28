"""PDF inspection and vector-preserving composition for Keldin."""

from .document import Document, FileDataError, Page
from .geometry import Matrix, Point, Rect

__all__ = ["Document", "FileDataError", "Matrix", "Page", "Point", "Rect", "open"]
csRGB = "RGB"
csGRAY = "L"


def open(path=None, *, stream=None, filetype="pdf"):
    return Document(path, stream)
