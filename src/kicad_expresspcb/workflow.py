from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from kicad_expresspcb import __version__
from kicad_expresspcb.diagnostics import Diagnostic
from kicad_expresspcb.expresspcb.base import WriterOptions
from kicad_expresspcb.expresspcb.classic_writer import ExpressPCBClassicWriter
from kicad_expresspcb.expresspcb.netlist_writer import ExpressPCBNetlistWriter
from kicad_expresspcb.expresspcb.plus_writer import ExpressPCBPlusWriter
from kicad_expresspcb.ir.board import Board
from kicad_expresspcb.ir.validation import validate_board
from kicad_expresspcb.kicad.parser import parse_kicad_pcb
from kicad_expresspcb.reports.conversion_report import write_reports


LogCallback = Callable[[str], None]


@dataclass(slots=True)
class ResolvedProjectInput:
    original_input: Path
    board_path: Path
    project_root: Path
    project_name: str
    board_stem: str
    input_kind: str
    project_file: Path | None = None


@dataclass(slots=True)
class OutputBundle:
    bundle_dir: Path
    board_output_path: Path
    report_json_path: Path
    report_md_path: Path
    project_manifest_path: Path
    log_path: Path


@dataclass(slots=True)
class ProjectConversionResult:
    resolved_input: ResolvedProjectInput
    bundle: OutputBundle
    board: Board
    target: str
    artifacts: list[Path]
    diagnostics: list[Diagnostic]
    writer_manifest: dict[str, object]
    project_manifest: dict[str, object]

    @property
    def exit_code(self) -> int:
        return int(any(item.severity.value == "error" for item in self.diagnostics))


def resolve_project_input(input_path: Path) -> ResolvedProjectInput:
    path = input_path.expanduser().resolve()
    if path.is_file():
        if path.suffix.lower() == ".kicad_pcb":
            project_file = path.with_suffix(".kicad_pro")
            return ResolvedProjectInput(
                original_input=path,
                board_path=path,
                project_root=path.parent,
                project_name=path.stem,
                board_stem=path.stem,
                input_kind="board_file",
                project_file=project_file if project_file.exists() else None,
            )
        if path.suffix.lower() == ".kicad_pro":
            sibling = path.with_suffix(".kicad_pcb")
            if sibling.exists():
                return ResolvedProjectInput(
                    original_input=path,
                    board_path=sibling,
                    project_root=path.parent,
                    project_name=path.stem,
                    board_stem=sibling.stem,
                    input_kind="project_file",
                    project_file=path,
                )
            raise ValueError(f"No matching .kicad_pcb file found for KiCad project: {path}")
        raise ValueError(f"Expected a .kicad_pcb file, a .kicad_pro file, or a directory; got: {path}")
    if not path.is_dir():
        raise ValueError(f"Input path does not exist: {path}")

    board_candidates = sorted(path.glob("*.kicad_pcb"))
    if not board_candidates:
        raise ValueError(f"No .kicad_pcb files found in directory: {path}")
    project_candidates = sorted(path.glob("*.kicad_pro"))

    selected_board, selected_project = select_directory_board(path, board_candidates, project_candidates)
    return ResolvedProjectInput(
        original_input=path,
        board_path=selected_board,
        project_root=path,
        project_name=(selected_project.stem if selected_project else selected_board.stem),
        board_stem=selected_board.stem,
        input_kind="project_directory",
        project_file=selected_project,
    )


