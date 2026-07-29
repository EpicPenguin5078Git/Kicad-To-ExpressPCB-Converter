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
from kicad_expresspcb.ir.geometry import Point, Size


INCH_TO_NM = 25_400_000


PROJECT_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_ROOT = PROJECT_ROOT / "tests" / "fixtures" / "expresspcb_plus_fill_probe"


@dataclass(frozen=True, slots=True)
class ProbeVariant:
    filename: str
    label: str
    fill_type: str
    pad_style: str
    pad_layer: str
    top_square_overlay: bool = False


VARIANTS = [
    ProbeVariant(
        filename="fill_pad_probe_01_bottom_polygon_round_all_layers.rrb",
        label="01 POLY ROUND TH ALL",
        fill_type="polygon",
        pad_style="",
        pad_layer="",
    ),
    ProbeVariant(
        filename="fill_pad_probe_02_bottom_polygon_square_all_layers.rrb",
        label="02 POLY SQUARE TH ALL",
        fill_type="polygon",
        pad_style="SquareWithHole",
        pad_layer="",
    ),
    ProbeVariant(
        filename="fill_pad_probe_03_bottom_polygon_round_bottom_only.rrb",
        label="03 POLY ROUND BOT",
        fill_type="polygon",
        pad_style="Elliptical",
        pad_layer="BottomCopper",
    ),
    ProbeVariant(
        filename="fill_pad_probe_04_bottom_rectangle_round_all_layers.rrb",
        label="04 RECT ROUND TH ALL",
        fill_type="rectangle",
        pad_style="",
        pad_layer="",
    ),
    ProbeVariant(
        filename="fill_pad_probe_05_bottom_rectangle_square_all_layers.rrb",
        label="05 RECT SQUARE TH ALL",
        fill_type="rectangle",
        pad_style="SquareWithHole",
        pad_layer="",
    ),
    ProbeVariant(
        filename="fill_pad_probe_06_bottom_rectangle_round_bottom_only.rrb",
        label="06 RECT ROUND BOT",
        fill_type="rectangle",
        pad_style="Elliptical",
        pad_layer="BottomCopper",
    ),
    ProbeVariant(
        filename="fill_pad_probe_07_bottom_polygon_round_all_layers_top_square.rrb",
        label="07 POLY ROUND TH + TOP SQ",
        fill_type="polygon",
        pad_style="",
        pad_layer="",
        top_square_overlay=True,
    ),
    ProbeVariant(
        filename="fill_pad_probe_08_bottom_polygon_square_all_layers_top_square.rrb",
        label="08 POLY SQUARE TH + TOP SQ",
        fill_type="polygon",
        pad_style="SquareWithHole",
        pad_layer="",
        top_square_overlay=True,
    ),
    ProbeVariant(
        filename="fill_pad_probe_09_bottom_rectangle_round_all_layers_top_square.rrb",
        label="09 RECT ROUND TH + TOP SQ",
        fill_type="rectangle",
        pad_style="",
        pad_layer="",
        top_square_overlay=True,
    ),
    ProbeVariant(
        filename="fill_pad_probe_10_bottom_rectangle_square_all_layers_top_square.rrb",
        label="10 RECT SQUARE TH + TOP SQ",
        fill_type="rectangle",
        pad_style="SquareWithHole",
        pad_layer="",
        top_square_overlay=True,
    ),
]


def main() -> None:
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    for variant in VARIANTS:
        target = OUTPUT_ROOT / variant.filename
        objects = build_probe_objects(variant)
        rows = [row_from_object(obj) for obj in objects]
        text = serialize_rrb_text(settings_for_minimal_rrb(), rows)
        target.write_bytes(build_rrb_bytes(text))
        print(target)


