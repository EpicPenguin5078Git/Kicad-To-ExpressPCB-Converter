from __future__ import annotations

from kicad_expresspcb.diagnostics import Diagnostic, Severity, diagnostic
from kicad_expresspcb.ir.board import Board


def validate_board(board: Board) -> list[Diagnostic]:
    issues: list[Diagnostic] = []
    net_names = {net.name for net in board.nets}
    for footprint in board.footprints:
        for pad in footprint.pads:
            if pad.net_name and pad.net_name not in net_names:
                issues.append(
                    diagnostic(
                        "KXP102_INVALID_PAD_NET",
                        Severity.ERROR,
                        f"Pad {pad.number} references unknown net {pad.net_name}",
                        footprint=footprint.reference,
                    )
                )
            if pad.size.width_nm <= 0 or pad.size.height_nm <= 0:
                issues.append(
                    diagnostic(
                        "KXP202_INVALID_PAD_SIZE",
                        Severity.ERROR,
                        f"Pad {pad.number} has non-positive size",
                        footprint=footprint.reference,
                    )
                )
    for track in board.tracks:
        if track.width_nm <= 0:
            issues.append(
                diagnostic(
                    "KXP302_INVALID_TRACK_WIDTH",
                    Severity.ERROR,
                    f"Track {track.id} has non-positive width",
                )
            )
    for via in board.vias:
        if via.diameter_nm <= 0:
            issues.append(
                diagnostic(
                    "KXP303_INVALID_VIA_DIAMETER",
                    Severity.ERROR,
                    f"Via {via.id} has non-positive diameter",
                )
            )
    edge_graphics = [graphic for graphic in board.graphics if graphic.layer == "Edge.Cuts" and len(graphic.points) >= 2]
    if not edge_graphics:
        issues.append(
            diagnostic(
                "KXP402_OUTLINE_MISSING",
                Severity.WARNING,
                "No top-level Edge.Cuts outline primitives were detected.",
            )
        )
    elif not outline_is_closed(edge_graphics):
        issues.append(
            diagnostic(
                "KXP403_OUTLINE_OPEN",
                Severity.WARNING,
                "Board outline primitives do not appear to form a closed loop.",
            )
        )
    if board.unsupported:
        issues.append(
            diagnostic(
                "KXP901_UNSUPPORTED_OBJECTS_PRESENT",
                Severity.WARNING,
                f"{len(board.unsupported)} unsupported objects were preserved in the report",
            )
        )
    return issues


def outline_is_closed(edge_graphics) -> bool:
    points = []
    for graphic in edge_graphics:
        points.extend(graphic.points[:1])
        points.extend(graphic.points[-1:])
    if len(points) < 2:
        return False
    unmatched = {}
    for point in points:
        key = (point.x_nm, point.y_nm)
        unmatched[key] = unmatched.get(key, 0) + 1
    return all(count % 2 == 0 for count in unmatched.values())
