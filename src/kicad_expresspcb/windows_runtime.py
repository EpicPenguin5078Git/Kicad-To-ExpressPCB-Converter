from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path


EXPRESSPCB_EXECUTABLE = "ExpressPCBPlus.exe"


def is_windows() -> bool:
    return sys.platform == "win32"


def application_root() -> Path:
    """Return the directory containing the executable when frozen."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def user_data_root() -> Path:
    """Return a writable per-user location without touching the app folder."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "KiCadToExpressPCB"
    return Path.home() / ".kicad-to-expresspcb"


def find_expresspcb_plus() -> Path | None:
    """Locate a normal ExpressPCB Plus installation without bundling it."""
    if not is_windows():
        return None
    candidates = [
        Path(os.environ.get("ProgramFiles(x86)", r"C:\\Program Files (x86)"))
        / "ExpressPCBPlus"
        / EXPRESSPCB_EXECUTABLE,
        Path(os.environ.get("ProgramFiles", r"C:\\Program Files")) / "ExpressPCBPlus" / EXPRESSPCB_EXECUTABLE,
    ]
    return next((path for path in candidates if path.is_file()), None)


def open_path_in_expresspcb(board_path: Path) -> None:
    """Ask a separately installed ExpressPCB Plus to open a generated board."""
    executable = find_expresspcb_plus()
    if executable is None:
        raise FileNotFoundError("ExpressPCB Plus was not found. Install it separately, then open the .rrb file manually.")
    subprocess.Popen([str(executable), str(board_path)], cwd=board_path.parent)


def open_directory(path: Path) -> None:
    """Open a user-selected output directory on Windows or Linux."""
    if is_windows():
        os.startfile(path)  # type: ignore[attr-defined]
        return
    launcher = shutil.which("xdg-open")
    if launcher is None:
        raise FileNotFoundError("Could not find xdg-open. Open the output folder manually.")
    subprocess.Popen([launcher, str(path)])
