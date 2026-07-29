from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, is_dataclass
from pathlib import Path

from kicad_expresspcb.diagnostics import Diagnostic
from kicad_expresspcb.ir.board import Board
from kicad_expresspcb.transforms.layer_mapping import classify_layer


def board_to_dict(board: Board) -> dict[str, object]:
    return normalize(board)


def write_reports(
    board: Board,
    diagnostics: list[Diagnostic],
    output_dir: Path,
    target: str,
    manifest: dict[str, object] | None = None,
) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "conversion_report.json"
    md_path = output_dir / "conversion_report.md"
    payload = {
        "source_filename": board.source_path.name,
        "source_sha256": hashlib.sha256(board.source_path.read_bytes()).hexdigest(),
        "source_host": board.host,
        "source_kicad_version": board.version,
        "source_generator": board.generator,
        "source_generator_version": board.generator_version,
        "source_page": board.paper,
        "target_application": target,
        "target_format": target,
        "counts": {
            "layers": len(board.layers),
            "nets": len(board.nets),
            "net_classes": len(board.net_classes),
            "footprints": len(board.footprints),
            "pads": sum(len(fp.pads) for fp in board.footprints),
            "footprint_texts": sum(len(fp.texts) for fp in board.footprints),
            "footprint_graphics": sum(len(fp.graphics) for fp in board.footprints),
            "tracks": len(board.tracks),
            "vias": len(board.vias),
            "graphics": len(board.graphics),
            "zones": len(board.zones),
            "unsupported": len(board.unsupported),
        },
        "layer_mapping": {layer.name: classify_layer(layer.name) for layer in board.layers},
        "unsupported_objects": [{"kind": item.kind, "reason": item.reason} for item in board.unsupported],
        "diagnostics": [item.to_dict() for item in diagnostics],
        "writer_manifest": manifest or {},
    }
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    md_path.write_text(render_markdown(payload), encoding="utf-8")
    return json_path, md_path


def render_markdown(payload: dict[str, object]) -> str:
    writer_manifest = payload["writer_manifest"]
    zone_analysis = writer_manifest.get("zone_analysis", []) if isinstance(writer_manifest, dict) else []
    lines = [
        "# Conversion Report",
        "",
        f"* Source file: `{payload['source_filename']}`",
        f"* Source SHA-256: `{payload['source_sha256']}`",
        f"* KiCad version: `{payload['source_kicad_version']}`",
        f"* Host: `{payload['source_host']}`",
        f"* Generator: `{payload['source_generator']}`",
        f"* Generator version: `{payload['source_generator_version']}`",
        f"* Page: `{payload['source_page']}`",
        f"* Target: `{payload['target_application']}`",
        "",
        "## Object Counts",
        "",
    ]
    for key, value in payload["counts"].items():
        lines.append(f"* {key}: {value}")
    lines.extend(["", "## Diagnostics", ""])
    for item in payload["diagnostics"]:
        lines.append(f"* {item['code']} [{item['severity']}]: {item['message']}")
    if zone_analysis:
        lines.extend(["", "## Zone Analysis", ""])
        for zone in zone_analysis:
            lines.append(
                "* "
                f"{zone['layer']} zone `{zone['zone_id']}` on net `{zone['net_name']}`: "
                f"{zone['filled_polygon_count']} filled polygon(s), "
                f"{zone['same_net_track_count']} same-net track(s), "
                f"{zone['same_net_pad_count']} same-net pad(s), "
                f"{zone['partial_contact_pad_count']} partial-contact pad(s), "
                f"{zone['no_contact_pad_count']} no-contact pad(s)"
            )
            for pad in zone.get("pad_contacts_preview", []):
                lines.append(
                    "* "
                    f"pad `{pad['footprint']}.{pad['pad_number']}` "
                    f"[{pad['contact_status']}] "
                    f"{pad['sample_hit_count']}/{pad['sample_count']} fill-contact samples"
                )
    if writer_manifest:
        lines.extend(["", "## Writer Manifest", ""])
        for key, value in writer_manifest.items():
            if key == "zone_analysis":
                continue
            lines.append(f"* {key}: `{json.dumps(value, sort_keys=True) if isinstance(value, (dict, list)) else value}`")
    if payload["unsupported_objects"]:
        lines.extend(["", "## Unsupported Objects", ""])
        for item in payload["unsupported_objects"]:
            lines.append(f"* {item['kind']}: {item['reason']}")
    return "\n".join(lines) + "\n"


def normalize(value):
    if isinstance(value, Path):
        return str(value)
    if hasattr(value, "to_dict"):
        return value.to_dict()
    if is_dataclass(value):
        return {key: normalize(item) for key, item in asdict(value).items()}
    if isinstance(value, dict):
        return {str(key): normalize(item) for key, item in value.items()}
    if isinstance(value, list):
        return [normalize(item) for item in value]
    return value
