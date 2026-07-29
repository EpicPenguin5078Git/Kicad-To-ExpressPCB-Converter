from pathlib import Path

from kicad_expresspcb.expresspcb.plus_format import (
    RRBObject,
    build_rrb_bytes,
    build_rrb_model,
    parse_rrb_row,
    parse_rrb_text,
    parse_vertices,
    read_rrb,
    row_from_object,
    serialize_rrb_text,
    settings_for_minimal_rrb,
)
from kicad_expresspcb.ir.geometry import Point, Size


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_parse_rrb_text_minimal():
    text = (
        "; ExpressPCB Plus printed circuit board\r\n"
        "ApplicationVersion=3.0.5\r\n"
        "FileVersion=4.0\r\n"
        "[Data]\r\n"
        "Type\tLayer\tId\tText\t\t\r\n"
        "Text\tTopSilkscreen\t1\tHello\t\t\r\n"
    )
    banner, settings, columns, rows = parse_rrb_text(text)
    assert banner.startswith("; ExpressPCB Plus printed circuit board")
    assert settings["ApplicationVersion"] == "3.0.5"
    assert columns == ["Type", "Layer", "Id", "Text"]
    assert rows[0]["Type"] == "Text"
    assert rows[0]["Text"] == "Hello"


def test_read_real_rrb_samples():
    jagcart = read_rrb(PROJECT_ROOT / "expresspcb_plus" / "jagcart.rrb")
    rfproto = read_rrb(PROJECT_ROOT / "expresspcb_plus" / "RFprotoboard_Rev2_17nov22.rrb")
    assert jagcart.gzip_offset == 24
    assert rfproto.gzip_offset == 24
    assert jagcart.banner.startswith("; ExpressPCB Plus printed circuit board")
    assert rfproto.settings["FileVersion"] == "4.0"
    assert len(jagcart.objects) > 0
    assert jagcart.objects[0].object_type == "Polygon"
    assert jagcart.model.type_counts["Trace"] == 337
    assert len(jagcart.model.unresolved_references) == 0


def test_parse_row_with_units_and_vertices():
    row = {
        "Type": "Polygon",
        "Style": "Outline",
        "Layer": "BoardEdge",
        "Additional Layers": "",
        "Id": "1",
        "GroupId": "",
        "StartId": "",
        "EndId": "",
        "X": "0 in",
        "Y": "0 in",
        "Width": "",
        "Height": "",
        "Right": "",
        "Bottom": "",
        "Thickness": "0.152 mm",
        "Angle": "",
        "SweepAngle": "",
        "Clearance": "",
        "SchematicId": "",
        "PartValue": "",
        "Text": "",
        "FontName": "",
        "FontHeight": "",
        "HoleDiameter": "",
        "Data": "(0 in,0 in,0Â°)(1 in,2 in,90Â°)",
        "DisplayOrder": "",
        "ThirdPartyData": "",
    }
    obj = parse_rrb_row(row)
    assert obj.object_type == "Polygon"
    assert obj.position is not None
    assert obj.position.x_nm == 0
    assert obj.thickness_nm is not None
    assert len(obj.vertices) == 2
    assert obj.vertices[1].angle_deg == 90.0


def test_parse_vertices_handles_degree_suffix():
    vertices = parse_vertices("(0 in,0 in,0Â°)(0.1 in,0.2 in,180Â°)")
    assert len(vertices) == 2
    assert vertices[1].point.x_nm > 0
    assert vertices[1].angle_deg == 180.0


def test_build_rrb_model_resolves_trace_links():
    rows = [
        {"Type": "Point", "Layer": "TopCopper", "Id": "1", "X": "0 in", "Y": "0 in"},
        {"Type": "Point", "Layer": "TopCopper", "Id": "2", "X": "1 in", "Y": "0 in"},
        {"Type": "Trace", "Layer": "TopCopper", "Id": "3", "StartId": "1", "EndId": "2", "Thickness": "0.01 in"},
    ]
    model = build_rrb_model({}, [parse_rrb_row(row) for row in rows])
    assert len(model.traces) == 1
    assert model.traces[0].start is not None
    assert model.traces[0].end is not None
    assert model.unresolved_references == []


