from __future__ import annotations

NM_PER_MM = 1_000_000


def mm_to_nm(value: float | int) -> int:
    return int(round(float(value) * NM_PER_MM))


def nm_to_mm(value: int | None) -> float | None:
    if value is None:
        return None
    return value / NM_PER_MM
