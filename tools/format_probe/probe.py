from __future__ import annotations

import argparse
import hashlib
import json
import math
import struct
from collections import Counter
from pathlib import Path

from kicad_expresspcb.expresspcb.plus_format import read_rrb


CONTAINER_SIGNATURES = {
    b"PK\x03\x04": "zip",
    b"\x1f\x8b": "gzip",
    b"SQLite format 3\x00": "sqlite",
    b"<?xml": "xml",
    b"{": "json-like",
}


def probe_files(paths: list[Path]) -> list[dict[str, object]]:
    return [probe_file(path) for path in paths]


def probe_file(path: Path) -> dict[str, object]:
    data = path.read_bytes()
    result = {
        "path": str(path),
        "extension": path.suffix.lower(),
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "magic": data[:16].hex(),
        "header_preview": annotated_hexdump(data[:64]),
        "container_guess": detect_container(data),
        "strings_utf8": extract_utf8_strings(data)[:20],
        "strings_utf16le": extract_utf16le_strings(data)[:20],
        "float_candidates_le32": find_floats(data, "little")[:20],
        "int16_candidates_le": find_ints(data, "little", 2)[:20],
        "int16_candidates_be": find_ints(data, "big", 2)[:20],
        "int32_candidates_le": find_ints(data, "little", 4)[:20],
        "int32_candidates_be": find_ints(data, "big", 4)[:20],
        "probable_structures": detect_probable_structures(data),
    }
    if path.suffix.lower() == ".rrb":
        result["rrb_analysis"] = analyze_rrb(path)
    return result


def inventory_files(paths: list[Path]) -> dict[str, object]:
    return {"files": [inventory_entry(path) for path in paths]}


def inventory_entry(path: Path) -> dict[str, object]:
    data = path.read_bytes()
    result = {
        "path": str(path),
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "magic": data[:16].hex(),
        "container_guess": detect_container(data),
    }
    if path.suffix.lower() == ".rrb":
        result["rrb_analysis"] = analyze_rrb(path)
    return result


def detect_container(data: bytes) -> str:
    for signature, name in CONTAINER_SIGNATURES.items():
        if data.startswith(signature):
            return name
    return "opaque-binary-or-plain-text"


def annotated_hexdump(data: bytes, width: int = 16) -> list[str]:
    lines: list[str] = []
    for offset in range(0, len(data), width):
        chunk = data[offset : offset + width]
        hex_part = " ".join(f"{byte:02x}" for byte in chunk)
        text_part = "".join(chr(byte) if 32 <= byte <= 126 else "." for byte in chunk)
        lines.append(f"{offset:08x}  {hex_part:<47}  {text_part}")
    return lines


def extract_utf8_strings(data: bytes, min_length: int = 4) -> list[str]:
    current = bytearray()
    strings: list[str] = []
    for byte in data:
        if 32 <= byte <= 126:
            current.append(byte)
        else:
            if len(current) >= min_length:
                strings.append(current.decode("utf-8", errors="ignore"))
            current.clear()
    if len(current) >= min_length:
        strings.append(current.decode("utf-8", errors="ignore"))
    return strings


def extract_utf16le_strings(data: bytes, min_length: int = 4) -> list[str]:
    strings: list[str] = []
    current: list[int] = []
    for index in range(0, len(data) - 1, 2):
        code_unit = int.from_bytes(data[index : index + 2], "little")
        if 32 <= code_unit <= 126:
            current.append(code_unit)
        else:
            if len(current) >= min_length:
                strings.append("".join(chr(item) for item in current))
            current.clear()
    if len(current) >= min_length:
        strings.append("".join(chr(item) for item in current))
    return strings


def find_floats(data: bytes, byteorder: str) -> list[dict[str, object]]:
    matches: list[dict[str, object]] = []
    fmt = "<f" if byteorder == "little" else ">f"
    for offset in range(0, len(data) - 3, 4):
        value = struct.unpack(fmt, data[offset : offset + 4])[0]
        if math.isfinite(value) and 0.0001 <= abs(value) <= 1_000_000:
            matches.append({"offset": offset, "value": value})
    return matches


def find_ints(data: bytes, byteorder: str, width: int) -> list[dict[str, int]]:
    matches: list[dict[str, int]] = []
    for offset in range(0, len(data) - (width - 1), width):
        value = int.from_bytes(data[offset : offset + width], byteorder)
        if 0 < value < 10_000_000:
            matches.append({"offset": offset, "value": value})
    return matches


def diff_files(path_a: Path, path_b: Path, context_bytes: int = 8) -> dict[str, object]:
    data_a = path_a.read_bytes()
    data_b = path_b.read_bytes()
    changed_ranges: list[dict[str, object]] = []
    start = None
    for index in range(max(len(data_a), len(data_b))):
        a = data_a[index] if index < len(data_a) else None
        b = data_b[index] if index < len(data_b) else None
        if a != b and start is None:
            start = index
        elif a == b and start is not None:
            changed_ranges.append(build_changed_range(data_a, data_b, start, index - 1, context_bytes))
            start = None
    if start is not None:
        changed_ranges.append(build_changed_range(data_a, data_b, start, max(len(data_a), len(data_b)) - 1, context_bytes))
    return {
        "file_a": str(path_a),
        "file_b": str(path_b),
        "size_a": len(data_a),
        "size_b": len(data_b),
        "changed_ranges": changed_ranges,
        "summary": f"{len(changed_ranges)} changed ranges",
    }


