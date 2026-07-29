from __future__ import annotations

import csv
import json
import math
from pathlib import Path

from kicad_expresspcb.diagnostics import Severity, diagnostic
from kicad_expresspcb.expresspcb.base import WriteResult, WriterOptions
from kicad_expresspcb.ir.board import Board
from kicad_expresspcb.units import nm_to_mm


class ExpressPCBNetlistWriter:
    def write(self, board: Board, output_path: Path, options: WriterOptions) -> WriteResult:
        output_dir = output_path if output_path.suffix == "" else output_path.parent
        output_dir.mkdir(parents=True, exist_ok=True)
        netlist_path = output_dir / "converted.net"
        placement_path = output_dir / "placement.csv"
        tracks_path = output_dir / "tracks.csv"
        vias_path = output_dir / "vias.csv"
        outline_path = output_dir / "board_outline.dxf"
        manifest_path = output_dir / "converted_manifest.json"

        write_netlist(board, netlist_path)
        write_placement(board, placement_path)
        write_tracks(board, tracks_path)
        write_vias(board, vias_path)
        write_outline(board, outline_path)

        manifest = {
            "netlist": str(netlist_path),
            "placement": str(placement_path),
            "tracks": str(tracks_path),
            "vias": str(vias_path),
            "board_outline": str(outline_path),
            "counts": {
                "footprints": len(board.footprints),
                "pads": sum(len(fp.pads) for fp in board.footprints),
                "tracks": len(board.tracks),
                "vias": len(board.vias),
                "outline_primitives": len([graphic for graphic in board.graphics if graphic.layer == "Edge.Cuts"]),
            },
        }
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        return WriteResult(
            output_path=netlist_path,
            artifacts=[netlist_path, placement_path, tracks_path, vias_path, outline_path, manifest_path],
            diagnostics=[
                diagnostic(
                    "KXP601_FALLBACK_NETLIST_OUTPUT",
                    Severity.WARNING,
                    "Produced fallback netlist and geometry artifacts instead of native ExpressPCB output.",
                )
            ],
            manifest=manifest,
        )


def write_netlist(board: Board, path: Path) -> None:
    lines = ["; ExpressPCB-compatible fallback netlist", "NETLIST"]
    net_map = {net.name: [] for net in board.nets}
    for footprint in sorted(board.footprints, key=lambda item: (item.reference or item.id, item.id)):
        ref = footprint.reference or footprint.id
        for pad in sorted(footprint.pads, key=lambda item: item.number):
            if pad.net_name:
                net_map.setdefault(pad.net_name, []).append(f"{ref}-{pad.number}")
    for net_name, members in sorted(net_map.items()):
        lines.append(f'NET "{net_name}"')
        for member in sorted(members):
            lines.append(f"  {member}")
        lines.append("ENDNET")
    lines.append("ENDNETLIST")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_placement(board: Board, path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["reference", "value", "footprint", "x_mm", "y_mm", "rotation_deg", "side"])
        for footprint in sorted(board.footprints, key=lambda item: (item.reference or item.id, item.id)):
            writer.writerow(
                [
                    footprint.reference or footprint.id,
                    footprint.value or "",
                    footprint.library_link,
                    nm_to_mm(footprint.position.x_nm),
                    nm_to_mm(footprint.position.y_nm),
                    footprint.rotation_deg,
                    "back" if footprint.layer.startswith("B.") else "front",
                ]
            )


def write_tracks(board: Board, path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "kind", "net", "layer", "start_x_mm", "start_y_mm", "end_x_mm", "end_y_mm", "width_mm"])
        for track in sorted(board.tracks, key=lambda item: (item.layer, item.net_name or "", item.id)):
            writer.writerow(
                [
                    track.id,
                    track.kind,
                    track.net_name or "",
                    track.layer,
                    nm_to_mm(track.start.x_nm),
                    nm_to_mm(track.start.y_nm),
                    nm_to_mm(track.end.x_nm),
                    nm_to_mm(track.end.y_nm),
                    nm_to_mm(track.width_nm),
                ]
            )


