from __future__ import annotations

from pathlib import Path
import argparse

from kicad_expresspcb.expresspcb.plus_format import (
    RRBObject,
    RRBVertex,
    build_rrb_bytes,
    row_from_object,
    serialize_rrb_text,
    settings_for_minimal_rrb,
)
from kicad_expresspcb.expresspcb.plus_writer import pad_to_rrb
from kicad_expresspcb.ir.geometry import Point, Size
from kicad_expresspcb.ir.objects import Footprint, Pad, SourceContext
from kicad_expresspcb.kicad.parser import parse_kicad_pcb


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SOURCE_BOARD = PROJECT_ROOT / "tests" / "fixtures" / "kicad_corpus" / "02_stickhub_smd_dense.kicad_pcb"
OUTPUT_PATH = PROJECT_ROOT / "validation_custom_pads" / "jp1_custom_pad_probe.rrb"
MARGIN_NM = 3_000_000


def main() -> None:
    args = parse_args()
    if args.synthetic_strokes:
        footprint, pads = synthetic_stroke_pad()
    elif args.synthetic_outlines:
        footprint, pads = synthetic_outline_pads()
    else:
        board = parse_kicad_pcb(args.source)
        footprint = next(item for item in board.footprints if item.reference == args.reference)
        pads = footprint.pads
    native_pads: list[RRBObject] = []
    next_id = 2
    for pad in pads:
        decision = pad_to_rrb(pad, footprint, next_id)
        if not decision.objects:
            raise ValueError(f"Could not derive native objects for {footprint.reference}.{pad.number}")
        native_pads.extend(decision.objects)
        next_id += len(decision.objects)

    translated = translate_objects(native_pads)
    max_y = max(vertex.point.y_nm for item in translated for vertex in item.vertices) + (2 * MARGIN_NM)
    max_x = max(vertex.point.x_nm for item in translated for vertex in item.vertices) + (2 * MARGIN_NM)
    outline = outline_polygon(max_x, max_y)
    label = label_text(f"{footprint.reference} CUSTOM PAD PROBE", next_id, MARGIN_NM, max_y - 2_000_000)
    rows = [row_from_object(item) for item in [outline, *translated, label]]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(build_rrb_bytes(serialize_rrb_text(settings_for_minimal_rrb(), rows)))
    print(args.output)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate an isolated ExpressPCB custom-pad visual probe.")
    parser.add_argument("--source", type=Path, default=SOURCE_BOARD, help="Source KiCad PCB file.")
    parser.add_argument("--reference", default="JP1", help="Footprint reference containing the custom pads.")
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH, help="Output .rrb file.")
    parser.add_argument(
        "--synthetic-strokes",
        action="store_true",
        help="Generate a custom-pad probe with filled rectangles plus stroked lines and arcs.",
    )
    parser.add_argument(
        "--synthetic-outlines",
        action="store_true",
        help="Generate round-rectangle and chamfered SMD pad outline probes.",
    )
    return parser.parse_args()


def synthetic_stroke_pad() -> tuple[Footprint, list[Pad]]:
    footprint = Footprint(
        id="ARC_LINE-id",
        library_link="Probe:CustomPad",
        reference="ARC_LINE",
        value="ARC_LINE",
        position=Point(x_nm=0, y_nm=0),
        rotation_deg=0.0,
        layer="B.Cu",
        source=SourceContext(kind="footprint"),
    )
    pad = Pad(
        id="arc-line-custom-pad",
        number="1",
        kind="connect",
        shape="custom",
        position=Point(x_nm=10_000_000, y_nm=10_000_000),
        size=Size(width_nm=4_000_000, height_nm=4_000_000),
        drill_nm=None,
        drill_slot_nm=None,
        rotation_deg=0.0,
        layers=["B.Cu", "B.Mask"],
        net_name=None,
        source=SourceContext(
            kind="pad",
            raw=[
                "pad", "1", "connect", "custom", ["options", ["anchor", "circle"]],
                ["primitives",
                    ["gr_rect", ["start", "-1", "-1"], ["end", "1", "1"], ["width", "0"], ["fill", "yes"]],
                    ["gr_line", ["start", "-3", "0"], ["end", "3", "0"], ["width", "0.35"]],
                    ["gr_arc", ["start", "0", "-3"], ["mid", "3", "0"], ["end", "0", "3"], ["width", "0.35"]],
                ],
            ],
        ),
    )
    return footprint, [pad]


