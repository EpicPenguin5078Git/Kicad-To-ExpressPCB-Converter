from __future__ import annotations

from kicad_expresspcb.expresspcb.plus_writer import (
    approximate_circle_points,
    build_native_rows,
    classify_filled_polygon_contours,
    extract_zone_filled_polygons,
    filled_poly_to_rectangle_rrb,
    filled_poly_to_silkscreen_rrb,
    graphic_to_rrb_objects,
    graphic_poly_is_filled,
    pad_to_rrb,
    polygon_fill_to_rectangles,
    points_to_axis_aligned_rectangle,
    should_group_footprint_native_objects,
    should_skip_redundant_footprint_circle,
    text_to_rrb,
    transform_local_point,
    zone_fill_stripe_height_nm,
    zone_to_rrb,
)
from kicad_expresspcb.expresspcb.base import WriterOptions
from kicad_expresspcb.ir.board import Board
from kicad_expresspcb.ir.geometry import Point, Size
from kicad_expresspcb.ir.objects import BoardText, Footprint, GraphicPrimitive, Pad, SourceContext, Zone


def make_footprint(reference: str, rotation_deg: float = 0.0) -> Footprint:
    return Footprint(
        id=f"{reference}-id",
        library_link="Test:Footprint",
        reference=reference,
        value=reference,
        position=Point(x_nm=100_000_000, y_nm=50_000_000),
        rotation_deg=rotation_deg,
        layer="F.Cu",
        source=SourceContext(kind="footprint"),
    )


def make_graphic(kind: str, layer: str, points: list[Point]) -> GraphicPrimitive:
    return GraphicPrimitive(
        id=f"{kind}-{layer}",
        kind=kind,
        layer=layer,
        points=points,
        width_nm=120_000,
        text=None,
        source=SourceContext(kind=kind),
    )


def test_transform_local_point_rotates_footprint_space_into_board_space():
    footprint = make_footprint("C1", rotation_deg=90.0)
    point = Point(x_nm=7_500_000, y_nm=0)

    transformed = transform_local_point(point, footprint)

    assert transformed.x_nm == 100_000_000
    assert transformed.y_nm == 42_500_000


def test_graphic_to_rrb_objects_interprets_circle_points_as_end_then_center():
    footprint = make_footprint("U1")
    circle = make_graphic(
        "fp_circle",
        "F.SilkS",
        [
            Point(x_nm=10_160_000, y_nm=1_270_000),
            Point(x_nm=0, y_nm=0),
        ],
    )

    decision = graphic_to_rrb_objects(circle, 1, footprint)
    objects = decision.objects

    assert len(objects) == 48
    assert decision.diagnostics == []
    xs = [obj.position.x_nm for obj in objects]
    ys = [obj.position.y_nm for obj in objects]
    assert min(xs) < footprint.position.x_nm
    assert max(xs) > footprint.position.x_nm
    assert min(ys) < footprint.position.y_nm
    assert max(ys) > footprint.position.y_nm


def test_should_skip_redundant_footprint_circle_for_dense_silkscreen_body():
    footprint = make_footprint("C1")
    footprint.graphics = [
        make_graphic(
            "fp_line",
            "F.SilkS",
            [Point(x_nm=index, y_nm=0), Point(x_nm=index, y_nm=1_000_000)],
        )
        for index in range(120)
    ]
    circle = make_graphic(
        "fp_circle",
        "F.SilkS",
        [Point(x_nm=5_000_000, y_nm=0), Point(x_nm=0, y_nm=0)],
    )
    footprint.graphics.append(circle)

    assert should_skip_redundant_footprint_circle(circle, footprint) is True


def test_should_skip_redundant_footprint_circle_for_single_socket_outline():
    footprint = make_footprint("U1")
    footprint.pads = [object()] * 9
    circle = make_graphic(
        "fp_circle",
        "F.SilkS",
        [Point(x_nm=5_000_000, y_nm=0), Point(x_nm=0, y_nm=0)],
    )
    footprint.graphics = [circle]

    assert should_skip_redundant_footprint_circle(circle, footprint) is True


def test_should_keep_circle_when_it_is_not_obviously_decorative():
    footprint = make_footprint("TP1")
    footprint.pads = [object()] * 2
    circle = make_graphic(
        "fp_circle",
        "F.SilkS",
        [Point(x_nm=5_000_000, y_nm=0), Point(x_nm=0, y_nm=0)],
    )
    footprint.graphics = [circle]

    assert should_skip_redundant_footprint_circle(circle, footprint) is False


def test_approximate_circle_points_returns_closed_loop():
    points = approximate_circle_points(Point(x_nm=0, y_nm=0), Point(x_nm=5_000_000, y_nm=0))

    assert len(points) == 49
    assert points[0] == points[-1]


