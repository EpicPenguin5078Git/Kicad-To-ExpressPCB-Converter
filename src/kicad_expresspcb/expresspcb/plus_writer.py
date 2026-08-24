from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

from kicad_expresspcb.diagnostics import Severity, diagnostic
from kicad_expresspcb.expresspcb.base import WriteResult, WriterOptions
from kicad_expresspcb.expresspcb.plus_format import (
    RRBObject,
    RRBVertex,
    build_rrb_bytes,
    parse_rrb_row,
    read_rrb,
    row_from_object,
    serialize_rrb_text,
    settings_for_minimal_rrb,
)
from kicad_expresspcb.ir.board import Board
from kicad_expresspcb.ir.geometry import Point, Size
from kicad_expresspcb.ir.objects import BoardText, Footprint, GraphicPrimitive, Pad, Track, Via, Zone


@dataclass(slots=True)
class NativeBuild:
    rows: list[dict[str, str]]
    diagnostics: list
    counts: dict[str, int]


@dataclass(slots=True)
class PadNativeDecision:
    objects: list[RRBObject]
    diagnostics: list
    native_pad_count: int = 0


@dataclass(slots=True)
class TextNativeDecision:
    object: RRBObject | None
    diagnostics: list


@dataclass(slots=True)
class GraphicNativeDecision:
    objects: list[RRBObject]
    diagnostics: list


@dataclass(slots=True)
class ZoneNativeDecision:
    objects: list[RRBObject]
    diagnostics: list


@dataclass(slots=True)
class FilledPolygonBuild:
    objects: list[RRBObject]
    solid_rectangles: int
    solid_polygons: int
    keepout_rectangles: int
    keepout_polygons: int
    direct_rectangles: int
    direct_polygons: int
    rasterized_rectangles: int


@dataclass(slots=True)
class FilledContour:
    points: list[Point]
    is_keepout: bool


STRICT_NATIVE_ERROR_CODES = {
    "KXP711_PAD_NOT_NATIVE",
    "KXP712_TEXT_NOT_NATIVE",
    "KXP713_GRAPHIC_NOT_NATIVE",
    "KXP736_NPTH_OMITTED",
    "KXP737_SLOT_DRILL_APPROXIMATED",
}


class ExpressPCBPlusWriter:
    def write(self, board: Board, output_path: Path, options: WriterOptions) -> WriteResult:
        if not options.experimental_native_output:
            raise ValueError("Native ExpressPCB Plus output is unverified. Use fallback output or pass --experimental-native-output.")

        target_path = resolve_output_path(board, output_path)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        build = build_native_rows(board, options)
        settings = settings_for_minimal_rrb(application_version=options.target_version or "3.0.5")
        text = serialize_rrb_text(settings, build.rows)
        target_path.write_bytes(build_rrb_bytes(text))

        reparsed = read_rrb(target_path)
        diagnostics = list(build.diagnostics)
        if not build.rows:
            diagnostics.append(
                diagnostic(
                    "KXP704_PLUS_NATIVE_OUTPUT_EMPTY",
                    Severity.WARNING,
                    "Experimental ExpressPCB Plus output contained no native rows because the source board had no supported native primitives.",
                )
            )
        diagnostics.append(
            diagnostic(
                "KXP701_EXPERIMENTAL_PLUS_NATIVE_OUTPUT",
                Severity.WARNING,
                "ExpressPCB Plus native output is experimental and only covers verified primitive families.",
            )
        )
        diagnostics.append(
            diagnostic(
                "KXP702_PLUS_NATIVE_ROUNDTRIP_OK",
                Severity.INFO,
                "Generated .rrb file re-parsed successfully through the local ExpressPCB Plus reader.",
                row_count=len(reparsed.objects),
            )
        )
        if options.strict and any(item.severity == Severity.ERROR for item in diagnostics):
            diagnostics.append(
                diagnostic(
                    "KXP703_STRICT_NATIVE_LIMITS",
                    Severity.ERROR,
                    "Strict mode detected unsupported KiCad features for the experimental ExpressPCB Plus writer.",
                )
            )

        manifest = {
            "experimental": True,
            "target": "expresspcb-plus",
            "path": str(target_path),
            "native_family_counts": build.counts,
            "roundtrip_row_count": len(reparsed.objects),
            "include_fabrication_text": options.include_fabrication_text,
            "zone_fill_mode": "safe_preserve_kicad_filled_geometry",
            "zone_fill_mode_description": (
                "KiCad zone filled polygons are emitted as explicit copper geometry so imported thermal reliefs "
                "and clearances match the KiCad-filled result instead of being re-solved as live ExpressPCB pours."
            ),
            "zone_analysis": summarize_zone_contacts(board),
        }
        return WriteResult(
            output_path=target_path,
            artifacts=[target_path],
            diagnostics=diagnostics,
            manifest=manifest,
        )


def build_native_rows(board: Board, options: WriterOptions) -> NativeBuild:
    diagnostics = []
    rows: list[dict[str, str]] = []
    next_id = 1
    counts = {"Polygon": 0, "Pad": 0, "Trace": 0, "Point": 0, "Text": 0, "Line": 0, "Rectangle": 0, "Group": 0}

    outline_vertices = extract_outline_vertices(board, diagnostics)
    if outline_vertices:
        rows.append(
            row_from_object(
                RRBObject(
                    object_type="Polygon",
                    style="Outline",
                    layer="BoardEdge",
                    additional_layers="",
                    object_id=str(next_id),
                    group_id="",
                    start_id="",
                    end_id="",
                    position=outline_vertices[0].point,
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
                    vertices=outline_vertices,
                )
            )
        )
        next_id += 1
        counts["Polygon"] += 1
    else:
        diagnostics.append(
            diagnostic(
                "KXP710_OUTLINE_NOT_NATIVE",
                Severity.WARNING,
                "Experimental ExpressPCB Plus output did not emit a native board outline because no verified polygon could be derived.",
            )
        )

    for via in sorted(board.vias, key=lambda item: (item.position.x_nm, item.position.y_nm, item.id)):
        rows.append(row_from_object(via_to_rrb(via, next_id)))
        next_id += 1
        counts["Pad"] += 1

    for footprint in sorted(board.footprints, key=lambda item: (item.reference or item.id, item.id)):
        footprint_objects: list[RRBObject] = []
        footprint_pad_count = 0
        for pad in sorted(footprint.pads, key=lambda item: item.id):
            pad_decision = pad_to_rrb(pad, footprint, next_id)
            diagnostics.extend(apply_strict_native_severity(pad_decision.diagnostics, options.strict))
            native_pads = pad_decision.objects
            if not native_pads:
                continue
            footprint_objects.extend(native_pads)
            next_id += len(native_pads)
            footprint_pad_count += pad_decision.native_pad_count
        for text in sorted(footprint.texts, key=lambda item: item.id):
            text_decision = text_to_rrb(text, footprint, next_id, options)
            diagnostics.extend(apply_strict_native_severity(text_decision.diagnostics, options.strict))
            native_text = text_decision.object
            if native_text is None:
                continue
            footprint_objects.append(native_text)
            next_id += 1
        for graphic in sorted(footprint.graphics, key=lambda item: item.id):
            graphic_decision = graphic_to_rrb_objects(graphic, next_id, footprint)
            diagnostics.extend(apply_strict_native_severity(graphic_decision.diagnostics, options.strict))
            native_graphics = graphic_decision.objects
            if not native_graphics:
                continue
            footprint_objects.extend(native_graphics)
            next_id += len(native_graphics)
        if should_group_footprint_native_objects(footprint, footprint_objects, footprint_pad_count):
            group_id = str(next_id)
            rows.append(row_from_object(group_rrb_object(group_id)))
            counts["Group"] += 1
            next_id += 1
            for native_object in footprint_objects:
                native_object.group_id = group_id
        for native_object in footprint_objects:
            rows.append(row_from_object(native_object))
            counts[native_object.object_type] = counts.get(native_object.object_type, 0) + 1

    for graphic in sorted(board.graphics, key=lambda item: item.id):
        if graphic.layer == "Edge.Cuts":
            continue
        graphic_decision = graphic_to_rrb_objects(graphic, next_id, options=options)
        diagnostics.extend(apply_strict_native_severity(graphic_decision.diagnostics, options.strict))
        native_graphics = graphic_decision.objects
        if not native_graphics:
            continue
        for native_graphic in native_graphics:
            rows.append(row_from_object(native_graphic))
            counts[native_graphic.object_type] = counts.get(native_graphic.object_type, 0) + 1
        next_id += len(native_graphics)

    for zone in sorted(board.zones, key=lambda item: (item.layer, item.net_name or "", item.id)):
        zone_decision = zone_to_rrb(zone, next_id)
        diagnostics.extend(apply_strict_native_severity(zone_decision.diagnostics, options.strict))
        native_zones = zone_decision.objects
        if not native_zones:
            continue
        for native_zone in native_zones:
            rows.append(row_from_object(native_zone))
            counts[native_zone.object_type] = counts.get(native_zone.object_type, 0) + 1
        next_id += len(native_zones)

    for track in sorted(board.tracks, key=lambda item: (item.layer, item.net_name or "", item.id)):
        native_rows = track_to_rrb_rows(track, next_id)
        if not native_rows:
            diagnostics.append(
                diagnostic(
                    "KXP714_TRACK_NOT_NATIVE",
                    Severity.ERROR if options.strict else Severity.WARNING,
                    "Skipped a track in experimental ExpressPCB Plus output because its layer or geometry is not yet verified.",
                    track_id=track.id,
                    kind=track.kind,
                    layer=track.layer,
                )
            )
            continue
        for native_row in native_rows:
            rows.append(row_from_object(native_row))
            counts[native_row.object_type] = counts.get(native_row.object_type, 0) + 1
        next_id += len(native_rows)

    diagnostics.extend(zone_contact_diagnostics(board))

    return NativeBuild(rows=rows, diagnostics=diagnostics, counts=counts)


