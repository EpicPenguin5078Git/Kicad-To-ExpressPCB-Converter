from __future__ import annotations

from pathlib import Path

from kicad_expresspcb.expresspcb.plus_format import (
    RRBObject,
    RRBVertex,
    build_rrb_bytes,
    row_from_object,
    serialize_rrb_text,
    settings_for_minimal_rrb,
)
from kicad_expresspcb.ir.geometry import Point, Size


INCH_TO_NM = 25_400_000
PROJECT_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_ROOT = PROJECT_ROOT / "tests" / "fixtures" / "expresspcb_plus_fill_probe"


def main() -> None:
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    write_probe("silkscreen_fill_probe_01_rectangle.rrb", rectangle_probe_objects())
    write_probe("silkscreen_fill_probe_02_triangle.rrb", triangle_probe_objects())


def write_probe(filename: str, objects: list[RRBObject]) -> None:
    target = OUTPUT_ROOT / filename
    rows = [row_from_object(item) for item in objects]
    target.write_bytes(build_rrb_bytes(serialize_rrb_text(settings_for_minimal_rrb(), rows)))
    print(target)


def rectangle_probe_objects() -> list[RRBObject]:
    return [
        board_outline(),
        RRBObject(
            object_type="Rectangle",
            style="",
            layer="TopSilkscreen",
            additional_layers="",
            object_id="2",
            group_id="",
            start_id="",
            end_id="",
            position=point(0.35, 0.35),
            size=size(2.30, 1.10),
            thickness_nm=None,
            angle_deg=None,
            sweep_angle_deg=None,
            clearance_nm=None,
            text="",
            font_name="",
            font_height_nm=None,
            hole_diameter_nm=None,
            data="",
        ),
        label("01 TOP SILK RECTANGLE", "3"),
    ]


def triangle_probe_objects() -> list[RRBObject]:
    vertices = [vertex(0.40, 1.45), vertex(1.50, 0.35), vertex(2.60, 1.45)]
    return [
        board_outline(),
        RRBObject(
            object_type="Polygon",
            style="",
            layer="TopSilkscreen",
            additional_layers="",
            object_id="2",
            group_id="",
            start_id="",
            end_id="",
            position=vertices[0].point,
            size=None,
            thickness_nm=None,
            angle_deg=None,
            sweep_angle_deg=None,
            clearance_nm=None,
            text="",
            font_name="",
            font_height_nm=None,
            hole_diameter_nm=None,
            data="",
            vertices=vertices,
        ),
        label("02 TOP SILK TRIANGLE", "3"),
    ]


def board_outline() -> RRBObject:
    vertices = [vertex(0.0, 0.0), vertex(3.0, 0.0), vertex(3.0, 2.0), vertex(0.0, 2.0)]
    return RRBObject(
        object_type="Polygon",
        style="Outline",
        layer="BoardEdge",
        additional_layers="",
        object_id="1",
        group_id="",
        start_id="",
        end_id="",
        position=vertices[0].point,
        size=None,
        thickness_nm=None,
        angle_deg=None,
        sweep_angle_deg=None,
        clearance_nm=None,
        text="",
        font_name="",
        font_height_nm=None,
        hole_diameter_nm=None,
        data="",
        vertices=vertices,
    )


def label(text: str, object_id: str) -> RRBObject:
    text_size = size(0.09, 0.09)
    return RRBObject(
        object_type="Text",
        style="",
        layer="TopSilkscreen",
        additional_layers="",
        object_id=object_id,
        group_id="",
        start_id="",
        end_id="",
        position=point(0.35, 1.70),
        size=text_size,
        thickness_nm=None,
        angle_deg=None,
        sweep_angle_deg=None,
        clearance_nm=None,
        text=text,
        font_name="Classic",
        font_height_nm=text_size.height_nm,
        hole_diameter_nm=None,
        data="",
    )


def point(x_in: float, y_in: float) -> Point:
    return Point(x_nm=round(x_in * INCH_TO_NM), y_nm=round(y_in * INCH_TO_NM))


def size(width_in: float, height_in: float) -> Size:
    return Size(width_nm=round(width_in * INCH_TO_NM), height_nm=round(height_in * INCH_TO_NM))


def vertex(x_in: float, y_in: float) -> RRBVertex:
    return RRBVertex(point=point(x_in, y_in))


if __name__ == "__main__":
    main()