def test_pad_to_rrb_approximates_custom_copper_pad_by_bounding_box_without_polygon_primitives():
    footprint = make_footprint("U1")
    pad = Pad(
        id="custom-pad",
        number="1",
        kind="connect",
        shape="custom",
        position=Point(x_nm=2_000_000, y_nm=0),
        size=Size(width_nm=4_000_000, height_nm=1_500_000),
        drill_nm=None,
        drill_slot_nm=None,
        rotation_deg=0.0,
        layers=["B.Cu", "B.Mask"],
        net_name=None,
        source=SourceContext(kind="pad"),
    )

    decision = pad_to_rrb(pad, footprint, 7)

    assert len(decision.objects) == 1
    assert decision.objects[0].layer == "BottomCopper"
    assert decision.objects[0].style == "Rectangular"
    assert {item.code for item in decision.diagnostics} == {"KXP719_PAD_SHAPE_APPROXIMATED"}


def test_pad_to_rrb_preserves_roundrect_smd_pad_as_copper_polygon():
    footprint = make_footprint("U1")
    pad = Pad(
        id="roundrect-pad",
        number="1",
        kind="smd",
        shape="roundrect",
        position=Point(x_nm=0, y_nm=0),
        size=Size(width_nm=4_000_000, height_nm=2_000_000),
        drill_nm=None,
        drill_slot_nm=None,
        rotation_deg=0.0,
        layers=["F.Cu", "F.Mask"],
        net_name=None,
        source=SourceContext(kind="pad", raw=["pad", "1", "smd", "roundrect", ["roundrect_rratio", "0.25"]]),
    )

    decision = pad_to_rrb(pad, footprint, 7)

    assert len(decision.objects) == 1
    assert decision.objects[0].object_type == "Polygon"
    assert decision.objects[0].layer == "TopCopper"
    assert len(decision.objects[0].vertices) == 17
    assert {item.code for item in decision.diagnostics} == {"KXP740_PAD_OUTLINE_PRESERVED"}


def test_pad_to_rrb_preserves_chamfered_smd_pad_as_copper_polygon():
    footprint = make_footprint("U1")
    pad = Pad(
        id="chamfered-pad",
        number="1",
        kind="smd",
        shape="roundrect",
        position=Point(x_nm=0, y_nm=0),
        size=Size(width_nm=4_000_000, height_nm=2_000_000),
        drill_nm=None,
        drill_slot_nm=None,
        rotation_deg=0.0,
        layers=["B.Cu", "B.Mask"],
        net_name=None,
        source=SourceContext(
            kind="pad",
            raw=[
                "pad", "1", "smd", "roundrect", ["roundrect_rratio", "0"],
                ["chamfer_ratio", "0.25"], ["chamfer", "bottom_left"],
            ],
        ),
    )

    decision = pad_to_rrb(pad, footprint, 8)

    assert len(decision.objects) == 1
    polygon = decision.objects[0]
    assert polygon.object_type == "Polygon"
    assert polygon.layer == "BottomCopper"
    assert len(polygon.vertices) == 5
    assert (98_000_000, 50_500_000) in [(vertex.point.x_nm, vertex.point.y_nm) for vertex in polygon.vertices]
    assert {item.code for item in decision.diagnostics} == {"KXP740_PAD_OUTLINE_PRESERVED"}


def test_pad_to_rrb_preserves_custom_pad_filled_polygons():
    footprint = make_footprint("J1", rotation_deg=90.0)
    pad = Pad(
        id="custom-pad",
        number="1",
        kind="connect",
        shape="custom",
        position=Point(x_nm=2_000_000, y_nm=0),
        size=Size(width_nm=1_500_000, height_nm=1_500_000),
        drill_nm=None,
        drill_slot_nm=None,
        rotation_deg=90.0,
        layers=["B.Cu", "B.Mask"],
        net_name=None,
        source=SourceContext(
            kind="pad",
            raw=[
                "pad",
                "1",
                "connect",
                "custom",
                ["options", ["anchor", "rect"]],
                [
                    "primitives",
                    [
                        "gr_poly",
                        ["pts", ["xy", "0", "0"], ["xy", "1", "0"], ["xy", "0", "1"]],
                        ["fill", "yes"],
                    ],
                ],
            ],
        ),
    )

    decision = pad_to_rrb(pad, footprint, 7)

    assert len(decision.objects) == 2
    anchor, native = decision.objects
    assert anchor.object_type == "Pad"
    assert anchor.style == "Rectangular"
    assert anchor.layer == "BottomCopper"
    assert native.object_type == "Polygon"
    assert native.layer == "BottomCopper"
    assert [(vertex.point.x_nm, vertex.point.y_nm) for vertex in native.vertices] == [
        (100_000_000, 48_000_000),
        (99_000_000, 48_000_000),
        (100_000_000, 47_000_000),
    ]
    assert decision.native_pad_count == 1
    assert {item.code for item in decision.diagnostics} == {"KXP738_CUSTOM_PAD_POLYGONS_PRESERVED"}