def resolve_output_path(board: Board, output_path: Path) -> Path:
    if output_path.suffix.lower() == ".rrb":
        return output_path
    if output_path.suffix == "":
        return output_path / f"{board.source_path.stem}.rrb"
    return output_path.with_suffix(".rrb")


def group_rrb_object(object_id: str, *, parent_group_id: str = "", angle_deg: float | None = None) -> RRBObject:
    return RRBObject(
        object_type="Group",
        style="",
        layer="",
        additional_layers="",
        object_id=object_id,
        group_id=parent_group_id,
        start_id="",
        end_id="",
        position=None,
        size=None,
        thickness_nm=None,
        angle_deg=angle_deg,
        sweep_angle_deg=None,
        clearance_nm=None,
        text="",
        font_name="",
        font_height_nm=None,
        hole_diameter_nm=None,
        data="",
    )


def should_group_footprint_native_objects(footprint: Footprint, native_objects: list[RRBObject], native_pad_count: int) -> bool:
    if native_pad_count <= 0:
        return False
    if len(native_objects) < 2:
        return False
    return any(item.object_type in {"Line", "Text", "Polygon", "Rectangle"} for item in native_objects) or native_pad_count >= 2


def extract_outline_vertices(board: Board, diagnostics: list) -> list[RRBVertex]:
    edge_graphics = [graphic for graphic in board.graphics if graphic.layer == "Edge.Cuts"]
    poly_like = [graphic for graphic in edge_graphics if graphic.kind in {"gr_poly", "gr_rect"}]
    if poly_like:
        graphic = sorted(poly_like, key=lambda item: item.id)[0]
        points = normalize_graphic_points(graphic)
        if points:
            return [RRBVertex(point=point) for point in close_points(points)]
    segments = [graphic for graphic in edge_graphics if graphic.kind in {"gr_line", "gr_arc"} and len(graphic.points) >= 2]
    unsupported = [graphic for graphic in edge_graphics if graphic.kind not in {"gr_poly", "gr_rect", "gr_line", "gr_arc"}]
    for graphic in unsupported:
        diagnostics.append(
            diagnostic(
                "KXP715_EDGE_GRAPHIC_UNSUPPORTED",
                Severity.WARNING,
                "Skipped an unsupported Edge.Cuts primitive while deriving the experimental Plus outline polygon.",
                graphic_id=graphic.id,
                kind=graphic.kind,
            )
        )
    if not segments:
        return []
    stitched = stitch_line_segments(segments)
    if stitched is None:
        diagnostics.append(
            diagnostic(
                "KXP716_OUTLINE_STITCH_FAILED",
                Severity.WARNING,
                "Could not stitch Edge.Cuts line segments into a single closed outline for experimental Plus output.",
            )
        )
        return []
    return [RRBVertex(point=point) for point in stitched]


def normalize_graphic_points(graphic: GraphicPrimitive) -> list[Point]:
    if graphic.kind in {"gr_rect", "fp_rect"} and len(graphic.points) >= 2:
        start, end = graphic.points[0], graphic.points[-1]
        return [
            start,
            Point(x_nm=end.x_nm, y_nm=start.y_nm),
            end,
            Point(x_nm=start.x_nm, y_nm=end.y_nm),
        ]
    return list(graphic.points)


def close_points(points: list[Point]) -> list[Point]:
    if not points:
        return points
    if points[0].x_nm == points[-1].x_nm and points[0].y_nm == points[-1].y_nm:
        return points
    return points + [points[0]]


def stitch_line_segments(segments: list[GraphicPrimitive]) -> list[Point] | None:
    remaining = [path for graphic in sorted(segments, key=lambda item: item.id) for path in [edge_path_points(graphic)] if path]
    if not remaining:
        return None
    path = list(remaining.pop(0))
    while remaining:
        extended = False
        for index, segment_path in enumerate(remaining):
            if same_point(path[-1], segment_path[0]):
                path.extend(segment_path[1:])
                remaining.pop(index)
                extended = True
                break
            if same_point(path[-1], segment_path[-1]):
                path.extend(reversed(segment_path[:-1]))
                remaining.pop(index)
                extended = True
                break
        if not extended:
            return None
    return close_points(path) if same_point(path[0], path[-1]) or path else None


def edge_path_points(graphic: GraphicPrimitive) -> list[Point] | None:
    if graphic.kind == "gr_line" and len(graphic.points) >= 2:
        return [graphic.points[0], graphic.points[-1]]
    if graphic.kind == "gr_arc" and len(graphic.points) >= 3:
        return approximate_arc_points(graphic.points[0], graphic.points[1], graphic.points[2], segments=16)
    return None


def same_point(left: Point, right: Point) -> bool:
    return left.x_nm == right.x_nm and left.y_nm == right.y_nm


def apply_strict_native_severity(items: list, strict: bool) -> list:
    if not strict:
        return items
    for item in items:
        if item.code in STRICT_NATIVE_ERROR_CODES and item.severity == Severity.WARNING:
            item.severity = Severity.ERROR
    return items


def via_to_rrb(via: Via, object_id: int) -> RRBObject:
    return RRBObject(
        object_type="Pad",
        style="Via",
        layer="",
        additional_layers="",
        object_id=str(object_id),
        group_id="",
        start_id="",
        end_id="",
        position=via.position,
        size=Size(width_nm=via.diameter_nm, height_nm=via.diameter_nm),
        thickness_nm=None,
        angle_deg=None,
        sweep_angle_deg=None,
        clearance_nm=None,
        text="",
        font_name="",
        font_height_nm=None,
        hole_diameter_nm=via.drill_nm,
        data="",
    )


def pad_to_rrb(pad: Pad, footprint: Footprint, object_id: int) -> PadNativeDecision:
    if pad.kind == "np_thru_hole":
        return PadNativeDecision(
            objects=[],
            diagnostics=[
                diagnostic(
                    "KXP736_NPTH_OMITTED",
                    Severity.WARNING,
                    "Omitted a non-plated KiCad hole because the verified ExpressPCB Plus Pad encoding is copper-bearing and would incorrectly create a plated pad.",
                    pad_id=pad.id,
                    shape=pad.shape,
                    drill_nm=pad.drill_nm,
                    drill_slot_nm=pad.drill_slot_nm,
                )
            ],
        )
    style = pad_shape_to_plus(pad)
    layer = pad_layer_to_plus(pad)
    if layer is None or style is None:
        if is_paste_only_pad(pad):
            return PadNativeDecision(
                objects=[],
                diagnostics=[
                    diagnostic(
                        "KXP718_PAD_OMITTED_NON_COPPER",
                        Severity.INFO,
                        "Omitted a paste-only KiCad pad from experimental ExpressPCB Plus output because Plus pad primitives are copper-bearing objects.",
                        pad_id=pad.id,
                        shape=pad.shape,
                        layers=pad.layers,
                    )
                ],
            )
        return PadNativeDecision(
            objects=[],
            diagnostics=[
                diagnostic(
                    "KXP711_PAD_NOT_NATIVE",
                    Severity.WARNING,
                    "Skipped a footprint pad in experimental ExpressPCB Plus output because its style or layer mapping is not yet verified.",
                    pad_id=pad.id,
                    shape=pad.shape,
                    layers=pad.layers,
                )
            ],
        )
    custom_primitives = custom_pad_primitives_to_rrb(pad, footprint, object_id, layer)
    if custom_primitives:
        anchor_style = custom_pad_anchor_style(pad) or approximate_custom_pad_style(pad)
        anchor = RRBObject(
            object_type="Pad",
            style=anchor_style,
            layer=layer,
            additional_layers="",
            object_id=str(object_id),
            group_id="",
            start_id="",
            end_id="",
            position=transform_local_point(pad.position, footprint),
            size=pad.size,
            thickness_nm=None,
            angle_deg=combine_rotation(footprint.rotation_deg, pad.rotation_deg),
            sweep_angle_deg=None,
            clearance_nm=None,
            text="",
            font_name="",
            font_height_nm=None,
            hole_diameter_nm=None,
            data="",
        )
        return PadNativeDecision(
            objects=[anchor, *custom_primitives],
            diagnostics=[
                diagnostic(
                    "KXP738_CUSTOM_PAD_POLYGONS_PRESERVED",
                    Severity.INFO,
                    "Mapped a KiCad custom-pad anchor and supported primitives directly to ExpressPCB Plus copper objects.",
                    pad_id=pad.id,
                    primitive_object_count=len(custom_primitives),
                    anchor_style=anchor_style,
                    target_layer=layer,
                )
            ],
            native_pad_count=1,
        )
    shaped_smd_pad = shaped_smd_pad_to_rrb(pad, footprint, object_id, layer)
    if shaped_smd_pad is not None:
        return PadNativeDecision(
            objects=[shaped_smd_pad],
            diagnostics=[
                diagnostic(
                    "KXP740_PAD_OUTLINE_PRESERVED",
                    Severity.INFO,
                    "Mapped a KiCad round-rectangle or chamfered SMD pad to an exact native copper polygon outline.",
                    pad_id=pad.id,
                    shape=pad.shape,
                    target_layer=layer,
                )
            ],
            native_pad_count=1,
        )
    position = transform_local_point(pad.position, footprint)
    native_pad = RRBObject(
        object_type="Pad",
        style=style,
        layer=layer,
        additional_layers="",
        object_id=str(object_id),
        group_id="",
        start_id="",
        end_id="",
        position=position,
        size=pad.size,
        thickness_nm=None,
        angle_deg=combine_rotation(footprint.rotation_deg, pad.rotation_deg),
        sweep_angle_deg=None,
        clearance_nm=None,
        text="",
        font_name="",
        font_height_nm=None,
        hole_diameter_nm=pad.drill_nm,
        data="",
    )
    diagnostics = []
    if pad.drill_slot_nm is not None:
        diagnostics.append(
            diagnostic(
                "KXP737_SLOT_DRILL_APPROXIMATED",
                Severity.WARNING,
                "Approximated a KiCad plated slot as a round ExpressPCB Plus drill. No verified native ExpressPCB Plus slot-hole encoding exists in the current corpus.",
                pad_id=pad.id,
                round_drill_nm=pad.drill_nm,
                source_slot_width_nm=pad.drill_slot_nm.width_nm,
                source_slot_height_nm=pad.drill_slot_nm.height_nm,
            )
        )
    if pad.shape == "custom":
        diagnostics.append(
            diagnostic(
                "KXP719_PAD_SHAPE_APPROXIMATED",
                Severity.WARNING,
                "Approximated a KiCad custom copper pad to a basic ExpressPCB Plus pad shape using its bounding size.",
                pad_id=pad.id,
                source_shape=pad.shape,
                target_style=style,
                layers=pad.layers,
            )
        )
    return PadNativeDecision(objects=[native_pad], diagnostics=diagnostics, native_pad_count=1)


