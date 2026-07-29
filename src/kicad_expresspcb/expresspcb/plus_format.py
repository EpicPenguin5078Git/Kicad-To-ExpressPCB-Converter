from __future__ import annotations

import csv
import gzip
import io
import re
import struct
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from kicad_expresspcb.ir.geometry import Point, Size
from kicad_expresspcb.units import mm_to_nm, nm_to_mm


RRB_GZIP_SIGNATURE = b"\x1f\x8b\x08"
RRB_WRAPPER_PREFIX = bytes.fromhex("c0da000004000000000000000000000000000000")
INCH_TO_NM = 25_400_000
POINT_PATTERN = re.compile(r"\(([^,()]+),([^,()]+)(?:,([^()]+))?\)")
DEFAULT_RRB_COLUMNS = [
    "Type",
    "Style",
    "Layer",
    "Additional Layers",
    "Id",
    "GroupId",
    "StartId",
    "EndId",
    "X",
    "Y",
    "Width",
    "Height",
    "Right",
    "Bottom",
    "Thickness",
    "Angle",
    "SweepAngle",
    "Clearance",
    "SchematicId",
    "PartValue",
    "Text",
    "FontName",
    "FontHeight",
    "HoleDiameter",
    "Data",
    "DisplayOrder",
    "ThirdPartyData",
]


@dataclass(slots=True)
class RRBVertex:
    point: Point
    angle_deg: float | None = None


@dataclass(slots=True)
class RRBObject:
    object_type: str
    style: str
    layer: str
    additional_layers: str
    object_id: str
    group_id: str
    start_id: str
    end_id: str
    position: Point | None
    size: Size | None
    thickness_nm: int | None
    angle_deg: float | None
    sweep_angle_deg: float | None
    clearance_nm: int | None
    text: str
    font_name: str
    font_height_nm: int | None
    hole_diameter_nm: int | None
    data: str
    vertices: list[RRBVertex] = field(default_factory=list)
    raw: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class RRBTraceLink:
    trace: RRBObject
    start: RRBObject | None
    end: RRBObject | None


@dataclass(slots=True)
class RRBGroup:
    group_id: str
    group_rows: list[RRBObject] = field(default_factory=list)
    children: list[RRBObject] = field(default_factory=list)