def write_vias(board: Board, path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "net", "x_mm", "y_mm", "diameter_mm", "drill_mm", "layers"])
        for via in sorted(board.vias, key=lambda item: (item.net_name or "", item.position.x_nm, item.position.y_nm, item.id)):
            writer.writerow(
                [
                    via.id,
                    via.net_name or "",
                    nm_to_mm(via.position.x_nm),
                    nm_to_mm(via.position.y_nm),
                    nm_to_mm(via.diameter_nm),
                    nm_to_mm(via.drill_nm),
                    ",".join(via.layers),
                ]
            )


def write_outline(board: Board, path: Path) -> None:
    lines = ["0", "SECTION", "2", "ENTITIES"]
    for graphic in sorted(
        [item for item in board.graphics if item.layer == "Edge.Cuts"],
        key=lambda item: (item.kind, item.id),
    ):
        if graphic.kind == "gr_line" and len(graphic.points) >= 2:
            start, end = graphic.points[0], graphic.points[-1]
            lines.extend(
                [
                    "0",
                    "LINE",
                    "8",
                    "Edge.Cuts",
                    "10",
                    str(nm_to_mm(start.x_nm)),
                    "20",
                    str(nm_to_mm(start.y_nm)),
                    "11",
                    str(nm_to_mm(end.x_nm)),
                    "21",
                    str(nm_to_mm(end.y_nm)),
                ]
            )
        elif graphic.kind == "gr_circle" and len(graphic.points) >= 2:
            center, edge = graphic.points[0], graphic.points[-1]
            radius = math.hypot(edge.x_nm - center.x_nm, edge.y_nm - center.y_nm)
            lines.extend(
                [
                    "0",
                    "CIRCLE",
                    "8",
                    "Edge.Cuts",
                    "10",
                    str(nm_to_mm(center.x_nm)),
                    "20",
                    str(nm_to_mm(center.y_nm)),
                    "40",
                    str(nm_to_mm(int(radius))),
                ]
            )
        elif graphic.kind in {"gr_rect", "gr_poly"} and len(graphic.points) >= 2:
            points = graphic.points
            if graphic.kind == "gr_rect" and len(points) == 2:
                start, end = points
                points = [
                    start,
                    type(start)(end.x_nm, start.y_nm),
                    end,
                    type(start)(start.x_nm, end.y_nm),
                    start,
                ]
            lines.extend(["0", "LWPOLYLINE", "8", "Edge.Cuts", "90", str(len(points))])
            for point in points:
                lines.extend(["10", str(nm_to_mm(point.x_nm)), "20", str(nm_to_mm(point.y_nm))])
        elif graphic.kind == "gr_arc" and len(graphic.points) >= 3:
            start, mid, end = graphic.points[0], graphic.points[1], graphic.points[2]
            center_x, center_y, radius = circle_from_three_points(start, mid, end)
            if radius is None:
                continue
            start_angle = math.degrees(math.atan2(start.y_nm - center_y, start.x_nm - center_x))
            end_angle = math.degrees(math.atan2(end.y_nm - center_y, end.x_nm - center_x))
            lines.extend(
                [
                    "0",
                    "ARC",
                    "8",
                    "Edge.Cuts",
                    "10",
                    str(nm_to_mm(int(round(center_x)))),
                    "20",
                    str(nm_to_mm(int(round(center_y)))),
                    "40",
                    str(nm_to_mm(int(round(radius)))),
                    "50",
                    str(start_angle),
                    "51",
                    str(end_angle),
                ]
            )
        else:
            continue
    lines.extend(["0", "ENDSEC", "0", "EOF"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def circle_from_three_points(start, mid, end):
    x1, y1 = start.x_nm, start.y_nm
    x2, y2 = mid.x_nm, mid.y_nm
    x3, y3 = end.x_nm, end.y_nm
    determinant = 2 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
    if determinant == 0:
        return None, None, None
    ux = ((x1 * x1 + y1 * y1) * (y2 - y3) + (x2 * x2 + y2 * y2) * (y3 - y1) + (x3 * x3 + y3 * y3) * (y1 - y2)) / determinant
    uy = ((x1 * x1 + y1 * y1) * (x3 - x2) + (x2 * x2 + y2 * y2) * (x1 - x3) + (x3 * x3 + y3 * y3) * (x2 - x1)) / determinant
    radius = math.hypot(x1 - ux, y1 - uy)
    return ux, uy, radius