def test_pad_to_rrb_preserves_custom_pad_filled_circles_and_polygons():
    footprint = make_footprint("JP1")
    pad = Pad(
        id="custom-pad-with-circles",
        number="1",
        kind="connect",
        shape="custom",
        position=Point(x_nm=2_000_000, y_nm=0),
        size=Size(width_nm=1_000_000, height_nm=500_000),
        drill_nm=None,
        drill_slot_nm=None,
        rotation_deg=0.0,
        layers=["B.Cu", "B.Mask"],
        net_name=None,
        source=SourceContext(
            kind="pad",
            raw=[
                "pad", "1", "connect", "custom", ["options", ["anchor", "rect"]],
                ["primitives",
                    ["gr_circle", ["center", "0", "-0.25"], ["end", "0.5", "-0.25"], ["width", "0"], ["fill", "yes"]],
                    ["gr_poly", ["pts", ["xy", "0", "0"], ["xy", "1", "0"], ["xy", "0", "1"]], ["fill", "yes"]],
                ],
            ],
        ),
    )

    decision = pad_to_rrb(pad, footprint, 7)

    assert [item.object_type for item in decision.objects] == ["Pad", "Polygon", "Polygon"]
    circle, triangle = decision.objects[1:]
    # RRB polygon serialization removes the duplicate closing vertex.
    assert len(circle.vertices) == 48
    assert circle.vertices[0].point != circle.vertices[-1].point
    assert len(triangle.vertices) == 3
    assert {item.code for item in decision.diagnostics} == {"KXP738_CUSTOM_PAD_POLYGONS_PRESERVED"}


def test_pad_to_rrb_preserves_custom_pad_filled_rectangles_and_stroked_paths():
    footprint = make_footprint("J1")
    pad = Pad(
        id="custom-pad-with-paths",
        number="1",
        kind="connect",
        shape="custom",
        position=Point(x_nm=0, y_nm=0),
        size=Size(width_nm=4_000_000, height_nm=4_000_000),
        drill_nm=None,
        drill_slot_nm=None,
        rotation_deg=0.0,
        layers=["B.Cu", "B.Mask"],
        net_name=None,
        source=SourceContext(
            kind="pad",
            raw=[
                "pad", "1", "connect", "custom", ["options", ["anchor", "circle"]],
                ["primitives",
                    ["gr_rect", ["start", "-1", "-1"], ["end", "1", "1"], ["width", "0"], ["fill", "yes"]],
                    ["gr_line", ["start", "-2", "0"], ["end", "2", "0"], ["width", "0.2"]],
                    ["gr_arc", ["start", "0", "-2"], ["mid", "2", "0"], ["end", "0", "2"], ["width", "0.2"]],
                ],
            ],
        ),
    )

    decision = pad_to_rrb(pad, footprint, 7)

    assert len(decision.objects) == 27  # Anchor, rectangle, line, and 24 arc segments.
    assert decision.objects[0].object_type == "Pad"
    assert decision.objects[0].style == "Elliptical"
    assert decision.objects[1].object_type == "Polygon"
    assert all(item.object_type == "Line" for item in decision.objects[2:])
    assert all(item.layer == "BottomCopper" for item in decision.objects)
    assert {item.code for item in decision.diagnostics} == {"KXP738_CUSTOM_PAD_POLYGONS_PRESERVED"}


def test_pad_to_rrb_warns_when_a_plated_slot_is_reduced_to_a_round_drill():
    footprint = make_footprint("J1")
    pad = Pad(
        id="slotted-pad",
        number="1",
        kind="thru_hole",
        shape="oval",
        position=Point(x_nm=0, y_nm=0),
        size=Size(width_nm=2_000_000, height_nm=3_000_000),
        drill_nm=1_000_000,
        drill_slot_nm=Size(width_nm=1_000_000, height_nm=2_000_000),
        rotation_deg=0.0,
        layers=["*.Cu", "*.Mask"],
        net_name=None,
        source=SourceContext(kind="pad"),
    )

    decision = pad_to_rrb(pad, footprint, 8)

    assert len(decision.objects) == 1
    assert decision.objects[0].hole_diameter_nm == 1_000_000
    assert {item.code for item in decision.diagnostics} == {"KXP737_SLOT_DRILL_APPROXIMATED"}


def test_pad_to_rrb_omits_non_plated_holes_to_avoid_creating_copper_pads():
    footprint = make_footprint("H1")
    pad = Pad(
        id="mounting-slot",
        number="",
        kind="np_thru_hole",
        shape="oval",
        position=Point(x_nm=0, y_nm=0),
        size=Size(width_nm=4_000_000, height_nm=1_500_000),
        drill_nm=4_000_000,
        drill_slot_nm=Size(width_nm=4_000_000, height_nm=1_500_000),
        rotation_deg=0.0,
        layers=["*.Cu", "*.Mask"],
        net_name=None,
        source=SourceContext(kind="pad"),
    )

    decision = pad_to_rrb(pad, footprint, 9)

    assert decision.objects == []
    assert {item.code for item in decision.diagnostics} == {"KXP736_NPTH_OMITTED"}


def test_pad_to_rrb_omits_paste_only_pad_with_explicit_policy_diagnostic():
    footprint = make_footprint("U1")
    pad = Pad(
        id="paste-pad",
        number="1",
        kind="smd",
        shape="roundrect",
        position=Point(x_nm=0, y_nm=0),
        size=Size(width_nm=1_000_000, height_nm=1_000_000),
        drill_nm=None,
        drill_slot_nm=None,
        rotation_deg=0.0,
        layers=["B.Paste"],
        net_name=None,
        source=SourceContext(kind="pad"),
    )

    decision = pad_to_rrb(pad, footprint, 8)

    assert decision.objects == []
    assert {item.code for item in decision.diagnostics} == {"KXP718_PAD_OMITTED_NON_COPPER"}