@dataclass(slots=True)
class RRBModel:
    settings: dict[str, str]
    objects: list[RRBObject]
    type_counts: dict[str, int]
    layer_counts: dict[str, int]
    groups: list[RRBGroup]
    traces: list[RRBTraceLink]
    board_outline: list[RRBObject]
    pads: list[RRBObject]
    vias: list[RRBObject]
    polygons: list[RRBObject]
    rectangles: list[RRBObject]
    lines: list[RRBObject]
    texts: list[RRBObject]
    unresolved_references: list[dict[str, str]]

    def to_dict(self) -> dict[str, object]:
        return {
            "settings": self.settings,
            "type_counts": self.type_counts,
            "layer_counts": self.layer_counts,
            "type_summaries": self.type_summaries(),
            "trace_summary": self.trace_summary(),
            "group_summary": self.group_summary(),
            "polygon_summaries": self.polygon_summaries(),
            "groups": [
                {
                    "group_id": group.group_id,
                    "missing_group_row": not group.group_rows,
                    "group_row_ids": [row.object_id for row in group.group_rows if row.object_id],
                    "parent_group_ids": sorted({row.group_id for row in group.group_rows if row.group_id}, key=group_sort_key),
                    "child_ids": [row.object_id for row in group.children if row.object_id],
                    "child_types": dict(Counter(row.object_type for row in group.children if row.object_type)),
                    "child_layers": dict(Counter(row.layer for row in group.children if row.layer)),
                    "child_group_ids": sorted({row.object_id for row in group.children if row.object_type == "Group" and row.object_id}, key=group_sort_key),
                }
                for group in self.groups
            ],
            "traces": [
                {
                    "trace_id": link.trace.object_id,
                    "layer": link.trace.layer,
                    "start_id": link.trace.start_id,
                    "end_id": link.trace.end_id,
                    "start_position_nm": serialize_point_dict(link.start.position) if link.start else None,
                    "end_position_nm": serialize_point_dict(link.end.position) if link.end else None,
                    "thickness_nm": link.trace.thickness_nm,
                }
                for link in self.traces
            ],
            "board_outline_ids": [item.object_id for item in self.board_outline if item.object_id],
            "pad_ids": [item.object_id for item in self.pads if item.object_id],
            "via_ids": [item.object_id for item in self.vias if item.object_id],
            "polygon_ids": [item.object_id for item in self.polygons if item.object_id],
            "rectangle_ids": [item.object_id for item in self.rectangles if item.object_id],
            "line_ids": [item.object_id for item in self.lines if item.object_id],
            "text_ids": [item.object_id for item in self.texts if item.object_id],
            "unresolved_references": self.unresolved_references,
        }

    def trace_summary(self) -> dict[str, object]:
        resolved_count = sum(1 for link in self.traces if link.start is not None and link.end is not None)
        point_target_ids = sorted(
            {
                endpoint.object_id
                for link in self.traces
                for endpoint in (link.start, link.end)
                if endpoint is not None and endpoint.object_type == "Point" and endpoint.object_id
            },
            key=group_sort_key,
        )
        return {
            "count": len(self.traces),
            "resolved_count": resolved_count,
            "unresolved_count": len(self.traces) - resolved_count,
            "layer_counts": dict(Counter(link.trace.layer for link in self.traces if link.trace.layer)),
            "point_target_count": len(point_target_ids),
            "point_target_ids_preview": point_target_ids[:10],
        }

    def group_summary(self) -> dict[str, object]:
        signature_counts = Counter(group_signature(group) for group in self.groups)
        nested_group_count = sum(1 for group in self.groups if any(child.object_type == "Group" for child in group.children))
        missing_group_row_ids = sorted([group.group_id for group in self.groups if not group.group_rows], key=group_sort_key)
        return {
            "count": len(self.groups),
            "with_group_rows": sum(1 for group in self.groups if group.group_rows),
            "missing_group_row_count": len(missing_group_row_ids),
            "missing_group_row_ids": missing_group_row_ids,
            "nested_group_count": nested_group_count,
            "signature_counts": [
                {
                    "child_types": dict(signature),
                    "count": count,
                }
                for signature, count in sorted(signature_counts.items(), key=lambda item: (-item[1], item[0]))
            ],
        }

    def polygon_summaries(self) -> list[dict[str, object]]:
        return [
            {
                "id": polygon.object_id,
                "style": polygon.style,
                "layer": polygon.layer,
                "vertex_count": len(polygon.vertices),
                "bbox_nm": point_bounds([vertex.point for vertex in polygon.vertices]),
            }
            for polygon in self.polygons
        ]

    def type_summaries(self) -> list[dict[str, object]]:
        objects_by_type: dict[str, list[RRBObject]] = defaultdict(list)
        for obj in self.objects:
            objects_by_type[obj.object_type].append(obj)
        trace_target_ids = {
            endpoint.object_id
            for link in self.traces
            for endpoint in (link.start, link.end)
            if endpoint is not None and endpoint.object_id
        }
        group_target_counts = Counter(child.group_id for group in self.groups for child in group.children if child.group_id)
        summaries = []
        for object_type in sorted(objects_by_type):
            objects = objects_by_type[object_type]
            summaries.append(
                {
                    "type": object_type,
                    "count": len(objects),
                    "layer_counts": dict(Counter(obj.layer for obj in objects if obj.layer)),
                    "grouped_count": sum(1 for obj in objects if obj.group_id),
                    "referenced_by_trace_endpoint_count": sum(1 for obj in objects if obj.object_id and obj.object_id in trace_target_ids),
                    "referenced_as_group_target_count": sum(1 for obj in objects if obj.object_id and obj.object_id in group_target_counts),
                    "with_vertices_count": sum(1 for obj in objects if obj.vertices),
                    "with_text_count": sum(1 for obj in objects if obj.text),
                    "sample_ids": [obj.object_id for obj in objects[:5] if obj.object_id],
                    "likely_role": infer_type_role(object_type, objects, trace_target_ids, group_target_counts),
                }
            )
        return summaries


