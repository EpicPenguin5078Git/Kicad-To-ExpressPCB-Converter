from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from kicad_expresspcb.diagnostics import Diagnostic
from kicad_expresspcb.ir.objects import Footprint, GraphicPrimitive, Track, UnsupportedObject, Via, Zone


@dataclass(slots=True)
class Layer:
    ordinal: int
    name: str
    kind: str


@dataclass(slots=True)
class Net:
    code: int
    name: str


@dataclass(slots=True)
class NetClass:
    name: str
    description: str
    clearances: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class Board:
    source_path: Path
    host: str | None
    generator: str | None
    generator_version: str | None
    version: str | None
    paper: str | None
    embedded_fonts: str | None
    thickness_nm: int | None
    layers: list[Layer] = field(default_factory=list)
    nets: list[Net] = field(default_factory=list)
    net_classes: list[NetClass] = field(default_factory=list)
    footprints: list[Footprint] = field(default_factory=list)
    tracks: list[Track] = field(default_factory=list)
    vias: list[Via] = field(default_factory=list)
    graphics: list[GraphicPrimitive] = field(default_factory=list)
    zones: list[Zone] = field(default_factory=list)
    unsupported: list[UnsupportedObject] = field(default_factory=list)
    diagnostics: list[Diagnostic] = field(default_factory=list)
