import json
from pathlib import Path

from kicad_expresspcb.cli import main
from kicad_expresspcb.expresspcb.base import WriterOptions
from kicad_expresspcb.expresspcb.plus_format import read_rrb
from kicad_expresspcb.expresspcb.plus_writer import ExpressPCBPlusWriter
from kicad_expresspcb.kicad.parser import parse_kicad_pcb
from kicad_expresspcb.workflow import convert_project_to_bundle, resolve_project_input


FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "simple_board.kicad_pcb"
PROJECT_ROOT = Path(__file__).resolve().parents[2]
REAL_SMALL = PROJECT_ROOT / "kicad" / "JLCPCB_kicad5_template.kicad_pcb"
REAL_COMPLEX = PROJECT_ROOT / "kicad" / "ecc83-pp_v2.kicad_pcb"
CORPUS_ROOT = PROJECT_ROOT / "tests" / "fixtures" / "kicad_corpus"
CORPUS_DENSE = CORPUS_ROOT / "02_stickhub_smd_dense.kicad_pcb"
CORPUS_MICROWAVE = CORPUS_ROOT / "03_microwave_complex_geometry.kicad_pcb"
CORPUS_DOWNLOADED_ANAVI8 = CORPUS_ROOT / "downloaded_online" / "anavi-macro-pad-8.kicad_pcb"
CORPUS_DOWNLOADED_USDX = CORPUS_ROOT / "downloaded_online" / "uSDX-x.kicad_pcb"
CORPUS_DOWNLOADED_USBLOAD3 = CORPUS_ROOT / "downloaded_online" / "USBload3.kicad_pcb"


def _pad_center_inside_rect(pad, rect) -> bool:
    if pad.position is None or rect.position is None or rect.size is None:
        return False
    return (
        rect.position.x_nm <= pad.position.x_nm <= rect.position.x_nm + rect.size.width_nm
        and rect.position.y_nm <= pad.position.y_nm <= rect.position.y_nm + rect.size.height_nm
    )


def test_parse_fixture_board():
    board = parse_kicad_pcb(FIXTURE)
    assert board.version == "20240101"
    assert len(board.layers) == 5
    assert len(board.footprints) == 1
    assert len(board.footprints[0].pads) == 2
    assert len(board.tracks) == 1
    assert len(board.vias) == 1
    assert len(board.zones) == 1


def test_parse_downloaded_board_with_utf8_bom():
    board = parse_kicad_pcb(CORPUS_DOWNLOADED_ANAVI8)
    assert board.version == "20211014"
    assert len(board.footprints) > 0
    assert len(board.layers) >= 10


def test_parse_legacy_kicad_footprint_arcs_as_start_mid_end_geometry():
    board = parse_kicad_pcb(CORPUS_DOWNLOADED_USDX)
    legacy_arcs = [
        graphic
        for footprint in board.footprints
        for graphic in footprint.graphics
        if graphic.kind == "fp_arc" and graphic.layer == "F.SilkS"
    ]

    assert len(legacy_arcs) >= 4
    assert all(len(graphic.points) == 3 for graphic in legacy_arcs)


def test_parse_downloaded_board_with_filled_circle_custom_pads():
    board = parse_kicad_pcb(CORPUS_DOWNLOADED_USBLOAD3)
    custom_pads = [pad for footprint in board.footprints for pad in footprint.pads if pad.shape == "custom"]

    assert len(custom_pads) == 10


def test_dump_ir_and_convert(tmp_path: Path):
    ir_path = tmp_path / "board.json"
    output_dir = tmp_path / "out"
    assert main(["dump-ir", str(FIXTURE), "--output", str(ir_path)]) == 0
    assert ir_path.exists()
    assert main(["convert", str(FIXTURE), "--output-dir", str(output_dir)]) == 0
    manifest = json.loads((output_dir / "converted_manifest.json").read_text(encoding="utf-8"))
    assert manifest["counts"]["footprints"] == 1
    assert (output_dir / "converted.net").exists()


