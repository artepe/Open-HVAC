#!/bin/bash
# Test a built Studio. Without an app, test the sources of this checkout with your own python3.
set -euo pipefail
if [[ $# -gt 1 ]]; then echo 'Usage: test_studio.sh [STUDIO.app]' >&2; exit 2; fi
app=""
if [[ $# == 1 ]]; then app="$(cd "$1" && pwd)"; fi
root="$(cd "$(dirname "$0")" && pwd)"
cd "$root/../.."
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
if [[ -n "$app" ]]; then
    codesign --verify --deep --strict "$app"
    res="$app/Contents/Resources"
    runtime="$res/Python/bin/python3.12"
else
    runtime="$(command -v python3)"
    res="$work/Resources"
    mkdir -p "$res/Python/bin" "$res/Studio"
    printf '#!/bin/sh\nexec "%s" "$@"\n' "$runtime" > "$res/Python/bin/python3.12"
    chmod +x "$res/Python/bin/python3.12"
    cp "$root/studio.py" tools/outool/ek1.py custom_components/ouman_ouflex/modbus.py \
        docs/ouman/ouflex/offline/summarize.py "$res/Studio/"
    mkdir -p "$res/Service"
    cp "$root/service/"ouflex_{app,arm,base,blocks,compiler,model,objects,package,plant,runtime,studio,verify,workbench}.py \
        "$root/service/ouflex_blocks.json" "$res/Service/"
    cp docs/ouman/ouflex/compiler/three-circuits.json "$res/Studio/"
    "$runtime" -I -B "$root/catalog.py" > "$res/Studio/catalog.json"
fi
# The Python of the app has no pytest. These test files do not need it.
for files in 'test_ouflex_*.py' 'test_studio_*.py' 'test_eh800_drivers.py'; do
    "$runtime" -B -m unittest discover -b -s tests -p "$files"
done
(cd "$root/service" && "$runtime" -B -m unittest discover -b -s tests)
swiftc -typecheck -parse-as-library "$root"/macos/*.swift & whole_app=$!
swiftc -parse-as-library "$root"/macos/Studio*.swift "$root/tests/StudioTests.swift" -o "$work/tests"
wait "$whole_app"
"$runtime" -B - "$work/tests" "$res" <<'PY'
import subprocess
import sys
import threading
from tools.ouflex_simulator import Server

with Server(("127.0.0.1", 0)) as server:
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        subprocess.run([*sys.argv[1:], str(server.server_address[1])], check=True, timeout=45)
        if server.model.requests != [b"\x03\x00\x02\x00\x01"]:
            raise RuntimeError("Unexpected device traffic")
    finally:
        server.shutdown()
        thread.join()
PY
