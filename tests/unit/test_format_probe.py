from pathlib import Path

from tools.format_probe.probe import detect_container, diff_files, inventory_files, probe_file


def test_detect_zip_signature():
    assert detect_container(b"PK\x03\x04rest") == "zip"


def test_diff_files_reports_change(tmp_path: Path):
    path_a = tmp_path / "a.bin"
    path_b = tmp_path / "b.bin"
    path_a.write_bytes(b"abcd")
    path_b.write_bytes(b"abXd")
    diff = diff_files(path_a, path_b)
    assert diff["changed_ranges"][0]["offset_span"] == [2, 2]


def test_inventory_and_probe_file(tmp_path: Path):
    sample = tmp_path / "sample.bin"
    sample.write_bytes(b"PK\x03\x04data")
    inventory = inventory_files([sample])
    assert inventory["files"][0]["container_guess"] == "zip"
    probed = probe_file(sample)
    assert probed["container_guess"] == "zip"