def build_changed_range(data_a: bytes, data_b: bytes, start: int, end: int, context_bytes: int) -> dict[str, object]:
    slice_a = data_a[start : min(len(data_a), end + 1)]
    slice_b = data_b[start : min(len(data_b), end + 1)]
    pre_start = max(0, start - context_bytes)
    post_end = end + 1 + context_bytes
    return {
        "offset_span": [start, end],
        "old_length": len(slice_a),
        "new_length": len(slice_b),
        "old_ascii_hint": ascii_hint(data_a[pre_start:post_end]),
        "new_ascii_hint": ascii_hint(data_b[pre_start:post_end]),
    }


def ascii_hint(data: bytes) -> str:
    return "".join(chr(byte) if 32 <= byte <= 126 else "." for byte in data)


def detect_probable_structures(data: bytes) -> dict[str, object]:
    return {
        "repeated_16_byte_headers": repeated_prefix_blocks(data, 16),
        "repeated_32_byte_headers": repeated_prefix_blocks(data, 32),
        "probable_string_table_offsets": probable_string_offsets(data),
        "probable_length_prefixed_blocks": probable_length_prefixed_blocks(data),
    }


def repeated_prefix_blocks(data: bytes, width: int) -> list[dict[str, object]]:
    counter = Counter(data[index : index + width] for index in range(0, len(data) - width + 1, width))
    return [
        {"count": count, "prefix_hex": block.hex()}
        for block, count in counter.items()
        if count > 1
    ][:10]


def probable_string_offsets(data: bytes) -> list[int]:
    offsets: list[int] = []
    for index in range(0, len(data) - 4):
        chunk = data[index : index + 8]
        if len(chunk) >= 4 and all(32 <= byte <= 126 for byte in chunk[:4]):
            offsets.append(index)
    return offsets[:20]


def probable_length_prefixed_blocks(data: bytes) -> list[dict[str, int]]:
    matches: list[dict[str, int]] = []
    for offset in range(0, min(len(data) - 4, 4096), 2):
        value = int.from_bytes(data[offset : offset + 2], "little")
        if 0 < value < 256 and offset + 2 + value <= len(data):
            matches.append({"offset": offset, "length": value})
    return matches[:20]


def write_corpus_reports(project_root: Path) -> dict[str, object]:
    classic = sorted((project_root / "expresspcb_classic").glob("*.pcb"))
    plus = sorted((project_root / "expresspcb_plus").glob("*.rrb"))
    jagcart_pair = {
        "classic": str(project_root / "expresspcb_classic" / "jagcart.pcb"),
        "plus": str(project_root / "expresspcb_plus" / "jagcart.rrb"),
        "diff": diff_files(project_root / "expresspcb_classic" / "jagcart.pcb", project_root / "expresspcb_plus" / "jagcart.rrb"),
    }
    return {
        "classic": inventory_files(classic),
        "plus": inventory_files(plus),
        "jagcart_cross_format": jagcart_pair,
    }


def analyze_rrb(path: Path) -> dict[str, object]:
    parsed = read_rrb(path)
    type_counts = Counter(obj.object_type for obj in parsed.objects if obj.object_type)
    layer_counts = Counter(obj.layer for obj in parsed.objects if obj.layer)
    return {
        "wrapper_header_hex": parsed.wrapper_header.hex(),
        "wrapper_header_length": len(parsed.wrapper_header),
        "gzip_offset": parsed.gzip_offset,
        "banner": parsed.banner,
        "settings_count": len(parsed.settings),
        "settings_preview": {key: parsed.settings[key] for key in list(parsed.settings)[:12]},
        "columns": parsed.columns,
        "row_count": len(parsed.objects),
        "type_counts": dict(type_counts),
        "layer_counts": dict(layer_counts),
        "first_rows": [summarize_rrb_object(obj) for obj in parsed.objects[:5]],
    }


def summarize_rrb_object(obj) -> dict[str, object]:
    return {
        "type": obj.object_type,
        "style": obj.style,
        "layer": obj.layer,
        "id": obj.object_id,
        "group_id": obj.group_id,
        "position_nm": None if obj.position is None else {"x_nm": obj.position.x_nm, "y_nm": obj.position.y_nm},
        "size_nm": None if obj.size is None else {"width_nm": obj.size.width_nm, "height_nm": obj.size.height_nm},
        "thickness_nm": obj.thickness_nm,
        "vertex_count": len(obj.vertices),
        "text": obj.text,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("files", nargs="*")
    parser.add_argument("--diff", action="store_true")
    parser.add_argument("--inventory", action="store_true")
    parser.add_argument("--corpus-root")
    args = parser.parse_args(argv)

    if args.corpus_root:
        print(json.dumps(write_corpus_reports(Path(args.corpus_root)), indent=2))
        return 0
    if args.diff and len(args.files) == 2:
        print(json.dumps(diff_files(Path(args.files[0]), Path(args.files[1])), indent=2))
        return 0
    if args.inventory:
        print(json.dumps(inventory_files([Path(item) for item in args.files]), indent=2))
        return 0
    print(json.dumps(probe_files([Path(item) for item in args.files]), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
