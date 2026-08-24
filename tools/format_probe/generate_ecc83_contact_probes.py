from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from kicad_expresspcb.expresspcb.plus_format import (
    RRBObject,
    RRBVertex,
    build_rrb_bytes,
    row_from_object,
    serialize_rrb_text,
    settings_for_minimal_rrb,
)
from kicad_expresspcb.expresspcb.plus_writer import close_points, pad_to_rrb, zone_to_rrb
from kicad_expresspcb.ir.geometry import Point, Size
from kicad_expresspcb.kicad.parser import parse_kicad_pcb


PROJECT_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_ROOT = PROJECT_ROOT / "tests" / "fixtures" / "expresspcb_plus_fill_probe"
SOURCE_BOARD = PROJECT_ROOT / "kicad" / "ecc83-pp_v2.kicad_pcb"
MARGIN_NM = 2_000_000


@dataclass(frozen=True, slots=True)
class ExactProbe:
    filename: str
    label: str
    footprint_ref: str
    pad_number: str


EXACT_PROBES = [
    ExactProbe(
        filename="fill_pad_probe_11_ecc83_c1_gnd_round_actual_fill.rrb",
        label="11 ECC83 C1.2 GND ROUND",
        footprint_ref="C1",
        pad_number="2",
    ),
    ExactProbe(
        filename="fill_pad_probe_12_ecc83_p1_gnd_square_actual_fill.rrb",
        label="12 ECC83 P1.1 GND SQUARE",
        footprint_ref="P1",
        pad_number="1",
    ),
]


def main() -> None:
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    board = parse_kicad_pcb(SOURCE_BOARD)
    zone = next(item for item in board.zones if item.layer == "B.Cu" and item.net_name == "GND")
    fill_object = zone_to_rrb(zone, 2).objects[0]
    for probe in EXACT_PROBES:
        footprint = next(item for item in board.footprints if item.reference == probe.footprint_ref)
        pad = next(item for item in footprint.pads if item.number == probe.pad_number)
        pad_objects = pad_to_rrb(pad, footprint, 3).objects
        if len(pad_objects) != 1:
            raise ValueError(f"Could not derive native pad for {probe.footprint_ref}.{probe.pad_number}")
        objects = translate_probe_objects(fill_object, pad_objects[0], probe.label)
        rows = [row_from_object(obj) for obj in objects]
        text = serialize_rrb_text(settings_for_minimal_rrb(), rows)
        target = OUTPUT_ROOT / probe.filename
        target.write_bytes(build_rrb_bytes(text))
        print(target)


def translate_probe_objects(fill_object: RRBObject, pad_object: RRBObject, label: str) -> list[RRBObject]:
    fill_vertices = close_points([vertex.point for vertex in fill_object.vertices])
    pad_points = [pad_object.position]
    if pad_object.position is None or pad_object.size is None:
        raise ValueError("Pad probe requires native pad position and size")
    pad_points.extend(
        [
            Point(x_nm=pad_object.position.x_nm - pad_object.size.width_nm // 2, y_nm=pad_object.position.y_nm - pad_object.size.height_nm // 2),
            Point(x_nm=pad_object.position.x_nm + pad_object.size.width_nm // 2, y_nm=pad_object.position.y_nm + pad_object.size.height_nm // 2),
        ]
    )
    all_points = fill_vertices + pad_points
    min_x = min(point.x_nm for point in all_points)
    min_y = min(point.y_nm for point in all_points)
    max_x = max(point.x_nm for point in all_points)
    max_y = max(point.y_nm for point in all_points)
    offset_x = MARGIN_NM - min_x
    offset_y = MARGIN_NM - min_y

    translated_fill_vertices = [RRBVertex(point=translate_point(vertex.point, offset_x, offset_y)) for vertex in fill_object.vertices]
    translated_fill = clone_object(
        fill_object,
        object_id="2",
        position=translate_point(fill_object.position, offset_x, offset_y),
        vertices=translated_fill_vertices,
    )
    translated_pad = clone_object(
        pad_object,
        object_id="3",
        position=translate_point(pad_object.position, offset_x, offset_y),
    )

    width_nm = (max_x - min_x) + (2 * MARGIN_NM)
    height_nm = (max_y - min_y) + (2 * MARGIN_NM)
    outline = outline_polygon(width_nm, height_nm)
    title = label_text("ECC83 ACTUAL PAD/FILL PROBE", 4, MARGIN_NM, height_nm - 3_600_000, 1_778_000)
    subtitle = label_text(label, 5, MARGIN_NM, height_nm - 5_800_000, 1_778_000)
    return [outline, translated_fill, translated_pad, title, subtitle]


def outline_polygon(width_nm: int, height_nm: int) -> RRBObject:
    points = [
        Point(x_nm=0, y_nm=0),
        Point(x_nm=width_nm, y_nm=0),
        Point(x_nm=width_nm, y_nm=height_nm),
        Point(x_nm=0, y_nm=height_nm),
    ]
    return RRBObject(
        object_type="Polygon",
        style="Outline",
        layer="BoardEdge",
        additional_layers="",
        object_id="1",
        group_id="",
        start_id="",
        end_id="",
        position=points[0],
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
        vertices=[RRBVertex(point=point) for point in points],
    )


def label_text(text: str, object_id: int, x_nm: int, y_nm: int, font_height_nm: int) -> RRBObject:
    return RRBObject(
        object_type="Text",
        style="",
        layer="TopSilkscreen",
        additional_layers="",
        object_id=str(object_id),
        group_id="",
        start_id="",
        end_id="",
        position=Point(x_nm=x_nm, y_nm=y_nm),
        size=Size(width_nm=font_height_nm, height_nm=font_height_nm),
        thickness_nm=254_000,
        angle_deg=None,
        sweep_angle_deg=None,
        clearance_nm=None,
        text=text,
        font_name="Classic",
        font_height_nm=font_height_nm,
        hole_diameter_nm=None,
        data="",
    )


def translate_point(point: Point | None, offset_x: int, offset_y: int) -> Point | None:
    if point is None:
        return None
    return Point(x_nm=point.x_nm + offset_x, y_nm=point.y_nm + offset_y)


def clone_object(
    source: RRBObject,
    *,
    object_id: str,
    position: Point | None,
    vertices: list[RRBVertex] | None = None,
) -> RRBObject:
    return RRBObject(
        object_type=source.object_type,
        style=source.style,
        layer=source.layer,
        additional_layers=source.additional_layers,
        object_id=object_id,
        group_id="",
        start_id="",
        end_id="",
        position=position,
        size=source.size,
        thickness_nm=source.thickness_nm,
        angle_deg=source.angle_deg,
        sweep_angle_deg=source.sweep_angle_deg,
        clearance_nm=source.clearance_nm,
        text=source.text,
        font_name=source.font_name,
        font_height_nm=source.font_height_nm,
        hole_diameter_nm=source.hole_diameter_nm,
        data="",
        vertices=list(vertices or source.vertices),
    )


if __name__ == "__main__":
    main()