def text_to_rrb(
    text: BoardText,
    footprint: Footprint,
    object_id: int,
    options: WriterOptions | None = None,
) -> TextNativeDecision:
    include_fabrication_text = options.include_fabrication_text if options is not None else False
    layer = text_layer_to_plus(text.layer, include_fabrication_text=include_fabrication_text)
    if layer is None:
        if text.layer in {"F.Fab", "B.Fab"}:
            return TextNativeDecision(
                object=None,
                diagnostics=[
                    diagnostic(
                        "KXP735_TEXT_OMITTED_FAB",
                        Severity.INFO,
                        "Omitted KiCad fabrication-layer text by default; enable fabrication text to include it in the ExpressPCB output.",
                        text_id=text.id,
                        layer=text.layer,
                    )
                ],
            )
        return TextNativeDecision(
            object=None,
            diagnostics=[
                diagnostic(
                    "KXP712_TEXT_NOT_NATIVE",
                    Severity.WARNING,
                    "Skipped a text object in experimental ExpressPCB Plus output because its layer mapping is not yet verified.",
                    text_id=text.id,
                    layer=text.layer,
                )
            ],
        )
    rendered_text = resolve_text_content(text.text, footprint)
    if not rendered_text:
        return TextNativeDecision(object=None, diagnostics=[])
    position = transform_local_point(text.position, footprint)
    angle_deg = approximate_text_angle_for_express(
        text.rotation_deg,
        mirrored=text.mirrored,
    )
    native_text = RRBObject(
        object_type="Text",
        style="",
        layer=layer,
        additional_layers="",
        object_id=str(object_id),
        group_id="",
        start_id="",
        end_id="",
        position=position,
        size=text.size_nm,
        thickness_nm=text.thickness_nm,
        angle_deg=angle_deg,
        sweep_angle_deg=None,
        clearance_nm=None,
        text=rendered_text,
        font_name="Classic",
        font_height_nm=text.size_nm.height_nm if text.size_nm else None,
        hole_diameter_nm=None,
        data="",
    )
    diagnostics = []
    if is_promoted_text_layer(text.layer, native_text.layer):
        diagnostics.append(
            diagnostic(
                "KXP717_TEXT_LAYER_APPROXIMATED",
                Severity.WARNING,
                "Promoted KiCad text onto an ExpressPCB visible text layer to preserve board labeling in experimental Plus output.",
                text_id=text.id,
                source_layer=text.layer,
                target_layer=native_text.layer,
            )
        )
    if text.mirrored:
        diagnostics.append(
            diagnostic(
                "KXP733_TEXT_MIRROR_APPROXIMATED",
                Severity.INFO,
                "Approximated mirrored KiCad text using a same-side ExpressPCB text object without a separately verified mirror flag.",
                text_id=text.id,
                source_layer=text.layer,
                target_layer=native_text.layer,
            )
        )
    return TextNativeDecision(object=native_text, diagnostics=diagnostics)


def graphic_to_rrb_objects(
    graphic: GraphicPrimitive,
    object_id: int,
    footprint: Footprint | None = None,
    options: WriterOptions | None = None,
) -> GraphicNativeDecision:
    layer = graphic_layer_to_plus(graphic.layer)
    if layer is None:
        if is_non_fabrication_graphic_layer(graphic.layer):
            if footprint is not None:
                return GraphicNativeDecision(objects=[], diagnostics=[])
            return GraphicNativeDecision(
                objects=[],
                diagnostics=[
                    diagnostic(
                        "KXP721_GRAPHIC_OMITTED_NONFAB_LAYER",
                        Severity.INFO,
                        "Omitted a KiCad graphic from a non-fabrication layer in experimental ExpressPCB Plus output.",
                        graphic_id=graphic.id,
                        kind=graphic.kind,
                        layer=graphic.layer,
                    )
                ],
            )
        return GraphicNativeDecision(
            objects=[],
            diagnostics=[
                diagnostic(
                    "KXP713_GRAPHIC_NOT_NATIVE",
                    Severity.WARNING,
                    "Skipped a graphic primitive in experimental ExpressPCB Plus output because its kind or layer mapping is not yet verified.",
                    graphic_id=graphic.id,
                    kind=graphic.kind,
                    layer=graphic.layer,
                )
            ],
        )
    if should_skip_redundant_footprint_circle(graphic, footprint):
        return GraphicNativeDecision(objects=[], diagnostics=[])
    if graphic.kind == "gr_text" and footprint is None:
        text_decision = board_graphic_text_to_rrb_decision(graphic, object_id, options)
        return GraphicNativeDecision(objects=[text_decision.object] if text_decision.object else [], diagnostics=text_decision.diagnostics)
    points = transform_points(graphic.points, footprint) if footprint else list(graphic.points)
    if graphic.kind in {"gr_poly", "fp_poly"} and layer in {"TopSilkscreen", "BottomSilkscreen"} and graphic_poly_is_filled(graphic):
        native_fill = filled_poly_to_silkscreen_rrb(graphic, object_id, layer, footprint)
        if native_fill is not None:
            return GraphicNativeDecision(objects=[native_fill], diagnostics=[])
        return GraphicNativeDecision(
            objects=[],
            diagnostics=[
                diagnostic(
                    "KXP723_GRAPHIC_OMITTED_FILLED_POLY",
                    Severity.INFO,
                    "Omitted a filled KiCad silkscreen polygon from experimental ExpressPCB Plus output because its geometry did not contain a valid polygon.",
                    graphic_id=graphic.id,
                    kind=graphic.kind,
                    layer=graphic.layer,
                )
            ],
        )
    if graphic.kind in {"gr_circle", "fp_circle"} and len(points) >= 2:
        # KiCad circle primitives currently parse as [end, center].
        return GraphicNativeDecision(
            objects=polyline_to_line_objects(approximate_circle_points(points[1], points[0]), object_id, layer, graphic.width_nm),
            diagnostics=[],
        )
    if graphic.kind in {"gr_arc", "fp_arc"} and len(points) >= 3:
        vertices = approximate_arc_points(points[0], points[1], points[2])
        if vertices:
            return GraphicNativeDecision(objects=polyline_to_line_objects(vertices, object_id, layer, graphic.width_nm), diagnostics=[])
    if graphic.kind == "gr_line" and len(graphic.points) >= 2:
        start = points[0]
        end = points[-1]
        return GraphicNativeDecision(objects=[line_rrb_object(start, end, object_id, layer, graphic.width_nm)], diagnostics=[])
    if graphic.kind in {"gr_rect", "gr_poly", "fp_rect", "fp_poly"} and len(graphic.points) >= 2:
        if footprint:
            raw_points = normalize_graphic_points(graphic)
            points = transform_points(raw_points, footprint)
        else:
            points = normalize_graphic_points(graphic)
        if layer in {"TopSilkscreen", "BottomSilkscreen"}:
            return GraphicNativeDecision(
                objects=polyline_to_line_objects(close_points(points), object_id, layer, graphic.width_nm),
                diagnostics=[],
            )
        return GraphicNativeDecision(
            objects=[RRBObject(
                object_type="Polygon",
                style="",
                layer=layer,
                additional_layers="",
                object_id=str(object_id),
                group_id="",
                start_id="",
                end_id="",
                position=points[0],
                size=None,
                thickness_nm=graphic.width_nm,
                angle_deg=None,
                sweep_angle_deg=None,
                clearance_nm=None,
                text="",
                font_name="",
                font_height_nm=None,
                hole_diameter_nm=None,
                data="",
                vertices=[RRBVertex(point=point) for point in close_points(points)],
            )],
            diagnostics=[],
        )
    if graphic.kind == "fp_line" and len(points) >= 2:
        start = points[0]
        end = points[-1]
        return GraphicNativeDecision(objects=[line_rrb_object(start, end, object_id, layer, graphic.width_nm)], diagnostics=[])
    return GraphicNativeDecision(
        objects=[],
        diagnostics=[
            diagnostic(
                "KXP713_GRAPHIC_NOT_NATIVE",
                Severity.WARNING,
                "Skipped a graphic primitive in experimental ExpressPCB Plus output because its kind or layer mapping is not yet verified.",
                graphic_id=graphic.id,
                kind=graphic.kind,
                layer=graphic.layer,
            )
        ],
    )


