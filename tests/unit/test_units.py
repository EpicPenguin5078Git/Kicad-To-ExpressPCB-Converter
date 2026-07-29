from kicad_expresspcb.units import mm_to_nm, nm_to_mm


def test_unit_roundtrip():
    assert mm_to_nm(1.25) == 1_250_000
    assert nm_to_mm(1_250_000) == 1.25
