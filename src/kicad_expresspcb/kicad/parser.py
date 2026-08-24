from __future__ import annotations

import math
from pathlib import Path
from typing import Iterable

from kicad_expresspcb.diagnostics import Severity, diagnostic
from kicad_expresspcb.ir.board import Board, Layer, Net, NetClass
from kicad_expresspcb.ir.objects import BoardText, Footprint, GraphicPrimitive, Pad, SourceContext, Track, UnsupportedObject, Via, Zone
from kicad_expresspcb.kicad.geometry import point_from_mm, size_from_mm
from kicad_expresspcb.kicad.sexpr import Atom, SExpr, atom_text, parse
from kicad_expresspcb.units import mm_to_nm


def parse_kicad_pcb(path: Path) -> Board:
    root = parse(path.read_text(encoding="utf-8").lstrip("\ufeff"))
    if head(root) != "kicad_pcb":
        raise ValueError("input is not a KiCad PCB file")
    board = Board(
        source_path=path,
        host=find_scalar(root, "host"),
        generator=find_scalar(root, "generator"),
        generator_version=find_scalar(root, "generator_version"),
        version=find_scalar(root, "version"),
        paper=find_scalar(root, "paper") or find_scalar(root, "page"),
        embedded_fonts=find_scalar(root, "embedded_fonts"),
        thickness_nm=find_thickness(root),
    )
    for child in children(root):
        label = head(child)
        if label == "layers":
            board.layers.extend(parse_layers(child))
        elif label == "net":
            board.nets.append(Net(code=int(atom(child, 1)), name=atom(child, 2)))
        elif label == "net_class":
            board.net_classes.append(parse_net_class(child))
        elif label in {"footprint", "module"}:
            board.footprints.append(parse_footprint(child, board))
        elif label == "segment":
            board.tracks.append(parse_track(child, "segment", board))
        elif label == "arc":
            board.tracks.append(parse_track(child, "arc", board))
        elif label == "via":
            board.vias.append(parse_via(child, board))
        elif label in {"gr_line", "gr_arc", "gr_rect", "gr_circle", "gr_poly", "gr_text"}:
            board.graphics.append(parse_graphic(child, board))
        elif label == "zone":
            board.zones.append(parse_zone(child, board))
        elif label not in {
            "generator",
            "generator_version",
            "host",
            "general",
            "paper",
            "page",
            "title_block",
            "setup",
            "layers",
            "version",
            "embedded_fonts",
        }:
            board.unsupported.append(
                UnsupportedObject(
                    id=f"unsupported-{len(board.unsupported)+1}",
                    kind=label or "unknown",
                    source=source_context(label or "unknown", child, path),
                    reason="Top-level node not yet modeled",
                )
            )
    if board.version and board.version.isdigit() and int(board.version) < 20211014:
        board.diagnostics.append(
            diagnostic(
                "KXP001_UNSUPPORTED_KICAD_VERSION",
                Severity.WARNING,
                f"Older KiCad format version detected: {board.version}",
            )
        )
    return board


def parse_layers(node: SExpr) -> list[Layer]:
    layers: list[Layer] = []
    for child in children(node):
        if len(child) >= 3 and isinstance(child[0], Atom):
            layers.append(Layer(ordinal=int(atom(child, 0)), name=atom(child, 1), kind=atom(child, 2)))
    return layers


def parse_net_class(node: SExpr) -> NetClass:
    clearances: dict[str, str] = {}
    for child in children(node):
        name = head(child)
        if name and len(child) > 1 and isinstance(child[1], Atom):
            values = [atom_text(item) for item in child[1:] if isinstance(item, Atom)]
            clearances[name] = " ".join(values)
    return NetClass(name=atom(node, 1), description=atom(node, 2), clearances=clearances)