def track_to_rrb_rows(track: Track, next_id: int) -> list[RRBObject] | None:
    layer = copper_layer_to_plus(track.layer)
    if layer is None:
        return None
    if track.kind == "arc":
        if track.mid is None:
            return None
        arc_points = approximate_arc_points(track.start, track.mid, track.end, segments=12)
        if not arc_points or len(arc_points) < 2:
            return None
        return path_to_trace_objects(arc_points, next_id, layer, track.width_nm)
    if track.kind != "segment":
        return None
    start_id = str(next_id)
    end_id = str(next_id + 1)
    trace_id = str(next_id + 2)
    start = RRBObject(
        object_type="Point",
        style="",
        layer=layer,
        additional_layers="",
        object_id=start_id,
        group_id="",
        start_id="",
        end_id="",
        position=track.start,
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
    )
    end = RRBObject(
        object_type="Point",
        style="",
        layer=layer,
        additional_layers="",
        object_id=end_id,
        group_id="",
        start_id="",
        end_id="",
        position=track.end,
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
    )
    trace = RRBObject(
        object_type="Trace",
        style="",
        layer=layer,
        additional_layers="",
        object_id=trace_id,
        group_id="",
        start_id=start_id,
        end_id=end_id,
        position=None,
        size=None,
        thickness_nm=track.width_nm,
        angle_deg=None,
        sweep_angle_deg=None,
        clearance_nm=None,
        text="",
        font_name="",
        font_height_nm=None,
        hole_diameter_nm=None,
        data="",
    )
    return [start, end, trace]


def pad_shape_to_plus(pad: Pad) -> str | None:
    if is_all_layer_through_hole_pad(pad):
        if pad.shape in {"rect", "roundrect"}:
            return "SquareWithHole"
        if pad.shape in {"circle", "oval"}:
            return ""
        return None
    if pad.shape == "custom":
        return approximate_custom_pad_style(pad)
    mapping = {
        "rect": "Rectangular",
        "circle": "Elliptical",
        "roundrect": "Rectangular",
        "oval": "Elliptical",
    }
    return mapping.get(pad.shape)


def pad_layer_to_plus(pad: Pad) -> str | None:
    layers = pad.layers
    if is_all_layer_through_hole_pad(pad):
        return ""
    if "F.Cu" in layers and "B.Cu" not in layers:
        return "TopCopper"
    if "B.Cu" in layers and "F.Cu" not in layers:
        return "BottomCopper"
    return None


def is_all_layer_through_hole_pad(pad: Pad) -> bool:
    return pad.kind == "thru_hole" and "*.Cu" in pad.layers and pad.drill_nm is not None


def is_paste_only_pad(pad: Pad) -> bool:
    return any(layer.endswith(".Paste") for layer in pad.layers) and not any(layer.endswith(".Cu") or layer == "*.Cu" for layer in pad.layers)


def text_layer_to_plus(layer: str, *, include_fabrication_text: bool = False) -> str | None:
    mapping = {
        "F.SilkS": "TopSilkscreen",
        "B.SilkS": "BottomSilkscreen",
        "F.Cu": "TopCopper",
        "B.Cu": "BottomCopper",
    }
    direct = mapping.get(layer)
    if direct is not None:
        return direct
    if include_fabrication_text and layer == "F.Fab":
        return "TopSilkscreen"
    if include_fabrication_text and layer == "B.Fab":
        return "BottomSilkscreen"
    return None


def is_promoted_text_layer(source_layer: str, target_layer: str) -> bool:
    direct_pairs = {
        ("F.SilkS", "TopSilkscreen"),
        ("B.SilkS", "BottomSilkscreen"),
        ("F.Cu", "TopCopper"),
        ("B.Cu", "BottomCopper"),
    }
    return (source_layer, target_layer) not in direct_pairs


def resolve_text_content(value: str, footprint: Footprint) -> str:
    if value == "${REFERENCE}":
        return footprint.reference or ""
    if value == "${VALUE}":
        return footprint.value or ""
    return value


def transform_local_point(point: Point, footprint: Footprint) -> Point:
    radians = math.radians(footprint.rotation_deg)
    cos_theta = math.cos(radians)
    sin_theta = math.sin(radians)
    rotated_x = int(round(point.x_nm * cos_theta + point.y_nm * sin_theta))
    rotated_y = int(round(-point.x_nm * sin_theta + point.y_nm * cos_theta))
    return Point(
        x_nm=footprint.position.x_nm + rotated_x,
        y_nm=footprint.position.y_nm + rotated_y,
    )


def transform_points(points: list[Point], footprint: Footprint) -> list[Point]:
    return [transform_local_point(point, footprint) for point in points]


def transform_pad_primitive_point(point: Point, pad: Pad, footprint: Footprint) -> Point:
    """Transform a custom-pad primitive from pad-local coordinates into board coordinates."""
    radians = math.radians(pad.rotation_deg)
    cos_theta = math.cos(radians)
    sin_theta = math.sin(radians)
    pad_local = Point(
        x_nm=pad.position.x_nm + int(round(point.x_nm * cos_theta + point.y_nm * sin_theta)),
        y_nm=pad.position.y_nm + int(round(-point.x_nm * sin_theta + point.y_nm * cos_theta)),
    )
    return transform_local_point(pad_local, footprint)


def custom_pad_primitives_to_rrb(pad: Pad, footprint: Footprint, object_id: int, layer: str) -> list[RRBObject]:
    """Map the verified, all-or-nothing subset of KiCad custom-pad primitives."""
    if pad.shape != "custom":
        return []
    primitives = find_raw_child(pad.source.raw, "primitives")
    if not primitives or len(primitives) <= 1:
        return []
    native_objects: list[RRBObject] = []
    next_object_id = object_id + 1
    for primitive in primitives[1:]:
        objects = custom_pad_primitive_to_rrb_objects(primitive, pad, footprint, next_object_id, layer)
        if not objects:
            return []
        native_objects.extend(objects)
        next_object_id += len(objects)
    return native_objects


def shaped_smd_pad_to_rrb(pad: Pad, footprint: Footprint, object_id: int, layer: str) -> RRBObject | None:
    """Preserve non-rectangular SMD pad outlines without leaking rectangular copper at corners."""
    if pad.kind != "smd" or pad.shape != "roundrect":
        return None
    points = rounded_or_chamfered_pad_points(pad)
    if not points:
        return None
    transformed = [transform_pad_primitive_point(point, pad, footprint) for point in points]
    return copper_fill_polygon_rrb_object(transformed, object_id, layer, style="")


def rounded_or_chamfered_pad_points(pad: Pad) -> list[Point] | None:
    raw = pad.source.raw
    roundrect_ratio = raw_decimal(raw, "roundrect_rratio")
    chamfer_ratio = raw_decimal(raw, "chamfer_ratio")
    chamfer = find_raw_child(raw, "chamfer")
    chamfer_corners = {str(item) for item in chamfer[1:]} if chamfer else set()
    if chamfer_ratio and chamfer_ratio > 0 and chamfer_corners:
        # KiCad examples use a zero roundrect ratio for chamfered pads.  Avoid
        # inventing behavior for the uncommon combination of both treatments.
        if roundrect_ratio and roundrect_ratio > 0:
            return None
        return chamfered_rectangle_points(pad.size, chamfer_ratio, chamfer_corners)
    if roundrect_ratio is None or roundrect_ratio <= 0:
        return None
    return rounded_rectangle_points(pad.size, roundrect_ratio)


def raw_decimal(raw: list | None, name: str) -> float | None:
    node = find_raw_child(raw, name) if raw else None
    if not node or len(node) < 2:
        return None
    try:
        return float(str(node[1]))
    except (TypeError, ValueError):
        return None


def rounded_rectangle_points(size: Size, ratio: float, segments_per_corner: int = 4) -> list[Point] | None:
    radius = int(round(min(size.width_nm, size.height_nm) * min(ratio, 0.5)))
    if radius <= 0:
        return None
    half_width = size.width_nm / 2
    half_height = size.height_nm / 2
    centers = [
        (half_width - radius, -half_height + radius, -90),
        (half_width - radius, half_height - radius, 0),
        (-half_width + radius, half_height - radius, 90),
        (-half_width + radius, -half_height + radius, 180),
    ]
    points: list[Point] = []
    for center_x, center_y, start_angle in centers:
        for index in range(segments_per_corner + 1):
            if points and index == 0:
                continue
            angle = math.radians(start_angle + (90 * index / segments_per_corner))
            points.append(
                Point(
                    x_nm=int(round(center_x + radius * math.cos(angle))),
                    y_nm=int(round(center_y + radius * math.sin(angle))),
                )
            )
    return points


def chamfered_rectangle_points(size: Size, ratio: float, corners: set[str]) -> list[Point] | None:
    chamfer = int(round(min(size.width_nm, size.height_nm) * min(ratio, 0.5)))
    if chamfer <= 0:
        return None
    half_width = size.width_nm // 2
    half_height = size.height_nm // 2
    points: list[Point] = []
    if "top_left" in corners:
        points.extend([Point(-half_width + chamfer, -half_height), Point(-half_width, -half_height + chamfer)])
    else:
        points.append(Point(-half_width, -half_height))
    if "bottom_left" in corners:
        points.extend([Point(-half_width, half_height - chamfer), Point(-half_width + chamfer, half_height)])
    else:
        points.append(Point(-half_width, half_height))
    if "bottom_right" in corners:
        points.extend([Point(half_width - chamfer, half_height), Point(half_width, half_height - chamfer)])
    else:
        points.append(Point(half_width, half_height))
    if "top_right" in corners:
        points.extend([Point(half_width, -half_height + chamfer), Point(half_width - chamfer, -half_height)])
    else:
        points.append(Point(half_width, -half_height))
    return points