def synthetic_outline_pads() -> tuple[Footprint, list[Pad]]:
    footprint = Footprint(
        id="PAD_SHAPES-id",
        library_link="Probe:PadShapes",
        reference="PAD_SHAPES",
        value="PAD_SHAPES",
        position=Point(x_nm=0, y_nm=0),
        rotation_deg=0.0,
        layer="F.Cu",
        source=SourceContext(kind="footprint"),
    )
    common = {"kind": "smd", "shape": "roundrect", "drill_nm": None, "drill_slot_nm": None, "rotation_deg": 0.0, "layers": ["F.Cu", "F.Mask"], "net_name": None}
    rounded = Pad(
        id="rounded-pad", number="1", position=Point(x_nm=10_000_000, y_nm=10_000_000), size=Size(width_nm=6_000_000, height_nm=3_000_000),
        source=SourceContext(kind="pad", raw=["pad", "1", "smd", "roundrect", ["roundrect_rratio", "0.25"]]), **common,
    )
    chamfered = Pad(
        id="chamfered-pad", number="2", position=Point(x_nm=22_000_000, y_nm=10_000_000), size=Size(width_nm=6_000_000, height_nm=3_000_000),
        source=SourceContext(kind="pad", raw=["pad", "2", "smd", "roundrect", ["roundrect_rratio", "0"], ["chamfer_ratio", "0.35"], ["chamfer", "top_left", "bottom_right"]]), **common,
    )
    return footprint, [rounded, chamfered]


def translate_objects(objects: list[RRBObject]) -> list[RRBObject]:
    all_points = [point for item in objects for point in object_extent_points(item)]
    min_x = min(point.x_nm for point in all_points)
    min_y = min(point.y_nm for point in all_points)
    offset_x = MARGIN_NM - min_x
    offset_y = MARGIN_NM - min_y
    translated: list[RRBObject] = []
    for item in objects:
        vertices = [
            RRBVertex(point=Point(x_nm=vertex.point.x_nm + offset_x, y_nm=vertex.point.y_nm + offset_y))
            for vertex in item.vertices
        ]
        position = (
            vertices[0].point
            if vertices
            else Point(x_nm=item.position.x_nm + offset_x, y_nm=item.position.y_nm + offset_y)
        )
        translated.append(
            RRBObject(
                object_type=item.object_type,
                style=item.style,
                layer=item.layer,
                additional_layers=item.additional_layers,
                object_id=item.object_id,
                group_id="",
                start_id="",
                end_id="",
                position=position,
                size=item.size,
                thickness_nm=item.thickness_nm,
                angle_deg=item.angle_deg,
                sweep_angle_deg=item.sweep_angle_deg,
                clearance_nm=item.clearance_nm,
                text=item.text,
                font_name=item.font_name,
                font_height_nm=item.font_height_nm,
                hole_diameter_nm=item.hole_diameter_nm,
                data="",
                vertices=vertices,
            )
        )
    return translated


def object_extent_points(item: RRBObject) -> list[Point]:
    if item.vertices:
        return [vertex.point for vertex in item.vertices]
    if item.position is None:
        return []
    if item.size is None:
        return [item.position]
    return [
        Point(x_nm=item.position.x_nm - item.size.width_nm // 2, y_nm=item.position.y_nm - item.size.height_nm // 2),
        Point(x_nm=item.position.x_nm + item.size.width_nm // 2, y_nm=item.position.y_nm + item.size.height_nm // 2),
    ]


def outline_polygon(width_nm: int, height_nm: int) -> RRBObject:
    points = [
        Point(x_nm=0, y_nm=0),
        Point(x_nm=width_nm, y_nm=0),
        Point(x_nm=width_nm, y_nm=height_nm),
        Point(x_nm=0, y_nm=height_nm),
    ]
    return RRBObject(
        object_type="Polygon", style="Outline", layer="BoardEdge", additional_layers="", object_id="1", group_id="", start_id="", end_id="",
        position=points[0], size=None, thickness_nm=None, angle_deg=None, sweep_angle_deg=None, clearance_nm=None,
        text="", font_name="", font_height_nm=None, hole_diameter_nm=None, data="", vertices=[RRBVertex(point=point) for point in points],
    )


def label_text(text: str, object_id: int, x_nm: int, y_nm: int) -> RRBObject:
    font_height_nm = 1_500_000
    return RRBObject(
        object_type="Text", style="", layer="TopSilkscreen", additional_layers="", object_id=str(object_id), group_id="", start_id="", end_id="",
        position=Point(x_nm=x_nm, y_nm=y_nm), size=Size(width_nm=font_height_nm, height_nm=font_height_nm), thickness_nm=200_000,
        angle_deg=None, sweep_angle_deg=None, clearance_nm=None, text=text, font_name="Classic", font_height_nm=font_height_nm,
        hole_diameter_nm=None, data="",
    )


if __name__ == "__main__":
    main()