def test_text_to_rrb_omits_documentation_layer_text_by_default():
    footprint = make_footprint("U1")
    text = BoardText(
        id="doc-text",
        text="NOTE",
        position=Point(x_nm=0, y_nm=0),
        rotation_deg=0.0,
        layer="Cmts.User",
        size_nm=Size(width_nm=1_000_000, height_nm=1_500_000),
        thickness_nm=150_000,
        mirrored=False,
        source=SourceContext(kind="fp_text"),
    )

    decision = text_to_rrb(text, footprint, 9)

    assert decision.object is None
    assert {item.code for item in decision.diagnostics} == {"KXP712_TEXT_NOT_NATIVE"}


def test_text_to_rrb_omits_fab_layer_text_by_default():
    footprint = make_footprint("U1")
    text = BoardText(
        id="fab-text",
        text="U1",
        position=Point(x_nm=0, y_nm=0),
        rotation_deg=0.0,
        layer="F.Fab",
        size_nm=Size(width_nm=1_000_000, height_nm=1_500_000),
        thickness_nm=150_000,
        mirrored=False,
        source=SourceContext(kind="fp_text"),
    )

    decision = text_to_rrb(text, footprint, 11)

    assert decision.object is None
    assert {item.code for item in decision.diagnostics} == {"KXP735_TEXT_OMITTED_FAB"}


def test_text_to_rrb_includes_fab_layer_text_when_requested():
    footprint = make_footprint("U1")
    text = BoardText(
        id="fab-text",
        text="U1",
        position=Point(x_nm=0, y_nm=0),
        rotation_deg=0.0,
        layer="F.Fab",
        size_nm=Size(width_nm=1_000_000, height_nm=1_500_000),
        thickness_nm=150_000,
        mirrored=False,
        source=SourceContext(kind="fp_text"),
    )

    decision = text_to_rrb(text, footprint, 11, WriterOptions(include_fabrication_text=True))

    assert decision.object is not None
    assert decision.object.layer == "TopSilkscreen"
    assert decision.object.text == "U1"
    assert {item.code for item in decision.diagnostics} == {"KXP717_TEXT_LAYER_APPROXIMATED"}


def test_text_to_rrb_preserves_absolute_text_angle_for_rotated_footprints():
    footprint = make_footprint("R1", rotation_deg=180.0)
    text = BoardText(
        id="absolute-angle-text",
        text="R1",
        position=Point(x_nm=0, y_nm=0),
        rotation_deg=0.0,
        layer="F.SilkS",
        size_nm=Size(width_nm=1_000_000, height_nm=1_500_000),
        thickness_nm=150_000,
        mirrored=False,
        source=SourceContext(kind="property"),
    )

    decision = text_to_rrb(text, footprint, 12)

    assert decision.object is not None
    assert decision.object.layer == "TopSilkscreen"
    assert decision.object.angle_deg is None


def test_text_to_rrb_preserves_vertical_text_angle_for_rotated_footprints():
    footprint = make_footprint("D2", rotation_deg=90.0)
    text = BoardText(
        id="vertical-angle-text",
        text="D2",
        position=Point(x_nm=0, y_nm=0),
        rotation_deg=90.0,
        layer="F.SilkS",
        size_nm=Size(width_nm=1_000_000, height_nm=1_500_000),
        thickness_nm=150_000,
        mirrored=False,
        source=SourceContext(kind="property"),
    )

    decision = text_to_rrb(text, footprint, 13)

    assert decision.object is not None
    assert decision.object.layer == "TopSilkscreen"
    assert decision.object.angle_deg == 90.0


def test_text_to_rrb_preserves_mirrored_bottom_text_with_approximation_note():
    footprint = make_footprint("U1")
    text = BoardText(
        id="mirrored-text",
        text="BOTTOM",
        position=Point(x_nm=0, y_nm=0),
        rotation_deg=180.0,
        layer="B.SilkS",
        size_nm=Size(width_nm=1_000_000, height_nm=1_500_000),
        thickness_nm=150_000,
        mirrored=True,
        source=SourceContext(kind="fp_text"),
    )

    decision = text_to_rrb(text, footprint, 14)

    assert decision.object is not None
    assert decision.object.layer == "BottomSilkscreen"
    assert decision.object.text == "BOTTOM"
    assert decision.object.angle_deg is None
    assert {item.code for item in decision.diagnostics} == {"KXP733_TEXT_MIRROR_APPROXIMATED"}


def test_graphic_to_rrb_objects_omits_non_fabrication_layers_by_policy():
    graphic = make_graphic(
        "gr_line",
        "Dwgs.User",
        [Point(x_nm=0, y_nm=0), Point(x_nm=5_000_000, y_nm=0)],
    )

    decision = graphic_to_rrb_objects(graphic, 10)

    assert decision.objects == []
    assert {item.code for item in decision.diagnostics} == {"KXP721_GRAPHIC_OMITTED_NONFAB_LAYER"}