def test_build_rrb_model_reports_group_links_and_type_roles():
    rows = [
        {"Type": "Group", "Id": "10"},
        {"Type": "Group", "Id": "11", "GroupId": "10"},
        {"Type": "Pad", "Layer": "TopCopper", "Id": "12", "GroupId": "11", "X": "0.1 in", "Y": "0.2 in", "Width": "0.03 in", "Height": "0.03 in"},
        {"Type": "Pad", "Layer": "TopCopper", "Id": "13", "GroupId": "99", "X": "0.2 in", "Y": "0.2 in", "Width": "0.03 in", "Height": "0.03 in"},
        {"Type": "Point", "Layer": "TopCopper", "Id": "1", "X": "0 in", "Y": "0 in"},
        {"Type": "Point", "Layer": "TopCopper", "Id": "2", "X": "1 in", "Y": "0 in"},
        {"Type": "Trace", "Layer": "TopCopper", "Id": "3", "StartId": "1", "EndId": "2", "Thickness": "0.01 in"},
        {"Type": "Polygon", "Style": "Outline", "Layer": "BoardEdge", "Id": "20", "X": "0 in", "Y": "0 in", "Data": "(0 in,0 in)(1 in,0 in)(1 in,1 in)(0 in,1 in)(0 in,0 in)"},
    ]

    model = build_rrb_model({}, [parse_rrb_row(row) for row in rows])
    summaries = {item["type"]: item for item in model.type_summaries()}
    group_summary = model.group_summary()
    polygon_summary = model.polygon_summaries()[0]

    assert {"object_id": "13", "reference_field": "GroupId", "missing_id": "99"} in model.unresolved_references
    assert group_summary["nested_group_count"] == 1
    assert group_summary["missing_group_row_ids"] == ["99"]
    assert summaries["Group"]["likely_role"] == "container"
    assert summaries["Point"]["likely_role"] == "trace_control"
    assert summaries["Pad"]["grouped_count"] == 2
    assert polygon_summary["vertex_count"] == 5
    assert polygon_summary["bbox_nm"]["max_x_nm"] > polygon_summary["bbox_nm"]["min_x_nm"]


def test_line_rows_use_native_right_bottom_endpoint_columns():
    obj = RRBObject(
        object_type="Line",
        style="",
        layer="TopSilkscreen",
        additional_layers="",
        object_id="10",
        group_id="",
        start_id="",
        end_id="",
        position=Point(x_nm=25_400_000, y_nm=50_800_000),
        size=Size(width_nm=12_700_000, height_nm=-25_400_000),
        thickness_nm=254_000,
        angle_deg=None,
        sweep_angle_deg=None,
        clearance_nm=None,
        text="",
        font_name="",
        font_height_nm=None,
        hole_diameter_nm=None,
        data="",
    )

    row = row_from_object(obj)
    parsed = parse_rrb_row(row)

    assert row["Width"] == ""
    assert row["Height"] == ""
    assert row["Right"] == "1.5 in"
    assert row["Bottom"] == "1 in"
    assert parsed.size == obj.size


def test_rrb_text_round_trip_minimal():
    rows = [
        {
            "Type": "Polygon",
            "Style": "Outline",
            "Layer": "BoardEdge",
            "Id": "1",
            "X": "0 in",
            "Y": "0 in",
            "Data": "(0 in,0 in)(1 in,0 in)(1 in,1 in)(0 in,1 in)(0 in,0 in)",
        }
    ]
    text = serialize_rrb_text(settings_for_minimal_rrb(), rows)
    path = PROJECT_ROOT / "tmp_minimal_test.rrb"
    path.write_bytes(build_rrb_bytes(text))
    parsed = read_rrb(path)
    assert parsed.gzip_offset == 24
    assert parsed.objects[0].object_type == "Polygon"
    path.unlink()


def test_real_rrb_samples_expose_group_and_trace_summaries():
    jagcart = read_rrb(PROJECT_ROOT / "expresspcb_plus" / "jagcart.rrb")
    rfproto = read_rrb(PROJECT_ROOT / "expresspcb_plus" / "RFprotoboard_Rev2_17nov22.rrb")

    jagcart_types = {item["type"]: item for item in jagcart.model.type_summaries()}
    rfproto_group_summary = rfproto.model.group_summary()

    assert jagcart.model.trace_summary()["resolved_count"] == len(jagcart.model.traces)
    assert jagcart_types["Group"]["likely_role"] == "container"
    assert jagcart_types["Point"]["likely_role"] == "trace_control"
    assert jagcart.model.group_summary()["missing_group_row_count"] == 0
    assert rfproto_group_summary["nested_group_count"] > 0


