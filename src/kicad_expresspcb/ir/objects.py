from __future__ import annotations

from dataclasses import dataclass, field

from kicad_expresspcb.ir.geometry import Point, Size


@dataclass(slots=True)
class SourceContext:
    kind: str
    raw: object | None = None
    uuid: str | None = None
    source_path: str | None = None


@dataclass(slots=True)
class BoardText:
    id: str
    text: str
    position: Point
    rotation_deg: float
    layer: str
    size_nm: Size | None
    thickness_nm: int | None
    mirrored: bool
    source: SourceContext


@dataclass(slots=True)
class Pad:
    id: str
    number: str
    kind: str
    shape: str
    position: Point
    size: Size
    drill_nm: int | None
    drill_slot_nm: Size | None
    rotation_deg: float
    layers: list[str]
    net_name: str | None
    source: SourceContext
    status: str = "converted"
    notes: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Footprint:
    id: str
    library_link: str
    reference: str | None
    value: str | None
    position: Point
    rotation_deg: float
    layer: str
    pads: list[Pad] = field(default_factory=list)
    texts: list[BoardText] = field(default_factory=list)
    graphics: list["GraphicPrimitive"] = field(default_factory=list)
    source: SourceContext = field(default_factory=lambda: SourceContext(kind="footprint"))
    status: str = "converted"
    notes: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Track:
    id: str
    kind: str
    layer: str
    start: Point
    end: Point
    width_nm: int
    net_name: str | None
    mid: Point | None
    source: SourceContext
    status: str = "converted"
    notes: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Via:
    id: str
    position: Point
    diameter_nm: int
    drill_nm: int | None
    layers: list[str]
    net_name: str | None
    source: SourceContext
    status: str = "converted"
    notes: list[str] = field(default_factory=list)


@dataclass(slots=True)
class GraphicPrimitive:
    id: str
    kind: str
    layer: str
    points: list[Point]
    width_nm: int | None
    text: str | None
    source: SourceContext
    status: str = "converted"
    notes: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Zone:
    id: str
    layer: str
    net_name: str | None
    polygons: list[list[Point]]
    source: SourceContext
    status: str = "unsupported"
    notes: list[str] = field(default_factory=list)


@dataclass(slots=True)
class UnsupportedObject:
    id: str
    kind: str
    source: SourceContext
    reason: str
