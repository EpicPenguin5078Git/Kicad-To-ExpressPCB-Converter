from pathlib import Path

from kicad_expresspcb import windows_runtime


def test_application_root_uses_project_root_when_not_frozen(monkeypatch):
    monkeypatch.delattr(windows_runtime.sys, "frozen", raising=False)
    assert (windows_runtime.application_root() / "src").is_dir()


def test_user_data_root_uses_local_app_data(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert windows_runtime.user_data_root() == tmp_path / "KiCadToExpressPCB"


def test_find_expresspcb_plus_returns_none_when_candidates_are_missing(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(windows_runtime.sys, "platform", "win32")
    monkeypatch.setenv("ProgramFiles(x86)", str(tmp_path / "x86"))
    monkeypatch.setenv("ProgramFiles", str(tmp_path / "x64"))
    assert windows_runtime.find_expresspcb_plus() is None


def test_find_expresspcb_plus_is_disabled_on_linux(monkeypatch):
    monkeypatch.setattr(windows_runtime.sys, "platform", "linux")
    assert windows_runtime.find_expresspcb_plus() is None