def test_graphic_to_rrb_objects_preserves_mirrored_board_text_with_approximation_note():
    graphic = GraphicPrimitive(
        id="mirrored-board-text",
        kind="gr_text",
        layer="B.SilkS",
        points=[],
        width_nm=150_000,
        text="BOTTOM",
        source=SourceContext(
            kind="gr_text",
            raw=[
                "gr_text",
                "BOTTOM",
                ["at", "10", "20", "180"],
                ["layer", "B.SilkS"],
                ["effects", ["font", ["size", "1", "1"], ["thickness", "0.15"]], ["justify", "mirror"]],
            ],
        ),
    )

    decision = graphic_to_rrb_objects(graphic, 13)

    assert len(decision.objects) == 1
    assert decision.objects[0].object_type == "Text"
    assert decision.objects[0].layer == "BottomSilkscreen"
    assert decision.objects[0].text == "BOTTOM"
    assert decision.objects[0].angle_deg is None
    assert {item.code for item in decision.diagnostics} == {"KXP733_TEXT_MIRROR_APPROXIMATED"}


def test_graphic_to_rrb_objects_renders_silkscreen_polygons_as_outlines():
    graphic = make_graphic(
        "fp_poly",
        "F.SilkS",
        [
            Point(x_nm=0, y_nm=0),
            Point(x_nm=4_000_000, y_nm=0),
            Point(x_nm=4_000_000, y_nm=3_000_000),
            Point(x_nm=0, y_nm=3_000_000),
        ],
    )
    footprint = make_footprint("U1")

    decision = graphic_to_rrb_objects(graphic, 20, footprint)

    assert decision.diagnostics == []
    assert len(decision.objects) == 4
    assert {item.object_type for item in decision.objects} == {"Line"}


def test_graphic_to_rrb_objects_renders_footprint_rect_silkscreen_as_outline():
    footprint = make_footprint("R1")
    graphic = make_graphic(
        "fp_rect",
        "F.SilkS",
        [
            Point(x_nm=1_810_000, y_nm=-1_370_000),
            Point(x_nm=8_350_000, y_nm=1_370_000),
        ],
    )

    decision = graphic_to_rrb_objects(graphic, 21, footprint)

    assert decision.diagnostics == []
    assert len(decision.objects) == 4
    assert {item.object_type for item in decision.objects} == {"Line"}


def test_graphic_poly_is_filled_detects_zero_stroke_filled_silk_poly():
    graphic = GraphicPrimitive(
        id="filled-silk",
        kind="fp_poly",
        layer="F.SilkS",
        points=[
            Point(x_nm=0, y_nm=0),
            Point(x_nm=4_000_000, y_nm=0),
            Point(x_nm=4_000_000, y_nm=3_000_000),
            Point(x_nm=0, y_nm=3_000_000),
        ],
        width_nm=0,
        text=None,
        source=SourceContext(
            kind="fp_poly",
            raw=[
                "fp_poly",
                ["pts", ["xy", "0", "0"], ["xy", "4", "0"], ["xy", "4", "3"], ["xy", "0", "3"]],
                ["stroke", ["width", "0"], ["type", "solid"]],
                ["fill", "yes"],
            ],
        ),
    )

    assert graphic_poly_is_filled(graphic) is True


def test_filled_poly_to_rectangle_rrb_maps_axis_aligned_rectangle():
    graphic = GraphicPrimitive(
        id="filled-rect",
        kind="fp_poly",
        layer="F.SilkS",
        points=[
            Point(x_nm=0, y_nm=0),
            Point(x_nm=4_000_000, y_nm=0),
            Point(x_nm=4_000_000, y_nm=3_000_000),
            Point(x_nm=0, y_nm=3_000_000),
        ],
        width_nm=0,
        text=None,
        source=SourceContext(kind="fp_poly"),
    )

    native = filled_poly_to_rectangle_rrb(graphic, 40, "TopSilkscreen", None)

    assert native is not None
    assert native.object_type == "Rectangle"
    assert native.position == Point(x_nm=0, y_nm=0)
    assert native.size == Size(width_nm=4_000_000, height_nm=3_000_000)


def test_points_to_axis_aligned_rectangle_accepts_closed_rectangular_loop():
    rectangle = points_to_axis_aligned_rectangle(
        [
            Point(x_nm=10, y_nm=20),
            Point(x_nm=40, y_nm=20),
            Point(x_nm=40, y_nm=80),
            Point(x_nm=10, y_nm=80),
            Point(x_nm=10, y_nm=20),
        ]
    )

    assert rectangle == (Point(x_nm=10, y_nm=20), Size(width_nm=30, height_nm=60))