def custom_pad_primitive_to_rrb_objects(
    primitive: object,
    pad: Pad,
    footprint: Footprint,
    object_id: int,
    layer: str,
) -> list[RRBObject]:
    if not isinstance(primitive, list) or not primitive:
        return []
    kind = primitive[0]
    if kind in {"gr_poly", "gr_circle", "gr_rect"}:
        points = custom_pad_filled_primitive_points(primitive)
        if not points:
            return []
        native = copper_fill_polygon_rrb_object(
            [transform_pad_primitive_point(point, pad, footprint) for point in points],
            object_id,
            layer,
            style="",
        )
        return [native] if native is not None else []

    if kind == "gr_line":
        start = raw_xy_point(find_raw_child(primitive, "start"), "start")
        end = raw_xy_point(find_raw_child(primitive, "end"), "end")
        width_nm = raw_width_nm(primitive)
        if start is None or end is None or start == end or width_nm is None or width_nm <= 0:
            return []
        return [line_rrb_object(
            transform_pad_primitive_point(start, pad, footprint),
            transform_pad_primitive_point(end, pad, footprint),
            object_id,
            layer,
            width_nm,
        )]

    if kind == "gr_arc":
        start = raw_xy_point(find_raw_child(primitive, "start"), "start")
        mid = raw_xy_point(find_raw_child(primitive, "mid"), "mid")
        end = raw_xy_point(find_raw_child(primitive, "end"), "end")
        width_nm = raw_width_nm(primitive)
        if start is None or mid is None or end is None or width_nm is None or width_nm <= 0:
            return []
        points = approximate_arc_points(start, mid, end)
        if not points:
            return []
        transformed = [transform_pad_primitive_point(point, pad, footprint) for point in points]
        return polyline_to_line_objects(transformed, object_id, layer, width_nm)

    return []


def custom_pad_filled_primitive_points(primitive: list) -> list[Point] | None:
    fill = find_raw_child(primitive, "fill")
    if not fill or len(fill) < 2 or str(fill[1]) != "yes":
        return None
    if primitive[0] == "gr_poly":
        points_node = find_raw_child(primitive, "pts")
        if not points_node:
            return None
        points: list[Point] = []
        for vertex in points_node[1:]:
            if not isinstance(vertex, list) or len(vertex) < 3 or vertex[0] != "xy":
                return None
            points.append(Point(x_nm=mm_token_to_nm(vertex[1]), y_nm=mm_token_to_nm(vertex[2])))
        return points if len({(point.x_nm, point.y_nm) for point in points}) >= 3 else None
    if primitive[0] == "gr_circle":
        center = raw_xy_point(find_raw_child(primitive, "center"), "center")
        edge = raw_xy_point(find_raw_child(primitive, "end"), "end")
        return approximate_circle_points(center, edge) if center is not None and edge is not None and center != edge else None
    if primitive[0] == "gr_rect":
        start = raw_xy_point(find_raw_child(primitive, "start"), "start")
        end = raw_xy_point(find_raw_child(primitive, "end"), "end")
        if start is None or end is None or start.x_nm == end.x_nm or start.y_nm == end.y_nm:
            return None
        return [
            start,
            Point(x_nm=end.x_nm, y_nm=start.y_nm),
            end,
            Point(x_nm=start.x_nm, y_nm=end.y_nm),
        ]
    return None


def raw_xy_point(node: list | None, expected_name: str) -> Point | None:
    if not node or len(node) < 3 or node[0] != expected_name:
        return None
    try:
        return Point(x_nm=mm_token_to_nm(node[1]), y_nm=mm_token_to_nm(node[2]))
    except (TypeError, ValueError):
        return None


def raw_width_nm(primitive: list) -> int | None:
    width = find_raw_child(primitive, "width")
    if not width or len(width) < 2:
        return None
    try:
        return mm_token_to_nm(width[1])
    except (TypeError, ValueError):
        return None


def custom_pad_anchor_style(pad: Pad) -> str | None:
    options = find_raw_child(pad.source.raw, "options")
    anchor = find_raw_child(options, "anchor") if options else None
    if not anchor or len(anchor) < 2:
        return None
    mapping = {
        "rect": "Rectangular",
        "circle": "Elliptical",
    }
    return mapping.get(str(anchor[1]))


def combine_rotation(footprint_rotation_deg: float, local_rotation_deg: float) -> float | None:
    angle = footprint_rotation_deg + local_rotation_deg
    normalized = angle % 360
    return None if normalized == 0 else normalized


def approximate_text_angle_for_express(angle_deg: float | None, *, mirrored: bool) -> float | None:
    normalized = 0.0 if angle_deg is None else angle_deg % 360
    if mirrored:
        normalized = (normalized + 180.0) % 360
    return None if normalized == 0 else normalized


def graphic_layer_to_plus(layer: str) -> str | None:
    mapping = {
        "F.SilkS": "TopSilkscreen",
        "B.SilkS": "BottomSilkscreen",
        "F.Cu": "TopCopper",
        "B.Cu": "BottomCopper",
    }
    return mapping.get(layer)


def copper_layer_to_plus(layer: str) -> str | None:
    mapping = {"F.Cu": "TopCopper", "B.Cu": "BottomCopper"}
    return mapping.get(layer)


def zone_to_rrb(zone: Zone, object_id: int) -> ZoneNativeDecision:
    layer = copper_layer_to_plus(zone.layer)
    if layer is None:
        return ZoneNativeDecision(
            objects=[],
            diagnostics=[
                diagnostic(
                    "KXP725_ZONE_NOT_NATIVE",
                    Severity.WARNING,
                    "Skipped a KiCad zone in experimental ExpressPCB Plus output because only top and bottom copper zones are currently verified.",
                    zone_id=zone.id,
                    layer=zone.layer,
                    net_name=zone.net_name,
                    polygon_count=len(zone.polygons),
                )
            ],
        )
    if len(zone.polygons) != 1:
        return ZoneNativeDecision(
            objects=[],
            diagnostics=[
                diagnostic(
                    "KXP725_ZONE_NOT_NATIVE",
                    Severity.WARNING,
                    "Skipped a KiCad zone in experimental ExpressPCB Plus output because multi-polygon zone encoding is not yet verified.",
                    zone_id=zone.id,
                    layer=zone.layer,
                    net_name=zone.net_name,
                    polygon_count=len(zone.polygons),
                )
            ],
        )
    filled_polygons = extract_zone_filled_polygons(zone)
    if filled_polygons:
        contour_build = classify_filled_polygon_contours(filled_polygons)
        fill_build = filled_polygons_to_rrb_rectangles(contour_build, object_id, layer, zone)
        if fill_build.objects:
            keepout_count = sum(1 for contour in contour_build if contour.is_keepout)
            fill_count = len(contour_build) - keepout_count
            if fill_build.rasterized_rectangles == 0 and fill_build.direct_polygons == 0:
                diagnostic_code = "KXP731_ZONE_NATIVE_SOLID_RECT_FILL"
                diagnostic_severity = Severity.INFO
                diagnostic_message = "Mapped KiCad filled-zone geometry directly to solid ExpressPCB Plus copper rectangles."
            elif fill_build.rasterized_rectangles == 0:
                diagnostic_code = "KXP732_ZONE_NATIVE_SOLID_POLYGON_FILL"
                diagnostic_severity = Severity.INFO
                diagnostic_message = "Mapped KiCad filled-zone geometry directly to solid ExpressPCB Plus copper polygons."
            else:
                diagnostic_code = "KXP726_ZONE_APPROXIMATED_FILL"
                diagnostic_severity = Severity.WARNING
                diagnostic_message = "Approximated KiCad filled-zone geometry using solid ExpressPCB Plus copper rectangles."
            return ZoneNativeDecision(
                objects=fill_build.objects,
                diagnostics=[
                    diagnostic(
                        diagnostic_code,
                        diagnostic_severity,
                        diagnostic_message,
                        zone_id=zone.id,
                        layer=zone.layer,
                        net_name=zone.net_name,
                        filled_polygon_count=len(filled_polygons),
                        fill_contour_count=fill_count,
                        keepout_contour_count=keepout_count,
                        object_count=len(fill_build.objects),
                        solid_rectangle_count=fill_build.solid_rectangles,
                        solid_polygon_count=fill_build.solid_polygons,
                        keepout_rectangle_count=fill_build.keepout_rectangles,
                        keepout_polygon_count=fill_build.keepout_polygons,
                        direct_rectangle_count=fill_build.direct_rectangles,
                        direct_polygon_count=fill_build.direct_polygons,
                        rasterized_rectangle_count=fill_build.rasterized_rectangles,
                    )
                ],
            )
    rectangle = points_to_axis_aligned_rectangle(zone.polygons[0])
    if rectangle is None:
        return ZoneNativeDecision(
            objects=[],
            diagnostics=[
                diagnostic(
                    "KXP725_ZONE_NOT_NATIVE",
                    Severity.WARNING,
                    "Skipped a KiCad zone in experimental ExpressPCB Plus output because only axis-aligned rectangular copper zones are currently verified.",
                    zone_id=zone.id,
                    layer=zone.layer,
                    net_name=zone.net_name,
                    polygon_count=len(zone.polygons),
                )
            ],
        )
    position, size = rectangle
    return ZoneNativeDecision(
        objects=[rectangle_rrb_object(position, size, object_id, layer)],
        diagnostics=[
            diagnostic(
                "KXP724_ZONE_APPROXIMATED_RECT",
                Severity.WARNING,
                "Approximated a KiCad copper zone to a native ExpressPCB Plus copper rectangle using its authored rectangular boundary.",
                zone_id=zone.id,
                layer=zone.layer,
                net_name=zone.net_name,
            )
        ],
    )