def build_probe_objects(variant: ProbeVariant) -> list[RRBObject]:
    objects = [
        board_outline_polygon(),
        bottom_fill_object(variant.fill_type),
        through_hole_pad(variant.pad_style, variant.pad_layer),
    ]
    next_object_id = 4
    if variant.top_square_overlay:
        objects.append(top_square_overlay(next_object_id))
        next_object_id += 1
    objects.append(label_text("FILL/PAD CONNECTIVITY PROBE", next_object_id, 0.22, 1.90, 0.07))
    objects.append(label_text(variant.label, next_object_id + 1, 0.22, 1.78, 0.07))
    return objects


def board_outline_polygon() -> RRBObject:
    vertices = [
        vertex(0.0, 0.0),
        vertex(2.0, 0.0),
        vertex(2.0, 2.0),
        vertex(0.0, 2.0),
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


def bottom_fill_object(fill_type: str) -> RRBObject:
    if fill_type == "rectangle":
        return RRBObject(
            object_type="Rectangle",
            style="FillClearance",
            layer="BottomCopper",
            additional_layers="",
            object_id="2",
            group_id="",
            start_id="",
            end_id="",
            position=point(0.15, 0.15),
            size=size(1.70, 1.70),
            thickness_nm=None,
            angle_deg=None,
            sweep_angle_deg=None,
            clearance_nm=None,
            text="",
            font_name="",
            font_height_nm=None,
            hole_diameter_nm=None,
            data="",
        )
    vertices = [
        vertex(0.15, 0.15),
        vertex(1.85, 0.15),
        vertex(1.85, 1.85),
        vertex(0.15, 1.85),
    ]
    return RRBObject(
        object_type="Polygon",
        style="FillClearance",
        layer="BottomCopper",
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
    )


def through_hole_pad(style: str, layer: str) -> RRBObject:
    return RRBObject(
        object_type="Pad",
        style=style,
        layer=layer,
        additional_layers="",
        object_id="3",
        group_id="",
        start_id="",
        end_id="",
        position=point(1.0, 1.0),
        size=size(0.14, 0.14),
        thickness_nm=None,
        angle_deg=None,
        sweep_angle_deg=None,
        clearance_nm=None,
        text="",
        font_name="",
        font_height_nm=None,
        hole_diameter_nm=to_nm(0.06),
        data="",
    )


def top_square_overlay(object_id: int) -> RRBObject:
    return RRBObject(
        object_type="Rectangle",
        style="",
        layer="TopCopper",
        additional_layers="",
        object_id=str(object_id),
        group_id="",
        start_id="",
        end_id="",
        position=point(0.92, 0.92),
        size=size(0.16, 0.16),
        thickness_nm=None,
        angle_deg=None,
        sweep_angle_deg=None,
        clearance_nm=None,
        text="",
        font_name="",
        font_height_nm=None,
        hole_diameter_nm=None,
        data="",
    )


def label_text(text: str, object_id: int, x_in: float, y_in: float, height_in: float) -> RRBObject:
    font_height_nm = to_nm(height_in)
    label_size = Size(width_nm=font_height_nm, height_nm=font_height_nm)
    return RRBObject(
        object_type="Text",
        style="",
        layer="TopSilkscreen",
        additional_layers="",
        object_id=str(object_id),
        group_id="",
        start_id="",
        end_id="",
        position=point(x_in, y_in),
        size=label_size,
        thickness_nm=to_nm(0.01),
        angle_deg=None,
        sweep_angle_deg=None,
        clearance_nm=None,
        text=text,
        font_name="Classic",
        font_height_nm=font_height_nm,
        hole_diameter_nm=None,
        data="",
    )


def point(x_in: float, y_in: float) -> Point:
    return Point(x_nm=to_nm(x_in), y_nm=to_nm(y_in))


def size(width_in: float, height_in: float) -> Size:
    return Size(width_nm=to_nm(width_in), height_nm=to_nm(height_in))


def vertex(x_in: float, y_in: float) -> RRBVertex:
    return RRBVertex(point=point(x_in, y_in))


def to_nm(value_in: float) -> int:
    return int(round(value_in * INCH_TO_NM))


if __name__ == "__main__":
    main()