def parse_footprint(node: SExpr, board: Board) -> Footprint:
    library_link = atom(node, 1)
    at = find_child(node, "at")
    position = point_from_mm(float(atom(at, 1)), float(atom(at, 2))) if at else point_from_mm(0, 0)
    rotation = float(atom(at, 3)) if at and len(at) > 3 else 0.0
    layer = find_scalar(node, "layer") or "unknown"
    footprint = Footprint(
        id=find_scalar(node, "uuid") or f"footprint-{len(board.footprints)+1}",
        library_link=library_link,
        reference=None,
        value=None,
        position=position,
        rotation_deg=rotation,
        layer=layer,
        source=source_context("footprint", node, board.source_path),
    )
    for child in children(node):
        label = head(child)
        if label == "property":
            key = atom(child, 1)
            value = atom(child, 2)
            if key == "Reference":
                footprint.reference = value
            elif key == "Value":
                footprint.value = value
            property_text = parse_property_text(child, board.source_path)
            if property_text is not None:
                footprint.texts.append(property_text)
        elif label == "fp_text":
            text = parse_fp_text(child, board.source_path)
            footprint.texts.append(text)
            text_kind = atom(child, 1)
            if text_kind == "reference" and footprint.reference is None:
                footprint.reference = text.text
            elif text_kind == "value" and footprint.value is None:
                footprint.value = text.text
        elif label in {"fp_line", "fp_arc", "fp_rect", "fp_circle", "fp_poly"}:
            footprint.graphics.append(parse_graphic(child, board, local_to=footprint.id))
    for child in iter_children(node, "pad"):
        footprint.pads.append(parse_pad(child, board, footprint))
    return footprint


def parse_pad(node: SExpr, board: Board, footprint: Footprint) -> Pad:
    at = find_child(node, "at")
    size = find_child(node, "size")
    drill = find_child(node, "drill")
    layers = find_child(node, "layers")
    net = find_child(node, "net")
    return Pad(
        id=find_scalar(node, "uuid") or f"{footprint.id}-pad-{atom(node, 1)}",
        number=atom(node, 1),
        kind=atom(node, 2),
        shape=atom(node, 3),
        position=point_from_mm(float(atom(at, 1)), float(atom(at, 2))) if at else point_from_mm(0, 0),
        size=size_from_mm(float(atom(size, 1)), float(atom(size, 2))) if size else size_from_mm(0, 0),
        drill_nm=parse_drill_nm(drill),
        drill_slot_nm=parse_drill_slot(drill),
        rotation_deg=float(atom(at, 3)) if at and len(at) > 3 else 0.0,
        layers=parse_atom_list(layers),
        net_name=atom(net, 2) if net and len(net) > 2 else None,
        source=source_context("pad", node, board.source_path),
    )


def parse_track(node: SExpr, kind: str, board: Board) -> Track:
    start = find_child(node, "start")
    end = find_child(node, "end")
    mid = find_child(node, "mid")
    return Track(
        id=find_scalar(node, "uuid") or f"{kind}-{len(board.tracks)+1}",
        kind=kind,
        layer=find_scalar(node, "layer") or "unknown",
        start=point_from_mm(float(atom(start, 1)), float(atom(start, 2))),
        end=point_from_mm(float(atom(end, 1)), float(atom(end, 2))),
        width_nm=mm_to_nm(float(find_scalar(node, "width") or 0)),
        net_name=resolve_net_name(find_scalar(node, "net"), board),
        mid=point_from_mm(float(atom(mid, 1)), float(atom(mid, 2))) if mid else None,
        source=source_context(kind, node, board.source_path),
    )


def parse_via(node: SExpr, board: Board) -> Via:
    at = find_child(node, "at")
    size = find_scalar(node, "size")
    drill = find_scalar(node, "drill")
    layers = find_child(node, "layers")
    return Via(
        id=find_scalar(node, "uuid") or f"via-{len(board.vias)+1}",
        position=point_from_mm(float(atom(at, 1)), float(atom(at, 2))),
        diameter_nm=mm_to_nm(float(size or 0)),
        drill_nm=mm_to_nm(float(drill)) if drill else None,
        layers=parse_atom_list(layers),
        net_name=resolve_net_name(find_scalar(node, "net"), board),
        source=source_context("via", node, board.source_path),
    )