def extract_zone_filled_polygons(zone: Zone) -> list[list[Point]]:
    raw = zone.source.raw
    if not isinstance(raw, list):
        return []
    polygons: list[list[Point]] = []
    for item in raw[1:]:
        if not isinstance(item, list) or not item or item[0] != "filled_polygon":
            continue
        pts = find_raw_child(item, "pts")
        if not pts:
            continue
        polygon: list[Point] = []
        for child in pts[1:]:
            if isinstance(child, list) and child and child[0] == "xy" and len(child) >= 3:
                polygon.append(Point(x_nm=mm_token_to_nm(child[1]), y_nm=mm_token_to_nm(child[2])))
        if len(polygon) >= 3:
            polygons.append(polygon)
    return polygons


def filled_polygons_to_rrb_rectangles(
    contours: list[FilledContour],
    first_object_id: int,
    layer: str,
    zone: Zone,
) -> FilledPolygonBuild:
    stripe_height_nm = zone_fill_stripe_height_nm(zone)
    objects: list[RRBObject] = []
    next_object_id = first_object_id
    solid_rectangles = 0
    solid_polygons = 0
    keepout_rectangles = 0
    keepout_polygons = 0
    direct_rectangles = 0
    direct_polygons = 0
    rasterized_rectangles = 0
    for contour in contours:
        object_style = "FillKeepOut" if contour.is_keepout else ""
        direct_rectangle = points_to_axis_aligned_rectangle(contour.points)
        if direct_rectangle is not None:
            position, size = direct_rectangle
            objects.append(
                rectangle_rrb_object(
                    position,
                    size,
                    next_object_id,
                    layer,
                    style=object_style,
                )
            )
            next_object_id += 1
            direct_rectangles += 1
            if contour.is_keepout:
                keepout_rectangles += 1
            else:
                solid_rectangles += 1
            continue
        native_polygon = copper_fill_polygon_rrb_object(
            contour.points,
            next_object_id,
            layer,
            style=object_style,
        )
        if native_polygon is not None:
            objects.append(native_polygon)
            next_object_id += 1
            direct_polygons += 1
            if contour.is_keepout:
                keepout_polygons += 1
            else:
                solid_polygons += 1
            continue
        if contour.is_keepout:
            native_polygon = copper_fill_polygon_rrb_object(contour.points, next_object_id, layer, style="FillKeepOut")
            if native_polygon is not None:
                objects.append(native_polygon)
                next_object_id += 1
                direct_polygons += 1
                keepout_polygons += 1
                continue
        rasterized = polygon_fill_to_rectangles(contour.points, stripe_height_nm)
        for position, size in rasterized:
            objects.append(
                rectangle_rrb_object(
                    position,
                    size,
                    next_object_id,
                    layer,
                    style=object_style,
                )
            )
            next_object_id += 1
            rasterized_rectangles += 1
            if contour.is_keepout:
                keepout_rectangles += 1
            else:
                solid_rectangles += 1
    return FilledPolygonBuild(
        objects=objects,
        solid_rectangles=solid_rectangles,
        solid_polygons=solid_polygons,
        keepout_rectangles=keepout_rectangles,
        keepout_polygons=keepout_polygons,
        direct_rectangles=direct_rectangles,
        direct_polygons=direct_polygons,
        rasterized_rectangles=rasterized_rectangles,
    )


def classify_filled_polygon_contours(polygons: list[list[Point]]) -> list[FilledContour]:
    contours: list[FilledContour] = []
    for index, polygon in enumerate(polygons):
        representative = representative_point_for_polygon(polygon)
        containing_count = 0
        for other_index, other in enumerate(polygons):
            if index == other_index:
                continue
            if point_in_polygon(representative, other):
                containing_count += 1
        contours.append(FilledContour(points=polygon, is_keepout=(containing_count % 2 == 1)))
    return contours


