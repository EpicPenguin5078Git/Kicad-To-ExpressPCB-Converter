from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from kicad_expresspcb.diagnostics import Diagnostic
from kicad_expresspcb.ir.board import Board


@dataclass(slots=True)
class WriterOptions:
    strict: bool = False
    allow_lossy: bool = False
    experimental_native_output: bool = False
    target_version: str | None = None
    include_fabrication_text: bool = False


@dataclass(slots=True)
class WriteResult:
    output_path: Path
    artifacts: list[Path] = field(default_factory=list)
    diagnostics: list[Diagnostic] = field(default_factory=list)
    manifest: dict[str, object] = field(default_factory=dict)


class BoardWriter(Protocol):
    def write(self, board: Board, output_path: Path, options: WriterOptions) -> WriteResult:
        ...