def test_zone_to_rrb_maps_single_rectangular_copper_zone_to_rectangle():
    zone = Zone(
        id="zone-1",
        layer="B.Cu",
        net_name="GND",
        polygons=[
            [
                Point(x_nm=10, y_nm=20),
                Point(x_nm=40, y_nm=20),
                Point(x_nm=40, y_nm=80),
                Point(x_nm=10, y_nm=80),
            ]
        ],
        source=SourceContext(kind="zone"),
    )

    decision = zone_to_rrb(zone, 52)

    assert len(decision.objects) == 1
    assert decision.objects[0].object_type == "Rectangle"
    assert decision.objects[0].layer == "BottomCopper"
    assert decision.objects[0].position == Point(x_nm=10, y_nm=20)
    assert decision.objects[0].size == Size(width_nm=30, height_nm=60)
    assert {item.code for item in decision.diagnostics} == {"KXP724_ZONE_APPROXIMATED_RECT"}


def test_zone_to_rrb_rejects_non_rectangular_zone_without_guessing():
    zone = Zone(
        id="zone-2",
        layer="F.Cu",
        net_name="SIG",
        polygons=[
            [
                Point(x_nm=0, y_nm=0),
                Point(x_nm=40, y_nm=0),
                Point(x_nm=40, y_nm=10),
                Point(x_nm=20, y_nm=10),
                Point(x_nm=20, y_nm=30),
                Point(x_nm=0, y_nm=30),
            ]
        ],
        source=SourceContext(kind="zone"),
    )

    decision = zone_to_rrb(zone, 53)

    assert decision.objects == []
    assert {item.code for item in decision.diagnostics} == {"KXP725_ZONE_NOT_NATIVE"}


def test_extract_zone_filled_polygons_reads_raw_filled_polygon_points():
    zone = Zone(
        id="zone-fill",
        layer="B.Cu",
        net_name="GND",
        polygons=[],
        source=SourceContext(
            kind="zone",
            raw=[
                "zone",
                [
                    "filled_polygon",
                    [
                        "pts",
                        ["xy", "1.0", "2.0"],
                        ["xy", "3.0", "2.0"],
                        ["xy", "3.0", "4.0"],
                        ["xy", "1.0", "4.0"],
                    ],
                ],
            ],
        ),
    )

    polygons = extract_zone_filled_polygons(zone)

    assert polygons == [[
        Point(x_nm=1_000_000, y_nm=2_000_000),
        Point(x_nm=3_000_000, y_nm=2_000_000),
        Point(x_nm=3_000_000, y_nm=4_000_000),
        Point(x_nm=1_000_000, y_nm=4_000_000),
    ]]


def test_classify_filled_polygon_contours_marks_nested_loop_as_keepout():
    contours = classify_filled_polygon_contours(
        [
            [
                Point(x_nm=0, y_nm=0),
                Point(x_nm=10_000_000, y_nm=0),
                Point(x_nm=10_000_000, y_nm=10_000_000),
                Point(x_nm=0, y_nm=10_000_000),
            ],
            [
                Point(x_nm=3_000_000, y_nm=3_000_000),
                Point(x_nm=7_000_000, y_nm=3_000_000),
                Point(x_nm=7_000_000, y_nm=7_000_000),
                Point(x_nm=3_000_000, y_nm=7_000_000),
            ],
        ]
    )

    assert len(contours) == 2
    assert contours[0].is_keepout is False
    assert contours[1].is_keepout is True


def test_polygon_fill_to_rectangles_builds_multiple_rectangles_for_u_shape():
    rectangles = polygon_fill_to_rectangles(
        [
            Point(x_nm=0, y_nm=0),
            Point(x_nm=6_000_000, y_nm=0),
            Point(x_nm=6_000_000, y_nm=2_000_000),
            Point(x_nm=4_000_000, y_nm=2_000_000),
            Point(x_nm=4_000_000, y_nm=4_000_000),
            Point(x_nm=2_000_000, y_nm=4_000_000),
            Point(x_nm=2_000_000, y_nm=2_000_000),
            Point(x_nm=0, y_nm=2_000_000),
        ],
        stripe_height_nm=1_000_000,
    )

    assert len(rectangles) == 2
    assert any(size.width_nm == 6_000_000 for _, size in rectangles)


def test_zone_to_rrb_prefers_filled_polygon_geometry_over_authored_box():
    zone = Zone(
        id="zone-fill",
        layer="B.Cu",
        net_name="GND",
        polygons=[
            [
                Point(x_nm=0, y_nm=0),
                Point(x_nm=8_000_000, y_nm=0),
                Point(x_nm=8_000_000, y_nm=8_000_000),
                Point(x_nm=0, y_nm=8_000_000),
            ]
        ],
        source=SourceContext(
            kind="zone",
            raw=[
                "zone",
                ["min_thickness", "1.0"],
                [
                    "filled_polygon",
                    [
                        "pts",
                        ["xy", "0", "0"],
                        ["xy", "6", "0"],
                        ["xy", "6", "2"],
                        ["xy", "4", "2"],
                        ["xy", "4", "4"],
                        ["xy", "2", "4"],
                        ["xy", "2", "2"],
                        ["xy", "0", "2"],
                    ],
                ],
            ],
        ),
    )

    decision = zone_to_rrb(zone, 60)

    assert len(decision.objects) == 1
    assert decision.objects[0].object_type == "Polygon"
    assert decision.objects[0].style == ""
    assert {item.code for item in decision.diagnostics} == {"KXP732_ZONE_NATIVE_SOLID_POLYGON_FILL"}