def test_resolve_project_input_accepts_directory_with_single_board(tmp_path: Path):
    tmp_path.mkdir(parents=True, exist_ok=True)
    board_copy = tmp_path / "copied_board.kicad_pcb"
    board_copy.write_text(FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")
    resolved = resolve_project_input(tmp_path)
    assert resolved.board_path == board_copy.resolve()
    assert resolved.project_root == tmp_path.resolve()


def test_resolve_project_input_prefers_matching_project_file(tmp_path: Path):
    project_dir = tmp_path / "demo"
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "demo.kicad_pro").write_text("{}", encoding="utf-8")
    (project_dir / "demo.kicad_pcb").write_text(FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")
    (project_dir / "other.kicad_pcb").write_text(FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")
    resolved = resolve_project_input(project_dir)
    assert resolved.board_path == (project_dir / "demo.kicad_pcb").resolve()
    assert resolved.project_file == (project_dir / "demo.kicad_pro").resolve()


def test_convert_pcb_command_writes_native_rrb_and_reports(tmp_path: Path):
    rrb_path = tmp_path / "friendly.rrb"
    assert main(["convert-pcb", str(FIXTURE), "--output", str(rrb_path)]) == 0
    parsed = read_rrb(rrb_path)
    report = json.loads((tmp_path / "conversion_report.json").read_text(encoding="utf-8"))
    assert parsed.gzip_offset == 24
    assert report["writer_manifest"]["target"] == "expresspcb-plus"
    assert (tmp_path / "conversion_report.md").exists()


def test_plain_invocation_defaults_to_convert_pcb(tmp_path: Path):
    rrb_path = tmp_path / "plain.rrb"
    assert main([str(FIXTURE), "--output", str(rrb_path)]) == 0
    assert rrb_path.exists()
    report = json.loads((tmp_path / "conversion_report.json").read_text(encoding="utf-8"))
    assert report["writer_manifest"]["target"] == "expresspcb-plus"


def test_project_workflow_creates_clean_bundle_with_manifest(tmp_path: Path):
    project_dir = tmp_path / "amp-board"
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "amp-board.kicad_pro").write_text("{}", encoding="utf-8")
    (project_dir / "amp-board.kicad_pcb").write_text(FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")
    output_root = tmp_path / "exports"
    result = convert_project_to_bundle(project_dir, output_dir=str(output_root))
    bundle_dir = output_root / "amp-board_expresspcb"
    assert result.bundle.bundle_dir == bundle_dir.resolve()
    assert (bundle_dir / "amp-board.rrb").exists()
    assert (bundle_dir / "conversion_report.json").exists()
    assert (bundle_dir / "conversion_report.md").exists()
    assert (bundle_dir / "project_manifest.json").exists()
    manifest = json.loads((bundle_dir / "project_manifest.json").read_text(encoding="utf-8"))
    assert manifest["workflow"] == "project-in-project-out"
    assert manifest["resolved_input"]["project_name"] == "amp-board"
    assert manifest["output_bundle"]["board_output_path"].endswith("amp-board.rrb")


def test_parse_real_small_board():
    board = parse_kicad_pcb(REAL_SMALL)
    assert board.version == "20171130"
    assert board.paper == "USLetter"
    assert len(board.layers) >= 10
    assert len(board.net_classes) == 1
    assert len(board.unsupported) == 0


def test_parse_real_complex_board_and_convert(tmp_path: Path):
    board = parse_kicad_pcb(REAL_COMPLEX)
    assert board.version == "20241229"
    assert len(board.footprints) >= 10
    assert sum(len(fp.graphics) for fp in board.footprints) > 0
    property_texts = [text for fp in board.footprints for text in fp.texts if text.source.kind == "property"]
    assert property_texts
    assert any(text.text == "R1" and text.layer == "F.SilkS" for text in property_texts)
    assert any(text.text == "ECC83" and text.layer == "F.Fab" for text in property_texts)
    output_dir = tmp_path / "complex"
    assert main(["convert", str(REAL_COMPLEX), "--output-dir", str(output_dir)]) == 0
    report = json.loads((output_dir / "conversion_report.json").read_text(encoding="utf-8"))
    assert report["counts"]["footprints"] >= 10
    assert report["counts"]["footprint_graphics"] > 0


def test_native_plus_writer_generates_nonempty_rrb_for_complex_board(tmp_path: Path):
    output_dir = tmp_path / "native-complex"
    assert main(
        [
            "convert",
            str(REAL_COMPLEX),
            "--target",
            "expresspcb-plus",
            "--output-dir",
            str(output_dir),
            "--experimental-native-output",
        ]
    ) == 0
    rrb_path = output_dir / "ecc83-pp_v2.rrb"
    parsed = read_rrb(rrb_path)
    report = json.loads((output_dir / "conversion_report.json").read_text(encoding="utf-8"))
    diagnostics = [item["code"] for item in report["diagnostics"]]
    assert parsed.gzip_offset == 24
    assert len(parsed.objects) > 0
    visible_texts = [obj for obj in parsed.objects if obj.object_type == "Text"]
    assert len(visible_texts) >= 10
    assert all(obj.layer in {"TopSilkscreen", "BottomSilkscreen"} for obj in visible_texts)
    assert report["writer_manifest"]["target"] == "expresspcb-plus"
    assert report["writer_manifest"]["roundtrip_row_count"] == len(parsed.objects)
    assert report["writer_manifest"]["zone_analysis"]
    assert report["writer_manifest"]["zone_analysis"][0]["layer"] == "B.Cu"
    assert report["writer_manifest"]["zone_analysis"][0]["net_name"] == "GND"
    assert report["writer_manifest"]["zone_analysis"][0]["same_net_pad_count"] >= 7
    assert report["writer_manifest"]["zone_analysis"][0]["no_contact_pad_count"] == 0
    assert "KXP730_ZONE_SOURCE_CONTACTS_OK" in diagnostics

    bottom_fill_polygons = [
        obj
        for obj in parsed.objects
        if obj.object_type == "Polygon" and obj.style == "" and obj.layer == "BottomCopper"
    ]
    square_with_hole_pads = [obj for obj in parsed.objects if obj.object_type == "Pad" and obj.style == "SquareWithHole"]
    top_copper_rectangles = [obj for obj in parsed.objects if obj.object_type == "Rectangle" and obj.layer == "TopCopper"]

    assert bottom_fill_polygons
    assert square_with_hole_pads
    assert not any(
        _pad_center_inside_rect(pad, rect)
        for pad in square_with_hole_pads
        for rect in top_copper_rectangles
    )


def test_native_plus_writer_emits_explicit_empty_output_warning_for_empty_board(tmp_path: Path):
    output_dir = tmp_path / "native-empty"
    assert main(
        [
            "convert",
            str(REAL_SMALL),
            "--target",
            "expresspcb-plus",
            "--output-dir",
            str(output_dir),
            "--experimental-native-output",
        ]
    ) == 0
    report = json.loads((output_dir / "conversion_report.json").read_text(encoding="utf-8"))
    diagnostics = {item["code"] for item in report["diagnostics"]}
    assert "KXP704_PLUS_NATIVE_OUTPUT_EMPTY" in diagnostics
    assert report["writer_manifest"]["roundtrip_row_count"] == 0


def test_native_plus_writer_generalizes_over_dense_fixture_corpus_board(tmp_path: Path):
    output_dir = tmp_path / "native-dense-corpus"
    assert main(
        [
            "convert",
            str(CORPUS_DENSE),
            "--target",
            "expresspcb-plus",
            "--output-dir",
            str(output_dir),
            "--experimental-native-output",
        ]
    ) == 0
    report = json.loads((output_dir / "conversion_report.json").read_text(encoding="utf-8"))
    diagnostics = [item["code"] for item in report["diagnostics"]]
    parsed = read_rrb(output_dir / "02_stickhub_smd_dense.rrb")
    assert report["writer_manifest"]["roundtrip_row_count"] > 1000
    assert "KXP714_TRACK_NOT_NATIVE" not in diagnostics
    assert diagnostics.count("KXP738_CUSTOM_PAD_POLYGONS_PRESERVED") == 2
    assert "KXP719_PAD_SHAPE_APPROXIMATED" not in diagnostics
    assert "KXP718_PAD_OMITTED_NON_COPPER" in diagnostics
    assert "KXP721_GRAPHIC_OMITTED_NONFAB_LAYER" in diagnostics
    assert sum(1 for item in parsed.objects if item.object_type == "Pad" and item.style == "Via") > 0
    assert sum(1 for item in parsed.objects if item.object_type == "Polygon" and item.layer == "BottomCopper") >= 11


def test_native_plus_writer_preserves_downloaded_filled_circle_custom_pads(tmp_path: Path):
    output_dir = tmp_path / "native-circle-custom-pads"
    assert main(
        [
            "convert",
            str(CORPUS_DOWNLOADED_USBLOAD3),
            "--target",
            "expresspcb-plus",
            "--output-dir",
            str(output_dir),
            "--experimental-native-output",
        ]
    ) == 0
    report = json.loads((output_dir / "conversion_report.json").read_text(encoding="utf-8"))
    diagnostics = [item["code"] for item in report["diagnostics"]]
    parsed = read_rrb(output_dir / "USBload3.rrb")

    assert diagnostics.count("KXP738_CUSTOM_PAD_POLYGONS_PRESERVED") == 10
    assert "KXP719_PAD_SHAPE_APPROXIMATED" not in diagnostics
    assert sum(1 for item in parsed.objects if item.object_type == "Polygon" and item.layer == "BottomCopper") >= 30


def test_native_plus_writer_handles_sparse_geometry_fixture_board(tmp_path: Path):
    output_dir = tmp_path / "native-microwave-corpus"
    assert main(
        [
            "convert",
            str(CORPUS_MICROWAVE),
            "--target",
            "expresspcb-plus",
            "--output-dir",
            str(output_dir),
            "--experimental-native-output",
        ]
    ) == 0
    report = json.loads((output_dir / "conversion_report.json").read_text(encoding="utf-8"))
    diagnostics = [item["code"] for item in report["diagnostics"]]
    assert report["writer_manifest"]["roundtrip_row_count"] > 0
    assert "KXP721_GRAPHIC_OMITTED_NONFAB_LAYER" in diagnostics


def test_native_plus_writer_is_deterministic_and_preserves_ecc83_feature_families(tmp_path: Path):
    board = parse_kicad_pcb(REAL_COMPLEX)
    writer = ExpressPCBPlusWriter()
    options = WriterOptions(experimental_native_output=True)
    first = tmp_path / "ecc83-first.rrb"
    second = tmp_path / "ecc83-second.rrb"

    writer.write(board, first, options)
    writer.write(board, second, options)

    assert first.read_bytes() == second.read_bytes()
    parsed = read_rrb(first)
    assert any(item.object_type == "Polygon" and item.style == "Outline" and item.layer == "BoardEdge" for item in parsed.objects)
    assert any(item.object_type == "Pad" for item in parsed.objects)
    assert any(item.object_type == "Trace" for item in parsed.objects)
    assert any(item.object_type == "Point" for item in parsed.objects)
    assert any(item.object_type == "Text" and item.layer == "TopSilkscreen" for item in parsed.objects)
    assert any(item.object_type == "Polygon" and item.layer == "BottomCopper" for item in parsed.objects)
