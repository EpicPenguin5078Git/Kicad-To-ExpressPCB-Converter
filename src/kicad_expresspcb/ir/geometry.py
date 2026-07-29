from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class Point:
    x_nm: int
    y_nm: int


@dataclass(slots=True)
class Size:
    width_nm: int
    height_nm: int