@dataclass(slots=True)
class RRBFile:
    path: Path
    wrapper_header: bytes
    gzip_offset: int
    text: str
    banner: str
    settings: dict[str, str]
    columns: list[str]
    rows: list[dict[str, str]]
    objects: list[RRBObject]
    model: RRBModel

    @property
    def type_counts(self) -> dict[str, int]:
        return dict(Counter(obj.object_type for obj in self.objects if obj.object_type))


def read_rrb(path: Path | str) -> RRBFile:
    path = Path(path)
    data = path.read_bytes()
    gzip_offset = data.find(RRB_GZIP_SIGNATURE)
    if gzip_offset < 0:
        raise ValueError(f"No embedded gzip payload found in {path.name}")
    wrapper_header = data[:gzip_offset]
    text = gzip.decompress(data[gzip_offset:]).decode("utf-8", errors="replace")
    banner, settings, columns, rows = parse_rrb_text(text)
    objects = [parse_rrb_row(row) for row in rows]
    model = build_rrb_model(settings, objects)
    return RRBFile(
        path=path,
        wrapper_header=wrapper_header,
        gzip_offset=gzip_offset,
        text=text,
        banner=banner,
        settings=settings,
        columns=columns,
        rows=rows,
        objects=objects,
        model=model,
    )


def build_rrb_model(settings: dict[str, str], objects: list[RRBObject]) -> RRBModel:
    id_map = {obj.object_id: obj for obj in objects if obj.object_id}
    type_counts = dict(Counter(obj.object_type for obj in objects if obj.object_type))
    layer_counts = dict(Counter(obj.layer for obj in objects if obj.layer))
    unresolved_references: list[dict[str, str]] = []

    group_rows_by_id: dict[str, list[RRBObject]] = defaultdict(list)
    child_rows_by_group_id: dict[str, list[RRBObject]] = defaultdict(list)
    for obj in objects:
        if obj.object_type == "Group" and obj.object_id:
            group_rows_by_id[obj.object_id].append(obj)
        if obj.group_id:
            child_rows_by_group_id[obj.group_id].append(obj)
    for group_id, children in child_rows_by_group_id.items():
        if group_id in group_rows_by_id:
            continue
        for child in children:
            unresolved_references.append({"object_id": child.object_id, "reference_field": "GroupId", "missing_id": group_id})
    all_group_ids = sorted(set(group_rows_by_id) | set(child_rows_by_group_id), key=group_sort_key)
    groups = [
        RRBGroup(group_id=group_id, group_rows=group_rows_by_id.get(group_id, []), children=child_rows_by_group_id.get(group_id, []))
        for group_id in all_group_ids
    ]

    traces: list[RRBTraceLink] = []
    for obj in objects:
        if obj.object_type != "Trace":
            continue
        start = id_map.get(obj.start_id) if obj.start_id else None
        end = id_map.get(obj.end_id) if obj.end_id else None
        if obj.start_id and start is None:
            unresolved_references.append({"object_id": obj.object_id, "reference_field": "StartId", "missing_id": obj.start_id})
        if obj.end_id and end is None:
            unresolved_references.append({"object_id": obj.object_id, "reference_field": "EndId", "missing_id": obj.end_id})
        traces.append(RRBTraceLink(trace=obj, start=start, end=end))

    board_outline = [obj for obj in objects if obj.object_type == "Polygon" and obj.style == "Outline"]
    polygons = [obj for obj in objects if obj.object_type == "Polygon"]
    pads = [obj for obj in objects if obj.object_type == "Pad" and obj.style != "Via"]
    vias = [obj for obj in objects if obj.object_type == "Pad" and obj.style == "Via"]
    rectangles = [obj for obj in objects if obj.object_type == "Rectangle"]
    lines = [obj for obj in objects if obj.object_type == "Line"]
    texts = [obj for obj in objects if obj.object_type == "Text"]

    return RRBModel(
        settings=dict(settings),
        objects=list(objects),
        type_counts=type_counts,
        layer_counts=layer_counts,
        groups=groups,
        traces=traces,
        board_outline=board_outline,
        pads=pads,
        vias=vias,
        polygons=polygons,
        rectangles=rectangles,
        lines=lines,
        texts=texts,
        unresolved_references=unresolved_references,
    )


