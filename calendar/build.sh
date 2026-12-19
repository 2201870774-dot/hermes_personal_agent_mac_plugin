#!/bin/zsh
set -eu
cd "$(dirname "$0")"
app="$HOME/Applications/PelianeCalendar.app"
test ! -e "$app"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
bundle="$tmp/PelianeCalendar.app"
mkdir -p "$bundle/Contents/MacOS"
swiftc -O PelianeCalendar.swift -o "$bundle/Contents/MacOS/PelianeCalendar"
cat > "$bundle/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleName</key><string>PelianeCalendar</string>
<key>CFBundleIdentifier</key><string>local.peliane.calendarreader</string>
<key>CFBundleVersion</key><string>1</string>
<key>CFBundleExecutable</key><string>PelianeCalendar</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>LSUIElement</key><true/>
<key>NSCalendarsFullAccessUsageDescription</key><string>Péliane 只读取近期日程的时间和标题，在本机核对会议冲突、邮件和项目进度，不修改日历。</string>
</dict></plist>
PLIST
codesign --force --sign - "$bundle"
mv "$bundle" "$app"
open -W -n "$app" --args --request
