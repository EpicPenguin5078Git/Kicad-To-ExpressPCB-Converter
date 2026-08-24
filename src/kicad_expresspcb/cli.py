from __future__ import annotations

import argparse
import json
from pathlib import Path

from kicad_expresspcb.expresspcb.base import WriterOptions
from kicad_expresspcb.ir.validation import validate_board
from kicad_expresspcb.kicad.parser import parse_kicad_pcb
from kicad_expresspcb.reports.conversion_report import board_to_dict, write_reports
from kicad_expresspcb.workflow import convert_project_to_bundle, resolve_project_input, select_writer


KNOWN_COMMANDS = {
    "inspect",
    "validate",
    "dump-ir",
    "convert",
    "convert-pcb",
    "probe-format",
    "inspect-rrb",
    "inspect-rrb-links",
    "dump-rrb-model",
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="kicad-expresspcb")
    subparsers = parser.add_subparsers(dest="command", required=True)

    inspect_parser = subparsers.add_parser("inspect")
    inspect_parser.add_argument("input")

    validate_parser = subparsers.add_parser("validate")
    validate_parser.add_argument("input")

    dump_parser = subparsers.add_parser("dump-ir")
    dump_parser.add_argument("input")
    dump_parser.add_argument("--output", required=True)

    convert_parser = subparsers.add_parser("convert")
    convert_parser.add_argument("input")
    convert_parser.add_argument("--output", default=None)
    convert_parser.add_argument("--output-dir", default="output")
    convert_parser.add_argument("--target", default="expresspcb-netlist")
    convert_parser.add_argument("--strict", action="store_true")
    convert_parser.add_argument("--allow-lossy", action="store_true")
    convert_parser.add_argument("--experimental-native-output", action="store_true")
    convert_parser.add_argument("--target-version", default=None)
    convert_parser.add_argument("--include-fab-text", action="store_true")

    convert_pcb_parser = subparsers.add_parser("convert-pcb")
    convert_pcb_parser.add_argument("input")
    convert_pcb_parser.add_argument("--output", default=None)
    convert_pcb_parser.add_argument("--output-dir", default=None)
    convert_pcb_parser.add_argument("--strict", action="store_true")
    convert_pcb_parser.add_argument("--target-version", default=None)
    convert_pcb_parser.add_argument("--include-fab-text", action="store_true")

    probe_parser = subparsers.add_parser("probe-format")
    probe_parser.add_argument("files", nargs="*")
    probe_parser.add_argument("--diff", action="store_true")
    probe_parser.add_argument("--inventory", action="store_true")
    probe_parser.add_argument("--corpus-root", default=None)

    inspect_rrb_parser = subparsers.add_parser("inspect-rrb")
    inspect_rrb_parser.add_argument("input")

    inspect_rrb_links_parser = subparsers.add_parser("inspect-rrb-links")
    inspect_rrb_links_parser.add_argument("input")

    dump_rrb_model_parser = subparsers.add_parser("dump-rrb-model")
    dump_rrb_model_parser.add_argument("input")
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = normalize_argv(argv)
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "probe-format":
        from tools.format_probe.probe import diff_files, inventory_files, probe_files, write_corpus_reports

        if args.corpus_root:
            print(json.dumps(write_corpus_reports(Path(args.corpus_root)), indent=2))
            return 0
        if args.diff:
            print(json.dumps(diff_files(Path(args.files[0]), Path(args.files[1])), indent=2))
            return 0
        if args.inventory:
            print(json.dumps(inventory_files([Path(item) for item in args.files]), indent=2))
            return 0
        print(json.dumps(probe_files([Path(item) for item in args.files]), indent=2))
        return 0
    if args.command == "inspect-rrb":
        from kicad_expresspcb.expresspcb.plus_format import read_rrb

        parsed = read_rrb(Path(args.input))
        print(
            json.dumps(
                {
                    "path": str(parsed.path),
                    "wrapper_header_hex": parsed.wrapper_header.hex(),
                    "wrapper_header_length": len(parsed.wrapper_header),
                    "gzip_offset": parsed.gzip_offset,
                    "banner": parsed.banner,
                    "settings": parsed.settings,
                    "columns": parsed.columns,
                    "row_count": len(parsed.objects),
                    "type_counts": parsed.model.type_counts,
                    "layer_counts": parsed.model.layer_counts,
                    "trace_summary": parsed.model.trace_summary(),
                    "group_summary": parsed.model.group_summary(),
                    "type_summaries": parsed.model.type_summaries(),
                    "polygon_summaries": parsed.model.polygon_summaries()[:10],
                    "unresolved_references": parsed.model.unresolved_references[:20],
                    "rows_preview": [
                        {
                            "type": obj.object_type,
                            "style": obj.style,
                            "layer": obj.layer,
                            "id": obj.object_id,
                            "group_id": obj.group_id,
                            "vertex_count": len(obj.vertices),
                            "text": obj.text,
                            "position_nm": None if obj.position is None else {"x_nm": obj.position.x_nm, "y_nm": obj.position.y_nm},
                            "size_nm": None if obj.size is None else {"width_nm": obj.size.width_nm, "height_nm": obj.size.height_nm},
                        }
                        for obj in parsed.objects[:10]
                    ],
                },
                indent=2,
            )
        )
        return 0
    if args.command == "inspect-rrb-links":
        from kicad_expresspcb.expresspcb.plus_format import read_rrb

        parsed = read_rrb(Path(args.input))
        print(
            json.dumps(
                {
                    "path": str(parsed.path),
                    "row_count": len(parsed.objects),
                    "type_counts": parsed.model.type_counts,
                    "layer_counts": parsed.model.layer_counts,
                    "trace_summary": parsed.model.trace_summary(),
                    "group_summary": parsed.model.group_summary(),
                    "type_summaries": parsed.model.type_summaries(),
                    "groups": parsed.model.to_dict()["groups"],
                    "unresolved_references": parsed.model.unresolved_references,
                },
                indent=2,
            )
        )
        return 0
    if args.command == "dump-rrb-model":
        from kicad_expresspcb.expresspcb.plus_format import read_rrb

        parsed = read_rrb(Path(args.input))
        print(
            json.dumps(
                {
                    "path": str(parsed.path),
                    "wrapper_header_hex": parsed.wrapper_header.hex(),
                    "gzip_offset": parsed.gzip_offset,
                    "model": parsed.model.to_dict(),
                },
                indent=2,
            )
        )
        return 0

    try:
        resolved_input = resolve_project_input(Path(args.input))
    except ValueError as exc:
        parser.error(str(exc))

    if args.command == "convert-pcb":
        result = convert_project_to_bundle(
            resolved_input.original_input,
            output=args.output,
            output_dir=args.output_dir,
            strict=args.strict,
            target_version=args.target_version,
            include_fabrication_text=args.include_fab_text,
        )
        print(
            json.dumps(
                {
                    "resolved_input": str(result.resolved_input.board_path),
                    "project_root": str(result.resolved_input.project_root),
                    "output_bundle": str(result.bundle.bundle_dir),
                    "target": result.target,
                    "artifacts": [str(path) for path in result.artifacts],
                    "diagnostics": [item.to_dict() for item in result.diagnostics],
                },
                indent=2,
            )
        )
        return result.exit_code

    board_input_path = resolved_input.board_path
    board = parse_kicad_pcb(board_input_path)
    issues = board.diagnostics + validate_board(board)

    if args.command == "inspect":
        print(json.dumps(summary(board, issues), indent=2))
        return int(any(item.severity.value == "error" for item in issues))

    if args.command == "validate":
        print(json.dumps([item.to_dict() for item in issues], indent=2))
        return int(any(item.severity.value == "error" for item in issues))

    if args.command == "dump-ir":
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(board_to_dict(board), indent=2), encoding="utf-8")
        return 0

    target, output_path, output_dir, writer_options = resolve_conversion_mode(args, board)
    result = select_writer(target).write(
        board,
        output_path,
        writer_options,
    )
    report_json, report_md = write_reports(board, issues + result.diagnostics, output_dir, target, result.manifest)
    print(
        json.dumps(
            {
                "resolved_input": str(board_input_path),
                "target": target,
                "artifacts": [str(path) for path in result.artifacts] + [str(report_json), str(report_md)],
                "diagnostics": [item.to_dict() for item in issues + result.diagnostics],
            },
            indent=2,
        )
    )
    return int(any(item.severity.value == "error" for item in issues + result.diagnostics))