def test_zone_to_rrb_maps_rectangular_filled_polygon_directly_to_native_rectangle():
    zone = Zone(
        id="zone-native-rect",
        layer="F.Cu",
        net_name="GND",
        polygons=[
            [
                Point(x_nm=0, y_nm=0),
                Point(x_nm=8_000_000, y_nm=0),
                Point(x_nm=8_000_000, y_nm=8_000_000),
                Point(x_nm=0, y_nm=8_000_000),
            ]
        ],
        source=SourceContext(
            kind="zone",
            raw=[
                "zone",
                ["min_thickness", "0.254"],
                [
                    "filled_polygon",
                    [
                        "pts",
                        ["xy", "1", "2"],
                        ["xy", "5", "2"],
                        ["xy", "5", "7"],
                        ["xy", "1", "7"],
                    ],
                ],
            ],
        ),
    )

    decision = zone_to_rrb(zone, 61)

    assert len(decision.objects) == 1
    assert decision.objects[0].object_type == "Rectangle"
    assert decision.objects[0].style == ""
    assert decision.objects[0].layer == "TopCopper"
    assert decision.objects[0].position == Point(x_nm=1_000_000, y_nm=2_000_000)
    assert decision.objects[0].size == Size(width_nm=4_000_000, height_nm=5_000_000)
    assert {item.code for item in decision.diagnostics} == {"KXP731_ZONE_NATIVE_SOLID_RECT_FILL"}


def test_zone_to_rrb_maps_nonrectangular_filled_polygon_directly_to_native_polygon():
    zone = Zone(
        id="zone-native-poly",
        layer="F.Cu",
        net_name="GND",
        polygons=[
            [
                Point(x_nm=0, y_nm=0),
                Point(x_nm=8_000_000, y_nm=0),
                Point(x_nm=8_000_000, y_nm=8_000_000),
                Point(x_nm=0, y_nm=8_000_000),
            ]
        ],
        source=SourceContext(
            kind="zone",
            raw=[
                "zone",
                ["min_thickness", "0.254"],
                [
                    "filled_polygon",
                    [
                        "pts",
                        ["xy", "23.5", "20"],
                        ["xy", "23.5", "38.5"],
                        ["xy", "50.5", "39"],
                        ["xy", "50.5", "21"],
                    ],
                ],
            ],
        ),
    )

    decision = zone_to_rrb(zone, 62)

    assert len(decision.objects) == 1
    assert decision.objects[0].object_type == "Polygon"
    assert decision.objects[0].style == ""
    assert decision.objects[0].layer == "TopCopper"
    assert len(decision.objects[0].vertices) == 4
    assert {item.code for item in decision.diagnostics} == {"KXP732_ZONE_NATIVE_SOLID_POLYGON_FILL"}


def test_zone_to_rrb_maps_nested_filled_contours_to_fill_and_keepout_objects():
    zone = Zone(
        id="zone-void",
        layer="F.Cu",
        net_name="GND",
        polygons=[
            [
                Point(x_nm=0, y_nm=0),
                Point(x_nm=10_000_000, y_nm=0),
                Point(x_nm=10_000_000, y_nm=10_000_000),
                Point(x_nm=0, y_nm=10_000_000),
            ]
        ],
        source=SourceContext(
            kind="zone",
            raw=[
                "zone",
                ["min_thickness", "0.254"],
                [
                    "filled_polygon",
                    [
                        "pts",
                        ["xy", "0", "0"],
                        ["xy", "10", "0"],
                        ["xy", "10", "10"],
                        ["xy", "0", "10"],
                    ],
                ],
                [
                    "filled_polygon",
                    [
                        "pts",
                        ["xy", "3", "3"],
                        ["xy", "7", "3"],
                        ["xy", "7", "7"],
                        ["xy", "3", "7"],
                    ],
                ],
            ],
        ),
    )

    decision = zone_to_rrb(zone, 63)

    assert len(decision.objects) == 2
    assert [item.object_type for item in decision.objects] == ["Rectangle", "Rectangle"]
    assert [item.style for item in decision.objects] == ["", "FillKeepOut"]
    assert {item.code for item in decision.diagnostics} == {"KXP731_ZONE_NATIVE_SOLID_RECT_FILL"}


def test_zone_fill_stripe_height_uses_finer_bounded_resolution():
    zone = Zone(
        id="zone-stripe",
        layer="B.Cu",
        net_name="GND",
        polygons=[],
        source=SourceContext(
            kind="zone",
            raw=["zone", ["min_thickness", "0.254"]],
        ),
    )

    assert zone_fill_stripe_height_nm(zone) == 50_000


