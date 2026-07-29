from __future__ import annotations


DEFAULT_LAYER_MAP = {
    "F.Cu": ("directly_supported", "top_copper"),
    "B.Cu": ("directly_supported", "bottom_copper"),
    "F.SilkS": ("mapped", "top_silkscreen"),
    "B.SilkS": ("mapped", "bottom_silkscreen"),
    "Edge.Cuts": ("mapped", "board_outline"),
    "F.Mask": ("approximated", "top_mask"),
    "B.Mask": ("approximated", "bottom_mask"),
}


def classify_layer(name: str) -> tuple[str, str | None]:
    return DEFAULT_LAYER_MAP.get(name, ("omitted_with_warning", None))
