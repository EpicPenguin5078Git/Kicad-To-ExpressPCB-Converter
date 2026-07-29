from __future__ import annotations

import math

from kicad_expresspcb.ir.geometry import Point


def rotate(point: Point, angle_deg: float) -> Point:
    radians = math.radians(angle_deg)
    cos_v = math.cos(radians)
    sin_v = math.sin(radians)
    return Point(
        x_nm=int(round(point.x_nm * cos_v - point.y_nm * sin_v)),
        y_nm=int(round(point.x_nm * sin_v + point.y_nm * cos_v)),
    )


def mirror_x(point: Point) -> Point:
    return Point(x_nm=-point.x_nm, y_nm=point.y_nm)