def parse_graphic(node: SExpr, board: Board, local_to: str | None = None) -> GraphicPrimitive:
    label = head(node) or "graphic"
    points = []
    for name in ("start", "mid", "end", "center"):
        child = find_child(node, name)
        if child:
            points.append(point_from_mm(float(atom(child, 1)), float(atom(child, 2))))
    pts = find_child(node, "pts")
    if pts:
        for child in children(pts):
            if head(child) == "xy":
                points.append(point_from_mm(float(atom(child, 1)), float(atom(child, 2))))
    # KiCad 5 stored arcs as center + start + sweep angle.  KiCad 6+ stores
    # start + midpoint + end, which is the representation used by the IR.
    if label in {"gr_arc", "fp_arc"} and len(points) == 2:
        angle = find_scalar(node, "angle")
        if angle is not None:
            points = legacy_arc_points(points[0], points[1], float(angle))
    width = find_stroke_width(node)
    text = atom(node, 1) if label == "gr_text" else None
    return GraphicPrimitive(
        id=find_scalar(node, "uuid") or f"{label}-{len(board.graphics)+1}",
        kind=label,
        layer=find_scalar(node, "layer") or "unknown",
        points=points,
        width_nm=width,
        text=text,
        source=source_context(label, node, board.source_path),
        notes=[f"local_to={local_to}"] if local_to else [],
    )


def legacy_arc_points(center, start, sweep_deg: float):
    """Convert KiCad 5 center/start/angle arcs to start/mid/end points."""
    radians = math.radians(sweep_deg)
    dx = start.x_nm - center.x_nm
    dy = start.y_nm - center.y_nm

    def rotate(angle: float):
        cos_angle = math.cos(angle)
        sin_angle = math.sin(angle)
        return point_from_mm(
            (center.x_nm + dx * cos_angle - dy * sin_angle) / 1_000_000,
            (center.y_nm + dx * sin_angle + dy * cos_angle) / 1_000_000,
        )

    return [start, rotate(radians / 2), rotate(radians)]


def parse_zone(node: SExpr, board: Board) -> Zone:
    polygons = []
    for polygon in iter_children(node, "polygon"):
        pts = find_child(polygon, "pts")
        poly = []
        if pts:
            for child in children(pts):
                if head(child) == "xy":
                    poly.append(point_from_mm(float(atom(child, 1)), float(atom(child, 2))))
        if poly:
            polygons.append(poly)
    return Zone(
        id=find_scalar(node, "uuid") or f"zone-{len(board.zones)+1}",
        layer=find_scalar(node, "layer") or "unknown",
        net_name=resolve_net_name(find_scalar(node, "net"), board),
        polygons=polygons,
        source=source_context("zone", node, board.source_path),
        notes=parse_zone_notes(node),
    )


def parse_fp_text(node: SExpr, source_path: Path | None = None) -> BoardText:
    return build_text_object(
        node=node,
        kind="fp_text",
        text_value=atom(node, 2),
        default_id=f"fp-text-{atom(node, 1)}-{atom(node, 2)}",
        source_path=source_path,
    )


def parse_property_text(node: SExpr, source_path: Path | None = None) -> BoardText | None:
    value = atom(node, 2)
    if not value:
        return None
    if find_scalar(node, "hide") == "yes":
        return None
    if find_child(node, "at") is None:
        return None
    if find_scalar(node, "layer") is None:
        return None
    return build_text_object(
        node=node,
        kind="property",
        text_value=value,
        default_id=f"property-text-{atom(node, 1)}-{value}",
        source_path=source_path,
    )


def build_text_object(
    node: SExpr,
    kind: str,
    text_value: str,
    default_id: str,
    source_path: Path | None = None,
) -> BoardText:
    at = find_child(node, "at")
    effects = find_child(node, "effects")
    font = find_child(effects, "font") if effects else None
    size = find_child(font, "size") if font else None
    thickness = find_child(font, "thickness") if font else None
    justify = find_child(effects, "justify") if effects else None
    return BoardText(
        id=find_scalar(node, "uuid") or default_id,
        text=text_value,
        position=point_from_mm(float(atom(at, 1)), float(atom(at, 2))) if at else point_from_mm(0, 0),
        rotation_deg=float(atom(at, 3)) if at and len(at) > 3 else 0.0,
        layer=find_scalar(node, "layer") or "unknown",
        size_nm=size_from_mm(float(atom(size, 1)), float(atom(size, 2))) if size else None,
        thickness_nm=mm_to_nm(float(atom(thickness, 1))) if thickness else None,
        mirrored=justify is not None and any(isinstance(item, Atom) and atom_text(item) == "mirror" for item in justify[1:]),
        source=source_context(kind, node, source_path),
    )