def test_fill_probe_empty_and_top_pour_samples_show_native_rectangular_copper_fill():
    empty = read_rrb(PROJECT_ROOT / "tests" / "fixtures" / "expresspcb_plus_fill_probe" / "fill_test_00_empty.rrb")
    top_pour = read_rrb(PROJECT_ROOT / "tests" / "fixtures" / "expresspcb_plus_fill_probe" / "fill_test_01_top_pour.rrb")

    assert empty.model.type_counts == {"Polygon": 1}
    assert top_pour.model.type_counts == {"Polygon": 1, "Rectangle": 1}
    assert top_pour.objects[1].object_type == "Rectangle"
    assert top_pour.objects[1].layer == "TopCopper"
    assert top_pour.objects[1].style == "FillClearance"


def test_fill_probe_polygon_samples_show_native_polygon_fill_and_keepout():
    top_pour = read_rrb(PROJECT_ROOT / "tests" / "fixtures" / "expresspcb_plus_fill_probe" / "fill_test_04_top_polygon_pour.rrb")
    top_pour_with_void = read_rrb(PROJECT_ROOT / "tests" / "fixtures" / "expresspcb_plus_fill_probe" / "fill_test_05_top_polygon_pour_with_void.rrb")

    assert top_pour.model.type_counts == {"Polygon": 2}
    assert top_pour.objects[1].object_type == "Polygon"
    assert top_pour.objects[1].style == "FillClearance"
    assert top_pour.objects[1].layer == "TopCopper"
    assert len(top_pour.objects[1].vertices) == 4

    assert top_pour_with_void.model.type_counts == {"Polygon": 3}
    assert top_pour_with_void.objects[2].object_type == "Polygon"
    assert top_pour_with_void.objects[2].style == "FillKeepOut"
    assert top_pour_with_void.objects[2].layer == "TopCopper"


def test_fill_pad_probe_samples_cover_expected_pour_and_pad_variants():
    probe_root = PROJECT_ROOT / "tests" / "fixtures" / "expresspcb_plus_fill_probe"
    probe_names = [
        "fill_pad_probe_01_bottom_polygon_round_all_layers.rrb",
        "fill_pad_probe_02_bottom_polygon_square_all_layers.rrb",
        "fill_pad_probe_03_bottom_polygon_round_bottom_only.rrb",
        "fill_pad_probe_04_bottom_rectangle_round_all_layers.rrb",
        "fill_pad_probe_05_bottom_rectangle_square_all_layers.rrb",
        "fill_pad_probe_06_bottom_rectangle_round_bottom_only.rrb",
    ]

    probes = {name: read_rrb(probe_root / name) for name in probe_names}

    assert probes["fill_pad_probe_01_bottom_polygon_round_all_layers.rrb"].model.type_counts == {"Polygon": 2, "Pad": 1, "Text": 2}
    assert probes["fill_pad_probe_01_bottom_polygon_round_all_layers.rrb"].objects[1].style == "FillClearance"
    assert probes["fill_pad_probe_01_bottom_polygon_round_all_layers.rrb"].objects[2].style == ""
    assert probes["fill_pad_probe_01_bottom_polygon_round_all_layers.rrb"].objects[2].layer == ""

    assert probes["fill_pad_probe_02_bottom_polygon_square_all_layers.rrb"].objects[2].style == "SquareWithHole"
    assert probes["fill_pad_probe_02_bottom_polygon_square_all_layers.rrb"].objects[2].layer == ""

    assert probes["fill_pad_probe_03_bottom_polygon_round_bottom_only.rrb"].objects[2].style == "Elliptical"
    assert probes["fill_pad_probe_03_bottom_polygon_round_bottom_only.rrb"].objects[2].layer == "BottomCopper"

    assert probes["fill_pad_probe_04_bottom_rectangle_round_all_layers.rrb"].model.type_counts == {"Polygon": 1, "Rectangle": 1, "Pad": 1, "Text": 2}
    assert probes["fill_pad_probe_04_bottom_rectangle_round_all_layers.rrb"].objects[1].object_type == "Rectangle"
    assert probes["fill_pad_probe_04_bottom_rectangle_round_all_layers.rrb"].objects[1].style == "FillClearance"

    assert probes["fill_pad_probe_05_bottom_rectangle_square_all_layers.rrb"].objects[2].style == "SquareWithHole"
    assert probes["fill_pad_probe_06_bottom_rectangle_round_bottom_only.rrb"].objects[2].style == "Elliptical"
    assert probes["fill_pad_probe_06_bottom_rectangle_round_bottom_only.rrb"].objects[2].layer == "BottomCopper"


