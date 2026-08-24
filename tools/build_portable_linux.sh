#!/usr/bin/env bash
set -euo pipefail

PYTHON_BIN="${PYTHON_BIN:-python3}"
OUTPUT_ROOT="${OUTPUT_ROOT:-dist}"
PYINSTALLER_VERSION="${PYINSTALLER_VERSION:-6.22.2}"
PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RELEASE_NAME="KiCad-to-ExpressPCB-linux-x86_64"
BUILD_ROOT="$PROJECT_ROOT/build-linux"
VENV_DIR="$BUILD_ROOT/venv"
RELEASE_DIR="$PROJECT_ROOT/$OUTPUT_ROOT/$RELEASE_NAME"
ARCHIVE_PATH="$PROJECT_ROOT/$OUTPUT_ROOT/$RELEASE_NAME.tar.gz"

cd "$PROJECT_ROOT"
rm -rf "$BUILD_ROOT" "$RELEASE_DIR" "$ARCHIVE_PATH" "$RELEASE_NAME.spec"
"$PYTHON_BIN" -m venv "$VENV_DIR"
BUILD_PYTHON="$VENV_DIR/bin/python"
"$BUILD_PYTHON" -m pip install --upgrade "PyInstaller==$PYINSTALLER_VERSION"

"$BUILD_PYTHON" -m PyInstaller \
  --noconfirm \
  --clean \
  --windowed \
  --onedir \
  --name "$RELEASE_NAME" \
  --paths src \
  --distpath "$PROJECT_ROOT/$OUTPUT_ROOT" \
  --workpath "$BUILD_ROOT" \
  launch_kicad_expresspcb_gui.pyw

cp README.md LICENSE requirements.txt "$RELEASE_DIR/"
VERSION="$(sed -nE 's/^version[[:space:]]*=[[:space:]]*"([^"]+)"/\1/p' pyproject.toml | head -n 1)"
if [[ -z "$VERSION" ]]; then
  echo "Unable to read the application version from pyproject.toml." >&2
  exit 1
fi
cat > "$RELEASE_DIR/VERSION.txt" <<EOF
KiCad to ExpressPCB $VERSION
Portable Debian/Linux x86_64 build.
ExpressPCB Plus is optional and is not bundled with this application.
Native .rrb output is experimental; inspect it before manufacture.
EOF

tar -C "$PROJECT_ROOT/$OUTPUT_ROOT" -czf "$ARCHIVE_PATH" "$RELEASE_NAME"
echo "Portable application: $RELEASE_DIR"
echo "Portable archive: $ARCHIVE_PATH"
