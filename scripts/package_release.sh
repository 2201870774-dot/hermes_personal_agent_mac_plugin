#!/bin/zsh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

VERSION="${1:-${RELEASE_VERSION:-2.0.0}}"
ARCH="$(uname -m)"
OUT_DIR="$ROOT/dist"
STAGE="$(mktemp -d "${TMPDIR:-/tmp}/peliane-release.XXXXXX")"
trap 'rm -rf "$STAGE"' EXIT

PYTHON="${PELIANE_PYTHON:-python3}"

echo "==> [1/6] Syncing shared modules & checking privacy..."
PYTHONPATH="$ROOT/scripts:$ROOT" "$PYTHON" scripts/package_owner.py
"$PYTHON" scripts/check_privacy.py

echo "==> [2/6] Building Dashboard 2.0 offline web bundle..."
if [[ ! -d "$ROOT/dashboard/web/node_modules" ]]; then
    (cd "$ROOT/dashboard/web" && npm ci)
fi
(cd "$ROOT/dashboard/web" && npm run build >/dev/null)

echo "==> [3/6] Building native Peliane Growth.app..."
APP_PATH="$STAGE/Peliane Growth.app"
"$ROOT/dashboard/build.sh" "$APP_PATH"

echo "==> [4/6] Embedding self-contained installer payload..."
PAYLOAD="$APP_PATH/Contents/Resources/payload"
mkdir -p "$PAYLOAD/plugins" "$PAYLOAD/scripts" "$PAYLOAD/config" "$PAYLOAD/helpers"

for p in partner-style peliane-memory peliane-contact peliane-growth deepseek-astra; do
    if [[ -d "$ROOT/plugins/$p" ]]; then
        rsync -a --exclude '__pycache__' --exclude '*.pyc' --exclude '.DS_Store' \
            "$ROOT/plugins/$p/" "$PAYLOAD/plugins/$p/"
    fi
done

for s in peliane_learn.py peliane_tick.py qq_delivery.py; do
    if [[ -f "$ROOT/scripts/$s" ]]; then
        cp "$ROOT/scripts/$s" "$PAYLOAD/scripts/$s"
    fi
done

for c in SOUL.baseline.md character.json peliane.opml; do
    if [[ -f "$ROOT/config/$c" ]]; then
        cp "$ROOT/config/$c" "$PAYLOAD/config/$c"
    fi
done

if [[ -x "$ROOT/calendar/build.sh" ]]; then
    echo "    Building Apple Calendar read-only helper..."
    "$ROOT/calendar/build.sh" "$PAYLOAD/helpers/PelianeCalendar.app"
fi

"$PYTHON" -c '
import datetime, json, sys
from pathlib import Path
out = Path(sys.argv[1])
meta = {
    "version": sys.argv[2],
    "arch": sys.argv[3],
    "built_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
}
out.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
' "$PAYLOAD/version.json" "$VERSION" "$ARCH"

echo "==> [5/6] Signing self-contained .app bundle..."
CODESIGN_ID="${CODESIGN_IDENTITY:--}"
codesign --force --deep --sign "$CODESIGN_ID" "$APP_PATH"

echo "==> [6/6] Packaging drag-to-Applications DMG..."
mkdir -p "$OUT_DIR"
DMG_STAGE="$STAGE/dmg"
mkdir -p "$DMG_STAGE"
cp -R "$APP_PATH" "$DMG_STAGE/Peliane Growth.app"
ln -s /Applications "$DMG_STAGE/Applications"

DMG_NAME="Peliane-Growth-v${VERSION}-macos-${ARCH}.dmg"
DMG_PATH="$OUT_DIR/$DMG_NAME"
rm -f "$DMG_PATH"
hdiutil create \
    -volname "Peliane Growth ${VERSION}" \
    -srcfolder "$DMG_STAGE" \
    -ov -format UDZO \
    "$DMG_PATH" >/dev/null

(cd "$OUT_DIR" && shasum -a 256 "$DMG_NAME" > SHA256SUMS.txt)
echo "Release artifact ready:"
ls -lh "$DMG_PATH" "$OUT_DIR/SHA256SUMS.txt"