def parse_rrb_text(text: str) -> tuple[str, dict[str, str], list[str], list[dict[str, str]]]:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")
    if not lines or not lines[0].startswith("; ExpressPCB Plus printed circuit board"):
        raise ValueError("Unexpected ExpressPCB Plus banner")
    banner = lines[0]
    settings: dict[str, str] = {}
    data_start = None
    for index, line in enumerate(lines[1:], start=1):
        if line == "[Data]":
            data_start = index + 1
            break
        if "=" in line:
            key, value = line.split("=", 1)
            settings[key] = value
    if data_start is None:
        raise ValueError("Missing [Data] section in .rrb payload")
    nonempty_data_lines = [line for line in lines[data_start:] if line != ""]
    if not nonempty_data_lines:
        return banner, settings, [], []
    reader = csv.reader(io.StringIO("\n".join(nonempty_data_lines)), delimiter="\t")
    parsed = list(reader)
    columns = trim_trailing_empty(parsed[0])
    rows = []
    for row in parsed[1:]:
        trimmed = trim_or_pad_row(row, len(columns))
        rows.append(dict(zip(columns, trimmed)))
    return banner, settings, columns, rows


def parse_rrb_row(row: dict[str, str]) -> RRBObject:
    position = parse_point(row.get("X", ""), row.get("Y", ""))
    size = parse_size(row.get("Width", ""), row.get("Height", ""))
    if row.get("Type", "") == "Line" and position is not None:
        end = parse_point(row.get("Right", ""), row.get("Bottom", ""))
        if end is not None:
            size = Size(width_nm=end.x_nm - position.x_nm, height_nm=end.y_nm - position.y_nm)
    return RRBObject(
        object_type=row.get("Type", ""),
        style=row.get("Style", ""),
        layer=row.get("Layer", ""),
        additional_layers=row.get("Additional Layers", ""),
        object_id=row.get("Id", ""),
        group_id=row.get("GroupId", ""),
        start_id=row.get("StartId", ""),
        end_id=row.get("EndId", ""),
        position=position,
        size=size,
        thickness_nm=parse_length(row.get("Thickness", "")),
        angle_deg=parse_float(row.get("Angle", "")),
        sweep_angle_deg=parse_float(row.get("SweepAngle", "")),
        clearance_nm=parse_length(row.get("Clearance", "")),
        text=row.get("Text", ""),
        font_name=row.get("FontName", ""),
        font_height_nm=parse_length(row.get("FontHeight", "")),
        hole_diameter_nm=parse_length(row.get("HoleDiameter", "")),
        data=row.get("Data", ""),
        vertices=parse_vertices(row.get("Data", "")),
        raw=row,
    )


def serialize_rrb_text(
    settings: dict[str, str],
    rows: list[dict[str, str]],
    *,
    banner: str = "; ExpressPCB Plus printed circuit board",
    columns: list[str] | None = None,
) -> str:
    selected_columns = list(columns or DEFAULT_RRB_COLUMNS)
    buffer = io.StringIO()
    buffer.write(banner)
    buffer.write("\r\n")
    for key, value in settings.items():
        buffer.write(f"{key}={value}\r\n")
    buffer.write("[Data]\r\n")
    writer = csv.writer(buffer, delimiter="\t", lineterminator="\r\n")
    writer.writerow(selected_columns)
    for row in rows:
        writer.writerow([row.get(column, "") for column in selected_columns])
    return buffer.getvalue()


def build_rrb_bytes(text: str, *, wrapper_prefix: bytes = RRB_WRAPPER_PREFIX) -> bytes:
    compressed = gzip.compress(text.encode("utf-8"))
    return wrapper_prefix + struct.pack("<I", len(compressed)) + compressed


