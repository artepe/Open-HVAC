#!/bin/bash
# A local, ad hoc signed build. No vendor application or Python packages needed.
set -euo pipefail

root="$(cd "$(dirname "$0")" && pwd -P)"
modules="$root/../../modules/nibe-f1355"
output="${1:-$root/dist/NIBE Service Pro.app}"
if [[ $# -gt 1 || "$output" != *.app ]]; then
    echo "Usage: $0 [destination.app]" >&2
    exit 2
fi
[[ "$output" = /* ]] || output="$PWD/$output"
mkdir -p "$(dirname "$output")"
folder="$(cd "$(dirname "$output")" && pwd -P)"
output="$folder/$(basename "$output")"
marker="$(printf 'org.openhvac.nibe.servicepro/v1:%s' "$output" | shasum -a 256 | cut -d' ' -f1)"
guard_output() {
    [[ ! -e "$output" && ! -L "$output" ]] && return 0
    if [[ -L "$output" || ! -f "$output/Contents/Resources/build-origin" ]] ||
       [[ "$(cat "$output/Contents/Resources/build-origin")" != "$marker" ]] ||
       ! codesign --verify --strict "$output"; then
        echo "Refusing to replace an unrelated, moved, or modified app at $output" >&2
        exit 2
    fi
}
guard_output
stage="$(mktemp -d "$folder/.nibe-build.XXXXXXXX")"
cleanup() {
    if [[ -d "$stage/previous.app" && ! -e "$output" ]]; then
        mv "$stage/previous.app" "$output"
    fi
    rm -rf "$stage"
}
trap cleanup EXIT
app="$stage/NIBE Service Pro.app"
resources="$app/Contents/Resources"
service="$resources/service"
mkdir -p "$service" "$app/Contents/MacOS" "$stage/Icon.iconset"
export COPYFILE_DISABLE=1
cp "$root"/*.py "$modules"/{registers.json,writable.json,nibe_live.py,nibe_write.py,nibegw.py} "$service/"
cp -R "$root/static" "$service/"
for item in server.py static/index.html static/app.js static/style.css; do
    if [[ ! -s "$service/$item" ]]; then
        echo "Missing service file: $item" >&2
        exit 2
    fi
done
printf '%s\n' "$marker" > "$resources/build-origin"
cat > "$app/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key><string>NIBE Service Pro</string>
    <key>CFBundleExecutable</key><string>Service</string>
    <key>CFBundleIdentifier</key><string>org.openhvac.nibe.servicepro</string>
    <key>CFBundlePackageType</key><string>APPL</string>
    <key>CFBundleShortVersionString</key><string>0.3.1</string>
    <key>CFBundleVersion</key><string>4</string>
    <key>CFBundleIconFile</key><string>Icon.icns</string>
    <key>LSMinimumSystemVersion</key><string>13.0</string>
    <key>NSHighResolutionCapable</key><true/>
    <key>NSLocalNetworkUsageDescription</key>
    <string>NIBE Service Pro lukee valitsemasi lämpöpumpun tietoja ja välittää vahvistamasi muutokset lähiverkossa.</string>
</dict>
</plist>
PLIST
swiftc -target "$(uname -m)-apple-macosx13.0" -parse-as-library -O "$root/macos/Service.swift" \
    -o "$app/Contents/MacOS/Service"
swiftc -target "$(uname -m)-apple-macosx13.0" -O "$root/macos/PairQR.swift" -o "$app/Contents/MacOS/PairQR"
codesign --force --sign - "$app/Contents/MacOS/PairQR"
swift "$root/macos/icon.swift" "$stage/Icon.iconset"
iconutil -c icns "$stage/Icon.iconset" -o "$resources/Icon.icns"
codesign --force --sign - "$app"
codesign --verify --strict "$app"
guard_output
if [[ -e "$output" ]]; then mv "$output" "$stage/previous.app"; fi
mv "$app" "$output"
echo "$output"