def select_directory_board(
    directory: Path,
    board_candidates: list[Path],
    project_candidates: list[Path],
) -> tuple[Path, Path | None]:
    preferred_project = directory / f"{directory.name}.kicad_pro"
    if preferred_project in project_candidates:
        preferred_board = preferred_project.with_suffix(".kicad_pcb")
        if preferred_board in board_candidates:
            return preferred_board, preferred_project

    if len(project_candidates) == 1:
        sole_project = project_candidates[0]
        matching_board = sole_project.with_suffix(".kicad_pcb")
        if matching_board in board_candidates:
            return matching_board, sole_project

    preferred_board = directory / f"{directory.name}.kicad_pcb"
    if preferred_board in board_candidates:
        matching_project = preferred_board.with_suffix(".kicad_pro")
        return preferred_board, matching_project if matching_project.exists() else None

    if len(board_candidates) == 1:
        sole_board = board_candidates[0]
        matching_project = sole_board.with_suffix(".kicad_pro")
        return sole_board, matching_project if matching_project.exists() else None

    candidate_list = ", ".join(item.name for item in board_candidates[:5])
    more = "" if len(board_candidates) <= 5 else f" and {len(board_candidates) - 5} more"
    raise ValueError(
        f"Found multiple .kicad_pcb files in {directory}. Please choose one explicitly. Candidates: {candidate_list}{more}"
    )


def plan_project_output(
    resolved: ResolvedProjectInput,
    *,
    output: str | None = None,
    output_dir: str | None = None,
) -> OutputBundle:
    if output:
        output_path = Path(output).expanduser().resolve()
        if output_path.suffix.lower() == ".rrb":
            bundle_dir = output_path.parent
            board_output_path = output_path
        else:
            bundle_dir = output_path
            board_output_path = bundle_dir / f"{resolved.board_stem}.rrb"
    else:
        base_dir = Path(output_dir).expanduser().resolve() if output_dir else resolved.project_root
        bundle_dir = base_dir / default_bundle_name(resolved)
        board_output_path = bundle_dir / f"{resolved.board_stem}.rrb"

    return OutputBundle(
        bundle_dir=bundle_dir,
        board_output_path=board_output_path,
        report_json_path=bundle_dir / "conversion_report.json",
        report_md_path=bundle_dir / "conversion_report.md",
        project_manifest_path=bundle_dir / "project_manifest.json",
        log_path=bundle_dir / "conversion.log",
    )


def default_bundle_name(resolved: ResolvedProjectInput) -> str:
    return f"{resolved.project_name}_expresspcb"


def convert_project_to_bundle(
    input_path: Path | str,
    *,
    output: str | None = None,
    output_dir: str | None = None,
    strict: bool = False,
    target_version: str | None = None,
    include_fabrication_text: bool = False,
    log: LogCallback | None = None,
) -> ProjectConversionResult:
    lines: list[str] = []

    def emit(message: str) -> None:
        lines.append(message)
        if log is not None:
            log(message)

    resolved = resolve_project_input(Path(input_path))
    bundle = plan_project_output(resolved, output=output, output_dir=output_dir)

    emit(f"Resolved input: {resolved.original_input}")
    emit(f"Using board: {resolved.board_path.name}")
    if resolved.project_file is not None:
        emit(f"KiCad project file: {resolved.project_file.name}")
    emit(f"Output bundle: {bundle.bundle_dir}")

    prepare_output_bundle(bundle)

    emit("Parsing KiCad board...")
    board = parse_kicad_pcb(resolved.board_path)
    issues = board.diagnostics + validate_board(board)
    emit(
        "Parsed board with "
        f"{len(board.footprints)} footprints, {len(board.tracks)} tracks, {len(board.vias)} vias, {len(board.zones)} zones."
    )

    emit("Writing ExpressPCB Plus .rrb output...")
    writer = ExpressPCBPlusWriter()
    write_result = writer.write(
        board,
        bundle.board_output_path,
        WriterOptions(
            strict=strict,
            allow_lossy=False,
            experimental_native_output=True,
            target_version=target_version,
            include_fabrication_text=include_fabrication_text,
        ),
    )

    emit("Writing reports...")
    report_json, report_md = write_reports(
        board,
        issues + write_result.diagnostics,
        bundle.bundle_dir,
        "expresspcb-plus",
        write_result.manifest,
    )
    diagnostics = issues + write_result.diagnostics
    summary = diagnostic_summary(diagnostics)
    emit(
        "Diagnostics summary: "
        f"{summary['error']} errors, {summary['warning']} warnings, {summary['info']} info."
    )

    project_manifest = build_project_manifest(
        resolved=resolved,
        bundle=bundle,
        board=board,
        diagnostics=diagnostics,
        writer_manifest=write_result.manifest,
        artifacts=[*write_result.artifacts, report_json, report_md, bundle.project_manifest_path, bundle.log_path],
    )
    emit(f"Wrote bundle manifest: {bundle.project_manifest_path.name}")
    bundle.project_manifest_path.write_text(json.dumps(project_manifest, indent=2), encoding="utf-8")
    bundle.log_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")

    artifacts = [*write_result.artifacts, report_json, report_md, bundle.project_manifest_path, bundle.log_path]
    return ProjectConversionResult(
        resolved_input=resolved,
        bundle=bundle,
        board=board,
        target="expresspcb-plus",
        artifacts=artifacts,
        diagnostics=diagnostics,
        writer_manifest=write_result.manifest,
        project_manifest=project_manifest,
    )