def row_from_object(obj: RRBObject, *, columns: list[str] | None = None) -> dict[str, str]:
    row = {column: "" for column in (columns or DEFAULT_RRB_COLUMNS)}
    row.update(
        {
            "Type": obj.object_type,
            "Style": obj.style,
            "Layer": obj.layer,
            "Additional Layers": obj.additional_layers,
            "Id": obj.object_id,
            "GroupId": obj.group_id,
            "StartId": obj.start_id,
            "EndId": obj.end_id,
            "Thickness": serialize_length(obj.thickness_nm),
            "Angle": serialize_float(obj.angle_deg),
            "SweepAngle": serialize_float(obj.sweep_angle_deg),
            "Clearance": serialize_length(obj.clearance_nm),
            "Text": obj.text,
            "FontName": obj.font_name,
            "FontHeight": serialize_length(obj.font_height_nm),
            "HoleDiameter": serialize_length(obj.hole_diameter_nm),
            "Data": obj.data or serialize_vertices(obj.vertices),
        }
    )
    if obj.position is not None:
        row["X"] = serialize_length(obj.position.x_nm)
        row["Y"] = serialize_length(obj.position.y_nm)
    if obj.object_type == "Line" and obj.position is not None and obj.size is not None:
        row["Right"] = serialize_length(obj.position.x_nm + obj.size.width_nm)
        row["Bottom"] = serialize_length(obj.position.y_nm + obj.size.height_nm)
        row["Width"] = ""
        row["Height"] = ""
    elif obj.size is not None:
        row["Width"] = serialize_length(obj.size.width_nm)
        row["Height"] = serialize_length(obj.size.height_nm)
    return row


def parse_length(value: str) -> int | None:
    cleaned = value.strip()
    if not cleaned:
        return None
    if cleaned.endswith(" mm"):
        return mm_to_nm(float(cleaned[:-3]))
    if cleaned.endswith(" in"):
        return int(round(float(cleaned[:-3]) * INCH_TO_NM))
    return None


def serialize_length(value_nm: int | None) -> str:
    if value_nm is None:
        return ""
    value_in = value_nm / INCH_TO_NM
    return f"{value_in:.6f}".rstrip("0").rstrip(".") + " in"


def parse_float(value: str) -> float | None:
    cleaned = value.strip().replace("Â°", "").replace("°", "")
    if not cleaned:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def serialize_float(value: float | None) -> str:
    if value is None:
        return ""
    return f"{value:.6f}".rstrip("0").rstrip(".")


def parse_point(x_value: str, y_value: str) -> Point | None:
    x_nm = parse_length(x_value)
    y_nm = parse_length(y_value)
    if x_nm is None or y_nm is None:
        return None
    return Point(x_nm=x_nm, y_nm=y_nm)


def parse_size(width_value: str, height_value: str) -> Size | None:
    width_nm = parse_length(width_value)
    height_nm = parse_length(height_value)
    if width_nm is None or height_nm is None:
        return None
    return Size(width_nm=width_nm, height_nm=height_nm)


def parse_vertices(data: str) -> list[RRBVertex]:
    vertices: list[RRBVertex] = []
    for match in POINT_PATTERN.finditer(data):
        x_nm = parse_length(match.group(1).strip())
        y_nm = parse_length(match.group(2).strip())
        if x_nm is None or y_nm is None:
            continue
        angle_deg = parse_float(match.group(3).strip()) if match.group(3) else None
        vertices.append(RRBVertex(point=Point(x_nm=x_nm, y_nm=y_nm), angle_deg=angle_deg))
    return vertices


def serialize_vertices(vertices: list[RRBVertex]) -> str:
    chunks: list[str] = []
    for vertex in vertices:
        if vertex.angle_deg is None:
            chunks.append(f"({serialize_length(vertex.point.x_nm)},{serialize_length(vertex.point.y_nm)})")
        else:
            chunks.append(
                f"({serialize_length(vertex.point.x_nm)},{serialize_length(vertex.point.y_nm)},{serialize_float(vertex.angle_deg)}°)"
            )
    return "".join(chunks)


