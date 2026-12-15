#!/usr/bin/env bash
set -Eeuo pipefail
SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROGRAM_ROOT="$(CDPATH= cd -- "$SCRIPT_DIR/../.." && pwd)"
IMAGE="${1:-$PROGRAM_ROOT/dist/gitten-0.0.9-x86_64.AppImage}"
[[ -x "$IMAGE" ]] || { echo "Missing executable AppImage: $IMAGE" >&2; exit 2; }
"$IMAGE" --appimage-extract-and-run --version
if [[ -f "$IMAGE.sha256" ]]; then (cd "$(dirname "$IMAGE")" && sha256sum -c "$(basename "$IMAGE").sha256"); fi