def prepare_output_bundle(bundle: OutputBundle) -> None:
    bundle.bundle_dir.mkdir(parents=True, exist_ok=True)
    for path in [
        bundle.board_output_path,
        bundle.report_json_path,
        bundle.report_md_path,
        bundle.project_manifest_path,
        bundle.log_path,
        bundle.bundle_dir / "converted.net",
        bundle.bundle_dir / "placement.csv",
        bundle.bundle_dir / "tracks.csv",
        bundle.bundle_dir / "vias.csv",
        bundle.bundle_dir / "board_outline.dxf",
        bundle.bundle_dir / "converted_manifest.json",
    ]:
        if path.exists() and path.is_file():
            path.unlink()


def build_project_manifest(
    *,
    resolved: ResolvedProjectInput,
    bundle: OutputBundle,
    board: Board,
    diagnostics: list[Diagnostic],
    writer_manifest: dict[str, object],
    artifacts: list[Path],
) -> dict[str, object]:
    return {
        "workflow": "project-in-project-out",
        "tool": "kicad-expresspcb",
        "tool_version": __version__,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "resolved_input": {
            "original_input": str(resolved.original_input),
            "input_kind": resolved.input_kind,
            "project_root": str(resolved.project_root),
            "project_file": None if resolved.project_file is None else str(resolved.project_file),
            "board_path": str(resolved.board_path),
            "project_name": resolved.project_name,
            "board_stem": resolved.board_stem,
        },
        "output_bundle": {
            "bundle_dir": str(bundle.bundle_dir),
            "board_output_path": str(bundle.board_output_path),
            "report_json_path": str(bundle.report_json_path),
            "report_md_path": str(bundle.report_md_path),
            "project_manifest_path": str(bundle.project_manifest_path),
            "log_path": str(bundle.log_path),
        },
        "board_counts": {
            "layers": len(board.layers),
            "nets": len(board.nets),
            "footprints": len(board.footprints),
            "pads": sum(len(item.pads) for item in board.footprints),
            "tracks": len(board.tracks),
            "vias": len(board.vias),
            "graphics": len(board.graphics),
            "zones": len(board.zones),
            "unsupported": len(board.unsupported),
        },
        "diagnostic_summary": diagnostic_summary(diagnostics),
        "writer_manifest": writer_manifest,
        "artifacts": [str(path) for path in artifacts],
    }


def diagnostic_summary(diagnostics: list[Diagnostic]) -> dict[str, int]:
    summary = {"error": 0, "warning": 0, "info": 0}
    for item in diagnostics:
        summary[item.severity.value] = summary.get(item.severity.value, 0) + 1
    return summary


def select_writer(target: str):
    if target == "expresspcb-plus":
        return ExpressPCBPlusWriter()
    if target == "expresspcb-classic":
        return ExpressPCBClassicWriter()
    return ExpressPCBNetlistWriter()
