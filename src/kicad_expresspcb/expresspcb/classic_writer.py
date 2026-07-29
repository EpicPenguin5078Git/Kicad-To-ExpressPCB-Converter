from __future__ import annotations

from pathlib import Path

from kicad_expresspcb.diagnostics import Severity, diagnostic
from kicad_expresspcb.expresspcb.base import WriteResult, WriterOptions
from kicad_expresspcb.ir.board import Board


class ExpressPCBClassicWriter:
    def write(self, board: Board, output_path: Path, options: WriterOptions) -> WriteResult:
        if not options.experimental_native_output:
            raise ValueError("Native ExpressPCB Classic output is unverified. Use fallback output or pass --experimental-native-output.")
        output_path.write_bytes(b"")
        return WriteResult(
            output_path=output_path,
            diagnostics=[
                diagnostic(
                    "KXP501_TARGET_FORMAT_UNVERIFIED",
                    Severity.WARNING,
                    "Classic native writer is only a skeleton and does not emit verified records.",
                )
            ],
            manifest={"experimental": True, "target": "expresspcb-classic"},
        )