def representative_point_for_polygon(points: list[Point]) -> Point:
    if not points:
        return Point(x_nm=0, y_nm=0)
    normalized = close_points(points)
    xs = [point.x_nm for point in normalized]
    ys = [point.y_nm for point in normalized]
    bbox_span = max(max(xs) - min(xs), max(ys) - min(ys), 1)
    epsilon = max(1, min(100_000, bbox_span // 100))
    for left, right in zip(normalized, normalized[1:]):
        dx = right.x_nm - left.x_nm
        dy = right.y_nm - left.y_nm
        length = math.hypot(dx, dy)
        if length <= 0:
            continue
        mid_x = (left.x_nm + right.x_nm) / 2.0
        mid_y = (left.y_nm + right.y_nm) / 2.0
        offset_x = -dy / length * epsilon
        offset_y = dx / length * epsilon
        inward_a = Point(x_nm=int(round(mid_x + offset_x)), y_nm=int(round(mid_y + offset_y)))
        inward_b = Point(x_nm=int(round(mid_x - offset_x)), y_nm=int(round(mid_y - offset_y)))
        if point_in_polygon(inward_a, points):
            return inward_a
        if point_in_polygon(inward_b, points):
            return inward_b
    total_x = sum(point.x_nm for point in normalized[:-1])
    total_y = sum(point.y_nm for point in normalized[:-1])
    count = max(1, len(normalized) - 1)
    return Point(x_nm=int(round(total_x / count)), y_nm=int(round(total_y / count)))


def point_in_polygon(point: Point, polygon: list[Point]) -> bool:
    normalized = close_points(polygon)
    inside = False
    x = point.x_nm
    y = point.y_nm
    for left, right in zip(normalized, normalized[1:]):
        x1 = left.x_nm
        y1 = left.y_nm
        x2 = right.x_nm
        y2 = right.y_nm
        if ((y1 > y) != (y2 > y)) and (x < (x2 - x1) * (y - y1) / max(1, (y2 - y1)) + x1):
            inside = not inside
    return inside


def copper_fill_polygon_rrb_object(points: list[Point], object_id: int, layer: str, *, style: str) -> RRBObject | None:
    normalized = close_points(points)
    if len(normalized) < 4:
        return None
    return RRBObject(
        object_type="Polygon",
        style=style,
        layer=layer,
        additional_layers="",
        object_id=str(object_id),
        group_id="",
        start_id="",
        end_id="",
        position=normalized[0],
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
        vertices=[RRBVertex(point=point) for point in normalized[:-1]],
    )


def zone_fill_stripe_height_nm(zone: Zone) -> int:
    target_nm = 50_000
    minimum_nm = 25_000
    raw = zone.source.raw
    if isinstance(raw, list):
        min_thickness = find_raw_child(raw, "min_thickness")
        if min_thickness and len(min_thickness) >= 2:
            source_nm = mm_token_to_nm(min_thickness[1])
            return max(minimum_nm, min(target_nm, max(1, source_nm // 4)))
    return target_nm


def summarize_zone_contacts(board: Board) -> list[dict[str, object]]:
    summaries: list[dict[str, object]] = []
    for zone in sorted(board.zones, key=lambda item: (item.layer, item.net_name or "", item.id)):
        filled_polygons = extract_zone_filled_polygons(zone)
        same_net_tracks = [
            track
            for track in board.tracks
            if track.net_name == zone.net_name and track.layer == zone.layer
        ]
        pad_summaries: list[dict[str, object]] = []
        for footprint in sorted(board.footprints, key=lambda item: (item.reference or item.id, item.id)):
            for pad in sorted(footprint.pads, key=lambda item: item.id):
                if pad.net_name != zone.net_name or not pad_supports_zone_layer(pad, zone.layer):
                    continue
                hit_count, sample_count = sample_pad_fill_contact(pad, footprint, filled_polygons)
                contact_status = "none"
                if hit_count == sample_count and sample_count > 0:
                    contact_status = "solid"
                elif hit_count > 0:
                    # Partial hits are expected for thermal-spoke style fill connections.
                    contact_status = "partial"
                global_position = transform_local_point(pad.position, footprint)
                pad_summaries.append(
                    {
                        "footprint": footprint.reference or footprint.id,
                        "pad_number": pad.number,
                        "pad_id": pad.id,
                        "shape": pad.shape,
                        "kind": pad.kind,
                        "layers": list(pad.layers),
                        "global_position_nm": {"x_nm": global_position.x_nm, "y_nm": global_position.y_nm},
                        "sample_hit_count": hit_count,
                        "sample_count": sample_count,
                        "contact_status": contact_status,
                    }
                )
        summaries.append(
            {
                "zone_id": zone.id,
                "layer": zone.layer,
                "net_name": zone.net_name,
                "filled_polygon_count": len(filled_polygons),
                "filled_polygon_vertex_counts_preview": [len(polygon) for polygon in filled_polygons[:5]],
                "same_net_track_count": len(same_net_tracks),
                "same_net_pad_count": len(pad_summaries),
                "solid_contact_pad_count": sum(1 for item in pad_summaries if item["contact_status"] == "solid"),
                "partial_contact_pad_count": sum(1 for item in pad_summaries if item["contact_status"] == "partial"),
                "no_contact_pad_count": sum(1 for item in pad_summaries if item["contact_status"] == "none"),
                "pad_contacts_preview": pad_summaries[:12],
            }
        )
    return summaries


def zone_contact_diagnostics(board: Board) -> list:
    diagnostics = []
    for zone_summary in summarize_zone_contacts(board):
        if zone_summary["same_net_pad_count"] <= 0:
            continue
        if zone_summary["no_contact_pad_count"] > 0:
            diagnostics.append(
                diagnostic(
                    "KXP729_ZONE_SOURCE_CONTACT_GAP",
                    Severity.WARNING,
                    "KiCad source fill geometry does not appear to touch every same-net pad on the zone layer.",
                    zone_id=zone_summary["zone_id"],
                    layer=zone_summary["layer"],
                    net_name=zone_summary["net_name"],
                    same_net_pad_count=zone_summary["same_net_pad_count"],
                    no_contact_pad_count=zone_summary["no_contact_pad_count"],
                    partial_contact_pad_count=zone_summary["partial_contact_pad_count"],
                )
            )
            continue
        diagnostics.append(
            diagnostic(
                "KXP730_ZONE_SOURCE_CONTACTS_OK",
                Severity.INFO,
                "KiCad source fill geometry appears to reach every same-net pad on the zone layer.",
                zone_id=zone_summary["zone_id"],
                layer=zone_summary["layer"],
                net_name=zone_summary["net_name"],
                same_net_pad_count=zone_summary["same_net_pad_count"],
                partial_contact_pad_count=zone_summary["partial_contact_pad_count"],
                solid_contact_pad_count=zone_summary["solid_contact_pad_count"],
            )
        )
    return diagnostics


def pad_supports_zone_layer(pad: Pad, zone_layer: str) -> bool:
    if is_all_layer_through_hole_pad(pad):
        return True
    if zone_layer == "F.Cu":
        return "F.Cu" in pad.layers
    if zone_layer == "B.Cu":
        return "B.Cu" in pad.layers
    return False


def sample_pad_fill_contact(pad: Pad, footprint: Footprint, filled_polygons: list[list[Point]]) -> tuple[int, int]:
    if not filled_polygons:
        return 0, 0
    center = transform_local_point(pad.position, footprint)
    outer_radius_nm = max(1.0, min(pad.size.width_nm, pad.size.height_nm) / 2.0)
    inner_radius_nm = max(0.0, (pad.drill_nm or 0) / 2.0)
    ring_thickness_nm = max(1.0, outer_radius_nm - inner_radius_nm)
    sample_radius_nm = inner_radius_nm + (ring_thickness_nm / 2.0)
    sample_angles_deg = range(0, 360, 45)
    hits = 0
    total = 0
    for angle_deg in sample_angles_deg:
        radians = math.radians(angle_deg)
        sample_point = Point(
            x_nm=int(round(center.x_nm + math.cos(radians) * sample_radius_nm)),
            y_nm=int(round(center.y_nm + math.sin(radians) * sample_radius_nm)),
        )
        total += 1
        if any(point_in_polygon(sample_point, polygon) for polygon in filled_polygons):
            hits += 1
    return hits, total


def polygon_fill_to_rectangles(points: list[Point], stripe_height_nm: int) -> list[tuple[Point, Size]]:
    if len(points) < 3:
        return []
    polygon = close_points(points)
    ys = [point.y_nm for point in polygon]
    min_y = min(ys)
    max_y = max(ys)
    if min_y == max_y:
        return []
    rectangles: list[tuple[Point, Size]] = []
    active: dict[tuple[int, int], tuple[int, int]] = {}
    y = min_y
    while y < max_y:
        next_y = min(y + stripe_height_nm, max_y)
        y_mid = (y + next_y) / 2.0
        intervals = polygon_scanline_intervals(polygon, y_mid)
        current_keys = set(intervals)
        previous_keys = set(active)
        for key in previous_keys - current_keys:
            start_y, end_y = active.pop(key)
            rectangles.append(
                (
                    Point(x_nm=key[0], y_nm=start_y),
                    Size(width_nm=key[1] - key[0], height_nm=end_y - start_y),
                )
            )
        for key in current_keys:
            if key in active:
                start_y, _ = active[key]
                active[key] = (start_y, next_y)
            else:
                active[key] = (y, next_y)
        y = next_y
    for key, (start_y, end_y) in active.items():
        rectangles.append(
            (
                Point(x_nm=key[0], y_nm=start_y),
                Size(width_nm=key[1] - key[0], height_nm=end_y - start_y),
            )
        )
    return [item for item in rectangles if item[1].width_nm > 0 and item[1].height_nm > 0]


def polygon_scanline_intervals(points: list[Point], y_mid: float) -> list[tuple[int, int]]:
    intersections: list[float] = []
    for left, right in zip(points, points[1:]):
        y1 = left.y_nm
        y2 = right.y_nm
        if y1 == y2:
            continue
        if (y1 <= y_mid < y2) or (y2 <= y_mid < y1):
            x1 = left.x_nm
            x2 = right.x_nm
            intersections.append(x1 + ((y_mid - y1) * (x2 - x1) / (y2 - y1)))
    intersections.sort()
    intervals: list[tuple[int, int]] = []
    for index in range(0, len(intersections) - 1, 2):
        start_x = int(math.ceil(intersections[index]))
        end_x = int(math.floor(intersections[index + 1]))
        if end_x > start_x:
            intervals.append((start_x, end_x))
    return intervals


def points_to_axis_aligned_rectangle(points: list[Point]) -> tuple[Point, Size] | None:
    if len(points) < 4:
        return None
    normalized = list(points)
    if len(normalized) >= 2 and same_point(normalized[0], normalized[-1]):
        normalized = normalized[:-1]
    if len(normalized) != 4:
        return None
    xs = {point.x_nm for point in normalized}
    ys = {point.y_nm for point in normalized}
    if len(xs) != 2 or len(ys) != 2:
        return None
    min_x = min(xs)
    max_x = max(xs)
    min_y = min(ys)
    max_y = max(ys)
    if min_x == max_x or min_y == max_y:
        return None
    corners = {(point.x_nm, point.y_nm) for point in normalized}
    expected = {
        (min_x, min_y),
        (max_x, min_y),
        (max_x, max_y),
        (min_x, max_y),
    }
    if corners != expected:
        return None
    return Point(x_nm=min_x, y_nm=min_y), Size(width_nm=max_x - min_x, height_nm=max_y - min_y)




def approximate_custom_pad_style(pad: Pad) -> str | None:
    if pad.size.width_nm <= 0 or pad.size.height_nm <= 0:
        return None
    ratio = max(pad.size.width_nm, pad.size.height_nm) / max(1, min(pad.size.width_nm, pad.size.height_nm))
    return "Elliptical" if ratio <= 1.2 else "Rectangular"


def is_documentation_text_layer(layer: str) -> bool:
    return layer in {"Cmts.User", "Dwgs.User", "F.Mask", "B.Mask", "F.Fab", "B.Fab"}


def is_non_fabrication_graphic_layer(layer: str) -> bool:
    return layer in {"Cmts.User", "Dwgs.User", "F.Mask", "B.Mask", "F.Fab", "B.Fab", "F.CrtYd", "B.CrtYd"}


def graphic_poly_is_filled(graphic: GraphicPrimitive) -> bool:
    raw = graphic.source.raw
    if not isinstance(raw, list):
        return False
    fill = find_raw_child(raw, "fill")
    if not fill or len(fill) < 2 or str(fill[1]) != "yes":
        return False
    stroke = find_raw_child(raw, "stroke")
    width = find_raw_child(stroke, "width") if stroke else None
    return width is not None and len(width) >= 2 and float(str(width[1])) == 0.0


def filled_poly_to_rectangle_rrb(
    graphic: GraphicPrimitive,
    object_id: int,
    layer: str,
    footprint: Footprint | None,
) -> RRBObject | None:
    if len(graphic.points) != 4:
        return None
    points = transform_points(graphic.points, footprint) if footprint else list(graphic.points)
    xs = sorted({point.x_nm for point in points})
    ys = sorted({point.y_nm for point in points})
    if len(xs) != 2 or len(ys) != 2:
        return None
    corners = {(point.x_nm, point.y_nm) for point in points}
    if corners != {(xs[0], ys[0]), (xs[0], ys[1]), (xs[1], ys[0]), (xs[1], ys[1])}:
        return None
    return rectangle_rrb_object(
        position=Point(x_nm=xs[0], y_nm=ys[0]),
        size=Size(width_nm=xs[1] - xs[0], height_nm=ys[1] - ys[0]),
        object_id=object_id,
        layer=layer,
    )


def filled_poly_to_silkscreen_rrb(
    graphic: GraphicPrimitive,
    object_id: int,
    layer: str,
    footprint: Footprint | None,
) -> RRBObject | None:
    """Map filled KiCad artwork to the verified solid Plus shape primitives."""
    rectangle = filled_poly_to_rectangle_rrb(graphic, object_id, layer, footprint)
    if rectangle is not None:
        return rectangle
    points = transform_points(graphic.points, footprint) if footprint else list(graphic.points)
    points = close_points(points)
    if len(points) < 4:
        return None
    vertices = points[:-1]
    if len({(point.x_nm, point.y_nm) for point in vertices}) < 3:
        return None
    return RRBObject(
        object_type="Polygon",
        style="",
        layer=layer,
        additional_layers="",
        object_id=str(object_id),
        group_id="",
        start_id="",
        end_id="",
        position=vertices[0],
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
        vertices=[RRBVertex(point=point) for point in vertices],
    )


def should_skip_redundant_footprint_circle(graphic: GraphicPrimitive, footprint: Footprint | None) -> bool:
    if footprint is None:
        return False
    if graphic.kind != "fp_circle" or graphic.layer not in {"F.SilkS", "B.SilkS"}:
        return False
    silkscreen_line_count = sum(
        1
        for item in footprint.graphics
        if item.kind == "fp_line" and item.layer == graphic.layer
    )
    if silkscreen_line_count >= 100:
        return True
    silkscreen_circle_count = sum(
        1
        for item in footprint.graphics
        if item.kind == "fp_circle" and item.layer == graphic.layer
    )
    return silkscreen_line_count == 0 and silkscreen_circle_count == 1 and len(footprint.pads) >= 8


def board_graphic_text_to_rrb_decision(
    graphic: GraphicPrimitive,
    object_id: int,
    options: WriterOptions | None = None,
) -> TextNativeDecision:
    include_fabrication_text = options.include_fabrication_text if options is not None else False
    layer = text_layer_to_plus(graphic.layer, include_fabrication_text=include_fabrication_text)
    if layer is None and graphic.layer in {"F.Fab", "B.Fab"}:
        return TextNativeDecision(
            object=None,
            diagnostics=[
                diagnostic(
                    "KXP735_TEXT_OMITTED_FAB",
                    Severity.INFO,
                    "Omitted KiCad fabrication-layer text by default; enable fabrication text to include it in the ExpressPCB output.",
                    graphic_id=graphic.id,
                    layer=graphic.layer,
                )
            ],
        )
    if layer is None or not graphic.text:
        return TextNativeDecision(object=None, diagnostics=[])
    position, rotation_deg, size_nm, thickness_nm = parse_graphic_text_style(graphic)
    if position is None:
        return TextNativeDecision(object=None, diagnostics=[])
    mirrored = graphic_text_is_mirrored(graphic)
    native_text = RRBObject(
        object_type="Text",
        style="",
        layer=layer,
        additional_layers="",
        object_id=str(object_id),
        group_id="",
        start_id="",
        end_id="",
        position=position,
        size=size_nm,
        thickness_nm=thickness_nm,
        angle_deg=approximate_text_angle_for_express(rotation_deg, mirrored=mirrored),
        sweep_angle_deg=None,
        clearance_nm=None,
        text=graphic.text,
        font_name="Classic",
        font_height_nm=size_nm.height_nm if size_nm else None,
        hole_diameter_nm=None,
        data="",
    )
    diagnostics = []
    if is_promoted_text_layer(graphic.layer, native_text.layer):
        diagnostics.append(
            diagnostic(
                "KXP717_TEXT_LAYER_APPROXIMATED",
                Severity.WARNING,
                "Promoted KiCad text onto an ExpressPCB visible text layer to preserve board labeling in experimental Plus output.",
                graphic_id=graphic.id,
                source_layer=graphic.layer,
                target_layer=native_text.layer,
            )
        )
    if mirrored:
        diagnostics.append(
            diagnostic(
                "KXP733_TEXT_MIRROR_APPROXIMATED",
                Severity.INFO,
                "Approximated mirrored KiCad text using a same-side ExpressPCB text object without a separately verified mirror flag.",
                graphic_id=graphic.id,
                source_layer=graphic.layer,
                target_layer=native_text.layer,
            )
        )
    return TextNativeDecision(object=native_text, diagnostics=diagnostics)


def parse_graphic_text_style(graphic: GraphicPrimitive) -> tuple[Point | None, float, Size | None, int | None]:
    raw = graphic.source.raw
    if not isinstance(raw, list):
        return None, 0.0, None, graphic.width_nm
    at = find_raw_child(raw, "at")
    effects = find_raw_child(raw, "effects")
    font = find_raw_child(effects, "font") if effects else None
    size = find_raw_child(font, "size") if font else None
    thickness = find_raw_child(font, "thickness") if font else None
    position = None
    rotation_deg = 0.0
    if at and len(at) >= 3:
        position = Point(x_nm=mm_token_to_nm(at[1]), y_nm=mm_token_to_nm(at[2]))
        if len(at) > 3:
            rotation_deg = float(at[3])
    size_nm = None
    if size and len(size) >= 3:
        size_nm = Size(width_nm=mm_token_to_nm(size[1]), height_nm=mm_token_to_nm(size[2]))
    thickness_nm = graphic.width_nm
    if thickness and len(thickness) >= 2:
        thickness_nm = mm_token_to_nm(thickness[1])
    return position, rotation_deg, size_nm, thickness_nm


def find_raw_child(node: object, name: str) -> list | None:
    if not isinstance(node, list):
        return None
    for item in node[1:]:
        if isinstance(item, list) and item and item[0] == name:
            return item
    return None


def graphic_text_is_mirrored(graphic: GraphicPrimitive) -> bool:
    effects = find_raw_child(graphic.source.raw, "effects")
    justify = find_raw_child(effects, "justify") if effects else None
    return bool(justify and any(str(item) == "mirror" for item in justify[1:]))


def mm_token_to_nm(value: object) -> int:
    return int(round(float(str(value)) * 1_000_000))


def line_rrb_object(start: Point, end: Point, object_id: int, layer: str, thickness_nm: int | None) -> RRBObject:
    return RRBObject(
        object_type="Line",
        style="",
        layer=layer,
        additional_layers="",
        object_id=str(object_id),
        group_id="",
        start_id="",
        end_id="",
        position=start,
        size=Size(width_nm=end.x_nm - start.x_nm, height_nm=end.y_nm - start.y_nm),
        thickness_nm=thickness_nm,
        angle_deg=None,
        sweep_angle_deg=None,
        clearance_nm=None,
        text="",
        font_name="",
        font_height_nm=None,
        hole_diameter_nm=None,
        data="",
        raw={"Right": "", "Bottom": ""},
    )


def rectangle_rrb_object(
    position: Point,
    size: Size,
    object_id: int,
    layer: str,
    group_id: str = "",
    *,
    style: str = "",
) -> RRBObject:
    return RRBObject(
        object_type="Rectangle",
        style=style,
        layer=layer,
        additional_layers="",
        object_id=str(object_id),
        group_id=group_id,
        start_id="",
        end_id="",
        position=position,
        size=size,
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


def path_to_trace_objects(points: list[Point], first_object_id: int, layer: str, thickness_nm: int) -> list[RRBObject]:
    objects: list[RRBObject] = []
    point_ids: list[str] = []
    for index, point in enumerate(points):
        point_id = str(first_object_id + index)
        point_ids.append(point_id)
        objects.append(
            RRBObject(
                object_type="Point",
                style="",
                layer=layer,
                additional_layers="",
                object_id=point_id,
                group_id="",
                start_id="",
                end_id="",
                position=point,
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
            )
        )
    trace_base = first_object_id + len(points)
    for index in range(len(points) - 1):
        objects.append(
            RRBObject(
                object_type="Trace",
                style="",
                layer=layer,
                additional_layers="",
                object_id=str(trace_base + index),
                group_id="",
                start_id=point_ids[index],
                end_id=point_ids[index + 1],
                position=None,
                size=None,
                thickness_nm=thickness_nm,
                angle_deg=None,
                sweep_angle_deg=None,
                clearance_nm=None,
                text="",
                font_name="",
                font_height_nm=None,
                hole_diameter_nm=None,
                data="",
            )
        )
    return objects


def polyline_to_line_objects(points: list[Point], first_object_id: int, layer: str, thickness_nm: int | None) -> list[RRBObject]:
    objects: list[RRBObject] = []
    for index in range(len(points) - 1):
        start = points[index]
        end = points[index + 1]
        objects.append(line_rrb_object(start, end, first_object_id + index, layer, thickness_nm))
    return objects


def approximate_circle_points(center: Point, edge: Point, segments: int = 48) -> list[Point]:
    radius = math.hypot(edge.x_nm - center.x_nm, edge.y_nm - center.y_nm)
    if radius <= 0:
        return [center]
    vertices: list[Point] = []
    for index in range(segments):
        angle = 2 * math.pi * index / segments
        vertices.append(
            Point(
                x_nm=int(round(center.x_nm + radius * math.cos(angle))),
                y_nm=int(round(center.y_nm + radius * math.sin(angle))),
            )
        )
    vertices.append(vertices[0])
    return vertices


def approximate_arc_points(start: Point, mid: Point, end: Point, segments: int = 24) -> list[Point] | None:
    circle = circle_from_points(start, mid, end)
    if circle is None:
        return None
    center_x, center_y, radius = circle
    start_angle = math.atan2(start.y_nm - center_y, start.x_nm - center_x)
    mid_angle = math.atan2(mid.y_nm - center_y, mid.x_nm - center_x)
    end_angle = math.atan2(end.y_nm - center_y, end.x_nm - center_x)
    sweep = normalize_arc_sweep(start_angle, mid_angle, end_angle)
    vertices: list[Point] = []
    for index in range(segments + 1):
        angle = start_angle + sweep * index / segments
        vertices.append(
            Point(
                x_nm=int(round(center_x + radius * math.cos(angle))),
                y_nm=int(round(center_y + radius * math.sin(angle))),
            )
        )
    return vertices


def circle_from_points(start: Point, mid: Point, end: Point) -> tuple[float, float, float] | None:
    ax = float(start.x_nm)
    ay = float(start.y_nm)
    bx = float(mid.x_nm)
    by = float(mid.y_nm)
    cx = float(end.x_nm)
    cy = float(end.y_nm)
    determinant = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if determinant == 0:
        return None
    ux = (
        (ax * ax + ay * ay) * (by - cy)
        + (bx * bx + by * by) * (cy - ay)
        + (cx * cx + cy * cy) * (ay - by)
    ) / determinant
    uy = (
        (ax * ax + ay * ay) * (cx - bx)
        + (bx * bx + by * by) * (ax - cx)
        + (cx * cx + cy * cy) * (bx - ax)
    ) / determinant
    radius = math.hypot(ax - ux, ay - uy)
    return ux, uy, radius


def normalize_arc_sweep(start_angle: float, mid_angle: float, end_angle: float) -> float:
    ccw_mid = normalize_angle(mid_angle - start_angle)
    ccw_end = normalize_angle(end_angle - start_angle)
    if ccw_mid <= ccw_end:
        return ccw_end
    cw_mid = normalize_angle(start_angle - mid_angle)
    cw_end = normalize_angle(start_angle - end_angle)
    return -cw_end if cw_mid <= cw_end else ccw_end


def normalize_angle(angle: float) -> float:
    while angle < 0:
        angle += 2 * math.pi
    while angle >= 2 * math.pi:
        angle -= 2 * math.pi
    return angle