def summary(board, issues):
    return {
        "source": str(board.source_path),
        "generator": board.generator,
        "version": board.version,
        "counts": {
            "layers": len(board.layers),
            "nets": len(board.nets),
            "footprints": len(board.footprints),
            "pads": sum(len(fp.pads) for fp in board.footprints),
            "tracks": len(board.tracks),
            "vias": len(board.vias),
            "graphics": len(board.graphics),
            "zones": len(board.zones),
            "unsupported": len(board.unsupported),
        },
        "diagnostics": [item.to_dict() for item in issues],
    }


def normalize_argv(argv: list[str] | None) -> list[str] | None:
    if argv is None:
        return None
    if not argv:
        return argv
    first = argv[0]
    if first in KNOWN_COMMANDS or first.startswith("-"):
        return argv
    return ["convert-pcb", *argv]


def resolve_conversion_mode(args, board):
    output_dir = Path(args.output_dir)
    output_path = Path(args.output) if args.output else output_dir
    writer_options = WriterOptions(
        strict=args.strict,
        allow_lossy=args.allow_lossy,
        experimental_native_output=args.experimental_native_output,
        target_version=args.target_version,
        include_fabrication_text=args.include_fab_text,
    )
    return args.target, output_path, output_dir, writer_options


if __name__ == "__main__":
    raise SystemExit(main())