def test_graphic_to_rrb_objects_maps_non_rectangular_filled_silk_poly_to_polygon():
    graphic = GraphicPrimitive(
        id="filled-u-shape",
        kind="fp_poly",
        layer="F.SilkS",
        points=[
            Point(x_nm=0, y_nm=0),
            Point(x_nm=4_000_000, y_nm=0),
            Point(x_nm=4_000_000, y_nm=1_000_000),
            Point(x_nm=3_000_000, y_nm=1_000_000),
            Point(x_nm=3_000_000, y_nm=2_000_000),
            Point(x_nm=0, y_nm=2_000_000),
        ],
        width_nm=0,
        text=None,
        source=SourceContext(
            kind="fp_poly",
            raw=[
                "fp_poly",
                ["pts"],
                ["stroke", ["width", "0"], ["type", "solid"]],
                ["fill", "yes"],
            ],
        ),
    )

    decision = graphic_to_rrb_objects(graphic, 41, make_footprint("U1"))

    assert decision.diagnostics == []
    assert len(decision.objects) == 1
    assert decision.objects[0].object_type == "Polygon"
    assert decision.objects[0].layer == "TopSilkscreen"
    assert len(decision.objects[0].vertices) == 6


def test_filled_poly_to_silkscreen_rrb_keeps_non_rectangular_vertices():
    graphic = make_graphic(
        "fp_poly",
        "F.SilkS",
        [
            Point(x_nm=0, y_nm=0),
            Point(x_nm=2_000_000, y_nm=0),
            Point(x_nm=1_000_000, y_nm=1_500_000),
        ],
    )

    native = filled_poly_to_silkscreen_rrb(graphic, 42, "TopSilkscreen", None)

    assert native is not None
    assert native.object_type == "Polygon"
    assert [vertex.point for vertex in native.vertices] == graphic.points


def test_should_group_footprint_native_objects_requires_emitted_pads():
    footprint = make_footprint("LOGO")
    text = BoardText(
        id="logo-text",
        text="LOGO",
        position=Point(x_nm=0, y_nm=0),
        rotation_deg=0.0,
        layer="F.SilkS",
        size_nm=Size(width_nm=1_000_000, height_nm=1_500_000),
        thickness_nm=150_000,
        mirrored=False,
        source=SourceContext(kind="fp_text"),
    )
    native_text = text_to_rrb(text, footprint, 1).object

    assert native_text is not None
    assert should_group_footprint_native_objects(footprint, [native_text], native_pad_count=0) is False


def test_build_native_rows_groups_component_like_footprint_children():
    footprint = make_footprint("U1")
    footprint.pads = [
        Pad(
            id="pad-1",
            number="1",
            kind="smd",
            shape="rect",
            position=Point(x_nm=0, y_nm=0),
            size=Size(width_nm=1_000_000, height_nm=1_000_000),
            drill_nm=None,
            drill_slot_nm=None,
            rotation_deg=0.0,
            layers=["F.Cu", "F.Mask"],
            net_name=None,
            source=SourceContext(kind="pad"),
        ),
        Pad(
            id="pad-2",
            number="2",
            kind="smd",
            shape="rect",
            position=Point(x_nm=2_000_000, y_nm=0),
            size=Size(width_nm=1_000_000, height_nm=1_000_000),
            drill_nm=None,
            drill_slot_nm=None,
            rotation_deg=0.0,
            layers=["F.Cu", "F.Mask"],
            net_name=None,
            source=SourceContext(kind="pad"),
        ),
    ]
    footprint.graphics = [
        make_graphic(
            "fp_line",
            "F.SilkS",
            [Point(x_nm=0, y_nm=0), Point(x_nm=2_000_000, y_nm=0)],
        )
    ]
    board = Board(
        source_path=__import__("pathlib").Path("group-test.kicad_pcb"),
        host=None,
        generator=None,
        generator_version=None,
        version=None,
        paper=None,
        embedded_fonts=None,
        thickness_nm=None,
        footprints=[footprint],
    )

    build = build_native_rows(board, WriterOptions(experimental_native_output=True))
    group_rows = [row for row in build.rows if row.get("Type") == "Group"]
    child_rows = [row for row in build.rows if row.get("Type") in {"Pad", "Line"}]

    assert len(group_rows) == 1
    assert build.counts["Group"] == 1
    assert all(row.get("GroupId") == group_rows[0]["Id"] for row in child_rows)


def test_build_native_rows_emits_rectangular_copper_zone():
    board = Board(
        source_path=__import__("pathlib").Path("zone-test.kicad_pcb"),
        host=None,
        generator=None,
        generator_version=None,
        version=None,
        paper=None,
        embedded_fonts=None,
        thickness_nm=None,
        zones=[
            Zone(
                id="zone-1",
                layer="F.Cu",
                net_name="GND",
                polygons=[
                    [
                        Point(x_nm=100, y_nm=200),
                        Point(x_nm=400, y_nm=200),
                        Point(x_nm=400, y_nm=900),
                        Point(x_nm=100, y_nm=900),
                    ]
                ],
                source=SourceContext(kind="zone"),
            )
        ],
    )

    build = build_native_rows(board, WriterOptions(experimental_native_output=True))
    rectangle_rows = [row for row in build.rows if row.get("Type") == "Rectangle"]

    assert len(rectangle_rows) == 1
    assert rectangle_rows[0]["Layer"] == "TopCopper"
    assert build.counts["Rectangle"] == 1
    assert {item.code for item in build.diagnostics} >= {"KXP710_OUTLINE_NOT_NATIVE", "KXP724_ZONE_APPROXIMATED_RECT"}
