#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROGRAM_ROOT="$(CDPATH= cd -- "$SCRIPT_DIR/../.." && pwd)"
SOURCE_ROOT="$(CDPATH= cd -- "$PROGRAM_ROOT/.." && pwd)"
APP_VERSION="0.3.0"
ARCH="${ARCH:-x86_64}"

if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
    echo "gitten AppImage builds are intentionally non-privileged; do not run this script as root." >&2
    exit 2
fi

case "$ARCH" in
    x86_64|aarch64) ;;
    *) echo "Unsupported ARCH=$ARCH (supported: x86_64, aarch64)." >&2; exit 2 ;;
esac

HOST_ARCH="$(uname -m)"
if [[ "$HOST_ARCH" != "$ARCH" ]]; then
    echo "ARCH=$ARCH does not match host architecture $HOST_ARCH." >&2
    exit 2
fi

missing=()
for cmd in python3 git sha256sum; do
    command -v "$cmd" >/dev/null 2>&1 || missing+=("$cmd")
done
if ! command -v curl >/dev/null 2>&1 && ! command -v wget >/dev/null 2>&1; then
    missing+=("curl-or-wget")
fi
if ((${#missing[@]})); then
    printf 'Missing required host command(s): %s\n' "${missing[*]}" >&2
    echo "Install host prerequisites separately, then rerun this script. This builder never elevates privileges or invokes a system package manager." >&2
    exit 2
fi

OS_PRETTY_NAME="unknown Linux"
OS_ID="unknown"
OS_VERSION="unknown"
if [[ -r /etc/os-release ]]; then
    mapfile -d '' -t values < <(
        set +u
        # shellcheck disable=SC1091
        source /etc/os-release
        printf '%s\0%s\0%s\0' "${ID:-unknown}" "${VERSION_ID:-unknown}" "${PRETTY_NAME:-unknown Linux}"
    )
    OS_ID="${values[0]:-unknown}"
    OS_VERSION="${values[1]:-unknown}"
    OS_PRETTY_NAME="${values[2]:-unknown Linux}"
fi
if [[ "$OS_ID" != "fedora" || ! "$OS_VERSION" =~ ^(43|44)$ ]]; then
    echo "Warning: this builder is validated primarily for Fedora 43/44; detected $OS_PRETTY_NAME." >&2
fi

BUILD_ROOT="${BUILD_ROOT:-$PROGRAM_ROOT/build/appimage-${OS_ID}${OS_VERSION}-${ARCH}}"
VENV="$BUILD_ROOT/venv"
DIST_ROOT="$BUILD_ROOT/pyinstaller-dist"
WORK_ROOT="$BUILD_ROOT/pyinstaller-work"
APPDIR="$BUILD_ROOT/gitten.AppDir"
OUTPUT_DIR="${OUTPUT_DIR:-$PROGRAM_ROOT/dist}"
OUTPUT="$OUTPUT_DIR/gitten-${APP_VERSION}-${ARCH}.AppImage"
CACHE_ROOT="${XDG_CACHE_HOME:-$HOME/.cache}/gitten-appimage-tools"
APPIMAGETOOL_URL="${APPIMAGETOOL_URL:-https://github.com/AppImage/appimagetool/releases/latest/download/appimagetool-${ARCH}.AppImage}"
APPIMAGETOOL_CACHE="$CACHE_ROOT/appimagetool-${ARCH}.AppImage"
APPIMAGETOOL=""
export PYTHONDONTWRITEBYTECODE=1

clean_python_caches() {
    find "$SOURCE_ROOT" \
        \( -path "$PROGRAM_ROOT/build" -o -path "$PROGRAM_ROOT/dist" -o -path "$PROGRAM_ROOT/.venv" \) -prune -o \
        -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
    find "$SOURCE_ROOT" \
        \( -path "$PROGRAM_ROOT/build" -o -path "$PROGRAM_ROOT/dist" -o -path "$PROGRAM_ROOT/.venv" \) -prune -o \
        -type f \( -name '*.pyc' -o -name '*.pyo' \) -delete 2>/dev/null || true
}

verify_elf() {
    local tool="$1"
    local magic
    magic="$(od -An -tx1 -N4 "$tool" 2>/dev/null | tr -d ' \n')"
    [[ "$magic" == "7f454c46" ]] || { echo "appimagetool is not an ELF executable: $tool" >&2; exit 4; }
}

verify_tool_hash() {
    local tool="$1"
    local actual
    actual="$(sha256sum "$tool" | awk '{print $1}')"
    if [[ -n "${APPIMAGETOOL_SHA256:-}" ]]; then
        [[ "$APPIMAGETOOL_SHA256" =~ ^[0-9a-fA-F]{64}$ ]] || { echo "APPIMAGETOOL_SHA256 must be a 64-character hex digest." >&2; exit 4; }
        [[ "${actual,,}" == "${APPIMAGETOOL_SHA256,,}" ]] || { echo "appimagetool SHA-256 mismatch." >&2; exit 4; }
    else
        echo "Warning: APPIMAGETOOL_SHA256 not set; resolved tool hash will be recorded in build-info." >&2
    fi
    printf '%s' "$actual"
}

prepare_appimagetool() {
    mkdir -p "$CACHE_ROOT"
    if [[ -n "${APPIMAGETOOL_PATH:-}" ]]; then
        [[ -f "$APPIMAGETOOL_PATH" ]] || { echo "APPIMAGETOOL_PATH does not exist: $APPIMAGETOOL_PATH" >&2; exit 4; }
        APPIMAGETOOL="$(realpath "$APPIMAGETOOL_PATH")"
    else
        APPIMAGETOOL="$APPIMAGETOOL_CACHE"
        if [[ ! -s "$APPIMAGETOOL" ]]; then
            local partial="$APPIMAGETOOL.part"
            rm -f "$partial"
            if command -v curl >/dev/null 2>&1; then
                curl --proto '=https' --tlsv1.2 --fail --location --retry 3 --connect-timeout 20 --max-time 300 \
                    --max-filesize 209715200 "$APPIMAGETOOL_URL" --output "$partial"
            else
                wget --https-only --timeout=30 --tries=3 -O "$partial" "$APPIMAGETOOL_URL"
            fi
            [[ -s "$partial" ]] || { echo "Downloaded appimagetool is empty." >&2; exit 4; }
            size="$(stat -c %s "$partial")"
            (( size <= 209715200 )) || { echo "Downloaded appimagetool exceeds 200 MiB safety limit." >&2; exit 4; }
            mv "$partial" "$APPIMAGETOOL"
            chmod +x "$APPIMAGETOOL"
        fi
    fi
    verify_elf "$APPIMAGETOOL"
    APPIMAGETOOL_RESOLVED_SHA256="$(verify_tool_hash "$APPIMAGETOOL")"
    export APPIMAGETOOL_RESOLVED_SHA256
}

rm -rf "$BUILD_ROOT"
clean_python_caches
python3 "$PROGRAM_ROOT/tools/release_check.py"
(cd "$SOURCE_ROOT" && python3 -m unittest discover -s gitten/tests -v)
clean_python_caches
mkdir -p "$BUILD_ROOT" "$DIST_ROOT" "$WORK_ROOT" "$APPDIR" "$OUTPUT_DIR"
python3 -m venv "$VENV"
# shellcheck disable=SC1091
source "$VENV/bin/activate"
python -m pip install --upgrade pip wheel setuptools
python -m pip install -r "$PROGRAM_ROOT/requirements.txt" -r "$SCRIPT_DIR/requirements-build.txt"
python -m pip freeze --all > "$OUTPUT_DIR/gitten-${APP_VERSION}-${ARCH}.build-python-lock.txt"

python -m PyInstaller --clean --noconfirm \
    --distpath "$DIST_ROOT" --workpath "$WORK_ROOT" \
    "$PROGRAM_ROOT/packaging/pyinstaller/gitten.spec"

BUNDLE="$DIST_ROOT/gitten"
[[ -x "$BUNDLE/gitten" ]] || { echo "Missing PyInstaller executable." >&2; exit 3; }
if ! find "$BUNDLE" -type f -name 'libqxcb.so' -print -quit | grep -q .; then
    echo "Required Qt XCB platform plugin was not bundled." >&2
    exit 3
fi
if find "$BUNDLE" -iname '*QtWebEngine*' -print -quit | grep -q .; then
    echo "Warning: unexpected Qt WebEngine content was bundled." >&2
fi

mkdir -p "$APPDIR/usr/bin" "$APPDIR/usr/lib/gitten" \
    "$APPDIR/usr/share/applications" \
    "$APPDIR/usr/share/metainfo" "$APPDIR/usr/share/doc/gitten"
cp -a "$BUNDLE/." "$APPDIR/usr/lib/gitten/"
ln -s ../lib/gitten/gitten "$APPDIR/usr/bin/gitten"
install -m 0755 "$PROGRAM_ROOT/packaging/appimage/AppRun" "$APPDIR/AppRun"
install -m 0644 "$PROGRAM_ROOT/packaging/appimage/gitten.desktop" "$APPDIR/gitten.desktop"
install -m 0644 "$PROGRAM_ROOT/packaging/appimage/gitten.desktop" "$APPDIR/usr/share/applications/gitten.desktop"
install -m 0644 "$PROGRAM_ROOT/assets/icons/gitten.png" "$APPDIR/gitten.png"
for size in 16 22 24 32 48 64 128 256 512; do
    mkdir -p "$APPDIR/usr/share/icons/hicolor/${size}x${size}/apps"
    install -m 0644 "$PROGRAM_ROOT/assets/icons/hicolor/${size}x${size}/apps/gitten.png" \
        "$APPDIR/usr/share/icons/hicolor/${size}x${size}/apps/gitten.png"
done
ln -s gitten.png "$APPDIR/.DirIcon"
install -m 0644 "$PROGRAM_ROOT/packaging/appimage/io.github.brunonlinespace.gitten.metainfo.xml" \
    "$APPDIR/usr/share/metainfo/io.github.brunonlinespace.gitten.metainfo.xml"
install -m 0644 "$SOURCE_ROOT/LICENSE" "$APPDIR/usr/share/doc/gitten/LICENSE"
install -m 0644 "$SOURCE_ROOT/README.md" "$APPDIR/usr/share/doc/gitten/README.md"
install -m 0644 "$PROGRAM_ROOT/docs/RELEASE_NOTES.md" "$APPDIR/usr/share/doc/gitten/RELEASE_NOTES.md"

command -v desktop-file-validate >/dev/null 2>&1 && desktop-file-validate "$APPDIR/gitten.desktop"
command -v appstreamcli >/dev/null 2>&1 && appstreamcli validate --no-net "$APPDIR/usr/share/metainfo/io.github.brunonlinespace.gitten.metainfo.xml"
"$APPDIR/AppRun" --version

prepare_appimagetool
rm -f "$OUTPUT" "$OUTPUT.sha256"
export ARCH VERSION="$APP_VERSION"
"$APPIMAGETOOL" --appimage-extract-and-run "$APPDIR" "$OUTPUT"
chmod +x "$OUTPUT"
"$OUTPUT" --appimage-extract-and-run --version
(cd "$OUTPUT_DIR" && sha256sum "$(basename "$OUTPUT")" > "$(basename "$OUTPUT").sha256")

cat > "$OUTPUT_DIR/gitten-${APP_VERSION}-${ARCH}.build-info.txt" <<INFO
gitten version: $APP_VERSION
Architecture: $ARCH
Build host: $OS_PRETTY_NAME
Python: $(python --version 2>&1)
PyInstaller: $(python -m PyInstaller --version)
PyQt6/Qt: $(python -c 'import PyQt6.QtCore as q; print(f"{q.PYQT_VERSION_STR}/{q.QT_VERSION_STR}")')
Git: $(git --version)
appimagetool source: $APPIMAGETOOL
appimagetool SHA-256: $APPIMAGETOOL_RESOLVED_SHA256
INFO
clean_python_caches
printf '\nCreated: %s\n' "$OUTPUT"
cat "$OUTPUT.sha256"
