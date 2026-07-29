from __future__ import annotations

from kicad_expresspcb.ir.geometry import Point, Size
from kicad_expresspcb.units import mm_to_nm


def point_from_mm(x: float, y: float) -> Point:
    return Point(mm_to_nm(x), mm_to_nm(y))


def size_from_mm(width: float, height: float) -> Size:
    return Size(mm_to_nm(width), mm_to_nm(height))