def trim_trailing_empty(values: list[str]) -> list[str]:
    trimmed = list(values)
    while trimmed and trimmed[-1] == "":
        trimmed.pop()
    return trimmed


def trim_or_pad_row(values: list[str], target_len: int) -> list[str]:
    trimmed = list(values[:target_len])
    if len(trimmed) < target_len:
        trimmed.extend([""] * (target_len - len(trimmed)))
    return trimmed


def serialize_point_dict(point: Point | None) -> dict[str, int] | None:
    if point is None:
        return None
    return {"x_nm": point.x_nm, "y_nm": point.y_nm}


def group_sort_key(value: str) -> tuple[int, str]:
    return (0, f"{int(value):012d}") if value.isdigit() else (1, value)


def group_signature(group: RRBGroup) -> tuple[tuple[str, int], ...]:
    return tuple(sorted(Counter(child.object_type for child in group.children if child.object_type).items()))


def infer_type_role(
    object_type: str,
    objects: list[RRBObject],
    trace_target_ids: set[str],
    group_target_counts: Counter[str],
) -> str:
    trace_ref_count = sum(1 for obj in objects if obj.object_id and obj.object_id in trace_target_ids)
    group_ref_count = sum(1 for obj in objects if obj.object_id and obj.object_id in group_target_counts)
    if object_type == "Group":
        return "container"
    if trace_ref_count == len(objects) and trace_ref_count > 0:
        return "trace_control"
    if trace_ref_count > 0:
        return "mixed_drawable_and_trace_anchor"
    if group_ref_count > 0:
        return "group_anchor"
    return "drawable"


def point_bounds(points: list[Point]) -> dict[str, int] | None:
    if not points:
        return None
    xs = [point.x_nm for point in points]
    ys = [point.y_nm for point in points]
    return {
        "min_x_nm": min(xs),
        "min_y_nm": min(ys),
        "max_x_nm": max(xs),
        "max_y_nm": max(ys),
    }


def settings_for_minimal_rrb(*, application_version: str = "3.0.5", copper_layers: str = "2") -> dict[str, str]:
    return {
        "ApplicationVersion": application_version,
        "FileVersion": "4.0",
        "PartNumber": "",
        "Revision": "",
        "CopperLayers": copper_layers,
        "PlatedHoles": "True",
        "TopSilkscreen": "True",
        "TopSolderMask": "True",
        "TopSolderPaste": "True",
        "BottomSolderMask": "True",
        "BottomSolderPaste": "True",
        "ClearanceMinimum": "0.008 in",
        "EdgeClearanceMinimum": "0.01 in",
        "ThicknessMinimum": "0.008 in",
        "TraceClearanceDefault": "0.01 in",
        "PadClearanceDefault": "0.01 in",
        "ThermalReliefThickness": "0.012 in",
        "AutoViaPadDiameter": "0.031323 in",
        "AutoViaHoleDiameter": "0.014 in",
        "HoleDiameterMaximum": "0.25 in",
        "HolePadMarginMinumum": "0.01 in",
        "HoleViaPadMarginMinumum": "0.008 in",
        "SpaceBetweenHolesMinumum": "0.01 in",
        "OriginOffsetX": "0 in",
        "OriginOffsetY": "0 in",
        "PoursSelectable": "True",
        "ImagesInBackgroundSelectable": "True",
        "ShowThermalConnectionWarning": "False",
        "TextClearanceIsRectangular": "False",
        "TopAnnotation": "False",
        "BottomAnnotation": "False",
        "InnerLayerUpperConnectionLabel": "",
        "InnerLayerLowerConnectionLabel": "",
    }


def infer_board_size_mm(vertices: list[RRBVertex]) -> tuple[float, float] | None:
    if not vertices:
        return None
    xs = [vertex.point.x_nm for vertex in vertices]
    ys = [vertex.point.y_nm for vertex in vertices]
    return (nm_to_mm(max(xs) - min(xs)), nm_to_mm(max(ys) - min(ys)))