def find_thickness(node: SExpr) -> int | None:
    setup = find_child(node, "setup")
    stackup = find_child(setup, "stackup") if setup else None
    if stackup:
        thickness = find_child(stackup, "thickness")
        if thickness:
            return mm_to_nm(float(atom(thickness, 1)))
    general = find_child(node, "general")
    if general:
        thickness = find_child(general, "thickness")
        if thickness:
            return mm_to_nm(float(atom(thickness, 1)))
    return None


def parse_drill_nm(node: SExpr | None) -> int | None:
    if not node:
        return None
    for item in node[1:]:
        if isinstance(item, Atom):
            try:
                return mm_to_nm(float(atom_text(item)))
            except ValueError:
                continue
    return None


def parse_drill_slot(node: SExpr | None):
    if not node:
        return None
    numeric: list[float] = []
    for item in node[1:]:
        if isinstance(item, Atom):
            try:
                numeric.append(float(atom_text(item)))
            except ValueError:
                continue
    if len(numeric) >= 2:
        return size_from_mm(numeric[0], numeric[1])
    return None


def resolve_net_name(net_code: str | None, board: Board) -> str | None:
    if net_code is None:
        return None
    try:
        code = int(net_code)
    except ValueError:
        return net_code
    for net in board.nets:
        if net.code == code:
            return net.name
    return net_code


def head(node: SExpr | None) -> str | None:
    if not node or not isinstance(node[0], Atom):
        return None
    return atom_text(node[0])


def atom(node: SExpr, index: int) -> str:
    item = node[index]
    if not isinstance(item, Atom):
        raise ValueError("expected atom")
    return atom_text(item)


def children(node: SExpr | None) -> Iterable[SExpr]:
    if not node:
        return []
    return [item for item in node[1:] if isinstance(item, list)]


def find_child(node: SExpr | None, name: str) -> SExpr | None:
    if not node:
        return None
    for child in children(node):
        if head(child) == name:
            return child
    return None


def iter_children(node: SExpr | None, name: str) -> Iterable[SExpr]:
    if not node:
        return []
    return [child for child in children(node) if head(child) == name]


def find_scalar(node: SExpr | None, name: str) -> str | None:
    child = find_child(node, name)
    if child and len(child) > 1 and isinstance(child[1], Atom):
        return atom(child, 1)
    return None


def find_stroke_width(node: SExpr) -> int | None:
    stroke = find_child(node, "stroke")
    width = find_child(stroke, "width") if stroke else None
    if width and len(width) > 1:
        return mm_to_nm(float(atom(width, 1)))
    width_scalar = find_scalar(node, "width")
    if width_scalar:
        return mm_to_nm(float(width_scalar))
    return None


def parse_atom_list(node: SExpr | None) -> list[str]:
    if not node:
        return []
    return [atom_text(item) for item in node[1:] if isinstance(item, Atom)]


def parse_zone_notes(node: SExpr) -> list[str]:
    notes = ["Zone conversion defaults to conservative fallback handling."]
    if find_child(node, "keepout"):
        notes.append("Zone includes keepout metadata.")
    if find_child(node, "filled_polygon") or find_child(node, "filled_areas_thickness"):
        notes.append("Zone contains fill-specific data not yet preserved as native target geometry.")
    return notes


def source_context(kind: str, node: SExpr, source_path: Path | None) -> SourceContext:
    return SourceContext(kind=kind, raw=to_plain(node), uuid=find_scalar(node, "uuid"), source_path=str(source_path) if source_path else None)


def to_plain(node: SExpr):
    result = []
    for item in node:
        if isinstance(item, Atom):
            result.append(atom_text(item))
        else:
            result.append(to_plain(item))
    return result
