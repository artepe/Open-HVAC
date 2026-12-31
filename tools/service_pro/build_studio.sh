#!/bin/bash
# Local integration into a user's existing Service Pro. Never package Ouman software.
set -euo pipefail

usage() {
    echo 'Usage: build_studio.sh SERVICE_PRO.app NEW_OUTPUT.app [c203.json] [--c203 FILE] [--s203 FILE] [--ouflex mbslave.json] [--eh203 PANEL_REPO] [--keep-catalog]' >&2
    exit 2
}
if [[ $# -lt 2 ]]; then usage; fi
root="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$root/../.." && pwd)"
template="$1/Contents"
output="$2"
shift 2
c203="" s203="" ouflex="" eh203="$repo" keep_catalog=false
if [[ $# -gt 0 && "$1" != --* ]]; then c203="$1"; shift; fi
while [[ $# -gt 0 ]]; do
    case "$1" in
        --c203) [[ $# -ge 2 ]] || usage; c203="$2"; shift 2 ;;
        --s203) [[ $# -ge 2 ]] || usage; s203="$2"; shift 2 ;;
        --ouflex) [[ $# -ge 2 ]] || usage; ouflex="$2"; shift 2 ;;
        --eh203) [[ $# -ge 2 ]] || usage; eh203="$2"; shift 2 ;;
        --keep-catalog) keep_catalog=true; shift ;;
        *) usage ;;
    esac
done
if [[ ! -f "$eh203/tools/eh203_panel/__main__.py" ]] ||
   ! grep -q 'EH203Studio' "$eh203/tools/eh203_panel/emergency.js"; then
    echo "Select an OpenHVAC checkout with the Studio EH-203 console." >&2; exit 2
fi
if $keep_catalog && [[ -n "$c203$s203$ouflex" || ! -f "$template/Resources/Studio/catalog.json" || -L "$template/Resources/Studio/catalog.json" ]]; then
    echo 'Choose an existing Studio catalog or provide new maps, not both.' >&2
    exit 2
fi
for map in "$c203" "$s203" "$ouflex"; do
    if [[ -n "$map" && ! -f "$map" ]]; then echo "Map not found: $map" >&2; exit 2; fi
done
if [[ "$output" != *.app || -e "$output" || -L "$output" ||
      ! -x "$template/Resources/Python/bin/python3.12" ||
      ! -f "$template/Resources/Service/launch.py" ||
      ! -f "$template/Resources/Service/ouflex_tool.py" ||
      "$(/usr/libexec/PlistBuddy -c 'Print :CFBundleExecutable' "$template/Info.plist")" != "OpenHVAC Service Pro" ]]; then
    echo 'Select a local Service Pro template with its Python runtime and an unused .app destination.' >&2
    exit 2
fi
if [[ -n "$(find "$template/Resources/Service" \( -iname '*.exe' -o -iname '*.dll' -o -iname 'OuFlexLibrary' -o -iname '*.ouepr' -o -iname '*.ouear' \) -print -quit)" ]]; then
    echo 'Remove third-party Windows assets from your build template first.' >&2
    exit 2
fi
mkdir -p "$(dirname "$output")"
folder="$(cd "$(dirname "$output")" && pwd)"  # Full path: the EH-203 check below changes folder.
stage="$(mktemp -d "$folder/.studio.XXXXXXXX")"
trap 'rm -rf "$stage"' EXIT
contents="$stage/Studio.app/Contents"
res="$contents/Resources"
mkdir -p "$res/Studio" "$contents/MacOS"
cp "$template/Info.plist" "$contents/Info.plist"
cp "$template/Resources/OpenHVAC.icns" "$res/"
ditto "$template/Resources/Python" "$res/Python"
ditto "$template/Resources/Service" "$res/Service"
# Service additions kept in this repository: Ouman USB consoles, image codec and pages.
rsync -a --exclude tests --exclude __pycache__ "$root/service/" "$res/Service/"
mkdir -p "$res/Service/ouflexc_maps"
if [[ -n "$c203" ]]; then cp "$c203" "$res/Service/ouflexc_maps/c203.json"; fi
if [[ -n "$s203" ]]; then cp "$s203" "$res/Service/ouflexc_maps/s203.json"; fi
# Ouman EH-203 RS-232 panel (OpenHVAC), run by eh203_tool.py as a child process.
if [[ -n "$eh203" ]]; then
    e3="$res/Service/eh203"
    mkdir -p "$e3/tools" "$e3/docs/ouman/eh203"
    rsync -a --exclude __pycache__ "$eh203/ouman_native" "$e3/"
    rsync -a --exclude __pycache__ "$eh203/tools/eh203_panel" "$e3/tools/"
    cp "$eh203/tools/eh203_capture.py" "$eh203/tools/eh203_analyze.py" "$e3/tools/"
    cp "$eh203/docs/ouman/eh203/fields.csv" "$eh203/docs/ouman/eh203/NOTICE.txt" "$e3/docs/ouman/eh203/"
    cp "$eh203/tools/eh203_panel/lcd.js" "$res/Service/eh203-lcd.js"
fi
find "$res/Service" -name __pycache__ -type d -prune -exec rm -rf {} +
cp "$root/studio.py" "$repo/tools/outool/ek1.py" \
    "$repo/custom_components/ouman_ouflex/modbus.py" \
    "$repo/docs/ouman/ouflex/offline/summarize.py" "$res/Studio/"
cp "$repo/docs/ouman/ouflex/compiler/three-circuits.json" "$res/Studio/"
maps=()
if [[ -n "$c203" ]]; then maps+=(--c203 "$c203"); fi
if [[ -n "$s203" ]]; then maps+=(--s203 "$s203"); fi
if [[ -n "$ouflex" ]]; then maps+=(--ouflex "$ouflex"); fi
if $keep_catalog; then
    cp "$template/Resources/Studio/catalog.json" "$stage/catalog.json"
    "$template/Resources/Python/bin/python3.12" -I -B - "$stage/catalog.json" <<'PY'
import json
import sys
from pathlib import Path
points = json.loads(Path(sys.argv[1]).read_bytes())
if not isinstance(points, list) or not points or not all(
    isinstance(p, dict) and isinstance(p.get("mapping"), dict)
    and all(isinstance(p.get(k), str) for k in ("profile", "name", "key", "group", "unit"))
    for p in points
):
    raise SystemExit("Invalid Studio point library")
PY
else
    "$template/Resources/Python/bin/python3.12" -I -B "$root/catalog.py" ${maps[@]+"${maps[@]}"} > "$stage/catalog.json"
fi
mv "$stage/catalog.json" "$res/Studio/catalog.json"
swiftc -O -whole-module-optimization -parse-as-library "$root"/macos/*.swift -o "$contents/MacOS/OpenHVAC Service Pro"
/usr/libexec/PlistBuddy -c 'Set :CFBundleIdentifier org.openhvac.servicepro.studio' \
    -c 'Set :CFBundleDisplayName OpenHVAC Service Pro Studio' \
    -c 'Set :CFBundleShortVersionString 0.15.0' -c 'Set :CFBundleVersion 18' \
    -c 'Set :CFBundleName OpenHVAC Service Pro Studio' "$contents/Info.plist"
codesign --force --deep --sign - "$stage/Studio.app"
codesign --verify --deep --strict "$stage/Studio.app"
printf '%s\n' '{"operation":"messages","data":""}' |
    "$res/Python/bin/python3.12" -I -B "$res/Studio/studio.py" | grep -q '"result": \[\]'
"$res/Python/bin/python3.12" -I -B -c 'import sys; sys.path.insert(0, sys.argv[1]); import ouman_image, ouman_usb, ouflexc_tool, eh800_tool, ouflex_display, ouflex_loader, eh203_tool' "$res/Service"
if [[ -n "$eh203" ]]; then
    (cd "$res/Service/eh203" && "$res/Python/bin/python3.12" -B -c 'import tools.eh203_panel.__main__, tools.eh203_panel.writer')
    find "$res/Service" -name __pycache__ -type d -prune -exec rm -rf {} +
fi
mv "$stage/Studio.app" "$output"
echo "$output"