def test_fill_pad_probe_overlay_samples_add_top_copper_square_without_changing_pad_encoding():
    probe_root = PROJECT_ROOT / "tests" / "fixtures" / "expresspcb_plus_fill_probe"
    probe_names = [
        "fill_pad_probe_07_bottom_polygon_round_all_layers_top_square.rrb",
        "fill_pad_probe_08_bottom_polygon_square_all_layers_top_square.rrb",
        "fill_pad_probe_09_bottom_rectangle_round_all_layers_top_square.rrb",
        "fill_pad_probe_10_bottom_rectangle_square_all_layers_top_square.rrb",
    ]

    probes = {name: read_rrb(probe_root / name) for name in probe_names}

    assert probes["fill_pad_probe_07_bottom_polygon_round_all_layers_top_square.rrb"].model.type_counts == {"Polygon": 2, "Pad": 1, "Rectangle": 1, "Text": 2}
    assert probes["fill_pad_probe_07_bottom_polygon_round_all_layers_top_square.rrb"].objects[3].layer == "TopCopper"
    assert probes["fill_pad_probe_07_bottom_polygon_round_all_layers_top_square.rrb"].objects[3].object_type == "Rectangle"
    assert probes["fill_pad_probe_07_bottom_polygon_round_all_layers_top_square.rrb"].objects[2].style == ""

    assert probes["fill_pad_probe_08_bottom_polygon_square_all_layers_top_square.rrb"].objects[2].style == "SquareWithHole"
    assert probes["fill_pad_probe_08_bottom_polygon_square_all_layers_top_square.rrb"].objects[3].layer == "TopCopper"

    assert probes["fill_pad_probe_09_bottom_rectangle_round_all_layers_top_square.rrb"].model.type_counts == {"Polygon": 1, "Rectangle": 2, "Pad": 1, "Text": 2}
    assert probes["fill_pad_probe_09_bottom_rectangle_round_all_layers_top_square.rrb"].objects[1].style == "FillClearance"
    assert probes["fill_pad_probe_09_bottom_rectangle_round_all_layers_top_square.rrb"].objects[3].layer == "TopCopper"

    assert probes["fill_pad_probe_10_bottom_rectangle_square_all_layers_top_square.rrb"].objects[2].style == "SquareWithHole"


def test_fill_pad_probe_exact_ecc83_samples_preserve_real_fill_and_pad_styles():
    probe_root = PROJECT_ROOT / "tests" / "fixtures" / "expresspcb_plus_fill_probe"
    probe_names = [
        "fill_pad_probe_11_ecc83_c1_gnd_round_actual_fill.rrb",
        "fill_pad_probe_12_ecc83_p1_gnd_square_actual_fill.rrb",
    ]

    probes = {name: read_rrb(probe_root / name) for name in probe_names}

    probe_11 = probes["fill_pad_probe_11_ecc83_c1_gnd_round_actual_fill.rrb"]
    assert probe_11.model.type_counts == {"Polygon": 2, "Pad": 1, "Text": 2}
    assert probe_11.objects[1].style == "FillClearance"
    assert probe_11.objects[1].layer == "BottomCopper"
    assert len(probe_11.objects[1].vertices) > 1000
    assert probe_11.objects[2].style == ""
    assert probe_11.objects[2].layer == ""

    probe_12 = probes["fill_pad_probe_12_ecc83_p1_gnd_square_actual_fill.rrb"]
    assert probe_12.model.type_counts == {"Polygon": 2, "Pad": 1, "Text": 2}
    assert probe_12.objects[1].style == "FillClearance"
    assert probe_12.objects[1].layer == "BottomCopper"
    assert len(probe_12.objects[1].vertices) > 1000
    assert probe_12.objects[2].style == "SquareWithHole"
    assert probe_12.objects[2].layer == ""
