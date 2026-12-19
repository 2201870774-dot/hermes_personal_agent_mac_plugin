#!/bin/zsh
set -euo pipefail
cd "$(dirname "$0")"
umask 077
if [[ "${PELIANE_PREVIEW:-0}" == 1 ]]; then
    out="${1:-/tmp/Peliane Growth Preview.app}"
else
    out="${1:-$HOME/Applications/Peliane Growth.app}"
fi
[[ ! -e "$out" ]] || { echo 'Choose an empty output location'; exit 1; }
stage="$(mktemp -d "$out.XXXXXX")"
trap 'rm -rf "$stage"' EXIT
app="$stage/Peliane Growth.app"
mkdir -p "$app/Contents/"{MacOS,Resources}
python3 -B -c 'from bridge import Path, profile_config; profile_config(Path("../config/character.json"))'
if [[ -f web/package.json ]]; then
    export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
    (cd web && npm run build >/dev/null)
    cp web/dist/index.html "$app/Contents/Resources/index.html"
else
    cp index.html "$app/Contents/Resources/index.html"
fi
cp bridge.py installer.py ../config/character.json "$app/Contents/Resources"
cat > "$app/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>local.peliane.growth</string>
<key>CFBundleName</key><string>Péliane 成长手记</string>
<key>CFBundleDisplayName</key><string>Péliane 成长手记</string>
<key>CFBundleIconFile</key><string>Compass.icns</string>
<key>CFBundleExecutable</key><string>PelianeGrowth</string>
<key>CFBundleShortVersionString</key><string>2.0.0</string>
<key>CFBundleVersion</key><string>1</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>NSHighResolutionCapable</key><true/>
<key>NSMicrophoneUsageDescription</key><string>Péliane 桌宠语音交谈需要使用麦克风进行本地语音识别。</string>
<key>NSSpeechRecognitionUsageDescription</key><string>Péliane 桌宠使用 macOS 本地语音识别将你的话转为文字。</string>
</dict></plist>
PLIST
if [[ "${PELIANE_PREVIEW:-0}" == 1 ]]; then
    /usr/bin/plutil -replace CFBundleIdentifier -string local.peliane.growth.preview "$app/Contents/Info.plist"
    /usr/bin/plutil -replace CFBundleName -string "Péliane 成长手记预览" "$app/Contents/Info.plist"
    /usr/bin/plutil -replace CFBundleDisplayName -string "Péliane 成长手记预览" "$app/Contents/Info.plist"
fi
mkdir "$stage/Compass.iconset"
swift icon.swift "$stage/Compass.iconset"
iconutil -c icns "$stage/Compass.iconset" -o "$app/Contents/Resources/Compass.icns"
swiftc -O main.swift -o "$app/Contents/MacOS/PelianeGrowth"
codesign --force --sign - "$app"
mv "$app" "$out"
