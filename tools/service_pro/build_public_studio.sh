#!/bin/bash
# Build the native Mac Studio and the EH-203 service window exclusively from
# published sources and pinned distributions. No local Service Pro template.
set -euo pipefail
export COPYFILE_DISABLE=1
if [[ $# != 1 || "$1" != *.app || -e "$1" || -L "$1" || "$(uname -m)" != arm64 ]]; then
    echo "Usage on Apple silicon: build_public_studio.sh NEW_DESTINATION.app" >&2
    exit 2
fi
root="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$root/../.." && pwd)"
mkdir -p "$(dirname "$1")"
out="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
tmp="$(mktemp -d "$(dirname "$out")/.public-studio.XXXXXXXX")"
trap 'rm -rf "$tmp"' EXIT
downloads="${STUDIO_DOWNLOADS:-$tmp/downloads}"
mkdir -p "$downloads"
get() {
    local file="$downloads/${1##*/}"
    if [[ ! -f "$file" ]]; then
        curl --fail --location --silent --show-error --retry 2 --proto '=https' "$1" -o "$file"
    fi
    echo "$2  $file" | shasum -c - -a 256
}

python="cpython-3.12.16+20261215-aarch64-apple-darwin-pgo+lto-full.tar.zst"
get "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/$python" \
    048c169011966390a1532ff083434b22a8e2fbbf8d70d8a315f4ed1b65152ba2
get "https://files.pythonhosted.org/packages/1e/7d/ae3f0a63f41e4d2f6cb66a5b57197850f919f59e558159a4dd3a818f5082/pyserial-3.5.tar.gz" \
    3c77e014170dfffbd816e6ffc205e9842efb10be9f58ec16d3e8675b4925cddb

app="$tmp/Studio.app"
res="$app/Contents/Resources"
svc="$res/Service"
worker="$res/Studio"
panel="$svc/eh203"
py="$res/Python"
mkdir -p "$app/Contents/MacOS" "$worker" "$svc/drivers/ouman" "$svc/outool" \
    "$panel/ouman_native" "$panel/tools/eh203_panel" "$panel/docs/ouman/eh203" "$py/bin" "$py/lib"
# Use the standalone runtime and its stdlib. Leave out package installers, local
# site packages, Tcl/Tk, tests and build tooling. Keep all upstream notices.
zstd -dc "$downloads/$python" | tar -xf - -C "$tmp" \
    --exclude='*/site-packages/*' --exclude='*/__pycache__' --exclude='*/ensurepip' \
    --exclude='*/config-3.12-darwin' --exclude='*/idlelib' --exclude='*/tkinter' --exclude='*/_tkinter*' --exclude='*/test' \
    python/install/bin/python3.12 python/install/lib/python3.12 python/install/lib/libpython3.12.dylib python/licenses
mv "$tmp/python/install/bin/python3.12" "$py/bin/"
mv "$tmp/python/install/lib/"* "$py/lib/"
mv "$tmp/python/licenses" "$py/Licenses"
tar -xf "$downloads/pyserial-3.5.tar.gz" -C "$tmp" pyserial-3.5/serial pyserial-3.5/LICENSE.txt
mkdir -p "$py/lib/python3.12/site-packages"
mv "$tmp/pyserial-3.5/serial" "$py/lib/python3.12/site-packages/"
cp "$tmp/pyserial-3.5/LICENSE.txt" "$py/Licenses/LICENSE.pyserial.txt"
cp "$repo/LICENSE" "$res/LICENSE.txt"
cp "$root/standalone/Info.plist" "$app/Contents/"
cp "$root/standalone/launch.py" "$svc/"
cp "$root"/service/eh203{.html,.css,.js,-lcd.js,_tool.py} "$svc/"
cp "$root"/service/ouflex_{app,arm,base,blocks,compiler,model,objects,package,plant,runtime,studio,verify,workbench}.py \
    "$root/service/ouflex_blocks.json" "$root/service/ouman_usb.py" "$svc/"
cp "$root/service/drivers/ouman/eh800.py" "$svc/drivers/ouman/"
cp "$repo"/tools/outool/{__init__,rpc}.py "$svc/outool/"
cp "$root/studio.py" "$repo/tools/outool/ek1.py" "$repo/custom_components/ouman_ouflex/modbus.py" \
    "$repo/docs/ouman/ouflex/offline/summarize.py" "$repo/docs/ouman/ouflex/compiler/three-circuits.json" "$worker/"
cp "$repo"/ouman_native/{__init__,profile,protocol,serial_client,eh203,eh203_alarms}.py "$panel/ouman_native/"
cp "$repo"/tools/eh203_{capture,analyze}.py "$panel/tools/"
cp "$repo"/tools/eh203_panel/{__init__,__main__,catalog,display,programs,wifi,writer}.py \
    "$repo"/tools/eh203_panel/{simulated.json,emergency.css,emergency.js,panel.css,emergency.html,icon.svg,lcd.js,index.html,panel.js} \
    "$panel/tools/eh203_panel/"
cp "$repo"/docs/ouman/eh203/{NOTICE.txt,fields.csv} "$panel/docs/ouman/eh203/"
"$py/bin/python3.12" -I -B "$root/catalog.py" </dev/null > "$tmp/points.json"
mv "$tmp/points.json" "$worker/catalog.json"
"$py/bin/python3.12" -I -B -c 'import serial, sys; assert sys.version_info[:3] == (3,12,16) and serial.VERSION == "3.5"' </dev/null

icons="$tmp/OpenHVAC.iconset"
mkdir -p "$icons"
for points in 16 32 128 256 512; do
    for scale in 1 2; do
        size=$((points * scale))
        name="icon_${points}x${points}"
        if [[ "$scale" == 2 ]]; then name+="@2x"; fi
        sips -s format png -z "$size" "$size" "$repo/tools/eh203_panel/icon.svg" --out "$icons/$name.png" >/dev/null
    done
done
iconutil -c icns "$icons" -o "$res/OpenHVAC.icns"
swiftc -target arm64-apple-macos15.0 -O -whole-module-optimization -parse-as-library \
    -D STUDIO_STANDALONE -file-prefix-map "$repo=." "$root"/macos/*.swift -o "$app/Contents/MacOS/OpenHVAC Service Pro"
xattr -cr "$app"
codesign --force --deep --sign - "$app"
codesign --verify --deep --strict "$app"
mv "$app" "$out"
echo "$out"
