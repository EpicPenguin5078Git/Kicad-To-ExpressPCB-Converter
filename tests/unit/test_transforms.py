from kicad_expresspcb.ir.geometry import Point
from kicad_expresspcb.transforms.coordinate_system import mirror_x, rotate


def test_rotate_90_degrees():
    rotated = rotate(Point(1_000_000, 0), 90)
    assert rotated.x_nm == 0
    assert rotated.y_nm == 1_000_000


def test_mirror_x():
    mirrored = mirror_x(Point(5, 7))
    assert mirrored.x_nm == -5
    assert mirrored.y_nm == 7
