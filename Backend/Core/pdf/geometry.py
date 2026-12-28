"""Coordinates in PDF points measured from the top left of the crop box."""

from dataclasses import dataclass
from math import isfinite
from typing import NamedTuple


class Point(NamedTuple):
    x: float
    y: float


class Matrix(NamedTuple):
    x: float
    y: float


@dataclass(init=False, slots=True)
class Rect:
    x0: float
    y0: float
    x1: float
    y1: float

    def __init__(self, *coords):
        self.x0, self.y0, self.x1, self.y1 = map(
            float, coords[0] if len(coords) == 1 else coords
        )

    def __iter__(self):
        return iter((self.x0, self.y0, self.x1, self.y1))

    def __getitem__(self, index):
        return tuple(self)[index]

    @property
    def width(self):
        return max(0, self.x1 - self.x0)

    @property
    def height(self):
        return max(0, self.y1 - self.y0)

    def get_area(self):
        return self.width * self.height

    @property
    def is_empty(self):
        return self.get_area() == 0

    @property
    def is_infinite(self):
        return not all(map(isfinite, self))

    def contains(self, other):
        if isinstance(other, Point):
            return self.x0 <= other.x <= self.x1 and self.y0 <= other.y <= self.y1
        a, b, c, d = other
        return self.x0 <= a and self.y0 <= b and self.x1 >= c and self.y1 >= d

    def __and__(self, other):
        return Rect(
            max(self.x0, other.x0),
            max(self.y0, other.y0),
            min(self.x1, other.x1),
            min(self.y1, other.y1),
        )

    def intersects(self, other):
        return not (self & other).is_empty

    def include_rect(self, other):
        a, b, c, d = other
        self.x0 = min(a, self.x0)
        self.y0 = min(b, self.y0)
        self.x1 = max(c, self.x1)
        self.y1 = max(d, self.y1)
        return self
